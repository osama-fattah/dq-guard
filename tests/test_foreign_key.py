from pathlib import Path

import pandas as pd
import pytest

from dqguard import load_suite, run_suite
from dqguard.rules import foreign_key

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def orders():
    return pd.DataFrame({"order_id": [1, 2, 3, 4, 5], "customer_id": ["C1", "C2", "C9", None, "C9"]})


@pytest.fixture
def customers():
    return pd.DataFrame({"customer_id": ["C1", "C2", "C3"], "name": ["a", "b", "c"]})


def test_orphans_counted_and_nulls_ignored(orders, customers):
    r = foreign_key(orders, "customer_id", customers)
    assert not r.passed
    assert r.failed_rows == 2 and r.total_rows == 5
    assert r.sample == ["C9", "C9"]
    assert "['C9']" in r.detail


def test_all_keys_present_passes(customers):
    df = pd.DataFrame({"customer_id": ["C1", "C3", None]})
    assert foreign_key(df, "customer_id", customers).passed


def test_different_column_names():
    child = pd.DataFrame({"cust": ["C1", "C4"]})
    parent = pd.DataFrame({"id": ["C1", "C2"]})
    r = foreign_key(child, "cust", parent, ref_column="id")
    assert r.failed_rows == 1 and r.sample == ["C4"]


def test_int_vs_string_keys_compare_as_text():
    child = pd.DataFrame({"code": [101, 102]})
    parent = pd.DataFrame({"code": ["101", " 102 "]})
    assert foreign_key(child, "code", parent).passed


def test_numeric_keys_compare_as_numbers():
    child = pd.DataFrame({"code": [1, 2]})
    parent = pd.DataFrame({"code": [1.0, 2.0]})
    assert foreign_key(child, "code", parent).passed


def test_missing_ref_column_raises(orders, customers):
    with pytest.raises(KeyError, match="not found in reference table"):
        foreign_key(orders, "customer_id", customers, ref_column="nope")


def _write_suite(tmp_path, body: str) -> Path:
    p = tmp_path / "suite.yaml"
    p.write_text(body)
    return p


def test_ref_path_resolved_relative_to_suite(tmp_path, orders, customers):
    (tmp_path / "ref").mkdir()
    customers.to_csv(tmp_path / "ref" / "customers.csv", index=False)
    spec = load_suite(_write_suite(tmp_path, "checks:\n  - rule: foreign_key\n    column: customer_id\n"
                                             "    ref: ref/customers.csv\n"))
    res = run_suite(orders, spec)
    assert not res.passed
    assert "customers.csv" in res.results[0].detail


def test_ref_loaded_once_per_run(tmp_path, monkeypatch, orders, customers):
    customers.to_csv(tmp_path / "customers.csv", index=False)
    spec = load_suite(_write_suite(tmp_path, "checks:\n"
                                             "  - {rule: foreign_key, column: customer_id, ref: customers.csv}\n"
                                             "  - {rule: foreign_key, column: customer_id, ref: customers.csv,"
                                             " severity: warn}\n"))
    import dqguard.runner as runner

    calls = []
    real = runner.load_table
    monkeypatch.setattr(runner, "load_table", lambda p: calls.append(p) or real(p))
    run_suite(orders, spec)
    assert len(calls) == 1


def test_missing_ref_file_reported_not_raised(tmp_path, orders):
    spec = load_suite(_write_suite(tmp_path, "checks:\n  - {rule: foreign_key, column: customer_id, ref: gone.csv}\n"))
    res = run_suite(orders, spec)
    assert not res.passed and "could not run" in res.results[0].detail


def test_suite_without_ref_rejected(tmp_path):
    with pytest.raises(ValueError, match="needs a 'ref'"):
        load_suite(_write_suite(tmp_path, "checks:\n  - {rule: foreign_key, column: customer_id}\n"))


def test_example_suite_flags_unregistered_product():
    df = pd.read_csv(EXAMPLES / "batch_records.csv")
    res = run_suite(df, load_suite(EXAMPLES / "batch_records.yaml"))
    fk = next(r for r in res.results if r.rule == "foreign_key")
    assert not fk.passed and fk.failed_rows == 2 and "PRD-310" in fk.detail
