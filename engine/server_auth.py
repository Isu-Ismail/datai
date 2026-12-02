"""Authentication, Bearer token, and profile edit-access helpers."""

import os
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, Request, WebSocket
from engine.auth_db import auth_db, is_auth_enabled
from engine.server_state import state


def is_login_required() -> bool:
    """Return True when strict login-first gating is enforced across all APIs & UI."""
    if not is_auth_enabled():
        return False
    val = os.environ.get("DATAI_REQUIRE_LOGIN", "true").strip().lower()
    return val not in ("0", "false", "no", "off")


def get_ws_current_user(websocket: WebSocket) -> Optional[Dict[str, Any]]:
    """Resolve authenticated user for a WebSocket connection via cookie, header, or query token."""
    tok: Optional[str] = None
    auth_hdr = websocket.headers.get("authorization") or ""
    if auth_hdr.lower().startswith("bearer "):
        candidate = auth_hdr[7:].strip()
        if candidate.startswith("dts_"):
            tok = candidate
    if not tok:
        tok = websocket.cookies.get("datai_session")
    if not tok:
        q_tok = websocket.query_params.get("token")
        if q_tok and q_tok.startswith("dts_"):
            tok = q_tok
    if not tok:
        return None
    return auth_db.get_user_by_session(tok)

def _extract_session_token(request: Request) -> Optional[str]:
    auth_hdr = request.headers.get("Authorization") or ""
    if auth_hdr.lower().startswith("bearer "):
        tok = auth_hdr[7:].strip()
        if tok.startswith("dts_"):
            return tok
    return request.cookies.get("datai_session")


def _get_current_user(request: Request) -> Optional[Dict[str, Any]]:
    tok = _extract_session_token(request)
    if not tok:
        return None
    return auth_db.get_user_by_session(tok)


def _require_user(request: Request) -> Dict[str, Any]:
    user = _get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required. Please log in.")
    return user


def _require_admin(request: Request) -> Dict[str, Any]:
    user = _require_user(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin privileges required.")
    return user


def _verify_mcp_bearer(request: Request) -> Optional[Dict[str, Any]]:
    if not is_auth_enabled():
        return None
    auth_hdr = request.headers.get("Authorization") or ""
    if not auth_hdr.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing MCP Bearer token (Authorization: Bearer dtai_...).")
    raw_tok = auth_hdr[7:].strip()
    info = auth_db.verify_api_token(raw_tok)
    if not info:
        raise HTTPException(status_code=401, detail="Invalid, revoked, or expired MCP token.")
    return info


def _filter_profiles_for_user(all_profiles: List[Dict[str, Any]], user: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not is_auth_enabled():
        return [{**p, "role": "editor"} for p in all_profiles]
    if not user:
        return [{**p, "role": "editor"} for p in all_profiles if p.get("is_memory")]
    is_admin = user["role"] == "admin"
    allowed = auth_db.get_accessible_profile_ids(user["id"], is_admin=is_admin)
    out: List[Dict[str, Any]] = []
    for p in all_profiles:
        if p.get("is_memory"):
            out.append({**p, "role": "editor"})
        elif allowed is None or p["id"] in allowed:
            r = auth_db.get_user_profile_role(user["id"], p["id"], is_admin=is_admin) or "viewer"
            out.append({**p, "role": r})
    return out


def _require_profile_edit_access(request: Request) -> None:
    """Blocks data, mapping, upload, and airlock edits when the user only has 'viewer' access on a persistent profile."""
    if not is_auth_enabled():
        return
    active_pid = getattr(state, "active_profile_id", "memory")
    if active_pid == "memory":
        return
    user = _require_user(request)
    role = auth_db.get_user_profile_role(user["id"], active_pid, is_admin=(user["role"] == "admin"))
    if role not in ("admin", "owner", "editor"):
        raise HTTPException(
            status_code=403,
            detail="Read-only access: you do not have edit permissions on this profile.",
        )
