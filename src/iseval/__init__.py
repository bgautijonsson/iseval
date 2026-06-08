"""iseval — shared Icelandic eval harness.

Phase 0: the thinnest end-to-end slice of the correction-correctness family,
scoring false-positive rate on golden (known-good) Icelandic sentences.

Public surface re-exports the core data model and the two metric functions so
callers can `from iseval import Error, PipelineFlag, compute_fp_rate_on_goldens`.
"""

from iseval.adapter import PipelineAdapter
from iseval.gate import GateReport, MetricCheck, compare_to_baseline  # noqa: F401
from iseval.loaders import (
    load_gec_test_set,
    load_golden_passages,
    load_iceerrorcorpus,
    load_inflection_set,
)
from iseval.metrics import (
    compute_fp_rate_on_goldens,
    compute_inflection_accuracy,
    compute_precision_recall,
    compute_voice_counts,
    match_flag_to_error,
)
from iseval.models import Error, ErrorAnnotation, PipelineFlag

__version__ = "0.4.0"

__all__ = [
    "Error",
    "ErrorAnnotation",
    "PipelineFlag",
    "PipelineAdapter",
    "load_golden_passages",
    "load_iceerrorcorpus",
    "load_gec_test_set",
    "load_inflection_set",
    "match_flag_to_error",
    "compute_fp_rate_on_goldens",
    "compute_precision_recall",
    "compute_inflection_accuracy",
    "compute_voice_counts",
    "GateReport",
    "MetricCheck",
    "compare_to_baseline",
    "__version__",
]
