"""End-to-end test of the run flow with a fake in-test adapter.

A real adapter lives in each product repo; here we register a fake module on
sys.modules so run_eval can import it by spec.
"""

from __future__ import annotations

import sys
import types

import pytest

from iseval.adapter import PipelineAdapter
from iseval.baseline import read_baseline
from iseval.models import PipelineFlag
from iseval.run_eval import build_parser, run


class FakeAdapter:
    """Flags the substring 'BAD' wherever it appears; clean otherwise."""

    product = "faketest"

    def flags_for_sentence(self, text: str) -> list[PipelineFlag]:
        flags = []
        start = text.find("BAD")
        if start != -1:
            flags.append(
                PipelineFlag(
                    category="spelling",
                    start=start,
                    end=start + 3,
                    message="found BAD",
                    layer="fake",
                )
            )
        return flags


def test_fake_adapter_satisfies_protocol():
    assert isinstance(FakeAdapter(), PipelineAdapter)


@pytest.fixture
def fake_module():
    mod = types.ModuleType("iseval_fake_adapter_mod")
    mod.FakeAdapter = FakeAdapter
    mod.__file__ = __file__
    sys.modules["iseval_fake_adapter_mod"] = mod
    yield "iseval_fake_adapter_mod:FakeAdapter"
    del sys.modules["iseval_fake_adapter_mod"]


def test_run_writes_baseline_and_computes_fp_rate(tmp_path, fake_module):
    golden_dir = tmp_path / "golden"
    golden_dir.mkdir()
    (golden_dir / "g.md").write_text(
        "Þetta er góð setning.\nÞessi er líka BAD setning.\nGóð aftur.\n",
        encoding="utf-8",
    )
    out = tmp_path / "baseline.json"

    parser = build_parser()
    args = parser.parse_args(
        [
            "run",
            "--product",
            "faketest",
            "--family",
            "correction",
            "--adapter",
            fake_module,
            "--golden",
            str(golden_dir),
            "--out",
            str(out),
        ]
    )
    baseline = run(args)

    # 3 goldens, 1 flagged -> fp_rate 1/3
    assert baseline["metrics"]["n_goldens"] == 3
    assert baseline["metrics"]["n_flagged_goldens"] == 1
    assert abs(baseline["metrics"]["fp_rate"] - (1 / 3)) < 1e-9
    assert baseline["product"] == "faketest"
    assert baseline["family"] == "correction"

    # baseline.json on disk round-trips and preserves Icelandic verbatim.
    on_disk = read_baseline(out)
    assert on_disk["metrics"]["n_flagged_goldens"] == 1
    assert on_disk["flagged_examples"][0]["sentence"] == "Þessi er líka BAD setning."
    # the raw bytes must contain the unescaped Icelandic char, not \uXXXX
    raw = out.read_text(encoding="utf-8")
    assert "Þessi" in raw


def test_run_rejects_non_correction_family(tmp_path, fake_module):
    golden_dir = tmp_path / "golden"
    golden_dir.mkdir()
    (golden_dir / "g.md").write_text("Setning.\n", encoding="utf-8")

    # argparse restricts --family to correction, so construct args manually.
    import argparse

    args = argparse.Namespace(
        product="x",
        family="naturalness",
        adapter=fake_module,
        golden=str(golden_dir),
        out=str(tmp_path / "b.json"),
    )
    with pytest.raises(SystemExit):
        run(args)
