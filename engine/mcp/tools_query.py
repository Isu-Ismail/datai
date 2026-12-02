"""
MCP Read-Only Schema Inspection & DuckDB Query Tools.
"""

from typing import Any, Dict, List

from engine.duckdb.executor import execute_query
from engine.mcp.transport import airlock_table_aliases, rewrite_sql_tables_to_airlock
from engine.sanitizer.validator import AUDIT_COLUMN


def _inspect_df_columns(df: Any) -> List[Dict[str, Any]]:
    columns_info = []
    for col in df.columns:
        if col == AUDIT_COLUMN:
            continue
        null_cnt = int(df[col].isna().sum())
        samples = [str(v) for v in df[col].dropna().head(3).tolist()]
        columns_info.append({
            "name": col,
            "dtype": str(df[col].dtype),
            "unique_count": int(df[col].nunique()),
            "null_count": null_cnt,
            "samples": samples,
        })
    return columns_info


def _tool_get_table_schema(state_obj: Any) -> Dict[str, Any]:
    if state_obj.active_df is None or state_obj.active_df.empty:
        return {"error": "No dataset currently loaded in DuckDB. Ask the user to upload a CSV or Excel file."}

    airlock_on = bool(getattr(state_obj, "airlock_enabled", False) and getattr(state_obj, "mask_vault", None))
    primary_name = getattr(state_obj, "primary_table", None) or "data"
    df = state_obj.active_df
    total_rows = len(df)
    clean_rows = int(df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in df.columns else total_rows

    if airlock_on:
        sample_df = state_obj.mask_vault.mask_dataframe(primary_name, df.head(50))
        columns_info = _inspect_df_columns(sample_df)
    else:
        columns_info = _inspect_df_columns(df)

    active_tables = []
    tables_dict = getattr(state_obj, "tables", {}) or {}

    for t_name, entry in tables_dict.items():
        t_df = entry.active_df
        t_total = len(t_df)
        t_clean = int(t_df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in t_df.columns else t_total
        t_sample_df = state_obj.mask_vault.mask_dataframe(t_name, t_df.head(50)) if airlock_on else t_df
        active_tables.append({
            "table_name": t_name,
            "file_name": entry.file_name,
            "is_primary": t_name == primary_name,
            "total_rows": t_total,
            "clean_rows": t_clean,
            "quarantine_rows": t_total - t_clean,
            "audit_column": AUDIT_COLUMN,
            "columns": _inspect_df_columns(t_sample_df),
        })

    import server as srv
    relationships = srv._detect_relationships() if hasattr(srv, "_detect_relationships") else []

    return {
        "file_name": state_obj.file_name,
        "primary_table": primary_name,
        "airlock_enabled": airlock_on,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": total_rows - clean_rows,
        "audit_column": AUDIT_COLUMN,
        "tables": list(tables_dict.keys()),
        "columns": columns_info,
        "active_tables": active_tables,
        "relationships": relationships,
    }


def _tool_execute_duckdb_sql(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    if state_obj.active_df is None or state_obj.active_df.empty:
        raise ValueError("No dataset currently loaded in DuckDB.")

    sql = str(args.get("sql", "")).strip().rstrip(";")
    if not sql:
        raise ValueError("Missing 'sql' parameter.")

    airlock_on = bool(getattr(state_obj, "airlock_enabled", False) and getattr(state_obj, "mask_vault", None))
    exec_sql = sql
    if airlock_on:
        fwd_aliases, _ = airlock_table_aliases(state_obj)
        exec_sql = rewrite_sql_tables_to_airlock(sql, fwd_aliases)

    res_df = execute_query(exec_sql, enforce_audit_filter=False)
    records = res_df.head(100).to_dict(orient="records")
    return {
        "airlock_enabled": airlock_on,
        "row_count": len(res_df),
        "returned_rows": len(records),
        "columns": list(res_df.columns),
        "data": records,
    }
