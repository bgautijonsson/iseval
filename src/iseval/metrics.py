"""Metrics for the correction-correctness family.

Phase 0 ships exactly one metric: false-positive rate on goldens. A golden
sentence has no real errors, so *any* flag raised on it is a false positive.
"""

from __future__ import annotations

from iseval.models import Error, ErrorAnnotation, PipelineFlag


def match_flag_to_error(flag: PipelineFlag, errors: list[Error]) -> bool:
    """Return True if ``flag`` overlaps the span of any error in ``errors``.

    Span-overlap, NOT exact-boundary: two half-open spans [a, b) and [c, d)
    overlap iff ``a < d and c < b``. A zero-width flag (start == end) is treated
    as touching position ``start`` and overlaps an error whose span strictly
    contains that point.

    This is used for the (deferred) true-positive accounting; for the fp_rate
    metric goldens have ``errors=[]`` so this always returns False on a golden.
    """
    f_start, f_end = flag.start, flag.end
    for err in errors:
        e_start, e_end = err.start, err.end
        # Half-open overlap. Zero-width spans (start == end) are widened by one
        # so a point flag inside an error span still counts as overlapping.
        f_lo, f_hi = f_start, max(f_end, f_start + 1)
        e_lo, e_hi = e_start, max(e_end, e_start + 1)
        if f_lo < e_hi and e_lo < f_hi:
            return True
    return False


def compute_fp_rate_on_goldens(
    annotations: list[ErrorAnnotation],
    flags_by_text: dict[str, list[PipelineFlag]],
) -> dict:
    """Compute false-positive rate over golden sentences.

    ``annotations`` are golden sentences (each with ``errors=[]``).
    ``flags_by_text`` maps a sentence's exact text to the flags the pipeline
    raised on it. ANY flag on a golden is a false positive, because goldens
    have no real errors.

    Returns a dict::

        {
            "n_goldens": int,          # number of golden sentences scored
            "n_flagged_goldens": int,  # goldens with >= 1 flag
            "n_flags_total": int,      # total flags across all goldens
            "fp_rate": float,          # n_flagged_goldens / n_goldens
        }

    ``fp_rate`` is per-sentence (fraction of goldens that drew at least one
    flag), not per-flag. With zero goldens ``fp_rate`` is 0.0.
    """
    n_goldens = len(annotations)
    n_flagged_goldens = 0
    n_flags_total = 0

    for ann in annotations:
        flags = flags_by_text.get(ann.text, [])
        n_flags_total += len(flags)
        if flags:
            n_flagged_goldens += 1

    fp_rate = (n_flagged_goldens / n_goldens) if n_goldens else 0.0

    return {
        "n_goldens": n_goldens,
        "n_flagged_goldens": n_flagged_goldens,
        "n_flags_total": n_flags_total,
        "fp_rate": fp_rate,
    }
