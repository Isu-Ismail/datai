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
    is_login_required, get_ws_current_user,
)

router = APIRouter()

@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Single application WebSocket for real-time bidirectional backend-to-UI sync."""
    ws_user = get_ws_current_user(websocket)
    if is_login_required() and not ws_user:
        await websocket.close(code=4401)
        return
    await ws_manager.connect(websocket, user_info=ws_user)
    try:
        while True:
            # Keep connection alive and handle client pings
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)


@router.get("/api/mcp/status")
def get_mcp_status(request: Request) -> Dict[str, Any]:
    """Returns live MCP server status, endpoint URLs, registered tools, and recent activity."""
    base_url = str(request.base_url).rstrip("/")
    return {
        "status": "online",
        "ws_connections": len(ws_manager.active_connections),
        "sse_url": f"{base_url}/mcp/sse",
        "http_url": f"{base_url}/mcp",
        "tools": [t["name"] for t in MCP_TOOLS],
        "activity_log": ws_manager.mcp_activity_log,
    }


@router.get("/mcp/sse")
async def mcp_sse_endpoint(request: Request) -> StreamingResponse:
    """Standard MCP SSE transport endpoint for external agents (Antigravity, Claude, Gemini CLI)."""
    _verify_mcp_bearer(request)
    session_id = uuid.uuid4().hex
    queue: asyncio.Queue[Optional[Dict[str, Any]]] = asyncio.Queue()
    ws_manager.sse_sessions[session_id] = queue

    async def event_stream():
        try:
            # First event tells the MCP client where to POST JSON-RPC messages
            yield f"event: endpoint\ndata: /mcp/messages?session_id={session_id}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    if msg is None:
                        break
                    yield f"event: message\ndata: {json.dumps(msg)}\n\n"
                except asyncio.TimeoutError:
                    # Keepalive comment
                    yield ": keepalive\n\n"
        finally:
            ws_manager.sse_sessions.pop(session_id, None)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _record_mcp_activity(
    tok_info: Optional[Dict[str, Any]],
    payload: Any,
    resp: Optional[Dict[str, Any]],
    elapsed_ms: int,
) -> None:
    if not isinstance(payload, dict):
        return
    method = str(payload.get("method") or "unknown")
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
    tool_name = str(params.get("name")) if method == "tools/call" and params.get("name") else None
    err_obj = resp.get("error") if isinstance(resp, dict) else None
    status = "error" if err_obj else "ok"
    err_msg = str(err_obj.get("message") if isinstance(err_obj, dict) else err_obj) if err_obj else None
    try:
        auth_db.log_activity(
            user_id=tok_info.get("user_id") if tok_info else None,
            username=(tok_info.get("username") if tok_info else None) or "anonymous",
            token_id=tok_info.get("token_id") if tok_info else None,
            token_label=tok_info.get("token_label") if tok_info else None,
            profile_id=getattr(state, "active_profile_id", "memory"),
            method=method,
            tool_name=tool_name,
            status=status,
            error_message=err_msg,
            duration_ms=elapsed_ms,
        )
    except Exception as exc:
        logger.warning("Failed to record MCP activity: %s", exc)


@router.post("/mcp/messages")
async def mcp_messages_endpoint(request: Request, session_id: str) -> Response:
    """Receives MCP JSON-RPC 2.0 requests for an active SSE session."""
    tok_info = _verify_mcp_bearer(request)
    queue = ws_manager.sse_sessions.get(session_id)
    if queue is None:
        raise HTTPException(status_code=404, detail="Invalid or expired MCP session_id")

    body = await request.json()
    t0 = time.perf_counter()
    from engine.workspace_context import workspace_registry
    mcp_uk = f"user:{tok_info['user_id']}" if tok_info and tok_info.get("user_id") else "anon"
    prof_override = tok_info.get("allowed_profile_id") if tok_info else None
    if not prof_override and tok_info and len(tok_info.get("profile_permissions") or {}) == 1:
        prof_override = next(iter(tok_info["profile_permissions"].keys()))
    ctx_tokens = workspace_registry.bind_context(mcp_uk, profile_id_override=prof_override)
    state.mcp_auth_context = tok_info  # type: ignore[attr-defined]
    try:
        resp = handle_mcp_jsonrpc(body, state)
    finally:
        state.mcp_auth_context = None  # type: ignore[attr-defined]
        workspace_registry.reset_context(ctx_tokens)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    _record_mcp_activity(tok_info, body, resp, elapsed_ms)
    if resp is not None:
        await queue.put(resp)

    return Response(status_code=202, content="Accepted")


@router.post("/mcp")
@router.post("/mcp/")
async def mcp_streamable_http(request: Request) -> Response:
    """Modern MCP Streamable HTTP transport endpoint (accepts direct JSON-RPC 2.0 POSTs)."""
    tok_info = _verify_mcp_bearer(request)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON-RPC payload"})

    from engine.workspace_context import workspace_registry
    mcp_uk = f"user:{tok_info['user_id']}" if tok_info and tok_info.get("user_id") else "anon"
    prof_override = tok_info.get("allowed_profile_id") if tok_info else None
    if not prof_override and tok_info and len(tok_info.get("profile_permissions") or {}) == 1:
        prof_override = next(iter(tok_info["profile_permissions"].keys()))
    ctx_tokens = workspace_registry.bind_context(mcp_uk, profile_id_override=prof_override)
    state.mcp_auth_context = tok_info  # type: ignore[attr-defined]
    try:
        if isinstance(body, list):
            responses = []
            for item in body:
                t0 = time.perf_counter()
                r = handle_mcp_jsonrpc(item, state)
                _record_mcp_activity(tok_info, item, r, int((time.perf_counter() - t0) * 1000))
                if r is not None:
                    responses.append(r)
            if not responses:
                return Response(status_code=202)
            return JSONResponse(content=responses)

        t0 = time.perf_counter()
        resp = handle_mcp_jsonrpc(body, state)
        _record_mcp_activity(tok_info, body, resp, int((time.perf_counter() - t0) * 1000))
        if resp is None:
            return Response(status_code=202)
        return JSONResponse(content=resp)
    finally:
        state.mcp_auth_context = None  # type: ignore[attr-defined]
        workspace_registry.reset_context(ctx_tokens)


@router.get("/mcp")
@router.get("/mcp/")
def mcp_discovery_info(request: Request) -> Dict[str, Any]:
    """Provides discovery metadata for GET /mcp probes."""
    base_url = str(request.base_url).rstrip("/")
    return {
        "status": "ok",
        "service": "datai-bi-mcp",
        "protocol": "mcp",
        "transports": {
            "streamable_http": f"{base_url}/mcp",
            "sse": f"{base_url}/mcp/sse",
        },
        "tools": [t["name"] for t in MCP_TOOLS],
    }


@router.api_route("/.well-known/oauth-protected-resource/{path:path}", methods=["GET", "POST", "OPTIONS"])
@router.api_route("/.well-known/oauth-protected-resource", methods=["GET", "POST", "OPTIONS"])
def oauth_probe_handler(path: str = ""):
    return {"status": "ok"}


