"""MCP Tool JSON Schemas."""

from typing import Any, Dict, List

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "get_table_schema",
        "description": (
            "Returns metadata, column names, DuckDB types, null counts, relationships, and row counts "
            "for all loaded DuckDB tables. Each table contains ALL rows with `__is_valid_audit` "
            "(1 = valid/clean, 0 = invalid/quarantined)."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "execute_duckdb_sql",
        "description": (
            "Executes a read-only DuckDB SELECT query against any loaded table. "
            "For standard clean analytics, filter `WHERE __is_valid_audit = 1` and skip NULLs cleanly. "
            "Prefer 1-2 multi-CTE or conditional-aggregation queries instead of many tiny single-metric queries. "
            "Returns up to 100 rows as JSON."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"sql": {"type": "string", "description": "Valid read-only DuckDB SELECT query"}},
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "push_dashboard_update",
        "description": (
            "Updates the live datai dashboard with KPI metrics, charts, tables, and an executive insight card. "
            "Supports `mode: 'replace' | 'new'` and optional `dashboard_name` to target or create a named dashboard."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Dashboard display title"},
                "mode": {"type": "string", "enum": ["replace", "new"], "description": "'replace' updates active dashboard; 'new' creates a new named dashboard"},
                "dashboard_name": {"type": "string", "description": "Optional target dashboard name/ID to create or update and display"},
                "file_name": {"type": "string", "description": "Alias for dashboard_name"},
                "metrics": {"type": "array", "items": {"type": "object"}},
                "charts": {"type": "array", "items": {"type": "object"}},
                "widgets": {"type": "array", "items": {"type": "object"}},
                "insights": {"type": "object"},
            },
            "required": ["title", "metrics", "charts"],
            "additionalProperties": False,
        },
    },
    {
        "name": "deduplicate_table",
        "description": "Deduplicates a loaded table non-destructively as a Git-style commit.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_name": {"type": "string"},
                "key_columns": {"type": "array", "items": {"type": "string"}},
                "strategy": {"type": "string", "enum": ["exact", "most_complete", "coalesce_merge", "quarantine_conflicts"]},
            },
            "required": ["table_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "clean_table_with_sql",
        "description": "Applies a SELECT SQL transform to an existing table as a Git-style commit.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_name": {"type": "string"},
                "select_sql": {"type": "string"},
                "summary": {"type": "string"},
            },
            "required": ["table_name", "select_sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "materialize_table",
        "description": "Materializes a SELECT SQL query into a new table in the active profile.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_table": {"type": "string"},
                "select_sql": {"type": "string"},
                "summary": {"type": "string"},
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
            "properties": {"table_name": {"type": "string"}},
            "required": ["table_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "checkout_table_version",
        "description": "Non-destructively switches a table's active HEAD to any commit (v0, c1, c2...).",
        "inputSchema": {
            "type": "object",
            "properties": {"table_name": {"type": "string"}, "commit_id": {"type": "string"}},
            "required": ["table_name", "commit_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "push_scratchpad_report",
        "description": (
            "Composes a structured Excel-ready report in the datai Scratchpad tab using headings, text notes, "
            "and DuckDB SELECT SQL table blocks. Pass `scratchpad_name` to create or update a separate named scratchpad."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "scratchpad_name": {
                    "type": "string",
                    "description": "Optional named scratchpad ID/title to save as a separate scratchpad and activate it",
                },
                "blocks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string", "enum": ["heading", "text", "table_sql"]},
                            "title": {"type": "string"},
                            "content": {"type": "string"},
                            "sheet_name": {"type": "string"},
                        },
                        "required": ["type", "content"],
                    },
                },
            },
            "required": ["title", "blocks"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_profiles",
        "description": "Lists all available workspace profiles (In-Memory + persistent profiles), the active profile, and its saved dashboards.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "activate_profile",
        "description": "Switches the active workspace profile so all queries and tools operate strictly on that profile's DuckDB database.",
        "inputSchema": {
            "type": "object",
            "properties": {"profile_id": {"type": "string"}},
            "required": ["profile_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "push_dashboard_to_profile",
        "description": "Creates or updates a named dashboard inside a specific profile (isolating queries strictly to that profile's DuckDB tables).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile_id": {"type": "string"},
                "dashboard_name": {"type": "string"},
                "title": {"type": "string"},
                "metrics": {"type": "array", "items": {"type": "object"}},
                "charts": {"type": "array", "items": {"type": "object"}},
                "insights": {"type": "object"},
            },
            "required": ["dashboard_name", "metrics", "charts"],
            "additionalProperties": False,
        },
    },
    {
        "name": "create_table",
        "description": "Creates a new typed DuckDB table in the active profile with explicit columns and required_columns.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_name": {"type": "string"},
                "columns": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"name": {"type": "string"}, "type": {"type": "string"}, "required": {"type": "boolean"}},
                        "required": ["name"],
                    },
                },
                "rows": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["table_name", "columns"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mutate_table_data",
        "description": "Executes INSERT / UPDATE (requires 'read_write') or DELETE / DROP TABLE (requires 'full') against tables in the active profile.",
        "inputSchema": {
            "type": "object",
            "properties": {"sql": {"type": "string"}, "summary": {"type": "string"}},
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_dashboards",
        "description": "Lists all available dashboards in the active profile along with which dashboard is currently active.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "create_dashboard",
        "description": "Creates a new empty named dashboard slot in the active profile and optionally switches the live UI to it.",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "activate": {"type": "boolean"}},
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "switch_dashboard",
        "description": "Switches the live UI to an existing named dashboard by its ID or name.",
        "inputSchema": {
            "type": "object",
            "properties": {"dashboard_id": {"type": "string"}},
            "required": ["dashboard_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_scratchpads",
        "description": "Lists all saved scratchpads in the active profile along with which scratchpad is active.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "switch_scratchpad",
        "description": "Switches the live UI to an existing named scratchpad by its ID or name.",
        "inputSchema": {
            "type": "object",
            "properties": {"scratchpad_id": {"type": "string"}},
            "required": ["scratchpad_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_dashboard_components",
        "description": (
            "Returns all available dashboard component schemas, styling options (KPI icons, up/down delta arrows, "
            "units, insights card fields, and rich chart/table widget types) with JSON examples."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]
