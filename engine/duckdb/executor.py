"""
datai Analytical SQL Query Executor.

Executes analytical queries over the in-memory DuckDB session, automatically
enforcing the `__is_valid_audit = 1` filter to exclude quarantined records
from business charts and KPI metrics.
"""

import re
from typing import Any, Dict, Optional, Tuple, Union
import pandas as pd

from engine.registry import registry
from engine.sanitizer.validator import AUDIT_COLUMN
from engine.duckdb.session import duckdb_session


class QueryExecutionError(Exception):
    """Raised when an analytical SQL query fails execution."""
    pass


@registry.register(name="create_clean_view", description="Creates an in-memory view of validated records only")
def create_clean_view(table_name: str, view_name: Optional[str] = None) -> str:
    """
    Creates a dedicated virtual view in DuckDB named `clean_<table_name>`
    containing only records where `__is_valid_audit = 1`.
    """
    target_view = view_name or f"clean_{table_name}"
    schema = duckdb_session.get_schema(table_name)

    cur = duckdb_session.conn.cursor()
    try:
        if AUDIT_COLUMN in schema:
            cur.execute(
                f"CREATE OR REPLACE VIEW {target_view} AS "
                f"SELECT * FROM {table_name} WHERE {AUDIT_COLUMN} = 1"
            )
        else:
            cur.execute(f"CREATE OR REPLACE VIEW {target_view} AS SELECT * FROM {table_name}")
    finally:
        cur.close()

    return target_view


@registry.register(name="execute_query", description="Executes analytical SQL and returns a DataFrame")
def execute_query(
    sql_query: str,
    enforce_audit_filter: bool = True,
    source_table: str = "data",
    filters: Optional[Dict[str, str]] = None,
) -> pd.DataFrame:
    """
    Executes an analytical SQL query against the active DuckDB in-memory session.
    If `enforce_audit_filter` is True, rewrites references of `source_table` to
    `clean_<source_table>` unless already explicitly filtered.
    If `filters` is provided, wraps `clean_<source_table>` in a parameterized CTE
    so all downstream aggregations and metrics are sliced safely.
    """
    query_str = sql_query.strip()

    # Prohibit destructive SQL modifications in analytical mode
    prohibited = ["drop table", "truncate", "alter system", "delete from", "update "]
    for token in prohibited:
        if token in query_str.lower():
            raise QueryExecutionError(f"Prohibited destructive keyword detected in analytical query: '{token}'")

    clean_view_name = f"clean_{source_table}"

    # Enforce audit filter by rewriting table references to the clean view if present
    if enforce_audit_filter and AUDIT_COLUMN not in query_str:
        if duckdb_session.has_table(clean_view_name):
            # Substitute word boundaries of source_table with clean view
            query_str = re.sub(
                rf"\b{re.escape(source_table)}\b",
                clean_view_name,
                query_str,
                flags=re.IGNORECASE,
            )

    params = []
    if filters and duckdb_session.has_table(clean_view_name):
        schema = duckdb_session.get_schema(clean_view_name)
        valid_filters = [
            (col, str(val))
            for col, val in filters.items()
            if col in schema and col != AUDIT_COLUMN and val is not None and str(val).strip() != ""
        ]
        if valid_filters:
            rewritten = re.sub(
                rf"\b({re.escape(clean_view_name)}|df)\b",
                "__filtered_clean_data",
                query_str,
                flags=re.IGNORECASE,
            )
            if "__filtered_clean_data" in rewritten:
                where_parts = []
                for col, val in valid_filters:
                    safe_col = '"' + col.replace('"', '""') + '"'
                    where_parts.append(f"CAST({safe_col} AS VARCHAR) = ?")
                    params.append(val)
                where_sql = " AND ".join(where_parts)
                cte_def = f"__filtered_clean_data AS (SELECT * FROM {clean_view_name} WHERE {where_sql})"

                stripped = rewritten.lstrip()
                if stripped.upper().startswith("WITH "):
                    query_str = re.sub(
                        r"^\s*WITH\s+",
                        f"WITH {cte_def}, ",
                        rewritten,
                        count=1,
                        flags=re.IGNORECASE,
                    )
                else:
                    query_str = f"WITH {cte_def} {rewritten}"

    cur = duckdb_session.conn.cursor()
    try:
        if params:
            result_df = cur.execute(query_str, params).df()
        else:
            result_df = cur.execute(query_str).df()
        return result_df
    except Exception as exc:
        raise QueryExecutionError(
            f"Failed to execute SQL query '{query_str}': {str(exc)}"
        ) from exc
    finally:
        cur.close()


@registry.register(name="query_metric", description="Executes query and extracts single scalar KPI value")
def query_metric(
    sql_query: str,
    default: Any = 0,
    filters: Optional[Dict[str, str]] = None,
) -> Any:
    """
    Executes a query and extracts the scalar value from the first row and column.
    Safely returns `default` if the query returns no rows.
    """
    df = execute_query(sql_query, filters=filters)
    if df.empty or df.shape[1] == 0:
        return default

    val = df.iloc[0, 0]
    if pd.isna(val):
        return default
    return val


@registry.register(name="query_metric_delta", description="Executes query and extracts value and delta string")
def query_metric_delta(
    sql_query: str,
    default_val: Any = 0,
    default_delta: Optional[str] = None,
) -> Tuple[Any, Optional[str]]:
    """
    Executes a query and extracts (value, delta) for trend/delta metric cards.
    Expects Column 0 to be the value and Column 1 to be the delta label/value.
    """
    df = execute_query(sql_query)
    if df.empty or df.shape[1] == 0:
        return default_val, default_delta

    val = df.iloc[0, 0]
    val = default_val if pd.isna(val) else val

    delta_str = default_delta
    if df.shape[1] >= 2:
        raw_delta = df.iloc[0, 1]
        delta_str = str(raw_delta) if not pd.isna(raw_delta) else default_delta

    return val, delta_str


@registry.register(name="query_chart_data", description="Executes query and returns formatted DataFrame for charts")
def query_chart_data(sql_query: str, filters: Optional[Dict[str, str]] = None) -> pd.DataFrame:
    """Convenience alias for executing queries destined for charts."""
    return execute_query(sql_query, filters=filters)
