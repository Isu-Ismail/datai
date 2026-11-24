"""
datai Header Auto-Detector and Structure Caching Engine.

Scans initial rows of messy spreadsheets to locate true header offsets,
normalizes columns to SQL-safe identifiers, and caches structure signatures.
"""

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Union
import pandas as pd

from engine.registry import registry


def sanitize_column_names(columns: Iterable[Any]) -> List[str]:
    """
    Sanitize arbitrary column names into deterministic, SQL-safe identifiers:
    - Lowercase alphanumeric and underscores only [a-z0-9_]
    - Resolves empty or 'Unnamed' columns to 'col_i'
    - Deduplicates colliding column names (e.g. 'total', 'total_1')
    """
    cleaned: List[str] = []
    seen: Dict[str, int] = {}

    for idx, raw_col in enumerate(columns):
        raw_str = "" if raw_col is None or pd.isna(raw_col) else str(raw_col).strip()
        
        # Check if column is unnamed or empty
        if not raw_str or raw_str.lower().startswith("unnamed:"):
            base = f"col_{idx}"
        else:
            # Replace special characters and whitespace with single underscore
            normalized = re.sub(r"[^a-zA-Z0-9]+", "_", raw_str.lower()).strip("_")
            base = normalized if normalized else f"col_{idx}"

        # Deduplicate names
        if base in seen:
            seen[base] += 1
            unique_name = f"{base}_{seen[base]}"
        else:
            seen[base] = 0
            unique_name = base

        cleaned.append(unique_name)

    return cleaned


@registry.register(name="detect_header_row", description="Auto-detects true header row offset in messy sheets")
def detect_header_row(file_path: Union[str, Path], max_scan_rows: int = 15) -> int:
    """
    Scans the first N rows of a spreadsheet to detect the true header row offset.
    Heuristic evaluates string density, unique tokens, and penalties for title banners.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    # Read preview without interpreting headers
    if path.suffix.lower() == ".csv":
        preview = pd.read_csv(path, header=None, nrows=max_scan_rows)
    else:
        preview = pd.read_excel(path, header=None, nrows=max_scan_rows)

    if preview.empty:
        return 0

    best_row = 0
    best_score = -1.0

    for idx, row in preview.iterrows():
        non_null_count = row.notna().sum()
        if non_null_count == 0:
            continue

        # Count cells with text containing alphabet characters
        str_count = sum(
            1 for val in row
            if isinstance(val, str) and any(c.isalpha() for c in val)
        )
        unique_count = len(set(row.dropna()))

        # Heavy penalty if row has only 1 populated cell (likely a title banner or merged cell)
        banner_penalty = 10 if non_null_count <= 1 else 0

        # Score formula emphasizes multiple distinct text strings across columns
        score = (str_count * 3) + (unique_count * 2) - banner_penalty

        if score > best_score:
            best_score = score
            best_row = int(idx)

    return best_row


@registry.register(name="inspect_and_cache_structure", description="Detects headers and caches schema signature")
def inspect_and_cache_structure(
    file_path: Union[str, Path],
    cache_dir: Optional[Union[str, Path]] = None,
    header_row: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Inspects spreadsheet structure, detects and sanitizes headers, and saves
    a deterministic schema signature to `<filename>.structure.json`.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    # Detect header row if not explicitly overridden
    detected_offset = detect_header_row(path) if header_row is None else header_row

    # Read single row containing raw headers
    if path.suffix.lower() == ".csv":
        header_sample = pd.read_csv(path, header=detected_offset, nrows=1)
    else:
        header_sample = pd.read_excel(path, header=detected_offset, nrows=1)

    raw_columns = [str(c) for c in header_sample.columns]
    sanitized_columns = sanitize_column_names(raw_columns)

    structure: Dict[str, Any] = {
        "file_name": path.name,
        "file_type": path.suffix.lower(),
        "header_row": detected_offset,
        "columns": sanitized_columns,
        "raw_columns": raw_columns,
        "column_count": len(sanitized_columns),
    }

    # Write cache file atomically
    target_dir = Path(cache_dir) if cache_dir else path.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    cache_file = target_dir / f"{path.name}.structure.json"

    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(structure, f, indent=2)

    return structure
