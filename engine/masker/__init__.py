"""
datai Privacy Airlock Masking Engine.

Provides fast, bounded-sample column profiling, cross-table consistent
deterministic masking (`MaskVault`), and zero-copy DuckDB masked view SQL generation.
"""

from engine.masker.profiler import ColumnMaskRule, MaskStrategy, profile_dataframe
from engine.masker.vault import MaskVault

__all__ = [
    "ColumnMaskRule",
    "MaskStrategy",
    "MaskVault",
    "profile_dataframe",
]
