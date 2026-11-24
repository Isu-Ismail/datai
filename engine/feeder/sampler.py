"""
datai 50-Row AI Context Feeder & Schema Sampler.

Extracts token-efficient, representative samples from validated records
to inject into LLM prompts without token overflow or memory spikes.
"""

from typing import Any, Dict, List, Optional
import pandas as pd

from engine.registry import registry
from engine.sanitizer.validator import AUDIT_COLUMN, strip_audit_column
from engine.duckdb.session import duckdb_session


def _infer_simple_type(series: pd.Series) -> str:
    """Classifies a pandas Series into intuitive high-level data types."""
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    elif pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    elif pd.api.types.is_bool_dtype(series):
        return "boolean"
    return "text"


@registry.register(name="sample_dataset_for_ai", description="Extracts 50 clean rows and schema metadata for LLM prompt")
def sample_dataset_for_ai(
    df: pd.DataFrame,
    max_rows: int = 50,
    valid_only: bool = True,
) -> Dict[str, Any]:
    """
    Extracts a bounded sample of up to `max_rows` (default 50) and computes
    type metadata, null percentages, and column definitions.
    Internal audit columns are stripped from the sample.
    """
    total_raw_rows = len(df)
    work_df = df

    if valid_only and AUDIT_COLUMN in df.columns:
        work_df = df[df[AUDIT_COLUMN] == 1]

    total_valid_rows = len(work_df)

    # Strip internal audit column so LLM never sees internal pipeline flags
    clean_export_df = strip_audit_column(work_df)
    sample_slice = clean_export_df.head(max_rows)

    column_types: Dict[str, str] = {}
    null_counts: Dict[str, int] = {}

    for col in clean_export_df.columns:
        column_types[col] = _infer_simple_type(clean_export_df[col])
        null_counts[col] = int(clean_export_df[col].isnull().sum())

    # Convert records to JSON-serializable dicts
    sample_records = sample_slice.replace({float("nan"): None}).to_dict(orient="records")

    return {
        "total_raw_rows": total_raw_rows,
        "total_valid_rows": total_valid_rows,
        "sample_size": len(sample_slice),
        "columns": list(clean_export_df.columns),
        "column_types": column_types,
        "null_counts": null_counts,
        "sample_records": sample_records,
    }


@registry.register(name="format_sample_as_markdown", description="Formats sampled schema and records into LLM-ready markdown")
def format_sample_as_markdown(sample_meta: Dict[str, Any], preview_rows: int = 5) -> str:
    """
    Formats the sample dictionary into a concise, human-and-LLM readable
    markdown block suitable for injection into system or user prompts.
    """
    lines: List[str] = [
        "### Dataset Schema & Sample Overview",
        f"- **Clean Valid Records:** {sample_meta.get('total_valid_rows', 0):,} rows "
        f"(from {sample_meta.get('total_raw_rows', 0):,} total ingested rows)",
        "- **Columns & Detected Types:**",
    ]

    col_types = sample_meta.get("column_types", {})
    for col, dtype in col_types.items():
        lines.append(f"  - `{col}` ({dtype})")

    records = sample_meta.get("sample_records", [])[:preview_rows]
    cols = sample_meta.get("columns", [])

    if records and cols:
        lines.append(f"\n- **Sample Data Preview (First {len(records)} rows):**")
        header_row = "| " + " | ".join(cols) + " |"
        sep_row = "| " + " | ".join(["---"] * len(cols)) + " |"
        lines.append(header_row)
        lines.append(sep_row)

        for rec in records:
            row_vals = [str(rec.get(c, "")) for c in cols]
            lines.append("| " + " | ".join(row_vals) + " |")

    return "\n".join(lines)


@registry.register(name="sample_from_duckdb", description="Queries DuckDB to sample clean rows for AI context")
def sample_from_duckdb(
    table_name: str = "data",
    max_rows: int = 50,
    valid_only: bool = True,
) -> Dict[str, Any]:
    """
    Samples directly from the active in-memory DuckDB session.
    Routes to `clean_<table_name>` if valid_only is True.
    """
    target = f"clean_{table_name}" if (valid_only and duckdb_session.has_table(f"clean_{table_name}")) else table_name
    cur = duckdb_session.conn.cursor()
    try:
        sample_df = cur.execute(f"SELECT * FROM {target} LIMIT {max_rows}").df()
        return sample_dataset_for_ai(sample_df, max_rows=max_rows, valid_only=valid_only)
    finally:
        cur.close()
