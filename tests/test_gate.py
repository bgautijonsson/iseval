import pytest

from iseval.gate import compare_to_baseline, DEFAULT_TOLERANCES


def _base(fp=0.40, prec=0.22, rec=0.23, f1=0.225, det=0.67, voice=0):
    return {
        "fp_rate": fp,
        "voice": {"total_flagged": voice},
        "datasets": {
            "iceerrorcorpus": {"precision_recall": {"precision": prec, "recall": rec, "f1": f1}},
            "gec": {"detection": {"detection_recall": det}},
        },
    }


def test_identical_passes():
    r = compare_to_baseline(_base(), _base())
    assert r.passed
    assert {c.metric for c in r.checks} >= {"fp_rate", "voice.total_flagged"}


def test_fp_rate_rise_within_band_passes():
    r = compare_to_baseline(_base(fp=0.44), _base(fp=0.40))  # +0.04 <= +0.05
    assert r.passed


def test_fp_rate_rise_beyond_band_fails():
    r = compare_to_baseline(_base(fp=0.47), _base(fp=0.40))  # +0.07 > +0.05
    assert not r.passed
    bad = [c for c in r.checks if c.metric == "fp_rate"][0]
    assert not bad.passed


def test_recall_drop_beyond_band_fails():
    r = compare_to_baseline(_base(rec=0.20), _base(rec=0.23))  # -0.03 < -0.02
    assert not r.passed


def test_new_voice_flag_fails():
    r = compare_to_baseline(_base(voice=1), _base(voice=0))  # tol 0
    assert not r.passed


def test_metric_absent_from_current_is_skipped_not_failed():
    current = {"fp_rate": 0.40}  # no datasets / no voice
    r = compare_to_baseline(current, _base())
    assert r.passed
    assert "datasets.iceerrorcorpus.precision_recall.recall" in r.skipped


def test_gate_config_override_tightens_band():
    tol = {"fp_rate": {"tol": 0.0}}
    r = compare_to_baseline(_base(fp=0.41), _base(fp=0.40), tolerances=tol)
    assert not r.passed


def test_missing_required_metric_fails_not_passes():
    current = {"datasets": {"iceerrorcorpus": {"precision_recall": {"precision": 0.22, "recall": 0.23, "f1": 0.225}}}}
    r = compare_to_baseline(current, _base())  # fp_rate absent from current
    assert not r.passed
    assert "fp_rate" in r.missing_required


def test_required_override_empty_allows_vacuous_only_if_explicit():
    # With no required metrics, an all-skipped run passes (explicit opt-out).
    r = compare_to_baseline({"n_goldens": 5}, _base(), required=())
    assert r.passed


def test_bad_direction_rejected():
    with pytest.raises(SystemExit):
        compare_to_baseline(_base(), _base(), tolerances={"fp_rate": {"direction": "smaller"}})


def test_partial_cfg_for_unknown_metric_rejected():
    with pytest.raises(SystemExit):
        compare_to_baseline(_base(), _base(), tolerances={"new_metric": {"tol": 0.1}})
