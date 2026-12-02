"""Multi-user & per-profile workspace runtime isolation."""

from contextvars import ContextVar, Token
import threading
from typing import Any, Dict, Optional, Tuple

from engine.duckdb.session import DuckDBSessionManager, _default_duckdb_session, _duckdb_ctx_var
from engine.profiles import get_profiles_root
from engine.server_state import StateStore, TableEntry, _default_state, _state_ctx_var, _set_primary_table

_user_key_ctx_var: ContextVar[str] = ContextVar("datai_user_key", default="anon")


def get_current_user_key() -> str:
    return _user_key_ctx_var.get()


class WorkspaceRegistry:
    """Manages isolated (StateStore, DuckDBSessionManager) runtimes per user & profile."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._user_profiles: Dict[str, str] = {}
        self._memory_runtimes: Dict[str, Tuple[StateStore, DuckDBSessionManager]] = {}
        self._profile_runtimes: Dict[str, Tuple[StateStore, DuckDBSessionManager]] = {}
        self._loaded_profiles: Dict[str, str] = {}

    def get_user_active_profile(self, user_key: str) -> str:
        with self._lock:
            return self._user_profiles.get(user_key, "memory")

    def set_user_active_profile(self, user_key: str, profile_id: str) -> None:
        with self._lock:
            self._user_profiles[user_key] = profile_id or "memory"

    def _get_memory_runtime(self, user_key: str) -> Tuple[StateStore, DuckDBSessionManager]:
        if user_key == "anon":
            return _default_state, _default_duckdb_session
        with self._lock:
            pair = self._memory_runtimes.get(user_key)
            if pair is None:
                st = StateStore()
                st.active_profile_id = "memory"
                db = DuckDBSessionManager()
                pair = (st, db)
                self._memory_runtimes[user_key] = pair
            return pair

    def _get_profile_runtime(
        self,
        profile_id: str,
        *,
        force_reload: bool = False,
    ) -> Tuple[StateStore, DuckDBSessionManager]:
        with self._lock:
            pair = self._profile_runtimes.get(profile_id)
            if pair is None:
                st = StateStore()
                db = DuckDBSessionManager()
                pair = (st, db)
                self._profile_runtimes[profile_id] = pair
            st, db = pair
            # Check if profile directory changed (e.g. tests overriding DATAI_PROFILES_DIR)
            root_sig = str(get_profiles_root())
            if force_reload or self._loaded_profiles.get(profile_id) != root_sig:
                info = st.profile_manager.load_profile_into_state(profile_id, st, db, TableEntry)
                p_tbl = info.get("primary_table")
                if p_tbl and p_tbl in st.tables:
                    _set_primary_table_on(st, db, p_tbl)
                elif st.tables:
                    _set_primary_table_on(st, db, next(iter(st.tables.keys())))
                self._loaded_profiles[profile_id] = root_sig
            return pair

    def get_runtime(
        self,
        user_key: str,
        profile_id_override: Optional[str] = None,
    ) -> Tuple[StateStore, DuckDBSessionManager]:
        pid = profile_id_override or self.get_user_active_profile(user_key)
        if not pid or pid == "memory":
            return self._get_memory_runtime(user_key)
        try:
            return self._get_profile_runtime(pid)
        except ValueError:
            if profile_id_override is None:
                self.set_user_active_profile(user_key, "memory")
            return self._get_memory_runtime(user_key)

    def bind_context(
        self,
        user_key: str,
        profile_id_override: Optional[str] = None,
    ) -> Tuple[Token[str], Token[Optional[StateStore]], Token[Optional[DuckDBSessionManager]]]:
        st, db = self.get_runtime(user_key, profile_id_override=profile_id_override)
        u_tok = _user_key_ctx_var.set(user_key)
        s_tok = _state_ctx_var.set(st)
        d_tok = _duckdb_ctx_var.set(db)
        return u_tok, s_tok, d_tok

    def reset_context(
        self,
        tokens: Tuple[Token[str], Token[Optional[StateStore]], Token[Optional[DuckDBSessionManager]]],
    ) -> None:
        u_tok, s_tok, d_tok = tokens
        _duckdb_ctx_var.reset(d_tok)
        _state_ctx_var.reset(s_tok)
        _user_key_ctx_var.reset(u_tok)

    def activate_profile_for_current_user(self, profile_id: str) -> Dict[str, Any]:
        user_key = get_current_user_key()
        self.set_user_active_profile(user_key, profile_id)
        if not profile_id or profile_id == "memory":
            st, db = self._get_memory_runtime(user_key)
            _state_ctx_var.set(st)
            _duckdb_ctx_var.set(db)
            info = st.profile_manager.load_profile_into_state("memory", st, db, TableEntry)
            p_tbl = info.get("primary_table")
            if p_tbl and p_tbl in st.tables:
                _set_primary_table_on(st, db, p_tbl)
            elif st.tables:
                _set_primary_table_on(st, db, next(iter(st.tables.keys())))
            return info

        st, db = self._get_profile_runtime(profile_id, force_reload=False)
        _state_ctx_var.set(st)
        _duckdb_ctx_var.set(db)
        return {
            "id": profile_id,
            "name": profile_id,
            "tables": list(st.tables.keys()),
            "primary_table": st.primary_table,
        }

    def drop_profile_runtime(self, profile_id: str) -> None:
        with self._lock:
            pair = self._profile_runtimes.pop(profile_id, None)
            self._loaded_profiles.pop(profile_id, None)
            for uk, pid in list(self._user_profiles.items()):
                if pid == profile_id:
                    self._user_profiles[uk] = "memory"
            if pair is not None:
                _, db = pair
                try:
                    if db._conn is not None:
                        db._conn.close()
                        db._conn = None
                except Exception:
                    pass

    def close_all_profile_connections(self) -> None:
        """Closes open persistent profile DuckDB connections so backups can read data.db safely."""
        with self._lock:
            for pid, (_, db) in list(self._profile_runtimes.items()):
                try:
                    if db._conn is not None:
                        db._conn.close()
                        db._conn = None
                except Exception:
                    pass
                self._loaded_profiles.pop(pid, None)

    def reset_for_tests(self) -> None:
        with self._lock:
            for _, db in list(self._memory_runtimes.values()) + list(self._profile_runtimes.values()):
                try:
                    if db._conn is not None:
                        db._conn.close()
                        db._conn = None
                except Exception:
                    pass
            self._user_profiles.clear()
            self._memory_runtimes.clear()
            self._profile_runtimes.clear()
            self._loaded_profiles.clear()


def _set_primary_table_on(st: StateStore, db: DuckDBSessionManager, table_name: str) -> None:
    s_tok = _state_ctx_var.set(st)
    d_tok = _duckdb_ctx_var.set(db)
    try:
        _set_primary_table(table_name)
    finally:
        _duckdb_ctx_var.reset(d_tok)
        _state_ctx_var.reset(s_tok)


workspace_registry = WorkspaceRegistry()
