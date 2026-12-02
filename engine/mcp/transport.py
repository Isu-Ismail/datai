"""
WebSocket Manager, Airlock SQL Rewriting Helpers, and AI Permission Guardrails.
"""

import asyncio
import json
import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import WebSocket
import sqlglot
from sqlglot import exp

logger = logging.getLogger("datai-mcp-hub")

_PERM_RANK = {"read_only": 0, "read_write": 1, "full": 2}


class WebSocketManager:
    """Manages active browser WebSocket connections and broadcasts real-time events."""

    def __init__(self) -> None:
        self.active_connections: List[WebSocket] = []
        self.connection_meta: Dict[WebSocket, Dict[str, Any]] = {}
        self.mcp_activity_log: List[Dict[str, Any]] = []
        self.sse_sessions: Dict[str, asyncio.Queue[Optional[Dict[str, Any]]]] = {}
        self.main_loop: Optional[asyncio.AbstractEventLoop] = None

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.main_loop = loop

    async def connect(self, websocket: WebSocket, user_info: Optional[Dict[str, Any]] = None) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)
        if user_info:
            self.connection_meta[websocket] = {
                "user_id": int(user_info["id"]),
                "username": str(user_info.get("username") or ""),
                "is_admin": user_info.get("role") == "admin",
            }

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        self.connection_meta.pop(websocket, None)

    def _should_deliver(
        self,
        connection: WebSocket,
        target_user_id: Optional[int],
        target_profile_id: Optional[str],
    ) -> bool:
        meta = self.connection_meta.get(connection)
        if not meta:
            return True
        uid = meta["user_id"]
        is_admin = bool(meta.get("is_admin"))
        if target_profile_id == "memory":
            return target_user_id is None or uid == target_user_id
        if target_profile_id:
            if target_user_id is not None and uid == target_user_id:
                return True
            from engine.auth_db import auth_db
            from engine.workspace_context import workspace_registry
            active_pid = workspace_registry.get_user_active_profile(f"user:{uid}")
            return active_pid == target_profile_id and auth_db.can_access_profile(
                uid, target_profile_id, is_admin=is_admin
            )
        if target_user_id is not None:
            return uid == target_user_id or is_admin
        return True

    async def broadcast(
        self,
        event: str,
        data: Any = None,
        *,
        target_user_id: Optional[int] = None,
        target_profile_id: Optional[str] = None,
    ) -> None:
        """Broadcasts a JSON event to authorized, matching browser clients."""
        payload = json.dumps({"event": event, "data": data, "timestamp": int(time.time() * 1000)})
        stale: List[WebSocket] = []
        for connection in list(self.active_connections):
            if not self._should_deliver(connection, target_user_id, target_profile_id):
                continue
            try:
                await connection.send_text(payload)
            except Exception:
                stale.append(connection)
        for conn in stale:
            self.disconnect(conn)

    def broadcast_threadsafe(
        self,
        event: str,
        data: Any = None,
        *,
        target_user_id: Optional[int] = None,
        target_profile_id: Optional[str] = None,
    ) -> None:
        """Schedules a scoped broadcast safely from either an async handler or sync threadpool route."""
        if target_user_id is None:
            try:
                from engine.workspace_context import get_current_user_key
                uk = get_current_user_key()
                if uk.startswith("user:"):
                    target_user_id = int(uk.split(":", 1)[1])
            except Exception:
                pass
        if target_profile_id is None:
            try:
                from engine.server_state import state
                target_profile_id = getattr(state, "active_profile_id", None)
            except Exception:
                pass
        coro = self.broadcast(
            event,
            data,
            target_user_id=target_user_id,
            target_profile_id=target_profile_id,
        )
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(coro)
        except RuntimeError:
            if self.main_loop and not self.main_loop.is_closed():
                asyncio.run_coroutine_threadsafe(coro, self.main_loop)
            else:
                coro.close()

    def record_mcp_activity(
        self,
        tool: str,
        detail: str,
        latency_ms: int,
        status: str = "success",
        user_id: Optional[int] = None,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Logs an external MCP tool invocation and pushes it to the matching user/profile UI."""
        if user_id is None:
            try:
                from engine.workspace_context import get_current_user_key
                uk = get_current_user_key()
                if uk.startswith("user:"):
                    user_id = int(uk.split(":", 1)[1])
            except Exception:
                pass
        if profile_id is None:
            try:
                from engine.server_state import state
                profile_id = getattr(state, "active_profile_id", None)
            except Exception:
                pass
        entry = {
            "id": f"mcp_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}",
            "tool": tool,
            "detail": detail,
            "latency_ms": latency_ms,
            "status": status,
            "timestamp": time.strftime("%H:%M:%S"),
            "user_id": user_id,
            "profile_id": profile_id,
        }
        self.mcp_activity_log.insert(0, entry)
        self.mcp_activity_log = self.mcp_activity_log[:30]
        self.broadcast_threadsafe(
            "MCP_ACTIVITY",
            entry,
            target_user_id=user_id,
            target_profile_id=profile_id,
        )
        return entry


ws_manager = WebSocketManager()


def require_ai_permission(state_obj: Any, min_level: str) -> None:
    """Enforces server-side AI/MCP access level ('read_only' < 'read_write' < 'full')."""
    current = str(getattr(state_obj, "ai_permission", "read_only") or "read_only")
    if _PERM_RANK.get(current, 0) < _PERM_RANK.get(min_level, 0):
        raise PermissionError(
            f"AI/MCP permission denied: requires '{min_level}' access (current: '{current}'). "
            "Update AI Access Level in the Security Panel."
        )


def airlock_table_aliases(state_obj: Any) -> tuple[Dict[str, str], Dict[str, str]]:
    """Returns (forward_to_airlock, reverse_to_real) table name maps."""
    fwd: Dict[str, str] = {
        "data": "__airlock_data",
        "clean_data": "__airlock_clean_data",
        "df": "__airlock_clean_data",
    }
    rev: Dict[str, str] = {
        "__airlock_data": "data",
        "__airlock_clean_data": "clean_data",
    }
    for t_name in (getattr(state_obj, "tables", {}) or {}).keys():
        air_name = f"__airlock_{t_name}"
        fwd[t_name] = air_name
        rev[air_name] = t_name
    return fwd, rev


def rewrite_sql_tables_to_airlock(sql: str, forward_aliases: Dict[str, str]) -> str:
    """Rewrites physical table references to `__airlock_*` masked views via AST."""
    parsed = sqlglot.parse_one(sql, read="duckdb")
    cte_names = {cte.alias_or_name for cte in parsed.find_all(exp.CTE) if cte.alias_or_name}

    def _swap(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Table) and node.name not in cte_names:
            target = forward_aliases.get(node.name)
            if target:
                return exp.Table(
                    this=exp.to_identifier(target),
                    db=node.args.get("db"),
                    catalog=node.args.get("catalog"),
                    alias=node.args.get("alias"),
                )
        return node

    return parsed.transform(_swap).sql(dialect="duckdb")
