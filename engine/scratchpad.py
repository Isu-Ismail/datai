"""
datai Airlock-Safe Scratchpad & Excel/ZIP Report Writer.

Composes structured report blocks (`heading`, `text`, `table_sql`),
rehydrates masked SQL locally via `sqlglot`, executes against DuckDB,
and writes formatted `.xlsx` (same-sheet or separate-sheets) or `.zip`
bundles with extracted image assets and Excel HYPERLINKs.
"""

from dataclasses import dataclass, field
import io
import re
from typing import Any, Callable, Dict, List, Literal, Optional
import zipfile
import openpyxl
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
import pandas as pd

from engine.assets import AssetStore
from engine.rehydrator import rehydrate_sql

BlockType = Literal["heading", "text", "table_sql"]
ExportLayout = Literal["same_sheet", "separate_sheets"]
ImageExportMode = Literal["link", "embed", "placeholder"]

_IMG_TAG_RE = re.compile(r"\[img:([^\]]+)\]")


@dataclass
class ScratchpadBlock:
    id: str
    type: BlockType
    title: str = ""
    content: str = ""  # heading text, narrative text, or DuckDB SELECT SQL
    sheet_name: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "title": self.title,
            "content": self.content,
            "sheet_name": self.sheet_name,
        }


@dataclass
class ScratchpadDocument:
    title: str = "datai Report"
    blocks: List[ScratchpadBlock] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "blocks": [b.to_dict() for b in self.blocks],
        }


def _resolve_block_sql(
    raw_sql: str,
    mask_vault: Any = None,
    airlock_enabled: bool = False,
    rev_aliases: Optional[Dict[str, str]] = None,
) -> tuple[str, Optional[str], List[str]]:
    sql = raw_sql.strip().rstrip(";")
    if not sql:
        return "", None, []
    if airlock_enabled and mask_vault is not None:
        reh = rehydrate_sql(sql, mask_vault, table_aliases=rev_aliases)
        masked_sql = sql if reh.rehydrated_sql != sql else None
        return reh.rehydrated_sql, masked_sql, reh.warnings
    return sql, None, []


def render_scratchpad_preview(
    doc: ScratchpadDocument,
    execute_fn: Callable[[str], pd.DataFrame],
    mask_vault: Any = None,
    airlock_enabled: bool = False,
    rev_aliases: Optional[Dict[str, str]] = None,
    row_limit: int = 100,
) -> Dict[str, Any]:
    """Executes all `table_sql` blocks locally (rehydrating if Airlock is ON) for UI preview."""
    rendered_blocks: List[Dict[str, Any]] = []
    for blk in doc.blocks:
        item = blk.to_dict()
        if blk.type == "table_sql" and blk.content.strip():
            exec_sql, masked_sql, warnings = _resolve_block_sql(
                blk.content, mask_vault, airlock_enabled, rev_aliases
            )
            item["resolved_sql"] = exec_sql
            item["masked_sql"] = masked_sql
            item["warnings"] = warnings
            try:
                res_df = execute_fn(exec_sql)
                slice_df = res_df.head(row_limit)
                rows = []
                for _, r in slice_df.iterrows():
                    row_dict: Dict[str, Any] = {}
                    for col in slice_df.columns:
                        val = r[col]
                        row_dict[col] = None if pd.isna(val) else (val.item() if hasattr(val, "item") else val)
                    rows.append(row_dict)
                item["columns"] = list(slice_df.columns)
                item["rows"] = rows
                item["total_rows"] = len(res_df)
            except Exception as exc:
                item["columns"] = []
                item["rows"] = []
                item["total_rows"] = 0
                item["error"] = str(exc)
        rendered_blocks.append(item)

    return {
        "title": doc.title,
        "blocks": rendered_blocks,
    }


def _safe_sheet_name(name: str, existing: set[str]) -> str:
    clean = re.sub(r"[\\/*?:\[\]]", "_", name.strip()) or "Sheet"
    base = clean[:28]
    candidate = base
    idx = 2
    while candidate in existing:
        candidate = f"{base}_{idx}"[:31]
        idx += 1
    existing.add(candidate)
    return candidate


def embed_images_in_worksheet(ws: Any, asset_store: Optional[AssetStore]) -> int:
    """
    Scans an openpyxl worksheet for `[img:<filename>]` placeholders and embeds
    the matching images from `asset_store` directly into those cells.
    """
    if asset_store is None:
        return 0
    embedded = 0
    for row in ws.iter_rows():
        for cell in row:
            if not isinstance(cell.value, str):
                continue
            m = _IMG_TAG_RE.search(cell.value)
            if not m:
                continue
            rec = asset_store.get(m.group(1))
            if not rec:
                continue
            xl_img = XLImage(io.BytesIO(rec.data))
            xl_img.width = 120
            xl_img.height = 75
            ws.add_image(xl_img, cell.coordinate)
            cell.value = None
            cur_h = ws.row_dimensions[cell.row].height or 0
            if cur_h < 62:
                ws.row_dimensions[cell.row].height = 62
            col_l = get_column_letter(cell.column)
            cur_w = ws.column_dimensions[col_l].width or 0
            if cur_w < 20:
                ws.column_dimensions[col_l].width = 20
            embedded += 1
    return embedded


def _write_df_to_sheet(
    ws: Any,
    df: pd.DataFrame,
    start_row: int,
    collected_assets: set[str],
    image_mode: ImageExportMode,
    asset_store: Optional[AssetStore] = None,
) -> int:
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=10)

    cols = list(df.columns)
    for c_idx, col_name in enumerate(cols, start=1):
        cell = ws.cell(row=start_row, column=c_idx, value=str(col_name))
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")

    cur_row = start_row + 1
    for _, row in df.iterrows():
        for c_idx, col_name in enumerate(cols, start=1):
            val = row[col_name]
            cell = ws.cell(row=cur_row, column=c_idx)
            if pd.isna(val):
                cell.value = None
                continue
            py_val = val.item() if hasattr(val, "item") else val
            str_val = str(py_val)
            m = _IMG_TAG_RE.search(str_val)
            if m:
                fname = m.group(1)
                collected_assets.add(fname)
                if image_mode == "link":
                    cell.value = f'=HYPERLINK("assets/{fname}", "{fname}")'
                    cell.font = Font(color="2563EB", underline="single")
                elif image_mode == "embed" and asset_store and asset_store.get(fname):
                    rec = asset_store.get(fname)
                    if rec is not None:
                        xl_img = XLImage(io.BytesIO(rec.data))
                        xl_img.width = 120
                        xl_img.height = 75
                        ws.add_image(xl_img, cell.coordinate)
                        cell.value = None
                        ws.row_dimensions[cur_row].height = 62
                else:
                    cell.value = str_val
            else:
                cell.value = py_val
        cur_row += 1

    # Auto-fit column widths (bounded)
    for c_idx, col_name in enumerate(cols, start=1):
        max_len = len(str(col_name))
        has_embedded = False
        for r_idx in range(start_row + 1, min(cur_row, start_row + 50)):
            v = ws.cell(row=r_idx, column=c_idx).value
            if v is not None:
                max_len = max(max_len, min(42, len(str(v))))
            elif image_mode == "embed" and (ws.row_dimensions[r_idx].height or 0) >= 62:
                has_embedded = True
        col_l = get_column_letter(c_idx)
        ws.column_dimensions[col_l].width = max(20 if has_embedded else 12, max_len + 3)

    return cur_row


def export_scratchpad_workbook(
    doc: ScratchpadDocument,
    execute_fn: Callable[[str], pd.DataFrame],
    asset_store: Optional[AssetStore] = None,
    layout: ExportLayout = "same_sheet",
    include_assets: bool = True,
    image_mode: Optional[ImageExportMode] = None,
    mask_vault: Any = None,
    airlock_enabled: bool = False,
    rev_aliases: Optional[Dict[str, str]] = None,
) -> tuple[bytes, str, str]:
    """
    Writes the Scratchpad document to `.xlsx` (embedded or placeholder) or `.zip`
    (with `HYPERLINK`s + `assets/` folder when `image_mode == "link"`).
    Returns `(file_bytes, media_type, filename)`.
    """
    resolved_mode: ImageExportMode = image_mode or ("link" if include_assets else "placeholder")
    wb = openpyxl.Workbook()
    existing_sheets: set[str] = set()
    collected_assets: set[str] = set()

    title_font = Font(bold=True, size=15, color="0F172A")
    heading_font = Font(bold=True, size=12, color="1E3A8A")
    text_font = Font(size=10, color="334155")

    if layout == "same_sheet":
        ws = wb.active
        ws.title = _safe_sheet_name("Report", existing_sheets)
        ws.cell(row=1, column=1, value=doc.title or "datai Report").font = title_font
        cur_row = 3

        for blk in doc.blocks:
            if blk.type == "heading":
                ws.cell(row=cur_row, column=1, value=blk.content or blk.title).font = heading_font
                cur_row += 2
            elif blk.type == "text":
                ws.cell(row=cur_row, column=1, value=blk.content).font = text_font
                cur_row += 2
            elif blk.type == "table_sql" and blk.content.strip():
                if blk.title:
                    ws.cell(row=cur_row, column=1, value=blk.title).font = heading_font
                    cur_row += 1
                exec_sql, _, _ = _resolve_block_sql(blk.content, mask_vault, airlock_enabled, rev_aliases)
                df = execute_fn(exec_sql)
                cur_row = _write_df_to_sheet(
                    ws, df, cur_row, collected_assets, image_mode=resolved_mode, asset_store=asset_store
                )
                cur_row += 2
    else:
        summary_ws = wb.active
        summary_ws.title = _safe_sheet_name("Summary", existing_sheets)
        summary_ws.cell(row=1, column=1, value=doc.title or "datai Report").font = title_font
        s_row = 3

        for idx, blk in enumerate(doc.blocks, start=1):
            if blk.type == "heading":
                summary_ws.cell(row=s_row, column=1, value=blk.content or blk.title).font = heading_font
                s_row += 2
            elif blk.type == "text":
                summary_ws.cell(row=s_row, column=1, value=blk.content).font = text_font
                s_row += 2
            elif blk.type == "table_sql" and blk.content.strip():
                tab_label = blk.sheet_name or blk.title or f"Table_{idx}"
                t_ws = wb.create_sheet(title=_safe_sheet_name(tab_label, existing_sheets))
                if blk.title:
                    t_ws.cell(row=1, column=1, value=blk.title).font = heading_font
                    start_r = 3
                else:
                    start_r = 1
                exec_sql, _, _ = _resolve_block_sql(blk.content, mask_vault, airlock_enabled, rev_aliases)
                df = execute_fn(exec_sql)
                _write_df_to_sheet(
                    t_ws, df, start_r, collected_assets, image_mode=resolved_mode, asset_store=asset_store
                )

    xlsx_buf = io.BytesIO()
    wb.save(xlsx_buf)
    xlsx_bytes = xlsx_buf.getvalue()

    matched_assets = (
        [asset_store.get(fname) for fname in sorted(collected_assets) if asset_store and asset_store.get(fname)]
        if resolved_mode == "link"
        else []
    )

    if matched_assets:
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("report.xlsx", xlsx_bytes)
            for rec in matched_assets:
                if rec is not None:
                    zf.writestr(f"assets/{rec.filename}", rec.data)
        zip_buf.seek(0)
        return zip_buf.getvalue(), "application/zip", "datai_scratchpad_bundle.zip"

    return (
        xlsx_bytes,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "datai_scratchpad_report.xlsx",
    )
