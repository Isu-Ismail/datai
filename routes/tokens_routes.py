"""API / MCP token management and revoked-history cleanup routes."""

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from engine.auth_db import auth_db
from engine.server_auth import _require_admin, _require_user
from engine.server_models import CreateTokenRequest

router = APIRouter()


def prune_revoked_tokens(*, keep_latest: int = 0, label_prefix: Optional[str] = None) -> int:
    """Delete revoked API tokens, optionally preserving the newest `keep_latest` matching rows."""
    auth_db.init_schema()
    keep = max(0, int(keep_latest))
    with auth_db._conn_ctx() as conn:
        if label_prefix:
            like_pat = f"{label_prefix}%"
            if keep > 0:
                cur = conn.execute(
                    """
                    DELETE FROM api_tokens
                    WHERE revoked_at IS NOT NULL
                      AND label LIKE ?
                      AND id NOT IN (
                        SELECT id FROM api_tokens
                        WHERE revoked_at IS NOT NULL AND label LIKE ?
                        ORDER BY id DESC LIMIT ?
                      )
                    """,
                    (like_pat, like_pat, keep),
                )
            else:
                cur = conn.execute(
                    "DELETE FROM api_tokens WHERE revoked_at IS NOT NULL AND label LIKE ?",
                    (like_pat,),
                )
        else:
            if keep > 0:
                cur = conn.execute(
                    """
                    DELETE FROM api_tokens
                    WHERE revoked_at IS NOT NULL
                      AND id NOT IN (
                        SELECT id FROM api_tokens
                        WHERE revoked_at IS NOT NULL
                        ORDER BY id DESC LIMIT ?
                      )
                    """,
                    (keep,),
                )
            else:
                cur = conn.execute("DELETE FROM api_tokens WHERE revoked_at IS NOT NULL")
        return int(cur.rowcount or 0)


@router.get("/api/tokens")
def list_tokens_endpoint(request: Request, user_id: Optional[int] = None) -> Dict[str, Any]:
    user = _require_user(request)
    if user["role"] == "admin":
        return {"tokens": auth_db.list_api_tokens(user_id)}
    return {"tokens": auth_db.list_api_tokens(user["id"])}


@router.post("/api/tokens")
def create_token_endpoint(req: CreateTokenRequest, request: Request) -> Dict[str, Any]:
    admin_user = _require_admin(request)
    target_uid = req.target_user_id if req.target_user_id is not None else admin_user["id"]
    if not auth_db.get_user_by_id(target_uid):
        raise HTTPException(status_code=404, detail="Target user not found.")
    try:
        tok = auth_db.create_api_token(
            target_uid,
            label=req.label,
            scopes=req.scopes,
            allowed_profile_id=req.allowed_profile_id,
            expires_days=req.expires_days,
            profile_permissions=req.profile_permissions,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return tok


@router.post("/api/tokens/{token_id}/rotate")
def rotate_token_endpoint(token_id: int, request: Request) -> Dict[str, Any]:
    admin_user = _require_admin(request)
    try:
        return auth_db.rotate_api_token(token_id, admin_user["id"], is_admin=True)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=400 if isinstance(exc, ValueError) else 403, detail=str(exc))


@router.delete("/api/tokens/history")
def clear_revoked_tokens_endpoint(
    request: Request,
    keep_latest: int = Query(default=0, ge=0, le=100),
) -> Dict[str, Any]:
    """Clear revoked token history (never deletes active tokens)."""
    _require_admin(request)
    deleted = prune_revoked_tokens(keep_latest=keep_latest)
    return {"status": "cleared", "deleted": deleted, "keep_latest": keep_latest}


@router.delete("/api/tokens/{token_id}")
def revoke_token_endpoint(token_id: int, request: Request) -> Dict[str, Any]:
    admin_user = _require_admin(request)
    try:
        auth_db.revoke_api_token(token_id, admin_user["id"], is_admin=True)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=400 if isinstance(exc, ValueError) else 403, detail=str(exc))
    return {"status": "revoked", "token_id": token_id}
