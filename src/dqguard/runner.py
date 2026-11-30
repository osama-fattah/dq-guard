"""Load a YAML suite and run it against a table."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from .rules import REGISTRY, SEVERITIES, CheckResult


@dataclass
class SuiteResult:
    name: str
    results: list[CheckResult]

    @property
    def errors(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed and r.severity == "error"]

    @property
    def warnings(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed and r.severity == "warn"]

    @property
    def passed(self) -> bool:
        return not self.errors


def load_suite(path: str | Path) -> dict[str, Any]:
    spec = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if "checks" not in spec or not isinstance(spec["checks"], list):
        raise ValueError(f"{path}: suite must contain a 'checks' list")
    for i, check in enumerate(spec["checks"]):
        if check.get("rule") not in REGISTRY:
            raise ValueError(f"{path}: check #{i} has unknown rule {check.get('rule')!r}; known: {sorted(REGISTRY)}")
        if check.get("severity", "error") not in SEVERITIES:
            raise ValueError(f"{path}: check #{i} severity must be one of {SEVERITIES}")
        if check["rule"] == "foreign_key" and not check.get("ref"):
            raise ValueError(f"{path}: check #{i} (foreign_key) needs a 'ref' table path")
    spec["_base_dir"] = str(Path(path).resolve().parent)
    return spec


def load_table(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    if path.suffix in {".json", ".jsonl"}:
        return pd.read_json(path, lines=path.suffix == ".jsonl")
    return pd.read_csv(path)


def _resolve_refs(params: dict[str, Any], base_dir: Path, cache: dict[Path, pd.DataFrame]) -> dict[str, Any]:
    """Replace a ``ref`` path with the loaded table, reading each file once per run."""
    ref = params.get("ref")
    if not isinstance(ref, (str, Path)):
        return params
    path = Path(ref)
    if not path.is_absolute():
        path = (base_dir / path).resolve()
    if path not in cache:
        cache[path] = load_table(path)
    return {**params, "ref": cache[path], "ref_name": Path(ref).name}


def run_suite(df: pd.DataFrame, spec: dict[str, Any]) -> SuiteResult:
    results: list[CheckResult] = []
    base_dir = Path(spec.get("_base_dir", "."))
    ref_cache: dict[Path, pd.DataFrame] = {}
    for check in spec["checks"]:
        params = {k: v for k, v in check.items() if k not in {"rule", "severity"}}
        severity = check.get("severity", "error")
        try:
            params = _resolve_refs(params, base_dir, ref_cache)
            res = REGISTRY[check["rule"]](df, **params)
        except (KeyError, TypeError, ValueError, OSError) as exc:
            res = CheckResult(check["rule"], params.get("column"), False, detail=f"check could not run: {exc}")
        res.severity = severity
        results.append(res)
    return SuiteResult(spec.get("name", "suite"), results)
