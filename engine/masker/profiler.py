"""
Fast, bounded-sample column profiler for Privacy Airlock Mode.

Inspects only the first `sample_rows` (default 200) of a DataFrame so even
100,000-row x 1,000-column datasets profile in milliseconds.
"""

from dataclasses import asdict, dataclass
import re
from typing import Dict, Literal
import pandas as pd

from engine.sanitizer.validator import AUDIT_COLUMN

MaskStrategy = Literal[
    "none",
    "entity",
    "pattern_id",
    "email",
    "phone",
    "date_shift",
    "money",
]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\+?\d[\d\s().-]{6,}\d$")
_PATTERN_ID_RE = re.compile(r"^[A-Za-z]{1,6}[-_]\d{2,10}$|^\d{4,12}$")

_PII_NAME_HINTS = (
    "name",
    "company",
    "vendor",
    "supplier",
    "customer",
    "client",
    "org",
    "organization",
    "partner",
    "account",
    "owner",
    "person",
    "employee",
    "staff",
    "manager",
    "city",
    "address",
    "country",
    "region",
    "department",
    "dept",
    "bu",
    "business_unit",
    "unit",
)

_ID_NAME_HINTS = (
    "id",
    "sku",
    "code",
    "article",
    "product",
    "item",
    "ref",
    "serial",
    "invoice",
    "order",
    "ticket",
    "ssn",
    "tax",
)

_MONEY_NAME_HINTS = (
    "cost",
    "price",
    "fee",
    "usd",
    "eur",
    "gbp",
    "inr",
    "lkr",
    "currency",
    "amount",
    "total",
    "revenue",
    "sales",
    "profit",
    "margin",
    "budget",
    "salary",
    "wage",
    "rate",
    "freight",
    "handling",
    "discount",
    "tax",
    "subtotal",
    "spend",
    "payment",
    "quote",
)


@dataclass
class ColumnMaskRule:
    """Masking configuration for a single column in a table."""

    column: str
    strategy: MaskStrategy
    domain: str
    detected_type: str
    sample_before: str = ""

    def to_dict(self) -> Dict[str, str]:
        return asdict(self)


def infer_shared_domain(col_name: str, strategy: MaskStrategy) -> str:
    """
    Infers a cross-table semantic domain so identical IDs/entities across
    multiple tables (e.g. `system_1.product_id` and `system_2.product_id`)
    receive identical masked tokens.
    """
    norm = re.sub(r"[^a-z0-9]+", "_", col_name.lower()).strip("_")
    if strategy == "email":
        return "email"
    if strategy == "phone":
        return "phone"
    if strategy == "date_shift":
        return "date_shift"
    if any(tok in norm for tok in ("product", "article", "sku", "item")):
        return "product_id"
    if any(tok in norm for tok in ("business_unit", "bu_code", "bu")):
        return "business_unit"
    if any(tok in norm for tok in ("institution", "instituition", "madrasa", "school", "college", "campus")):
        return "institution"
    if any(tok in norm for tok in ("district", "village", "city", "region", "state", "country")):
        return "location"
    if any(tok in norm for tok in ("company", "vendor", "supplier", "customer", "client", "org")):
        return "organization"
    if any(tok in norm for tok in ("employee", "owner", "manager", "person", "user")):
        return "person"
    return norm or "general"


def profile_dataframe(
    df: pd.DataFrame,
    sample_rows: int = 200,
) -> Dict[str, ColumnMaskRule]:
    """
    Profiles columns using only `df.head(sample_rows)` for O(columns) speed.
    Numeric metrics default to `strategy="none"` to preserve aggregation accuracy.
    """
    head_df = df.head(sample_rows)
    rules: Dict[str, ColumnMaskRule] = {}

    for col in df.columns:
        if col == AUDIT_COLUMN:
            continue

        series = head_df[col]
        non_null = series.dropna()
        sample_val = str(non_null.iloc[0]) if len(non_null) > 0 else ""

        if pd.api.types.is_bool_dtype(series):
            rules[col] = ColumnMaskRule(col, "none", "boolean", "boolean", sample_val)
            continue

        if pd.api.types.is_datetime64_any_dtype(series):
            rules[col] = ColumnMaskRule(col, "date_shift", "date_shift", "datetime", sample_val)
            continue

        if pd.api.types.is_numeric_dtype(series):
            # Numeric IDs (e.g. customer_id, product_id) vs money columns vs unmasked metrics
            norm = col.lower()
            if any(h in norm for h in ("_id", "id_", "sku", "ssn", "zip", "postal")) or norm == "id":
                domain = infer_shared_domain(col, "pattern_id")
                rules[col] = ColumnMaskRule(col, "pattern_id", domain, "numeric_id", sample_val)
            elif any(h in norm for h in _MONEY_NAME_HINTS):
                rules[col] = ColumnMaskRule(col, "money", "money", "money", sample_val)
            else:
                rules[col] = ColumnMaskRule(col, "none", "numeric", "numeric", sample_val)
            continue

        # Object / string column: inspect up to 25 non-null values
        str_vals = [str(v).strip() for v in non_null.iloc[:25] if str(v).strip() != ""]
        norm = col.lower()

        if str_vals and sum(1 for v in str_vals if v.startswith("[img:")) >= max(1, len(str_vals) // 2):
            rules[col] = ColumnMaskRule(col, "entity", "media", "media", sample_val)
        elif "email" in norm or (str_vals and sum(1 for v in str_vals if _EMAIL_RE.match(v)) >= max(1, len(str_vals) // 2)):
            rules[col] = ColumnMaskRule(col, "email", "email", "email", sample_val)
        elif "phone" in norm or "mobile" in norm or (
            str_vals and sum(1 for v in str_vals if _PHONE_RE.match(v)) >= max(1, len(str_vals) // 2)
        ):
            rules[col] = ColumnMaskRule(col, "phone", "phone", "phone", sample_val)
        elif "date" in norm or "timestamp" in norm:
            rules[col] = ColumnMaskRule(col, "date_shift", "date_shift", "datetime", sample_val)
        elif any(h in norm for h in _ID_NAME_HINTS) or (
            str_vals and sum(1 for v in str_vals if _PATTERN_ID_RE.match(v)) >= max(1, len(str_vals) // 2)
        ):
            domain = infer_shared_domain(col, "pattern_id")
            rules[col] = ColumnMaskRule(col, "pattern_id", domain, "pattern_id", sample_val)
        elif any(h in norm for h in _PII_NAME_HINTS):
            domain = infer_shared_domain(col, "entity")
            rules[col] = ColumnMaskRule(col, "entity", domain, "entity", sample_val)
        else:
            # Default: mask free-text / categorical strings as entities so no PII leaks
            domain = infer_shared_domain(col, "entity")
            rules[col] = ColumnMaskRule(col, "entity", domain, "text", sample_val)

    return rules
