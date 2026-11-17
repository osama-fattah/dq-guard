"""Data-quality rules.

Each rule takes a pandas DataFrame and returns a ``CheckResult``. Rules are
registered by name so they can be declared in YAML:

    - rule: not_null
      column: order_id
      severity: error
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import pandas as pd

RuleFn = Callable[..., "CheckResult"]
REGISTRY: dict[str, RuleFn] = {}

SEVERITIES = ("error", "warn")


@dataclass
class CheckResult:
    rule: str
    column: str | None
    passed: bool
    failed_rows: int = 0
    total_rows: int = 0
    severity: str = "error"
    detail: str = ""
    sample: list[Any] = field(default_factory=list)

    @property
    def failure_rate(self) -> float:
        return self.failed_rows / self.total_rows if self.total_rows else 0.0


def register(name: str) -> Callable[[RuleFn], RuleFn]:
    def deco(fn: RuleFn) -> RuleFn:
        REGISTRY[name] = fn
        return fn

    return deco


def _require_column(df: pd.DataFrame, column: str) -> None:
    if column not in df.columns:
        raise KeyError(f"column '{column}' not found; available: {list(df.columns)}")


def _from_mask(name: str, df: pd.DataFrame, column: str, bad: pd.Series, detail: str) -> CheckResult:
    n_bad = int(bad.sum())
    sample = df.loc[bad, column].head(5).tolist()
    return CheckResult(name, column, n_bad == 0, n_bad, len(df), detail=detail, sample=sample)


@register("not_null")
def not_null(df: pd.DataFrame, column: str) -> CheckResult:
    _require_column(df, column)
    bad = df[column].isna()
    return _from_mask("not_null", df, column, bad, f"{int(bad.sum())} null value(s)")


@register("unique")
def unique(df: pd.DataFrame, column: str) -> CheckResult:
    _require_column(df, column)
    bad = df[column].duplicated(keep=False) & df[column].notna()
    return _from_mask("unique", df, column, bad, f"{int(bad.sum())} row(s) share a duplicated value")


@register("in_set")
def in_set(df: pd.DataFrame, column: str, values: list[Any]) -> CheckResult:
    _require_column(df, column)
    bad = ~df[column].isin(values) & df[column].notna()
    return _from_mask("in_set", df, column, bad, f"values outside {values}")


@register("range")
def value_range(df: pd.DataFrame, column: str, min: float | None = None, max: float | None = None) -> CheckResult:  # noqa: A002
    _require_column(df, column)
    col = pd.to_numeric(df[column], errors="coerce")
    bad = pd.Series(False, index=df.index)
    if min is not None:
        bad |= col < min
    if max is not None:
        bad |= col > max
    bad |= col.isna() & df[column].notna()  # non-numeric values
    return _from_mask("range", df, column, bad, f"outside [{min}, {max}] or non-numeric")


@register("regex")
def regex(df: pd.DataFrame, column: str, pattern: str) -> CheckResult:
    _require_column(df, column)
    rx = re.compile(pattern)
    present = df[column].notna()
    bad = present & ~df[column].astype(str).map(lambda v: bool(rx.fullmatch(v)))
    return _from_mask("regex", df, column, bad, f"does not match /{pattern}/")


@register("row_count")
def row_count(df: pd.DataFrame, min: int = 1, max: int | None = None) -> CheckResult:  # noqa: A002
    n = len(df)
    ok = n >= min and (max is None or n <= max)
    return CheckResult("row_count", None, ok, 0 if ok else 1, n, detail=f"{n} rows, expected [{min}, {max}]")


@register("freshness")
def freshness(df: pd.DataFrame, column: str, max_age_hours: float, now: datetime | None = None) -> CheckResult:
    _require_column(df, column)
    ts = pd.to_datetime(df[column], utc=True, errors="coerce")
    latest = ts.max()
    now = now or datetime.now(timezone.utc)
    if pd.isna(latest):
        return CheckResult("freshness", column, False, len(df), len(df), detail="no parseable timestamps")
    age_h = (pd.Timestamp(now) - latest).total_seconds() / 3600
    ok = age_h <= max_age_hours
    return CheckResult(
        "freshness", column, ok, 0 if ok else 1, len(df),
        detail=f"latest record is {age_h:.1f}h old (limit {max_age_hours}h)",
    )
