"""
Chat file & image attachment extractor (`engine/agent/attachments.py`).
Supports images (PNG/JPG/WEBP), Excel (.xlsx/.xls), CSV, Word (.docx), PDF, and text files.
"""

import base64
import io
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict

import pandas as pd

from engine.profiles import get_data_root, get_profiles_root

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def _extract_docx_text(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs = []
    for p in root.iter():
        if p.tag.endswith("}p"):
            texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
            if texts:
                paragraphs.append("".join(texts))
    return "\n".join(paragraphs)[:12000]


def _extract_pdf_text(raw: bytes) -> str:
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(io.BytesIO(raw))
            pages = [(p.extract_text() or "") for p in reader.pages[:20]]
            text = "\n".join(pages).strip()
            if text:
                return text[:12000]
        except Exception:
            pass
    try:
        import fitz  # type: ignore
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\n".join(page.get_text() for page in doc[:20]).strip()
        if text:
            return text[:12000]
    except Exception:
        pass
    return "[PDF uploaded — install `pypdf` on the server for full text extraction, or ask about its filename/metadata.]"


def process_chat_attachment(filename: str, raw: bytes, profile_id: str) -> Dict[str, Any]:
    """Saves attachment into profile's `agent_tmp/attachments/` and extracts text/image payload."""
    safe_name = Path(filename or "attachment").name
    ext = Path(safe_name).suffix.lower()

    if profile_id and profile_id != "memory":
        att_dir = get_profiles_root() / profile_id / "agent_tmp" / "attachments"
    else:
        att_dir = get_data_root() / "agent_tmp" / "attachments"
    att_dir.mkdir(parents=True, exist_ok=True)
    saved_path = att_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
    saved_path.write_bytes(raw)

    if ext in IMAGE_EXTS:
        mime = MIME_MAP.get(ext, "image/png")
        b64 = base64.b64encode(raw).decode("ascii")
        return {
            "id": saved_path.name,
            "filename": safe_name,
            "kind": "image",
            "mime_type": mime,
            "base64_data": b64,
            "size_bytes": len(raw),
            "saved_path": str(saved_path),
            "extracted_text": "",
        }

    extracted = ""
    try:
        if ext == ".csv":
            df = pd.read_csv(io.BytesIO(raw)).head(50)
            extracted = f"CSV ({len(df)} preview rows, columns={list(df.columns)}):\n{df.to_csv(index=False)[:8000]}"
        elif ext in (".xlsx", ".xls"):
            xl = pd.ExcelFile(io.BytesIO(raw))
            parts = []
            for s in xl.sheet_names[:5]:
                df = xl.parse(s).head(40)
                parts.append(f"Sheet `{s}` (columns={list(df.columns)}):\n{df.to_csv(index=False)[:3000]}")
            extracted = "\n\n".join(parts)
        elif ext == ".docx":
            extracted = _extract_docx_text(raw)
        elif ext == ".pdf":
            extracted = _extract_pdf_text(raw)
        else:
            extracted = raw.decode("utf-8", errors="replace")[:12000]
    except Exception as exc:
        extracted = f"[Could not parse {safe_name}: {exc}]"

    return {
        "id": saved_path.name,
        "filename": safe_name,
        "kind": "document",
        "mime_type": "text/plain",
        "base64_data": "",
        "size_bytes": len(raw),
        "saved_path": str(saved_path),
        "extracted_text": extracted,
    }
