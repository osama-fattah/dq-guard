"""Render suite results as text, JSON or Markdown."""

from __future__ import annotations

import json
from dataclasses import asdict

from .runner import SuiteResult


def _status(r) -> str:
    if r.passed:
        return "PASS"
    return "FAIL" if r.severity == "error" else "WARN"


def to_text(s: SuiteResult) -> str:
    lines = [f"Suite: {s.name}"]
    for r in s.results:
        col = f"[{r.column}]" if r.column else ""
        lines.append(f"  {_status(r):4} {r.rule}{col}: {r.detail}")
    lines.append(f"Result: {'PASSED' if s.passed else 'FAILED'} "
                 f"({len(s.errors)} error(s), {len(s.warnings)} warning(s))")
    return "\n".join(lines)


def to_json(s: SuiteResult) -> str:
    return json.dumps(
        {"suite": s.name, "passed": s.passed, "results": [asdict(r) for r in s.results]},
        indent=2, default=str,
    )


def to_markdown(s: SuiteResult) -> str:
    rows = ["| Status | Rule | Column | Failed rows | Detail |", "| --- | --- | --- | --- | --- |"]
    for r in s.results:
        rows.append(f"| {_status(r)} | `{r.rule}` | {r.column or ''} | {r.failed_rows} | {r.detail} |")
    head = f"### Data quality: {s.name} — {'✅ passed' if s.passed else '❌ failed'}"
    return "\n".join([head, "", *rows])


FORMATS = {"text": to_text, "json": to_json, "markdown": to_markdown}
