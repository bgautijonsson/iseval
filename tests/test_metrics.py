"""Tests for match_flag_to_error and compute_fp_rate_on_goldens."""

from __future__ import annotations

from iseval.metrics import compute_fp_rate_on_goldens, match_flag_to_error
from iseval.models import Error, ErrorAnnotation, PipelineFlag


def _err(start, end):
    return Error(category="spelling", start=start, end=end, original="x", corrected="y")


def _flag(start, end):
    return PipelineFlag(
        category="spelling", start=start, end=end, message="m", layer="test"
    )


# ---- match_flag_to_error -------------------------------------------------


def test_overlap_true_partial():
    # flag [5, 10) overlaps error [8, 12)
    assert match_flag_to_error(_flag(5, 10), [_err(8, 12)]) is True


def test_overlap_true_contained():
    # flag [6, 8) fully inside error [5, 12)
    assert match_flag_to_error(_flag(6, 8), [_err(5, 12)]) is True


def test_overlap_true_envelops():
    # flag [0, 20) envelops error [5, 8)
    assert match_flag_to_error(_flag(0, 20), [_err(5, 8)]) is True


def test_no_overlap_disjoint_before():
    # flag [0, 3) ends before error [5, 8) starts
    assert match_flag_to_error(_flag(0, 3), [_err(5, 8)]) is False


def test_no_overlap_touching_boundary():
    # half-open: flag [0, 5) and error [5, 8) touch but do not overlap
    assert match_flag_to_error(_flag(0, 5), [_err(5, 8)]) is False


def test_no_errors_means_no_match():
    assert match_flag_to_error(_flag(0, 10), []) is False


def test_matches_any_of_several_errors():
    assert match_flag_to_error(_flag(15, 18), [_err(0, 2), _err(16, 20)]) is True


def test_zero_width_flag_inside_error():
    # point flag at position 7, error [5, 10) — should overlap
    assert match_flag_to_error(_flag(7, 7), [_err(5, 10)]) is True


# ---- compute_fp_rate_on_goldens -----------------------------------------


def _golden(text):
    return ErrorAnnotation(text=text, errors=[], source="g.md")


def test_zero_flags_gives_fp_rate_zero():
    goldens = [_golden("a"), _golden("b")]
    flags_by_text = {"a": [], "b": []}
    result = compute_fp_rate_on_goldens(goldens, flags_by_text)
    assert result["n_goldens"] == 2
    assert result["n_flagged_goldens"] == 0
    assert result["n_flags_total"] == 0
    assert result["fp_rate"] == 0.0


def test_flag_on_one_of_two_gives_half():
    goldens = [_golden("a"), _golden("b")]
    flags_by_text = {"a": [_flag(0, 1)], "b": []}
    result = compute_fp_rate_on_goldens(goldens, flags_by_text)
    assert result["n_goldens"] == 2
    assert result["n_flagged_goldens"] == 1
    assert result["n_flags_total"] == 1
    assert result["fp_rate"] == 0.5


def test_all_flagged_gives_one():
    goldens = [_golden("a"), _golden("b")]
    flags_by_text = {"a": [_flag(0, 1)], "b": [_flag(0, 1), _flag(2, 3)]}
    result = compute_fp_rate_on_goldens(goldens, flags_by_text)
    assert result["n_flagged_goldens"] == 2
    assert result["n_flags_total"] == 3
    assert result["fp_rate"] == 1.0


def test_multiple_flags_on_one_sentence_counts_sentence_once():
    goldens = [_golden("a"), _golden("b"), _golden("c")]
    flags_by_text = {"a": [_flag(0, 1), _flag(2, 3), _flag(4, 5)], "b": [], "c": []}
    result = compute_fp_rate_on_goldens(goldens, flags_by_text)
    # one sentence flagged out of three -> 1/3
    assert result["n_flagged_goldens"] == 1
    assert result["n_flags_total"] == 3
    assert abs(result["fp_rate"] - (1 / 3)) < 1e-9


def test_missing_text_in_map_treated_as_no_flags():
    goldens = [_golden("a"), _golden("b")]
    flags_by_text = {"a": [_flag(0, 1)]}  # "b" absent
    result = compute_fp_rate_on_goldens(goldens, flags_by_text)
    assert result["n_flagged_goldens"] == 1
    assert result["fp_rate"] == 0.5


def test_empty_goldens_gives_fp_rate_zero():
    result = compute_fp_rate_on_goldens([], {})
    assert result["n_goldens"] == 0
    assert result["fp_rate"] == 0.0
