"""
Per-User Encrypted AI Provider Key Store (SQLite `user_ai_keys` in data/app.db).
Each user manages only their own AI API keys; admins never manage other users' AI keys.
"""

import base64
import hashlib
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from cryptography.fernet import Fernet

from engine.profiles import get_data_root


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _mask_api_key(raw_key: str) -> str:
    k = raw_key.strip()
    if len(k) <= 10:
        return f"{k[:3]}••••{k[-2:]}" if len(k) >= 5 else "••••••"
    return f"{k[:6]}••••••{k[-4:]}"


def _get_fernet() -> Fernet:
    env_secret = os.getenv("DATAI_SECRET_KEY", "").strip()
    if env_secret:
        digest = hashlib.sha256(env_secret.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))

    data_root = get_data_root()
    data_root.mkdir(parents=True, exist_ok=True)
    key_file = data_root / ".ai_secret.key"
    if key_file.exists():
        raw = key_file.read_bytes().strip()
        return Fernet(raw)
    new_key = Fernet.generate_key()
    key_file.write_bytes(new_key)
    return Fernet(new_key)


class AiKeysStore:
    """Encrypted per-user AI key storage inside `<DATAI_DATA_DIR>/app.db`."""

    @contextmanager
    def _conn_ctx(self) -> Iterator[sqlite3.Connection]:
        db_path = get_data_root() / "app.db"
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

    def init_schema(self) -> None:
        with self._conn_ctx() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS user_ai_keys (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    provider TEXT NOT NULL,
                    label TEXT NOT NULL,
                    model_name TEXT,
                    key_encrypted TEXT NOT NULL,
                    key_masked TEXT NOT NULL,
                    is_default INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_user_ai_keys_uid ON user_ai_keys(user_id, provider);
                """
            )

    def list_keys(self, user_id: int) -> List[Dict[str, Any]]:
        self.init_schema()
        with self._conn_ctx() as conn:
            rows = conn.execute(
                """
                SELECT id, user_id, provider, label, model_name, key_masked, is_default, created_at, updated_at
                FROM user_ai_keys
                WHERE user_id = ?
                ORDER BY is_default DESC, id DESC
                """,
                (user_id,),
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "user_id": int(r["user_id"]),
                    "provider": r["provider"],
                    "label": r["label"],
                    "model_name": r["model_name"],
                    "key_masked": r["key_masked"],
                    "is_default": bool(r["is_default"]),
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
                for r in rows
            ]

    def add_key(
        self,
        user_id: int,
        provider: str,
        api_key: str,
        label: str = "",
        model_name: Optional[str] = None,
        is_default: bool = True,
    ) -> Dict[str, Any]:
        prov = provider.strip().lower()
        if prov not in ("gemini", "groq", "openai"):
            raise ValueError("Provider must be 'gemini', 'groq', or 'openai'.")
        raw = api_key.strip()
        if len(raw) < 8:
            raise ValueError("API key is too short.")

        self.init_schema()
        enc = _get_fernet().encrypt(raw.encode("utf-8")).decode("utf-8")
        masked = _mask_api_key(raw)
        now = _now_iso()
        clean_label = label.strip() or f"{prov.title()} Key"
        clean_model = model_name.strip() if model_name and model_name.strip() else None

        with self._conn_ctx() as conn:
            if is_default:
                conn.execute(
                    "UPDATE user_ai_keys SET is_default = 0 WHERE user_id = ? AND provider = ?",
                    (user_id, prov),
                )
            cur = conn.execute(
                """
                INSERT INTO user_ai_keys (user_id, provider, label, model_name, key_encrypted, key_masked, is_default, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, prov, clean_label, clean_model, enc, masked, 1 if is_default else 0, now, now),
            )
            row = conn.execute(
                "SELECT id, user_id, provider, label, model_name, key_masked, is_default, created_at, updated_at FROM user_ai_keys WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()
            return {
                "id": int(row["id"]),
                "user_id": int(row["user_id"]),
                "provider": row["provider"],
                "label": row["label"],
                "model_name": row["model_name"],
                "key_masked": row["key_masked"],
                "is_default": bool(row["is_default"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }

    def set_default_key(self, user_id: int, key_id: int) -> None:
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute(
                "SELECT provider FROM user_ai_keys WHERE id = ? AND user_id = ?",
                (key_id, user_id),
            ).fetchone()
            if not row:
                raise ValueError("AI key not found.")
            conn.execute(
                "UPDATE user_ai_keys SET is_default = 0 WHERE user_id = ? AND provider = ?",
                (user_id, row["provider"]),
            )
            conn.execute(
                "UPDATE user_ai_keys SET is_default = 1, updated_at = ? WHERE id = ? AND user_id = ?",
                (_now_iso(), key_id, user_id),
            )

    def delete_key(self, user_id: int, key_id: int) -> None:
        self.init_schema()
        with self._conn_ctx() as conn:
            res = conn.execute(
                "DELETE FROM user_ai_keys WHERE id = ? AND user_id = ?",
                (key_id, user_id),
            )
            if res.rowcount == 0:
                raise ValueError("AI key not found.")

    def resolve_key(self, user_id: Optional[int], provider: str = "gemini") -> Optional[Dict[str, str]]:
        """Return decrypted {api_key, model_name, provider} for the given user, or None."""
        if user_id is None:
            return None
        self.init_schema()
        prov = provider.strip().lower()
        with self._conn_ctx() as conn:
            row = conn.execute(
                """
                SELECT provider, model_name, key_encrypted
                FROM user_ai_keys
                WHERE user_id = ? AND provider = ?
                ORDER BY is_default DESC, id DESC
                LIMIT 1
                """,
                (user_id, prov),
            ).fetchone()
            if not row:
                return None
            dec = _get_fernet().decrypt(row["key_encrypted"].encode("utf-8")).decode("utf-8")
            return {
                "provider": row["provider"],
                "api_key": dec,
                "model_name": row["model_name"] or "",
            }


ai_keys_store = AiKeysStore()
