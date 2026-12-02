"""
MCP JSON-RPC 2.0 Request Dispatcher.
"""

import json
import time
from typing import Any, Dict, Optional

from engine.duckdb.executor import QueryExecutionError
from engine.mcp.tools_dashboard import (
    _tool_activate_profile,
    _tool_create_dashboard,
    _tool_list_dashboards,
    _tool_list_profiles,
    _tool_push_dashboard_to_profile,
    _tool_push_dashboard_update,
    _tool_push_scratchpad_report,
    _tool_switch_dashboard,
    _tool_list_scratchpads,
    _tool_switch_scratchpad,
    _tool_get_dashboard_components,
)
from engine.mcp.tools_data import (
    _tool_checkout_table_version,
    _tool_clean_table_with_sql,
    _tool_create_table,
    _tool_deduplicate_table,
    _tool_get_table_history,
    _tool_materialize_table,
    _tool_mutate_table_data,
)
from engine.mcp.tools_query import _tool_execute_duckdb_sql, _tool_get_table_schema
from engine.mcp.tools_schema import MCP_TOOLS
from engine.mcp.transport import ws_manager


def handle_mcp_jsonrpc(payload: Dict[str, Any], state_obj: Any) -> Optional[Dict[str, Any]]:
    """Processes a single MCP JSON-RPC 2.0 message and returns the JSON-RPC response (or None for notifications)."""
    msg_id = payload.get("id")
    method = payload.get("method", "")
    params = payload.get("params") or {}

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
                "instructions": (
                    "Use datai MCP tools directly without reading local source files. "
                    "Batch DuckDB aggregations into 1-2 multi-CTE queries instead of many small queries. "
                    "Call get_dashboard_components once before pushing dashboards to see KPI icons, delta arrows, insights, and chart/rich widget schemas. "
                    "To create a separate dashboard, call push_dashboard_update with mode='new' and dashboard_name='<Name>'. "
                    "To create a separate scratchpad, call push_scratchpad_report with scratchpad_name='<Name>', title, and blocks."
                ),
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
            ctx = getattr(state_obj, "mcp_auth_context", None)
            write_tools = {
                "deduplicate_table",
                "clean_table_with_sql",
                "materialize_table",
                "checkout_table_version",
                "create_table",
                "mutate_table_data",
            }
            if ctx is not None:
                from engine.auth_db import auth_db
                active_pid = getattr(state_obj, "active_profile_id", "memory")
                effective_scope = auth_db.get_token_effective_scope(ctx, active_pid)
                if effective_scope is None and tool_name not in ("list_profiles", "activate_profile"):
                    raise PermissionError(
                        f"MCP token does not have access to active profile '{active_pid}'."
                    )
                if tool_name in write_tools:
                    if effective_scope == "read_only":
                        raise PermissionError(
                            f"Token scope 'read_only' on profile '{active_pid}' cannot execute '{tool_name}'. "
                            "Read-only tokens can query data and build dashboards, but cannot edit or upload table data."
                        )
                    if active_pid != "memory":
                        role = auth_db.get_user_profile_role(
                            ctx["user_id"],
                            active_pid,
                            is_admin=(ctx.get("role") == "admin"),
                        )
                        if role not in ("admin", "owner", "editor"):
                            raise PermissionError(
                                f"Your role on profile '{active_pid}' is '{role or 'none'}' (read-only). Cannot modify data."
                            )

            if tool_name == "get_table_schema":
                output = _tool_get_table_schema(state_obj)
                detail = f"Inspected schema for {output.get('file_name', 'dataset')}"
            elif tool_name == "execute_duckdb_sql":
                output = _tool_execute_duckdb_sql(tool_args, state_obj)
                detail = f"SQL ({output.get('row_count', 0)} rows): {str(tool_args.get('sql', ''))[:75]}"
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
            elif tool_name == "push_scratchpad_report":
                output = _tool_push_scratchpad_report(tool_args, state_obj)
                detail = f"Composed Scratchpad '{output.get('title')}' ({output.get('blocks_count')} blocks)"
            elif tool_name == "list_profiles":
                output = _tool_list_profiles(state_obj)
                detail = f"Listed {len(output.get('profiles', []))} profile(s) (active: {output.get('active_profile')})"
            elif tool_name == "activate_profile":
                output = _tool_activate_profile(tool_args, state_obj)
                detail = f"Switched profile -> {output.get('active_profile')}"
            elif tool_name == "push_dashboard_to_profile":
                output = _tool_push_dashboard_to_profile(tool_args, state_obj)
                detail = f"Pushed '{output.get('dashboard_name')}' to profile '{output.get('profile_id')}'"
            elif tool_name == "create_table":
                output = _tool_create_table(tool_args, state_obj)
                detail = f"Created table '{output.get('table_name')}' ({len(output.get('columns', []))} cols)"
            elif tool_name == "mutate_table_data":
                output = _tool_mutate_table_data(tool_args, state_obj)
                detail = f"Mutated {output.get('affected_tables')} (dropped: {output.get('dropped_tables')})"
            elif tool_name == "list_dashboards":
                output = _tool_list_dashboards(state_obj)
                detail = f"Listed {len(output.get('dashboards', []))} dashboard(s)"
            elif tool_name == "create_dashboard":
                output = _tool_create_dashboard(tool_args, state_obj)
                detail = f"Created dashboard '{output.get('title')}'"
            elif tool_name == "switch_dashboard":
                output = _tool_switch_dashboard(tool_args, state_obj)
                detail = f"Switched dashboard -> '{output.get('active_dashboard_id')}'"
            elif tool_name == "list_scratchpads":
                output = _tool_list_scratchpads(state_obj)
                detail = f"Listed {len(output.get('scratchpads', []))} scratchpads"
            elif tool_name == "switch_scratchpad":
                output = _tool_switch_scratchpad(tool_args, state_obj)
                detail = f"Switched scratchpad -> '{output.get('active_scratchpad_id')}'"
            elif tool_name == "get_dashboard_components":
                output = _tool_get_dashboard_components()
                detail = "Listed dashboard component schemas & styling options"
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
        except (QueryExecutionError, ValueError, PermissionError, Exception) as exc:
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
