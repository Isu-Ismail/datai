"""Table schema, quarantine, versioning, and dataframe sync helpers."""

"""Shared application state, DuckDB sync, versioning, and Airlock helpers."""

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

logger = logging.getLogger('datai-server')
ROOT_DIR = Path(__file__).resolve().parent.parent

from engine.server_state import TableEntry, state, _register_table_entry, _sync_airlock_views, _set_primary_table, _persist_active_profile, _next_default_table_name, _sanitize_custom_table_name

def _build_schema_response(entry: TableEntry) -> Dict[str, Any]:
    """Builds schema metadata & required column state for a TableEntry."""
    df = entry.active_df
    total_rows = len(df)
    active_req = list(entry.required_columns)
    columns_info = []
    for col in df.columns:
        if col == AUDIT_COLUMN:
            continue
        null_count = int(df[col].isna().sum())
        columns_info.append({
            "name": col,
            "dtype": str(df[col].dtype),
            "null_count": null_count,
            "total_rows": total_rows,
            "null_percentage": round((null_count / max(1, total_rows)) * 100, 1),
            "is_required": col in active_req,
        })
    clean_rows = int(df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in df.columns else total_rows
    return {
        "table_name": entry.table_name,
        "file_name": entry.file_name,
        "columns": columns_info,
        "required_columns": active_req,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": total_rows - clean_rows,
    }


def _build_quarantine_response(entry: TableEntry) -> Dict[str, Any]:
    """Returns quarantined records (__is_valid_audit = 0) for a TableEntry."""
    df = entry.active_df
    if df is None or df.empty or AUDIT_COLUMN not in df.columns:
        return {"table_name": entry.table_name, "records": [], "count": 0}
    quar_df = df[df[AUDIT_COLUMN] == 0].copy()
    display_cols = [c for c in quar_df.columns if c != AUDIT_COLUMN]
    records = []
    for idx, row in quar_df.iterrows():
        rec: Dict[str, Any] = {"_row_index": int(idx)}
        for col in display_cols:
            val = row[col]
            rec[col] = None if pd.isna(val) else (val.item() if hasattr(val, "item") else val)
        records.append(rec)
    return {
        "table_name": entry.table_name,
        "columns": display_cols,
        "records": records,
        "count": len(records),
    }


def record_table_commit(
    entry: TableEntry,
    author: str,
    summary: str,
    op_type: str,
    op_params: Dict[str, Any],
    new_df: pd.DataFrame,
    new_req_cols: List[str],
) -> Dict[str, Any]:
    """Appends a lightweight Git-style commit to entry.commits and updates DuckDB HEAD."""
    commit_id = f"c{len(entry.commits) + 1}"
    total_rows = len(new_df)
    clean_rows = int(new_df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in new_df.columns else total_rows
    quarantine_rows = total_rows - clean_rows

    commit_rec = {
        "commit_id": commit_id,
        "timestamp": now_iso(),
        "author": author,
        "summary": summary,
        "op_type": op_type,
        "op_params": op_params,
        "row_count": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
    }
    entry.commits.append(commit_rec)
    entry.head_commit_id = commit_id
    entry.active_df = new_df
    entry.required_columns = list(new_req_cols)
    _register_table_entry(entry)
    if state.primary_table == entry.table_name:
        _set_primary_table(entry.table_name)
    return commit_rec


def _apply_repairs_to_entry(entry: TableEntry, repairs: List[RepairRecord]) -> Dict[str, Any]:
    """Applies inline cell repairs to a TableEntry as a commit without mutating v0 raw_df."""
    repairs_map = {str(r.row_index): r.updated_fields for r in repairs}
    re_flagged, new_req = apply_commit_op(
        entry.active_df,
        required_columns=entry.required_columns,
        table_name=entry.table_name,
        op_type="repair_cells",
        op_params={"repairs": repairs_map},
    )
    record_table_commit(
        entry,
        author="User",
        summary=f"Repaired {len(repairs)} quarantined row(s)",
        op_type="repair_cells",
        op_params={"repairs": repairs_map},
        new_df=re_flagged,
        new_req_cols=new_req,
    )
    total_rows = len(re_flagged)
    clean_rows = int(re_flagged[AUDIT_COLUMN].sum())
    quarantine_rows = total_rows - clean_rows
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "repair", "table": entry.table_name})
    return {
        "message": f"Successfully repaired {len(repairs)} record(s) in {entry.table_name}.",
        "table_name": entry.table_name,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
    }


def _update_validation_for_entry(entry: TableEntry, required_columns: List[str]) -> Dict[str, Any]:
    """Updates required columns for a TableEntry as a commit and re-evaluates __is_valid_audit."""
    flagged_df, new_req = apply_commit_op(
        entry.active_df,
        required_columns=entry.required_columns,
        table_name=entry.table_name,
        op_type="update_validation",
        op_params={"required_columns": required_columns},
    )
    record_table_commit(
        entry,
        author="User",
        summary=f"Updated required columns ({len(new_req)} required)",
        op_type="update_validation",
        op_params={"required_columns": required_columns},
        new_df=flagged_df,
        new_req_cols=new_req,
    )
    total_rows = len(flagged_df)
    clean_rows = int(flagged_df[AUDIT_COLUMN].sum())
    quarantine_rows = total_rows - clean_rows
    pass_rate = round((clean_rows / max(1, total_rows)) * 100, 2)
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "validation", "table": entry.table_name})
    return {
        "message": f"Validation updated for {entry.table_name}. {clean_rows} clean, {quarantine_rows} quarantined.",
        "table_name": entry.table_name,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
        "pass_rate": pass_rate,
        "required_columns": required_columns,
    }


def _sync_dataframe(
    df: pd.DataFrame,
    file_name: str,
    raw_df: Optional[pd.DataFrame] = None,
    required_columns: Optional[List[str]] = None,
    mode: str = "replace",
    custom_table_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Registers the validated dataframe into multi-table DuckDB registry and updates session state."""
    if mode == "replace":
        for old_entry in list(state.tables.values()):
            duckdb_session.drop_table_or_view(old_entry.table_name)
            duckdb_session.drop_table_or_view(old_entry.raw_table_name)
        state.tables = {}
        state.primary_table = None
        state.mask_vault = MaskVault()
        state.custom_relationships = []
        state.dismissed_relationships = set()
        state.asset_store.clear()

    if custom_table_name and custom_table_name.strip():
        table_name = _sanitize_custom_table_name(custom_table_name)
        if table_name in state.tables:
            raise HTTPException(status_code=400, detail=f"Table '{table_name}' already exists.")
    else:
        table_name = _next_default_table_name(state.tables)
    clean_raw = raw_df if raw_df is not None else (strip_audit_column(df) if AUDIT_COLUMN in df.columns else df.copy())
    req_cols = required_columns if required_columns is not None else [c for c in clean_raw.columns]

    entry = TableEntry(
        table_name=table_name,
        file_name=file_name,
        raw_df=clean_raw,
        active_df=df,
        required_columns=req_cols,
    )
    state.tables[table_name] = entry
    _register_table_entry(entry)

    # Set as primary if none exists or if replacing
    if state.primary_table is None or mode == "replace":
        _set_primary_table(table_name)

    total_rows = len(df)
    clean_rows = int(df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in df.columns else total_rows
    quarantine_rows = total_rows - clean_rows

    return {
        "has_data": True,
        "table_name": table_name,
        "file_name": file_name,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
        "columns": [c for c in df.columns if c != AUDIT_COLUMN],
    }


def _attach_excel_images_if_any(
    file_bytes: bytes,
    file_name: str,
    table_name: str,
    sheet_name: Optional[str] = None,
    header_row_1: int = 1,
) -> int:
    """Extracts embedded Excel images into AssetStore and injects `[img:...]` placeholders."""
    if not file_name.lower().endswith((".xlsx", ".xlsm")):
        return 0
    entry = state.tables.get(table_name)
    if not entry:
        return 0
    extracted = state.asset_store.extract_from_excel(
        file_bytes,
        table_name=table_name,
        df=entry.active_df,
        sheet_name=sheet_name,
        header_row_1=header_row_1,
    )
    if extracted:
        entry.raw_df = strip_audit_column(entry.active_df).copy() if AUDIT_COLUMN in entry.active_df.columns else entry.active_df.copy()
        _register_table_entry(entry)
        if state.primary_table == table_name:
            _set_primary_table(table_name)
    return len(extracted)


# --- API Routes ---


