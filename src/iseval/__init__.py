"""iseval — shared Icelandic eval harness.

Phase 0: the thinnest end-to-end slice of the correction-correctness family,
scoring false-positive rate on golden (known-good) Icelandic sentences.

Public surface re-exports the core data model and the two metric functions so
callers can `from iseval import Error, PipelineFlag, compute_fp_rate_on_goldens`.
"""

from iseval.adapter import PipelineAdapter
from iseval.loaders import load_golden_passages
from iseval.metrics import compute_fp_rate_on_goldens, match_flag_to_error
from iseval.models import Error, ErrorAnnotation, PipelineFlag

__version__ = "0.1.0"

__all__ = [
    "Error",
    "ErrorAnnotation",
    "PipelineFlag",
    "PipelineAdapter",
    "load_golden_passages",
    "match_flag_to_error",
    "compute_fp_rate_on_goldens",
    "__version__",
]
