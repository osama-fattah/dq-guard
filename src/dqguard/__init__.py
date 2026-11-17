"""dq-guard: declarative data-quality gates for batch pipelines."""

from .rules import REGISTRY, CheckResult, register
from .runner import SuiteResult, load_suite, load_table, run_suite

__all__ = ["REGISTRY", "CheckResult", "SuiteResult", "load_suite", "load_table", "register", "run_suite"]
__version__ = "0.1.0"
