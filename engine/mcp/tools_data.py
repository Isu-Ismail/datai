"""
MCP Data Cleaning, Versioning, Schema Creation, and Migration Tools.
"""

from typing import Any, Dict, List
import pandas as pd
import sqlglot
from sqlglot import exp

from engine.duckdb.executor import execute_query
from engine.duckdb.session import duckdb_session
from engine.mcp.transport import airlock_table_aliases, require_ai_permission, ws_manager
from engine.rehydrator.ast_rewriter import rehydrate_sql
from engine.sanitizer.header import sanitize_column_names
from engine.sanitizer.validator import AUDIT_COLUMN, clean_and_flag_dataframe, strip_audit_column
from engine.versioning import apply_commit_op


def _tool_deduplicate_table(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    require_ai_permission(state_obj, "read_write")
    import server as srv

    table_name = str(args.get("table_name", "")).strip()
    key_columns = list(args.get("key_columns") or [])
    strategy = str(args.get("strategy") or "most_complete")

    if not table_name or table_name not in state_obj.tables:
        raise ValueError(f"Table '{table_name}' not found.")

    entry = state_obj.tables[table_name]
    before_rows = len(entry.active_df)
    new_df, new_req = apply_commit_op(
        entry.active_df,
        required_columns=entry.required_columns,
        table_name=table_name,
        op_type="deduplicate",
        op_params={"key_columns": key_columns, "strategy": strategy},
    )
    after_rows = len(new_df)
    key_desc = ", ".join(key_columns) if key_columns else "all columns"
    summary = f"Deduplicated ({key_desc}) via {strategy} ({before_rows - after_rows} rows removed)"
    commit_rec = srv.record_table_commit(
        entry,
        author="AI MCP",
        summary=summary,
        op_type="deduplicate",
        op_params={"key_columns": key_columns, "strategy": strategy},
        new_df=new_df,
        new_req_cols=new_req,
    )
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "mcp_dedup", "table": table_name})
    return {
        "status": "applied",
        "table_name": table_name,
        "before_rows": before_rows,
        "after_rows": after_rows,
        "commit": commit_rec,
    }


def _tool_clean_table_with_sql(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    require_ai_permission(state_obj, "read_write")
    import server as srv

    table_name = str(args.get("table_name", "")).strip()
    select_sql = str(args.get("select_sql", "")).strip()
    summary = str(args.get("summary") or "AI SQL cleanup").strip()

    if not table_name or table_name not in state_obj.tables:
        raise ValueError(f"Table '{table_name}' not found.")
    if not select_sql:
        raise ValueError("Missing 'select_sql' parameter.")

    airlock_on = bool(getattr(state_obj, "airlock_enabled", False) and getattr(state_obj, "mask_vault", None))
    if airlock_on:
        _, rev_aliases = airlock_table_aliases(state_obj)
        select_sql = rehydrate_sql(select_sql, state_obj.mask_vault, table_aliases=rev_aliases).rehydrated_sql

    entry = state_obj.tables[table_name]
    other_tables = {k: v.active_df for k, v in state_obj.tables.items() if k != table_name}
    new_df, new_req = apply_commit_op(
        entry.active_df,
        required_columns=entry.required_columns,
        table_name=table_name,
        op_type="sql_transform",
        op_params={"sql": select_sql},
        other_tables=other_tables,
    )
    commit_rec = srv.record_table_commit(
        entry,
        author="AI MCP",
        summary=summary,
        op_type="sql_transform",
        op_params={"sql": select_sql},
        new_df=new_df,
        new_req_cols=new_req,
    )
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "mcp_clean_sql", "table": table_name})
    return {"status": "applied", "table_name": table_name, "commit": commit_rec}


def _tool_materialize_table(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    require_ai_permission(state_obj, "read_write")
    import server as srv

    raw_target = str(args.get("target_table", "")).strip()
    select_sql = str(args.get("select_sql", "")).strip().rstrip(";")
    summary = str(args.get("summary") or "Materialized by AI MCP").strip()

    if not raw_target or not select_sql:
        raise ValueError("Both 'target_table' and 'select_sql' are required.")

    airlock_on = bool(getattr(state_obj, "airlock_enabled", False) and getattr(state_obj, "mask_vault", None))
    if airlock_on:
        _, rev_aliases = airlock_table_aliases(state_obj)
        select_sql = rehydrate_sql(select_sql, state_obj.mask_vault, table_aliases=rev_aliases).rehydrated_sql

    target_name = srv._sanitize_custom_table_name(raw_target)
    res_df = execute_query(select_sql, enforce_audit_filter=False)
    if AUDIT_COLUMN in res_df.columns:
        res_df = strip_audit_column(res_df)
    res_df.columns = sanitize_column_names(res_df.columns)
    non_null = [c for c in res_df.columns if res_df[c].notna().all()]
    req_cols = non_null if non_null else list(res_df.columns[:2])
    flagged_df = clean_and_flag_dataframe(res_df, required_columns=req_cols)

    meta = srv._sync_dataframe(
        flagged_df,
        file_name=f"{summary} ({target_name})",
        raw_df=res_df.copy(),
        required_columns=req_cols,
        mode="append",
        custom_table_name=target_name,
    )
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "mcp_materialize", "table": meta["table_name"]})
    return {"status": "applied", "table_name": meta["table_name"], "rows": len(flagged_df)}


def _tool_get_table_history(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    import server as srv
    table_name = str(args.get("table_name", "")).strip()
    return srv.get_table_history(table_name)


def _tool_checkout_table_version(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    require_ai_permission(state_obj, "read_write")
    import server as srv
    table_name = str(args.get("table_name", "")).strip()
    commit_id = str(args.get("commit_id", "")).strip()
    return srv.checkout_table_version(table_name, commit_id)


def _tool_create_table(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    require_ai_permission(state_obj, "read_write")
    import server as srv

    raw_name = str(args.get("table_name") or "").strip()
    cols_spec = args.get("columns") or []
    rows_data = args.get("rows") or []
    if not raw_name or not cols_spec:
        raise ValueError("Both 'table_name' and 'columns' are required.")

    table_name = srv._sanitize_custom_table_name(raw_name)
    raw_col_names = [str(c.get("name", "")).strip() for c in cols_spec if str(c.get("name", "")).strip()]
    clean_cols = sanitize_column_names(raw_col_names)
    req_cols = [
        clean_cols[idx]
        for idx, c in enumerate(cols_spec)
        if idx < len(clean_cols) and bool(c.get("required"))
    ]

    if rows_data:
        df = pd.DataFrame(rows_data)
        for c in clean_cols:
            if c not in df.columns:
                df[c] = None
        df = df[clean_cols]
    else:
        df = pd.DataFrame({c: pd.Series(dtype="object") for c in clean_cols})

    flagged = clean_and_flag_dataframe(df, required_columns=req_cols)
    meta = srv._sync_dataframe(
        flagged,
        file_name=f"AI Created ({table_name})",
        raw_df=df.copy(),
        required_columns=req_cols,
        mode="append" if state_obj.tables else "replace",
        custom_table_name=table_name,
    )
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "mcp_create_table", "table": meta["table_name"]})
    return {"status": "created", "table_name": meta["table_name"], "columns": clean_cols, "required_columns": req_cols, "rows": len(flagged)}


def _tool_mutate_table_data(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    require_ai_permission(state_obj, "read_write")
    import server as srv

    raw_sql = str(args.get("sql") or "").strip()
    summary = str(args.get("summary") or "AI data mutation").strip()
    if not raw_sql:
        raise ValueError("Missing 'sql' parameter.")

    stmts = [s for s in sqlglot.parse(raw_sql, read="duckdb") if s is not None]
    if not stmts:
        raise ValueError("Could not parse SQL statement(s).")

    for st in stmts:
        if isinstance(st, (exp.Delete, exp.Drop)) or list(st.find_all(exp.Delete, exp.Drop)):
            require_ai_permission(state_obj, "full")
        elif not isinstance(st, (exp.Insert, exp.Update, exp.Create)):
            raise ValueError(f"Unsupported statement type for mutate_table_data: {type(st).__name__}")

    airlock_on = bool(getattr(state_obj, "airlock_enabled", False) and getattr(state_obj, "mask_vault", None))
    _, rev_aliases = airlock_table_aliases(state_obj) if airlock_on else ({}, {})

    affected_tables: List[str] = []
    dropped_tables: List[str] = []

    for st in stmts:
        stmt_sql = st.sql(dialect="duckdb")
        if airlock_on:
            stmt_sql = rehydrate_sql(stmt_sql, state_obj.mask_vault, table_aliases=rev_aliases).rehydrated_sql
        duckdb_session.conn.execute(stmt_sql)

        if isinstance(st, exp.Drop):
            tbl = st.find(exp.Table)
            t_name = tbl.name if tbl is not None else (st.this.name if hasattr(st.this, "name") else str(st.this).strip('"'))
            if t_name in state_obj.tables:
                duckdb_session.drop_table_or_view(state_obj.tables[t_name].raw_table_name)
                duckdb_session.drop_table_or_view(f"__airlock_{t_name}")
                del state_obj.tables[t_name]
                dropped_tables.append(t_name)
        else:
            for tbl_node in st.find_all(exp.Table):
                if tbl_node.name in state_obj.tables and tbl_node.name not in affected_tables:
                    affected_tables.append(tbl_node.name)

    for t_name in affected_tables:
        if t_name not in state_obj.tables or not duckdb_session.has_table(t_name):
            continue
        entry = state_obj.tables[t_name]
        updated_df = duckdb_session.conn.execute(f'SELECT * FROM "{t_name}"').df()
        clean_base = strip_audit_column(updated_df) if AUDIT_COLUMN in updated_df.columns else updated_df
        re_flagged = clean_and_flag_dataframe(clean_base, required_columns=entry.required_columns)
        srv.record_table_commit(
            entry,
            author="AI MCP",
            summary=summary,
            op_type="sql_mutation",
            op_params={"sql": raw_sql[:200]},
            new_df=re_flagged,
            new_req_cols=entry.required_columns,
        )

    if state_obj.primary_table and state_obj.primary_table not in state_obj.tables:
        if state_obj.tables:
            srv._set_primary_table(next(iter(state_obj.tables.keys())))
        else:
            state_obj.primary_table = None
            state_obj.active_df = None
    srv._persist_active_profile()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "mcp_mutate", "tables": affected_tables, "dropped": dropped_tables})
    return {"status": "applied", "affected_tables": affected_tables, "dropped_tables": dropped_tables}
