"""Phase 1 run_eval integration: --dataset adds precision/recall + inflection.

The fp_rate-on-goldens path MUST keep working unchanged (Phase 0 regression
guard lives in test_run_eval.py); here we test the additive dataset metrics.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from iseval.models import PipelineFlag
from iseval.run_eval import build_parser, run

FIX = Path(__file__).resolve().parent / "fixtures"


class IecAwareAdapter:
    """Flags the substring 'fOr' (a known nonword) wherever it appears.

    Also exposes ``inflect`` so the inflection metric path is exercised. It
    "knows" the singular accusative but gets the accusative-plural wrong, to
    prove the per-case breakdown surfaces the slip.
    """

    product = "faketest"

    def flags_for_sentence(self, text: str) -> list[PipelineFlag]:
        flags = []
        idx = text.find("fOr")
        if idx != -1:
            flags.append(
                PipelineFlag(
                    category="S004",
                    start=idx,
                    end=idx + 3,
                    message="nonword fOr",
                    layer="greynir",
                )
            )
        return flags

    def inflect(self, lemma: str, number: str, case: str) -> str:
        table = {
            ("góður hestur", "et", "nf"): "góður hestur",
            ("góður hestur", "et", "þf"): "góðan hest",
            ("góður hestur", "ft", "þf"): "góða hestar",  # WRONG (acc-plural)
            ("góður hestur", "ft", "ef"): "góðra hesta",
        }
        return table.get((lemma, number, case), "")


@pytest.fixture
def iec_module():
    mod = types.ModuleType("iseval_iec_adapter_mod")
    mod.IecAwareAdapter = IecAwareAdapter
    mod.__file__ = __file__
    sys.modules["iseval_iec_adapter_mod"] = mod
    yield "iseval_iec_adapter_mod:IecAwareAdapter"
    del sys.modules["iseval_iec_adapter_mod"]


def _golden(tmp_path):
    d = tmp_path / "golden"
    d.mkdir()
    (d / "g.md").write_text("Allt er í lagi.\n", encoding="utf-8")
    return d


def test_dataset_iceerrorcorpus_adds_precision_recall(tmp_path, iec_module):
    golden = _golden(tmp_path)
    out = tmp_path / "baseline.json"
    parser = build_parser()
    args = parser.parse_args(
        [
            "run",
            "--product", "faketest",
            "--family", "correction",
            "--adapter", iec_module,
            "--golden", str(golden),
            "--out", str(out),
            "--dataset", f"iceerrorcorpus:{FIX / 'iec_mini.xml'}",
            "--sample", "100",
        ]
    )
    baseline = run(args)

    # fp_rate path still present and intact
    assert "fp_rate" in baseline["metrics"]
    assert baseline["metrics"]["n_goldens"] == 1

    # dataset metrics nested under metrics.datasets.iceerrorcorpus
    ds = baseline["metrics"]["datasets"]["iceerrorcorpus"]
    pr = ds["precision_recall"]
    # the adapter flags 'fOr' (the nonword in s2) -> 1 tp; the other gold errors
    # (double-punctuation, comma4period) go unflagged -> fn.
    assert pr["tp"] == 1
    assert pr["fp"] == 0
    assert pr["fn"] >= 1
    assert ds["n_sampled"] == 3  # the fixture has 3 sentences (<= sample cap)


def test_dataset_inflection_adds_accuracy(tmp_path, iec_module):
    golden = _golden(tmp_path)
    out = tmp_path / "baseline.json"
    parser = build_parser()
    args = parser.parse_args(
        [
            "run",
            "--product", "faketest",
            "--family", "correction",
            "--adapter", iec_module,
            "--golden", str(golden),
            "--out", str(out),
            "--dataset", f"inflection:{FIX / 'infl_mini.jsonl'}",
            "--sample", "100",
        ]
    )
    baseline = run(args)
    ds = baseline["metrics"]["datasets"]["inflection"]
    acc = ds["inflection_accuracy"]
    assert acc["n"] == 4
    assert acc["n_correct"] == 3  # acc-plural wrong
    # accusative-plural slip is visible
    assert acc["by_tag"]["þf|ft"]["accuracy"] == 0.0
    assert acc["by_case"]["þf"]["n"] == 2


def test_sample_cap_bounds_n_sampled(tmp_path, iec_module):
    golden = _golden(tmp_path)
    out = tmp_path / "baseline.json"
    parser = build_parser()
    args = parser.parse_args(
        [
            "run",
            "--product", "faketest",
            "--family", "correction",
            "--adapter", iec_module,
            "--golden", str(golden),
            "--out", str(out),
            "--dataset", f"iceerrorcorpus:{FIX / 'iec_mini.xml'}",
            "--sample", "2",  # cap below the 3 available sentences
        ]
    )
    baseline = run(args)
    ds = baseline["metrics"]["datasets"]["iceerrorcorpus"]
    assert ds["n_sampled"] == 2
    assert ds["n_available"] == 3


def test_no_dataset_means_no_datasets_block(tmp_path, iec_module):
    """Phase 0 behaviour: without --dataset there is no datasets key."""
    golden = _golden(tmp_path)
    out = tmp_path / "baseline.json"
    parser = build_parser()
    args = parser.parse_args(
        [
            "run",
            "--product", "faketest",
            "--family", "correction",
            "--adapter", iec_module,
            "--golden", str(golden),
            "--out", str(out),
        ]
    )
    baseline = run(args)
    assert "datasets" not in baseline["metrics"]
    # fp_rate unchanged
    assert baseline["metrics"]["fp_rate"] == 0.0


def test_inflection_without_adapter_support_is_skipped(tmp_path):
    """An adapter lacking inflect() yields a documented skip, not a crash."""

    class NoInflectAdapter:
        product = "faketest"

        def flags_for_sentence(self, text: str) -> list[PipelineFlag]:
            return []

    mod = types.ModuleType("iseval_noinflect_mod")
    mod.NoInflectAdapter = NoInflectAdapter
    mod.__file__ = __file__
    sys.modules["iseval_noinflect_mod"] = mod
    try:
        golden = _golden(tmp_path)
        out = tmp_path / "baseline.json"
        parser = build_parser()
        args = parser.parse_args(
            [
                "run",
                "--product", "faketest",
                "--family", "correction",
                "--adapter", "iseval_noinflect_mod:NoInflectAdapter",
                "--golden", str(golden),
                "--out", str(out),
                "--dataset", f"inflection:{FIX / 'infl_mini.jsonl'}",
            ]
        )
        baseline = run(args)
        ds = baseline["metrics"]["datasets"]["inflection"]
        assert ds.get("skipped") is True
        assert "inflect" in ds.get("reason", "")
    finally:
        del sys.modules["iseval_noinflect_mod"]
