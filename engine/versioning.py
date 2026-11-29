"""
datai Git-Style In-Memory Table Versioning & Deterministic Cleaning Engine.

Stores a single immutable base snapshot (`v0` / raw_df) per table plus an ordered
list of lightweight commit operations (`c1`, `c2`, ...). Allows non-destructive
checkout of any historical or newer commit without duplicating full spreadsheets
in RAM or clearing other loaded tables.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import duckdb
import pandas as pd

from engine.sanitizer.header import sanitize_column_names
from engine.sanitizer.validator import AUDIT_COLUMN, clean_and_flag_dataframe, strip_audit_column


VALID_DEDUP_STRATEGIES = ("exact", "most_complete", "coalesce_merge", "quarantine_conflicts")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _completeness_series(df: pd.DataFrame) -> pd.Series:
    """Scores each row by count of non-null, non-empty cells (excluding audit column)."""
    cols = [c for c in df.columns if c != AUDIT_COLUMN]
    if not cols:
        return pd.Series(0, index=df.index)
    sub = df[cols]
    non_empty = sub.notna() & (sub.astype(str).apply(lambda s: s.str.strip() != ""))
    return non_empty.sum(axis=1)


def _merge_semicolon_or_first(series: pd.Series) -> Any:
    """For coalesce_merge: unions semicolon-delimited lists, else returns first non-null."""
    non_null = [v for v in series.tolist() if v is not None and not pd.isna(v) and str(v).strip() != ""]
    if not non_null:
        return None
    str_vals = [str(v).strip() for v in non_null]
    if any(";" in s for s in str_vals):
        tokens: List[str] = []
        seen = set()
        for s in str_vals:
            for part in s.split(";"):
                p = part.strip()
                if p and p not in seen:
                    seen.add(p)
                    tokens.append(p)
        return ";".join(sorted(tokens))
    return non_null[0]


def _apply_deduplicate(
    df: pd.DataFrame,
    required_columns: List[str],
    key_columns: List[str],
    strategy: str,
) -> pd.DataFrame:
    if strategy not in VALID_DEDUP_STRATEGIES:
        raise ValueError(f"Invalid deduplication strategy '{strategy}'. Expected one of {VALID_DEDUP_STRATEGIES}.")

    clean_df = strip_audit_column(df) if AUDIT_COLUMN in df.columns else df.copy()

    if strategy == "exact" or not key_columns:
        deduped = clean_df.drop_duplicates().reset_index(drop=True)
        return clean_and_flag_dataframe(deduped, required_columns=required_columns)

    missing_keys = [k for k in key_columns if k not in clean_df.columns]
    if missing_keys:
        raise ValueError(f"Key columns not found in table: {missing_keys}")

    # Normalize key nulls to empty string for deterministic grouping without dropping null-option rows
    work = clean_df.copy()
    key_cols_norm: List[str] = []
    for k in key_columns:
        nk = f"__key_{k}"
        work[nk] = work[k].fillna("").astype(str).str.strip()
        key_cols_norm.append(nk)

    work["__score"] = _completeness_series(clean_df)
    work["__orig_idx"] = range(len(work))

    if strategy == "most_complete":
        # Sort by key + highest completeness + earliest row
        sorted_df = work.sort_values(
            by=key_cols_norm + ["__score", "__orig_idx"],
            ascending=[True] * len(key_cols_norm) + [False, True],
        )
        kept = sorted_df.drop_duplicates(subset=key_cols_norm, keep="first")
        kept = kept.sort_values("__orig_idx").drop(columns=key_cols_norm + ["__score", "__orig_idx"]).reset_index(drop=True)
        return clean_and_flag_dataframe(kept, required_columns=required_columns)

    if strategy == "coalesce_merge":
        sorted_df = work.sort_values(
            by=key_cols_norm + ["__score", "__orig_idx"],
            ascending=[True] * len(key_cols_norm) + [False, True],
        )
        value_cols = [c for c in clean_df.columns if c not in key_columns]
        agg_rows: List[Dict[str, Any]] = []
        for _, grp in sorted_df.groupby(key_cols_norm, sort=False):
            row_dict: Dict[str, Any] = {}
            for k in key_columns:
                row_dict[k] = grp[k].iloc[0]
            for vc in value_cols:
                row_dict[vc] = _merge_semicolon_or_first(grp[vc])
            agg_rows.append(row_dict)
        merged = pd.DataFrame(agg_rows, columns=clean_df.columns)
        return clean_and_flag_dataframe(merged, required_columns=required_columns)

    # strategy == "quarantine_conflicts"
    sorted_df = work.sort_values(
        by=key_cols_norm + ["__score", "__orig_idx"],
        ascending=[True] * len(key_cols_norm) + [False, True],
    )
    dup_mask_sorted = sorted_df.duplicated(subset=key_cols_norm, keep="first")
    dup_orig_indices = set(sorted_df.loc[dup_mask_sorted, "__orig_idx"].tolist())

    flagged = clean_and_flag_dataframe(clean_df, required_columns=required_columns)
    if dup_orig_indices:
        flagged.loc[list(dup_orig_indices), AUDIT_COLUMN] = 0
    return flagged


def _apply_repairs(
    df: pd.DataFrame,
    required_columns: List[str],
    repairs: Dict[str, Dict[str, Any]],
) -> pd.DataFrame:
    work = strip_audit_column(df) if AUDIT_COLUMN in df.columns else df.copy()
    for idx_str, changes in repairs.items():
        row_idx = int(idx_str)
        if row_idx < 0 or row_idx >= len(work):
            continue
        for col, val in changes.items():
            if col not in work.columns or col == AUDIT_COLUMN:
                continue
            target_val: Any = None if (val is None or str(val).strip() == "") else val
            if target_val is not None and pd.api.types.is_numeric_dtype(work[col].dtype):
                try:
                    target_val = float(target_val) if "." in str(target_val) else int(target_val)
                except (ValueError, TypeError):
                    work[col] = work[col].astype(object)
            work.at[row_idx, col] = target_val
    return clean_and_flag_dataframe(work, required_columns=required_columns)


def _apply_sql_transform(
    df: pd.DataFrame,
    required_columns: List[str],
    table_name: str,
    select_sql: str,
    other_tables: Optional[Dict[str, pd.DataFrame]] = None,
) -> pd.DataFrame:
    sql = select_sql.strip().rstrip(";")
    prohibited = ["drop ", "truncate ", "alter ", "delete ", "update ", "insert "]
    low = sql.lower()
    for tok in prohibited:
        if tok in low:
            raise ValueError(f"Prohibited SQL keyword '{tok.strip()}' in cleaning SELECT query.")

    con = duckdb.connect(":memory:")
    try:
        if other_tables:
            for t_name, t_df in other_tables.items():
                if t_name != table_name:
                    con.register(t_name, t_df)
        con.register(table_name, df)
        con.register("data", df)
        clean_only = df[df[AUDIT_COLUMN] == 1] if AUDIT_COLUMN in df.columns else df
        con.register("clean_data", clean_only)
        res_df = con.execute(sql).df()
    finally:
        con.close()

    if AUDIT_COLUMN in res_df.columns:
        res_df = strip_audit_column(res_df)
    res_df.columns = sanitize_column_names(res_df.columns)
    valid_req = [c for c in required_columns if c in res_df.columns]
    if not valid_req:
        non_null = [c for c in res_df.columns if res_df[c].notna().all()]
        valid_req = non_null if non_null else list(res_df.columns[:2])
    return clean_and_flag_dataframe(res_df, required_columns=valid_req)


def apply_commit_op(
    df: pd.DataFrame,
    required_columns: List[str],
    table_name: str,
    op_type: str,
    op_params: Dict[str, Any],
    other_tables: Optional[Dict[str, pd.DataFrame]] = None,
) -> Tuple[pd.DataFrame, List[str]]:
    """Applies a single deterministic commit operation to (df, required_columns)."""
    if op_type == "deduplicate":
        new_df = _apply_deduplicate(
            df,
            required_columns=required_columns,
            key_columns=list(op_params.get("key_columns") or []),
            strategy=str(op_params.get("strategy") or "most_complete"),
        )
        return new_df, list(required_columns)

    if op_type == "repair_cells":
        new_df = _apply_repairs(
            df,
            required_columns=required_columns,
            repairs=op_params.get("repairs") or {},
        )
        return new_df, list(required_columns)

    if op_type == "update_validation":
        new_req = [c for c in (op_params.get("required_columns") or []) if c in df.columns and c != AUDIT_COLUMN]
        base = strip_audit_column(df) if AUDIT_COLUMN in df.columns else df.copy()
        new_df = clean_and_flag_dataframe(base, required_columns=new_req)
        return new_df, new_req

    if op_type == "sql_transform":
        new_df = _apply_sql_transform(
            df,
            required_columns=required_columns,
            table_name=table_name,
            select_sql=str(op_params.get("sql") or ""),
            other_tables=other_tables,
        )
        new_req = [c for c in required_columns if c in new_df.columns]
        return new_df, new_req

    raise ValueError(f"Unknown commit operation type: '{op_type}'")


def replay_table_to_commit(
    raw_df: pd.DataFrame,
    initial_required_columns: List[str],
    table_name: str,
    commits: List[Dict[str, Any]],
    target_commit_id: str,
    other_tables: Optional[Dict[str, pd.DataFrame]] = None,
) -> Tuple[pd.DataFrame, List[str]]:
    """
    Reconstructs any historical or current commit state starting from immutable `v0` (raw_df)
    without modifying or deleting newer commits in `commits`.
    """
    req_cols = list(initial_required_columns)
    cur_df = clean_and_flag_dataframe(raw_df.copy(), required_columns=req_cols)

    if target_commit_id == "v0":
        return cur_df, req_cols

    found = False
    for c in commits:
        cur_df, req_cols = apply_commit_op(
            cur_df,
            required_columns=req_cols,
            table_name=table_name,
            op_type=c["op_type"],
            op_params=c["op_params"],
            other_tables=other_tables,
        )
        if c["commit_id"] == target_commit_id:
            found = True
            break

    if not found:
        raise ValueError(f"Commit '{target_commit_id}' not found in table '{table_name}' history.")

    return cur_df, req_cols
