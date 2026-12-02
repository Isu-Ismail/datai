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

@router.get("/api/tables/{table_name}/history")
def get_table_history(table_name: str) -> Dict[str, Any]:
    """Returns the non-destructive Git-style commit log and active HEAD for a table."""
    entry = _get_table_entry(table_name)
    v0_total = len(entry.raw_df)
    versions = [
        {
            "commit_id": "v0",
            "timestamp": entry.created_at,
            "author": "Upload",
            "summary": "Original uploaded snapshot",
            "op_type": "base",
            "row_count": v0_total,
            "clean_rows": v0_total,
            "quarantine_rows": 0,
            "is_active": entry.head_commit_id == "v0",
        }
    ]
    for c in entry.commits:
        versions.append({
            **c,
            "is_active": c["commit_id"] == entry.head_commit_id,
        })

    return {
        "table_name": table_name,
        "head_commit_id": entry.head_commit_id,
        "commits_count": len(entry.commits),
        "versions": versions,
    }


@router.post("/api/tables/{table_name}/checkout/{commit_id}")
def checkout_table_version(table_name: str, commit_id: str) -> Dict[str, Any]:
    """
    Non-destructively switches a table's active HEAD to any commit (v0, c1, c2...)
    without deleting newer commits or affecting other tables.
    """
    entry = _get_table_entry(table_name)
    other_tables = {k: v.active_df for k, v in state.tables.items() if k != table_name}
    try:
        new_df, new_req = replay_table_to_commit(
            raw_df=entry.raw_df,
            initial_required_columns=entry.initial_required_columns,
            table_name=table_name,
            commits=entry.commits,
            target_commit_id=commit_id,
            other_tables=other_tables,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    entry.active_df = new_df
    entry.required_columns = new_req
    entry.head_commit_id = commit_id
    _register_table_entry(entry)
    if state.primary_table == table_name:
        _set_primary_table(table_name)

    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "checkout", "table": table_name, "commit_id": commit_id})
    return {
        "message": f"Table '{table_name}' switched to version '{commit_id}' (newer commits preserved).",
        "table_name": table_name,
        "head_commit_id": commit_id,
        "total_rows": len(new_df),
        "clean_rows": int(new_df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in new_df.columns else len(new_df),
    }


@router.post("/api/tables/{table_name}/deduplicate")
def deduplicate_table_endpoint(table_name: str, req: DeduplicateRequest) -> Dict[str, Any]:
    """Deduplicates a table in-memory and records a reversible commit."""
    entry = _get_table_entry(table_name)
    before_rows = len(entry.active_df)
    try:
        new_df, new_req = apply_commit_op(
            entry.active_df,
            required_columns=entry.required_columns,
            table_name=table_name,
            op_type="deduplicate",
            op_params={"key_columns": req.key_columns, "strategy": req.strategy},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    after_rows = len(new_df)
    diff = before_rows - after_rows
    key_desc = ", ".join(req.key_columns) if req.key_columns else "all columns"
    summary = f"Deduplicated on ({key_desc}) via {req.strategy} ({diff} rows removed)"
    commit_rec = record_table_commit(
        entry,
        author="User",
        summary=summary,
        op_type="deduplicate",
        op_params={"key_columns": req.key_columns, "strategy": req.strategy},
        new_df=new_df,
        new_req_cols=new_req,
    )
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "deduplicate", "table": table_name})
    return {"message": summary, "commit": commit_rec, "table_name": table_name}


@router.post("/api/tables/export-bundle")
def export_tables_bundle(req: ExportBundleRequest) -> StreamingResponse:
    """
    Unified export endpoint: exports 1 or more selected tables as either a single
    multi-sheet .xlsx workbook or separate CSV file(s) (.csv or .zip), in clean,
    all-rows, or original v0 raw scope.
    """
    if not req.tables:
        raise HTTPException(status_code=400, detail="Select at least one table to export.")

    export_dfs: Dict[str, pd.DataFrame] = {}
    for t_name in req.tables:
        entry = _get_table_entry(t_name)
        if req.scope == "raw":
            df_out = entry.raw_df.copy()
        elif req.scope == "all":
            df_out = entry.active_df.copy()
        else:
            df = entry.active_df
            df_out = df[df[AUDIT_COLUMN] == 1] if AUDIT_COLUMN in df.columns else df.copy()
            df_out = strip_audit_column(df_out)
        export_dfs[t_name] = df_out

    scope_tag = req.scope
    if req.format == "xlsx":
        buf = io.BytesIO()
        used_sheet_names: set[str] = set()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            for t_name, df_out in export_dfs.items():
                base_sh = t_name[:31]
                sh_name = base_sh
                idx = 1
                while sh_name in used_sheet_names:
                    suffix = f"_{idx}"
                    sh_name = f"{base_sh[:31 - len(suffix)]}{suffix}"
                    idx += 1
                used_sheet_names.add(sh_name)
                df_out.to_excel(writer, sheet_name=sh_name, index=False)
                if req.embed_images:
                    embed_images_in_worksheet(writer.sheets[sh_name], state.asset_store)
        buf.seek(0)
        fname = f"{req.tables[0]}_{scope_tag}.xlsx" if len(req.tables) == 1 else f"datai_export_{scope_tag}.xlsx"
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={fname}"},
        )

    # Separate files: single CSV if 1 table, ZIP of CSVs if multiple
    if len(export_dfs) == 1:
        t_name, df_out = next(iter(export_dfs.items()))
        csv_buf = io.StringIO()
        df_out.to_csv(csv_buf, index=False)
        csv_buf.seek(0)
        return StreamingResponse(
            iter([csv_buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={t_name}_{scope_tag}.csv"},
        )

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for t_name, df_out in export_dfs.items():
            zf.writestr(f"{t_name}_{scope_tag}.csv", df_out.to_csv(index=False))
    zip_buf.seek(0)
    return StreamingResponse(
        iter([zip_buf.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=datai_export_{scope_tag}.zip"},
    )



