"""
datai Privacy Airlock SQL Rehydrator.

Uses `sqlglot` AST transformation to safely swap masked literals back to
real values without touching table/column identifiers or SQL keywords.
"""

from engine.rehydrator.ast_rewriter import RehydrateResult, rehydrate_sql

__all__ = ["RehydrateResult", "rehydrate_sql"]
