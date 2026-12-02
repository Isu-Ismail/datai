"""
Backward-compatible facade for `engine.mcp`.
All MCP transport, schemas, tools, and JSON-RPC routing live under `engine/mcp/`.
"""

from engine.mcp import (
    MCP_TOOLS,
    WebSocketManager,
    _inspect_df_columns,
    _tool_activate_profile,
    _tool_checkout_table_version,
    _tool_clean_table_with_sql,
    _tool_create_dashboard,
    _tool_create_table,
    _tool_deduplicate_table,
    _tool_execute_duckdb_sql,
    _tool_get_table_history,
    _tool_get_table_schema,
    _tool_list_dashboards,
    _tool_list_profiles,
    _tool_materialize_table,
    _tool_mutate_table_data,
    _tool_push_dashboard_to_profile,
    _tool_push_dashboard_update,
    _tool_push_scratchpad_report,
    _tool_switch_dashboard,
    handle_mcp_jsonrpc,
    ws_manager,
)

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
