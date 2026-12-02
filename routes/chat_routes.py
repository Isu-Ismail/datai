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
from typing import Any, Callable, Dict, List, Optional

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

@router.get("/api/agent/providers")
def list_agent_providers(request: Request) -> Dict[str, Any]:
    """Lists available built-in AI providers (user's DB keys) + server-side ACP CLIs."""
    user = _get_current_user(request)
    user_keys = ai_keys_store.list_keys(user["id"]) if user else []
    acp_agents = list_available_acp_agents()
    providers: List[Dict[str, Any]] = [
        {
            "id": "gemini",
            "name": "Google Gemini (Built-In Agent)",
            "kind": "builtin",
            "has_key": any(k["provider"] == "gemini" for k in user_keys),
        },
        {
            "id": "groq",
            "name": "Groq Llama 3.3 (Built-In Agent)",
            "kind": "builtin",
            "has_key": any(k["provider"] == "groq" for k in user_keys),
        },
    ]
    for a in acp_agents:
        providers.append({
            "id": a["id"],
            "name": a["name"],
            "kind": "acp",
            "has_key": True,
        })
    return {
        "providers": providers,
        "acp_agents": acp_agents,
        "active_profile": getattr(state, "active_profile_id", "memory"),
        "persistent_chat_enabled": getattr(state, "active_profile_id", "memory") != "memory",
    }


@router.post("/api/agent/acp")
def add_acp_connector_endpoint(req: AcpConnectorRequest, request: Request) -> Dict[str, Any]:
    if is_auth_enabled():
        _require_admin(request)
    try:
        created = register_acp_connector(req.id, req.name, req.command, req.args)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"connector": created, "acp_agents": list_available_acp_agents()}


@router.delete("/api/agent/acp/{connector_id}")
def delete_acp_connector_endpoint(connector_id: str, request: Request) -> Dict[str, Any]:
    if is_auth_enabled():
        _require_admin(request)
    if not delete_acp_connector(connector_id):
        raise HTTPException(status_code=404, detail="ACP connector not found.")
    return {"status": "deleted", "acp_agents": list_available_acp_agents()}


@router.get("/api/chat/sessions")
def list_chat_sessions_endpoint(request: Request) -> Dict[str, Any]:
    active_pid = getattr(state, "active_profile_id", "memory")
    if active_pid == "memory":
        return {"persistent": False, "sessions": []}
    user = _require_user(request) if is_auth_enabled() else {"id": 0, "role": "admin"}
    if is_auth_enabled() and not auth_db.can_access_profile(user["id"], active_pid, is_admin=(user["role"] == "admin")):
        raise HTTPException(status_code=403, detail="Access denied to this profile.")
    return {"persistent": True, "sessions": chat_store.list_sessions(active_pid, user["id"], allow_profile_shared=True)}


@router.post("/api/chat/sessions")
def create_chat_session_endpoint(req: CreateChatSessionRequest, request: Request) -> Dict[str, Any]:
    active_pid = getattr(state, "active_profile_id", "memory")
    if active_pid == "memory":
        raise HTTPException(status_code=400, detail="Chat history is only available in persistent profile mode.")
    user = _require_user(request) if is_auth_enabled() else {"id": 0, "role": "admin"}
    if is_auth_enabled() and not auth_db.can_access_profile(user["id"], active_pid, is_admin=(user["role"] == "admin")):
        raise HTTPException(status_code=403, detail="Access denied to this profile.")
    sess = chat_store.create_session(active_pid, user["id"], title=req.title, provider=req.provider)
    return {"session": sess}


@router.get("/api/chat/sessions/{session_id}")
def get_chat_session_endpoint(session_id: str, request: Request) -> Dict[str, Any]:
    active_pid = getattr(state, "active_profile_id", "memory")
    if active_pid == "memory":
        raise HTTPException(status_code=400, detail="Chat history is only available in persistent profile mode.")
    user = _require_user(request) if is_auth_enabled() else {"id": 0, "role": "admin"}
    if is_auth_enabled() and not auth_db.can_access_profile(user["id"], active_pid, is_admin=(user["role"] == "admin")):
        raise HTTPException(status_code=403, detail="Access denied to this profile.")
    sess = chat_store.get_session(active_pid, session_id, user["id"], allow_profile_shared=True)
    if not sess:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    return {"session": sess}


@router.delete("/api/chat/sessions/{session_id}")
def delete_chat_session_endpoint(session_id: str, request: Request) -> Dict[str, Any]:
    active_pid = getattr(state, "active_profile_id", "memory")
    if active_pid == "memory":
        raise HTTPException(status_code=400, detail="Chat history is only available in persistent profile mode.")
    user = _require_user(request) if is_auth_enabled() else {"id": 0, "role": "admin"}
    if is_auth_enabled() and not auth_db.can_access_profile(user["id"], active_pid, is_admin=(user["role"] == "admin")):
        raise HTTPException(status_code=403, detail="Access denied to this profile.")
    if not chat_store.delete_session(active_pid, session_id, user["id"], allow_profile_shared=True):
        raise HTTPException(status_code=404, detail="Chat session not found.")
    return {"status": "deleted", "session_id": session_id}


@router.post("/api/chat/attachments")
async def upload_chat_attachment_endpoint(request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    """Uploads an image or document (CSV, Excel, PDF, Word, text) for AI Analyst chat context."""
    active_pid = getattr(state, "active_profile_id", "memory")
    if active_pid != "memory" and is_auth_enabled():
        _require_user(request)
    raw = await file.read()
    if len(raw) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Attachment exceeds 20MB limit.")
    att = process_chat_attachment(file.filename or "file", raw, active_pid)
    return {"attachment": att}


def _extract_suggestions(text: str) -> tuple[str, List[str]]:
    """Extracts `<suggestions>[...]</suggestions>` JSON array from an AI reply and strips the tag."""
    if not text:
        return "", []
    m = re.search(r"<suggestions>\s*(\[.*?\])\s*</suggestions>", text, flags=re.DOTALL | re.IGNORECASE)
    if not m:
        return text, []
    cleaned = (text[:m.start()] + text[m.end():]).strip()
    try:
        parsed = json.loads(m.group(1))
        if isinstance(parsed, list):
            items = [str(x).strip() for x in parsed if str(x).strip()][:4]
            return cleaned, items
    except Exception:
        pass
    return cleaned, []


async def _execute_chat_turn(
    req: ChatRequest,
    request: Request,
    on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Shared execution core for both /api/chat and /api/chat/stream."""
    if not state.tables and (state.active_df is None or state.active_df.empty) and not req.attachments:
        return {
            "session_id": req.session_id,
            "insight": "No spreadsheet or table is currently loaded in this workspace. Upload a CSV/Excel file, attach a file in chat, or load the Demo Dataset first.",
            "sql": "",
            "tool_calls": [],
            "masked_sql": None,
            "airlock_enabled": state.airlock_enabled,
            "airlock_warnings": [],
            "latency": "1 ms",
            "latency_ms": 1,
            "provider_used": "System",
            "key_status": "valid",
            "input_tokens": 0,
            "output_tokens": 0,
            "data": [],
        }

    # Build live multi-table schema & sample context for the active profile/tables
    active_pid = getattr(state, "active_profile_id", "memory")
    ctx_lines: List[str] = [f"Active Profile: {active_pid} | Primary Table: {state.primary_table or 'clean_data'}"]
    for t_name, entry in state.tables.items():
        base_df = entry.active_df
        clean_df = base_df[base_df[AUDIT_COLUMN] == 1] if AUDIT_COLUMN in base_df.columns else base_df
        cols = [c for c in clean_df.columns if c != AUDIT_COLUMN]
        if state.airlock_enabled:
            masked_df = state.mask_vault.mask_dataframe(t_name, clean_df[cols])
            display_name = f"__airlock_{t_name}"
            sample_rows = masked_df.head(3).to_dict(orient="records")
        else:
            display_name = t_name
            sample_rows = clean_df[cols].head(3).to_dict(orient="records")
        ctx_lines.append(
            f"\n### Table `{display_name}` ({len(clean_df)} clean rows, {len(entry.raw_df)} total rows)\n"
            f"Columns: {', '.join(cols)}\n"
            f"Sample rows: {json.dumps(sample_rows, default=str)}"
        )
    rels = getattr(state, "custom_relationships", [])
    if rels:
        rel_strs = [f"{r['from_table']}.{r['from_col']} -> {r['to_table']}.{r['to_col']}" for r in rels]
        ctx_lines.append("\n### Relationships\n" + "\n".join(rel_strs))
    multi_table_context = "\n".join(ctx_lines)

    current_user = _get_current_user(request)
    if active_pid != "memory" and is_auth_enabled() and current_user is None:
        raise HTTPException(status_code=401, detail="Sign in required to chat in persistent profile mode.")

    user_id = current_user["id"] if current_user else 0
    user_role = current_user["role"] if current_user else "admin"
    if active_pid != "memory" and current_user:
        prof_role = auth_db.get_user_profile_role(user_id, active_pid, is_admin=(user_role == "admin"))
        can_edit = prof_role in ("admin", "owner", "editor")
    else:
        can_edit = True

    target_provider = req.provider or "gemini"
    session_id = req.session_id
    summary = ""
    recent_messages: List[Dict[str, Any]] = []

    if active_pid != "memory":
        if not session_id:
            sess = chat_store.create_session(active_pid, user_id, title="New Chat", provider=target_provider)
            session_id = sess["id"]
        else:
            win = chat_store.get_context_window(active_pid, session_id, user_id, keep_recent=10, allow_profile_shared=True)
            summary = win["summary"]
            recent_messages = win["recent_messages"]
        chat_store.append_message(
            active_pid,
            session_id,
            user_id,
            role="user",
            content=req.message,
            provider=target_provider,
            allow_profile_shared=True,
        )

    auth_ctx = {
        "user_id": user_id,
        "username": current_user["username"] if current_user else "anonymous",
        "role": user_role,
        "scopes": "read_write" if can_edit else "read_only",
        "allowed_profile_id": None if active_pid == "memory" else active_pid,
        "profile_permissions": {} if active_pid == "memory" else {active_pid: "read_write" if can_edit else "read_only"},
    }

    image_attachments = [a for a in (req.attachments or []) if a.get("kind") == "image"]
    doc_notes = [
        f"### Attached File: {a.get('filename', 'file')}\n{a.get('extracted_text', '')}"
        for a in (req.attachments or [])
        if a.get("kind") != "image" and a.get("extracted_text")
    ]
    effective_question = req.message
    if doc_notes:
        effective_question = f"{req.message}\n\n" + "\n\n".join(doc_notes)

    if target_provider.startswith("acp:"):
        if active_pid == "memory":
            raise HTTPException(status_code=400, detail="External ACP agents are only available in persistent profile mode.")
        # Issue a short-lived scoped token for the ACP subprocess -> /mcp
        temp_tok = auth_db.create_api_token(
            user_id,
            label=f"ACP Session ({active_pid})",
            scopes="read_write" if can_edit else "read_only",
            expires_days=1,
            profile_permissions={active_pid: "read_write" if can_edit else "read_only"},
        )
        base_url = str(request.base_url).rstrip("/")
        prompt_parts = [
            "Agent Execution Rules:\n"
            "- ONLY use the attached `datai` MCP tools (`get_table_schema`, `execute_duckdb_sql`, `push_dashboard_update`, `push_scratchpad_report`, etc.). "
            "NEVER run shell commands (`rg`, `Get-ChildItem`, etc.) or read local codebase/config files.\n"
            "- Batch your SQL: combine related metrics/breakdowns into 1-2 multi-CTE or conditional-aggregation DuckDB queries instead of many tiny queries.\n"
            "- Separate Dashboards: call `get_dashboard_components` once for rich KPI icons, up/down `delta` arrows, `insights.key_findings`, and chart/table types, then call `push_dashboard_update` with `mode: \"new\"` and `dashboard_name: \"<Name>\"`.\n"
            "- Separate Scratchpads: call `push_scratchpad_report` with `scratchpad_name: \"<Name>\"`, `title`, and `blocks`.",
            f"Dataset Context:\n{multi_table_context}",
        ]
        if summary:
            prompt_parts.append(f"Earlier Conversation Summary:\n{summary}")
        if recent_messages:
            hist = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in recent_messages[-6:])
            prompt_parts.append(f"Recent History:\n{hist}")
        prompt_parts.append(
            "At the very end of your final reply, include 2-3 short clickable follow-up prompts inside "
            '<suggestions>["Ask for an executive overview", "Compare top segments"]</suggestions>.'
        )
        prompt_parts.append(f"User Question: {effective_question}")
        try:
            result = await run_acp_prompt(
                provider_id=target_provider,
                prompt_text="\n\n".join(prompt_parts),
                profile_id=active_pid,
                mcp_url=f"{base_url}/mcp",
                mcp_bearer_token=temp_tok["token"],
                image_attachments=image_attachments,
                on_event=on_event,
            )
            # Capture exact MCP tools invoked by this ACP session token
            acts = auth_db.list_activity(user_id=user_id, limit=50)
            mcp_calls = [
                {"tool": a["tool_name"], "ok": a["status"] == "ok"}
                for a in reversed(acts)
                if a.get("token_id") == temp_tok["id"] and a.get("tool_name")
            ]
            if mcp_calls:
                result["tool_calls"] = mcp_calls
            if result.get("acp_session_id") and session_id:
                chat_store.set_acp_session_id(
                    active_pid, session_id, user_id, result["acp_session_id"], allow_profile_shared=True
                )
        finally:
            auth_db.revoke_api_token(temp_tok["id"], user_id, is_admin=True)
            from routes.tokens_routes import prune_revoked_tokens
            prune_revoked_tokens(keep_latest=10, label_prefix="ACP Session (")
    else:
        resolved_key = ai_keys_store.resolve_key(current_user["id"], target_provider) if current_user else None
        result = await asyncio.to_thread(
            run_builtin_agent,
            question=effective_question,
            provider=target_provider,
            api_key=resolved_key["api_key"] if resolved_key else None,
            model_name=resolved_key["model_name"] if resolved_key else None,
            schema_context=multi_table_context,
            summary=summary,
            recent_messages=recent_messages,
            state_obj=state,
            can_edit=can_edit,
            auth_ctx=auth_ctx,
            image_attachments=image_attachments,
            on_event=on_event,
        )

    cleaned_insight, suggestions = _extract_suggestions(result.get("insight", ""))
    if not suggestions and (state.tables or (state.active_df is not None and not state.active_df.empty)):
        suggestions = [
            "Give an executive overview",
            "Break down top categories",
            "Build a dashboard from this",
        ]

    if active_pid != "memory" and session_id:
        chat_store.append_message(
            active_pid,
            session_id,
            user_id,
            role="assistant",
            content=cleaned_insight,
            sql=result.get("sql") or None,
            tool_calls=result.get("tool_calls") or [],
            input_tokens=int(result.get("input_tokens") or 0),
            output_tokens=int(result.get("output_tokens") or 0),
            latency_ms=int(result.get("latency_ms") or 0),
            provider=target_provider,
            allow_profile_shared=True,
        )
        chat_store.maybe_compact_session(
            active_pid, session_id, user_id, threshold=16, keep_recent=10, allow_profile_shared=True
        )

    return {
        "session_id": session_id,
        "insight": cleaned_insight,
        "suggestions": suggestions,
        "sql": result.get("sql", ""),
        "tool_calls": result.get("tool_calls", []),
        "masked_sql": None,
        "airlock_enabled": state.airlock_enabled,
        "airlock_warnings": [],
        "latency": result.get("latency", "10 ms"),
        "latency_ms": int(result.get("latency_ms") or 0),
        "provider_used": result.get("provider_used", "datai Agent"),
        "key_status": result.get("key_status", "valid"),
        "input_tokens": int(result.get("input_tokens") or 0),
        "output_tokens": int(result.get("output_tokens") or 0),
        "data": result.get("data", []),
    }


@router.post("/api/chat")
async def chat_copilot(req: ChatRequest, request: Request) -> Dict[str, Any]:
    """Runs the built-in multi-step agent or external ACP agent against active DuckDB tables."""
    return await _execute_chat_turn(req, request)


@router.post("/api/chat/stream")
async def chat_copilot_stream(req: ChatRequest, request: Request) -> StreamingResponse:
    """Streams live thinking, tool calls, and text deltas as NDJSON events."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[Optional[Dict[str, Any]]] = asyncio.Queue()

    def _push_event(ev: Dict[str, Any]) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, ev)

    async def _runner() -> None:
        try:
            final_res = await _execute_chat_turn(req, request, on_event=_push_event)
            await queue.put({"type": "done", "result": final_res})
        except HTTPException as exc:
            await queue.put({"type": "error", "detail": str(exc.detail)})
        except Exception as exc:
            await queue.put({"type": "error", "detail": str(exc)})
        finally:
            await queue.put(None)

    async def _gen():
        task = asyncio.create_task(_runner())
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                if item is None:
                    break
                yield (json.dumps(item) + "\n").encode("utf-8")
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        _gen(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


