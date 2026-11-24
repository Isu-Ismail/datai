"""
datai Sanitizer Package.
Provides automated header detection, chunked streaming, data normalization, and quality flagging.
"""

from engine.sanitizer.header import (
    sanitize_column_names,
    detect_header_row,
    inspect_and_cache_structure,
)
from engine.sanitizer.chunker import (
    stream_file_chunks,
    read_first_chunk,
)
from engine.sanitizer.validator import (
    AUDIT_COLUMN,
    clean_and_flag_dataframe,
    get_clean_records,
    get_quarantine_records,
    strip_audit_column,
)

__all__ = [
    "sanitize_column_names",
    "detect_header_row",
    "inspect_and_cache_structure",
    "stream_file_chunks",
    "read_first_chunk",
    "AUDIT_COLUMN",
    "clean_and_flag_dataframe",
    "get_clean_records",
    "get_quarantine_records",
    "strip_audit_column",
]
