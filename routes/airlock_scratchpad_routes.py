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

@router.get("/api/airlock/status")
def get_airlock_status() -> Dict[str, Any]:
    """Returns Privacy Airlock status and per-table column masking rules."""
    return _build_airlock_status_payload()


@router.post("/api/airlock/toggle")
def toggle_airlock(req: AirlockToggleRequest, request: Request) -> Dict[str, Any]:
    """Toggles Privacy Airlock Mode ON/OFF and syncs DuckDB masked views."""
    _require_profile_edit_access(request)
    state.airlock_enabled = bool(req.enabled)
    _sync_airlock_views()
    _persist_active_profile()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "airlock", "enabled": state.airlock_enabled})
    return _build_airlock_status_payload()


@router.post("/api/airlock/rules")
def update_airlock_rule(req: AirlockRuleRequest, request: Request) -> Dict[str, Any]:
    """Updates masking strategy/domain for a specific column and refreshes DuckDB view."""
    _require_profile_edit_access(request)
    if req.table_name not in state.tables:
        raise HTTPException(status_code=404, detail=f"Table '{req.table_name}' not found")
    entry = state.tables[req.table_name]
    if req.column not in entry.active_df.columns:
        raise HTTPException(status_code=400, detail=f"Column '{req.column}' not found in '{req.table_name}'")
    state.mask_vault.update_column_rule(req.table_name, req.column, req.strategy, req.domain)
    _sync_airlock_views()
    _persist_active_profile()
    return _build_airlock_status_payload()


@router.post("/api/airlock/money-scale")
def update_airlock_money_scale(req: AirlockMoneyScaleRequest, request: Request) -> Dict[str, Any]:
    """Sets the shared positive non-zero scale factor k for all money-masked columns."""
    _require_profile_edit_access(request)
    try:
        state.mask_vault.set_money_scale(req.scale)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _sync_airlock_views()
    _persist_active_profile()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "airlock_money_scale", "scale": state.mask_vault.money_scale})
    return _build_airlock_status_payload()


@router.post("/api/security/permission")
def update_security_permission(req: SecurityPermissionRequest, request: Request) -> Dict[str, Any]:
    """Sets the AI / MCP access guardrail ('read_only', 'read_write', or 'full')."""
    _require_profile_edit_access(request)
    if req.permission not in ("read_only", "read_write", "full"):
        raise HTTPException(status_code=400, detail="Permission must be 'read_only', 'read_write', or 'full'.")
    state.ai_permission = req.permission
    _persist_active_profile()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "security_permission", "permission": state.ai_permission})
    return _build_airlock_status_payload()


@router.post("/api/airlock/rehydrate-sql")
def rehydrate_airlock_sql(req: AirlockRehydrateRequest) -> Dict[str, Any]:
    """Rehydrates external masked SQL back to real literals using AST transformation."""
    rev_aliases = {f"__airlock_{t}": t for t in state.tables.keys()}
    rev_aliases.update({"__airlock_data": "data", "__airlock_clean_data": "clean_data"})
    res = rehydrate_sql(req.sql, state.mask_vault, table_aliases=rev_aliases)
    return {
        "rehydrated_sql": res.rehydrated_sql,
        "replacements_count": res.replacements_count,
        "warnings": res.warnings,
    }


@router.get("/api/airlock/export-bundle")
def export_airlock_bundle() -> StreamingResponse:
    """Exports a .zip containing masked Excel workbook (all tables) + mask.config.json."""
    if not state.tables:
        raise HTTPException(status_code=400, detail="No tables loaded to export.")
    import json as _json

    xlsx_buf = io.BytesIO()
    with pd.ExcelWriter(xlsx_buf, engine="openpyxl") as writer:
        for t_name, entry in state.tables.items():
            clean_df = strip_audit_column(entry.active_df) if AUDIT_COLUMN in entry.active_df.columns else entry.active_df
            masked_df = state.mask_vault.mask_dataframe(t_name, clean_df)
            masked_df.to_excel(writer, sheet_name=t_name[:31], index=False)
    xlsx_buf.seek(0)

    config_json = _json.dumps(state.mask_vault.export_mask_config(), indent=2)
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("masked_workbook.xlsx", xlsx_buf.getvalue())
        zf.writestr("mask.config.json", config_json)
    zip_buf.seek(0)
    return StreamingResponse(
        iter([zip_buf.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=datai_airlock_bundle.zip"},
    )



@router.get("/api/scratchpad")
def get_scratchpad() -> Dict[str, Any]:
    """Returns Scratchpad blocks with locally rehydrated & executed table previews."""
    return render_scratchpad_preview(
        state.scratchpad_doc,
        execute_fn=lambda sql: execute_query(sql, enforce_audit_filter=False),
        mask_vault=state.mask_vault,
        airlock_enabled=state.airlock_enabled,
        rev_aliases=_scratchpad_rev_aliases(),
    )


@router.post("/api/scratchpad")
def save_scratchpad(req: ScratchpadSaveRequest) -> Dict[str, Any]:
    """Updates Scratchpad title and blocks from the UI."""
    blocks = [
        ScratchpadBlock(
            id=b.id or f"blk_{idx}_{uuid.uuid4().hex[:6]}",
            type=b.type if b.type in ("heading", "text", "table_sql") else "text",  # type: ignore[arg-type]
            title=b.title,
            content=b.content,
            sheet_name=b.sheet_name,
        )
        for idx, b in enumerate(req.blocks, start=1)
    ]
    state.scratchpad_doc = ScratchpadDocument(title=req.title or "datai Report", blocks=blocks)
    from engine.scratchpad_store import save_named_scratchpad
    p_dir = (
        state.profile_manager._profile_dir(state.active_profile_id)
        if state.active_profile_id != "memory"
        else None
    )
    save_named_scratchpad(
        state.active_profile_id,
        p_dir,
        state.active_scratchpad_id or "default",
        state.scratchpad_doc.to_dict(),
        state.memory_scratchpads,
    )
    _persist_active_profile()
    return get_scratchpad()


@router.get("/api/scratchpads")
def list_scratchpads_endpoint() -> Dict[str, Any]:
    from engine.scratchpad_store import list_scratchpads
    p_dir = (
        state.profile_manager._profile_dir(state.active_profile_id)
        if state.active_profile_id != "memory"
        else None
    )
    return {
        "active_scratchpad_id": state.active_scratchpad_id,
        "scratchpads": list_scratchpads(
            state.active_profile_id,
            p_dir,
            state.active_scratchpad_id,
            state.scratchpad_doc.to_dict(),
            state.memory_scratchpads,
        ),
    }


@router.post("/api/scratchpads")
def save_named_scratchpad_endpoint(req: ScratchpadSaveNamedRequest) -> Dict[str, Any]:
    from engine.scratchpad_store import list_scratchpads, save_named_scratchpad
    if req.blocks is not None:
        blocks = [
            ScratchpadBlock(
                id=b.id or f"blk_{idx}_{uuid.uuid4().hex[:6]}",
                type=b.type if b.type in ("heading", "text", "table_sql") else "text",  # type: ignore[arg-type]
                title=b.title,
                content=b.content,
                sheet_name=b.sheet_name,
            )
            for idx, b in enumerate(req.blocks, start=1)
        ]
        state.scratchpad_doc = ScratchpadDocument(
            title=req.title or req.name or "datai Report",
            blocks=blocks,
        )
    elif req.title:
        state.scratchpad_doc.title = req.title
    elif not state.scratchpad_doc.title:
        state.scratchpad_doc.title = req.name

    p_dir = (
        state.profile_manager._profile_dir(state.active_profile_id)
        if state.active_profile_id != "memory"
        else None
    )
    sp_id = save_named_scratchpad(
        state.active_profile_id,
        p_dir,
        req.name,
        state.scratchpad_doc.to_dict(),
        state.memory_scratchpads,
    )
    state.active_scratchpad_id = sp_id
    _persist_active_profile()
    ws_manager.broadcast_threadsafe("SCRATCHPAD_UPDATED", {"source": "scratchpad_saved", "scratchpad_id": sp_id})
    return {
        **get_scratchpad(),
        "active_scratchpad_id": sp_id,
        "scratchpads": list_scratchpads(
            state.active_profile_id,
            p_dir,
            sp_id,
            state.scratchpad_doc.to_dict(),
            state.memory_scratchpads,
        ),
    }


@router.post("/api/scratchpads/{sp_id}/activate")
def activate_scratchpad_endpoint(sp_id: str) -> Dict[str, Any]:
    from engine.scratchpad_store import list_scratchpads, load_named_scratchpad, sanitize_scratchpad_id
    p_dir = (
        state.profile_manager._profile_dir(state.active_profile_id)
        if state.active_profile_id != "memory"
        else None
    )
    try:
        cfg = load_named_scratchpad(state.active_profile_id, p_dir, sp_id, state.memory_scratchpads)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    blocks = [ScratchpadBlock(**b) for b in cfg.get("blocks", [])]
    state.scratchpad_doc = ScratchpadDocument(title=cfg.get("title", "datai Report"), blocks=blocks)
    clean_id = sanitize_scratchpad_id(sp_id)
    state.active_scratchpad_id = clean_id
    _persist_active_profile()
    ws_manager.broadcast_threadsafe("SCRATCHPAD_UPDATED", {"source": "scratchpad_switch", "scratchpad_id": clean_id})
    return {
        **get_scratchpad(),
        "active_scratchpad_id": clean_id,
        "scratchpads": list_scratchpads(
            state.active_profile_id,
            p_dir,
            clean_id,
            state.scratchpad_doc.to_dict(),
            state.memory_scratchpads,
        ),
    }


@router.delete("/api/scratchpads/{sp_id}")
def delete_scratchpad_endpoint(sp_id: str) -> Dict[str, Any]:
    from engine.scratchpad_store import delete_named_scratchpad, list_scratchpads, load_named_scratchpad, sanitize_scratchpad_id
    p_dir = (
        state.profile_manager._profile_dir(state.active_profile_id)
        if state.active_profile_id != "memory"
        else None
    )
    clean_id = sanitize_scratchpad_id(sp_id)
    delete_named_scratchpad(state.active_profile_id, p_dir, clean_id, state.memory_scratchpads)
    remaining = list_scratchpads(
        state.active_profile_id,
        p_dir,
        state.active_scratchpad_id,
        state.scratchpad_doc.to_dict(),
        state.memory_scratchpads,
    )
    if state.active_scratchpad_id == clean_id:
        if remaining:
            next_id = remaining[0]["id"]
            cfg = load_named_scratchpad(state.active_profile_id, p_dir, next_id, state.memory_scratchpads)
            blocks = [ScratchpadBlock(**b) for b in cfg.get("blocks", [])]
            state.scratchpad_doc = ScratchpadDocument(title=cfg.get("title", "datai Report"), blocks=blocks)
            state.active_scratchpad_id = next_id
        else:
            state.active_scratchpad_id = "default"
            state.scratchpad_doc = ScratchpadDocument()
    _persist_active_profile()
    ws_manager.broadcast_threadsafe("SCRATCHPAD_UPDATED", {"source": "scratchpad_deleted", "scratchpad_id": clean_id})
    return {
        **get_scratchpad(),
        "active_scratchpad_id": state.active_scratchpad_id,
        "scratchpads": list_scratchpads(
            state.active_profile_id,
            p_dir,
            state.active_scratchpad_id,
            state.scratchpad_doc.to_dict(),
            state.memory_scratchpads,
        ),
    }


@router.delete("/api/scratchpad")
def clear_scratchpad() -> Dict[str, Any]:
    """Clears all Scratchpad blocks."""
    state.scratchpad_doc = ScratchpadDocument()
    return get_scratchpad()


@router.post("/api/scratchpad/export")
def export_scratchpad(req: ScratchpadExportRequest) -> StreamingResponse:
    """Writes the Scratchpad to .xlsx (same_sheet or separate_sheets) or .zip with linked images."""
    if not state.scratchpad_doc.blocks:
        raise HTTPException(status_code=400, detail="Scratchpad is empty. Add a heading or table first.")
    layout = "separate_sheets" if req.layout == "separate_sheets" else "same_sheet"
    try:
        out_bytes, media_type, filename = export_scratchpad_workbook(
            state.scratchpad_doc,
            execute_fn=lambda sql: execute_query(sql, enforce_audit_filter=False),
            asset_store=state.asset_store,
            layout=layout,  # type: ignore[arg-type]
            include_assets=req.include_assets,
            image_mode=req.image_mode if req.image_mode in ("link", "embed", "placeholder") else None,  # type: ignore[arg-type]
            mask_vault=state.mask_vault,
            airlock_enabled=state.airlock_enabled,
            rev_aliases=_scratchpad_rev_aliases(),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to export Scratchpad: {str(exc)}")

    return StreamingResponse(
        iter([out_bytes]),
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# --- Auth & Access Control Helpers ---

