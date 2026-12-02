import asyncio
from difflib import SequenceMatcher
import io
import json
import logging
import os
import re
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse, FileResponse, JSONResponse

from engine.sanitizer.header import detect_header_row, sanitize_column_names
from engine.sanitizer.sheet_inspector import inspect_and_decompose_sheet
from engine.versioning import apply_commit_op, replay_table_to_commit, now_iso
from engine.sanitizer.validator import clean_and_flag_dataframe, strip_audit_column, AUDIT_COLUMN
from engine.duckdb.session import duckdb_session
from engine.duckdb.executor import create_clean_view, execute_query, query_metric, query_chart_data, QueryExecutionError
from engine.feeder.sampler import sample_dataset_for_ai
from engine.config.prompts import DashboardBlueprint
from engine.config.ai_client import generate_dashboard_blueprint, get_available_ai_providers, generate_sql_and_insight, _get_best_gemini_key
from engine.mcp_hub import ws_manager, handle_mcp_jsonrpc, MCP_TOOLS
from engine.assets import AssetStore
from engine.agent.acp_client import delete_acp_connector, list_available_acp_agents, register_acp_connector, run_acp_prompt
from engine.agent.attachments import process_chat_attachment
from engine.agent.builtin_agent import run_builtin_agent
from engine.agent.chat_store import chat_store
from engine.ai_keys_store import ai_keys_store
from engine.auth_db import auth_db, is_auth_enabled
from engine.profiles import ProfileManager, get_data_root
from engine.masker import MaskVault
from engine.masker.profiler import MaskStrategy
from engine.rehydrator import rehydrate_sql
from engine.scratchpad import ScratchpadBlock, ScratchpadDocument, render_scratchpad_preview, export_scratchpad_workbook, embed_images_in_worksheet
from engine.server_models import *
from engine.dashboard_heuristics import generate_default_dashboard_for_df, generate_smart_ai_dashboard
from engine.server_state import (
    ROOT_DIR, TableEntry, state, _next_default_table_name, _sanitize_custom_table_name,
    _persist_active_profile, _register_table_entry, _sync_airlock_views, _set_primary_table,
    _norm_rel_key, _compute_column_overlap, _detect_relationships, _build_schema_response,
    _build_quarantine_response, record_table_commit, _apply_repairs_to_entry,
    _update_validation_for_entry, _sync_dataframe, _attach_excel_images_if_any,
    _get_table_entry, _validate_relationship_request, _build_airlock_status_payload,
    _scratchpad_rev_aliases, _activate_profile_internal,
)
from engine.server_auth import (
    _extract_session_token, _get_current_user, _require_user, _require_admin,
    _verify_mcp_bearer, _filter_profiles_for_user, _require_profile_edit_access,
)

router = APIRouter()

@router.get("/api/health")
def health_check() -> Dict[str, Any]:
    """Returns engine health and available AI providers."""
    return {
        "status": "healthy",
        "engine": "DuckDB in-memory (:memory:)",
        "has_data": state.active_df is not None,
        "file_name": state.file_name,
        "available_ai_providers": get_available_ai_providers(),
    }


@router.post("/api/upload")
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    header_offset: int = Form(0),
    mode: str = Form("replace"),
    table_name: Optional[str] = Form(None),
) -> Dict[str, Any]:
    """Ingests a CSV or Excel spreadsheet, cleans headers, audits quality, and loads to DuckDB."""
    _require_profile_edit_access(request)
    content = await file.read()
    file_name = file.filename or "uploaded_spreadsheet"

    try:
        if file_name.endswith(".csv"):
            raw_df = pd.read_csv(io.BytesIO(content), header=header_offset)
        else:
            raw_df = pd.read_excel(io.BytesIO(content), header=header_offset)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse file: {str(e)}")

    # Sanitize columns and preserve unflagged raw_df
    raw_df.columns = sanitize_column_names(raw_df.columns)

    # Smart default for required columns:
    # Require columns with 0 nulls by default so optional columns with nulls (e.g. EMAIL) don't block the dataset!
    non_null_cols = [c for c in raw_df.columns if raw_df[c].notna().all()]
    if non_null_cols:
        initial_required = non_null_cols
    else:
        sorted_cols = sorted(raw_df.columns, key=lambda c: raw_df[c].notna().sum(), reverse=True)
        initial_required = sorted_cols[:2] if len(sorted_cols) >= 2 else sorted_cols

    flagged_df = clean_and_flag_dataframe(raw_df, required_columns=initial_required)

    meta = _sync_dataframe(
        flagged_df,
        file_name,
        raw_df=raw_df.copy(),
        required_columns=initial_required,
        mode=mode,
        custom_table_name=table_name,
    )
    _attach_excel_images_if_any(content, file_name, meta["table_name"], header_row_1=header_offset + 1)
    state.profile_manager.save_source_file(state.active_profile_id, file_name, content)
    if mode == "replace" or state.custom_dashboard is None:
        state.custom_dashboard = {
            "title": "datai Dashboard",
            "description": "Empty analytical canvas",
            "is_empty": True,
            "metrics": [],
            "charts": [],
        }
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "upload", "table": meta["table_name"]})
    return {"message": "File processed successfully", **meta}


@router.post("/api/upload/inspect")
async def inspect_upload_file(
    file: UploadFile = File(...),
    sheet_name: Optional[str] = Form(None),
    mode: str = Form("replace"),
) -> Dict[str, Any]:
    """
    Stages an uploaded CSV/Excel file and returns both an Excel-faithful exact grid
    and decomposed/unpivoted clean table previews before committing to DuckDB.
    """
    content = await file.read()
    file_name = file.filename or "uploaded_spreadsheet"

    try:
        inspection = inspect_and_decompose_sheet(content, file_name, sheet_name=sheet_name)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to inspect spreadsheet: {str(e)}")

    # Keep staging cache bounded in RAM
    while len(state.staged_uploads) >= 5:
        oldest_key = next(iter(state.staged_uploads))
        del state.staged_uploads[oldest_key]

    staging_id = str(uuid.uuid4())
    state.staged_uploads[staging_id] = {
        "file_bytes": content,
        "filename": file_name,
        "mode": mode,
        "inspection": inspection,
    }

    return {
        "staging_id": staging_id,
        "mode": mode,
        **{k: v for k, v in inspection.items() if k != "_dataframes"},
    }


@router.get("/api/upload/staged/{staging_id}")
def get_staged_sheet(staging_id: str, sheet_name: Optional[str] = None) -> Dict[str, Any]:
    """Re-inspects a staged workbook for a different sheet tab without re-uploading."""
    staged = state.staged_uploads.get(staging_id)
    if not staged:
        raise HTTPException(status_code=404, detail="Staged upload expired or not found.")

    try:
        inspection = inspect_and_decompose_sheet(
            staged["file_bytes"],
            staged["filename"],
            sheet_name=sheet_name,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to inspect sheet: {str(e)}")

    staged["inspection"] = inspection
    return {
        "staging_id": staging_id,
        "mode": staged["mode"],
        **{k: v for k, v in inspection.items() if k != "_dataframes"},
    }


@router.delete("/api/upload/staged/{staging_id}")
def delete_staged_upload(staging_id: str) -> Dict[str, Any]:
    """Frees staged file bytes and parsed DataFrames from RAM on cancel."""
    removed = state.staged_uploads.pop(staging_id, None)
    return {"deleted": removed is not None, "staging_id": staging_id}


@router.post("/api/upload/confirm")
def confirm_staged_upload(req: ConfirmUploadRequest, request: Request) -> Dict[str, Any]:
    """Commits either the decomposed clean tables or the raw sheet into DuckDB."""
    _require_profile_edit_access(request)
    staged = state.staged_uploads.get(req.staging_id)
    if not staged:
        raise HTTPException(status_code=404, detail="Staged upload expired or not found.")

    file_bytes: bytes = staged["file_bytes"]
    file_name: str = staged["filename"]
    inspection: Dict[str, Any] = staged["inspection"]
    target_mode = req.mode or staged.get("mode", "replace")

    loaded_tables: List[str] = []
    last_meta: Dict[str, Any] = {}

    if req.strategy == "all_sheets":
        all_sheets = inspection.get("sheets") or []
        skip_names = {"readme", "read_me", "read me", "info", "notes", "instructions"}
        data_sheets = [s for s in all_sheets if s.strip().lower() not in skip_names] or all_sheets
        first_table = True
        for s_name in data_sheets:
            try:
                sheet_insp = inspect_and_decompose_sheet(file_bytes, file_name, sheet_name=s_name)
            except Exception:
                continue
            s_dfs: Dict[str, pd.DataFrame] = sheet_insp.get("_dataframes") or {}
            for tbl_key, raw_tbl_df in s_dfs.items():
                if raw_tbl_df is None or raw_tbl_df.empty:
                    continue
                df_clean = raw_tbl_df.copy()
                df_clean.columns = sanitize_column_names(df_clean.columns)
                non_null_cols = [c for c in df_clean.columns if df_clean[c].notna().all()]
                initial_required = non_null_cols if non_null_cols else list(df_clean.columns[:2])
                flagged_df = clean_and_flag_dataframe(df_clean, required_columns=initial_required)
                tbl_mode = target_mode if first_table else "append"
                first_table = False
                # Ensure unique table name across sheets
                candidate_name = _sanitize_custom_table_name(tbl_key)
                if candidate_name in state.tables and tbl_mode != "replace":
                    candidate_name = _sanitize_custom_table_name(f"{s_name}_{tbl_key}")
                last_meta = _sync_dataframe(
                    flagged_df,
                    f"{file_name} ({s_name})",
                    raw_df=df_clean.copy(),
                    required_columns=initial_required,
                    mode=tbl_mode,
                    custom_table_name=candidate_name,
                )
                _attach_excel_images_if_any(file_bytes, file_name, last_meta["table_name"], sheet_name=s_name)
                loaded_tables.append(last_meta["table_name"])
        if not loaded_tables:
            raise HTTPException(status_code=400, detail="No data tables could be extracted from any sheet.")
    elif req.strategy == "raw":
        try:
            if file_name.lower().endswith(".csv"):
                raw_df = pd.read_csv(io.BytesIO(file_bytes), header=0)
            else:
                raw_df = pd.read_excel(io.BytesIO(file_bytes), sheet_name=inspection["active_sheet"], header=0)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Failed to parse raw sheet: {str(e)}")

        raw_df.columns = sanitize_column_names(raw_df.columns)
        non_null_cols = [c for c in raw_df.columns if raw_df[c].notna().all()]
        initial_required = non_null_cols if non_null_cols else list(raw_df.columns[:2])
        flagged_df = clean_and_flag_dataframe(raw_df, required_columns=initial_required)
        last_meta = _sync_dataframe(
            flagged_df,
            file_name,
            raw_df=raw_df.copy(),
            required_columns=initial_required,
            mode=target_mode,
        )
        _attach_excel_images_if_any(file_bytes, file_name, last_meta["table_name"], sheet_name=inspection.get("active_sheet"))
        loaded_tables.append(last_meta["table_name"])
    else:
        dataframes: Dict[str, pd.DataFrame] = inspection.get("_dataframes") or {}
        if not dataframes:
            raise HTTPException(status_code=400, detail="No clean tables could be extracted from this sheet.")

        selected = req.selected_tables or list(dataframes.keys())
        for idx, tbl_key in enumerate(selected):
            if tbl_key not in dataframes:
                continue
            df_clean = dataframes[tbl_key].copy()
            df_clean.columns = sanitize_column_names(df_clean.columns)
            non_null_cols = [c for c in df_clean.columns if df_clean[c].notna().all()]
            initial_required = non_null_cols if non_null_cols else list(df_clean.columns[:2])
            flagged_df = clean_and_flag_dataframe(df_clean, required_columns=initial_required)
            tbl_mode = target_mode if idx == 0 else "append"
            last_meta = _sync_dataframe(
                flagged_df,
                f"{file_name} ({tbl_key})",
                raw_df=df_clean.copy(),
                required_columns=initial_required,
                mode=tbl_mode,
                custom_table_name=tbl_key,
            )
            _attach_excel_images_if_any(file_bytes, file_name, last_meta["table_name"], sheet_name=inspection.get("active_sheet"))
            loaded_tables.append(last_meta["table_name"])

    if target_mode == "replace" or state.custom_dashboard is None:
        state.custom_dashboard = {
            "title": "datai Dashboard",
            "description": "Empty analytical canvas",
            "is_empty": True,
            "metrics": [],
            "charts": [],
        }

    del state.staged_uploads[req.staging_id]
    state.profile_manager.save_source_file(state.active_profile_id, file_name, file_bytes)
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "upload", "tables": loaded_tables})
    return {
        "message": f"Loaded {len(loaded_tables)} table(s) into DuckDB",
        "tables_loaded": loaded_tables,
        **last_meta,
    }


@router.post("/api/demo")
def load_demo_data() -> Dict[str, Any]:
    """Loads the canonical Q3 Regional Sales demo dataset (1,438 rows, 18 quarantined)."""
    demo_path = ROOT_DIR / "assets" / "demo_data" / "Q3_Regional_Sales.csv"
    if not demo_path.exists():
        raise HTTPException(status_code=404, detail="Demo dataset not found")

    raw_demo = pd.read_csv(demo_path)
    raw_demo.columns = sanitize_column_names(raw_demo.columns)
    req_cols = ["order_id", "date", "region", "segment", "revenue_usd"]
    flagged_demo = clean_and_flag_dataframe(raw_demo, required_columns=req_cols)

    meta = _sync_dataframe(
        flagged_demo,
        "Q3_Regional_Sales.csv",
        raw_df=raw_demo.copy(),
        required_columns=req_cols,
        mode="replace",
    )
    state.custom_dashboard = generate_default_dashboard_for_df(flagged_demo, "Q3_Regional_Sales.csv")
    return {"message": "Demo dataset loaded successfully", **meta}



@router.post("/api/reset")
def reset_session() -> Dict[str, str]:
    """Resets in-memory DuckDB and active dataset."""
    state.active_df = None
    state.raw_df = None
    state.file_name = None
    state.sample_meta = None
    state.blueprint = None
    state.custom_dashboard = None
    state.required_columns = None
    state.tables = {}
    state.primary_table = None
    duckdb_session.reset()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "reset"})
    return {"message": "Session reset successfully"}


# ==============================================================================
# Live WebSocket Hub (/ws) & Model Context Protocol (MCP) Server (/mcp)
# ==============================================================================

