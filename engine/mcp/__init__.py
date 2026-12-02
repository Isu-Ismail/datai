"""
datai Modular MCP Hub & WebSocket Package.
"""

from engine.mcp.router import handle_mcp_jsonrpc
from engine.mcp.tools_dashboard import (
    _tool_activate_profile,
    _tool_create_dashboard,
    _tool_list_dashboards,
    _tool_list_profiles,
    _tool_push_dashboard_to_profile,
    _tool_push_dashboard_update,
    _tool_push_scratchpad_report,
    _tool_switch_dashboard,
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
from engine.mcp.tools_query import _inspect_df_columns, _tool_execute_duckdb_sql, _tool_get_table_schema
from engine.mcp.tools_schema import MCP_TOOLS
from engine.mcp.transport import WebSocketManager, ws_manager

__all__ = [
    "MCP_TOOLS",
    "WebSocketManager",
    "ws_manager",
    "handle_mcp_jsonrpc",
    "_inspect_df_columns",
    "_tool_get_table_schema",
    "_tool_execute_duckdb_sql",
    "_tool_push_dashboard_update",
    "_tool_deduplicate_table",
    "_tool_clean_table_with_sql",
    "_tool_materialize_table",
    "_tool_get_table_history",
    "_tool_checkout_table_version",
    "_tool_push_scratchpad_report",
    "_tool_list_profiles",
    "_tool_activate_profile",
    "_tool_push_dashboard_to_profile",
    "_tool_create_table",
    "_tool_mutate_table_data",
    "_tool_list_dashboards",
    "_tool_create_dashboard",
    "_tool_switch_dashboard",
]
