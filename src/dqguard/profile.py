"""Profile a table and draft a starter suite.

Writing the first suite for an existing table is the slowest part of adopting
data-quality gates. ``draft_suite`` looks at a known-good sample and proposes
checks that the sample already satisfies:

* ``not_null`` for columns with no nulls
* ``unique`` for fully distinct columns (likely keys)
* ``in_set`` for low-cardinality text columns (status codes, sites, flags)
* ``regex`` for text columns whose values all share one shape (``B-\\d{5}``)
* ``range`` for numeric columns, using the observed min/max (as a warning)
* ``freshness`` for timestamp columns (as a warning, limit is configurable)

The output is a draft: it encodes what the sample looks like, not what the
business rules are, so it is meant to be reviewed and edited before use.
"""

from __future__ import annotations

import re
from typing import Any

import pandas as pd
import yaml

MAX_SET_SIZE = 20
MAX_SET_RATIO = 0.5
SAFE_LITERALS = set("-_:/@,# ")  # literal outside a character class; left unescaped for readability


def value_shape(value: str) -> str:
    """Generalise a string into a regex shape, e.g. ``"B-24001"`` -> ``[A-Z]-\\d{5}``."""
    tokens: list[tuple[str, int]] = []
    for ch in value:
        if ch.isdigit() and ch.isascii():
            tok = r"\d"
        elif ch.isascii() and ch.isupper():
            tok = "[A-Z]"
        elif ch.isascii() and ch.islower():
            tok = "[a-z]"
        else:
            tok = ch if ch in SAFE_LITERALS else re.escape(ch)
        if tokens and tokens[-1][0] == tok:
            tokens[-1] = (tok, tokens[-1][1] + 1)
        else:
            tokens.append((tok, 1))
    return "".join(tok if n == 1 else f"{tok}{{{n}}}" for tok, n in tokens)


def _plain(value: Any) -> Any:
    """Convert numpy scalars to plain Python so the YAML stays readable."""
    return value.item() if hasattr(value, "item") else value


def _is_timestamp(series: pd.Series) -> bool:
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    if not (pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series)):
        return False
    sample = series.dropna().astype(str).head(50)
    if sample.empty or not sample.str.contains(r"\d{4}-\d{2}-\d{2}").all():
        return False
    return bool(pd.to_datetime(sample, utc=True, errors="coerce", format="mixed").notna().all())


def _column_checks(df: pd.DataFrame, column: str, freshness_hours: float) -> list[dict[str, Any]]:
    s = df[column]
    present = s.dropna()
    checks: list[dict[str, Any]] = []
    if present.empty:
        return checks  # nothing to learn from an all-null column

    if s.notna().all():
        checks.append({"rule": "not_null", "column": column})
    if _is_timestamp(s):
        checks.append({"rule": "freshness", "column": column, "max_age_hours": freshness_hours, "severity": "warn"})
        return checks
    # Distinct timestamps or measurements are a coincidence of the sample, not a key.
    if present.is_unique and len(present) > 1 and not pd.api.types.is_float_dtype(s):
        checks.append({"rule": "unique", "column": column})
    if pd.api.types.is_bool_dtype(s):
        return checks
    if pd.api.types.is_numeric_dtype(s):
        lo, hi = _plain(present.min()), _plain(present.max())
        checks.append({"rule": "range", "column": column, "min": lo, "max": hi, "severity": "warn"})
        return checks

    text = present.astype(str)
    n_distinct = text.nunique()
    if n_distinct <= MAX_SET_SIZE and n_distinct / len(text) <= MAX_SET_RATIO:
        checks.append({"rule": "in_set", "column": column, "values": sorted(text.unique().tolist())})
        return checks
    shapes = text.map(value_shape).unique()
    if len(shapes) == 1:
        checks.append({"rule": "regex", "column": column, "pattern": shapes[0]})
    return checks


def draft_suite(df: pd.DataFrame, name: str = "suite", freshness_hours: float = 48) -> dict[str, Any]:
    """Return a suite spec (same shape as ``load_suite``) that ``df`` passes."""
    checks: list[dict[str, Any]] = [{"rule": "row_count", "min": 1}]
    for column in df.columns:
        checks.extend(_column_checks(df, str(column), freshness_hours))
    return {"name": name, "checks": checks}


def to_yaml(spec: dict[str, Any], source: str = "") -> str:
    header = (
        f"# Draft suite profiled from {source or 'a sample table'}.\n"
        "# It describes the sample, not the business rules: review every check before gating on it.\n"
    )
    return header + yaml.safe_dump(spec, sort_keys=False, allow_unicode=True)
