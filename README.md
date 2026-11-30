# dq-guard

**Declarative data-quality gates for batch pipelines.** Describe what "good data" means in a short YAML file, run it against a table, and get a non-zero exit code when an error-level check fails, so a bad load stops before it reaches a dashboard, a model or a regulator.

![ci](https://github.com/osama-fattah/dq-guard/actions/workflows/ci.yml/badge.svg)

Built from patterns I use in DataOps work on pharma data platforms (BigQuery, Airflow, Informatica): the checks that catch most real incidents are boring (nulls, duplicates, unexpected codes, stale loads), and they only help if they run on every load and block the pipeline.

## Quickstart

```bash
pip install -e ".[dev]"
dqguard check examples/batch_records.csv --suite examples/batch_records.yaml
```

```text
Suite: batch_records
  PASS row_count: 8 rows, expected [1, None]
  PASS not_null[batch_id]: 0 null value(s)
  FAIL unique[batch_id]: 2 row(s) share a duplicated value
  FAIL regex[batch_id]: does not match /B-\d{5}/
  FAIL not_null[product_code]: 1 null value(s)
  FAIL foreign_key[product_code]: 2 row(s) reference product_code values missing from products.csv: ['PRD-310']
  FAIL in_set[status]: values outside ['released', 'quarantine', 'rejected']
  WARN range[assay_pct]: outside [90, 110] or non-numeric
  WARN freshness[released_at]: latest record is 331.8h old (limit 48h)
Result: FAILED (5 error(s), 2 warning(s))
```

## Writing a suite

```yaml
name: batch_records
checks:
  - rule: unique
    column: batch_id
  - rule: in_set
    column: status
    values: [released, quarantine, rejected]
  - rule: range
    column: assay_pct
    min: 90
    max: 110
    severity: warn        # reported, but does not fail the run
  - rule: freshness
    column: released_at
    max_age_hours: 48
```

### Draft a suite from a known-good table

Writing the first suite is the slowest part of adopting gates on an existing table. `dqguard profile` looks at a sample you trust and proposes checks that the sample already satisfies:

```bash
dqguard profile last_good_load.csv -o suites/last_good_load.yaml
```

| Column looks like | Drafted checks |
| --- | --- |
| no nulls | `not_null` |
| all values distinct (text or integer) | `unique` |
| ISO timestamps | `freshness` (warn, `--freshness-hours`, default 48) |
| numeric | `range` from observed min/max (warn) |
| text with ≤ 20 distinct values | `in_set` |
| text where every value has one shape | `regex`, e.g. `ORD-00017` → `[A-Z]{3}-\d{5}` |

The draft describes the sample, not the business rules (a `range` learned from one week of data is a starting point, not a spec), so it is written with a header asking for review. The tests check both directions: a drafted suite passes on its own sample, and catches a new site code or a duplicated key injected afterwards.

| Rule | Parameters | Fails when |
| --- | --- | --- |
| `not_null` | `column` | any value is null |
| `unique` | `column` | a non-null value appears more than once |
| `in_set` | `column`, `values` | a value is outside the allowed set |
| `range` | `column`, `min`, `max` | a value is out of bounds or non-numeric |
| `regex` | `column`, `pattern` | a value doesn't fully match the pattern |
| `row_count` | `min`, `max` | the table is empty or unexpectedly large |
| `freshness` | `column`, `max_age_hours` | the newest timestamp is too old |
| `foreign_key` | `column`, `ref`, `ref_column` | a value has no match in the reference table |

### Cross-table checks

Orphaned keys are one of the most common silent failures in batch loads: a fact table arrives before its dimension, or a code is retired upstream but still used downstream. Every row still looks valid on its own, so single-table checks pass. `foreign_key` checks every non-null value against a reference table:

```yaml
  - rule: foreign_key
    column: product_code
    ref: products.csv        # CSV, Parquet or JSON; relative to the suite file
    ref_column: product_code # optional, defaults to `column`
```

- **Paths are relative to the suite**, so a suite and its reference data can live together in the DAG folder and run from any working directory.
- **Each reference file is read once per run**, even if several checks use it.
- **Key types are aligned.** CSV inference often reads the same key as `24008` in one file and `"24008"` in another. Numeric keys on both sides compare as numbers; anything else compares as trimmed text, so a type mismatch doesn't show up as thousands of false orphans.
- **Nulls are skipped.** Pair the check with `not_null` if the key is mandatory, so the two problems are reported separately.
- A missing reference file is reported as a failed check, not a crash.

A check that cannot run (for example, a missing column) is reported as a failure rather than crashing the run, so one schema change produces one clear message.

## Output formats

`--format text` (default), `--format json` for machines, `--format markdown` for a PR comment or a job summary (`>> $GITHUB_STEP_SUMMARY`). `--warn-only` always exits 0 for a soft rollout.

## Use it in a pipeline

**Airflow**

```python
BashOperator(
    task_id="dq_gate_batch_records",
    bash_command="dqguard check /data/batch_records.parquet --suite /dags/dq/batch_records.yaml",
)
```

**Python**

```python
from dqguard import load_suite, run_suite
result = run_suite(df, load_suite("batch_records.yaml"))
if not result.passed:
    raise RuntimeError([r.detail for r in result.errors])
```

**Custom rules**

```python
from dqguard import register, CheckResult

@register("positive_qty")
def positive_qty(df, column):
    bad = df[column] <= 0
    return CheckResult("positive_qty", column, not bad.any(), int(bad.sum()), len(df))
```

## Roadmap

- [x] Cross-table checks (`foreign_key` against a reference table)
- [ ] BigQuery source (`bq://project.dataset.table`)
- [ ] Optional LLM-written incident summary for failed runs
- [x] Profile a table and draft a starter suite (`dqguard profile`)

## License

MIT
