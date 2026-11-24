"""
datai Context Feeder Package.
Provides sampling and prompt-formatting utilities for LLM context generation.
"""

from engine.feeder.sampler import (
    sample_dataset_for_ai,
    format_sample_as_markdown,
    sample_from_duckdb,
)

__all__ = [
    "sample_dataset_for_ai",
    "format_sample_as_markdown",
    "sample_from_duckdb",
]
