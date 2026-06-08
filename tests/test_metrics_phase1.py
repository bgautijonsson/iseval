"""Tests for the Phase 1 metrics.

  - compute_precision_recall  (span-overlap + category-compat matching)
  - _categories_compatible    (GreynirCorrect code -> dataset category normaliser)
  - compute_inflection_accuracy (per-case accuracy, incl. accusative-plural)
"""

from __future__ import annotations

from iseval.metrics import (
    _categories_compatible,
    compute_inflection_accuracy,
    compute_precision_recall,
)
from iseval.models import Error, ErrorAnnotation, PipelineFlag


def _err(cat, start, end):
    return Error(category=cat, start=start, end=end, original="x", corrected="y")


def _flag(cat, start, end, layer="greynir"):
    return PipelineFlag(category=cat, start=start, end=end, message="m", layer=layer)


def _ann(text, errors):
    return ErrorAnnotation(text=text, errors=errors, source="t.xml")


# ---- _categories_compatible ----------------------------------------------


def test_compat_greynir_spelling_codes_map_to_spelling():
    # S001/S004 are GreynirCorrect spelling codes
    assert _categories_compatible("S004", "nonword") is True
    assert _categories_compatible("S001", "spelling") is True


def test_compat_greynir_grammar_prefix_maps_to_grammar():
    # p_* are GreynirCorrect grammar/pattern codes
    assert _categories_compatible("P_WRONG_CASE", "agreement") is True
    assert _categories_compatible("p_nominal", "nominal-inflection") is True


def test_compat_punctuation_codes():
    assert _categories_compatible("N001", "missing-comma") is True


def test_compat_lenient_default_when_unknown():
    # unknown codes fall through to a lenient match (any-vs-any) so an
    # overlapping flag is not penalised purely for a category we can't map.
    assert _categories_compatible("MYSTERY_CODE", "wording") is True


def test_compat_is_symmetric_enough_for_dataset_native_categories():
    # when both sides are dataset-native (no Greynir code), lenient -> True
    assert _categories_compatible("nonword", "nonword") is True


# ---- compute_precision_recall --------------------------------------------


def test_pr_perfect_match():
    anns = [_ann("Hann fOr heim.", [_err("nonword", 5, 8)])]
    flags = {"Hann fOr heim.": [_flag("S004", 5, 8)]}
    res = compute_precision_recall(anns, flags)
    assert res["tp"] == 1
    assert res["fp"] == 0
    assert res["fn"] == 0
    assert res["precision"] == 1.0
    assert res["recall"] == 1.0
    assert res["f1"] == 1.0


def test_pr_false_positive_on_clean_overlap_region():
    # a flag with no overlapping gold error is a FP
    anns = [_ann("Allt er í lagi.", [])]
    flags = {"Allt er í lagi.": [_flag("S004", 0, 4)]}
    res = compute_precision_recall(anns, flags)
    assert res["tp"] == 0
    assert res["fp"] == 1
    assert res["fn"] == 0
    assert res["precision"] == 0.0
    assert res["recall"] == 0.0  # no gold errors, recall defined as 0


def test_pr_false_negative_when_error_unflagged():
    anns = [_ann("Hann fOr heim.", [_err("nonword", 5, 8)])]
    flags = {"Hann fOr heim.": []}
    res = compute_precision_recall(anns, flags)
    assert res["tp"] == 0
    assert res["fp"] == 0
    assert res["fn"] == 1
    assert res["recall"] == 0.0


def test_pr_overlap_but_incompatible_category_is_not_tp():
    # flag overlaps the gold span but the categories are incompatible:
    # a Greynir spelling code over a grammar-only error.
    anns = [_ann("x", [_err("agreement", 0, 1)])]
    # S004 is spelling; agreement is grammar -> not compatible
    flags = {"x": [_flag("S004", 0, 1)]}
    res = compute_precision_recall(anns, flags)
    assert res["tp"] == 0
    assert res["fp"] == 1
    assert res["fn"] == 1


def test_pr_one_flag_matches_one_of_two_errors():
    anns = [_ann("abcdefghij", [_err("nonword", 0, 2), _err("wording", 5, 8)])]
    flags = {"abcdefghij": [_flag("S004", 0, 2)]}
    res = compute_precision_recall(anns, flags)
    assert res["tp"] == 1
    assert res["fp"] == 0
    assert res["fn"] == 1  # the wording error went unflagged
    assert res["precision"] == 1.0
    assert abs(res["recall"] - 0.5) < 1e-9


def test_pr_f1_harmonic_mean():
    # 1 tp, 1 fp, 1 fn -> precision 0.5, recall 0.5, f1 0.5
    anns = [
        _ann("aaaa", [_err("nonword", 0, 1)]),
        _ann("bbbb", []),
        _ann("cccc", [_err("nonword", 0, 1)]),
    ]
    flags = {
        "aaaa": [_flag("S004", 0, 1)],  # tp
        "bbbb": [_flag("S004", 0, 1)],  # fp
        "cccc": [],  # fn
    }
    res = compute_precision_recall(anns, flags)
    assert res["tp"] == 1 and res["fp"] == 1 and res["fn"] == 1
    assert abs(res["precision"] - 0.5) < 1e-9
    assert abs(res["recall"] - 0.5) < 1e-9
    assert abs(res["f1"] - 0.5) < 1e-9


def test_pr_two_flags_one_error_counts_one_tp_one_fp():
    # only one flag can claim a gold error; the second overlapping flag is a FP
    anns = [_ann("abcdef", [_err("nonword", 0, 3)])]
    flags = {"abcdef": [_flag("S004", 0, 2), _flag("S004", 1, 3)]}
    res = compute_precision_recall(anns, flags)
    assert res["tp"] == 1
    assert res["fp"] == 1
    assert res["fn"] == 0


def test_pr_empty_inputs():
    res = compute_precision_recall([], {})
    assert res["tp"] == 0 and res["fp"] == 0 and res["fn"] == 0
    assert res["precision"] == 0.0
    assert res["recall"] == 0.0
    assert res["f1"] == 0.0


# ---- compute_inflection_accuracy -----------------------------------------


def _infl(lemma, number, case, inflected):
    return {
        "lemma": lemma,
        "number": number,
        "case": case,
        "tag": f"{number}|{case}",
        "inflected": inflected,
        "category": "easy",
    }


def test_inflection_accuracy_overall_and_by_case():
    gold = [
        _infl("góður hestur", "et", "nf", "góður hestur"),
        _infl("góður hestur", "et", "þf", "góðan hest"),
        _infl("góður hestur", "ft", "þf", "góða hesta"),
        _infl("góður hestur", "ft", "ef", "góðra hesta"),
    ]
    # predictions: get nf right, et-þf right, ft-þf WRONG (accusative plural),
    # ft-ef right
    preds = {
        ("góður hestur", "et", "nf"): "góður hestur",
        ("góður hestur", "et", "þf"): "góðan hest",
        ("góður hestur", "ft", "þf"): "góða hestar",  # wrong (acc-plural slip)
        ("góður hestur", "ft", "ef"): "góðra hesta",
    }
    res = compute_inflection_accuracy(preds, gold)
    assert res["n"] == 4
    assert res["n_correct"] == 3
    assert abs(res["accuracy"] - 0.75) < 1e-9
    # per-case breakdown: accusative (þf) is 1/2
    by_case = res["by_case"]
    assert by_case["þf"]["n"] == 2
    assert by_case["þf"]["n_correct"] == 1
    assert abs(by_case["þf"]["accuracy"] - 0.5) < 1e-9
    # accusative-plural specifically is the slip
    assert "þf|ft" in res["by_tag"]
    assert res["by_tag"]["þf|ft"]["accuracy"] == 0.0


def test_inflection_accuracy_missing_prediction_counts_wrong():
    gold = [_infl("x", "et", "nf", "x")]
    preds = {}  # nothing predicted
    res = compute_inflection_accuracy(preds, gold)
    assert res["n"] == 1
    assert res["n_correct"] == 0
    assert res["accuracy"] == 0.0


def test_inflection_accuracy_empty():
    res = compute_inflection_accuracy({}, [])
    assert res["n"] == 0
    assert res["accuracy"] == 0.0
    assert res["by_case"] == {}
