"""
AST-based DuckDB SQL Rehydrator using `sqlglot`.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import sqlglot
from sqlglot import exp


@dataclass
class RehydrateResult:
    """Result of AST SQL rehydration."""

    rehydrated_sql: str
    replacements_count: int = 0
    warnings: List[str] = field(default_factory=list)


def build_reverse_lookup(mask_config_or_vault: Any) -> Dict[str, str]:
    """
    Accepts either a `MaskVault` instance or a `mask.config.json` dict
    and returns a flat `{masked_value: real_value}` lookup.
    """
    if hasattr(mask_config_or_vault, "get_flat_reverse_lookup"):
        return mask_config_or_vault.get_flat_reverse_lookup()

    if isinstance(mask_config_or_vault, dict):
        flat: Dict[str, str] = {}
        for dom_meta in mask_config_or_vault.get("domains", {}).values():
            flat.update(dom_meta.get("reverse_map", {}))
        for tbl_meta in mask_config_or_vault.get("tables", {}).values():
            for col_meta in tbl_meta.get("columns", {}).values():
                flat.update(col_meta.get("reverse_map", {}))
        return flat

    return {}


def rehydrate_sql(
    ai_sql: str,
    mask_config_or_vault: Any,
    table_aliases: Optional[Dict[str, str]] = None,
) -> RehydrateResult:
    """
    Parses DuckDB SQL into an AST and swaps masked string literals back to
    real values—without modifying column names, table names, or SQL keywords.

    If `table_aliases` is provided (e.g. `{"__airlock_sales": "sales"}`),
    table references are also rewritten back to the real table names.
    """
    if not ai_sql or not ai_sql.strip():
        return RehydrateResult(rehydrated_sql=ai_sql, replacements_count=0)

    reverse_lookup = build_reverse_lookup(mask_config_or_vault)
    expression = sqlglot.parse_one(ai_sql, read="duckdb")

    replacements = 0
    warnings: List[str] = []

    # Warn if LIKE / ILIKE is used on a pattern literal (partial substring cannot match masked token)
    for like_node in expression.find_all(exp.Like, exp.ILike):
        pat = like_node.expression
        if isinstance(pat, exp.Literal) and pat.is_string and ("%" in pat.this or "_" in pat.this):
            warnings.append(
                f"LIKE/ILIKE pattern '{pat.this}' may not match masked tokens reliably; prefer exact '=' or 'IN'."
            )

    def _transform(node: exp.Expression) -> exp.Expression:
        nonlocal replacements
        if isinstance(node, exp.Literal) and node.is_string:
            real_val = reverse_lookup.get(node.this)
            if real_val is not None:
                replacements += 1
                return exp.Literal.string(real_val)
        elif table_aliases and isinstance(node, exp.Table):
            real_table = table_aliases.get(node.name)
            if real_table:
                return exp.Table(
                    this=exp.to_identifier(real_table),
                    db=node.args.get("db"),
                    catalog=node.args.get("catalog"),
                    alias=node.args.get("alias"),
                )
        return node

    rehydrated_ast = expression.transform(_transform)
    return RehydrateResult(
        rehydrated_sql=rehydrated_ast.sql(dialect="duckdb"),
        replacements_count=replacements,
        warnings=warnings,
    )
