"""
Per-profile SQLite chat session & message store (`data/profiles/<profile_id>/chats.db`).
Stateless in `memory` mode; persistent & user-isolated in profile mode.
"""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional

from engine.profiles import get_profiles_root


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_profile_chats_db_path(profile_id: str) -> Path:
    return get_profiles_root() / profile_id / "chats.db"


class ProfileChatStore:
    """Stores chat_sessions and chat_messages inside `<profiles_root>/<profile_id>/chats.db`."""

    @contextmanager
    def _conn_ctx(self, profile_id: str) -> Iterator[sqlite3.Connection]:
        if not profile_id or profile_id == "memory":
            raise ValueError("Chat persistence is only available in persistent profile mode.")
        db_path = get_profile_chats_db_path(profile_id)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self, profile_id: str) -> None:
        if not profile_id or profile_id == "memory":
            return
        with self._conn_ctx(profile_id) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS chat_sessions (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    provider TEXT NOT NULL DEFAULT 'gemini',
                    acp_session_id TEXT,
                    summary TEXT NOT NULL DEFAULT '',
                    total_input_tokens INTEGER NOT NULL DEFAULT 0,
                    total_output_tokens INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chat_sessions_uid ON chat_sessions(user_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    sql TEXT,
                    tool_calls_json TEXT,
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    latency_ms INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chat_messages_sid ON chat_messages(session_id, id ASC);
                """
            )

    def create_session(
        self,
        profile_id: str,
        user_id: int,
        title: str = "New Chat",
        provider: str = "gemini",
    ) -> Dict[str, Any]:
        self.init_schema(profile_id)
        sid = f"chat_{uuid.uuid4().hex[:12]}"
        now = _now_iso()
        clean_title = (title or "New Chat").strip()[:80] or "New Chat"
        with self._conn_ctx(profile_id) as conn:
            conn.execute(
                """
                INSERT INTO chat_sessions (id, user_id, title, provider, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (sid, user_id, clean_title, provider, now, now),
            )
            row = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (sid,)).fetchone()
            return dict(row)

    def list_sessions(
        self,
        profile_id: str,
        user_id: int,
        limit: int = 50,
        allow_profile_shared: bool = False,
    ) -> List[Dict[str, Any]]:
        if not profile_id or profile_id == "memory":
            return []
        self.init_schema(profile_id)
        safe_limit = max(1, min(int(limit), 100))
        with self._conn_ctx(profile_id) as conn:
            if allow_profile_shared:
                rows = conn.execute(
                    """
                    SELECT s.*, (SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id) AS message_count
                    FROM chat_sessions s
                    ORDER BY s.updated_at DESC
                    LIMIT ?
                    """,
                    (safe_limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT s.*, (SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id) AS message_count
                    FROM chat_sessions s
                    WHERE s.user_id = ?
                    ORDER BY s.updated_at DESC
                    LIMIT ?
                    """,
                    (user_id, safe_limit),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_session(
        self,
        profile_id: str,
        session_id: str,
        user_id: int,
        allow_profile_shared: bool = False,
    ) -> Optional[Dict[str, Any]]:
        if not profile_id or profile_id == "memory":
            return None
        self.init_schema(profile_id)
        with self._conn_ctx(profile_id) as conn:
            if allow_profile_shared:
                row = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM chat_sessions WHERE id = ? AND user_id = ?",
                    (session_id, user_id),
                ).fetchone()
            if not row:
                return None
            msgs = conn.execute(
                "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            out_msgs = []
            for m in msgs:
                d = dict(m)
                try:
                    d["tool_calls"] = json.loads(d["tool_calls_json"]) if d.get("tool_calls_json") else []
                except Exception:
                    d["tool_calls"] = []
                out_msgs.append(d)
            sess = dict(row)
            sess["messages"] = out_msgs
            return sess

    def delete_session(
        self,
        profile_id: str,
        session_id: str,
        user_id: int,
        allow_profile_shared: bool = False,
    ) -> bool:
        if not profile_id or profile_id == "memory":
            return False
        self.init_schema(profile_id)
        with self._conn_ctx(profile_id) as conn:
            if allow_profile_shared:
                res = conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))
            else:
                res = conn.execute(
                    "DELETE FROM chat_sessions WHERE id = ? AND user_id = ?",
                    (session_id, user_id),
                )
            return (res.rowcount or 0) > 0

    def set_acp_session_id(
        self,
        profile_id: str,
        session_id: str,
        user_id: int,
        acp_session_id: str,
        allow_profile_shared: bool = False,
    ) -> None:
        self.init_schema(profile_id)
        with self._conn_ctx(profile_id) as conn:
            if allow_profile_shared:
                conn.execute(
                    "UPDATE chat_sessions SET acp_session_id = ?, updated_at = ? WHERE id = ?",
                    (acp_session_id, _now_iso(), session_id),
                )
            else:
                conn.execute(
                    "UPDATE chat_sessions SET acp_session_id = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                    (acp_session_id, _now_iso(), session_id, user_id),
                )

    def append_message(
        self,
        profile_id: str,
        session_id: str,
        user_id: int,
        *,
        role: str,
        content: str,
        sql: Optional[str] = None,
        tool_calls: Optional[List[Dict[str, Any]]] = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: int = 0,
        provider: Optional[str] = None,
        allow_profile_shared: bool = False,
    ) -> Dict[str, Any]:
        self.init_schema(profile_id)
        now = _now_iso()
        tc_json = json.dumps(tool_calls) if tool_calls else None
        with self._conn_ctx(profile_id) as conn:
            if allow_profile_shared:
                sess = conn.execute("SELECT id, title FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
            else:
                sess = conn.execute(
                    "SELECT id, title FROM chat_sessions WHERE id = ? AND user_id = ?",
                    (session_id, user_id),
                ).fetchone()
            if not sess:
                raise PermissionError("Chat session not found or access denied.")
            cur = conn.execute(
                """
                INSERT INTO chat_messages (
                    session_id, role, content, sql, tool_calls_json,
                    input_tokens, output_tokens, latency_ms, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, role, content, sql, tc_json, int(input_tokens), int(output_tokens), int(latency_ms), now),
            )
            # Auto-title session from first user message if still "New Chat"
            new_title = sess["title"]
            if role == "user" and sess["title"] == "New Chat" and content.strip():
                new_title = content.strip().splitlines()[0][:64]
            conn.execute(
                """
                UPDATE chat_sessions
                SET title = ?,
                    provider = COALESCE(?, provider),
                    total_input_tokens = total_input_tokens + ?,
                    total_output_tokens = total_output_tokens + ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (new_title, provider, int(input_tokens), int(output_tokens), now, session_id),
            )
            row = conn.execute("SELECT * FROM chat_messages WHERE id = ?", (cur.lastrowid,)).fetchone()
            out = dict(row)
            out["tool_calls"] = tool_calls or []
            return out

    def get_context_window(
        self,
        profile_id: str,
        session_id: str,
        user_id: int,
        keep_recent: int = 10,
        allow_profile_shared: bool = False,
    ) -> Dict[str, Any]:
        """Returns {summary, recent_messages, acp_session_id, total_messages} for prompt context."""
        sess = self.get_session(profile_id, session_id, user_id, allow_profile_shared=allow_profile_shared)
        if not sess:
            return {"summary": "", "recent_messages": [], "acp_session_id": None, "total_messages": 0}
        msgs = sess["messages"]
        return {
            "summary": sess.get("summary") or "",
            "recent_messages": msgs[-keep_recent:] if keep_recent > 0 else msgs,
            "acp_session_id": sess.get("acp_session_id"),
            "total_messages": len(msgs),
        }

    def maybe_compact_session(
        self,
        profile_id: str,
        session_id: str,
        user_id: int,
        *,
        threshold: int = 16,
        keep_recent: int = 10,
        summarizer: Optional[Callable[[str, List[Dict[str, Any]]], str]] = None,
        allow_profile_shared: bool = False,
    ) -> bool:
        """Compacts older messages into `chat_sessions.summary` once message count > threshold."""
        sess = self.get_session(profile_id, session_id, user_id, allow_profile_shared=allow_profile_shared)
        if not sess or len(sess["messages"]) <= threshold:
            return False
        msgs = sess["messages"]
        older = msgs[:-keep_recent] if keep_recent > 0 else msgs
        if not older:
            return False

        existing_summary = sess.get("summary") or ""
        if summarizer is not None:
            new_summary = summarizer(existing_summary, older)
        else:
            bullets = []
            for m in older[-12:]:
                snippet = (m.get("content") or "").replace("\n", " ")[:140]
                bullets.append(f"- {m['role']}: {snippet}")
            joined = "\n".join(bullets)
            new_summary = f"{existing_summary}\n{joined}".strip()[-2500:]

        with self._conn_ctx(profile_id) as conn:
            if allow_profile_shared:
                conn.execute(
                    "UPDATE chat_sessions SET summary = ?, updated_at = ? WHERE id = ?",
                    (new_summary, _now_iso(), session_id),
                )
            else:
                conn.execute(
                    "UPDATE chat_sessions SET summary = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                    (new_summary, _now_iso(), session_id, user_id),
                )
        return True


chat_store = ProfileChatStore()
