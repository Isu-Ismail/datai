"""
datai Quality Flagging & Rogue Data Sanitization Engine.

Inserts the enterprise Data Quality flag `__is_valid_audit` at index 0
(1 = clean, 0 = quarantined) and sanitizes rogue values without crashing.
"""

from typing import List, Optional
import pandas as pd

from engine.registry import registry

AUDIT_COLUMN: str = "__is_valid_audit"


def _clean_currency_strings(series: pd.Series) -> pd.Series:
    """Helper to strip '$', '€', '£', commas, and whitespace from string series."""
    if pd.api.types.is_string_dtype(series) or pd.api.types.is_object_dtype(series):
        sample = series.dropna().astype(str).head(20)
        has_symbols = any(any(sym in val for sym in ("$", "€", "£", ",")) for val in sample)
        if has_symbols:
            # Handle accounting negative format: (100) -> -100
            cleaned = series.astype(str).str.replace(r"\((.*?)\)", r"-\1", regex=True)
            # Remove symbols, commas, and whitespace
            cleaned = cleaned.str.replace(r"[\$,€£\s]", "", regex=True)
            return cleaned
    return series


@registry.register(name="clean_and_flag_dataframe", description="Normalizes types and tags rows with __is_valid_audit flag")
def clean_and_flag_dataframe(
    df: pd.DataFrame,
    drop_empty_rows: bool = True,
    required_columns: Optional[List[str]] = None,
    numeric_columns: Optional[List[str]] = None,
) -> pd.DataFrame:
    """
    Sanitizes values, coerces rogue strings to NaN, and inserts `__is_valid_audit`
    at column index 0 (1 = clean, 0 = quarantined).

    - drop_empty_rows: If True, completely empty rows are removed first.
    - required_columns: Columns that must not contain nulls for a row to be marked 1.
    - numeric_columns: Columns explicitly coerced via pd.to_numeric(errors='coerce').
    """
    clean_df = df.copy()

    # If audit column already exists, remove it first to ensure idempotent re-flagging
    if AUDIT_COLUMN in clean_df.columns:
        clean_df = clean_df.drop(columns=[AUDIT_COLUMN])

    # 1. Drop 100% empty rows
    if drop_empty_rows:
        clean_df = clean_df.dropna(how="all").reset_index(drop=True)

    if clean_df.empty:
        clean_df.insert(0, AUDIT_COLUMN, pd.Series(dtype="int64"))
        return clean_df

    # 2. Normalize currency strings and coerce specified or inferred numeric columns
    cols_to_coerce = set(numeric_columns or [])

    # If not explicitly provided, detect columns with currency signs or numeric patterns
    if not numeric_columns:
        for col in clean_df.columns:
            if pd.api.types.is_string_dtype(clean_df[col]) or pd.api.types.is_object_dtype(clean_df[col]):
                cleaned_series = _clean_currency_strings(clean_df[col])
                # Check if cleaning enables numeric conversion
                coerced = pd.to_numeric(cleaned_series, errors="coerce")
                if coerced.notna().sum() > 0 and (coerced.notna().sum() / max(1, len(clean_df))) >= 0.5:
                    clean_df[col] = coerced
            elif pd.api.types.is_numeric_dtype(clean_df[col]):
                cols_to_coerce.add(col)

    for col in cols_to_coerce:
        if col in clean_df.columns:
            cleaned_s = _clean_currency_strings(clean_df[col])
            clean_df[col] = pd.to_numeric(cleaned_s, errors="coerce")

    # 3. Determine row validity
    # If required_columns is specified, only check nulls in those columns; otherwise check all columns
    check_cols = [c for c in (required_columns or clean_df.columns) if c in clean_df.columns]
    
    if check_cols:
        is_valid_mask = ~clean_df[check_cols].isnull().any(axis=1)
    else:
        is_valid_mask = pd.Series([True] * len(clean_df), index=clean_df.index)

    # 4. Insert __is_valid_audit at column index 0 as integer (1 or 0)
    clean_df.insert(0, AUDIT_COLUMN, is_valid_mask.astype(int))

    return clean_df


@registry.register(name="get_clean_records", description="Filters DataFrame for validated clean records only (flag = 1)")
def get_clean_records(df: pd.DataFrame) -> pd.DataFrame:
    """Returns only clean records (where __is_valid_audit == 1)."""
    if AUDIT_COLUMN not in df.columns:
        return df
    return df[df[AUDIT_COLUMN] == 1].copy()


@registry.register(name="get_quarantine_records", description="Filters DataFrame for quarantined records only (flag = 0)")
def get_quarantine_records(df: pd.DataFrame) -> pd.DataFrame:
    """Returns only quarantined records (where __is_valid_audit == 0)."""
    if AUDIT_COLUMN not in df.columns:
        return df.iloc[0:0].copy()
    return df[df[AUDIT_COLUMN] == 0].copy()


@registry.register(name="strip_audit_column", description="Drops __is_valid_audit for clean export")
def strip_audit_column(df: pd.DataFrame) -> pd.DataFrame:
    """Drops the internal audit column for clean CSV/Excel exports."""
    if AUDIT_COLUMN in df.columns:
        return df.drop(columns=[AUDIT_COLUMN]).copy()
    return df.copy()
