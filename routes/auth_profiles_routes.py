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
    is_login_required,
)

router = APIRouter()

@router.get("/api/auth/status")
def auth_status_endpoint(request: Request) -> Dict[str, Any]:
    return {
        "auth_enabled": is_auth_enabled(),
        "require_login": is_login_required(),
        "user": _get_current_user(request),
    }


@router.post("/api/auth/login")
def auth_login_endpoint(req: LoginRequest, response: Response) -> Dict[str, Any]:
    res = auth_db.authenticate_user(req.username, req.password)
    if not res:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    response.set_cookie(
        key="datai_session",
        value=res["session_token"],
        httponly=True,
        samesite="lax",
        max_age=7 * 24 * 3600,
    )
    return res


@router.post("/api/auth/logout")
def auth_logout_endpoint(request: Request, response: Response) -> Dict[str, Any]:
    tok = _extract_session_token(request)
    if tok:
        auth_db.logout_session(tok)
    response.delete_cookie("datai_session")
    return {"status": "logged_out"}


@router.post("/api/auth/change-password")
def auth_change_password_endpoint(req: ChangePasswordRequest, request: Request) -> Dict[str, Any]:
    user = _require_user(request)
    try:
        updated = auth_db.change_password(user["id"], req.old_password, req.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"user": updated}


# --- Per-User AI Keys (Strictly User-Owned; Admin Never Manages Other Users' AI Keys) ---

@router.get("/api/ai-keys")
def list_my_ai_keys(request: Request) -> Dict[str, Any]:
    user = _require_user(request)
    return {"keys": ai_keys_store.list_keys(user["id"])}


@router.post("/api/ai-keys")
def add_my_ai_key(req: AiKeyCreateRequest, request: Request) -> Dict[str, Any]:
    user = _require_user(request)
    try:
        created = ai_keys_store.add_key(
            user["id"],
            provider=req.provider,
            api_key=req.api_key,
            label=req.label,
            model_name=req.model_name,
            is_default=req.is_default,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"key": created}


@router.post("/api/ai-keys/{key_id}/default")
def set_default_my_ai_key(key_id: int, request: Request) -> Dict[str, Any]:
    user = _require_user(request)
    try:
        ai_keys_store.set_default_key(user["id"], key_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"status": "ok"}


@router.delete("/api/ai-keys/{key_id}")
def delete_my_ai_key(key_id: int, request: Request) -> Dict[str, Any]:
    user = _require_user(request)
    try:
        ai_keys_store.delete_key(user["id"], key_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"status": "deleted", "key_id": key_id}


@router.get("/api/activity")
def list_activity_endpoint(request: Request, user_id: Optional[int] = None, limit: int = 100) -> Dict[str, Any]:
    user = _require_user(request)
    if user["role"] == "admin":
        return {"activities": auth_db.list_activity(user_id=user_id, limit=limit)}
    return {"activities": auth_db.list_activity(user_id=user["id"], limit=limit)}


@router.get("/api/admin/backup")
def admin_backup_data_endpoint(request: Request) -> StreamingResponse:
    import tempfile
    _require_admin(request)
    from engine.workspace_context import workspace_registry
    workspace_registry.close_all_profile_connections()
    data_root = get_data_root()
    active_pid = getattr(state, "active_profile_id", "memory")
    if active_pid != "memory":
        _persist_active_profile()
        _activate_profile_internal("memory")
    buf = io.BytesIO()
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_snapshot = Path(tmp_dir) / "app.db"
            auth_db.backup_db_to_path(db_snapshot)
            with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(db_snapshot, arcname="app.db")
                if data_root.exists():
                    for file_path in data_root.rglob("*"):
                        if not file_path.is_file():
                            continue
                        rel = file_path.relative_to(data_root)
                        if rel.name.startswith("app.db"):
                            continue
                        zf.write(file_path, arcname=rel.as_posix())
    finally:
        if active_pid != "memory":
            _activate_profile_internal(active_pid)
    buf.seek(0)
    ts = time.strftime("%Y%m%d-%H%M%S")
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="datai-backup-{ts}.zip"'},
    )


@router.get("/api/admin/users")
def admin_list_users_endpoint(request: Request) -> Dict[str, Any]:
    _require_admin(request)
    return {"users": auth_db.list_users()}


@router.post("/api/admin/users")
def admin_create_user_endpoint(req: AdminCreateUserRequest, request: Request) -> Dict[str, Any]:
    _require_admin(request)
    try:
        u = auth_db.create_user(req.username, req.password, role=req.role, profile_limit=req.profile_limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"user": u}


@router.patch("/api/admin/users/{user_id}")
def admin_update_user_endpoint(user_id: int, req: AdminUpdateUserRequest, request: Request) -> Dict[str, Any]:
    _require_admin(request)
    try:
        u = auth_db.update_user(user_id, role=req.role, profile_limit=req.profile_limit, is_active=req.is_active)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"user": u}


@router.post("/api/admin/profiles/assign")
def admin_assign_profile_user(req: AssignProfileUserRequest, request: Request) -> Dict[str, Any]:
    _require_admin(request)
    try:
        auth_db.assign_user_to_profile(req.profile_id, req.user_id, role=req.role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": "assigned", "meta": auth_db.get_profile_meta(req.profile_id)}


# --- Multi-Profile & Multi-Dashboard Endpoints ---


@router.get("/api/profiles")
def list_profiles_endpoint(request: Request) -> Dict[str, Any]:
    user = _get_current_user(request)
    all_p = state.profile_manager.list_profiles(state.active_profile_id)
    visible = _filter_profiles_for_user(all_p, user)
    return {
        "active_profile": state.active_profile_id,
        "profiles": visible,
    }


@router.post("/api/profiles")
def create_profile_endpoint(req: ProfileCreateRequest, request: Request) -> Dict[str, Any]:
    user = _require_user(request) if is_auth_enabled() else None
    try:
        created = state.profile_manager.create_profile(req.name)
        if user is not None:
            try:
                auth_db.register_profile(created["id"], req.name.strip(), user["id"], user["username"])
            except PermissionError as exc:
                state.profile_manager.delete_profile(created["id"])
                raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _activate_profile_internal(created["id"])
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "profile_switch", "profile": created["id"]})
    all_p = state.profile_manager.list_profiles(state.active_profile_id)
    return {
        "active_profile": state.active_profile_id,
        "profile": created,
        "profiles": _filter_profiles_for_user(all_p, user),
    }


@router.post("/api/profiles/join")
def join_profile_endpoint(req: JoinProfileRequest, request: Request) -> Dict[str, Any]:
    user = _require_user(request)
    try:
        joined = auth_db.join_profile_by_invite(user["id"], req.invite_code)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    _activate_profile_internal(joined["profile_id"])
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "profile_switch", "profile": joined["profile_id"]})
    all_p = state.profile_manager.list_profiles(state.active_profile_id)
    return {
        "active_profile": state.active_profile_id,
        "joined": joined,
        "profiles": _filter_profiles_for_user(all_p, user),
    }


@router.get("/api/profiles/{profile_id}/meta")
def get_profile_meta_endpoint(profile_id: str, request: Request) -> Dict[str, Any]:
    user = _require_user(request)
    is_admin = user["role"] == "admin"
    if not auth_db.can_access_profile(user["id"], profile_id, is_admin=is_admin):
        raise HTTPException(status_code=403, detail="Access denied to this profile.")
    meta = auth_db.get_profile_meta(profile_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Profile metadata not found.")
    meta["my_role"] = auth_db.get_user_profile_role(user["id"], profile_id, is_admin=is_admin) or "viewer"
    return meta


@router.post("/api/profiles/{profile_id}/invite")
def regenerate_profile_invite_endpoint(
    profile_id: str,
    request: Request,
    req: Optional[InviteConfigRequest] = None,
) -> Dict[str, Any]:
    user = _require_user(request)
    role = auth_db.get_user_profile_role(user["id"], profile_id, is_admin=(user["role"] == "admin"))
    if role not in ("admin", "owner"):
        raise HTTPException(status_code=403, detail="Only the profile owner or an admin can manage invite links.")
    invite_role = req.invite_role if req is not None else "editor"
    try:
        res = auth_db.regenerate_invite_code(profile_id, invite_role=invite_role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"profile_id": profile_id, **res}


@router.patch("/api/profiles/{profile_id}/members/{member_user_id}")
def update_profile_member_role_endpoint(
    profile_id: str,
    member_user_id: int,
    req: UpdateMemberRoleRequest,
    request: Request,
) -> Dict[str, Any]:
    user = _require_user(request)
    caller_role = auth_db.get_user_profile_role(user["id"], profile_id, is_admin=(user["role"] == "admin"))
    if caller_role not in ("admin", "owner"):
        raise HTTPException(status_code=403, detail="Only the profile owner or an admin can change member permissions.")
    try:
        auth_db.assign_user_to_profile(profile_id, member_user_id, role=req.role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": "updated", "meta": auth_db.get_profile_meta(profile_id)}


@router.post("/api/profiles/{profile_id}/activate")
def activate_profile_endpoint(profile_id: str, request: Request) -> Dict[str, Any]:
    user: Optional[Dict[str, Any]] = None
    if profile_id != "memory" and is_auth_enabled():
        user = _require_user(request)
        if not auth_db.can_access_profile(user["id"], profile_id, is_admin=(user["role"] == "admin")):
            raise HTTPException(status_code=403, detail="You do not have access to this profile.")
    else:
        user = _get_current_user(request)
    try:
        info = _activate_profile_internal(profile_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "profile_switch", "profile": profile_id})
    all_p = state.profile_manager.list_profiles(state.active_profile_id)
    return {
        "active_profile": state.active_profile_id,
        "profile": info,
        "profiles": _filter_profiles_for_user(all_p, user),
    }


@router.delete("/api/profiles/{profile_id}")
def delete_profile_endpoint(profile_id: str, request: Request) -> Dict[str, Any]:
    user: Optional[Dict[str, Any]] = None
    if profile_id != "memory" and is_auth_enabled():
        user = _require_user(request)
        if not auth_db.can_access_profile(user["id"], profile_id, is_admin=(user["role"] == "admin")):
            raise HTTPException(status_code=403, detail="You do not have access to delete this profile.")
    if state.active_profile_id == profile_id:
        _activate_profile_internal("memory")
    from engine.workspace_context import workspace_registry
    workspace_registry.drop_profile_runtime(profile_id)
    try:
        state.profile_manager.delete_profile(profile_id)
        auth_db.delete_profile_meta(profile_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "profile_deleted", "profile": profile_id})
    all_p = state.profile_manager.list_profiles(state.active_profile_id)
    return {
        "active_profile": state.active_profile_id,
        "profiles": _filter_profiles_for_user(all_p, user),
    }


@router.get("/api/dashboards")
def list_dashboards_endpoint() -> Dict[str, Any]:
    return {
        "active_dashboard_id": state.active_dashboard_id,
        "dashboards": state.profile_manager.list_dashboards(
            state.active_profile_id, state.active_dashboard_id, state.custom_dashboard, state.memory_dashboards
        ),
    }


@router.post("/api/dashboards")
def save_named_dashboard_endpoint(req: DashboardSaveNamedRequest) -> Dict[str, Any]:
    cfg = req.config if req.config is not None else (state.custom_dashboard or {"title": req.name, "is_empty": True, "metrics": [], "charts": []})
    if "title" not in cfg or not cfg["title"]:
        cfg["title"] = req.name
    dash_id = state.profile_manager.save_named_dashboard(
        state.active_profile_id, req.name, cfg, state.memory_dashboards
    )
    state.active_dashboard_id = dash_id
    state.custom_dashboard = cfg
    _persist_active_profile()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "dashboard_saved", "dashboard_id": dash_id})
    return {
        "active_dashboard_id": dash_id,
        "dashboards": state.profile_manager.list_dashboards(
            state.active_profile_id, state.active_dashboard_id, state.custom_dashboard, state.memory_dashboards
        ),
    }


@router.post("/api/dashboards/{dash_id}/activate")
def activate_dashboard_endpoint(dash_id: str) -> Dict[str, Any]:
    try:
        cfg = state.profile_manager.load_named_dashboard(
            state.active_profile_id, dash_id, state.memory_dashboards
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    state.active_dashboard_id = dash_id
    state.custom_dashboard = cfg
    _persist_active_profile()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "dashboard_switch", "dashboard_id": dash_id})
    return {
        "active_dashboard_id": dash_id,
        "dashboards": state.profile_manager.list_dashboards(
            state.active_profile_id, state.active_dashboard_id, state.custom_dashboard, state.memory_dashboards
        ),
    }


@router.delete("/api/dashboards/{dash_id}")
def delete_dashboard_endpoint(dash_id: str) -> Dict[str, Any]:
    try:
        state.profile_manager.delete_named_dashboard(
            state.active_profile_id, dash_id, state.memory_dashboards
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if state.active_dashboard_id == dash_id:
        state.active_dashboard_id = "__empty__"
        state.custom_dashboard = {"title": "datai Dashboard", "is_empty": True, "metrics": [], "charts": []}
    _persist_active_profile()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "dashboard_deleted", "dashboard_id": dash_id})
    remaining = state.profile_manager.list_dashboards(
        state.active_profile_id, state.active_dashboard_id, state.custom_dashboard, state.memory_dashboards
    )
    return {"active_dashboard_id": state.active_dashboard_id, "dashboards": remaining}


# --- Visual Table Editor (Paginated Streaming 100 rows, Search, Null Filter, Edit/Add Row) ---

