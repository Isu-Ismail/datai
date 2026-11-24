"""
datai DuckDB Analytical Engine Package.
Provides in-memory session management and query execution.
"""

from engine.duckdb.session import (
    DuckDBSessionManager,
    duckdb_session,
    register_table_in_duckdb,
    append_chunk_to_duckdb,
    get_duckdb_table_schema,
    get_duckdb_row_count,
    reset_duckdb_session,
)
from engine.duckdb.executor import (
    QueryExecutionError,
    create_clean_view,
    execute_query,
    query_metric,
    query_metric_delta,
    query_chart_data,
)

__all__ = [
    "DuckDBSessionManager",
    "duckdb_session",
    "register_table_in_duckdb",
    "append_chunk_to_duckdb",
    "get_duckdb_table_schema",
    "get_duckdb_row_count",
    "reset_duckdb_session",
    "QueryExecutionError",
    "create_clean_view",
    "execute_query",
    "query_metric",
    "query_metric_delta",
    "query_chart_data",
]
