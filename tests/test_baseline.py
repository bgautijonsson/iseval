"""Tests for baseline write/read with stable key order."""

from __future__ import annotations

import json

from iseval.baseline import read_baseline, write_baseline


def test_stable_key_order(tmp_path):
    out = tmp_path / "b.json"
    # Intentionally scrambled input order.
    baseline = {
        "flagged_examples": [],
        "metrics": {"fp_rate": 0.0},
        "product": "esbvaktin",
        "schema_version": 1,
        "family": "correction",
        "n_goldens": 10,
        "generated_at": "2026-06-08T00:00:00+00:00",
        "pipeline_git_sha": "abc123",
    }
    write_baseline(out, baseline)
    keys = list(json.loads(out.read_text(encoding="utf-8")).keys())
    assert keys == [
        "schema_version",
        "product",
        "family",
        "generated_at",
        "pipeline_git_sha",
        "n_goldens",
        "metrics",
        "flagged_examples",
    ]


def test_icelandic_written_unescaped(tmp_path):
    out = tmp_path / "b.json"
    baseline = {
        "schema_version": 1,
        "product": "esbvaktin",
        "family": "correction",
        "flagged_examples": [{"sentence": "Þjóðaratkvæðagreiðsla um aðild."}],
    }
    write_baseline(out, baseline)
    raw = out.read_text(encoding="utf-8")
    assert "Þjóðaratkvæðagreiðsla" in raw
    assert "\\u" not in raw


def test_round_trip(tmp_path):
    out = tmp_path / "b.json"
    baseline = {"schema_version": 1, "product": "x", "metrics": {"fp_rate": 0.25}}
    write_baseline(out, baseline)
    assert read_baseline(out)["metrics"]["fp_rate"] == 0.25
