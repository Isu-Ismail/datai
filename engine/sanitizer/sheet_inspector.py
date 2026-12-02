"""
datai Exact Sheet Inspector & Messy Matrix Decomposer.

Extracts an Excel-faithful grid (row numbers, A/B/C column letters, merged spans,
bold/fill styling, and sheet tabs) alongside a structural classifier that splits
stacked statements, carries forward sub-section headers, flags subtotals, and
unpivots wide time-series matrices into tidy DuckDB-ready tables.
"""

import csv
import io
import re
from typing import Any, Dict, List, Optional, Tuple
import openpyxl
import pandas as pd

from engine.sanitizer.header import sanitize_column_names


SUBTOTAL_KEYWORDS = (
    "total",
    "gross profit",
    "operating income",
    "net income",
    "ebitda",
    "ebit",
    "income before",
    "subtotal",
    "profit before",
    "cash flow from",
    "net cash",
)

UNIT_KEYWORDS = ("million", "billion", "thousand", "usd", "eur", "inr", "gbp", "currency", "in ")


def _col_letter(idx: int) -> str:
    """Convert 0-based column index to Excel column letter (0 -> A, 26 -> AA)."""
    res = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(65 + rem) + res
    return res


def _is_period_label(val: Any) -> bool:
    """Returns True if a cell looks like a fiscal/time period header (e.g. FY '09, 2024, Q1, Jan-24)."""
    if val is None:
        return False
    s = str(val).strip()
    if not s or len(s) > 24:
        return False
    patterns = [
        r"^(?:FY|CY|H[12]|Q[1-4])[\s'\-_]*\d{2,4}$",
        r"^\d{4}[\s\-_]*(?:Q[1-4]|H[12])$",
        r"^(?:19|20)\d{2}$",
        r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[\s'\-_]*(?:\d{2,4})?$",
        r"^\d{4}-\d{2}(?:-\d{2})?$",
        r"^Q[1-4]$",
    ]
    for pat in patterns:
        if re.match(pat, s, re.IGNORECASE):
            return True
    return False


def _extract_fiscal_year(period_str: str) -> Optional[int]:
    """Extracts a 4-digit year integer from a period label when possible."""
    s = period_str.strip()
    m4 = re.search(r"(19\d{2}|20\d{2})", s)
    if m4:
        return int(m4.group(1))
    m2 = re.search(r"['\-_\s](\d{2})$", s) or re.match(r"^(?:FY|CY)(\d{2})$", s, re.IGNORECASE)
    if m2:
        yr = int(m2.group(1))
        return 2000 + yr if yr <= 50 else 1900 + yr
    return None


def _parse_numeric(val: Any) -> Optional[float]:
    """Parses numbers including commas, currency symbols, and accounting negatives like (1,263)."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        if pd.isna(val):
            return None
        return float(val)
    s = str(val).strip()
    if not s or s in ("-", "--", "N/A", "n/a", "NA", "null", "NULL"):
        return None
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()
    s = re.sub(r"[$€£₹,\s]", "", s)
    try:
        num = float(s)
        return -num if neg else num
    except ValueError:
        return None


def _extract_raw_rows(
    file_bytes: bytes,
    filename: str,
    sheet_name: Optional[str] = None,
) -> Tuple[List[str], str, List[List[Dict[str, Any]]], int]:
    """
    Reads an Excel or CSV file into a uniform 2D list of cell dictionaries,
    preserving bold formatting, merged spans, and blank rows.
    Returns (sheet_names, active_sheet, rows_2d, max_cols).
    """
    lower_name = filename.lower()
    if lower_name.endswith(".csv"):
        text = None
        for enc in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                text = file_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = file_bytes.decode("utf-8", errors="replace")

        reader = csv.reader(io.StringIO(text))
        raw_list = list(reader)
        max_cols = max((len(r) for r in raw_list), default=0)
        rows_2d: List[List[Dict[str, Any]]] = []
        for r in raw_list:
            row_cells = []
            for c_idx in range(max_cols):
                raw_v = r[c_idx].strip() if c_idx < len(r) else ""
                val: Any = raw_v if raw_v != "" else None
                row_cells.append({
                    "value": val,
                    "is_bold": False,
                    "bg_color": None,
                    "col_span": 1,
                    "row_span": 1,
                    "is_merged_child": False,
                })
            rows_2d.append(row_cells)
        return ["Sheet1"], "Sheet1", rows_2d, max_cols

    # Excel (.xlsx / .xlsm)
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    sheets = list(wb.sheetnames)
    active_sheet = sheet_name if sheet_name and sheet_name in sheets else sheets[0]
    ws = wb[active_sheet]

    max_rows = ws.max_row or 0
    max_cols = ws.max_column or 0

    # Map anchored embedded images so image-only columns are never dropped as empty
    image_anchors: Dict[Tuple[int, int], str] = {}
    for img in getattr(ws, "_images", []) or []:
        anchor = getattr(img, "anchor", None)
        from_pt = getattr(anchor, "_from", None)
        if from_pt is None:
            continue
        r_1 = int(getattr(from_pt, "row", 0)) + 1
        c_1 = int(getattr(from_pt, "col", 0)) + 1
        raw_fmt = str(getattr(img, "format", "png") or "png").lower().strip()
        ext = "jpg" if raw_fmt == "jpeg" else re.sub(r"[^a-z0-9]", "", raw_fmt) or "png"
        cell_ref = f"{_col_letter(c_1 - 1)}{r_1}"
        if (r_1, c_1) not in image_anchors:
            image_anchors[(r_1, c_1)] = f"[img:{cell_ref}.{ext}]"
        max_rows = max(max_rows, r_1)
        max_cols = max(max_cols, c_1)

    # Map merged cell ranges
    merged_top_left: Dict[Tuple[int, int], Tuple[int, int]] = {}
    merged_children: set[Tuple[int, int]] = set()
    for m_range in ws.merged_cells.ranges:
        r1, c1, r2, c2 = m_range.min_row, m_range.min_col, m_range.max_row, m_range.max_col
        merged_top_left[(r1, c1)] = (r2 - r1 + 1, c2 - c1 + 1)
        for rr in range(r1, r2 + 1):
            for cc in range(c1, c2 + 1):
                if (rr, cc) != (r1, c1):
                    merged_children.add((rr, cc))

    rows_2d = []
    for r_idx in range(1, max_rows + 1):
        row_cells = []
        for c_idx in range(1, max_cols + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            val = cell.value
            if isinstance(val, str):
                val = val.strip() if val.strip() != "" else None
            elif hasattr(val, "isoformat"):
                val = val.isoformat()[:10]

            if (r_idx, c_idx) in image_anchors:
                img_tag = image_anchors[(r_idx, c_idx)]
                val = img_tag if val is None else f"{val} {img_tag}"

            is_bold = bool(cell.font and cell.font.bold)
            bg_color = None
            if cell.fill and cell.fill.fill_type == "solid" and cell.fill.start_color:
                rgb = str(cell.fill.start_color.rgb or "")
                if len(rgb) == 8 and rgb not in ("00000000", "FFFFFFFF"):
                    bg_color = f"#{rgb[2:]}"
                elif len(rgb) == 6 and rgb != "FFFFFF":
                    bg_color = f"#{rgb}"

            r_span, c_span = merged_top_left.get((r_idx, c_idx), (1, 1))
            row_cells.append({
                "value": val,
                "is_bold": is_bold,
                "bg_color": bg_color,
                "col_span": c_span,
                "row_span": r_span,
                "is_merged_child": (r_idx, c_idx) in merged_children,
            })
        rows_2d.append(row_cells)

    return sheets, active_sheet, rows_2d, max_cols


def _is_valid_matrix_header_row(row: List[Dict[str, Any]], period_cols: List[int]) -> bool:
    """
    Validates that a candidate header row is genuinely a period header and not a
    numeric data row whose amounts happen to fall in 1900..2099 (e.g. $2,005M).
    """
    if len(period_cols) < 3:
        return False

    vals = [row[c]["value"] for c in period_cols]
    has_string_period = any(isinstance(v, str) and not re.match(r"^\d{4}$", v.strip()) for v in vals)
    if has_string_period:
        return True

    # All period cells are 4-digit year-like numbers: require every numeric cell in the
    # row to be a valid year (1980..2035) AND strictly monotonic without duplicates.
    all_nums = [_parse_numeric(c["value"]) for c in row if _parse_numeric(c["value"]) is not None]
    if len(all_nums) != len(vals):
        return False
    int_years = []
    for v in all_nums:
        if not float(v).is_integer() or not (1980 <= int(v) <= 2035):
            return False
        int_years.append(int(v))
    if len(set(int_years)) != len(int_years):
        return False
    return int_years == sorted(int_years) or int_years == sorted(int_years, reverse=True)


def _detect_matrix_headers(rows_2d: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """
    Finds all matrix/statement header rows (rows with >= 3 period labels) and
    returns block definitions for stacked statements.
    """
    header_indices: List[Tuple[int, List[int]]] = []
    for r_idx, row in enumerate(rows_2d):
        period_cols = [c_idx for c_idx, cell in enumerate(row) if _is_period_label(cell["value"])]
        if _is_valid_matrix_header_row(row, period_cols):
            header_indices.append((r_idx, period_cols))

    if not header_indices:
        return []

    blocks: List[Dict[str, Any]] = []
    for b_idx, (h_row, period_cols) in enumerate(header_indices):
        end_row = header_indices[b_idx + 1][0] - 1 if b_idx + 1 < len(header_indices) else len(rows_2d) - 1

        # Look 1-2 rows above header_row for a section title (e.g., 'Profit & Loss statement', 'Balance Sheet')
        title = f"Statement {b_idx + 1}"
        title_row_idx: Optional[int] = None
        for lookback in (1, 2):
            cand_idx = h_row - lookback
            if cand_idx >= 0:
                non_empty = [
                    str(c["value"]).strip()
                    for c in rows_2d[cand_idx]
                    if c["value"] is not None and str(c["value"]).strip() != ""
                ]
                if len(non_empty) == 1 and len(non_empty[0]) <= 80:
                    # Avoid grabbing 'Data provided by...' banner if there's another row closer
                    if not non_empty[0].lower().startswith("data provided"):
                        title = non_empty[0]
                        title_row_idx = cand_idx
                        break

        # Trim end_row if the next block's title_row_idx sits inside our range
        if b_idx + 1 < len(header_indices):
            next_h = header_indices[b_idx + 1][0]
            for lookback in (1, 2):
                cand_idx = next_h - lookback
                if cand_idx > h_row:
                    non_empty = [c["value"] for c in rows_2d[cand_idx] if c["value"] is not None]
                    if len(non_empty) == 1:
                        end_row = min(end_row, cand_idx - 1)
                        break

        # Determine the primary label column (left of period_cols[0])
        first_p_col = period_cols[0]
        label_col = 0
        if first_p_col > 0:
            col_counts = {c: 0 for c in range(first_p_col)}
            for rr in range(h_row + 1, min(end_row + 1, h_row + 25)):
                for c in range(first_p_col):
                    if rows_2d[rr][c]["value"] is not None:
                        col_counts[c] += 1
            label_col = max(col_counts, key=lambda c: col_counts[c])

        # Extract unit hint from header row's label column (e.g. 'in million USD')
        unit_hint = ""
        if first_p_col > 0:
            for c in range(first_p_col):
                v = rows_2d[h_row][c]["value"]
                if v is not None and any(uk in str(v).lower() for uk in UNIT_KEYWORDS):
                    unit_hint = str(v).strip()
                    break

        blocks.append({
            "title": title,
            "title_row": title_row_idx,
            "header_row": h_row,
            "end_row": end_row,
            "label_col": label_col,
            "period_cols": period_cols,
            "unit": unit_hint,
        })

    return blocks


def _is_subtotal_row(label: str, row_cells: List[Dict[str, Any]], label_col: int) -> bool:
    if row_cells[label_col]["is_bold"]:
        return True
    low = label.lower()
    return any(kw in low for kw in SUBTOTAL_KEYWORDS)


def inspect_and_decompose_sheet(
    file_bytes: bytes,
    filename: str,
    sheet_name: Optional[str] = None,
    preview_max_rows: int = 100,
    preview_max_cols: int = 26,
) -> Dict[str, Any]:
    """
    Inspects an uploaded workbook/CSV, builds an Excel-faithful preview grid with
    per-row semantic roles, and decomposes stacked/matrix sheets into clean DataFrames.
    """
    sheets, active_sheet, rows_2d, max_cols = _extract_raw_rows(file_bytes, filename, sheet_name)
    row_roles: Dict[int, str] = {}

    matrix_blocks = _detect_matrix_headers(rows_2d)
    cleaned_tables: List[Dict[str, Any]] = []
    dataframes: Dict[str, pd.DataFrame] = {}

    if matrix_blocks:
        is_messy_or_matrix = True
        used_names: Dict[str, int] = {}

        # Tag top banner rows before first block
        first_boundary = matrix_blocks[0]["title_row"] if matrix_blocks[0]["title_row"] is not None else matrix_blocks[0]["header_row"]
        for r_idx in range(0, first_boundary):
            has_any = any(c["value"] is not None for c in rows_2d[r_idx])
            row_roles[r_idx] = "METADATA" if has_any else "BLANK"

        for b_idx, blk in enumerate(matrix_blocks):
            raw_title = blk["title"]
            base_name = sanitize_column_names([raw_title])[0]
            if base_name in used_names:
                used_names[base_name] += 1
                table_name = f"{base_name}_{used_names[base_name]}"
            else:
                used_names[base_name] = 0
                table_name = base_name

            if blk["title_row"] is not None:
                row_roles[blk["title_row"]] = f"SECTION_TITLE ({table_name})"
            row_roles[blk["header_row"]] = "HEADER"

            label_col = blk["label_col"]
            period_cols = blk["period_cols"]
            period_labels = {c: str(rows_2d[blk["header_row"]][c]["value"]).strip() for c in period_cols}

            current_section = "General"
            records: List[Dict[str, Any]] = []

            for r_idx in range(blk["header_row"] + 1, blk["end_row"] + 1):
                row = rows_2d[r_idx]
                if all(c["value"] is None for c in row):
                    row_roles[r_idx] = "BLANK"
                    continue

                raw_label = row[label_col]["value"]
                label = str(raw_label).strip() if raw_label is not None else ""

                # Check numeric values across period columns
                parsed_vals = {c: _parse_numeric(row[c]["value"]) for c in period_cols}
                has_numbers = any(v is not None for v in parsed_vals.values())

                if label and not has_numbers:
                    current_section = label
                    row_roles[r_idx] = "SUBHEADER"
                    continue

                if not label and not has_numbers:
                    row_roles[r_idx] = "BLANK"
                    continue

                is_sub = _is_subtotal_row(label, row, label_col)
                row_roles[r_idx] = "SUBTOTAL" if is_sub else "DATA"

                for c_idx in period_cols:
                    amt = parsed_vals[c_idx]
                    if amt is None:
                        continue
                    p_str = period_labels[c_idx]
                    fy = _extract_fiscal_year(p_str)
                    records.append({
                        "statement": raw_title,
                        "section": current_section,
                        "line_item": label or f"Row {r_idx + 1}",
                        "period": p_str,
                        "fiscal_year": fy if fy is not None else p_str,
                        "amount": amt,
                        "unit": blk["unit"] or "units",
                        "is_subtotal": is_sub,
                    })

            df_clean = pd.DataFrame(records)
            if not df_clean.empty:
                dataframes[table_name] = df_clean
                cleaned_tables.append({
                    "table_name": table_name,
                    "title": raw_title,
                    "row_count": len(df_clean),
                    "columns": list(df_clean.columns),
                    "unit": blk["unit"] or "units",
                    "preview": df_clean.head(30).astype(object).where(pd.notna(df_clean.head(30)), None).to_dict(orient="records"),
                })
    else:
        # Standard tabular sheet — check if there are banner rows above the header
        best_header = 0
        best_score = -1.0
        for r_idx, row in enumerate(rows_2d[:15]):
            non_null = sum(1 for c in row if c["value"] is not None)
            if non_null == 0:
                continue
            str_cells = sum(1 for c in row if c["value"] is not None and any(ch.isalpha() for ch in str(c["value"])))
            unique_vals = len({str(c["value"]).strip().lower() for c in row if c["value"] is not None})
            score = (str_cells * 2.0) + (unique_vals * 1.5)
            if non_null == 1:
                score -= 10.0
            if score > best_score:
                best_score = score
                best_header = r_idx

        is_messy_or_matrix = best_header > 0
        for r_idx in range(len(rows_2d)):
            has_any = any(c["value"] is not None for c in rows_2d[r_idx])
            if not has_any:
                row_roles[r_idx] = "BLANK"
            elif r_idx < best_header:
                row_roles[r_idx] = "METADATA"
            elif r_idx == best_header:
                row_roles[r_idx] = "HEADER"
            else:
                row_roles[r_idx] = "DATA"

        if len(rows_2d) > best_header:
            raw_headers = [c["value"] for c in rows_2d[best_header]]
            clean_cols = sanitize_column_names(raw_headers)
            data_rows = []
            for r in rows_2d[best_header + 1:]:
                vals = [c["value"] for c in r]
                if any(v is not None for v in vals):
                    data_rows.append(vals)
            df_std = pd.DataFrame(data_rows, columns=clean_cols)
            # Drop trailing all-null columns
            df_std = df_std.dropna(axis=1, how="all")
            raw_tbl_base = active_sheet if active_sheet and active_sheet != "CSV" else filename.rsplit(".", 1)[0]
            base_name = sanitize_column_names([raw_tbl_base])[0] or "table1"
            dataframes[base_name] = df_std
            cleaned_tables.append({
                "table_name": base_name,
                "title": active_sheet if active_sheet and active_sheet != "CSV" else filename,
                "row_count": len(df_std),
                "columns": list(df_std.columns),
                "unit": "",
                "preview": df_std.head(30).astype(object).where(pd.notna(df_std.head(30)), None).to_dict(orient="records"),
            })

    # Build Excel-faithful preview grid
    p_cols = min(max_cols, preview_max_cols)
    p_rows = min(len(rows_2d), preview_max_rows)
    col_letters = [_col_letter(i) for i in range(p_cols)]

    exact_rows = []
    for r_idx in range(p_rows):
        cells = []
        for c_idx in range(p_cols):
            cell = rows_2d[r_idx][c_idx]
            cells.append({
                "col": col_letters[c_idx],
                "value": cell["value"],
                "is_bold": cell["is_bold"],
                "bg_color": cell["bg_color"],
                "col_span": cell["col_span"],
                "row_span": cell["row_span"],
                "is_merged_child": cell["is_merged_child"],
            })
        exact_rows.append({
            "row_number": r_idx + 1,
            "role": row_roles.get(r_idx, "DATA"),
            "cells": cells,
        })

    return {
        "filename": filename,
        "sheets": sheets,
        "active_sheet": active_sheet,
        "is_messy_or_matrix": is_messy_or_matrix,
        "total_rows": len(rows_2d),
        "total_cols": max_cols,
        "exact_grid": {
            "col_letters": col_letters,
            "rows": exact_rows,
        },
        "cleaned_tables": cleaned_tables,
        "_dataframes": dataframes,
    }
