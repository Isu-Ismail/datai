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

from engine.duckdb.executor import execute_query, QueryExecutionError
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
            "Returns the active spreadsheet metadata, column names, DuckDB types, null counts, "
            "and sample rows for the in-memory DuckDB table 'clean_data' (and raw 'data' with __is_valid_audit)."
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
            "Executes a read-only DuckDB SQL query against table 'clean_data' (verified clean rows) "
            "or 'data' (all rows including __is_valid_audit = 0). Returns up to 100 rows as JSON."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "sql": {
                    "type": "string",
                    "description": "Valid read-only DuckDB SELECT query (e.g. SELECT district, COUNT(*) AS count FROM clean_data GROUP BY district ORDER BY count DESC LIMIT 10)",
                }
            },
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "push_dashboard_update",
        "description": (
            "Updates the live datai dashboard with KPI metrics, charts, and an executive narrative insight card. "
            "All SQL queries are validated in DuckDB and immediately pushed to the connected browser UI over WebSocket."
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
]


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

    df = state_obj.active_df
    total_rows = len(df)
    clean_rows = int(df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in df.columns else total_rows
    columns_info = _inspect_df_columns(df)

    # Multi-table details + relationship detection
    active_tables = []
    tables_dict = getattr(state_obj, "tables", {}) or {}
    primary_name = getattr(state_obj, "primary_table", None)

    for t_name, entry in tables_dict.items():
        t_df = entry.active_df
        t_total = len(t_df)
        t_clean = int(t_df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in t_df.columns else t_total
        active_tables.append({
            "table_name": t_name,
            "raw_table_name": entry.raw_table_name,
            "file_name": entry.file_name,
            "is_primary": t_name == primary_name,
            "total_rows": t_total,
            "clean_rows": t_clean,
            "quarantine_rows": t_total - t_clean,
            "columns": _inspect_df_columns(t_df),
        })

    relationships = []
    t_names = list(tables_dict.keys())
    for i in range(len(t_names)):
        for j in range(i + 1, len(t_names)):
            t1, t2 = t_names[i], t_names[j]
            cols1 = {c.lower(): c for c in tables_dict[t1].active_df.columns if c != AUDIT_COLUMN}
            cols2 = {c.lower(): c for c in tables_dict[t2].active_df.columns if c != AUDIT_COLUMN}
            for lower_col, orig1 in cols1.items():
                if lower_col in cols2:
                    relationships.append({
                        "from_table": t1,
                        "from_col": orig1,
                        "to_table": t2,
                        "to_col": cols2[lower_col],
                    })

    return {
        "file_name": state_obj.file_name,
        "primary_table": primary_name or "clean_data",
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": total_rows - clean_rows,
        "tables": ["clean_data", "data"] + list(tables_dict.keys()),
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

    res_df = execute_query(sql, enforce_audit_filter=False)
    records = res_df.head(100).to_dict(orient="records")
    return {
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

    # Validate every metric SQL in DuckDB before applying
    validated_metrics = []
    for m in metrics:
        m_sql = str(m.get("sql", "")).strip().rstrip(";")
        if m_sql:
            execute_query(m_sql, enforce_audit_filter=False)
        validated_metrics.append(m)

    # Validate every chart SQL in DuckDB before applying
    validated_charts = []
    for c in charts:
        c_sql = str(c.get("sql", "")).strip().rstrip(";")
        if c_sql:
            execute_query(c_sql, enforce_audit_filter=False)
        validated_charts.append(c)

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
