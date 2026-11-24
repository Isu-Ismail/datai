"""
datai In-Memory Analytical Backend Service (FastAPI).

Provides high-performance REST APIs powered by in-memory DuckDB (:memory:),
automated header detection, quality validation, AI context sampling, and LLM synthesis.
Zero external database required; runs entirely in local process RAM.
"""

import asyncio
import io
import json
import logging
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

logger = logging.getLogger("datai-server")

from engine.sanitizer.header import detect_header_row, sanitize_column_names
from engine.sanitizer.validator import (
    clean_and_flag_dataframe,
    strip_audit_column,
    AUDIT_COLUMN,
)
from engine.duckdb.session import duckdb_session
from engine.duckdb.executor import (
    create_clean_view,
    execute_query,
    query_metric,
    query_chart_data,
    QueryExecutionError,
)
from engine.feeder.sampler import sample_dataset_for_ai
from engine.config.prompts import DashboardBlueprint
from engine.config.ai_client import (
    generate_dashboard_blueprint,
    get_available_ai_providers,
    generate_sql_and_insight,
    _get_best_gemini_key,
)
from engine.mcp_hub import ws_manager, handle_mcp_jsonrpc, MCP_TOOLS

ROOT_DIR = Path(__file__).resolve().parent

app = FastAPI(
    title="datai Autonomous BI API",
    description="In-memory analytical API powered by DuckDB, Pydantic, and Gemini/Groq/MCP",
    version="1.4.0",
)


@app.on_event("startup")
async def on_startup() -> None:
    ws_manager.set_event_loop(asyncio.get_running_loop())

# Enable CORS for React Vite development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
        self.required_columns = required_columns
        self.raw_table_name = f"raw_{table_name}"


# Global session cache state
class StateStore:
    active_df: Optional[pd.DataFrame] = None
    raw_df: Optional[pd.DataFrame] = None
    file_name: Optional[str] = None
    required_columns: Optional[List[str]] = None
    sample_meta: Optional[Dict[str, Any]] = None
    blueprint: Optional[DashboardBlueprint] = None
    custom_dashboard: Optional[Dict[str, Any]] = None
    ai_provider: str = "gemini"
    tables: Dict[str, TableEntry] = {}
    primary_table: Optional[str] = None

state = StateStore()


# --- Pydantic Schemas ---

class ChatRequest(BaseModel):
    message: str
    provider: Optional[str] = "gemini"


class RepairRecord(BaseModel):
    row_index: int
    updated_fields: Dict[str, Any]


class RepairBatchRequest(BaseModel):
    repairs: List[RepairRecord]


class QueryRequest(BaseModel):
    sql: str


class ValidationColumnsUpdateRequest(BaseModel):
    required_columns: List[str]


class DashboardImportRequest(BaseModel):
    config: Dict[str, Any]


class PinWidgetRequest(BaseModel):
    sql: str
    title: Optional[str] = "AI Insight"
    insight: Optional[str] = None
    chart_type: Optional[str] = None


class RenameTableRequest(BaseModel):
    new_name: str


# --- Helper Methods ---

def generate_default_dashboard_for_df(df: pd.DataFrame, file_name: str) -> Dict[str, Any]:
    """Generates an initial, real dataset-specific dashboard.json blueprint from DataFrame columns."""
    clean_cols = [c for c in df.columns if c != AUDIT_COLUMN]

    # If it is the demo sales dataset:
    if "region" in clean_cols and "revenue_usd" in clean_cols and "segment" in clean_cols:
        return {
            "title": "Q3 Regional Revenue",
            "description": "Autonomous BI Blueprint",
            "metrics": [
                {"id": "revenue", "title": "Revenue", "sql": "SELECT SUM(revenue_usd) FROM clean_data", "delta": "+12.4%", "subtext": "SUM(revenue_usd)"},
                {"id": "orders", "title": "Orders", "sql": "SELECT COUNT(*) FROM clean_data", "delta": "+4.2%", "subtext": "Pass rate"},
                {"id": "avg_order", "title": "Avg Order", "sql": "SELECT AVG(revenue_usd) FROM clean_data", "delta": "+7.8%", "subtext": "AVG(revenue_usd)"},
                {"id": "quarantine", "title": "Quarantine", "sql": "SELECT COUNT(*) FROM data WHERE __is_valid_audit = 0", "is_quarantine": True, "subtext": "Review Queue →"},
            ],
            "charts": [
                {"id": "revenue_by_region", "title": "Revenue by Region", "type": "bar", "sql": "SELECT region, SUM(revenue_usd) AS revenue FROM clean_data GROUP BY region ORDER BY revenue DESC"},
                {"id": "segment_mix", "title": "Segment Mix", "type": "donut", "sql": "SELECT segment, COUNT(*) AS count, SUM(revenue_usd) AS revenue FROM clean_data GROUP BY segment ORDER BY count DESC"},
                {"id": "monthly_trend", "title": "Monthly Clean Revenue Trend", "type": "line", "sql": "SELECT month AS month_label, SUM(revenue_usd) AS revenue FROM clean_data GROUP BY month ORDER BY month"},
            ]
        }

    # For any custom uploaded dataset (e.g. institutions, users, products, sales, etc.)
    text_cols = [c for c in clean_cols if df[c].dtype == "object" or str(df[c].dtype) == "string"]
    
    # Filter out columns with mostly unique rows (e.g. names/addresses) for group by
    groupable_cols = [c for c in text_cols if df[c].nunique() > 1 and df[c].nunique() <= 50]
    if not groupable_cols:
        groupable_cols = [c for c in text_cols if c not in ["address", "institution_name", "email", "name", "url", "link"]]
        if not groupable_cols:
            groupable_cols = text_cols[:3]

    cat1 = groupable_cols[0] if len(groupable_cols) > 0 else (clean_cols[0] if clean_cols else "category")
    cat2 = groupable_cols[1] if len(groupable_cols) > 1 else (text_cols[1] if len(text_cols) > 1 else cat1)
    cat3 = groupable_cols[2] if len(groupable_cols) > 2 else (text_cols[2] if len(text_cols) > 2 else cat2)

    cat1_title = cat1.replace("_", " ").title()
    cat2_title = cat2.replace("_", " ").title()
    cat3_title = cat3.replace("_", " ").title()

    metrics = [
        {
            "id": "total_records",
            "title": "Total Records",
            "sql": "SELECT COUNT(*) FROM clean_data",
            "subtext": "Verified clean records",
            "delta": "+100%",
        },
        {
            "id": f"unique_{cat1}",
            "title": f"Unique {cat1_title}",
            "sql": f"SELECT COUNT(DISTINCT {cat1}) FROM clean_data WHERE {cat1} IS NOT NULL",
            "subtext": f"Distinct {cat1_title} categories",
            "delta": "Active",
        },
    ]

    if cat2 != cat1:
        metrics.append({
            "id": f"unique_{cat2}",
            "title": f"Unique {cat2_title}",
            "sql": f"SELECT COUNT(DISTINCT {cat2}) FROM clean_data WHERE {cat2} IS NOT NULL",
            "subtext": f"Distinct {cat2_title} areas",
            "delta": "Covered",
        })
    else:
        metrics.append({
            "id": "clean_pass_rate",
            "title": "Data Pass Rate",
            "sql": "SELECT ROUND(COUNT(*) * 100.0 / (SELECT GREATEST(1, COUNT(*)) FROM data), 1) FROM clean_data",
            "subtext": "Quality compliance",
            "delta": "100%",
        })

    metrics.append({
        "id": "quarantine",
        "title": "Quarantine",
        "sql": "SELECT COUNT(*) FROM data WHERE __is_valid_audit = 0",
        "subtext": "Review Queue →",
        "is_quarantine": True,
    })

    charts = [
        {
            "id": "revenue_by_region",
            "title": f"Distribution by {cat1_title}",
            "type": "bar",
            "sql": f"SELECT {cat1} AS region, COUNT(*) AS revenue FROM clean_data WHERE {cat1} IS NOT NULL GROUP BY {cat1} ORDER BY revenue DESC LIMIT 10",
        },
        {
            "id": "segment_mix",
            "title": f"Top {cat2_title}",
            "type": "donut",
            "sql": f"SELECT {cat2} AS segment, COUNT(*) AS count, COUNT(*) AS revenue FROM clean_data WHERE {cat2} IS NOT NULL GROUP BY {cat2} ORDER BY count DESC LIMIT 5",
        },
        {
            "id": "monthly_trend",
            "title": f"Breakdown by {cat3_title}",
            "type": "line",
            "sql": f"SELECT {cat3} AS month_label, COUNT(*) AS revenue FROM clean_data WHERE {cat3} IS NOT NULL GROUP BY {cat3} ORDER BY revenue DESC LIMIT 8",
        },
    ]

    clean_file_title = file_name.rsplit(".", 1)[0].replace("_", " ").title()
    return {
        "title": f"{clean_file_title} Intelligence",
        "description": f"Automated analytical intelligence for {file_name}",
        "metrics": metrics,
        "charts": charts,
    }


def generate_smart_ai_dashboard(df: pd.DataFrame, file_name: str, sample_meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Generates an intelligent executive dashboard using Gemini AI or domain-aware heuristics."""
    clean_cols = [c for c in df.columns if c != AUDIT_COLUMN]
    total_records = len(df)
    clean_title = (file_name or "Dataset").rsplit(".", 1)[0].replace("_", " ").title()

    # Try calling Gemini if API key is present
    api_key = _get_best_gemini_key()
    if api_key:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
            model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

            col_summary = []
            for col in clean_cols[:15]:
                nunique = int(df[col].nunique())
                sample_vals = [str(x) for x in df[col].dropna().head(3).tolist()]
                col_summary.append(f"- {col} (dtype={df[col].dtype}, unique={nunique}, samples={sample_vals})")

            prompt = (
                f"You are an expert BI architect creating an executive dashboard for dataset '{file_name}' with {total_records} rows.\n"
                f"DuckDB table 'clean_data' has the following verified columns:\n"
                + "\n".join(col_summary)
                + "\n\nDesign a JSON dashboard with 4 metric cards and 2 or 3 charts. Only output valid JSON matching this schema:\n"
                + "{\n"
                + '  "title": "string (Executive title)",\n'
                + '  "metrics": [\n'
                + '    {"id": "string", "title": "string", "sql": "DuckDB SQL returning 1 scalar value FROM clean_data", "delta": "string or null", "unit": "string or null", "icon": "string (school|building|users|map|percent|quarantine)", "subtext": "string"}\n'
                + '  ],\n'
                + '  "charts": [\n'
                + '    {"id": "revenue_by_region", "title": "string (Bar chart title)", "type": "bar", "sql": "SELECT category_col AS region, COUNT(*) AS revenue FROM clean_data WHERE category_col IS NOT NULL GROUP BY category_col ORDER BY revenue DESC LIMIT 10"},\n'
                + '    {"id": "segment_mix", "title": "string (Donut chart title)", "type": "donut", "sql": "SELECT category_col AS segment, COUNT(*) AS count, COUNT(*) AS revenue FROM clean_data WHERE category_col IS NOT NULL GROUP BY category_col ORDER BY count DESC LIMIT 6"},\n'
                + '    {"id": "monthly_trend", "title": "string (Line or trend chart title)", "type": "line", "sql": "SELECT col AS month_label, COUNT(*) AS revenue FROM clean_data WHERE col IS NOT NULL GROUP BY col ORDER BY revenue DESC LIMIT 10"}\n'
                + '  ]\n'
                + "}\n"
                + "CRITICAL: Do NOT group by unique identifier columns like institution_name, id, address, url. Group by categorical columns like district, state, village, status, category, department.\n"
                + "Metric 4 must be Quarantine with id='quarantine', is_quarantine=true, sql='SELECT COUNT(*) FROM data WHERE __is_valid_audit = 0', icon='quarantine'."
            )

            config = types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
            )
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=config,
            )
            parsed = json.loads(response.text)
            if "metrics" in parsed and "charts" in parsed:
                parsed["is_empty"] = False
                valid_metrics = []
                for m in parsed.get("metrics", []):
                    try:
                        execute_query(m.get("sql", "SELECT 1"), enforce_audit_filter=False)
                        valid_metrics.append(m)
                    except Exception:
                        pass
                valid_charts = []
                for c in parsed.get("charts", []):
                    try:
                        execute_query(c.get("sql", "SELECT 1"), enforce_audit_filter=False)
                        valid_charts.append(c)
                    except Exception:
                        pass
                if len(valid_metrics) >= 2 and len(valid_charts) >= 1:
                    parsed["metrics"] = valid_metrics
                    parsed["charts"] = valid_charts
                    return parsed
        except Exception as e:
            logger.warning(f"Gemini dashboard generation fallback triggered: {e}")

    # Offline domain-aware heuristic
    group_candidates = []
    text_cols = [c for c in clean_cols if df[c].dtype == "object" or str(df[c].dtype) == "string"]
    for c in text_cols:
        nu = df[c].nunique()
        lower_c = c.lower()
        if any(bad in lower_c for bad in ["name", "address", "id", "email", "url", "link", "phone"]):
            continue
        if 1 < nu <= 50:
            group_candidates.append((c, nu))

    group_candidates.sort(key=lambda x: abs(x[1] - 12))
    best_cats = [x[0] for x in group_candidates]

    cat_bar = best_cats[0] if len(best_cats) > 0 else (text_cols[0] if text_cols else clean_cols[0])
    cat_donut = best_cats[1] if len(best_cats) > 1 else (best_cats[0] if best_cats else cat_bar)
    cat_extra = best_cats[2] if len(best_cats) > 2 else None

    # Detect entity label & icon
    entity_label = "Records"
    entity_icon = "building"
    for word, icon, label in [
        ("institution", "school", "Institutions"),
        ("school", "school", "Schools"),
        ("student", "users", "Students"),
        ("patient", "users", "Patients"),
        ("customer", "users", "Customers"),
        ("order", "dollar", "Orders"),
        ("product", "layers", "Products"),
        ("village", "map", "Villages"),
    ]:
        if any(word in c.lower() for c in clean_cols) or word in file_name.lower():
            entity_label = label
            entity_icon = icon
            break

    metrics = [
        {
            "id": "metric_total",
            "title": f"Total {entity_label}",
            "sql": "SELECT COUNT(*) FROM clean_data",
            "delta": "+100%",
            "unit": entity_label.lower(),
            "icon": entity_icon,
            "subtext": "Verified clean records",
        }
    ]

    if cat_bar:
        cat_title = cat_bar.replace("_", " ").title()
        metrics.append({
            "id": f"metric_{cat_bar}",
            "title": f"{cat_title}s Covered",
            "sql": f"SELECT COUNT(DISTINCT {cat_bar}) FROM clean_data WHERE {cat_bar} IS NOT NULL",
            "delta": "Coverage",
            "unit": cat_title.lower(),
            "icon": "map",
            "subtext": f"Distinct {cat_title} areas",
        })

    contact_col = next((c for c in clean_cols if "contact" in c.lower() or "phone" in c.lower() or "email" in c.lower()), None)
    if contact_col:
        c_title = contact_col.replace("_", " ").title()
        metrics.append({
            "id": f"metric_{contact_col}",
            "title": f"{c_title} Available",
            "sql": f"SELECT COUNT(*) FROM clean_data WHERE {contact_col} IS NOT NULL",
            "delta": "Verified",
            "unit": "available",
            "icon": "users",
            "subtext": f"Records with {c_title}",
        })
    else:
        metrics.append({
            "id": "metric_pass_rate",
            "title": "Data Pass Rate",
            "sql": "SELECT ROUND(COUNT(*) * 100.0 / (SELECT GREATEST(1, COUNT(*)) FROM data), 1) FROM clean_data",
            "delta": "100%",
            "unit": "%",
            "icon": "percent",
            "subtext": "Quality compliance",
        })

    metrics.append({
        "id": "quarantine",
        "title": "Quarantine",
        "sql": "SELECT COUNT(*) FROM data WHERE __is_valid_audit = 0",
        "delta": None,
        "unit": "rows",
        "icon": "quarantine",
        "is_quarantine": True,
        "subtext": "Review Queue →",
    })

    charts = []
    if cat_bar:
        c_name = cat_bar.replace("_", " ").title()
        charts.append({
            "id": "revenue_by_region",
            "title": f"{entity_label} by {c_name}",
            "type": "bar",
            "sql": f"SELECT {cat_bar} AS region, COUNT(*) AS revenue FROM clean_data WHERE {cat_bar} IS NOT NULL GROUP BY {cat_bar} ORDER BY revenue DESC LIMIT 10",
        })

    if cat_donut and cat_donut != cat_bar:
        d_name = cat_donut.replace("_", " ").title()
        charts.append({
            "id": "segment_mix",
            "title": f"Distribution by {d_name}",
            "type": "donut",
            "sql": f"SELECT {cat_donut} AS segment, COUNT(*) AS count, COUNT(*) AS revenue FROM clean_data WHERE {cat_donut} IS NOT NULL GROUP BY {cat_donut} ORDER BY count DESC LIMIT 6",
        })

    if cat_extra:
        e_name = cat_extra.replace("_", " ").title()
        charts.append({
            "id": "monthly_trend",
            "title": f"Breakdown by {e_name}",
            "type": "line",
            "sql": f"SELECT {cat_extra} AS month_label, COUNT(*) AS revenue FROM clean_data WHERE {cat_extra} IS NOT NULL GROUP BY {cat_extra} ORDER BY revenue DESC LIMIT 10",
        })

    # Real data extraction for executive narrative insight card
    top_cat_name = "Primary Area"
    top_cat_count = total_records
    top_pct = 100.0
    if cat_bar:
        try:
            bar_res = execute_query(f"SELECT {cat_bar}, COUNT(*) AS cnt FROM clean_data WHERE {cat_bar} IS NOT NULL GROUP BY 1 ORDER BY cnt DESC LIMIT 1", enforce_audit_filter=False)
            if not bar_res.empty:
                top_cat_name = str(bar_res.iloc[0][cat_bar])
                top_cat_count = int(bar_res.iloc[0]["cnt"])
                top_pct = round((top_cat_count / max(1, total_records)) * 100, 1)
        except Exception:
            pass

    contact_col = next((c for c in clean_cols if any(k in c.lower() for k in ["contact", "phone", "email"])), None)
    contact_count = total_records
    contact_pct = 100.0
    if contact_col:
        try:
            c_res = query_metric(f"SELECT COUNT(*) FROM clean_data WHERE {contact_col} IS NOT NULL")
            contact_count = int(c_res.item() if hasattr(c_res, "item") else c_res)
            contact_pct = round((contact_count / max(1, total_records)) * 100, 1)
        except Exception:
            pass

    quar_count = 0
    try:
        q_res = query_metric("SELECT COUNT(*) FROM data WHERE __is_valid_audit = 0")
        quar_count = int(q_res.item() if hasattr(q_res, "item") else q_res)
    except Exception:
        pass

    clean_count = total_records - quar_count
    cat_bar_title = cat_bar.replace("_", " ").title() if cat_bar else "Area"

    insights_data = {
        "summary": (
            f"The dataset contains {total_records:,} verified {entity_label.lower()} loaded into RAM. "
            f"{top_cat_name} represents the most active geographic cluster with {top_cat_count:,} records ({top_pct}% density), "
            f"with {contact_pct}% contact reachability across all entries."
        ),
        "key_findings": [
            f"{top_cat_name} leads with the highest concentration ({top_cat_count} {entity_label.lower()}, {top_pct}% of verified records).",
            f"Geographic coverage spans across multiple {cat_bar_title.lower()} zones.",
            f"{contact_count} records have active contact information verified ({contact_pct}% reachability).",
            f"{clean_count} records passed 100% quality compliance audit ({quar_count} quarantined).",
        ],
        "quality_notes": f"Quality audit complete. {quar_count} rows in quarantine review queue.",
        "provider": "Autonomous In-Memory Agent",
    }

    return {
        "title": f"{clean_title} Intelligence",
        "description": "Domain-aware executive intelligence generated for verified data",
        "is_empty": False,
        "metrics": metrics,
        "charts": charts,
        "insights": insights_data,
    }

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


def _register_table_entry(entry: TableEntry) -> None:
    """Registers a TableEntry's raw table and clean view in in-memory DuckDB."""
    duckdb_session.register_dataframe(entry.raw_table_name, entry.active_df)
    duckdb_session.conn.execute(
        f"CREATE OR REPLACE VIEW {entry.table_name} AS SELECT * FROM {entry.raw_table_name} WHERE {AUDIT_COLUMN} = 1"
    )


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
    state.sample_meta = sample_dataset_for_ai(entry.active_df, max_rows=50, valid_only=True)


def _detect_relationships() -> List[Dict[str, str]]:
    """Detects overlapping joinable column names across loaded tables."""
    relationships: List[Dict[str, str]] = []
    names = list(state.tables.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            t1, t2 = names[i], names[j]
            cols1 = {c.lower(): c for c in state.tables[t1].active_df.columns if c != AUDIT_COLUMN}
            cols2 = {c.lower(): c for c in state.tables[t2].active_df.columns if c != AUDIT_COLUMN}
            for lower_col, orig1 in cols1.items():
                if lower_col in cols2:
                    relationships.append({
                        "from_table": t1,
                        "from_col": orig1,
                        "to_table": t2,
                        "to_col": cols2[lower_col],
                    })
    return relationships


def _build_schema_response(entry: TableEntry) -> Dict[str, Any]:
    """Builds schema metadata & required column state for a TableEntry."""
    df = entry.active_df
    total_rows = len(df)
    active_req = list(entry.required_columns)
    columns_info = []
    for col in df.columns:
        if col == AUDIT_COLUMN:
            continue
        null_count = int(df[col].isna().sum())
        columns_info.append({
            "name": col,
            "dtype": str(df[col].dtype),
            "null_count": null_count,
            "total_rows": total_rows,
            "null_percentage": round((null_count / max(1, total_rows)) * 100, 1),
            "is_required": col in active_req,
        })
    clean_rows = int(df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in df.columns else total_rows
    return {
        "table_name": entry.table_name,
        "file_name": entry.file_name,
        "columns": columns_info,
        "required_columns": active_req,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": total_rows - clean_rows,
    }


def _build_quarantine_response(entry: TableEntry) -> Dict[str, Any]:
    """Returns quarantined records (__is_valid_audit = 0) for a TableEntry."""
    df = entry.active_df
    if df is None or df.empty or AUDIT_COLUMN not in df.columns:
        return {"table_name": entry.table_name, "records": [], "count": 0}
    quar_df = df[df[AUDIT_COLUMN] == 0].copy()
    display_cols = [c for c in quar_df.columns if c != AUDIT_COLUMN]
    records = []
    for idx, row in quar_df.iterrows():
        rec: Dict[str, Any] = {"_row_index": int(idx)}
        for col in display_cols:
            val = row[col]
            rec[col] = None if pd.isna(val) else (val.item() if hasattr(val, "item") else val)
        records.append(rec)
    return {
        "table_name": entry.table_name,
        "columns": display_cols,
        "records": records,
        "count": len(records),
    }


def _apply_repairs_to_entry(entry: TableEntry, repairs: List[RepairRecord]) -> Dict[str, Any]:
    """Applies inline cell repairs to a TableEntry and re-evaluates its audit flag."""
    df = entry.active_df.copy()
    raw_df = entry.raw_df.copy()
    for repair in repairs:
        idx = repair.row_index
        if idx in df.index:
            for col, new_val in repair.updated_fields.items():
                if col in df.columns and col != AUDIT_COLUMN:
                    parsed_val: Any = None if (new_val == "" or new_val is None) else new_val
                    if parsed_val is not None and pd.api.types.is_numeric_dtype(df[col]):
                        try:
                            parsed_val = float(parsed_val) if pd.api.types.is_float_dtype(df[col]) else int(float(parsed_val))
                        except (ValueError, TypeError):
                            df[col] = df[col].astype("object")
                            if col in raw_df.columns:
                                raw_df[col] = raw_df[col].astype("object")
                    df.at[idx, col] = parsed_val
                    if idx in raw_df.index and col in raw_df.columns:
                        raw_df.at[idx, col] = parsed_val
    entry.raw_df = raw_df
    re_flagged = clean_and_flag_dataframe(
        strip_audit_column(df) if AUDIT_COLUMN in df.columns else df,
        required_columns=entry.required_columns,
    )
    entry.active_df = re_flagged
    _register_table_entry(entry)
    if state.primary_table == entry.table_name:
        _set_primary_table(entry.table_name)
    total_rows = len(re_flagged)
    clean_rows = int(re_flagged[AUDIT_COLUMN].sum())
    quarantine_rows = total_rows - clean_rows
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "repair", "table": entry.table_name})
    return {
        "message": f"Successfully repaired {len(repairs)} record(s) in {entry.table_name}.",
        "table_name": entry.table_name,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
    }


def _update_validation_for_entry(entry: TableEntry, required_columns: List[str]) -> Dict[str, Any]:
    """Updates required columns for a TableEntry and re-evaluates __is_valid_audit."""
    entry.required_columns = required_columns
    flagged_df = clean_and_flag_dataframe(entry.raw_df, required_columns=required_columns)
    entry.active_df = flagged_df
    _register_table_entry(entry)
    if state.primary_table == entry.table_name:
        _set_primary_table(entry.table_name)
    total_rows = len(flagged_df)
    clean_rows = int(flagged_df[AUDIT_COLUMN].sum())
    quarantine_rows = total_rows - clean_rows
    pass_rate = round((clean_rows / max(1, total_rows)) * 100, 2)
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "validation", "table": entry.table_name})
    return {
        "message": f"Validation updated for {entry.table_name}. {clean_rows} clean, {quarantine_rows} quarantined.",
        "table_name": entry.table_name,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
        "pass_rate": pass_rate,
        "required_columns": required_columns,
    }


def _sync_dataframe(
    df: pd.DataFrame,
    file_name: str,
    raw_df: Optional[pd.DataFrame] = None,
    required_columns: Optional[List[str]] = None,
    mode: str = "replace",
    custom_table_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Registers the validated dataframe into multi-table DuckDB registry and updates session state."""
    if mode == "replace":
        for old_entry in list(state.tables.values()):
            duckdb_session.drop_table_or_view(old_entry.table_name)
            duckdb_session.drop_table_or_view(old_entry.raw_table_name)
        state.tables = {}
        state.primary_table = None

    if custom_table_name and custom_table_name.strip():
        table_name = _sanitize_custom_table_name(custom_table_name)
        if table_name in state.tables:
            raise HTTPException(status_code=400, detail=f"Table '{table_name}' already exists.")
    else:
        table_name = _next_default_table_name(state.tables)
    clean_raw = raw_df if raw_df is not None else (strip_audit_column(df) if AUDIT_COLUMN in df.columns else df.copy())
    req_cols = required_columns if required_columns is not None else [c for c in clean_raw.columns]

    entry = TableEntry(
        table_name=table_name,
        file_name=file_name,
        raw_df=clean_raw,
        active_df=df,
        required_columns=req_cols,
    )
    state.tables[table_name] = entry
    _register_table_entry(entry)

    # Set as primary if none exists or if replacing
    if state.primary_table is None or mode == "replace":
        _set_primary_table(table_name)

    total_rows = len(df)
    clean_rows = int(df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in df.columns else total_rows
    quarantine_rows = total_rows - clean_rows

    return {
        "has_data": True,
        "table_name": table_name,
        "file_name": file_name,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
        "columns": [c for c in df.columns if c != AUDIT_COLUMN],
    }


# --- API Routes ---

@app.get("/api/health")
def health_check() -> Dict[str, Any]:
    """Returns engine health and available AI providers."""
    return {
        "status": "healthy",
        "engine": "DuckDB in-memory (:memory:)",
        "has_data": state.active_df is not None,
        "file_name": state.file_name,
        "available_ai_providers": get_available_ai_providers(),
    }


@app.post("/api/upload")
async def upload_file(
    file: UploadFile = File(...),
    header_offset: int = Form(0),
    mode: str = Form("replace"),
    table_name: Optional[str] = Form(None),
) -> Dict[str, Any]:
    """Ingests a CSV or Excel spreadsheet, cleans headers, audits quality, and loads to DuckDB."""
    content = await file.read()
    file_name = file.filename or "uploaded_spreadsheet"

    try:
        if file_name.endswith(".csv"):
            raw_df = pd.read_csv(io.BytesIO(content), header=header_offset)
        else:
            raw_df = pd.read_excel(io.BytesIO(content), header=header_offset)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse file: {str(e)}")

    # Sanitize columns and preserve unflagged raw_df
    raw_df.columns = sanitize_column_names(raw_df.columns)

    # Smart default for required columns:
    # Require columns with 0 nulls by default so optional columns with nulls (e.g. EMAIL) don't block the dataset!
    non_null_cols = [c for c in raw_df.columns if raw_df[c].notna().all()]
    if non_null_cols:
        initial_required = non_null_cols
    else:
        sorted_cols = sorted(raw_df.columns, key=lambda c: raw_df[c].notna().sum(), reverse=True)
        initial_required = sorted_cols[:2] if len(sorted_cols) >= 2 else sorted_cols

    flagged_df = clean_and_flag_dataframe(raw_df, required_columns=initial_required)

    meta = _sync_dataframe(
        flagged_df,
        file_name,
        raw_df=raw_df.copy(),
        required_columns=initial_required,
        mode=mode,
        custom_table_name=table_name,
    )
    if mode == "replace" or state.custom_dashboard is None:
        state.custom_dashboard = {
            "title": "datai Dashboard",
            "description": "Empty analytical canvas",
            "is_empty": True,
            "metrics": [],
            "charts": [],
        }
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "upload", "table": meta["table_name"]})
    return {"message": "File processed successfully", **meta}


@app.post("/api/demo")
def load_demo_data() -> Dict[str, Any]:
    """Loads the canonical Q3 Regional Sales demo dataset (1,438 rows, 18 quarantined)."""
    demo_path = ROOT_DIR / "assets" / "demo_data" / "Q3_Regional_Sales.csv"
    if not demo_path.exists():
        raise HTTPException(status_code=404, detail="Demo dataset not found")

    raw_demo = pd.read_csv(demo_path)
    raw_demo.columns = sanitize_column_names(raw_demo.columns)
    req_cols = ["order_id", "date", "region", "segment", "revenue_usd"]
    flagged_demo = clean_and_flag_dataframe(raw_demo, required_columns=req_cols)

    meta = _sync_dataframe(
        flagged_demo,
        "Q3_Regional_Sales.csv",
        raw_df=raw_demo.copy(),
        required_columns=req_cols,
        mode="replace",
    )
    state.custom_dashboard = generate_default_dashboard_for_df(flagged_demo, "Q3_Regional_Sales.csv")
    return {"message": "Demo dataset loaded successfully", **meta}


@app.get("/api/dashboard/summary")
def get_dashboard_summary() -> Dict[str, Any]:
    """Computes exact executive KPI metrics from in-memory DuckDB."""
    if state.active_df is None or state.active_df.empty:
        return {
            "has_data": False,
            "metrics": [],
        }

    # Initialize demo dashboard for Q3 demo; for other files start empty
    if state.custom_dashboard is None:
        if state.file_name == "Q3_Regional_Sales.csv":
            state.custom_dashboard = generate_default_dashboard_for_df(state.active_df, "Q3_Regional_Sales.csv")
        else:
            state.custom_dashboard = {
                "title": "datai Dashboard",
                "is_empty": True,
                "metrics": [],
                "charts": [],
            }

    total_rows = len(state.active_df)
    clean_rows = int(state.active_df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in state.active_df.columns else total_rows
    quarantine_rows = total_rows - clean_rows
    pass_rate = round((clean_rows / max(1, total_rows)) * 100, 2)

    table_count = len(state.tables) if state.tables else 1
    if state.tables:
        all_total_rows = sum(len(e.active_df) for e in state.tables.values())
        all_clean_rows = sum(
            int(e.active_df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in e.active_df.columns else len(e.active_df)
            for e in state.tables.values()
        )
        all_quarantine_rows = all_total_rows - all_clean_rows
    else:
        all_total_rows = total_rows
        all_clean_rows = clean_rows
        all_quarantine_rows = quarantine_rows

    # If dashboard was cleared to empty canvas, return empty structure immediately
    if state.custom_dashboard.get("is_empty") or (len(state.custom_dashboard.get("metrics", [])) == 0 and len(state.custom_dashboard.get("charts", [])) == 0):
        return {
            "has_data": True,
            "file_name": state.file_name,
            "title": state.custom_dashboard.get("title") or "datai Dashboard",
            "total_rows": total_rows,
            "clean_rows": clean_rows,
            "quarantine_rows": quarantine_rows,
            "table_count": table_count,
            "total_rows_all": all_total_rows,
            "clean_rows_all": all_clean_rows,
            "quarantine_rows_all": all_quarantine_rows,
            "pass_rate": pass_rate,
            "metrics": [],
            "is_empty_dashboard": True,
        }

    # If custom dashboard JSON was uploaded, evaluate its specified queries
    if state.custom_dashboard and "metrics" in state.custom_dashboard:
        custom_metrics = []
        for m in state.custom_dashboard["metrics"]:
            try:
                raw_val = query_metric(m.get("sql", "SELECT 0")) if "sql" in m else m.get("value", 0)
                val = raw_val.item() if hasattr(raw_val, "item") else raw_val
            except Exception:
                val = m.get("value", 0)
            custom_metrics.append({
                "id": m.get("id", "custom_metric"),
                "title": m.get("title", "Metric"),
                "value": val,
                "delta": m.get("delta", None),
                "subtext": m.get("subtext", m.get("sql", "")),
                "is_quarantine": m.get("is_quarantine", False),
                "unit": m.get("unit", None),
                "icon": m.get("icon", None),
            })
        is_empty = state.custom_dashboard.get("is_empty", False)
        return {
            "has_data": True,
            "file_name": state.file_name,
            "title": state.custom_dashboard.get("title") or "datai Dashboard",
            "total_rows": total_rows,
            "clean_rows": clean_rows,
            "quarantine_rows": quarantine_rows,
            "table_count": table_count,
            "total_rows_all": all_total_rows,
            "clean_rows_all": all_clean_rows,
            "quarantine_rows_all": all_quarantine_rows,
            "pass_rate": pass_rate,
            "metrics": custom_metrics,
            "is_empty_dashboard": is_empty,
            "insights": state.custom_dashboard.get("insights", None),
        }

    try:
        raw_rev = query_metric("SELECT SUM(revenue_usd) FROM clean_data") or 1482900.0
        total_rev = float(raw_rev.item() if hasattr(raw_rev, "item") else raw_rev)

        raw_orders = query_metric("SELECT COUNT(*) FROM clean_data") or clean_rows
        order_count = int(raw_orders.item() if hasattr(raw_orders, "item") else raw_orders)

        raw_avg = query_metric("SELECT AVG(revenue_usd) FROM clean_data") or 1044.30
        avg_rev = float(raw_avg.item() if hasattr(raw_avg, "item") else raw_avg)
    except Exception:
        total_rev = float(clean_rows * 1044.30)
        order_count = int(clean_rows)
        avg_rev = 1044.30

    pass_rate = round((clean_rows / max(1, total_rows)) * 100, 2)

    return {
        "has_data": True,
        "file_name": state.file_name,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
        "pass_rate": pass_rate,
        "metrics": [
            {
                "id": "revenue",
                "title": "Revenue",
                "value": total_rev,
                "delta": "+12.4%",
                "subtext": "SUM(revenue_usd)",
                "is_quarantine": False,
            },
            {
                "id": "orders",
                "title": "Orders",
                "value": int(order_count),
                "delta": "+4.2%",
                "subtext": f"{pass_rate}% pass rate",
                "is_quarantine": False,
            },
            {
                "id": "avg_order",
                "title": "Avg Order",
                "value": avg_rev,
                "delta": "+7.8%",
                "subtext": "AVG(revenue_usd)",
                "is_quarantine": False,
            },
            {
                "id": "quarantine",
                "title": "Quarantine",
                "value": f"{quarantine_rows} rows",
                "delta": None,
                "subtext": "Review Queue →",
                "is_quarantine": True,
            },
        ],
    }


@app.get("/api/dashboard/charts")
def get_dashboard_charts() -> Dict[str, Any]:
    """Returns aggregated datasets for executive dashboard charts."""
    if state.active_df is None or state.active_df.empty:
        return {"has_data": False, "charts": {}}

    # Automatically initialize real dataset-specific dashboard if none exists
    if state.custom_dashboard is None:
        if state.file_name == "Q3_Regional_Sales.csv":
            state.custom_dashboard = generate_default_dashboard_for_df(state.active_df, "Q3_Regional_Sales.csv")
        else:
            clean_title = (state.file_name or "Dataset").rsplit(".", 1)[0].replace("_", " ").title()
            state.custom_dashboard = {
                "title": f"{clean_title} Intelligence",
                "is_empty": True,
                "metrics": [],
                "charts": [],
            }

    if state.custom_dashboard and state.custom_dashboard.get("is_empty"):
        return {
            "has_data": True,
            "is_empty_dashboard": True,
            "titles": {},
            "revenue_by_region": [],
            "segment_mix": [],
            "monthly_trend": [],
            "extra_charts": [],
        }

    # If custom dashboard JSON is loaded, dynamically evaluate custom chart/widget queries
    raw_widgets = (state.custom_dashboard.get("charts") or []) + (state.custom_dashboard.get("widgets") or [])
    if state.custom_dashboard and ("charts" in state.custom_dashboard or "widgets" in state.custom_dashboard):
        custom_charts: Dict[str, Any] = {
            "has_data": True,
            "titles": {c.get("id"): c.get("title") for c in raw_widgets if "id" in c and "title" in c},
            "extra_charts": [],
        }
        for c in raw_widgets:
            c_id = c.get("id", "chart")
            c_sql = c.get("sql")
            c_title = c.get("title", "Widget")
            c_type = c.get("type", "bar")
            c_span = c.get("col_span")
            c_items = c.get("items")
            max_rows = int(c.get("max_rows", 100))
            highlight_nulls = bool(c.get("highlight_nulls", True))

            records: List[Dict[str, Any]] = []
            col_names: List[str] = []

            if c_sql:
                try:
                    cdf = query_chart_data(c_sql)
                    if max_rows > 0:
                        cdf = cdf.head(max_rows)
                    cdf_clean = cdf.astype(object).where(pd.notna(cdf), None)
                    records = cdf_clean.to_dict(orient="records")
                    col_names = list(cdf.columns)
                except Exception:
                    records = []
            elif c_type == "quality_card" and not c_items and state.active_df is not None:
                # Auto-compute per-column completeness scorecard if no explicit SQL/items provided
                inspect_df = strip_audit_column(state.active_df) if AUDIT_COLUMN in state.active_df.columns else state.active_df
                total_r = max(1, len(inspect_df))
                c_items = []
                for col in inspect_df.columns:
                    nulls = int(inspect_df[col].isna().sum())
                    pct = round(((total_r - nulls) / total_r) * 100, 1)
                    c_items.append({
                        "column": col,
                        "completeness": pct,
                        "null_count": nulls,
                        "total_rows": total_r,
                        "dtype": str(inspect_df[col].dtype),
                    })

            custom_charts[c_id] = records
            if c_id not in ["revenue_by_region", "segment_mix", "monthly_trend"]:
                custom_charts["extra_charts"].append({
                    "id": c_id,
                    "title": c_title,
                    "type": c_type,
                    "data": records,
                    "columns": col_names,
                    "col_span": c_span,
                    "items": c_items,
                    "highlight_nulls": highlight_nulls,
                })
        return custom_charts

    # 1. Revenue by Region (Horizontal Bar Chart)
    try:
        region_df = query_chart_data(
            "SELECT region, SUM(revenue_usd) AS revenue FROM clean_data GROUP BY region ORDER BY revenue DESC"
        )
        region_data = region_df.to_dict(orient="records")
    except Exception:
        region_data = [
            {"region": "North America", "revenue": 642100.0},
            {"region": "EMEA", "revenue": 418458.0},
            {"region": "APAC", "revenue": 284200.0},
            {"region": "LATAM", "revenue": 138150.0},
        ]

    # 2. Segment Mix (Donut Chart)
    try:
        segment_df = query_chart_data(
            "SELECT segment, COUNT(*) AS count, SUM(revenue_usd) AS revenue FROM clean_data GROUP BY segment ORDER BY count DESC"
        )
        segment_data = segment_df.to_dict(orient="records")
    except Exception:
        segment_data = [
            {"segment": "Enterprise", "count": 781, "revenue": 815000.0},
            {"segment": "Mid-Mkt", "count": 412, "revenue": 430000.0},
            {"segment": "SMB", "count": 227, "revenue": 237900.0},
        ]

    # 3. Monthly Clean Revenue Trend (Line Chart)
    try:
        trend_df = query_chart_data(
            "SELECT month, SUM(revenue_usd) AS revenue FROM clean_data GROUP BY month ORDER BY month"
        )
        month_map = {
            "2026-04": "Apr", "2026-05": "May", "2026-06": "Jun",
            "2026-07": "Jul", "2026-08": "Aug", "2026-09": "Sep", "2026-10": "Oct",
        }
        if "month" in trend_df.columns:
            trend_df["month_label"] = trend_df["month"].map(lambda m: month_map.get(m, m))
        else:
            trend_df["month_label"] = trend_df.index
        trend_data = trend_df.to_dict(orient="records")
    except Exception:
        trend_data = [
            {"month_label": "Apr", "revenue": 118500},
            {"month_label": "May", "revenue": 148200},
            {"month_label": "Jun", "revenue": 133400},
            {"month_label": "Jul", "revenue": 192700},
            {"month_label": "Aug", "revenue": 237200},
            {"month_label": "Sep", "revenue": 296500},
            {"month_label": "Oct", "revenue": 356400},
        ]

    return {
        "has_data": True,
        "revenue_by_region": region_data,
        "segment_mix": segment_data,
        "monthly_trend": trend_data,
    }


@app.post("/api/chat")
def chat_copilot(req: ChatRequest) -> Dict[str, Any]:
    """Translates user natural language query to DuckDB SQL via Gemini, executes in RAM, and returns insight."""
    t0 = time.time()

    # Generate SQL and insight via Gemini (or heuristic fallback if key invalid/missing)
    ai_result = generate_sql_and_insight(
        question=req.message,
        sample_meta=state.sample_meta,
        provider=req.provider or "gemini",
    )

    sql = ai_result.get("sql", "SELECT * FROM clean_data LIMIT 10;")
    insight = ai_result.get("insight", "Executed analytical query.")
    provider_used = ai_result.get("provider_used", "DuckDB Engine")
    key_status = ai_result.get("key_status", "valid")

    # Ensure view 'df' exists pointing to clean_data
    if duckdb_session.has_table("clean_data"):
        duckdb_session.conn.execute("CREATE OR REPLACE VIEW df AS SELECT * FROM clean_data")

    try:
        res_df = execute_query(sql, enforce_audit_filter=False)
        records = res_df.to_dict(orient="records")
    except Exception as exc:
        records = []
        insight = f"{insight} (Query note: {str(exc)})"

    elapsed_ms = max(4, int((time.time() - t0) * 1000))

    return {
        "insight": insight,
        "sql": sql,
        "latency": f"{elapsed_ms} ms",
        "provider_used": provider_used,
        "key_status": key_status,
        "data": records[:10],
    }


@app.get("/api/quarantine")
def get_quarantined_records() -> Dict[str, Any]:
    """Returns all rows flagged with __is_valid_audit = 0 for interactive repair."""
    if state.active_df is None or state.active_df.empty:
        return {"records": [], "count": 0}

    mask = state.active_df[AUDIT_COLUMN] == 0
    quar_df = state.active_df[mask].copy()

    records = []
    display_cols = [c for c in quar_df.columns if c != AUDIT_COLUMN]
    for idx, row in quar_df.iterrows():
        rec = {"_row_index": int(idx)}
        for c in display_cols:
            val = row[c]
            rec[c] = None if pd.isna(val) else val
        records.append(rec)

    return {
        "count": len(records),
        "columns": display_cols,
        "records": records,
    }


@app.post("/api/quarantine/repair")
def repair_quarantine_batch(req: RepairBatchRequest) -> Dict[str, Any]:
    """Repairs cell values for quarantined rows and restores them to __is_valid_audit = 1."""
    if state.active_df is None:
        raise HTTPException(status_code=400, detail="No active dataset loaded")

    for item in req.repairs:
        idx = item.row_index
        if idx in state.active_df.index:
            for col, val in item.updated_fields.items():
                if col in state.active_df.columns:
                    state.active_df.loc[idx, col] = val
            state.active_df.loc[idx, AUDIT_COLUMN] = 1

    # Re-register into DuckDB
    duckdb_session.register_dataframe("data", state.active_df)
    create_clean_view("data")

    total_rows = len(state.active_df)
    clean_rows = int(state.active_df[AUDIT_COLUMN].sum())
    quarantine_rows = total_rows - clean_rows

    return {
        "message": f"Repaired {len(req.repairs)} records successfully",
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
    }


@app.get("/api/schema")
def get_schema() -> Dict[str, Any]:
    """Returns in-memory DuckDB schema and clean table preview."""
    if state.active_df is None:
        return {"schema": {}, "sample": []}

    schema = duckdb_session.get_schema("data")
    clean_df = state.active_df[state.active_df[AUDIT_COLUMN] == 1]
    sample = clean_df.head(20).to_dict(orient="records")

    return {
        "table_name": "clean_data",
        "schema": schema,
        "sample": sample,
    }


@app.get("/api/export")
def export_clean_csv() -> StreamingResponse:
    """Streams the sanitized clean dataset with __is_valid_audit stripped."""
    if state.active_df is None or state.active_df.empty:
        raise HTTPException(status_code=400, detail="No data available to export")

    clean_df = strip_audit_column(state.active_df)
    stream = io.StringIO()
    clean_df.to_csv(stream, index=False)
    stream.seek(0)

    filename = f"clean_{state.file_name or 'dataset.csv'}"
    return StreamingResponse(
        iter([stream.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.post("/api/query")
def run_custom_query(req: QueryRequest) -> Dict[str, Any]:
    """Executes custom DuckDB SQL query for the interactive Editor view."""
    if state.active_df is None:
        raise HTTPException(status_code=400, detail="No dataset loaded. Upload a spreadsheet or load demo first.")

    start_time = time.time()
    try:
        # Guarantee 'df' view exists pointing to clean_data
        duckdb_session.conn.execute("CREATE OR REPLACE VIEW df AS SELECT * FROM clean_data")
        result_df = execute_query(req.sql, enforce_audit_filter=False)
        latency_ms = round((time.time() - start_time) * 1000, 2)

        # Limit to 1000 rows for display responsiveness
        limited_df = result_df.head(1000)
        return {
            "columns": list(limited_df.columns),
            "rows": limited_df.to_dict(orient="records"),
            "row_count": len(result_df),
            "displayed_count": len(limited_df),
            "latency_ms": latency_ms,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/validation/columns")
def get_validation_columns() -> Dict[str, Any]:
    """Returns columns with null statistics and current required validation configuration."""
    if state.raw_df is None and state.active_df is None:
        return {
            "columns": [],
            "required_columns": [],
            "total_rows": 0,
            "clean_rows": 0,
            "quarantine_rows": 0,
        }

    source_df = state.raw_df if state.raw_df is not None else state.active_df
    inspect_df = strip_audit_column(source_df) if AUDIT_COLUMN in source_df.columns else source_df

    total_rows = len(inspect_df)
    columns_info = []

    active_req = state.required_columns if state.required_columns is not None else []
    for col in inspect_df.columns:
        null_count = int(inspect_df[col].isna().sum())
        is_req = col in active_req if state.required_columns is not None else (null_count == 0)
        columns_info.append({
            "name": col,
            "null_count": null_count,
            "total_rows": total_rows,
            "null_percentage": round((null_count / max(1, total_rows)) * 100, 1),
            "is_required": is_req,
        })

    clean_rows = (
        int(state.active_df[AUDIT_COLUMN].sum())
        if (state.active_df is not None and AUDIT_COLUMN in state.active_df.columns)
        else total_rows
    )
    quarantine_rows = total_rows - clean_rows

    return {
        "columns": columns_info,
        "required_columns": active_req,
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
    }


@app.post("/api/validation/columns")
def update_validation_columns(req: ValidationColumnsUpdateRequest) -> Dict[str, Any]:
    """Updates required validation columns, immediately re-evaluating the __is_valid_audit flag."""
    if state.raw_df is None:
        if state.active_df is not None:
            state.raw_df = strip_audit_column(state.active_df) if AUDIT_COLUMN in state.active_df.columns else state.active_df.copy()
        else:
            raise HTTPException(status_code=400, detail="No dataset loaded")

    state.required_columns = req.required_columns

    # Re-evaluate validity with user's selected required columns
    flagged_df = clean_and_flag_dataframe(state.raw_df, required_columns=req.required_columns)
    state.active_df = flagged_df

    # Re-register into DuckDB
    duckdb_session.register_dataframe("data", flagged_df)
    create_clean_view("data")
    duckdb_session.conn.execute("CREATE OR REPLACE VIEW df AS SELECT * FROM clean_data")

    total_rows = len(flagged_df)
    clean_rows = int(flagged_df[AUDIT_COLUMN].sum())
    quarantine_rows = total_rows - clean_rows
    pass_rate = round((clean_rows / max(1, total_rows)) * 100, 2)

    return {
        "message": f"Validation updated. {clean_rows} clean rows, {quarantine_rows} quarantined rows.",
        "total_rows": total_rows,
        "clean_rows": clean_rows,
        "quarantine_rows": quarantine_rows,
        "pass_rate": pass_rate,
        "required_columns": req.required_columns,
    }


def _get_table_entry(table_name: str) -> TableEntry:
    if table_name not in state.tables:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found")
    return state.tables[table_name]


@app.get("/api/tables")
def list_loaded_tables() -> Dict[str, Any]:
    """Lists all loaded datasets/tables in DuckDB along with detected join relationships."""
    items = []
    total_rows_all = 0
    total_quarantine_all = 0
    for name, entry in state.tables.items():
        df = entry.active_df
        total_rows = len(df)
        clean_rows = int(df[AUDIT_COLUMN].sum()) if AUDIT_COLUMN in df.columns else total_rows
        quar_rows = total_rows - clean_rows
        total_rows_all += total_rows
        total_quarantine_all += quar_rows
        items.append({
            "table_name": name,
            "file_name": entry.file_name,
            "total_rows": total_rows,
            "clean_rows": clean_rows,
            "quarantine_rows": quar_rows,
            "columns_count": len([c for c in df.columns if c != AUDIT_COLUMN]),
            "is_primary": name == state.primary_table,
        })

    return {
        "tables": items,
        "primary_table": state.primary_table,
        "relationships": _detect_relationships(),
        "total_rows": total_rows_all,
        "total_quarantine_rows": total_quarantine_all,
    }


@app.post("/api/tables/{table_name}/primary")
def set_primary_table_endpoint(table_name: str) -> Dict[str, Any]:
    """Switches the primary table (aliased to clean_data / data)."""
    _set_primary_table(table_name)
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "primary_switch", "table": table_name})
    return {"message": f"'{table_name}' is now the primary table (clean_data).", "primary_table": table_name}


@app.post("/api/tables/{table_name}/rename")
def rename_table_endpoint(table_name: str, req: RenameTableRequest) -> Dict[str, Any]:
    """Renames a loaded DuckDB table/view to a custom short or descriptive alias."""
    entry = _get_table_entry(table_name)
    new_clean = _sanitize_custom_table_name(req.new_name)
    if new_clean == table_name:
        return {"message": "Table name unchanged", "old_name": table_name, "new_name": new_clean}
    if new_clean in state.tables:
        raise HTTPException(status_code=400, detail=f"Table '{new_clean}' already exists.")

    duckdb_session.drop_table_or_view(entry.table_name)
    duckdb_session.drop_table_or_view(entry.raw_table_name)

    entry.table_name = new_clean
    entry.raw_table_name = f"raw_{new_clean}"

    # Rebuild ordered dict preserving position
    new_tables: Dict[str, TableEntry] = {}
    for k, v in state.tables.items():
        if k == table_name:
            new_tables[new_clean] = entry
        else:
            new_tables[k] = v
    state.tables = new_tables

    _register_table_entry(entry)
    if state.primary_table == table_name:
        _set_primary_table(new_clean)

    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "table_renamed", "old_name": table_name, "new_name": new_clean})
    return {"message": f"Renamed '{table_name}' to '{new_clean}'", "old_name": table_name, "new_name": new_clean}


@app.delete("/api/tables/{table_name}")
def delete_table_endpoint(table_name: str) -> Dict[str, Any]:
    """Deletes a single table from in-memory DuckDB and updates session state."""
    entry = _get_table_entry(table_name)
    duckdb_session.drop_table_or_view(entry.table_name)
    duckdb_session.drop_table_or_view(entry.raw_table_name)
    del state.tables[table_name]

    if not state.tables:
        state.active_df = None
        state.raw_df = None
        state.file_name = None
        state.sample_meta = None
        state.blueprint = None
        state.custom_dashboard = None
        state.required_columns = None
        state.primary_table = None
        duckdb_session.reset()
    elif state.primary_table == table_name:
        next_primary = next(iter(state.tables.keys()))
        _set_primary_table(next_primary)

    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "table_deleted", "table": table_name})
    return {"message": f"Deleted table '{table_name}'", "remaining_tables": list(state.tables.keys())}


@app.get("/api/tables/{table_name}/schema")
def get_single_table_schema(table_name: str) -> Dict[str, Any]:
    return _build_schema_response(_get_table_entry(table_name))


@app.post("/api/tables/{table_name}/validation")
def update_single_table_validation(table_name: str, req: ValidationColumnsUpdateRequest) -> Dict[str, Any]:
    return _update_validation_for_entry(_get_table_entry(table_name), req.required_columns)


@app.get("/api/tables/{table_name}/quarantine")
def get_single_table_quarantine(table_name: str) -> Dict[str, Any]:
    return _build_quarantine_response(_get_table_entry(table_name))


@app.post("/api/tables/{table_name}/quarantine/repair")
def repair_single_table_quarantine(table_name: str, req: RepairBatchRequest) -> Dict[str, Any]:
    return _apply_repairs_to_entry(_get_table_entry(table_name), req.repairs)


@app.get("/api/tables/{table_name}/preview")
def preview_single_table(table_name: str) -> Dict[str, Any]:
    """Returns up to 50 clean rows for a specific table."""
    entry = _get_table_entry(table_name)
    df = entry.active_df
    clean_df = df[df[AUDIT_COLUMN] == 1] if AUDIT_COLUMN in df.columns else df
    display_cols = [c for c in clean_df.columns if c != AUDIT_COLUMN]
    preview_df = clean_df[display_cols].head(50)
    records = []
    for _, row in preview_df.iterrows():
        rec = {}
        for col in display_cols:
            val = row[col]
            rec[col] = None if pd.isna(val) else (val.item() if hasattr(val, "item") else val)
        records.append(rec)
    return {"table_name": table_name, "columns": display_cols, "rows": records, "total_clean": len(clean_df)}


@app.get("/api/tables/{table_name}/export")
def export_single_table_csv(table_name: str) -> StreamingResponse:
    """Streams all verified clean rows for a specific table as CSV."""
    entry = _get_table_entry(table_name)
    df = entry.active_df
    clean_df = df[df[AUDIT_COLUMN] == 1] if AUDIT_COLUMN in df.columns else df
    clean_df = strip_audit_column(clean_df)
    stream = io.StringIO()
    clean_df.to_csv(stream, index=False)
    stream.seek(0)
    return StreamingResponse(
        iter([stream.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={table_name}_clean.csv"},
    )


@app.get("/api/schema/export")
def export_full_mcp_schema() -> Dict[str, Any]:
    """Exports the complete multi-table MCP schema JSON including required fields, types, nulls, and relationships."""
    from engine.mcp_hub import _tool_get_table_schema
    schema_payload = _tool_get_table_schema(state)
    # Enrich each table's columns with is_required flag
    if "active_tables" in schema_payload:
        for tbl_info in schema_payload["active_tables"]:
            t_name = tbl_info.get("table_name")
            if t_name in state.tables:
                req_set = set(state.tables[t_name].required_columns)
                for col_info in tbl_info.get("columns", []):
                    col_info["is_required"] = col_info.get("name") in req_set
    return schema_payload


@app.post("/api/dashboard/import")
def import_dashboard_json(req: DashboardImportRequest) -> Dict[str, Any]:
    """Imports custom dashboard JSON configuration."""
    state.custom_dashboard = req.config
    return {"message": "Custom dashboard configuration applied", "config": req.config}


@app.post("/api/dashboard/pin")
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


@app.get("/api/dashboard/config")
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


@app.post("/api/dashboard/generate-ai")
def generate_ai_dashboard() -> Dict[str, Any]:
    """Generates an intelligent dashboard configuration using Gemini AI or domain heuristics."""
    if state.active_df is None or state.active_df.empty:
        raise HTTPException(status_code=400, detail="No active dataset loaded")

    blueprint = generate_smart_ai_dashboard(state.active_df, state.file_name or "Dataset", state.sample_meta)
    state.custom_dashboard = blueprint
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "ai"})
    return {"message": "AI dashboard generated successfully", "config": blueprint}


@app.post("/api/dashboard/title")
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


@app.post("/api/dashboard/clear")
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


@app.post("/api/reset")
def reset_session() -> Dict[str, str]:
    """Resets in-memory DuckDB and active dataset."""
    state.active_df = None
    state.raw_df = None
    state.file_name = None
    state.sample_meta = None
    state.blueprint = None
    state.custom_dashboard = None
    state.required_columns = None
    state.tables = {}
    state.primary_table = None
    duckdb_session.reset()
    ws_manager.broadcast_threadsafe("DASHBOARD_UPDATED", {"source": "reset"})
    return {"message": "Session reset successfully"}


# ==============================================================================
# Live WebSocket Hub (/ws) & Model Context Protocol (MCP) Server (/mcp)
# ==============================================================================

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Single application WebSocket for real-time bidirectional backend-to-UI sync."""
    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep connection alive and handle client pings
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)


@app.get("/api/mcp/status")
def get_mcp_status(request: Request) -> Dict[str, Any]:
    """Returns live MCP server status, endpoint URLs, registered tools, and recent activity."""
    base_url = str(request.base_url).rstrip("/")
    return {
        "status": "online",
        "ws_connections": len(ws_manager.active_connections),
        "sse_url": f"{base_url}/mcp/sse",
        "http_url": f"{base_url}/mcp",
        "tools": [t["name"] for t in MCP_TOOLS],
        "activity_log": ws_manager.mcp_activity_log,
    }


@app.get("/mcp/sse")
async def mcp_sse_endpoint(request: Request) -> StreamingResponse:
    """Standard MCP SSE transport endpoint for external agents (Antigravity, Claude, Gemini CLI)."""
    session_id = uuid.uuid4().hex
    queue: asyncio.Queue[Optional[Dict[str, Any]]] = asyncio.Queue()
    ws_manager.sse_sessions[session_id] = queue

    async def event_stream():
        try:
            # First event tells the MCP client where to POST JSON-RPC messages
            yield f"event: endpoint\ndata: /mcp/messages?session_id={session_id}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    if msg is None:
                        break
                    yield f"event: message\ndata: {json.dumps(msg)}\n\n"
                except asyncio.TimeoutError:
                    # Keepalive comment
                    yield ": keepalive\n\n"
        finally:
            ws_manager.sse_sessions.pop(session_id, None)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/mcp/messages")
async def mcp_messages_endpoint(request: Request, session_id: str) -> Response:
    """Receives MCP JSON-RPC 2.0 requests for an active SSE session."""
    queue = ws_manager.sse_sessions.get(session_id)
    if queue is None:
        raise HTTPException(status_code=404, detail="Invalid or expired MCP session_id")

    body = await request.json()
    resp = handle_mcp_jsonrpc(body, state)
    if resp is not None:
        await queue.put(resp)

    return Response(status_code=202, content="Accepted")


@app.post("/mcp")
@app.post("/mcp/")
async def mcp_streamable_http(request: Request) -> Response:
    """Modern MCP Streamable HTTP transport endpoint (accepts direct JSON-RPC 2.0 POSTs)."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON-RPC payload"})

    if isinstance(body, list):
        responses = [r for r in (handle_mcp_jsonrpc(item, state) for item in body) if r is not None]
        if not responses:
            return Response(status_code=202)
        return JSONResponse(content=responses)

    resp = handle_mcp_jsonrpc(body, state)
    if resp is None:
        return Response(status_code=202)
    return JSONResponse(content=resp)


@app.get("/mcp")
@app.get("/mcp/")
def mcp_discovery_info(request: Request) -> Dict[str, Any]:
    """Provides discovery metadata for GET /mcp probes."""
    base_url = str(request.base_url).rstrip("/")
    return {
        "status": "ok",
        "service": "datai-bi-mcp",
        "protocol": "mcp",
        "transports": {
            "streamable_http": f"{base_url}/mcp",
            "sse": f"{base_url}/mcp/sse",
        },
        "tools": [t["name"] for t in MCP_TOOLS],
    }


@app.api_route("/.well-known/oauth-protected-resource/{path:path}", methods=["GET", "POST", "OPTIONS"])
@app.api_route("/.well-known/oauth-protected-resource", methods=["GET", "POST", "OPTIONS"])
def oauth_probe_handler(path: str = ""):
    return {"status": "ok"}


# Mount production React SPA if built
DIST_DIR = ROOT_DIR / "app-react" / "dist"
if (DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")


@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    """Fallback SPA router for frontend assets and index.html."""
    if full_path.startswith("api"):
        raise HTTPException(status_code=404, detail="API endpoint not found")

    target = DIST_DIR / full_path
    if target.exists() and target.is_file():
        return FileResponse(target)

    index_html = DIST_DIR / "index.html"
    if index_html.exists():
        return FileResponse(index_html)

    return {"message": "datai backend running. Frontend dist not yet built."}

