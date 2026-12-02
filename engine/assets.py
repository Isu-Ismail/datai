"""
datai Embedded Excel Image Extractor & In-Memory Asset Store.

Extracts anchored images (`ws._images`) from uploaded `.xlsx` workbooks,
stores them under `<table_name>_<CELL>.<ext>`, and injects `[img:<filename>]`
placeholders into the corresponding DataFrame cells without bloating DuckDB.
"""

from dataclasses import dataclass, field
import io
import re
from typing import Any, Dict, List, Optional
import openpyxl
from openpyxl.utils import get_column_letter
import pandas as pd

from engine.sanitizer.validator import AUDIT_COLUMN


@dataclass
class AssetRecord:
    """Single extracted image or binary asset bound to a table cell."""

    filename: str
    table_name: str
    sheet_name: str
    cell: str
    row_1: int
    col_1: int
    ext: str
    media_type: str
    data: bytes

    def to_meta(self) -> Dict[str, Any]:
        return {
            "filename": self.filename,
            "table_name": self.table_name,
            "sheet_name": self.sheet_name,
            "cell": self.cell,
            "row": self.row_1,
            "col": self.col_1,
            "ext": self.ext,
            "media_type": self.media_type,
            "size_bytes": len(self.data),
            "url": f"/api/assets/{self.filename}",
        }


@dataclass
class AssetStore:
    """In-memory session store for extracted Excel images."""

    assets: Dict[str, AssetRecord] = field(default_factory=dict)

    def clear(self) -> None:
        self.assets.clear()

    def delete_for_table(self, table_name: str) -> None:
        to_del = [k for k, v in self.assets.items() if v.table_name == table_name]
        for k in to_del:
            del self.assets[k]

    def rename_table(self, old_name: str, new_name: str) -> None:
        for rec in self.assets.values():
            if rec.table_name == old_name:
                rec.table_name = new_name

    def list_for_table(self, table_name: str) -> List[Dict[str, Any]]:
        items = [v.to_meta() for v in self.assets.values() if v.table_name == table_name]
        items.sort(key=lambda x: (x["row"], x["col"]))
        return items

    def get(self, filename: str) -> Optional[AssetRecord]:
        return self.assets.get(filename)

    def extract_from_excel(
        self,
        file_bytes: bytes,
        table_name: str,
        df: Optional[pd.DataFrame] = None,
        sheet_name: Optional[str] = None,
        header_row_1: int = 1,
    ) -> List[AssetRecord]:
        """
        Extracts embedded `ws._images` from `file_bytes` for `sheet_name` (or active sheet),
        saves them as `<table_name>_<CELL>.<ext>`, and populates `[img:<filename>]` into `df`.
        """
        extracted: List[AssetRecord] = []
        try:
            wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=False)
        except Exception:
            return extracted

        if sheet_name and sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
        else:
            ws = wb.active

        resolved_sheet = ws.title if ws else (sheet_name or "Sheet1")
        raw_images = getattr(ws, "_images", []) or []

        for img in raw_images:
            anchor = getattr(img, "anchor", None)
            from_pt = getattr(anchor, "_from", None)
            if from_pt is None:
                continue

            row_1 = int(getattr(from_pt, "row", 0)) + 1
            col_1 = int(getattr(from_pt, "col", 0)) + 1
            col_letter = get_column_letter(col_1)
            cell_ref = f"{col_letter}{row_1}"

            try:
                raw_bytes = img._data()
            except Exception:
                continue
            if not raw_bytes:
                continue

            raw_fmt = str(getattr(img, "format", "png") or "png").lower().strip()
            ext = "jpg" if raw_fmt == "jpeg" else re.sub(r"[^a-z0-9]", "", raw_fmt) or "png"
            media_type = f"image/{'jpeg' if ext == 'jpg' else ext}"

            base_name = f"{table_name}_{cell_ref}.{ext}"
            filename = base_name
            suffix = 2
            while filename in self.assets:
                filename = f"{table_name}_{cell_ref}_{suffix}.{ext}"
                suffix += 1

            rec = AssetRecord(
                filename=filename,
                table_name=table_name,
                sheet_name=resolved_sheet,
                cell=cell_ref,
                row_1=row_1,
                col_1=col_1,
                ext=ext,
                media_type=media_type,
                data=raw_bytes,
            )
            self.assets[filename] = rec
            extracted.append(rec)

            # Inject or upgrade placeholder in DataFrame:
            # 1) Prefer replacing temporary `[img:C5.png]` placed by sheet_inspector (works for any header offset)
            # 2) Fallback to positional `(row_1, col_1)` if no temporary tag was found
            if df is not None and not df.empty:
                temp_tag = f"[img:{cell_ref}.{ext}]"
                placeholder = f"[img:{filename}]"
                replaced = False
                for col_name in df.columns:
                    if col_name == AUDIT_COLUMN:
                        continue
                    series = df[col_name]
                    if series.dtype == object or pd.api.types.is_string_dtype(series):
                        mask = series.astype(str).str.contains(re.escape(temp_tag), na=False)
                        if mask.any():
                            df[col_name] = series.astype(object)
                            df.loc[mask, col_name] = series[mask].astype(str).str.replace(temp_tag, placeholder, regex=False)
                            replaced = True
                            break
                if not replaced:
                    data_cols = [c for c in df.columns if c != AUDIT_COLUMN]
                    df_row_idx = row_1 - header_row_1 - 1
                    df_col_idx = col_1 - 1
                    if 0 <= df_row_idx < len(df) and 0 <= df_col_idx < len(data_cols):
                        target_col = data_cols[df_col_idx]
                        if df[target_col].dtype != object:
                            df[target_col] = df[target_col].astype(object)
                        existing = df.iloc[df_row_idx][target_col]
                        if pd.isna(existing) or str(existing).strip() == "":
                            df.at[df.index[df_row_idx], target_col] = placeholder
                        else:
                            df.at[df.index[df_row_idx], target_col] = f"{existing} {placeholder}"

        return extracted
