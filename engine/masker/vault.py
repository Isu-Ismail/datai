"""
Global Privacy Airlock MaskVault.

Maintains deterministic, cross-table-consistent forward & reverse mappings
keyed by semantic domain, plus zero-copy DuckDB masked view generation.
"""

from dataclasses import dataclass, field
import hashlib
import hmac
import math
import re
import secrets
from typing import Any, Dict, List, Optional
import duckdb
import pandas as pd

from engine.masker.profiler import ColumnMaskRule, MaskStrategy, profile_dataframe
from engine.sanitizer.validator import AUDIT_COLUMN

_ALPHA_UPPER = "ABCDEFGHJKLMNPQRSTUVWXYZ"
_ALPHA_LOWER = "abcdefghjkmnpqrstuvwxyz"


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _safe_sql_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", name)


@dataclass
class MaskVault:
    """
    In-memory Privacy Airlock vault shared across all tables in a session.
    """

    session_secret: bytes = field(default_factory=lambda: secrets.token_bytes(32))
    domain_forward: Dict[str, Dict[str, str]] = field(default_factory=dict)
    domain_reverse: Dict[str, Dict[str, str]] = field(default_factory=dict)
    domain_counters: Dict[str, int] = field(default_factory=dict)
    date_shifts: Dict[str, int] = field(default_factory=dict)
    table_rules: Dict[str, Dict[str, ColumnMaskRule]] = field(default_factory=dict)
    money_scale: float = 1.0

    def set_money_scale(self, scale: float) -> float:
        if not math.isfinite(scale) or scale <= 0:
            raise ValueError("Money scale factor k must be a finite positive number (> 0).")
        self.money_scale = float(scale)
        return self.money_scale

    def get_money_columns(self) -> set[str]:
        cols: set[str] = set()
        for t_rules in self.table_rules.values():
            for col, rule in t_rules.items():
                if rule.strategy == "money":
                    cols.add(col.lower())
        return cols

    def _hmac_bytes(self, domain: str, value: str) -> bytes:
        msg = f"{domain}:{value}".encode("utf-8", errors="replace")
        return hmac.new(self.session_secret, msg, hashlib.sha256).digest()

    def get_date_shift_days(self, domain: str = "date_shift") -> int:
        if domain not in self.date_shifts:
            digest = self._hmac_bytes(domain, "__shift__")
            # Non-zero shift in [-180, +180] excluding 0
            raw = int.from_bytes(digest[:2], "big") % 360 - 180
            self.date_shifts[domain] = raw if raw != 0 else 47
        return self.date_shifts[domain]

    def _format_masked_token(self, raw_val: str, strategy: MaskStrategy, domain: str) -> str:
        digest = self._hmac_bytes(domain, raw_val)
        rev_map = self.domain_reverse.setdefault(domain, {})

        if strategy == "email":
            hex_part = digest[:4].hex()
            candidate = f"user_{hex_part}@masked.local"
            nonce = 0
            while candidate in rev_map and rev_map[candidate] != raw_val:
                nonce += 1
                candidate = f"user_{hex_part}_{nonce}@masked.local"
            return candidate

        if strategy == "phone":
            digits = [str(b % 10) for b in digest]
            out: List[str] = []
            idx = 0
            for ch in raw_val:
                if ch.isdigit():
                    out.append(digits[idx % len(digits)])
                    idx += 1
                else:
                    out.append(ch)
            return "".join(out) if idx > 0 else f"+1-555-{''.join(digits[:3])}-{''.join(digits[3:7])}"

        if strategy == "pattern_id":
            out = []
            for i, ch in enumerate(raw_val):
                b = digest[i % len(digest)]
                if ch.isdigit():
                    out.append(str(b % 10))
                elif ch.isupper():
                    out.append(_ALPHA_UPPER[b % len(_ALPHA_UPPER)])
                elif ch.islower():
                    out.append(_ALPHA_LOWER[b % len(_ALPHA_LOWER)])
                else:
                    out.append(ch)
            candidate = "".join(out)
            if candidate == raw_val or (candidate in rev_map and rev_map[candidate] != raw_val):
                suffix = digest[:2].hex().upper()
                candidate = f"ID-{suffix}"
            return candidate

        # Default: "entity"
        prefix = _safe_sql_name(domain).split("_")[0].capitalize() or "Entity"
        if len(prefix) > 12:
            prefix = prefix[:12]
        counter = self.domain_counters.get(domain, 0) + 1
        while True:
            candidate = f"{prefix}_{counter:03d}"
            if candidate not in rev_map or rev_map[candidate] == raw_val:
                self.domain_counters[domain] = counter
                return candidate
            counter += 1

    def mask_value(self, raw_val: Any, strategy: MaskStrategy, domain: str) -> Any:
        if raw_val is None or pd.isna(raw_val) or strategy == "none":
            return raw_val

        if strategy == "money":
            try:
                return round(float(raw_val) * self.money_scale, 6)
            except (TypeError, ValueError):
                return raw_val

        if strategy == "date_shift":
            shift = self.get_date_shift_days(domain)
            try:
                parsed = pd.to_datetime(raw_val)
                shifted = parsed + pd.Timedelta(days=shift)
                raw_iso = parsed.strftime("%Y-%m-%d")
                masked_iso = shifted.strftime("%Y-%m-%d")
                self.domain_forward.setdefault(domain, {})[raw_iso] = masked_iso
                self.domain_reverse.setdefault(domain, {})[masked_iso] = raw_iso
                return masked_iso if isinstance(raw_val, str) else shifted
            except Exception:
                return raw_val

        key = str(raw_val).strip()
        if key == "":
            return key

        norm_key = key.lower() if strategy in ("entity", "pattern_id") else key
        fwd = self.domain_forward.setdefault(domain, {})
        if norm_key in fwd:
            return fwd[norm_key]

        masked = self._format_masked_token(key, strategy, domain)
        fwd[norm_key] = masked
        self.domain_reverse.setdefault(domain, {})[masked] = key
        return masked

    def profile_table(self, table_name: str, df: pd.DataFrame, force: bool = False) -> Dict[str, ColumnMaskRule]:
        if force or table_name not in self.table_rules:
            self.table_rules[table_name] = profile_dataframe(df)
        return self.table_rules[table_name]

    def update_column_rule(
        self,
        table_name: str,
        column: str,
        strategy: MaskStrategy,
        domain: Optional[str] = None,
    ) -> ColumnMaskRule:
        rules = self.table_rules.setdefault(table_name, {})
        existing = rules.get(column)
        resolved_domain = domain or (existing.domain if existing else column.lower())
        detected_type = existing.detected_type if existing else "text"
        sample_before = existing.sample_before if existing else ""
        updated = ColumnMaskRule(
            column=column,
            strategy=strategy,
            domain=resolved_domain,
            detected_type=detected_type,
            sample_before=sample_before,
        )
        rules[column] = updated
        return updated

    def link_columns_to_shared_domain(self, relationships: List[Dict[str, Any]]) -> None:
        """
        Ensures every verified cross-table relationship `(from_table.from_col <-> to_table.to_col)`
        shares the exact same masking domain in `table_rules`.
        """
        for idx, rel in enumerate(relationships):
            t1 = str(rel.get("from_table", ""))
            c1 = str(rel.get("from_col", ""))
            t2 = str(rel.get("to_table", ""))
            c2 = str(rel.get("to_col", ""))
            if t1 not in self.table_rules or t2 not in self.table_rules:
                continue
            r1 = self.table_rules[t1].get(c1)
            r2 = self.table_rules[t2].get(c2)
            if not r1 or not r2:
                continue
            shared_domain = r1.domain if r1.strategy != "none" else (r2.domain if r2.strategy != "none" else f"link_{idx}")
            r1.domain = shared_domain
            r2.domain = shared_domain

    def ensure_mappings_for_dataframe(self, table_name: str, df: pd.DataFrame) -> Dict[str, ColumnMaskRule]:
        """
        Populates forward/reverse maps using only unique values per masked column.
        Avoids copying unmasked columns.
        """
        rules = self.profile_table(table_name, df)
        for col, rule in rules.items():
            if col not in df.columns or rule.strategy in ("none", "money"):
                continue
            uniques = pd.unique(df[col].dropna())
            for val in uniques:
                self.mask_value(val, rule.strategy, rule.domain)
        return rules

    def mask_dataframe(self, table_name: str, df: pd.DataFrame) -> pd.DataFrame:
        """
        Returns a masked copy of `df` (intended for bounded samples like 50-row feeder or export).
        """
        rules = self.ensure_mappings_for_dataframe(table_name, df)
        masked_df = df.copy()
        for col, rule in rules.items():
            if col not in masked_df.columns or rule.strategy == "none":
                continue
            if rule.strategy == "money":
                num_col = pd.to_numeric(masked_df[col], errors="coerce")
                masked_df[col] = (num_col * self.money_scale).round(6)
            elif rule.strategy == "date_shift":
                shift = self.get_date_shift_days(rule.domain)
                parsed = pd.to_datetime(masked_df[col], errors="coerce")
                shifted = parsed + pd.Timedelta(days=shift)
                if pd.api.types.is_string_dtype(df[col]) or df[col].dtype == object:
                    masked_df[col] = shifted.dt.strftime("%Y-%m-%d").where(parsed.notna(), masked_df[col])
                else:
                    masked_df[col] = shifted
            else:
                fwd = self.domain_forward.get(rule.domain, {})
                non_null_mask = masked_df[col].notna()
                as_str = masked_df.loc[non_null_mask, col].astype(str).str.strip()
                if rule.strategy in ("entity", "pattern_id"):
                    as_str = as_str.str.lower()
                mapped_series = pd.Series(masked_df[col].astype(object), index=masked_df.index)
                mapped_series.loc[non_null_mask] = as_str.map(lambda v: fwd.get(v, v))
                masked_df[col] = mapped_series
        return masked_df

    def sync_duckdb_masked_view(
        self,
        conn: duckdb.DuckDBPyConnection,
        table_name: str,
        df: pd.DataFrame,
        view_prefix: str = "__airlock_",
    ) -> str:
        """
        Registers compact domain lookup tables in DuckDB and creates a zero-copy
        SQL VIEW `<view_prefix><table_name>` over the real DuckDB table.
        """
        rules = self.ensure_mappings_for_dataframe(table_name, df)
        view_name = f"{view_prefix}{table_name}"
        select_exprs: List[str] = []
        joins: List[str] = []

        # Track which domains need lookup tables in DuckDB
        used_domains: Dict[str, str] = {}
        for idx, col in enumerate(df.columns):
            q_col = _quote_ident(col)
            if col == AUDIT_COLUMN:
                select_exprs.append(f"t.{q_col}")
                continue
            rule = rules.get(col)
            if not rule or rule.strategy == "none":
                select_exprs.append(f"t.{q_col}")
                continue

            if rule.strategy == "money":
                select_exprs.append(
                    f"ROUND(TRY_CAST(t.{q_col} AS DOUBLE) * {self.money_scale}, 6) AS {q_col}"
                )
                continue

            if rule.strategy == "date_shift":
                shift = self.get_date_shift_days(rule.domain)
                select_exprs.append(
                    f"CAST(TRY_CAST(t.{q_col} AS DATE) + INTERVAL '{shift}' DAY AS VARCHAR) AS {q_col}"
                )
                continue

            map_table = f"__airlock_map_{_safe_sql_name(rule.domain)}"
            used_domains[rule.domain] = map_table
            alias = f"m_{idx}"
            join_expr = (
                f"LOWER(TRIM(CAST(t.{q_col} AS VARCHAR)))"
                if rule.strategy in ("entity", "pattern_id")
                else f"TRIM(CAST(t.{q_col} AS VARCHAR))"
            )
            joins.append(
                f"LEFT JOIN {_quote_ident(map_table)} AS {alias} "
                f"ON {join_expr} = {alias}.real_val"
            )
            select_exprs.append(f"COALESCE({alias}.masked_val, CAST(t.{q_col} AS VARCHAR)) AS {q_col}")

        for domain, map_table in used_domains.items():
            fwd = self.domain_forward.get(domain, {})
            map_df = pd.DataFrame(
                list(fwd.items()),
                columns=["real_val", "masked_val"],
            )
            tmp_name = f"_tmp_{map_table}"
            conn.register(tmp_name, map_df)
            conn.execute(f"CREATE OR REPLACE TABLE {_quote_ident(map_table)} AS SELECT * FROM {tmp_name}")
            conn.unregister(tmp_name)

        join_sql = "\n".join(joins)
        view_sql = (
            f"CREATE OR REPLACE VIEW {_quote_ident(view_name)} AS\n"
            f"SELECT {', '.join(select_exprs)}\n"
            f"FROM {_quote_ident(table_name)} AS t\n"
            f"{join_sql}"
        )
        conn.execute(view_sql)
        return view_name

    def get_flat_reverse_lookup(self) -> Dict[str, str]:
        """Flattens all domain reverse maps into `{masked_val: real_val}`."""
        flat: Dict[str, str] = {}
        for rev_map in self.domain_reverse.values():
            flat.update(rev_map)
        return flat

    def export_mask_config(self) -> Dict[str, Any]:
        """Builds a portable `mask.config.json` payload."""
        return {
            "version": "1.0",
            "money_scale": self.money_scale,
            "date_shifts": dict(self.date_shifts),
            "tables": {
                tbl: {col: rule.to_dict() for col, rule in cols.items()}
                for tbl, cols in self.table_rules.items()
            },
            "domains": {
                domain: {"reverse_map": dict(rev_map)}
                for domain, rev_map in self.domain_reverse.items()
            },
        }
