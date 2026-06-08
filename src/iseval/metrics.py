"""Metrics for the correction-correctness family.

Phase 0 ships false-positive rate on goldens: a golden sentence has no real
errors, so *any* flag raised on it is a false positive.

Phase 1 adds span-level precision/recall/F1 against gold error annotations
(iceErrorCorpus) and per-case inflection accuracy
(icelandic-inflection-all-flat). Matching a flag to a gold error requires BOTH
a span overlap AND a compatible category — :func:`_categories_compatible`
normalises GreynirCorrect codes (S###, p_*, N###) to the dataset's native error
categories, defaulting to a lenient match when a code cannot be mapped.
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


# ---- precision / recall / F1 (Phase 1) ----------------------------------

# Coarse buckets the dataset's native categories collapse into. GreynirCorrect
# emits its own codes; we map those codes to the same buckets so a flag and a
# gold error are "category-compatible" when they fall in the same bucket.
#
# Buckets: "spelling" (orthographic / nonword), "grammar" (agreement, case,
# inflection, syntax), "punctuation" (commas/periods/quotes), "other".
#
# This is a small, deliberately-lenient mapping — when we cannot classify a code
# we fall back to a match so an overlapping flag is not penalised for a category
# label we simply do not understand.

# GreynirCorrect single-letter code prefixes -> bucket.
#   S### -> spelling, P_*/p_* -> grammar (pattern rules), N### -> punctuation
_GREYNIR_PREFIX_BUCKET = {
    "S": "spelling",
    "W": "spelling",  # word-level / wording suggestions
    "P": "grammar",
    "N": "punctuation",
}

# Substrings of dataset-native categories -> bucket. Checked as "any substring
# present", longest-intent first; order does not matter because buckets are
# disjoint enough for our lenient use.
_NATIVE_KEYWORD_BUCKET: list[tuple[str, str]] = [
    ("nonword", "spelling"),
    ("letter", "spelling"),
    ("spell", "spelling"),
    ("accent", "spelling"),
    ("comma", "punctuation"),
    ("period", "punctuation"),
    ("punct", "punctuation"),
    ("quot", "punctuation"),
    ("hyphen", "punctuation"),
    ("agreement", "grammar"),
    ("inflection", "grammar"),
    ("case", "grammar"),
    ("dep", "grammar"),
    ("verb", "grammar"),
    ("prep", "grammar"),
    ("concord", "grammar"),
]


def _bucket(category: str) -> str:
    """Map a category code (Greynir or dataset-native) to a coarse bucket.

    Returns one of "spelling" / "grammar" / "punctuation", or "" when the code
    cannot be classified (which callers treat as a lenient wildcard).
    """
    if not category:
        return ""
    cat = category.strip()

    # GreynirCorrect pattern codes are p_* / P_* -> grammar.
    if cat[:2].lower() == "p_":
        return "grammar"

    # GreynirCorrect short codes: a leading letter followed by digits, e.g.
    # S004, N001, W001.
    head = cat[0].upper()
    rest = cat[1:]
    if head in _GREYNIR_PREFIX_BUCKET and rest[:3].isdigit():
        return _GREYNIR_PREFIX_BUCKET[head]

    # Dataset-native categories: classify by keyword.
    low = cat.lower()
    for kw, bucket in _NATIVE_KEYWORD_BUCKET:
        if kw in low:
            return bucket
    return ""


def _categories_compatible(flag_category: str, gold_category: str) -> bool:
    """Return True if a flag's category is compatible with a gold error's.

    Both sides are mapped to a coarse bucket (spelling / grammar / punctuation)
    via :func:`_bucket`. They are compatible when:

      - they map to the same bucket, OR
      - either side is unclassifiable ("" bucket) — a *lenient* default so an
        overlapping flag is not rejected purely on a category we cannot map.

    This keeps the GreynirCorrect-code -> dataset-category normalisation small
    and documented while erring toward counting genuine span overlaps as hits.
    """
    fb = _bucket(flag_category)
    gb = _bucket(gold_category)
    if fb == "" or gb == "":
        return True
    return fb == gb


def compute_precision_recall(
    annotations: list[ErrorAnnotation],
    flags_by_text: dict[str, list[PipelineFlag]],
) -> dict:
    """Span-level precision / recall / F1 of pipeline flags vs gold errors.

    For each annotation, flags are greedily matched to gold errors: a flag is a
    **true positive** when it overlaps an as-yet-unclaimed gold error span AND is
    category-compatible (:func:`_categories_compatible`). Each gold error can be
    claimed by at most one flag.

      - TP — a flag matched to a gold error (overlap + compatible category)
      - FP — a flag that matched no gold error
      - FN — a gold error left unclaimed by any flag

    Returns::

        {"precision": float, "recall": float, "f1": float,
         "tp": int, "fp": int, "fn": int}

    precision = tp / (tp + fp), recall = tp / (tp + fn); each is 0.0 when its
    denominator is 0. F1 is their harmonic mean (0.0 when both are 0).
    """
    tp = 0
    fp = 0
    fn = 0

    for ann in annotations:
        flags = flags_by_text.get(ann.text, [])
        gold = ann.errors
        claimed = [False] * len(gold)

        for flag in flags:
            matched_idx = -1
            for i, err in enumerate(gold):
                if claimed[i]:
                    continue
                if not _spans_overlap(flag, err):
                    continue
                if not _categories_compatible(flag.category, err.category):
                    continue
                matched_idx = i
                break
            if matched_idx >= 0:
                claimed[matched_idx] = True
                tp += 1
            else:
                fp += 1

        fn += claimed.count(False)

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall)
        else 0.0
    )

    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def _spans_overlap(flag: PipelineFlag, err: Error) -> bool:
    """Half-open span overlap with zero-width widening (see match_flag_to_error)."""
    f_lo, f_hi = flag.start, max(flag.end, flag.start + 1)
    e_lo, e_hi = err.start, max(err.end, err.start + 1)
    return f_lo < e_hi and e_lo < f_hi


# ---- inflection accuracy (Phase 1) --------------------------------------


def compute_inflection_accuracy(
    predictions: dict,
    gold_records: list[dict],
) -> dict:
    """Inflection accuracy overall and broken down by grammatical case / tag.

    ``gold_records`` are the loader's inflection records (each a dict with
    ``lemma``, ``number``, ``case``, ``tag``, ``inflected``).
    ``predictions`` maps ``(lemma, number, case)`` to the pipeline's predicted
    inflected form. A gold record is **correct** when its predicted form exactly
    equals ``inflected``; a missing prediction counts as wrong.

    Returns::

        {
          "n": int, "n_correct": int, "accuracy": float,
          "by_case":  {case:  {"n", "n_correct", "accuracy"}},
          "by_tag":   {tag:   {"n", "n_correct", "accuracy"}},
        }

    The per-case and per-tag breakdowns exist so the known-tricky
    **accusative-plural** (``case == "þf"``, ``number == "ft"`` -> tag
    ``"þf|ft"``) can be read off directly.
    """
    n = 0
    n_correct = 0
    by_case: dict[str, dict] = {}
    by_tag: dict[str, dict] = {}

    for rec in gold_records:
        lemma = rec.get("lemma", "")
        number = rec.get("number", "")
        case = rec.get("case", "")
        gold_form = rec.get("inflected", "")
        # Per-tag key is reported as "case|number" so accusative-plural reads as
        # "þf|ft" regardless of how the loader ordered the source tag.
        tag = f"{case}|{number}"

        pred = predictions.get((lemma, number, case))
        correct = pred is not None and pred == gold_form

        n += 1
        if correct:
            n_correct += 1

        cb = by_case.setdefault(case, {"n": 0, "n_correct": 0, "accuracy": 0.0})
        cb["n"] += 1
        cb["n_correct"] += int(correct)

        tb = by_tag.setdefault(tag, {"n": 0, "n_correct": 0, "accuracy": 0.0})
        tb["n"] += 1
        tb["n_correct"] += int(correct)

    for bucket in (by_case, by_tag):
        for stats in bucket.values():
            stats["accuracy"] = (
                stats["n_correct"] / stats["n"] if stats["n"] else 0.0
            )

    accuracy = n_correct / n if n else 0.0

    return {
        "n": n,
        "n_correct": n_correct,
        "accuracy": accuracy,
        "by_case": by_case,
        "by_tag": by_tag,
    }


# ---- voice / translationese counts (Phase 3) ----------------------------


def compute_voice_counts(adapter, texts: list[str]) -> dict:
    """Tier-A voice/translationese counts over the golden corpus.

    Calls the adapter's optional ``voice_checks(texts) -> dict[str, int]`` (the
    product's deterministic ``run_heuristic_checks`` aggregated to per-check
    counts) and packages them with a total. Good goldens should score 0.
    """
    checks = dict(adapter.voice_checks(texts))
    return {
        "family": "voice",
        "tier": "A",
        "method": "adapter.voice_checks (run_heuristic_checks counts; deterministic, free)",
        "n_goldens": len(texts),
        "checks": checks,
        "total_flagged": int(sum(checks.values())),
    }
