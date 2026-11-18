from pathlib import Path

import pandas as pd
import pytest

from dqguard import load_suite, run_suite
from dqguard.cli import main
from dqguard.profile import draft_suite, to_yaml, value_shape

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def clean():
    return pd.DataFrame({
        "order_id": [f"ORD-{i:05d}" for i in range(1, 41)],
        "line": list(range(1, 41)),
        "site": ["HYD", "BLR", "VZG", "HYD"] * 10,
        "qty": [1.5, 2.0, 3.25, 10.0] * 10,
        "note": [None, "rush", None, "x y z"] * 10,
        "shipped_at": [f"2026-11-{d:02d}T10:00:00Z" for d in range(1, 21)] * 2,
    })


def _by_rule(spec, column):
    return {c["rule"]: c for c in spec["checks"] if c.get("column") == column}


@pytest.mark.parametrize("value, shape", [
    ("B-24001", r"[A-Z]-\d{5}"),
    ("PRD-101", r"[A-Z]{3}-\d{3}"),
    ("ab12", r"[a-z]{2}\d{2}"),
    ("a.b", r"[a-z]\.[a-z]"),
])
def test_value_shape(value, shape):
    assert value_shape(value) == shape


def test_draft_infers_expected_checks(clean):
    spec = draft_suite(clean, "orders")
    order = _by_rule(spec, "order_id")
    assert set(order) == {"not_null", "unique", "regex"}
    assert order["regex"]["pattern"] == r"[A-Z]{3}-\d{5}"
    assert _by_rule(spec, "site")["in_set"]["values"] == ["BLR", "HYD", "VZG"]
    qty = _by_rule(spec, "qty")
    assert qty["range"]["min"] == 1.5 and qty["range"]["max"] == 10.0 and "unique" not in qty
    assert "unique" in _by_rule(spec, "line")
    assert "not_null" not in _by_rule(spec, "note")
    shipped = _by_rule(spec, "shipped_at")
    assert set(shipped) == {"not_null", "freshness"} and shipped["freshness"]["severity"] == "warn"


def test_drafted_suite_passes_on_its_own_sample(clean, tmp_path):
    # Freshness depends on the wall clock, so check the round trip without it.
    sample = clean.drop(columns="shipped_at")
    path = tmp_path / "orders.yaml"
    path.write_text(to_yaml(draft_suite(sample, "orders"), "orders.csv"))
    result = run_suite(sample, load_suite(path))
    assert result.passed and not result.warnings


def test_drafted_suite_catches_drift(clean):
    spec = draft_suite(clean.drop(columns="shipped_at"))
    drifted = clean.drop(columns="shipped_at").copy()
    drifted.loc[0, "site"] = "MUM"
    drifted.loc[1, "order_id"] = "ORD-00001"
    failed = {(r.rule, r.column) for r in run_suite(drifted, spec).errors}
    assert failed == {("in_set", "site"), ("unique", "order_id")}


def test_all_null_column_gets_no_checks():
    spec = draft_suite(pd.DataFrame({"a": [None, None], "b": [1, 2]}))
    assert not _by_rule(spec, "a")


def test_cli_profile_writes_loadable_suite(tmp_path, capsys):
    out = tmp_path / "draft.yaml"
    assert main(["profile", str(EXAMPLES / "batch_records.csv"), "-o", str(out)]) == 0
    assert "wrote" in capsys.readouterr().out
    text = out.read_text()
    assert text.startswith("# Draft suite profiled from batch_records.csv")
    assert load_suite(out)["name"] == "batch_records"
