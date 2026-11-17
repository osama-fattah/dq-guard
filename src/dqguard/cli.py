"""Command line entry point.

    dqguard check data.csv --suite rules.yaml [--format text|json|markdown]

Exits 0 when no error-severity check fails, 1 otherwise, so it can gate an
Airflow task, a dbt post-hook or a CI job.
"""

from __future__ import annotations

import argparse
import sys

from .report import FORMATS
from .runner import load_suite, load_table, run_suite


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dqguard", description="Declarative data-quality gates for pipelines")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="run a suite against a table")
    c.add_argument("table", help="CSV, Parquet, JSON or JSONL file")
    c.add_argument("--suite", required=True, help="YAML suite file")
    c.add_argument("--format", choices=sorted(FORMATS), default="text")
    c.add_argument("--warn-only", action="store_true", help="always exit 0")
    args = p.parse_args(argv)

    suite = load_suite(args.suite)
    result = run_suite(load_table(args.table), suite)
    print(FORMATS[args.format](result))
    return 0 if (result.passed or args.warn_only) else 1


if __name__ == "__main__":
    sys.exit(main())
