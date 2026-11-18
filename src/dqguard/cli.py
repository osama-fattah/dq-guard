"""Command line entry point.

    dqguard check data.csv --suite rules.yaml [--format text|json|markdown]
    dqguard profile data.csv [--name NAME] [--freshness-hours H] [-o suite.yaml]

Exits 0 when no error-severity check fails, 1 otherwise, so it can gate an
Airflow task, a dbt post-hook or a CI job.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .profile import draft_suite, to_yaml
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
    pr = sub.add_parser("profile", help="draft a starter suite from a known-good table")
    pr.add_argument("table", help="CSV, Parquet, JSON or JSONL file")
    pr.add_argument("--name", help="suite name (default: file stem)")
    pr.add_argument("--freshness-hours", type=float, default=48, help="limit for drafted freshness checks")
    pr.add_argument("-o", "--output", help="write the suite here instead of stdout")
    args = p.parse_args(argv)

    if args.cmd == "profile":
        spec = draft_suite(load_table(args.table), args.name or Path(args.table).stem, args.freshness_hours)
        text = to_yaml(spec, Path(args.table).name)
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
            print(f"wrote {len(spec['checks'])} checks to {args.output}")
        else:
            print(text, end="")
        return 0

    suite = load_suite(args.suite)
    result = run_suite(load_table(args.table), suite)
    print(FORMATS[args.format](result))
    return 0 if (result.passed or args.warn_only) else 1


if __name__ == "__main__":
    sys.exit(main())
