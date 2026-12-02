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
    money_scale = float(getattr(mask_config_or_vault, "money_scale", 1.0) or 1.0)
    money_cols = (
        mask_config_or_vault.get_money_columns()
        if hasattr(mask_config_or_vault, "get_money_columns")
        else set()
    )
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

    def _is_money_col_expr(node: Any) -> bool:
        if isinstance(node, exp.Column):
            return node.name.lower() in money_cols
        return False

    def _unscale_literal(lit_node: exp.Expression) -> exp.Expression:
        nonlocal replacements
        if isinstance(lit_node, exp.Literal) and not lit_node.is_string:
            try:
                val = round(float(lit_node.this) / money_scale, 6)
                replacements += 1
                return exp.Literal.number(val)
            except (TypeError, ValueError):
                return lit_node
        return lit_node

    if money_scale != 1.0 and money_cols:
        for cmp_node in expression.find_all(exp.GT, exp.GTE, exp.LT, exp.LTE, exp.EQ, exp.NEQ):
            if _is_money_col_expr(cmp_node.left) and isinstance(cmp_node.right, exp.Literal) and not cmp_node.right.is_string:
                cmp_node.set("expression", _unscale_literal(cmp_node.right))
            elif _is_money_col_expr(cmp_node.right) and isinstance(cmp_node.left, exp.Literal) and not cmp_node.left.is_string:
                cmp_node.set("this", _unscale_literal(cmp_node.left))
        for btw in expression.find_all(exp.Between):
            if _is_money_col_expr(btw.this):
                if btw.args.get("low") is not None:
                    btw.set("low", _unscale_literal(btw.args["low"]))
                if btw.args.get("high") is not None:
                    btw.set("high", _unscale_literal(btw.args["high"]))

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
