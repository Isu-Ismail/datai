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

@router.get("/api/quarantine")
def get_quarantined_records() -> Dict[str, Any]:
    """Returns all rows flagged with __is_valid_audit = 0 for interactive repair."""
    if state.active_df is None or state.active_df.empty:
        return {"records": [], "count": 0}

    mask = state.active_df[AUDIT_COLUMN] == 0
    quar_df = state.active_df[mask].copy()

    records = []
    display_cols = [c for c in quar_df.columns if c != AUDIT_COLUMN]
    for idx, row in quar_df.iterrows():
        rec = {"_row_index": int(idx)}
        for c in display_cols:
            val = row[c]
            rec[c] = None if pd.isna(val) else val
        records.append(rec)

    return {
        "count": len(records),
        "columns": display_cols,
        "records": records,
    }


@router.post("/api/quarantine/repair")
def repair_quarantine_batch(req: RepairBatchRequest) -> Dict[str, Any]:
    """Repairs cell values for quarantined rows and restores them to __is_valid_audit = 1."""
    if state.active_df is None:
        raise HTTPException(status_code=400, detail="No active dataset loaded")

    for item in req.repairs:
        idx = item.row_index
        if idx in state.active_df.index:
            for col, val in item.updated_fields.items():
                if col in state.active_df.columns:
                    state.active_df.loc[idx, col] = val
            state.active_df.loc[idx, AUDIT_COLUMN] = 1

    # Re-register into DuckDB
    duckdb_session.register_dataframe("data", state.active_df)
    create_clean_view("data")

    total_rows = len(state.active_df)
    clean_rows = int(state.active_df[AUDIT_COLUMN].sum())
    quarantine_rows = total_rows - clean_rows

    return {
        "message": f"Repaired {len(req.repairs)} records successfully",
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
    }


@router.get("/api/schema")
def get_schema() -> Dict[str, Any]:
    """Returns in-memory DuckDB schema and clean table preview."""
    if state.active_df is None:
        return {"schema": {}, "sample": []}

    schema = duckdb_session.get_schema("data")
    clean_df = state.active_df[state.active_df[AUDIT_COLUMN] == 1]
    sample = clean_df.head(20).to_dict(orient="records")

    return {
        "table_name": "clean_data",
        "schema": schema,
        "sample": sample,
    }


@router.get("/api/export")
def export_clean_csv() -> StreamingResponse:
    """Streams the sanitized clean dataset with __is_valid_audit stripped."""
    if state.active_df is None or state.active_df.empty:
        raise HTTPException(status_code=400, detail="No data available to export")

    clean_df = strip_audit_column(state.active_df)
    stream = io.StringIO()
    clean_df.to_csv(stream, index=False)
    stream.seek(0)

    filename = f"clean_{state.file_name or 'dataset.csv'}"
    return StreamingResponse(
        iter([stream.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.post("/api/query")
def run_custom_query(req: QueryRequest) -> Dict[str, Any]:
    """Executes custom DuckDB SQL query for the interactive Editor view."""
    if state.active_df is None:
        raise HTTPException(status_code=400, detail="No dataset loaded. Upload a spreadsheet or load demo first.")

    start_time = time.time()
    try:
        # Guarantee 'df' view exists pointing to clean_data
        duckdb_session.conn.execute("CREATE OR REPLACE VIEW df AS SELECT * FROM clean_data")
        result_df = execute_query(req.sql, enforce_audit_filter=False)
        latency_ms = round((time.time() - start_time) * 1000, 2)

        # Limit to 1000 rows for display responsiveness
        limited_df = result_df.head(1000)
        return {
            "columns": list(limited_df.columns),
            "rows": limited_df.to_dict(orient="records"),
            "row_count": len(result_df),
            "displayed_count": len(limited_df),
            "latency_ms": latency_ms,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/api/validation/columns")
def get_validation_columns() -> Dict[str, Any]:
    """Returns columns with null statistics and current required validation configuration."""
    if state.raw_df is None and state.active_df is None:
        return {
            "columns": [],
            "required_columns": [],
            "total_rows": 0,
            "clean_rows": 0,
            "quarantine_rows": 0,
        }

    source_df = state.raw_df if state.raw_df is not None else state.active_df
    inspect_df = strip_audit_column(source_df) if AUDIT_COLUMN in source_df.columns else source_df

    total_rows = len(inspect_df)
    columns_info = []

    active_req = state.required_columns if state.required_columns is not None else []
    for col in inspect_df.columns:
        null_count = int(inspect_df[col].isna().sum())
        is_req = col in active_req if state.required_columns is not None else (null_count == 0)
        columns_info.append({
            "name": col,
            "null_count": null_count,
            "total_rows": total_rows,
            "null_percentage": round((null_count / max(1, total_rows)) * 100, 1),
            "is_required": is_req,
        })

    clean_rows = (
        int(state.active_df[AUDIT_COLUMN].sum())
        if (state.active_df is not None and AUDIT_COLUMN in state.active_df.columns)
        else total_rows
    )
    quarantine_rows = total_rows - clean_rows

    return {
        "columns": columns_info,
        "required_columns": active_req,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
    }


@router.post("/api/validation/columns")
def update_validation_columns(req: ValidationColumnsUpdateRequest) -> Dict[str, Any]:
    """Updates required validation columns, immediately re-evaluating the __is_valid_audit flag."""
    if state.raw_df is None:
        if state.active_df is not None:
            state.raw_df = strip_audit_column(state.active_df) if AUDIT_COLUMN in state.active_df.columns else state.active_df.copy()
        else:
            raise HTTPException(status_code=400, detail="No dataset loaded")

    state.required_columns = req.required_columns

    # Re-evaluate validity with user's selected required columns
    flagged_df = clean_and_flag_dataframe(state.raw_df, required_columns=req.required_columns)
    state.active_df = flagged_df

    # Re-register into DuckDB
    duckdb_session.register_dataframe("data", flagged_df)
    create_clean_view("data")
    duckdb_session.conn.execute("CREATE OR REPLACE VIEW df AS SELECT * FROM clean_data")

    total_rows = len(flagged_df)
    clean_rows = int(flagged_df[AUDIT_COLUMN].sum())
    quarantine_rows = total_rows - clean_rows
    pass_rate = round((clean_rows / max(1, total_rows)) * 100, 2)

    return {
        "message": f"Validation updated. {clean_rows} clean rows, {quarantine_rows} quarantined rows.",
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
        "pass_rate": pass_rate,
        "required_columns": req.required_columns,
    }



@router.get("/api/tables")
def list_loaded_tables() -> Dict[str, Any]:
    """Lists all loaded datasets/tables in DuckDB along with detected join relationships."""
    items = []
    total_rows_all = 0
    total_quarantine_all = 0
    for name, entry in state.tables.items():
        df = entry.active_df
        total_rows = len(df)
        clean_rows = int(df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in df.columns else total_rows
        quar_rows = total_rows - clean_rows
        total_rows_all += total_rows
        total_quarantine_all += quar_rows
        items.append({
            "table_name": name,
            "file_name": entry.file_name,
            "total_rows": total_rows,
            "clean_rows": clean_rows,
            "quarantine_rows": quar_rows,
            "columns_count": len([c for c in df.columns if c != AUDIT_COLUMN]),
            "is_primary": name == state.primary_table,
            "head_commit_id": entry.head_commit_id,
            "commits_count": len(entry.commits),
            "assets_count": len(state.asset_store.list_for_table(name)),
        })

    return {
        "tables": items,
        "primary_table": state.primary_table,
        "relationships": _detect_relationships(),
        "total_rows": total_rows_all,
        "total_quarantine_rows": total_quarantine_all,
    }



@router.post("/api/tables/{table_name}/primary")
def set_primary_table_endpoint(table_name: str) -> Dict[str, Any]:
    """Switches the primary table (aliased to clean_data / data)."""
    _set_primary_table(table_name)
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "primary_switch", "table": table_name})
    return {"message": f"'{table_name}' is now the primary table (clean_data).", "primary_table": table_name}


@router.post("/api/tables/{table_name}/rename")
def rename_table_endpoint(table_name: str, req: RenameTableRequest, request: Request) -> Dict[str, Any]:
    """Renames a loaded DuckDB table/view to a custom short or descriptive alias."""
    _require_profile_edit_access(request)
    entry = _get_table_entry(table_name)
    new_clean = _sanitize_custom_table_name(req.new_name)
    if new_clean == table_name:
        return {"message": "Table name unchanged", "old_name": table_name, "new_name": new_clean}
    if new_clean in state.tables:
        raise HTTPException(status_code=400, detail=f"Table '{new_clean}' already exists.")

    duckdb_session.drop_table_or_view(entry.table_name)
    duckdb_session.drop_table_or_view(entry.raw_table_name)
    duckdb_session.drop_table_or_view(f"__airlock_{entry.table_name}")

    entry.table_name = new_clean
    entry.raw_table_name = f"raw_{new_clean}"

    # Rebuild ordered dict preserving position
    new_tables: Dict[str, TableEntry] = {}
    for k, v in state.tables.items():
        if k == table_name:
            new_tables[new_clean] = entry
        else:
            new_tables[k] = v
    state.tables = new_tables

    _register_table_entry(entry)
    state.asset_store.rename_table(table_name, new_clean)
    if state.primary_table == table_name:
        _set_primary_table(new_clean)

    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "table_renamed", "old_name": table_name, "new_name": new_clean})
    return {"message": f"Renamed '{table_name}' to '{new_clean}'", "old_name": table_name, "new_name": new_clean}


@router.delete("/api/tables/{table_name}")
def delete_table_endpoint(table_name: str) -> Dict[str, Any]:
    """Deletes a single table from in-memory DuckDB and updates session state."""
    entry = _get_table_entry(table_name)
    duckdb_session.drop_table_or_view(entry.table_name)
    duckdb_session.drop_table_or_view(entry.raw_table_name)
    duckdb_session.drop_table_or_view(f"__airlock_{entry.table_name}")
    del state.tables[table_name]
    state.asset_store.delete_for_table(table_name)
    state.custom_relationships = [
        r for r in state.custom_relationships
        if r["from_table"] != table_name and r["to_table"] != table_name
    ]
    if state.airlock_enabled and state.tables:
        _sync_airlock_views()

    if not state.tables:
        state.active_df = None
        state.raw_df = None
        state.file_name = None
        state.sample_meta = None
        state.blueprint = None
        state.custom_dashboard = None
        state.required_columns = None
        state.primary_table = None
        duckdb_session.reset()
    elif state.primary_table == table_name:
        next_primary = next(iter(state.tables.keys()))
        _set_primary_table(next_primary)

    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "table_deleted", "table": table_name})
    return {"message": f"Deleted table '{table_name}'", "remaining_tables": list(state.tables.keys())}


@router.get("/api/tables/{table_name}/schema")
def get_single_table_schema(table_name: str) -> Dict[str, Any]:
    return _build_schema_response(_get_table_entry(table_name))


@router.post("/api/tables/{table_name}/validation")
def update_single_table_validation(table_name: str, req: ValidationColumnsUpdateRequest) -> Dict[str, Any]:
    return _update_validation_for_entry(_get_table_entry(table_name), req.required_columns)


@router.get("/api/tables/{table_name}/quarantine")
def get_single_table_quarantine(table_name: str) -> Dict[str, Any]:
    return _build_quarantine_response(_get_table_entry(table_name))


@router.post("/api/tables/{table_name}/quarantine/repair")
def repair_single_table_quarantine(table_name: str, req: RepairBatchRequest) -> Dict[str, Any]:
    return _apply_repairs_to_entry(_get_table_entry(table_name), req.repairs)


@router.get("/api/tables/{table_name}/preview")
def preview_single_table(table_name: str) -> Dict[str, Any]:
    """Returns up to 50 clean rows for a specific table."""
    entry = _get_table_entry(table_name)
    df = entry.active_df
    clean_df = df[df[AUDIT_COLUMN] == 1] if AUDIT_COLUMN in df.columns else df
    display_cols = [c for c in clean_df.columns if c != AUDIT_COLUMN]
    preview_df = clean_df[display_cols].head(50)
    records = []
    for _, row in preview_df.iterrows():
        rec = {}
        for col in display_cols:
            val = row[col]
            rec[col] = None if pd.isna(val) else (val.item() if hasattr(val, "item") else val)
        records.append(rec)
    return {"table_name": table_name, "columns": display_cols, "rows": records, "total_clean": len(clean_df)}


@router.get("/api/tables/{table_name}/assets")
def list_table_assets(table_name: str) -> Dict[str, Any]:
    """Lists all extracted embedded images/files for a TableEntry."""
    _get_table_entry(table_name)
    assets = state.asset_store.list_for_table(table_name)
    return {"table_name": table_name, "assets": assets, "count": len(assets)}


@router.get("/api/assets/{filename}")
def serve_extracted_asset(filename: str) -> Response:
    """Serves an extracted image/file by its `<table_name>_<cell>.<ext>` filename."""
    rec = state.asset_store.get(filename)
    if not rec:
        raise HTTPException(status_code=404, detail=f"Asset '{filename}' not found")
    return Response(
        content=rec.data,
        media_type=rec.media_type,
        headers={"Content-Disposition": f"inline; filename={rec.filename}"},
    )


@router.get("/api/tables/{table_name}/export")
def export_single_table_csv(table_name: str) -> StreamingResponse:
    """Streams all verified clean rows for a specific table as CSV."""
    entry = _get_table_entry(table_name)
    df = entry.active_df
    clean_df = df[df[AUDIT_COLUMN] == 1] if AUDIT_COLUMN in df.columns else df
    clean_df = strip_audit_column(clean_df)
    stream = io.StringIO()
    clean_df.to_csv(stream, index=False)
    stream.seek(0)
    return StreamingResponse(
        iter([stream.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={table_name}_clean.csv"},
    )


@router.get("/api/schema/export")
def export_full_mcp_schema() -> Dict[str, Any]:
    """Exports the complete multi-table MCP schema JSON including required fields, types, nulls, and relationships."""
    from engine.mcp_hub import _tool_get_table_schema
    schema_payload = _tool_get_table_schema(state)
    # Enrich each table's columns with is_required flag
    if "active_tables" in schema_payload:
        for tbl_info in schema_payload["active_tables"]:
            t_name = tbl_info.get("table_name")
            if t_name in state.tables:
                req_set = set(state.tables[t_name].required_columns)
                for col_info in tbl_info.get("columns", []):
                    col_info["is_required"] = col_info.get("name") in req_set
    return schema_payload


