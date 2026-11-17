from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from dqguard import load_suite, run_suite
from dqguard.cli import main
from dqguard.rules import freshness, in_set, not_null, regex, row_count, unique, value_range

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def df():
    return pd.DataFrame({
        "id": [1, 2, 2, None],
        "status": ["open", "closed", "weird", None],
        "amount": [10, -5, 300, "x"],
        "batch": ["B-001", "B-002", "bad", "B-004"],
        "ts": ["2026-11-17T00:00:00Z"] * 4,
    })


def test_not_null(df):
    r = not_null(df, "id")
    assert not r.passed and r.failed_rows == 1


def test_unique_ignores_nulls(df):
    r = unique(df, "id")
    assert r.failed_rows == 2


def test_in_set(df):
    assert in_set(df, "status", ["open", "closed"]).failed_rows == 1


def test_range_flags_non_numeric(df):
    r = value_range(df, "amount", min=0, max=100)
    assert r.failed_rows == 3  # -5, 300, "x"


def test_regex(df):
    assert regex(df, "batch", r"B-\d{3}").sample == ["bad"]


def test_row_count(df):
    assert row_count(df, min=1).passed
    assert not row_count(df, min=10).passed


def test_freshness(df):
    now = datetime(2026, 11, 17, 6, tzinfo=timezone.utc)
    assert freshness(df, "ts", max_age_hours=12, now=now).passed
    assert not freshness(df, "ts", max_age_hours=1, now=now).passed


def test_missing_column_reported_not_raised(df):
    spec = {"checks": [{"rule": "not_null", "column": "nope"}]}
    res = run_suite(df, spec)
    assert not res.passed and "could not run" in res.results[0].detail


def test_warn_severity_does_not_fail(df):
    spec = {"checks": [{"rule": "not_null", "column": "id", "severity": "warn"}]}
    res = run_suite(df, spec)
    assert res.passed and len(res.warnings) == 1


def test_unknown_rule_rejected(tmp_path):
    p = tmp_path / "s.yaml"
    p.write_text("checks:\n  - rule: nonsense\n")
    with pytest.raises(ValueError, match="unknown rule"):
        load_suite(p)


def test_cli_example_fails_on_bad_data(capsys):
    code = main(["check", str(EXAMPLES / "batch_records.csv"), "--suite", str(EXAMPLES / "batch_records.yaml")])
    out = capsys.readouterr().out
    assert code == 1 and "FAIL" in out


def test_cli_markdown_and_warn_only(capsys):
    code = main(["check", str(EXAMPLES / "batch_records.csv"), "--suite", str(EXAMPLES / "batch_records.yaml"),
                 "--format", "markdown", "--warn-only"])
    assert code == 0 and "| Status |" in capsys.readouterr().out
