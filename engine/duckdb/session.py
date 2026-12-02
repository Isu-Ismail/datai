"""
datai DuckDB In-Memory Session Manager.

Manages high-performance in-memory DuckDB analytical sessions, zero-copy
DataFrame registration, multi-chunk table creation, and schema introspection.
"""

from contextvars import ContextVar
from typing import Any, Dict, List, Optional
import duckdb
import pandas as pd

from engine.context_proxy import ContextProxy
from engine.registry import registry
from engine.sanitizer.validator import AUDIT_COLUMN


class DuckDBSessionManager:
    """Manages an in-memory DuckDB connection instance."""

    def __init__(self) -> None:
        self._conn: Optional[duckdb.DuckDBPyConnection] = None
        self._db_path: str = ":memory:"
        self._init_connection(":memory:")

    def _init_connection(self, db_path: str = ":memory:") -> None:
        """Initialize or re-initialize a DuckDB instance (`:memory:` or file `.db`)."""
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
        self._db_path = db_path
        self._conn = duckdb.connect(database=db_path)

    def switch_database(self, db_path: str = ":memory:") -> None:
        """Switches the active DuckDB connection to `:memory:` or a persistent `.db` file."""
        self._init_connection(db_path)

    @property
    def conn(self) -> duckdb.DuckDBPyConnection:
        """Get the active DuckDB connection, re-initializing if necessary."""
        if self._conn is None:
            self._init_connection()
        assert self._conn is not None
        return self._conn

    def register_dataframe(self, table_name: str, df: pd.DataFrame) -> None:
        """Registers a pandas DataFrame as an in-memory table."""
        cur = self.conn.cursor()
        cur.register("_temp_incoming_df", df)
        cur.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM _temp_incoming_df")
        cur.unregister("_temp_incoming_df")
        cur.close()

    def append_chunk(self, table_name: str, chunk: pd.DataFrame) -> None:
        """Appends a chunk to an existing table, or creates the table if it doesn't exist."""
        if not self.has_table(table_name):
            self.register_dataframe(table_name, chunk)
        else:
            cur = self.conn.cursor()
            cur.register("_temp_chunk", chunk)
            cur.execute(f"INSERT INTO {table_name} SELECT * FROM _temp_chunk")
            cur.unregister("_temp_chunk")
            cur.close()

    def has_table(self, table_name: str) -> bool:
        """Checks if a table exists in the active in-memory database."""
        cur = self.conn.cursor()
        rows = cur.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_name = ?",
            [table_name],
        ).fetchall()
        cur.close()
        return bool(rows and rows[0][0] > 0)

    def get_schema(self, table_name: str) -> Dict[str, str]:
        """Returns column names and their DuckDB data types."""
        if not self.has_table(table_name):
            raise ValueError(f"Table '{table_name}' does not exist in DuckDB session.")
        cur = self.conn.cursor()
        rows = cur.execute(f"DESCRIBE {table_name}").fetchall()
        cur.close()
        return {row[0]: row[1] for row in rows}

    def get_row_count(self, table_name: str, valid_only: bool = False) -> int:
        """Returns the row count, optionally filtering only validated records."""
        if not self.has_table(table_name):
            return 0
        cur = self.conn.cursor()
        if valid_only:
            schema = self.get_schema(table_name)
            if AUDIT_COLUMN in schema:
                query = f"SELECT count(*) FROM {table_name} WHERE {AUDIT_COLUMN} = 1"
                rows = cur.execute(query).fetchall()
                cur.close()
                return int(rows[0][0])
        rows = cur.execute(f"SELECT count(*) FROM {table_name}").fetchall()
        cur.close()
        return int(rows[0][0])

    def list_tables(self) -> List[str]:
        """Returns all user table names in the session."""
        cur = self.conn.cursor()
        rows = cur.execute("SHOW TABLES").fetchall()
        cur.close()
        return [row[0] for row in rows]

    def drop_table_or_view(self, name: str) -> None:
        """Drops a table or view safely if it exists."""
        cur = self.conn.cursor()
        try:
            cur.execute(f"DROP VIEW IF EXISTS {name}")
        except Exception:
            pass
        try:
            cur.execute(f"DROP TABLE IF EXISTS {name}")
        except Exception:
            pass
        cur.close()

    def reset(self) -> None:
        """Closes and resets the in-memory database instance, releasing all memory."""
        self._init_connection()


# Default Singleton Session + ContextVar Proxy for multi-user isolation
_default_duckdb_session = DuckDBSessionManager()
_duckdb_ctx_var: ContextVar[Optional[DuckDBSessionManager]] = ContextVar("datai_duckdb_session", default=None)
duckdb_session: DuckDBSessionManager = ContextProxy(lambda: _duckdb_ctx_var.get() or _default_duckdb_session)  # type: ignore[assignment]


# Tool Registry Integrations
@registry.register(name="register_table_in_duckdb", description="Registers a DataFrame into in-memory DuckDB")
def register_table_in_duckdb(table_name: str, df: pd.DataFrame) -> None:
    duckdb_session.register_dataframe(table_name, df)


@registry.register(name="append_chunk_to_duckdb", description="Appends a DataFrame chunk to in-memory DuckDB table")
def append_chunk_to_duckdb(table_name: str, chunk: pd.DataFrame) -> None:
    duckdb_session.append_chunk(table_name, chunk)


@registry.register(name="get_duckdb_table_schema", description="Retrieves column types of a DuckDB table")
def get_duckdb_table_schema(table_name: str) -> Dict[str, str]:
    return duckdb_session.get_schema(table_name)


@registry.register(name="get_duckdb_row_count", description="Gets total or valid row count for a table")
def get_duckdb_row_count(table_name: str, valid_only: bool = False) -> int:
    return duckdb_session.get_row_count(table_name, valid_only=valid_only)


@registry.register(name="reset_duckdb_session", description="Resets in-memory DuckDB session and frees memory")
def reset_duckdb_session() -> None:
    duckdb_session.reset()
