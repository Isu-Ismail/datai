"""
datai Large File Chunking & Memory-Efficient Streaming Engine.

Streams massive spreadsheets in bounded chunks (default 10,000 rows)
ensuring low RAM consumption while attaching sanitized headers to all chunks.
"""

from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Tuple, Union
import pandas as pd

from engine.registry import registry
from engine.sanitizer.header import inspect_and_cache_structure


@registry.register(name="stream_file_chunks", description="Streams dataset in memory-efficient bounded chunks")
def stream_file_chunks(
    file_path: Union[str, Path],
    chunk_size: int = 10000,
    header_row: Optional[int] = None,
) -> Iterator[pd.DataFrame]:
    """
    Yields standardized chunks of a spreadsheet.
    Discovers true headers in Chunk 0 and guarantees all subsequent chunks
    inherit the exact same sanitized column names.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    # Inspect schema and discover header offset
    structure = inspect_and_cache_structure(path, header_row=header_row)
    resolved_header_row = structure["header_row"]
    clean_columns = structure["columns"]

    if path.suffix.lower() == ".csv":
        # Stream CSV in bounded chunks directly from disk
        csv_iterator = pd.read_csv(
            path,
            skiprows=resolved_header_row,
            names=clean_columns,
            header=0,
            chunksize=chunk_size,
        )
        for chunk in csv_iterator:
            yield chunk

    else:
        # Excel chunked streaming (slices loaded data into bounded chunks to protect downstream memory)
        excel_df = pd.read_excel(path, header=resolved_header_row)
        excel_df.columns = clean_columns

        total_rows = len(excel_df)
        if total_rows == 0:
            yield excel_df
            return

        for start_idx in range(0, total_rows, chunk_size):
            yield excel_df.iloc[start_idx : start_idx + chunk_size].copy()


@registry.register(name="read_first_chunk", description="Reads Chunk 0 and schema metadata for preview/AI sampling")
def read_first_chunk(
    file_path: Union[str, Path],
    chunk_size: int = 10000,
    header_row: Optional[int] = None,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Reads Chunk 0 and returns both the DataFrame and the cached structure metadata.
    Uses bounded nrows reading to close file descriptors immediately and preserve RAM.
    """
    path = Path(file_path)
    structure = inspect_and_cache_structure(path, header_row=header_row)
    resolved_header_row = structure["header_row"]
    clean_columns = structure["columns"]

    if path.suffix.lower() == ".csv":
        first_chunk = pd.read_csv(
            path,
            skiprows=resolved_header_row,
            names=clean_columns,
            header=0,
            nrows=chunk_size,
        )
    else:
        excel_df = pd.read_excel(path, header=resolved_header_row, nrows=chunk_size)
        excel_df.columns = clean_columns
        first_chunk = excel_df

    return first_chunk, structure
