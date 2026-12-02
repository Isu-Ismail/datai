"""Shared application state, DuckDB sync, versioning, and Airlock helpers."""

import asyncio
from contextvars import ContextVar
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
from engine.context_proxy import ContextProxy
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

logger = logging.getLogger('datai-server')
ROOT_DIR = Path(__file__).resolve().parent.parent

class TableEntry:
    """Represents a single uploaded dataset/sheet registered in DuckDB."""

    def __init__(
        self,
        table_name: str,
        file_name: str,
        raw_df: pd.DataFrame,
        active_df: pd.DataFrame,
        required_columns: List[str],
    ) -> None:
        self.table_name = table_name
        self.file_name = file_name
        self.raw_df = raw_df
        self.active_df = active_df
        self.required_columns = list(required_columns)
        self.initial_required_columns = list(required_columns)
        self.raw_table_name = f"raw_{table_name}"
        self.created_at = now_iso()
        self.head_commit_id = "v0"
        self.commits: List[Dict[str, Any]] = []


# Global session cache state
class StateStore:
    """Isolated per-workspace (per-user memory or per-profile) runtime state."""

    def __init__(self) -> None:
        self.active_df: Optional[pd.DataFrame] = None
        self.raw_df: Optional[pd.DataFrame] = None
        self.file_name: Optional[str] = None
        self.required_columns: Optional[List[str]] = None
        self.sample_meta: Optional[Dict[str, Any]] = None
        self.blueprint: Optional[DashboardBlueprint] = None
        self.custom_dashboard: Optional[Dict[str, Any]] = None
        self.ai_provider: str = "gemini"
        self.tables: Dict[str, TableEntry] = {}
        self.primary_table: Optional[str] = None
        self.staged_uploads: Dict[str, Dict[str, Any]] = {}
        self.airlock_enabled: bool = False
        self.ai_permission: str = "read_only"  # "read_only" | "read_write" | "full"
        self.mask_vault: MaskVault = MaskVault()
        self.custom_relationships: List[Dict[str, Any]] = []
        self.dismissed_relationships: set = set()
        self.asset_store: AssetStore = AssetStore()
        self.scratchpad_doc: ScratchpadDocument = ScratchpadDocument()
        self.active_profile_id: str = "memory"
        self.active_dashboard_id: str = "default"
        self.memory_dashboards: Dict[str, Dict[str, Any]] = {}
        self.active_scratchpad_id: str = "default"
        self.memory_scratchpads: Dict[str, Dict[str, Any]] = {}
        self.profile_manager: ProfileManager = ProfileManager()


_default_state = StateStore()
_state_ctx_var: ContextVar[Optional[StateStore]] = ContextVar("datai_state_store", default=None)
state: StateStore = ContextProxy(lambda: _state_ctx_var.get() or _default_state)  # type: ignore[assignment]


# --- Pydantic Schemas ---


def _next_default_table_name(existing: Dict[str, TableEntry]) -> str:
    """Generates clean sequential default table names: table1, table2, table3..."""
    idx = 1
    while f"table{idx}" in existing:
        idx += 1
    return f"table{idx}"


def _sanitize_custom_table_name(raw_name: str) -> str:
    """Validates and sanitizes a user-provided table alias into a safe DuckDB SQL identifier."""
    clean = re.sub(r"[^a-z0-9_]+", "_", raw_name.strip().lower()).strip("_")
    if not clean or not clean[0].isalpha():
        raise HTTPException(
            status_code=400,
            detail="Table name must start with a letter and contain only letters, numbers, or underscores.",
        )
    if clean in {"data", "clean_data", "df"} or clean.startswith("raw_"):
        raise HTTPException(status_code=400, detail=f"'{clean}' is a reserved DuckDB identifier.")
    return clean


def _persist_active_profile() -> None:
    if state.active_profile_id != "memory":
        state.profile_manager.save_active_profile(state)
        dash_cnt = len(
            state.profile_manager.list_dashboards(
                state.active_profile_id, state.active_dashboard_id, state.custom_dashboard, state.memory_dashboards
            )
        )
        auth_db.update_profile_counts(state.active_profile_id, len(state.tables), dash_cnt)


def _register_table_entry(entry: TableEntry) -> None:
    """Registers a TableEntry directly in in-memory/file DuckDB with all rows and __is_valid_audit."""
    duckdb_session.register_dataframe(entry.table_name, entry.active_df)
    if entry.raw_df is not None:
        duckdb_session.register_dataframe(entry.raw_table_name, entry.raw_df)
    if state.airlock_enabled:
        _sync_airlock_views()
    _persist_active_profile()


def _sync_airlock_views() -> None:
    """Syncs zero-copy DuckDB masked views and masked 50-row sample_meta when Airlock is ON."""
    if not state.tables:
        return
    if state.airlock_enabled:
        for t_name, entry in state.tables.items():
            state.mask_vault.profile_table(t_name, entry.active_df)
        state.mask_vault.link_columns_to_shared_domain(_detect_relationships())
        for t_name, entry in state.tables.items():
            state.mask_vault.sync_duckdb_masked_view(duckdb_session.conn, t_name, entry.active_df)
        p_name = state.primary_table or next(iter(state.tables.keys()))
        p_entry = state.tables[p_name]
        q_air = f'"__airlock_{p_name}"'
        duckdb_session.conn.execute(f"CREATE OR REPLACE VIEW __airlock_data AS SELECT * FROM {q_air}")
        if AUDIT_COLUMN in p_entry.active_df.columns:
            duckdb_session.conn.execute(
                f'CREATE OR REPLACE VIEW __airlock_clean_data AS SELECT * FROM {q_air} WHERE "{AUDIT_COLUMN}" = 1'
            )
        else:
            duckdb_session.conn.execute(f"CREATE OR REPLACE VIEW __airlock_clean_data AS SELECT * FROM {q_air}")
        masked_head = state.mask_vault.mask_dataframe(p_name, p_entry.active_df.head(50))
        state.sample_meta = sample_dataset_for_ai(masked_head, max_rows=50, valid_only=True)
    else:
        p_name = state.primary_table or next(iter(state.tables.keys()))
        p_entry = state.tables[p_name]
        state.sample_meta = sample_dataset_for_ai(p_entry.active_df, max_rows=50, valid_only=True)


def _set_primary_table(table_name: str) -> None:
    """Points primary aliases (data, clean_data, df) and state pointers to the given table."""
    if table_name not in state.tables:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found")
    entry = state.tables[table_name]
    state.primary_table = table_name
    state.active_df = entry.active_df
    state.raw_df = entry.raw_df
    state.file_name = entry.file_name
    state.required_columns = entry.required_columns

    duckdb_session.register_dataframe("data", entry.active_df)
    create_clean_view("data")
    duckdb_session.conn.execute("CREATE OR REPLACE VIEW df AS SELECT * FROM clean_data")
    _sync_airlock_views()


def _norm_rel_key(t1: str, c1: str, t2: str, c2: str) -> tuple:
    pair = sorted([(t1, c1), (t2, c2)])
    return (pair[0][0], pair[0][1], pair[1][0], pair[1][1])


def _compute_column_overlap(t1: str, c1: str, t2: str, c2: str) -> float:
    """Computes normalized value overlap percentage (0..100) against the smaller unique key set."""
    if t1 not in state.tables or t2 not in state.tables:
        return 0.0
    df1 = state.tables[t1].active_df
    df2 = state.tables[t2].active_df
    if c1 not in df1.columns or c2 not in df2.columns:
        return 0.0
    s1 = {str(v).strip().lower() for v in df1[c1].dropna().unique() if str(v).strip() != "" and not str(v).strip().startswith("[img:")}
    s2 = {str(v).strip().lower() for v in df2[c2].dropna().unique() if str(v).strip() != "" and not str(v).strip().startswith("[img:")}
    if not s1 or not s2:
        return 0.0
    overlap = len(s1 & s2)
    denom = min(len(s1), len(s2))
    return round((overlap / max(1, denom)) * 100.0, 1)


def _detect_relationships() -> List[Dict[str, Any]]:
    """
    Detects value-verified (>=50% overlap) join relationships across loaded tables
    plus user-defined custom relationships.
    """
    relationships: List[Dict[str, Any]] = []
    seen_pairs: set = set()

    # 1. Include user-defined manual links first
    for rel in state.custom_relationships:
        t1, c1 = rel["from_table"], rel["from_col"]
        t2, c2 = rel["to_table"], rel["to_col"]
        if t1 in state.tables and t2 in state.tables:
            pct = _compute_column_overlap(t1, c1, t2, c2)
            key = _norm_rel_key(t1, c1, t2, c2)
            if key not in seen_pairs:
                seen_pairs.add(key)
                relationships.append({
                    "id": rel["id"],
                    "from_table": t1,
                    "from_col": c1,
                    "to_table": t2,
                    "to_col": c2,
                    "match_pct": pct,
                    "source": "manual",
                })

    # 2. Auto-detect exact or fuzzy-similar column names with >= 50% value overlap
    names = list(state.tables.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            t1, t2 = names[i], names[j]
            cols1 = [c for c in state.tables[t1].active_df.columns if c != AUDIT_COLUMN]
            cols2 = [c for c in state.tables[t2].active_df.columns if c != AUDIT_COLUMN]
            for c1 in cols1:
                for c2 in cols2:
                    n1, n2 = c1.lower(), c2.lower()
                    if n1 != n2 and SequenceMatcher(None, n1, n2).ratio() < 0.80:
                        continue
                    key = _norm_rel_key(t1, c1, t2, c2)
                    if key in seen_pairs or key in state.dismissed_relationships:
                        continue
                    pct = _compute_column_overlap(t1, c1, t2, c2)
                    if pct >= 50.0:
                        seen_pairs.add(key)
                        relationships.append({
                            "id": f"auto:{t1}.{c1}__{t2}.{c2}",
                            "from_table": t1,
                            "from_col": c1,
                            "to_table": t2,
                            "to_col": c2,
                            "match_pct": pct,
                            "source": "auto",
                        })
    return relationships


def _get_table_entry(table_name: str) -> TableEntry:
    if table_name not in state.tables:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found")
    return state.tables[table_name]


def _validate_relationship_request(req: RelationshipRequest) -> float:
    if req.from_table not in state.tables:
        raise HTTPException(status_code=404, detail=f"Table '{req.from_table}' not found")
    if req.to_table not in state.tables:
        raise HTTPException(status_code=404, detail=f"Table '{req.to_table}' not found")
    if req.from_table == req.to_table:
        raise HTTPException(status_code=400, detail="Cannot link a table to itself.")
    if req.from_col not in state.tables[req.from_table].active_df.columns:
        raise HTTPException(status_code=400, detail=f"Column '{req.from_col}' not found in '{req.from_table}'")
    if req.to_col not in state.tables[req.to_table].active_df.columns:
        raise HTTPException(status_code=400, detail=f"Column '{req.to_col}' not found in '{req.to_table}'")

    pct = _compute_column_overlap(req.from_table, req.from_col, req.to_table, req.to_col)
    if pct < 50.0:
        raise HTTPException(
            status_code=400,
            detail=f"Link invalid: only {pct}% value overlap between {req.from_table}.{req.from_col} and {req.to_table}.{req.to_col} (minimum 50% required).",
        )
    return pct


def _build_airlock_status_payload() -> Dict[str, Any]:
    tables_payload: Dict[str, List[Dict[str, Any]]] = {}
    for t_name, entry in state.tables.items():
        rules = state.mask_vault.profile_table(t_name, entry.active_df)
        col_list: List[Dict[str, Any]] = []
        for col, rule in rules.items():
            sample_masked = (
                str(state.mask_vault.mask_value(rule.sample_before, rule.strategy, rule.domain))
                if rule.sample_before != "" and rule.strategy != "none"
                else rule.sample_before
            )
            col_list.append({
                "column": rule.column,
                "strategy": rule.strategy,
                "domain": rule.domain,
                "detected_type": rule.detected_type,
                "sample_before": rule.sample_before,
                "sample_masked": sample_masked,
            })
        tables_payload[t_name] = col_list
    return {
        "enabled": state.airlock_enabled,
        "ai_permission": state.ai_permission,
        "money_scale": state.mask_vault.money_scale,
        "tables": tables_payload,
        "masked_token_count": sum(len(m) for m in state.mask_vault.domain_reverse.values()),
    }


def _scratchpad_rev_aliases() -> Dict[str, str]:
    rev = {f"__airlock_{t}": t for t in state.tables.keys()}
    rev.update({"__airlock_data": "data", "__airlock_clean_data": "clean_data"})
    return rev


def _activate_profile_internal(profile_id: str) -> Dict[str, Any]:
    from engine.workspace_context import workspace_registry
    return workspace_registry.activate_profile_for_current_user(profile_id)



from engine.table_ops import (
    _build_schema_response, _build_quarantine_response, record_table_commit,
    _apply_repairs_to_entry, _update_validation_for_entry, _sync_dataframe,
    _attach_excel_images_if_any,
)
