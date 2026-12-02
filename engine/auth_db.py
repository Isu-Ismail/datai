"""
datai Central Authentication, User, API/MCP Token, and Profile Sharing Engine (SQLite `app.db`).
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import sqlite3
from typing import Any, Dict, List, Optional


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _future_iso(days: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def is_auth_enabled() -> bool:
    val = os.environ.get("DATAI_AUTH_ENABLED", "true").strip().lower()
    return val not in ("0", "false", "no", "off")


def get_app_db_path() -> Path:
    env_db = os.environ.get("DATAI_APP_DB")
    if env_db:
        p = Path(env_db)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    env_data = os.environ.get("DATAI_DATA_DIR")
    data_dir = Path(env_data) if env_data else Path(__file__).resolve().parent.parent / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "app.db"


def _hash_password(password: str, salt: Optional[str] = None) -> str:
    s = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), s.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${s}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, expected_hex = stored.split("$", 2)
    except ValueError:
        return False
    computed = _hash_password(password, salt).split("$", 2)[2]
    return hmac.compare_digest(computed, expected_hex)


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AuthDB:
    """Thread-safe SQLite manager for `data/app.db`."""

    def _connect(self) -> sqlite3.Connection:
        db_path = get_app_db_path()
        conn = sqlite3.connect(str(db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def _conn_ctx(self):
        conn = self._connect()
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
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    profile_limit INTEGER NOT NULL DEFAULT 5,
                    must_change_password INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS api_tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    label TEXT NOT NULL,
                    token_prefix TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    scopes TEXT NOT NULL DEFAULT 'read_only',
                    allowed_profile_id TEXT,
                    profile_permissions TEXT,
                    expires_at TEXT,
                    revoked_at TEXT,
                    last_used_at TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS profiles_meta (
                    profile_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    created_by TEXT NOT NULL,
                    invite_code TEXT UNIQUE,
                    invite_role TEXT NOT NULL DEFAULT 'editor',
                    tables_count INTEGER NOT NULL DEFAULT 0,
                    dashboards_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS profile_members (
                    profile_id TEXT NOT NULL REFERENCES profiles_meta(profile_id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    role TEXT NOT NULL DEFAULT 'editor',
                    joined_via TEXT NOT NULL DEFAULT 'owner',
                    joined_at TEXT NOT NULL,
                    PRIMARY KEY (profile_id, user_id)
                );
                CREATE TABLE IF NOT EXISTS activity (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    username TEXT NOT NULL DEFAULT 'anonymous',
                    token_id INTEGER,
                    token_label TEXT,
                    profile_id TEXT NOT NULL DEFAULT 'memory',
                    method TEXT NOT NULL,
                    tool_name TEXT,
                    status TEXT NOT NULL DEFAULT 'ok',
                    error_message TEXT,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_activity_user_id ON activity(user_id, id DESC);
                """
            )
            cur = conn.execute("SELECT COUNT(*) FROM users")
            if int(cur.fetchone()[0]) == 0:
                conn.execute(
                    """
                    INSERT INTO users (username, password_hash, role, profile_limit, must_change_password, is_active, created_at)
                    VALUES (?, ?, 'admin', -1, 1, 1, ?)
                    """,
                    ("dataiadmin", _hash_password("dataiadmin"), _now_iso()),
                )
            # Safe migration for existing profiles_meta tables missing invite_role
            cols = {r[1] for r in conn.execute("PRAGMA table_info(profiles_meta)").fetchall()}
            if "invite_role" not in cols:
                conn.execute("ALTER TABLE profiles_meta ADD COLUMN invite_role TEXT NOT NULL DEFAULT 'editor'")
            tok_cols = {r[1] for r in conn.execute("PRAGMA table_info(api_tokens)").fetchall()}
            if "profile_permissions" not in tok_cols:
                conn.execute("ALTER TABLE api_tokens ADD COLUMN profile_permissions TEXT")

    def _user_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": int(row["id"]),
            "username": row["username"],
            "role": row["role"],
            "profile_limit": int(row["profile_limit"]),
            "must_change_password": bool(row["must_change_password"]),
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
        }

    def authenticate_user(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE LOWER(username) = LOWER(?)",
                (username.strip(),),
            ).fetchone()
            if not row or not bool(row["is_active"]):
                return None
            if not _verify_password(password, row["password_hash"]):
                return None
            raw_session = f"dts_{secrets.token_urlsafe(32)}"
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                (_sha256_hex(raw_session), int(row["id"]), _future_iso(7), _now_iso()),
            )
            return {"session_token": raw_session, "user": self._user_dict(row)}

    def get_user_by_id(self, user_id: int) -> Optional[Dict[str, Any]]:
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._user_dict(row) if row else None

    def get_user_by_session(self, session_token: str) -> Optional[Dict[str, Any]]:
        if not session_token:
            return None
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute(
                """
                SELECT u.*, s.expires_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ?
                """,
                (_sha256_hex(session_token),),
            ).fetchone()
            if not row or not bool(row["is_active"]):
                return None
            if row["expires_at"] < _now_iso():
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_sha256_hex(session_token),))
                return None
            return self._user_dict(row)

    def logout_session(self, session_token: str) -> None:
        if not session_token:
            return
        self.init_schema()
        with self._conn_ctx() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_sha256_hex(session_token),))

    def change_password(self, user_id: int, old_password: str, new_password: str) -> Dict[str, Any]:
        if len(new_password) < 6:
            raise ValueError("New password must be at least 6 characters.")
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                raise ValueError("User not found.")
            if not _verify_password(old_password, row["password_hash"]):
                raise ValueError("Current password is incorrect.")
            conn.execute(
                "UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
                (_hash_password(new_password), user_id),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._user_dict(updated)

    def create_user(
        self,
        username: str,
        password: str,
        role: str = "user",
        profile_limit: int = 5,
    ) -> Dict[str, Any]:
        uname = username.strip()
        if not uname or len(uname) < 2:
            raise ValueError("Username must be at least 2 characters.")
        if len(password) < 6:
            raise ValueError("Password must be at least 6 characters.")
        if role not in ("admin", "user"):
            raise ValueError("Role must be 'admin' or 'user'.")
        self.init_schema()
        with self._conn_ctx() as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO users (username, password_hash, role, profile_limit, must_change_password, is_active, created_at)
                    VALUES (?, ?, ?, ?, 0, 1, ?)
                    """,
                    (uname, _hash_password(password), role, int(profile_limit), _now_iso()),
                )
            except sqlite3.IntegrityError:
                raise ValueError(f"Username '{uname}' already exists.")
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            return self._user_dict(row)

    def list_users(self) -> List[Dict[str, Any]]:
        self.init_schema()
        with self._conn_ctx() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
            return [self._user_dict(r) for r in rows]

    def update_user(
        self,
        user_id: int,
        role: Optional[str] = None,
        profile_limit: Optional[int] = None,
        is_active: Optional[bool] = None,
    ) -> Dict[str, Any]:
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                raise ValueError("User not found.")
            new_role = role if role in ("admin", "user") else row["role"]
            new_limit = int(profile_limit) if profile_limit is not None else int(row["profile_limit"])
            new_active = (1 if is_active else 0) if is_active is not None else int(row["is_active"])
            conn.execute(
                "UPDATE users SET role = ?, profile_limit = ?, is_active = ? WHERE id = ?",
                (new_role, new_limit, new_active, user_id),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._user_dict(updated)

    # --- API / MCP Tokens & Rotation ---

    def _parse_profile_perms(self, raw_json: Optional[str]) -> Dict[str, str]:
        if not raw_json:
            return {}
        try:
            import json
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                return {
                    str(k): str(v)
                    for k, v in parsed.items()
                    if v in ("read_only", "read_write", "full")
                }
        except Exception:
            pass
        return {}

    def create_api_token(
        self,
        user_id: int,
        label: str,
        scopes: str = "read_only",
        allowed_profile_id: Optional[str] = None,
        expires_days: int = 90,
        profile_permissions: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        if scopes not in ("read_only", "read_write", "full"):
            raise ValueError("Token scope must be 'read_only', 'read_write', or 'full'.")
        clean_perms: Dict[str, str] = {}
        if profile_permissions:
            for pid, perm in profile_permissions.items():
                if perm not in ("read_only", "read_write", "full"):
                    raise ValueError(f"Invalid permission '{perm}' for profile '{pid}'.")
                clean_perms[str(pid).strip()] = perm
        import json
        perms_json = json.dumps(clean_perms) if clean_perms else None

        self.init_schema()
        raw_token = f"dtai_{secrets.token_urlsafe(28)}"
        prefix = raw_token[:12]
        exp_iso = _future_iso(expires_days) if expires_days > 0 else None
        now = _now_iso()
        with self._conn_ctx() as conn:
            cur = conn.execute(
                """
                INSERT INTO api_tokens (user_id, label, token_prefix, token_hash, scopes, allowed_profile_id, profile_permissions, expires_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, label.strip() or "MCP Token", prefix, _sha256_hex(raw_token), scopes, allowed_profile_id or None, perms_json, exp_iso, now),
            )
            row = conn.execute("SELECT * FROM api_tokens WHERE id = ?", (cur.lastrowid,)).fetchone()
        return {
            "id": int(row["id"]),
            "user_id": int(row["user_id"]),
            "label": row["label"],
            "token": raw_token,  # Shown once!
            "token_prefix": row["token_prefix"],
            "scopes": row["scopes"],
            "allowed_profile_id": row["allowed_profile_id"],
            "profile_permissions": clean_perms,
            "expires_at": row["expires_at"],
            "created_at": row["created_at"],
        }

    def list_api_tokens(self, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        self.init_schema()
        with self._conn_ctx() as conn:
            if user_id is None:
                rows = conn.execute(
                    """
                    SELECT t.*, u.username AS owner_username
                    FROM api_tokens t
                    JOIN users u ON u.id = t.user_id
                    ORDER BY t.id DESC
                    """
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT t.*, u.username AS owner_username
                    FROM api_tokens t
                    JOIN users u ON u.id = t.user_id
                    WHERE t.user_id = ?
                    ORDER BY t.id DESC
                    """,
                    (user_id,),
                ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "user_id": int(r["user_id"]),
                    "owner_username": r["owner_username"],
                    "label": r["label"],
                    "token_prefix": r["token_prefix"],
                    "scopes": r["scopes"],
                    "allowed_profile_id": r["allowed_profile_id"],
                    "profile_permissions": self._parse_profile_perms(r["profile_permissions"] if "profile_permissions" in r.keys() else None),
                    "expires_at": r["expires_at"],
                    "revoked_at": r["revoked_at"],
                    "last_used_at": r["last_used_at"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def rotate_api_token(self, token_id: int, user_id: int, is_admin: bool = False) -> Dict[str, Any]:
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute("SELECT * FROM api_tokens WHERE id = ?", (token_id,)).fetchone()
            if not row:
                raise ValueError("Token not found.")
            if not is_admin and int(row["user_id"]) != user_id:
                raise PermissionError("Cannot rotate another user's token.")
            conn.execute("UPDATE api_tokens SET revoked_at = ? WHERE id = ?", (_now_iso(), token_id))
            target_uid = int(row["user_id"])
            label = row["label"]
            scopes = row["scopes"]
            allowed_prof = row["allowed_profile_id"]
            perms = self._parse_profile_perms(row["profile_permissions"] if "profile_permissions" in row.keys() else None)
        return self.create_api_token(
            target_uid,
            label=label,
            scopes=scopes,
            allowed_profile_id=allowed_prof,
            profile_permissions=perms,
        )

    def revoke_api_token(self, token_id: int, user_id: int, is_admin: bool = False) -> None:
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute("SELECT * FROM api_tokens WHERE id = ?", (token_id,)).fetchone()
            if not row:
                raise ValueError("Token not found.")
            if not is_admin and int(row["user_id"]) != user_id:
                raise PermissionError("Cannot revoke another user's token.")
            conn.execute("UPDATE api_tokens SET revoked_at = ? WHERE id = ?", (_now_iso(), token_id))

    def verify_api_token(self, raw_token: str) -> Optional[Dict[str, Any]]:
        if not raw_token:
            return None
        self.init_schema()
        now = _now_iso()
        with self._conn_ctx() as conn:
            row = conn.execute(
                """
                SELECT t.*, u.username, u.role, u.profile_limit, u.is_active
                FROM api_tokens t
                JOIN users u ON u.id = t.user_id
                WHERE t.token_hash = ?
                """,
                (_sha256_hex(raw_token),),
            ).fetchone()
            if not row or not bool(row["is_active"]):
                return None
            if row["revoked_at"] is not None:
                return None
            if row["expires_at"] is not None and row["expires_at"] < now:
                return None
            conn.execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", (now, int(row["id"])))
            return {
                "token_id": int(row["id"]),
                "token_label": row["label"],
                "user_id": int(row["user_id"]),
                "username": row["username"],
                "role": row["role"],
                "scopes": row["scopes"],
                "allowed_profile_id": row["allowed_profile_id"],
                "profile_permissions": self._parse_profile_perms(row["profile_permissions"] if "profile_permissions" in row.keys() else None),
            }

    def get_token_effective_scope(self, ctx: Dict[str, Any], profile_id: str) -> Optional[str]:
        """Return 'read_only', 'read_write', 'full', or None if token has no access to profile_id."""
        perms = ctx.get("profile_permissions") or {}
        if perms:
            if profile_id == "memory":
                return str(ctx.get("scopes") or "read_only")
            return perms.get(profile_id)
        allowed_pid = ctx.get("allowed_profile_id")
        if allowed_pid and profile_id != "memory" and allowed_pid != profile_id:
            return None
        return str(ctx.get("scopes") or "read_only")

    # --- Profile Metadata, Limits & Sharing ---

    def register_profile(
        self,
        profile_id: str,
        name: str,
        owner_user_id: Optional[int],
        created_by: str,
    ) -> Dict[str, Any]:
        self.init_schema()
        now = _now_iso()
        invite = f"join_{secrets.token_urlsafe(8)}"
        with self._conn_ctx() as conn:
            if owner_user_id is not None:
                u_row = conn.execute("SELECT * FROM users WHERE id = ?", (owner_user_id,)).fetchone()
                if u_row and u_row["role"] != "admin":
                    limit = int(u_row["profile_limit"])
                    if limit == 0:
                        raise PermissionError("Your account has profile creation disabled (profile_limit = 0).")
                    if limit > 0:
                        cnt = conn.execute(
                            "SELECT COUNT(*) FROM profiles_meta WHERE owner_user_id = ?",
                            (owner_user_id,),
                        ).fetchone()[0]
                        if int(cnt) >= limit:
                            raise PermissionError(f"Profile limit reached ({limit} max).")
            conn.execute(
                """
                INSERT OR REPLACE INTO profiles_meta (profile_id, name, owner_user_id, created_by, invite_code, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (profile_id, name, owner_user_id, created_by, invite, now, now),
            )
            if owner_user_id is not None:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO profile_members (profile_id, user_id, role, joined_via, joined_at)
                    VALUES (?, ?, 'owner', 'owner', ?)
                    """,
                    (profile_id, owner_user_id, now),
                )
        return {"profile_id": profile_id, "invite_code": invite}

    def update_profile_counts(self, profile_id: str, tables_count: int, dashboards_count: int) -> None:
        self.init_schema()
        with self._conn_ctx() as conn:
            conn.execute(
                "UPDATE profiles_meta SET tables_count = ?, dashboards_count = ?, updated_at = ? WHERE profile_id = ?",
                (tables_count, dashboards_count, _now_iso(), profile_id),
            )

    def delete_profile_meta(self, profile_id: str) -> None:
        self.init_schema()
        with self._conn_ctx() as conn:
            conn.execute("DELETE FROM profiles_meta WHERE profile_id = ?", (profile_id,))

    def can_access_profile(self, user_id: int, profile_id: str, is_admin: bool = False) -> bool:
        if profile_id == "memory" or is_admin:
            return True
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM profile_members WHERE profile_id = ? AND user_id = ?
                UNION
                SELECT 1 FROM profiles_meta WHERE profile_id = ? AND owner_user_id = ?
                """,
                (profile_id, user_id, profile_id, user_id),
            ).fetchone()
            return row is not None

    def get_accessible_profile_ids(self, user_id: int, is_admin: bool = False) -> Optional[set[str]]:
        if is_admin:
            return None  # All profiles visible to admin
        self.init_schema()
        with self._conn_ctx() as conn:
            rows = conn.execute(
                """
                SELECT profile_id FROM profile_members WHERE user_id = ?
                UNION
                SELECT profile_id FROM profiles_meta WHERE owner_user_id = ?
                """,
                (user_id, user_id),
            ).fetchall()
            return {r[0] for r in rows}

    def get_profile_meta(self, profile_id: str) -> Optional[Dict[str, Any]]:
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute("SELECT * FROM profiles_meta WHERE profile_id = ?", (profile_id,)).fetchone()
            if not row:
                return None
            members = conn.execute(
                """
                SELECT u.id AS user_id, u.username, pm.role, pm.joined_via, pm.joined_at
                FROM profile_members pm
                JOIN users u ON u.id = pm.user_id
                WHERE pm.profile_id = ?
                ORDER BY pm.joined_at ASC
                """,
                (profile_id,),
            ).fetchall()
            return {
                "profile_id": row["profile_id"],
                "name": row["name"],
                "owner_user_id": row["owner_user_id"],
                "created_by": row["created_by"],
                "invite_code": row["invite_code"],
                "invite_role": row["invite_role"] if "invite_role" in row.keys() else "editor",
                "tables_count": int(row["tables_count"]),
                "dashboards_count": int(row["dashboards_count"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "members": [dict(m) for m in members],
            }

    def get_user_profile_role(self, user_id: int, profile_id: str, is_admin: bool = False) -> Optional[str]:
        if is_admin:
            return "admin"
        if profile_id == "memory":
            return "editor"
        self.init_schema()
        with self._conn_ctx() as conn:
            meta = conn.execute(
                "SELECT owner_user_id FROM profiles_meta WHERE profile_id = ?",
                (profile_id,),
            ).fetchone()
            if meta and meta["owner_user_id"] == user_id:
                return "owner"
            mem = conn.execute(
                "SELECT role FROM profile_members WHERE profile_id = ? AND user_id = ?",
                (profile_id, user_id),
            ).fetchone()
            return str(mem["role"]) if mem else None

    def regenerate_invite_code(self, profile_id: str, invite_role: str = "editor") -> Dict[str, str]:
        if invite_role not in ("viewer", "editor"):
            raise ValueError("invite_role must be 'viewer' or 'editor'.")
        self.init_schema()
        new_code = f"join_{secrets.token_urlsafe(8)}"
        with self._conn_ctx() as conn:
            conn.execute(
                "UPDATE profiles_meta SET invite_code = ?, invite_role = ?, updated_at = ? WHERE profile_id = ?",
                (new_code, invite_role, _now_iso(), profile_id),
            )
        return {"invite_code": new_code, "invite_role": invite_role}

    def join_profile_by_invite(self, user_id: int, invite_code: str) -> Dict[str, Any]:
        self.init_schema()
        with self._conn_ctx() as conn:
            row = conn.execute(
                "SELECT * FROM profiles_meta WHERE invite_code = ?",
                (invite_code.strip(),),
            ).fetchone()
            if not row:
                raise ValueError("Invalid or expired profile invite code.")
            p_id = row["profile_id"]
            assigned_role = row["invite_role"] if "invite_role" in row.keys() and row["invite_role"] in ("viewer", "editor") else "editor"
            conn.execute(
                """
                INSERT OR IGNORE INTO profile_members (profile_id, user_id, role, joined_via, joined_at)
                VALUES (?, ?, ?, 'invite_code', ?)
                """,
                (p_id, user_id, assigned_role, _now_iso()),
            )
            return {"profile_id": p_id, "name": row["name"], "role": assigned_role}

    def assign_user_to_profile(self, profile_id: str, user_id: int, role: str = "editor") -> None:
        if role not in ("owner", "editor", "viewer"):
            raise ValueError("Member role must be 'owner', 'editor', or 'viewer'.")
        self.init_schema()
        with self._conn_ctx() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO profile_members (profile_id, user_id, role, joined_via, joined_at)
                VALUES (?, ?, ?, 'admin_assign', ?)
                """,
                (profile_id, user_id, role, _now_iso()),
            )

    # --- MCP Activity Logging & Daily Retention ---

    def log_activity(
        self,
        *,
        user_id: Optional[int],
        username: str,
        token_id: Optional[int],
        token_label: Optional[str],
        profile_id: str,
        method: str,
        tool_name: Optional[str] = None,
        status: str = "ok",
        error_message: Optional[str] = None,
        duration_ms: int = 0,
    ) -> None:
        """Record an MCP call without truncating during the day (daily cron trims >500 per user)."""
        self.init_schema()
        with self._conn_ctx() as conn:
            conn.execute(
                """
                INSERT INTO activity (
                    user_id, username, token_id, token_label, profile_id,
                    method, tool_name, status, error_message, duration_ms, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    username or "anonymous",
                    token_id,
                    token_label,
                    profile_id or "memory",
                    method,
                    tool_name,
                    status,
                    error_message[:500] if error_message else None,
                    max(0, int(duration_ms)),
                    _now_iso(),
                ),
            )

    def list_activity(
        self,
        user_id: Optional[int] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        self.init_schema()
        safe_limit = max(1, min(int(limit), 500))
        with self._conn_ctx() as conn:
            if user_id is None:
                rows = conn.execute(
                    "SELECT * FROM activity ORDER BY id DESC LIMIT ?",
                    (safe_limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM activity WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                    (user_id, safe_limit),
                ).fetchall()
            return [dict(r) for r in rows]

    def cleanup_old_activity(self, keep_per_user: int = 500) -> int:
        """Delete older activity rows so at most `keep_per_user` latest rows remain per user."""
        self.init_schema()
        keep = max(1, int(keep_per_user))
        deleted = 0
        with self._conn_ctx() as conn:
            user_rows = conn.execute(
                "SELECT DISTINCT user_id FROM activity WHERE user_id IS NOT NULL"
            ).fetchall()
            for (uid,) in user_rows:
                res = conn.execute(
                    """
                    DELETE FROM activity
                    WHERE user_id = ?
                      AND id NOT IN (
                          SELECT id FROM activity
                          WHERE user_id = ?
                          ORDER BY id DESC
                          LIMIT ?
                      )
                    """,
                    (uid, uid, keep),
                )
                deleted += res.rowcount or 0
            # Also cap anonymous rows if any exist when auth is disabled
            anon_res = conn.execute(
                """
                DELETE FROM activity
                WHERE user_id IS NULL
                  AND id NOT IN (
                      SELECT id FROM activity
                      WHERE user_id IS NULL
                      ORDER BY id DESC
                      LIMIT ?
                  )
                """,
                (keep,),
            )
            deleted += anon_res.rowcount or 0
        return deleted

    def backup_db_to_path(self, dest_path: Path) -> None:
        """Create a consistent SQLite snapshot of app.db at dest_path."""
        self.init_schema()
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn_ctx() as src_conn:
            dst_conn = sqlite3.connect(str(dest_path), timeout=10.0)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()


auth_db = AuthDB()
