"""
MCP Dashboard, Scratchpad, and Workspace Profile Tools.
"""

import uuid
from typing import Any, Dict, List

from engine.duckdb.executor import execute_query
from engine.mcp.transport import airlock_table_aliases, rewrite_sql_tables_to_airlock, ws_manager
from engine.rehydrator.ast_rewriter import rehydrate_sql
from engine.scratchpad import ScratchpadBlock, ScratchpadDocument


def _tool_push_dashboard_update(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    if state_obj.active_df is None or state_obj.active_df.empty:
        raise ValueError("No dataset currently loaded in DuckDB.")

    title = str(args.get("title") or "datai Dashboard")
    metrics = args.get("metrics") or []
    charts = (args.get("charts") or []) + (args.get("widgets") or [])
    insights = args.get("insights")

    airlock_on = bool(getattr(state_obj, "airlock_enabled", False) and getattr(state_obj, "mask_vault", None))
    _, rev_aliases = airlock_table_aliases(state_obj) if airlock_on else ({}, {})

    def _maybe_rehydrate_widget(widget: Dict[str, Any]) -> Dict[str, Any]:
        item = dict(widget)
        if not item.get("title") and (item.get("label") or item.get("name")):
            item["title"] = str(item.get("label") or item.get("name"))
        if not item.get("id"):
            item["id"] = f"w_{uuid.uuid4().hex[:6]}"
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

    mode = str(args.get("mode") or "replace").strip().lower()
    target_name = str(args.get("dashboard_name") or args.get("file_name") or "").strip()
    active_prof = getattr(state_obj, "active_profile_id", "memory")
    pm = getattr(state_obj, "profile_manager", None)
    mem_dashes = getattr(state_obj, "memory_dashboards", None)

    if target_name:
        dash_id = pm.save_named_dashboard(active_prof, target_name, new_blueprint, mem_dashes) if pm else target_name
        state_obj.active_dashboard_id = dash_id
    elif mode == "new":
        dash_id = pm.save_named_dashboard(active_prof, title, new_blueprint, mem_dashes) if pm else title
        state_obj.active_dashboard_id = dash_id
    else:
        dash_id = getattr(state_obj, "active_dashboard_id", "default") or "default"
        if pm:
            pm.save_named_dashboard(active_prof, dash_id, new_blueprint, mem_dashes)

    import server as srv
    srv._persist_active_profile()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "mcp", "title": title, "dashboard_id": dash_id})

    return {
        "status": "applied",
        "message": "Dashboard updated and pushed to live UI via WebSocket.",
        "dashboard_id": dash_id,
        "metrics_count": len(validated_metrics),
        "charts_count": len(validated_charts),
    }


def _tool_push_scratchpad_report(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    title = str(args.get("title") or "datai Report").strip()
    raw_blocks = args.get("blocks") or []
    blocks: List[ScratchpadBlock] = []
    airlock_on = bool(getattr(state_obj, "airlock_enabled", False) and getattr(state_obj, "mask_vault", None))
    fwd_aliases, _ = airlock_table_aliases(state_obj) if airlock_on else ({}, {})

    for idx, b in enumerate(raw_blocks, start=1):
        b_type = str(b.get("type") or "text")
        if b_type not in ("heading", "text", "table_sql"):
            b_type = "text"
        content = str(b.get("content") or "").strip()
        if b_type == "table_sql" and content:
            check_sql = rewrite_sql_tables_to_airlock(content.rstrip(";"), fwd_aliases) if airlock_on else content.rstrip(";")
            execute_query(check_sql, enforce_audit_filter=False)
        blocks.append(
            ScratchpadBlock(
                id=f"blk_{idx}_{uuid.uuid4().hex[:6]}",
                type=b_type,  # type: ignore[arg-type]
                title=str(b.get("title") or "").strip(),
                content=content,
                sheet_name=str(b.get("sheet_name") or "").strip(),
            )
        )

    state_obj.scratchpad_doc = ScratchpadDocument(title=title, blocks=blocks)
    sp_name = str(args.get("scratchpad_name") or "").strip()
    if sp_name:
        from engine.scratchpad_store import save_named_scratchpad
        active_pid = getattr(state_obj, "active_profile_id", "memory")
        p_dir = state_obj.profile_manager._profile_dir(active_pid) if active_pid != "memory" else None
        sp_id = save_named_scratchpad(
            active_pid,
            p_dir,
            sp_name,
            state_obj.scratchpad_doc.to_dict(),
            getattr(state_obj, "memory_scratchpads", None),
        )
        state_obj.active_scratchpad_id = sp_id
    import server as srv
    srv._persist_active_profile()
    ws_manager.broadcast_threadsafe("SCRATCHPAD_UPDATED", {"source": "mcp", "title": title, "blocks": len(blocks)})
    return {
        "status": "applied",
        "title": title,
        "blocks_count": len(blocks),
        "airlock_enabled": airlock_on,
        "message": "Scratchpad report updated locally; user can preview and export .xlsx/.zip without exposing real data.",
    }


def _tool_list_profiles(state_obj: Any) -> Dict[str, Any]:
    import server as srv
    from engine.auth_db import auth_db, is_auth_enabled

    all_p = state_obj.profile_manager.list_profiles(getattr(state_obj, "active_profile_id", "memory"))
    ctx = getattr(state_obj, "mcp_auth_context", None)
    if is_auth_enabled() and ctx is not None:
        perms = ctx.get("profile_permissions") or {}
        allowed_prof = ctx.get("allowed_profile_id")
        allowed_ids = auth_db.get_accessible_profile_ids(ctx["user_id"], is_admin=(ctx["role"] == "admin"))
        filtered_p = []
        for p in all_p:
            if p.get("is_memory"):
                filtered_p.append(p)
                continue
            if perms and p["id"] not in perms:
                continue
            if not perms and allowed_prof and p["id"] != allowed_prof:
                continue
            if allowed_ids is not None and p["id"] not in allowed_ids:
                continue
            eff = auth_db.get_token_effective_scope(ctx, p["id"])
            filtered_p.append({**p, "token_permission": eff})
        all_p = filtered_p
    return {
        "active_profile": getattr(state_obj, "active_profile_id", "memory"),
        "profiles": all_p,
        "active_dashboards": srv.list_dashboards_endpoint(),
    }


def _tool_activate_profile(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    import server as srv
    from engine.auth_db import auth_db, is_auth_enabled

    profile_id = str(args.get("profile_id") or "").strip()
    if not profile_id:
        raise ValueError("Missing 'profile_id'.")
    ctx = getattr(state_obj, "mcp_auth_context", None)
    if is_auth_enabled() and ctx is not None and profile_id != "memory":
        if auth_db.get_token_effective_scope(ctx, profile_id) is None:
            raise PermissionError(f"MCP token does not have access to profile '{profile_id}'.")
        if not auth_db.can_access_profile(ctx["user_id"], profile_id, is_admin=(ctx["role"] == "admin")):
            raise PermissionError(f"Token owner does not have access to profile '{profile_id}'.")
    info = srv._activate_profile_internal(profile_id)
    srv.ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "profile_switch", "profile": profile_id})
    return {
        "status": "activated",
        "active_profile": state_obj.active_profile_id,
        "profile": info,
    }


def _tool_push_dashboard_to_profile(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    import server as srv
    target_profile = str(args.get("profile_id") or getattr(state_obj, "active_profile_id", "memory")).strip()
    dash_name = str(args.get("dashboard_name") or args.get("title") or "Custom Dashboard").strip()

    if target_profile != getattr(state_obj, "active_profile_id", "memory"):
        srv._activate_profile_internal(target_profile)

    push_res = _tool_push_dashboard_update(args, state_obj)
    dash_id = state_obj.profile_manager.save_named_dashboard(
        state_obj.active_profile_id,
        dash_name,
        state_obj.custom_dashboard,
        getattr(state_obj, "memory_dashboards", None),
    )
    state_obj.active_dashboard_id = dash_id
    srv._persist_active_profile()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "mcp_profile_dashboard", "profile": target_profile, "dashboard_id": dash_id})
    return {
        **push_res,
        "profile_id": state_obj.active_profile_id,
        "dashboard_id": dash_id,
        "dashboard_name": dash_name,
    }


def _tool_list_dashboards(state_obj: Any) -> Dict[str, Any]:
    import server as srv
    return {
        "active_profile": getattr(state_obj, "active_profile_id", "memory"),
        **srv.list_dashboards_endpoint(),
    }


def _tool_create_dashboard(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    import server as srv
    name = str(args.get("name") or "").strip()
    if not name:
        raise ValueError("Missing 'name' parameter.")
    activate = bool(args.get("activate", True))
    cfg: Dict[str, Any] = {"title": name, "is_empty": True, "metrics": [], "charts": []}
    dash_id = state_obj.profile_manager.save_named_dashboard(
        getattr(state_obj, "active_profile_id", "memory"),
        name,
        cfg,
        getattr(state_obj, "memory_dashboards", None),
    )
    if activate:
        state_obj.active_dashboard_id = dash_id
        state_obj.custom_dashboard = cfg
        srv._persist_active_profile()
        ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "mcp_create_dashboard", "dashboard_id": dash_id})
    return {
        "status": "created",
        "dashboard_id": dash_id,
        "title": name,
        "is_active": activate,
    }


def _tool_switch_dashboard(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    import server as srv
    dash_id = str(args.get("dashboard_id") or "").strip()
    if not dash_id:
        raise ValueError("Missing 'dashboard_id' parameter.")
    res = srv.activate_dashboard_endpoint(dash_id)
    return {
        "status": "switched",
        "active_dashboard_id": res["active_dashboard_id"],
        "title": (state_obj.custom_dashboard or {}).get("title") or dash_id,
        "dashboards": res["dashboards"],
    }


def _tool_list_scratchpads(state_obj: Any) -> Dict[str, Any]:
    from engine.scratchpad_store import list_scratchpads
    active_pid = getattr(state_obj, "active_profile_id", "memory")
    p_dir = state_obj.profile_manager._profile_dir(active_pid) if active_pid != "memory" else None
    active_sp = getattr(state_obj, "active_scratchpad_id", "default")
    return {
        "active_scratchpad_id": active_sp,
        "scratchpads": list_scratchpads(
            active_pid,
            p_dir,
            active_sp,
            state_obj.scratchpad_doc.to_dict(),
            getattr(state_obj, "memory_scratchpads", None),
        ),
    }


def _tool_switch_scratchpad(args: Dict[str, Any], state_obj: Any) -> Dict[str, Any]:
    from engine.scratchpad import ScratchpadBlock, ScratchpadDocument
    from engine.scratchpad_store import load_named_scratchpad, sanitize_scratchpad_id
    sp_id = str(args.get("scratchpad_id") or "").strip()
    if not sp_id:
        raise ValueError("'scratchpad_id' is required.")
    active_pid = getattr(state_obj, "active_profile_id", "memory")
    p_dir = state_obj.profile_manager._profile_dir(active_pid) if active_pid != "memory" else None
    cfg = load_named_scratchpad(active_pid, p_dir, sp_id, getattr(state_obj, "memory_scratchpads", None))
    blocks = [ScratchpadBlock(**b) for b in cfg.get("blocks", [])]
    state_obj.scratchpad_doc = ScratchpadDocument(title=cfg.get("title", "datai Report"), blocks=blocks)
    clean_id = sanitize_scratchpad_id(sp_id)
    state_obj.active_scratchpad_id = clean_id
    import server as srv
    srv._persist_active_profile()
    ws_manager.broadcast_threadsafe("SCRATCHPAD_UPDATED", {"source": "mcp_switch", "scratchpad_id": clean_id})
    return {
        "status": "switched",
        "active_scratchpad_id": clean_id,
        "title": state_obj.scratchpad_doc.title,
    }


def _tool_get_dashboard_components() -> Dict[str, Any]:
    """Returns all supported dashboard components, styling options, and JSON examples."""
    return {
        "usage_note": (
            "Pass these structures inside push_dashboard_update(title, mode='new'|'replace', "
            "dashboard_name='...', insights={...}, metrics=[...], charts=[...])."
        ),
        "insights_card": {
            "description": "Executive Data Intelligence banner with summary, icon-coded key findings, and quality footer.",
            "fields": {
                "summary": "string (2-3 sentence executive summary)",
                "key_findings": "string[] (2-6 concise bullets; keywords like clean/verified/pass get green checkmarks, gap/missing/quarantine get amber alerts, region/district get map pins)",
                "quality_notes": "string (optional footer note)",
            },
            "example": {
                "summary": "Catalog spans 1,175 active articles with 98.7% quotability.",
                "key_findings": [
                    "Verified 1,175 clean articles across 7 business units.",
                    "101 open pricing/onboarding gaps remain in EU & APAC.",
                ],
                "quality_notes": "All 14,276 records passed DuckDB audit checks.",
            },
        },
        "kpi_metric_card": {
            "description": "Top KPI card row (4-column grid). SQL MUST return a single row with column alias `AS value`.",
            "fields": {
                "id": "string (unique slug)",
                "title": "string (REQUIRED display label; never omit)",
                "sql": "string (DuckDB SELECT returning `AS value`)",
                "icon": "school | building | users | dollar | percent | location | trending | package | shield | check | sparkles | layers",
                "unit": "$ | ₹ | % | $avg | custom suffix string (e.g. 'items')",
                "delta": "string badge with auto up/down arrow (e.g. '+12.4%', '-3.1%', '98.7% quotable')",
                "subtitle": "string (optional muted footer text)",
                "is_quarantine": "boolean (optional red Flag 0 badge)",
            },
            "example": {
                "id": "active_articles",
                "title": "Active Articles",
                "sql": "SELECT COUNT(*) AS value FROM article_master WHERE validity_status = 'ACTIVE'",
                "icon": "package",
                "delta": "+98.7% quotable",
                "subtitle": "Across 7 business units",
            },
        },
        "chart_and_rich_widgets": {
            "description": "Widgets rendered in `charts[]`. Each MUST have `id`, `title`, `type`, and `sql`.",
            "supported_types": [
                {"type": "bar", "sql_columns": "label, value", "note": "Horizontal/vertical bar breakdown"},
                {"type": "donut", "sql_columns": "label, value", "note": "Category share donut chart"},
                {"type": "line", "sql_columns": "label, value", "note": "Time-series / ordered trend line"},
                {"type": "table", "sql_columns": "any 2-6 columns (LIMIT 25)", "note": "Interactive rich data table"},
                {"type": "scorecard", "sql_columns": "category, score, status", "note": "Audit / KPI scorecard"},
                {"type": "progress", "sql_columns": "label, value, target", "note": "Goal progress bars"},
                {"type": "stacked_bar", "sql_columns": "label, series, value", "note": "Multi-series stacked breakdown"},
                {"type": "treemap", "sql_columns": "label, value", "note": "Proportional treemap"},
                {"type": "recommendations", "sql_columns": "title, priority, impact, detail", "note": "Actionable recommendations list"},
            ],
            "example": {
                "id": "articles_by_bu",
                "title": "Articles by Business Unit",
                "type": "bar",
                "sql": "SELECT bu_code AS label, COUNT(*) AS value FROM article_master GROUP BY 1 ORDER BY 2 DESC LIMIT 10",
            },
        },
    }
