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

@router.post("/api/relationships")
def create_relationship(req: RelationshipRequest, request: Request) -> Dict[str, Any]:
    """Creates a verified (>=50% overlap) cross-table join link and syncs Airlock domains."""
    _require_profile_edit_access(request)
    _validate_relationship_request(req)
    key = _norm_rel_key(req.from_table, req.from_col, req.to_table, req.to_col)
    state.dismissed_relationships.discard(key)

    existing = [r for r in state.custom_relationships if _norm_rel_key(r["from_table"], r["from_col"], r["to_table"], r["to_col"]) == key]
    if not existing:
        state.custom_relationships.append({
            "id": f"manual:{uuid.uuid4().hex[:8]}",
            "from_table": req.from_table,
            "from_col": req.from_col,
            "to_table": req.to_table,
            "to_col": req.to_col,
        })
    if state.airlock_enabled:
        _sync_airlock_views()
    return {"relationships": _detect_relationships()}


@router.put("/api/relationships/{rel_id:path}")
def update_relationship(rel_id: str, req: RelationshipRequest) -> Dict[str, Any]:
    """Edits an existing auto or manual join link after verifying >=50% overlap."""
    _validate_relationship_request(req)
    # Remove old manual or dismiss old auto
    if rel_id.startswith("auto:"):
        for r in _detect_relationships():
            if r["id"] == rel_id:
                state.dismissed_relationships.add(_norm_rel_key(r["from_table"], r["from_col"], r["to_table"], r["to_col"]))
                break
    else:
        state.custom_relationships = [r for r in state.custom_relationships if r["id"] != rel_id]

    key = _norm_rel_key(req.from_table, req.from_col, req.to_table, req.to_col)
    state.dismissed_relationships.discard(key)
    state.custom_relationships.append({
        "id": rel_id if not rel_id.startswith("auto:") else f"manual:{uuid.uuid4().hex[:8]}",
        "from_table": req.from_table,
        "from_col": req.from_col,
        "to_table": req.to_table,
        "to_col": req.to_col,
    })
    if state.airlock_enabled:
        _sync_airlock_views()
    return {"relationships": _detect_relationships()}


@router.delete("/api/relationships/{rel_id:path}")
def delete_relationship(rel_id: str) -> Dict[str, Any]:
    """Deletes a manual link or dismisses an auto-detected link for the session."""
    if rel_id.startswith("auto:"):
        for r in _detect_relationships():
            if r["id"] == rel_id:
                state.dismissed_relationships.add(_norm_rel_key(r["from_table"], r["from_col"], r["to_table"], r["to_col"]))
                break
    else:
        state.custom_relationships = [r for r in state.custom_relationships if r["id"] != rel_id]
    if state.airlock_enabled:
        _sync_airlock_views()
    return {"relationships": _detect_relationships()}



@router.get("/api/tables/{table_name}/rows")
def get_visual_editor_rows(
    table_name: str,
    page: int = 0,
    page_size: int = 100,
    search: str = "",
    search_col: str = "__all__",
    filter_mode: str = "all",  # "all" | "nulls" | "invalid"
) -> Dict[str, Any]:
    entry = _get_table_entry(table_name)
    df = entry.active_df
    display_cols = [c for c in df.columns if c != AUDIT_COLUMN]
    safe_page = max(0, page)
    safe_size = max(1, min(100, page_size))

    where_clauses: List[str] = []
    params: List[Any] = []

    if filter_mode == "invalid" and AUDIT_COLUMN in df.columns:
        where_clauses.append(f'"{AUDIT_COLUMN}" = 0')
    elif filter_mode == "nulls" and display_cols:
        null_checks = " OR ".join(f'"{c}" IS NULL OR TRIM(CAST("{c}" AS VARCHAR)) = \'\'' for c in display_cols)
        where_clauses.append(f"({null_checks})")

    q = search.strip()
    if q:
        like_pat = f"%{q}%"
        if search_col != "__all__" and search_col in display_cols:
            where_clauses.append(f'CAST("{search_col}" AS VARCHAR) ILIKE ?')
            params.append(like_pat)
        elif display_cols:
            all_checks = " OR ".join(f'CAST("{c}" AS VARCHAR) ILIKE ?' for c in display_cols)
            where_clauses.append(f"({all_checks})")
            params.extend([like_pat] * len(display_cols))

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    count_row = duckdb_session.conn.execute(
        f'SELECT COUNT(*) FROM "{table_name}" {where_sql}', params
    ).fetchone()
    total_matching = int(count_row[0]) if count_row else 0

    col_select = ", ".join(f'"{c}"' for c in display_cols)
    audit_select = f', "{AUDIT_COLUMN}"' if AUDIT_COLUMN in df.columns else ""
    offset = safe_page * safe_size
    rows_res = duckdb_session.conn.execute(
        f'SELECT rowid AS _row_index, {col_select}{audit_select} FROM "{table_name}" {where_sql} LIMIT ? OFFSET ?',
        params + [safe_size, offset],
    ).df()

    records: List[Dict[str, Any]] = []
    for _, r in rows_res.iterrows():
        rec: Dict[str, Any] = {"_row_index": int(r["_row_index"])}
        if AUDIT_COLUMN in rows_res.columns:
            rec[AUDIT_COLUMN] = int(r[AUDIT_COLUMN]) if not pd.isna(r[AUDIT_COLUMN]) else 1
        for c in display_cols:
            val = r[c]
            rec[c] = None if pd.isna(val) else (val.item() if hasattr(val, "item") else val)
        records.append(rec)

    total_pages = max(1, (total_matching + safe_size - 1) // safe_size)
    return {
        "table_name": table_name,
        "columns": display_cols,
        "required_columns": list(entry.required_columns),
        "rows": records,
        "total_matching": total_matching,
        "total_rows": len(df),
        "page": safe_page,
        "page_size": safe_size,
        "total_pages": total_pages,
    }


@router.post("/api/tables/{table_name}/rows")
def add_visual_editor_row(table_name: str, req: VisualRowAddRequest, request: Request) -> Dict[str, Any]:
    _require_profile_edit_access(request)
    entry = _get_table_entry(table_name)
    display_cols = [c for c in entry.active_df.columns if c != AUDIT_COLUMN]
    # Reject unknown schema columns (cannot alter schema)
    new_row: Dict[str, Any] = {}
    for col in display_cols:
        val = req.values.get(col)
        new_row[col] = None if val == "" else val

    single_df = pd.DataFrame([new_row])
    base_no_audit = strip_audit_column(entry.active_df) if AUDIT_COLUMN in entry.active_df.columns else entry.active_df.copy()
    combined = pd.concat([base_no_audit, single_df], ignore_index=True)
    re_flagged = clean_and_flag_dataframe(combined, required_columns=entry.required_columns)
    record_table_commit(
        entry,
        author="User",
        summary="Added 1 row via Visual Editor",
        op_type="add_row",
        op_params={"values": new_row},
        new_df=re_flagged,
        new_req_cols=entry.required_columns,
    )
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "visual_editor_add", "table": table_name})
    return {"message": "Row added", "total_rows": len(re_flagged)}


@router.patch("/api/tables/{table_name}/rows/{row_index}")
def patch_visual_editor_row(table_name: str, row_index: int, req: VisualRowPatchRequest, request: Request) -> Dict[str, Any]:
    _require_profile_edit_access(request)
    entry = _get_table_entry(table_name)
    display_cols = set(c for c in entry.active_df.columns if c != AUDIT_COLUMN)
    filtered_updates = {k: v for k, v in req.updated_fields.items() if k in display_cols}
    if not filtered_updates:
        raise HTTPException(status_code=400, detail="No valid existing columns provided to update.")
    repair = RepairRecord(row_index=row_index, updated_fields=filtered_updates)
    return _apply_repairs_to_entry(entry, [repair])


