import json
from pathlib import Path

from iseval.run_eval import main

ADAPTER = "fake_adapters:CleanAdapter"  # flags nothing -> fp_rate 0
DIRTY = "fake_adapters:DirtyAdapter"    # flags every sentence -> fp_rate 1.0


def _write_goldens(tmp_path: Path) -> Path:
    g = tmp_path / "golden"
    g.mkdir()
    (g / "g.md").write_text("Þetta er góð setning.\nÖnnur góð setning hér.\n", encoding="utf-8")
    return g


def test_gate_passes_when_current_matches_baseline(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parent / "fixtures"))
    golden = _write_goldens(tmp_path)
    base = tmp_path / "baseline.json"
    assert main(["run", "--product", "x", "--family", "correction",
                 "--adapter", ADAPTER, "--golden", str(golden), "--out", str(base)]) == 0
    rc = main(["gate", "--product", "x", "--family", "correction",
               "--adapter", ADAPTER, "--golden", str(golden), "--baseline", str(base)])
    assert rc == 0


def test_gate_fails_when_fp_rate_regresses(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parent / "fixtures"))
    golden = _write_goldens(tmp_path)
    base = tmp_path / "baseline.json"
    main(["run", "--product", "x", "--family", "correction",
          "--adapter", ADAPTER, "--golden", str(golden), "--out", str(base)])
    rc = main(["gate", "--product", "x", "--family", "correction",
               "--adapter", DIRTY, "--golden", str(golden), "--baseline", str(base)])
    assert rc == 1
