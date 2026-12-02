import asyncio
from difflib import SequenceMatcher
import io
import json
import logging
import os
import re
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse, FileResponse, JSONResponse

from engine.sanitizer.header import detect_header_row, sanitize_column_names
from engine.sanitizer.sheet_inspector import inspect_and_decompose_sheet
from engine.versioning import apply_commit_op, replay_table_to_commit, now_iso
from engine.sanitizer.validator import clean_and_flag_dataframe, strip_audit_column, AUDIT_COLUMN
from engine.duckdb.session import duckdb_session
from engine.duckdb.executor import create_clean_view, execute_query, query_metric, query_chart_data, QueryExecutionError
from engine.feeder.sampler import sample_dataset_for_ai
from engine.config.prompts import DashboardBlueprint
from engine.config.ai_client import generate_dashboard_blueprint, get_available_ai_providers, generate_sql_and_insight, _get_best_gemini_key
from engine.mcp_hub import ws_manager, handle_mcp_jsonrpc, MCP_TOOLS
from engine.assets import AssetStore
from engine.agent.acp_client import delete_acp_connector, list_available_acp_agents, register_acp_connector, run_acp_prompt
from engine.agent.attachments import process_chat_attachment
from engine.agent.builtin_agent import run_builtin_agent
from engine.agent.chat_store import chat_store
from engine.ai_keys_store import ai_keys_store
from engine.auth_db import auth_db, is_auth_enabled
from engine.profiles import ProfileManager, get_data_root
from engine.masker import MaskVault
from engine.masker.profiler import MaskStrategy
from engine.rehydrator import rehydrate_sql
from engine.scratchpad import ScratchpadBlock, ScratchpadDocument, render_scratchpad_preview, export_scratchpad_workbook, embed_images_in_worksheet
from engine.server_models import *
from engine.dashboard_heuristics import generate_default_dashboard_for_df, generate_smart_ai_dashboard
from engine.server_state import (
    ROOT_DIR, TableEntry, state, _next_default_table_name, _sanitize_custom_table_name,
    _persist_active_profile, _register_table_entry, _sync_airlock_views, _set_primary_table,
    _norm_rel_key, _compute_column_overlap, _detect_relationships, _build_schema_response,
    _build_quarantine_response, record_table_commit, _apply_repairs_to_entry,
    _update_validation_for_entry, _sync_dataframe, _attach_excel_images_if_any,
    _get_table_entry, _validate_relationship_request, _build_airlock_status_payload,
    _scratchpad_rev_aliases, _activate_profile_internal,
)
from engine.server_auth import (
    _extract_session_token, _get_current_user, _require_user, _require_admin,
    _verify_mcp_bearer, _filter_profiles_for_user, _require_profile_edit_access,
)

router = APIRouter()

@router.post("/api/dashboard/import")
def import_dashboard_json(req: DashboardImportRequest) -> Dict[str, Any]:
    """Imports custom dashboard JSON configuration."""
    state.custom_dashboard = req.config
    return {"message": "Custom dashboard configuration applied", "config": req.config}


@router.post("/api/dashboard/pin")
def pin_widget_to_dashboard(req: PinWidgetRequest) -> Dict[str, Any]:
    """Appends an analytical query or chart from AI Analyst to active dashboard.json."""
    if state.active_df is None:
        raise HTTPException(status_code=400, detail="No active dataset loaded")

    if state.custom_dashboard is None or state.custom_dashboard.get("is_empty"):
        clean_title = (state.file_name or "Dataset").rsplit(".", 1)[0].replace("_", " ").title()
        state.custom_dashboard = {
            "title": f"{clean_title} Intelligence",
            "is_empty": False,
            "metrics": [],
            "charts": [],
        }
    else:
        state.custom_dashboard["is_empty"] = False

    clean_sql = req.sql.strip().rstrip(";")
    title = req.title or "AI Analysis"

    # Verify query execution in DuckDB
    try:
        cur_df = execute_query(clean_sql, enforce_audit_filter=False)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Query failed to execute in DuckDB: {str(exc)}")

    # Check if scalar metric vs multi-row chart
    is_scalar_metric = (cur_df.shape[0] <= 1 and cur_df.shape[1] == 1) or ("group by" not in clean_sql.lower() and cur_df.shape[0] <= 1)

    # If an insight was provided by AI Analyst, store it into the executive insight card
    if req.insight:
        if "insights" not in state.custom_dashboard:
            state.custom_dashboard["insights"] = {
                "summary": "Custom analytics synthesized from pinned AI queries in DuckDB.",
                "key_findings": [],
                "quality_notes": "All pinned metrics and charts verified in RAM.",
                "provider": "AI Analyst Agent",
            }
        existing_findings = state.custom_dashboard["insights"].get("key_findings", [])
        finding_entry = f"{title}: {req.insight}"
        if finding_entry not in existing_findings:
            existing_findings.insert(0, finding_entry)
        state.custom_dashboard["insights"]["key_findings"] = existing_findings[:6]

    if is_scalar_metric:
        metric_id = f"metric_pin_{int(time.time() * 1000)}"
        new_metric = {
            "id": metric_id,
            "title": title,
            "sql": clean_sql,
            "subtext": req.insight or "Pinned from AI Analyst",
            "delta": "AI Insight",
            "is_quarantine": False,
        }
        if "metrics" not in state.custom_dashboard:
            state.custom_dashboard["metrics"] = []
        state.custom_dashboard["metrics"].append(new_metric)
        return {
            "message": "Pinned as KPI metric to dashboard.json",
            "type": "metric",
            "widget": new_metric,
            "config": state.custom_dashboard,
        }
    else:
        chart_id = f"chart_pin_{int(time.time() * 1000)}"
        chart_type = req.chart_type or ("donut" if cur_df.shape[0] <= 5 else "bar")
        col_names = list(cur_df.columns)
        cat_col = col_names[0]
        val_col = col_names[1] if len(col_names) > 1 else col_names[0]
        aliased_sql = f'SELECT "{cat_col}" AS region, "{cat_col}" AS segment, "{val_col}" AS revenue, "{val_col}" AS count, * FROM ({clean_sql}) AS pinned_subq'

        new_chart = {
            "id": chart_id,
            "title": title,
            "type": chart_type,
            "sql": aliased_sql,
            "original_sql": clean_sql,
        }
        if "charts" not in state.custom_dashboard:
            state.custom_dashboard["charts"] = []
        state.custom_dashboard["charts"].append(new_chart)
        return {
            "message": "Pinned as chart to dashboard.json",
            "type": "chart",
            "widget": new_chart,
            "config": state.custom_dashboard,
        }


@router.get("/api/dashboard/config")
def get_dashboard_config() -> Dict[str, Any]:
    """Returns active dashboard JSON configuration."""
    if state.custom_dashboard:
        return state.custom_dashboard
    return {
        "title": "Q3 Regional Revenue",
        "description": "Autonomous BI Blueprint",
        "metrics": [
            {"id": "revenue", "title": "Revenue", "sql": "SELECT SUM(revenue_usd) FROM clean_data"},
            {"id": "orders", "title": "Orders", "sql": "SELECT COUNT(*) FROM clean_data"},
            {"id": "avg_order", "title": "Avg Order", "sql": "SELECT AVG(revenue_usd) FROM clean_data"},
            {"id": "quarantine", "title": "Quarantine", "sql": "SELECT COUNT(*) FROM data WHERE __is_valid_audit = 0"}
        ]
    }


@router.post("/api/dashboard/generate-ai")
def generate_ai_dashboard() -> Dict[str, Any]:
    """Generates an intelligent dashboard configuration using Gemini AI or domain heuristics."""
    if state.active_df is None or state.active_df.empty:
        raise HTTPException(status_code=400, detail="No active dataset loaded")

    blueprint = generate_smart_ai_dashboard(state.active_df, state.file_name or "Dataset", state.sample_meta)
    state.custom_dashboard = blueprint
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "ai"})
    return {"message": "AI dashboard generated successfully", "config": blueprint}


@router.post("/api/dashboard/title")
def update_dashboard_title(req: Dict[str, str]) -> Dict[str, Any]:
    """Sets a custom title for the active dashboard."""
    new_title = (req.get("title") or "").strip() or "datai Dashboard"
    if state.custom_dashboard is None:
        state.custom_dashboard = {
            "title": new_title,
            "description": "Empty analytical canvas",
            "is_empty": True,
            "metrics": [],
            "charts": [],
        }
    else:
        state.custom_dashboard["title"] = new_title
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "title_update"})
    return {"message": "Dashboard title updated", "title": new_title}


@router.post("/api/dashboard/clear")
def clear_dashboard_config() -> Dict[str, Any]:
    """Clears dashboard to an empty canvas state, removing default blueprint completely."""
    empty_blueprint = {
        "title": "datai Dashboard",
        "description": "Empty dashboard canvas. Pin queries from AI Analyst or click Add Widget.",
        "is_empty": True,
        "metrics": [],
        "charts": [],
    }
    state.custom_dashboard = empty_blueprint
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "clear"})
    return {"message": "Dashboard cleared to empty state", "config": empty_blueprint}


