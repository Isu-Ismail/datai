"""
datai Live WebSocket Hub & Model Context Protocol (MCP) Server.

Provides:
1. A single persistent WebSocket (/ws) for real-time bidirectional backend-to-UI sync.
2. Standard MCP endpoints (/mcp for Streamable HTTP, /mcp/sse + /mcp/messages for SSE)
   exposing DuckDB schema inspection, SQL execution, and live dashboard pushing
   for external Gemini Pro / Antigravity / Claude / Cursor agents.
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

from engine.duckdb.executor import execute_query, QueryExecutionError
from engine.rehydrator.ast_rewriter import rehydrate_sql
from engine.sanitizer.validator import AUDIT_COLUMN

logger = logging.getLogger("datai-mcp-hub")


class WebSocketManager:
    """Manages active browser WebSocket connections and broadcasts real-time events."""

    def __init__(self) -> None:
        self.active_connections: List[WebSocket] = []
        self.mcp_activity_log: List[Dict[str, Any]] = []
        self.sse_sessions: Dict[str, asyncio.Queue[Optional[Dict[str, Any]]]] = {}
        self.main_loop: Optional[asyncio.AbstractEventLoop] = None

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.main_loop = loop

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, event: str, data: Any = None) -> None:
        """Broadcasts a JSON event to all connected browser clients."""
        payload = json.dumps({"event": event, "data": data, "timestamp": int(time.time() * 1000)})
        stale: List[WebSocket] = []
        for connection in list(self.active_connections):
            try:
                await connection.send_text(payload)
            except Exception:
                stale.append(connection)
        for conn in stale:
            self.disconnect(conn)

    def broadcast_threadsafe(self, event: str, data: Any = None) -> None:
        """Schedules a broadcast safely from either an async handler or sync threadpool route."""
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.broadcast(event, data))
        except RuntimeError:
            if self.main_loop and not self.main_loop.is_closed():
                asyncio.run_coroutine_threadsafe(self.broadcast(event, data), self.main_loop)

    def record_mcp_activity(
        self,
        tool: str,
        detail: str,
        latency_ms: int,
        status: str = "success",
    ) -> Dict[str, Any]:
        """Logs an external MCP tool invocation and pushes it to the UI."""
        entry = {
            "id": f"mcp_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}",
            "tool": tool,
            "detail": detail,
            "latency_ms": latency_ms,
            "status": status,
            "timestamp": time.strftime("%H:%M:%S"),
        }
        self.mcp_activity_log.insert(0, entry)
        self.mcp_activity_log = self.mcp_activity_log[:30]
        self.broadcast_threadsafe("MCP_ACTIVITY", entry)
        return entry


ws_manager = WebSocketManager()


MCP_TOOLS = [
    {
        "name": "get_table_schema",
        "description": (
            "Returns metadata, column names, DuckDB types, null counts, and row counts (total, clean, quarantine) "
            "for all loaded DuckDB tables. Each table contains ALL rows with a `__is_valid_audit` column "
            "(1 = valid/clean, 0 = invalid/quarantined) — there are no separate clean_data or raw_* tables."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "execute_duckdb_sql",
        "description": (
            "Executes a read-only DuckDB SELECT query against any loaded table. "
            "Each table contains ALL rows with `__is_valid_audit` (1 = valid, 0 = invalid/quarantined). "
            "For standard clean analytics, filter `WHERE __is_valid_audit = 1` first; omit the filter or use "
            "`WHERE __is_valid_audit = 0` when auditing or intentionally including invalid rows. "
            "Skip missing/null values cleanly (`WHERE col IS NOT NULL`). Returns up to 100 rows as JSON."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "sql": {
                    "type": "string",
                    "description": "Valid read-only DuckDB SELECT query (e.g. SELECT district, COUNT(*) AS count FROM table1 WHERE __is_valid_audit = 1 AND district IS NOT NULL GROUP BY district ORDER BY count DESC LIMIT 10)",
                }
            },
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "push_dashboard_update",
        "description": (
            "Updates the live datai dashboard with KPI metrics, charts, tables, and an executive narrative insight card. "
            "Each table contains ALL rows with `__is_valid_audit` (1 = valid, 0 = invalid): filter `WHERE __is_valid_audit = 1` "
            "for clean metrics/charts unless intentionally showing quarantined or all rows, and skip missing/null values "
            "(`IS NOT NULL`) cleanly. All SQL queries are validated in DuckDB and immediately pushed to the browser UI over WebSocket."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Executive dashboard title (e.g. 'Tamil Nadu Institutions Intelligence')",
                },
                "metrics": {
                    "type": "array",
                    "description": "Up to 4 KPI cards: [{id, title, sql, delta, unit, icon, subtext, is_quarantine}]",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "title": {"type": "string"},
                            "sql": {"type": "string"},
                            "delta": {"type": ["string", "null"]},
                            "unit": {"type": ["string", "null"]},
                            "icon": {"type": ["string", "null"]},
                            "subtext": {"type": ["string", "null"]},
                            "is_quarantine": {"type": "boolean"},
                        },
                        "required": ["id", "title", "sql"],
                    },
                },
                "charts": {
                    "type": "array",
                    "description": (
                        "Dashboard widgets/charts rendered in a 12-column grid. Supported types: "
                        "'bar', 'horizontal_bar', 'stacked_bar', 'donut', 'line', 'treemap', "
                        "'table' (interactive searchable table), 'quality_card' (column completeness bars), "
                        "'progress' (target/coverage bars), 'recommendations' (structured action items). "
                        "Any custom 'id' renders automatically; optional 'col_span' (6 or 12)."
                    ),
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "title": {"type": "string"},
                            "type": {
                                "type": "string",
                                "enum": [
                                    "bar",
                                    "horizontal_bar",
                                    "stacked_bar",
                                    "donut",
                                    "line",
                                    "treemap",
                                    "table",
                                    "quality_card",
                                    "progress",
                                    "recommendations",
                                ],
                            },
                            "sql": {"type": "string", "description": "DuckDB SQL query (optional for quality_card/recommendations if items provided)"},
                            "col_span": {"type": "integer", "enum": [6, 12]},
                            "max_rows": {"type": "integer"},
                            "highlight_nulls": {"type": "boolean"},
                            "items": {
                                "type": "array",
                                "description": "Optional static items for recommendations ([{title, description, priority: 'High'|'Medium'|'Low', impact}]) or quality_card.",
                                "items": {"type": "object"},
                            },
                        },
                        "required": ["id", "title", "type"],
                    },
                },
                "insights": {
                    "type": "object",
                    "description": "Executive narrative insight card",
                    "properties": {
                        "summary": {"type": "string"},
                        "key_findings": {"type": "array", "items": {"type": "string"}},
                        "quality_notes": {"type": "string"},
                        "provider": {"type": "string"},
                    },
                },
            },
            "required": ["title", "metrics", "charts"],
            "additionalProperties": False,
        },
    },
    {
        "name": "deduplicate_table",
        "description": (
            "Deterministically deduplicates a loaded DuckDB table in memory and records a reversible Git-style commit. "
            "Strategies: 'exact' (identical rows), 'most_complete' (keeps richest row per key), "
            "'coalesce_merge' (fills nulls & unions semicolon-separated lists), or 'quarantine_conflicts' (flags extra key duplicates with __is_valid_audit = 0)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_name": {"type": "string", "description": "Target table name (e.g. 'system_1')"},
                "key_columns": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Key columns to deduplicate on (e.g. ['product_id', 'option_id']). Omit or pass [] for exact full-row deduplication.",
                },
                "strategy": {
                    "type": "string",
                    "enum": ["exact", "most_complete", "coalesce_merge", "quarantine_conflicts"],
                    "description": "Conflict resolution strategy.",
                },
            },
            "required": ["table_name", "strategy"],
            "additionalProperties": False,
        },
    },
    {
        "name": "clean_table_with_sql",
        "description": (
            "Transforms an existing table in-memory using a validated read-only DuckDB SELECT query "
            "(e.g., filling NULL business_unit_code via JOIN or normalizing values) and records a reversible commit without mutating v0 raw_df."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_name": {"type": "string", "description": "Existing table name to update"},
                "select_sql": {"type": "string", "description": "Read-only DuckDB SELECT query producing the cleaned table rows"},
                "summary": {"type": "string", "description": "Short human-readable commit message explaining the cleanup"},
            },
            "required": ["table_name", "select_sql", "summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "materialize_table",
        "description": (
            "Creates or updates a new analytical/golden-master table (e.g. 'trusted_article_master') in DuckDB "
            "from a read-only SELECT query joining existing tables."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_table": {"type": "string", "description": "New table name (lowercase letters, numbers, underscores)"},
                "select_sql": {"type": "string", "description": "Read-only DuckDB SELECT query"},
                "summary": {"type": "string", "description": "Optional description of the materialized table"},
            },
            "required": ["target_table", "select_sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_table_history",
        "description": "Returns the Git-style commit history (v0, c1, c2...) and active HEAD commit ID for a table.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_name": {"type": "string", "description": "Target table name"},
            },
            "required": ["table_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "checkout_table_version",
        "description": "Non-destructively switches a table's active HEAD to any commit (v0, c1, c2...) without deleting newer commits.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_name": {"type": "string"},
                "commit_id": {"type": "string", "description": "Commit ID such as 'v0', 'c1', 'c2'"},
            },
            "required": ["table_name", "commit_id"],
            "additionalProperties": False,
        },
    },
]


def _airlock_table_aliases(state_obj: Any) -> tuple[Dict[str, str], Dict[str, str]]:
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


def _rewrite_sql_tables_to_airlock(sql: str, forward_aliases: Dict[str, str]) -> str:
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

    # Multi-table details + relationship detection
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
        fwd_aliases, _ = _airlock_table_aliases(state_obj)
        exec_sql = _rewrite_sql_tables_to_airlock(sql, fwd_aliases)

    res_df = execute_query(exec_sql, enforce_audit_filter=False)
    records = res_df.head(100).to_dict(orient="records")
    return {
        "airlock_enabled": airlock_on,
        "row_count": len(res_df),
        "returned_rows": len(records),
        "columns": list(res_df.columns),
        "data": records,
    }


def _tool_push_dashboard_update(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    if state_obj.active_df is None or state_obj.active_df.empty:
        raise ValueError("No dataset currently loaded in DuckDB.")

    title = str(args.get("title") or "datai Dashboard")
    metrics = args.get("metrics") or []
    charts = (args.get("charts") or []) + (args.get("widgets") or [])
    insights = args.get("insights")

    airlock_on = bool(getattr(state_obj, "airlock_enabled", False) and getattr(state_obj, "mask_vault", None))
    _, rev_aliases = _airlock_table_aliases(state_obj) if airlock_on else ({}, {})

    def _maybe_rehydrate_widget(widget: Dict[str, Any]) -> Dict[str, Any]:
        item = dict(widget)
        w_sql = str(item.get("sql", "")).strip().rstrip(";")
        if w_sql:
            if airlock_on:
                reh = rehydrate_sql(w_sql, state_obj.mask_vault, table_aliases=rev_aliases)
                if reh.rehydrated_sql != w_sql:
                    item["masked_sql"] = w_sql
                w_sql = reh.rehydrated_sql
                item["sql"] = w_sql
            execute_query(w_sql, enforce_audit_filter=False)
        return item

    validated_metrics = [_maybe_rehydrate_widget(m) for m in metrics]
    validated_charts = [_maybe_rehydrate_widget(c) for c in charts]

    new_blueprint: Dict[str, Any] = {
        "title": title,
        "description": "Live blueprint pushed by external MCP AI agent",
        "is_empty": False,
        "metrics": validated_metrics,
        "charts": validated_charts,
    }
    if insights:
        if "provider" not in insights:
            insights["provider"] = "MCP External Agent"
        new_blueprint["insights"] = insights

    state_obj.custom_dashboard = new_blueprint
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "mcp", "title": title})

    return {
        "status": "applied",
        "message": "Dashboard updated and pushed to live UI via WebSocket.",
        "metrics_count": len(validated_metrics),
        "charts_count": len(validated_charts),
    }


def _tool_deduplicate_table(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    from engine.versioning import apply_commit_op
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
    from engine.versioning import apply_commit_op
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
        _, rev_aliases = _airlock_table_aliases(state_obj)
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
    from engine.sanitizer.header import sanitize_column_names
    from engine.sanitizer.validator import clean_and_flag_dataframe, strip_audit_column
    import server as srv

    raw_target = str(args.get("target_table", "")).strip()
    select_sql = str(args.get("select_sql", "")).strip().rstrip(";")
    summary = str(args.get("summary") or "Materialized by AI MCP").strip()

    if not raw_target or not select_sql:
        raise ValueError("Both 'target_table' and 'select_sql' are required.")

    airlock_on = bool(getattr(state_obj, "airlock_enabled", False) and getattr(state_obj, "mask_vault", None))
    if airlock_on:
        _, rev_aliases = _airlock_table_aliases(state_obj)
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
    import server as srv
    table_name = str(args.get("table_name", "")).strip()
    commit_id = str(args.get("commit_id", "")).strip()
    return srv.checkout_table_version(table_name, commit_id)


def handle_mcp_jsonrpc(payload: Dict[str, Any], state_obj: Any) -> Optional[Dict[str, Any]]:
    """Processes a single MCP JSON-RPC 2.0 message and returns the JSON-RPC response (or None for notifications)."""
    msg_id = payload.get("id")
    method = payload.get("method", "")
    params = payload.get("params") or {}

    # Notifications have no 'id'
    if msg_id is None:
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "datai-bi-mcp", "version": "1.4.0"},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": MCP_TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        t0 = time.time()

        try:
            if tool_name == "get_table_schema":
                output = _tool_get_table_schema(state_obj)
                detail = f"Inspected schema for {output.get('file_name', 'dataset')}"
            elif tool_name == "execute_duckdb_sql":
                output = _tool_execute_duckdb_sql(tool_args, state_obj)
                sql_preview = str(tool_args.get("sql", ""))[:75]
                detail = f"SQL ({output.get('row_count', 0)} rows): {sql_preview}"
            elif tool_name == "push_dashboard_update":
                output = _tool_push_dashboard_update(tool_args, state_obj)
                detail = f"Pushed dashboard '{tool_args.get('title', 'Custom')}' ({output.get('charts_count')} charts)"
            elif tool_name == "deduplicate_table":
                output = _tool_deduplicate_table(tool_args, state_obj)
                detail = f"Deduplicated {output.get('table_name')} ({output.get('before_rows')} -> {output.get('after_rows')})"
            elif tool_name == "clean_table_with_sql":
                output = _tool_clean_table_with_sql(tool_args, state_obj)
                detail = f"Cleaned {output.get('table_name')}: {tool_args.get('summary', '')[:50]}"
            elif tool_name == "materialize_table":
                output = _tool_materialize_table(tool_args, state_obj)
                detail = f"Materialized '{output.get('table_name')}' ({output.get('rows')} rows)"
            elif tool_name == "get_table_history":
                output = _tool_get_table_history(tool_args, state_obj)
                detail = f"Inspected history for {output.get('table_name')} (HEAD: {output.get('head_commit_id')})"
            elif tool_name == "checkout_table_version":
                output = _tool_checkout_table_version(tool_args, state_obj)
                detail = f"Checked out {output.get('table_name')} @ {output.get('head_commit_id')}"
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
                }

            latency_ms = max(1, int((time.time() - t0) * 1000))
            ws_manager.record_mcp_activity(tool=tool_name, detail=detail, latency_ms=latency_ms, status="success")

            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(output, default=str)}],
                    "isError": False,
                },
            }
        except (QueryExecutionError, ValueError, Exception) as exc:
            latency_ms = max(1, int((time.time() - t0) * 1000))
            ws_manager.record_mcp_activity(tool=tool_name, detail=str(exc), latency_ms=latency_ms, status="error")
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }
