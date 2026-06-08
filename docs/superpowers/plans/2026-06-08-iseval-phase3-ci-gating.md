# iseval Phase 3 — CI Gating Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the committed `baseline.json` numbers (iseval Phases 0–1) into an *enforced* CI gate, so no change to esbvaktin or althingi can silently make the Icelandic correction pipeline noisier or less accurate.

**Architecture:** Add one new `iseval gate` subcommand that re-runs the eval, compares fresh metrics against the committed baseline with per-metric tolerance bands, and exits non-zero on regression. Publish iseval as a **public** GitHub repo so the two consumers can pin it as a git-ref dependency, then add a per-repo GitHub Actions `icelandic-eval` job. The gate checks *whatever gated metrics the fresh run computed* — so the same command serves the per-push gate (`fp_rate` + `voice`, golden-only, no downloads) and a nightly corpus gate (also IceErrorCorpus/gec, which need the gitignored datasets fetched).

**Tech Stack:** Python ≥3.11 (iseval pure-stdlib), `argparse`, `pytest`, GitHub Actions, `astral-sh/setup-uv`, uv git-ref dependencies. No LLM, no API key — every family in this plan is deterministic and free.

---

## Decisions locked (from the user, 2026-06-08)

1. **iseval remote = PUBLIC** (`github.com/bgautijonsson/iseval`). iseval holds no secrets — datasets are gitignored, goldens live in the consumer repos. Public removes the cross-repo CI-auth problem (`GITHUB_TOKEN` can't clone a *different* private repo). This intentionally overrides the standing "always `--private`" rule for this one generic harness.
2. **Per-push gate = goldens-only** (`fp_rate` + `voice` tier-A over the committed golden banks; no dataset download). **Corpus families** (IceErrorCorpus precision/recall, gec detection) run in a **nightly** job that fetches the corpora.

## Context the engineer needs (zero-assumed)

- **iseval lives at `~/iseval`**, package `src/iseval/`, version `0.2.0`, branch `master`, **no remote yet**, working tree clean. Entry point `iseval = "iseval.run_eval:main"`. Pure stdlib (`dependencies = []`). Tests: `uv run --group dev python -m pytest -q`.
- **The single existing subcommand is `run`** (`src/iseval/run_eval.py`). It loads an adapter, runs it over golden sentences, computes `fp_rate` (+ optional `--dataset` metrics), writes `baseline.json`, prints a summary, returns the baseline dict. **There is no gate/compare/non-zero-exit logic anywhere yet.** `main()` currently does `args.func(args); return 0` — it ignores the func's return value.
- **`compute_fp_rate_on_goldens(annotations, flags_by_text)`** returns `{"n_goldens","n_flagged_goldens","n_flags_total","fp_rate"}`. **`compute_precision_recall`** returns `{"precision","recall","f1","tp","fp","fn"}`. Both in `src/iseval/metrics.py`.
- **`baseline.json` top-level keys** (fixed order, see `src/iseval/baseline.py`): `schema_version, product, family, generated_at, pipeline_git_sha, n_goldens, metrics, flagged_examples`. The gated numbers live under `metrics` (`metrics.fp_rate`, `metrics.datasets.iceerrorcorpus.precision_recall.*`, `metrics.datasets.gec.detection.detection_recall`, and — after Task 8 — `metrics.voice.total_flagged`). `write_baseline`/`read_baseline` use `ensure_ascii=False` for Icelandic text.
- **iseval does NOT currently compute the voice family.** `grep -rni voice src/` returns nothing. The `voice` block in each consumer baseline was produced *consumer-side* by the prior session and merged in. Promoting voice to a first-class iseval family (Task 7–8) is required before it can be gated, and is real scope the design's "~300 LOC" estimate omitted.
- **The PipelineAdapter Protocol** (`src/iseval/adapter.py`) requires `product: str` and `flags_for_sentence(text) -> list[PipelineFlag]`. `inflect()` is optional. We add an optional `voice_checks(texts) -> dict[str,int]` in Task 7.
- **Consumers:**
  - `esbvaktin` — branch `pipeline-optimisation`, remote `github.com/bgautijonsson/esbvaktin`, `requires-python>=3.12`. Adapter `eval/iseval_adapter.py::EsbvaktinAdapter`, goldens `eval/golden/` (81 sentences, committed), baseline `eval/baseline.json` (`fp_rate 0.41975…`). Correction deps are in the `icelandic` extra (`reynir-correct` etc.). CI `.github/workflows/ci.yml` has `lint` + `test` (postgres service) jobs, triggered on push/PR to `main` + Monday cron. `eval/` is an importable package (`eval/__init__.py` present).
  - `althingi` — branch `feat/pipeline-optimisation`, remote `github.com/bgautijonsson/althingi`, `requires-python>=3.11`, uv **workspace** (root `althingi-tests`; members `althingi-mcp`, `althingi-content`). Adapter `eval/iseval_adapter.py::AlthingiAdapter`, goldens `eval/golden/` (99 sentences), baseline `eval/baseline.json` (`fp_rate 0.34343…`). `reynir-correct` is a *core* dep of `althingi-content` (not optional). Voice fn at `althingi-content/corrections/naturalness.py`. CI `.github/workflows/ci.yml` has `test` (`uv sync` + `pytest tests/ -x`) + advisory `lint`, on push/PR to `main`.
  - **Both** `run_heuristic_checks(sentences: list[tuple[str,int]]) -> dict[str, list[dict]]` — takes `(sentence_text, line_number)` pairs, returns a dict keyed by check name (`monotonous_openings, hedging, missing_icelandic_chars, overformal_register`) → list of flagged items. Per-check count = `len(list)`.
- **Datasets:** `~/iseval/scripts/eval_fetch_datasets` (executable) clones the corpora into the gitignored `~/iseval/data/` — already present locally (`iceErrorCorpus`, `gec-test-set`, `icelandic-inflection-all-flat`). The wheel ships only `src/iseval` (`[tool.hatch.build.targets.wheel] packages = ["src/iseval"]`), so `scripts/` is NOT installed — the nightly job gets the fetch script via a **second checkout of the public iseval repo**, not via the installed package.

---

## File structure (what this plan creates / modifies)

**iseval (`~/iseval`)**
- Create: `src/iseval/gate.py` — tolerance registry + `compare_to_baseline()` + `GateReport`.
- Create: `tests/test_gate.py`, `tests/test_run_eval_gate.py`, `tests/test_metrics_voice.py`.
- Modify: `src/iseval/run_eval.py` — extract `_evaluate()`; add `gate` subcommand; honour func return codes in `main()`; wire voice into `_evaluate()`.
- Modify: `src/iseval/metrics.py` — add `compute_voice_counts()`.
- Modify: `src/iseval/adapter.py` — document optional `voice_checks()`.
- Modify: `src/iseval/__init__.py` — export new public symbols.
- Modify: `pyproject.toml` — version bumps (`0.3.0` after gate, `0.4.0` after voice).
- Modify: `README.md` — document `iseval gate`, the re-baseline rule, the public install.

**esbvaktin (`~/esbvaktin`)**
- Modify: `pyproject.toml` — add `eval` extra pinning iseval git-ref.
- Modify: `eval/iseval_adapter.py` — add `voice_checks()`.
- Modify: `eval/baseline.json` — regenerate with iseval-computed voice (Task 8).
- Create: `eval/gate.json` — tolerance policy.
- Modify: `.github/workflows/ci.yml` — add `icelandic-eval` (per-push) + `icelandic-eval-nightly` jobs.
- Modify: `CLAUDE.md` — add an Eval / re-baseline section.

**althingi (`~/althingi`)** — mirror of esbvaktin:
- Modify: `pyproject.toml` (root) — add iseval git-ref to an `eval` dependency group.
- Modify: `eval/iseval_adapter.py` — add `voice_checks()`.
- Modify: `eval/baseline.json` — regenerate.
- Create: `eval/gate.json`.
- Modify: `.github/workflows/ci.yml` — add the two eval jobs.
- Modify: `CLAUDE.md` — Eval / re-baseline section.

---

## The unifying gate design (read before Task 2)

`iseval gate` computes a fresh `metrics` dict (the *current* run) using the **same** `_evaluate()` the `run` command uses, then compares it against the committed baseline's `metrics`. For each entry in the tolerance table it digs the dotted metric path out of *both* dicts:

- If the metric is **absent from the current run** (e.g. corpus families when `--dataset` wasn't passed) → **skipped**, not failed.
- `direction: "lower_better"` (`fp_rate`, `voice.total_flagged`) → fail if `current > baseline + tol`.
- `direction: "higher_better"` (`precision`, `recall`, `f1`, `detection_recall`) → fail if `current < baseline - tol`.

So the per-push job runs `iseval gate` with **no** `--dataset` (only `fp_rate` + `voice` exist → only they gate), and the nightly job runs `iseval gate --dataset iceerrorcorpus:… --dataset gec:…` (corpus metrics now exist → they gate too). One command, one tolerance file.

Default tolerances (built into iseval, overridable per-repo via `eval/gate.json`): `fp_rate +0.05`, `voice.total_flagged +0` (any new voice flag on goldens is a regression), corpus families `-0.02`. A 1e-9 epsilon absorbs float noise; the deterministic families are exactly reproducible under the uv lockfile, so these bands mainly allow *intentional* drift, which is handled by the re-baseline rule (Task 11).

---

## MILESTONE A — iseval `gate` core (the per-push `fp_rate` gate)

### Task 1: Extract a reusable `_evaluate()` from `run()`

**Files:**
- Modify: `~/iseval/src/iseval/run_eval.py`
- Test: `~/iseval/tests/test_run_eval.py` (existing — must stay green)

- [ ] **Step 1: Run the existing suite to confirm green baseline**

Run: `cd ~/iseval && uv run --group dev python -m pytest -q`
Expected: PASS (Phase 0 + Phase 1 tests all pass).

- [ ] **Step 2: Add `_evaluate()` and call it from `run()`**

In `src/iseval/run_eval.py`, add this function just above `def run(`:

```python
def _evaluate(
    adapter: PipelineAdapter,
    annotations: list,
    dataset_specs: list[str],
    sample: int,
) -> tuple[dict, dict[str, list[PipelineFlag]]]:
    """Compute the metrics block for an adapter over goldens (+ optional datasets).

    Shared by ``run`` (which wraps it into baseline.json) and ``gate`` (which
    compares it to a committed baseline). Returns (metrics, flags_by_text) so the
    caller can also build flagged_examples without re-running the adapter.
    """
    flags_by_text: dict[str, list[PipelineFlag]] = {}
    for ann in annotations:
        flags_by_text[ann.text] = list(adapter.flags_for_sentence(ann.text))

    metrics = compute_fp_rate_on_goldens(annotations, flags_by_text)
    if dataset_specs:
        metrics["datasets"] = _eval_datasets(adapter, dataset_specs, sample)
    return metrics, flags_by_text
```

Then replace the body of `run()` between loading `annotations` and building `flagged_examples` so it delegates. The new `run()` core becomes:

```python
    adapter = _load_adapter(args.adapter)

    golden_path = Path(args.golden).expanduser()
    annotations = load_golden_passages(golden_path)
    if not annotations:
        raise SystemExit(f"no golden sentences found under {golden_path}")

    dataset_specs = getattr(args, "dataset", None) or []
    sample = getattr(args, "sample", None) or DEFAULT_SAMPLE
    metrics, flags_by_text = _evaluate(adapter, annotations, dataset_specs, sample)

    # Collect the false positives for inspection.
    flagged_examples = []
    for ann in annotations:
        flags = flags_by_text.get(ann.text, [])
        if flags:
            flagged_examples.append(
                {
                    "sentence": ann.text,
                    "source": ann.source,
                    "flags": [_flag_to_dict(f) for f in flags],
                }
            )
```

(The rest of `run()` — building `baseline`, `write_baseline`, the prints, `return baseline` — is unchanged.)

- [ ] **Step 3: Run the suite to confirm the refactor is behaviour-preserving**

Run: `cd ~/iseval && uv run --group dev python -m pytest -q`
Expected: PASS (no test changes — `run` output is byte-identical).

- [ ] **Step 4: Commit**

```bash
cd ~/iseval && git add src/iseval/run_eval.py && \
git commit -m "refactor(iseval): extract _evaluate() shared by run + (coming) gate"
```

---

### Task 2: `gate.py` — tolerance registry + `compare_to_baseline()`

**Files:**
- Create: `~/iseval/src/iseval/gate.py`
- Test: `~/iseval/tests/test_gate.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_gate.py`:

```python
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
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd ~/iseval && uv run --group dev python -m pytest tests/test_gate.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'iseval.gate'`.

- [ ] **Step 3: Implement `gate.py`**

Create `src/iseval/gate.py`:

```python
"""Compare a fresh eval result against a committed baseline with tolerance bands.

The gate checks only metrics present in BOTH the fresh result and the baseline.
That is what lets one command serve both the per-push gate (fp_rate + voice; no
--dataset) and the nightly gate (also corpus families; with --dataset): the set
of checked metrics is exactly the set the fresh run computed.

Pure stdlib.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# metric dotted-path -> {"direction": "lower_better"|"higher_better", "tol": float}.
# lower_better: current must be <= baseline + tol.  higher_better: current must
# be >= baseline - tol.
DEFAULT_TOLERANCES: dict[str, dict] = {
    "fp_rate": {"direction": "lower_better", "tol": 0.05},
    "voice.total_flagged": {"direction": "lower_better", "tol": 0.0},
    "datasets.iceerrorcorpus.precision_recall.precision": {"direction": "higher_better", "tol": 0.02},
    "datasets.iceerrorcorpus.precision_recall.recall": {"direction": "higher_better", "tol": 0.02},
    "datasets.iceerrorcorpus.precision_recall.f1": {"direction": "higher_better", "tol": 0.02},
    "datasets.gec.detection.detection_recall": {"direction": "higher_better", "tol": 0.02},
}

_EPS = 1e-9


@dataclass
class MetricCheck:
    metric: str
    baseline: float
    current: float
    direction: str
    tol: float
    passed: bool

    @property
    def threshold(self) -> float:
        if self.direction == "lower_better":
            return self.baseline + self.tol
        return self.baseline - self.tol


@dataclass
class GateReport:
    checks: list[MetricCheck] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    @property
    def failures(self) -> list[MetricCheck]:
        return [c for c in self.checks if not c.passed]


def _dig(d: dict, dotted: str):
    cur = d
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _merge_tolerances(overrides: dict | None) -> dict[str, dict]:
    """Merge per-metric overrides over DEFAULT_TOLERANCES.

    An override may supply a partial cfg (e.g. just ``{"tol": 0.0}``); it is
    merged onto the default cfg for that metric. A metric not in the defaults
    must supply a full cfg (direction + tol).
    """
    merged = {k: dict(v) for k, v in DEFAULT_TOLERANCES.items()}
    for metric, cfg in (overrides or {}).items():
        base = merged.get(metric, {})
        merged[metric] = {**base, **cfg}
    return merged


def compare_to_baseline(
    current_metrics: dict,
    baseline_metrics: dict,
    tolerances: dict | None = None,
) -> GateReport:
    """Build a GateReport comparing current vs baseline metric blocks."""
    cfg_by_metric = _merge_tolerances(tolerances)
    report = GateReport()
    for metric, cfg in cfg_by_metric.items():
        cur = _dig(current_metrics, metric)
        base = _dig(baseline_metrics, metric)
        if cur is None or base is None:
            report.skipped.append(metric)
            continue
        direction = cfg["direction"]
        tol = float(cfg["tol"])
        if direction == "lower_better":
            passed = float(cur) <= float(base) + tol + _EPS
        else:
            passed = float(cur) >= float(base) - tol - _EPS
        report.checks.append(
            MetricCheck(metric, float(base), float(cur), direction, tol, passed)
        )
    return report
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd ~/iseval && uv run --group dev python -m pytest tests/test_gate.py -q`
Expected: PASS (7 passed).

- [ ] **Step 5: Commit**

```bash
cd ~/iseval && git add src/iseval/gate.py tests/test_gate.py && \
git commit -m "feat(iseval): gate.py — tolerance-band comparison of run vs baseline"
```

---

### Task 3: `iseval gate` subcommand

**Files:**
- Modify: `~/iseval/src/iseval/run_eval.py`
- Modify: `~/iseval/src/iseval/__init__.py`
- Test: `~/iseval/tests/test_run_eval_gate.py`

- [ ] **Step 1: Write the failing integration test**

Create `tests/test_run_eval_gate.py`:

```python
import json
from pathlib import Path

from iseval.run_eval import main

# A fake adapter module is importable from the tests dir via the conftest path.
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
    # Gate the same clean adapter against its own baseline -> pass (exit 0).
    rc = main(["gate", "--product", "x", "--family", "correction",
               "--adapter", ADAPTER, "--golden", str(golden), "--baseline", str(base)])
    assert rc == 0


def test_gate_fails_when_fp_rate_regresses(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parent / "fixtures"))
    golden = _write_goldens(tmp_path)
    base = tmp_path / "baseline.json"
    main(["run", "--product", "x", "--family", "correction",
          "--adapter", ADAPTER, "--golden", str(golden), "--out", str(base)])
    # Gate a DIRTY adapter (fp_rate 1.0) against the clean baseline (0.0) -> fail.
    rc = main(["gate", "--product", "x", "--family", "correction",
               "--adapter", DIRTY, "--golden", str(golden), "--baseline", str(base)])
    assert rc == 1
```

Create the fixture adapter `tests/fixtures/fake_adapters.py`:

```python
from iseval.models import PipelineFlag


class CleanAdapter:
    product = "x"

    def flags_for_sentence(self, text: str) -> list[PipelineFlag]:
        return []


class DirtyAdapter:
    product = "x"

    def flags_for_sentence(self, text: str) -> list[PipelineFlag]:
        return [PipelineFlag(category="X", start=0, end=0, message="x", layer="test")]
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd ~/iseval && uv run --group dev python -m pytest tests/test_run_eval_gate.py -q`
Expected: FAIL — `invalid choice: 'gate'` (argparse rejects the unknown subcommand).

- [ ] **Step 3: Implement the `gate` subcommand**

In `src/iseval/run_eval.py`, add imports near the top:

```python
import json
from iseval.baseline import SCHEMA_VERSION, read_baseline, write_baseline
from iseval.gate import compare_to_baseline
```

(Adjust the existing `from iseval.baseline import SCHEMA_VERSION, write_baseline` line to include `read_baseline`.)

Add the gate handler and a tolerance loader above `build_parser`:

```python
def _load_gate_config(path: str | None) -> dict | None:
    """Load a per-repo tolerance override file (JSON: metric -> partial cfg)."""
    if not path:
        return None
    p = Path(path).expanduser()
    if not p.exists():
        raise SystemExit(f"--gate-config not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _print_gate_report(report, product: str) -> None:
    print(f"iseval gate — {product}")
    print(f"{'metric':<52} {'baseline':>10} {'current':>10} {'thresh':>10}  result")
    for c in report.checks:
        verdict = "PASS" if c.passed else "FAIL"
        print(
            f"{c.metric:<52} {c.baseline:>10.4f} {c.current:>10.4f} "
            f"{c.threshold:>10.4f}  {verdict}"
        )
    if report.skipped:
        print(f"(skipped — not computed this run: {', '.join(report.skipped)})")
    print("GATE: " + ("PASS" if report.passed else "FAIL"))


def gate(args: argparse.Namespace) -> int:
    """Re-run the eval and compare to a committed baseline. Exit 1 on regression."""
    if args.family != "correction":
        raise SystemExit(f"gate supports --family correction (got {args.family!r})")

    adapter = _load_adapter(args.adapter)
    golden_path = Path(args.golden).expanduser()
    annotations = load_golden_passages(golden_path)
    if not annotations:
        raise SystemExit(f"no golden sentences found under {golden_path}")

    dataset_specs = getattr(args, "dataset", None) or []
    sample = getattr(args, "sample", None) or DEFAULT_SAMPLE
    current, _ = _evaluate(adapter, annotations, dataset_specs, sample)

    baseline = read_baseline(Path(args.baseline).expanduser())
    tolerances = _load_gate_config(getattr(args, "gate_config", None))
    report = compare_to_baseline(current, baseline["metrics"], tolerances)

    product = args.product or getattr(adapter, "product", "unknown")
    _print_gate_report(report, product)
    return 0 if report.passed else 1
```

In `build_parser()`, after the `run_p.set_defaults(func=run)` line, register the gate subparser:

```python
    gate_p = sub.add_parser("gate", help="compare a fresh run to a committed baseline")
    gate_p.add_argument("--product", required=True, help="product name, e.g. esbvaktin")
    gate_p.add_argument("--family", required=True, choices=["correction"])
    gate_p.add_argument("--adapter", required=True, help="adapter spec 'module.path:ClassName'")
    gate_p.add_argument("--golden", required=True, help="golden markdown file or directory")
    gate_p.add_argument("--baseline", required=True, help="committed baseline.json to gate against")
    gate_p.add_argument("--gate-config", default=None, help="optional JSON of tolerance overrides")
    gate_p.add_argument("--dataset", action="append", default=None, metavar="NAME:PATH",
                        help="optional dataset to also score+gate (same form as 'run')")
    gate_p.add_argument("--sample", type=int, default=DEFAULT_SAMPLE)
    gate_p.set_defaults(func=gate)
```

Change `main()` to honour integer return codes (gate returns 1 on failure; run returns a dict):

```python
def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    result = args.func(args)
    return result if isinstance(result, int) else 0
```

- [ ] **Step 4: Run the gate + full suite**

Run: `cd ~/iseval && uv run --group dev python -m pytest -q`
Expected: PASS (all prior tests + the two new gate integration tests).

- [ ] **Step 5: Export the new public symbols**

In `src/iseval/__init__.py`, add to the exports:

```python
from iseval.gate import GateReport, MetricCheck, compare_to_baseline  # noqa: F401
```

- [ ] **Step 6: Commit**

```bash
cd ~/iseval && git add src/iseval/run_eval.py src/iseval/__init__.py \
  tests/test_run_eval_gate.py tests/fixtures/fake_adapters.py && \
git commit -m "feat(iseval): 'gate' subcommand — non-zero exit on metric regression"
```

---

### Task 4: Version bump 0.3.0 + README gate docs

**Files:**
- Modify: `~/iseval/pyproject.toml`
- Modify: `~/iseval/README.md`

- [ ] **Step 1: Bump version**

In `pyproject.toml`, change `version = "0.2.0"` → `version = "0.3.0"`.

- [ ] **Step 2: Document the gate in README**

Append a section to `README.md`:

````markdown
## Gating (CI)

`iseval gate` re-runs the eval and compares it to a committed `baseline.json`,
exiting non-zero if any gated metric regresses beyond its tolerance band:

```bash
python -m iseval gate \
    --product esbvaktin --family correction \
    --adapter eval.iseval_adapter:EsbvaktinAdapter \
    --golden eval/golden \
    --baseline eval/baseline.json \
    --gate-config eval/gate.json
```

Add `--dataset iceerrorcorpus:<path> --dataset gec:<path>` to also gate the
corpus families (these need the datasets fetched — see `scripts/eval_fetch_datasets`).
Only metrics present in the fresh run are gated, so the per-push job omits
`--dataset` (gates `fp_rate` + `voice`) and the nightly job includes it.

**Re-baseline rule:** if a change legitimately moves a number, re-run
`iseval run …` and commit the new `baseline.json` *in the same PR*, with the
delta explained in the commit message. The gate then passes against the new
reference.
````

- [ ] **Step 3: Run the suite once more, then commit**

Run: `cd ~/iseval && uv run --group dev python -m pytest -q`
Expected: PASS.

```bash
cd ~/iseval && git add pyproject.toml README.md && \
git commit -m "docs(iseval): document 'gate'; bump to v0.3.0"
```

---

## MILESTONE B — Publish iseval + pin it from the consumers

### Task 5: Create the PUBLIC GitHub repo and push (the one outward-facing action)

**Files:** none (git/gh operations on `~/iseval`).

> **Confirm with the user immediately before running Step 2** — this is the single outward-facing, hard-to-undo action in the plan. The user has pre-approved *public*; still announce it before creating.

- [ ] **Step 1: Sanity-check clean tree + green tests**

Run: `cd ~/iseval && git status --short && uv run --group dev python -m pytest -q`
Expected: clean tree, all tests pass.

- [ ] **Step 2: Create the public remote and push**

```bash
cd ~/iseval && gh repo create bgautijonsson/iseval --public --source=. --remote=origin \
  --description "Shared pure-stdlib Icelandic eval harness for the Metill estate (esbvaktin, althingi)." --push
```

- [ ] **Step 3: Tag v0.3.0 and push the tag**

```bash
cd ~/iseval && git tag v0.3.0 && git push origin v0.3.0
```

- [ ] **Step 4: Verify the remote**

Run: `cd ~/iseval && git remote -v && gh repo view bgautijonsson/iseval --json visibility,url -q '.visibility + " " + .url'`
Expected: `origin … github.com/bgautijonsson/iseval`, `PUBLIC https://github.com/bgautijonsson/iseval`.

---

### Task 6: Repoint esbvaktin to the pinned git-ref dependency

**Files:**
- Modify: `~/esbvaktin/pyproject.toml`

- [ ] **Step 1: Add an `eval` extra pinning iseval**

In `~/esbvaktin/pyproject.toml`, under `[project.optional-dependencies]`, add:

```toml
eval = [
    "iseval @ git+https://github.com/bgautijonsson/iseval.git@v0.3.0",
]
```

- [ ] **Step 2: Resolve + lock with the eval + icelandic extras**

Run: `cd ~/esbvaktin && uv sync --extra icelandic --extra eval --extra dev`
Expected: resolves; iseval installed from the git ref (replacing the editable path install).

- [ ] **Step 3: Smoke-test the gate locally against the committed baseline**

Run:
```bash
cd ~/esbvaktin && uv run --extra icelandic --extra eval python -m iseval gate \
  --product esbvaktin --family correction \
  --adapter eval.iseval_adapter:EsbvaktinAdapter \
  --golden eval/golden --baseline eval/baseline.json
```
Expected: prints the `fp_rate` row; `GATE: PASS` (current == committed baseline); exit 0.

- [ ] **Step 4: Commit**

```bash
cd ~/esbvaktin && git add pyproject.toml uv.lock && \
git commit -m "build(eval): pin iseval as a git-ref dep (v0.3.0); drop editable-path install"
```

---

### Task 7: Repoint althingi to the pinned git-ref dependency

**Files:**
- Modify: `~/althingi/pyproject.toml` (root `althingi-tests`)

- [ ] **Step 1: Add an `eval` dependency group pinning iseval**

In `~/althingi/pyproject.toml`, add (root has `[dependency-groups]`? if not, create it):

```toml
[dependency-groups]
eval = [
    "iseval @ git+https://github.com/bgautijonsson/iseval.git@v0.3.0",
]
```

- [ ] **Step 2: Resolve + lock**

Run: `cd ~/althingi && uv sync --group eval`
Expected: resolves; iseval installed from the git ref.

- [ ] **Step 3: Smoke-test the gate locally**

Run:
```bash
cd ~/althingi && uv run --group eval python -m iseval gate \
  --product althingi --family correction \
  --adapter eval.iseval_adapter:AlthingiAdapter \
  --golden eval/golden --baseline eval/baseline.json
```
Expected: `GATE: PASS`; exit 0.

- [ ] **Step 4: Commit**

```bash
cd ~/althingi && git add pyproject.toml uv.lock && \
git commit -m "build(eval): pin iseval as a git-ref dep (v0.3.0); drop editable-path install"
```

---

## MILESTONE C — Per-push CI gate (`fp_rate`) in both repos

### Task 8: esbvaktin per-push `icelandic-eval` job + gate.json

**Files:**
- Create: `~/esbvaktin/eval/gate.json`
- Modify: `~/esbvaktin/.github/workflows/ci.yml`

- [ ] **Step 1: Seed the tolerance policy (explicit, version-controlled)**

Create `~/esbvaktin/eval/gate.json` (generate via Python to keep it ASCII-clean):

```bash
cd ~/esbvaktin && uv run python - <<'PY'
import json
policy = {
    "fp_rate": {"direction": "lower_better", "tol": 0.05},
    "voice.total_flagged": {"direction": "lower_better", "tol": 0.0},
    "datasets.iceerrorcorpus.precision_recall.precision": {"direction": "higher_better", "tol": 0.02},
    "datasets.iceerrorcorpus.precision_recall.recall": {"direction": "higher_better", "tol": 0.02},
    "datasets.iceerrorcorpus.precision_recall.f1": {"direction": "higher_better", "tol": 0.02},
    "datasets.gec.detection.detection_recall": {"direction": "higher_better", "tol": 0.02},
}
with open("eval/gate.json", "w", encoding="utf-8") as f:
    json.dump(policy, f, ensure_ascii=False, indent=2)
    f.write("\n")
print("wrote eval/gate.json")
PY
```

- [ ] **Step 2: Add the per-push gate job to `ci.yml`**

The existing `ci.yml` triggers only on `main`. Broaden triggers so the gate runs on the working branch too, and add a job. Change the `on:` block to include the feature branch and PRs to it, then append the job:

```yaml
  icelandic-eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
      - run: uv sync --extra icelandic --extra eval
      - name: Gate correction quality (goldens — fp_rate + voice)
        run: |
          uv run python -m iseval gate \
            --product esbvaktin --family correction \
            --adapter eval.iseval_adapter:EsbvaktinAdapter \
            --golden eval/golden \
            --baseline eval/baseline.json \
            --gate-config eval/gate.json
```

> Note: this job does **not** need the postgres service — the adapter is pure text. It needs the `icelandic` extra (for `reynir-correct`) + `eval` (for iseval). The nightly corpus job is added in Task 11.

- [ ] **Step 3: Verify the job locally (act-free dry run)**

Run the exact gate command the job will run:
```bash
cd ~/esbvaktin && uv run --extra icelandic --extra eval python -m iseval gate \
  --product esbvaktin --family correction \
  --adapter eval.iseval_adapter:EsbvaktinAdapter \
  --golden eval/golden --baseline eval/baseline.json --gate-config eval/gate.json; echo "exit=$?"
```
Expected: `GATE: PASS`, `exit=0`.

- [ ] **Step 4: Commit**

```bash
cd ~/esbvaktin && git add eval/gate.json .github/workflows/ci.yml && \
git commit -m "ci(eval): per-push icelandic-eval gate (fp_rate over goldens) + tolerance policy"
```

---

### Task 9: althingi per-push `icelandic-eval` job + gate.json

**Files:**
- Create: `~/althingi/eval/gate.json`
- Modify: `~/althingi/.github/workflows/ci.yml`

- [ ] **Step 1: Seed the tolerance policy** (identical content to Task 8 Step 1, written into `~/althingi/eval/gate.json`):

```bash
cd ~/althingi && uv run python - <<'PY'
import json
policy = {
    "fp_rate": {"direction": "lower_better", "tol": 0.05},
    "voice.total_flagged": {"direction": "lower_better", "tol": 0.0},
    "datasets.iceerrorcorpus.precision_recall.precision": {"direction": "higher_better", "tol": 0.02},
    "datasets.iceerrorcorpus.precision_recall.recall": {"direction": "higher_better", "tol": 0.02},
    "datasets.iceerrorcorpus.precision_recall.f1": {"direction": "higher_better", "tol": 0.02},
    "datasets.gec.detection.detection_recall": {"direction": "higher_better", "tol": 0.02},
}
with open("eval/gate.json", "w", encoding="utf-8") as f:
    json.dump(policy, f, ensure_ascii=False, indent=2)
    f.write("\n")
print("wrote eval/gate.json")
PY
```

- [ ] **Step 2: Add the per-push gate job to `ci.yml`**

Append to `~/althingi/.github/workflows/ci.yml` (note `uv sync --group eval`; reynir-correct is a core dep so plain sync brings the corrections stack):

```yaml
  icelandic-eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Install uv
        uses: astral-sh/setup-uv@v4
        with:
          version: "latest"
      - name: Set up Python
        run: uv python install 3.12
      - name: Install deps (+ iseval)
        run: uv sync --group eval
      - name: Gate correction quality (goldens — fp_rate + voice)
        run: |
          uv run python -m iseval gate \
            --product althingi --family correction \
            --adapter eval.iseval_adapter:AlthingiAdapter \
            --golden eval/golden \
            --baseline eval/baseline.json \
            --gate-config eval/gate.json
```

- [ ] **Step 3: Verify locally**

```bash
cd ~/althingi && uv run --group eval python -m iseval gate \
  --product althingi --family correction \
  --adapter eval.iseval_adapter:AlthingiAdapter \
  --golden eval/golden --baseline eval/baseline.json --gate-config eval/gate.json; echo "exit=$?"
```
Expected: `GATE: PASS`, `exit=0`.

- [ ] **Step 4: Commit**

```bash
cd ~/althingi && git add eval/gate.json .github/workflows/ci.yml && \
git commit -m "ci(eval): per-push icelandic-eval gate (fp_rate over goldens) + tolerance policy"
```

**At this point the robust core is shipped:** every push to either repo gates `fp_rate` over the committed goldens, key-free, in seconds. Milestones D and E add the voice family and the corpus-nightly gate.

---

## MILESTONE D — Promote voice to a first-class iseval family

### Task 10: `compute_voice_counts()` + wire voice into `_evaluate()`

**Files:**
- Modify: `~/iseval/src/iseval/metrics.py`
- Modify: `~/iseval/src/iseval/run_eval.py`
- Modify: `~/iseval/src/iseval/adapter.py`
- Test: `~/iseval/tests/test_metrics_voice.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_metrics_voice.py`:

```python
from iseval.metrics import compute_voice_counts


class _VoiceAdapter:
    product = "x"

    def __init__(self, counts):
        self._counts = counts

    def flags_for_sentence(self, text):
        return []

    def voice_checks(self, texts):
        # Ignore input; return canned per-check counts for the test.
        return dict(self._counts)


def test_voice_counts_total_and_block():
    adapter = _VoiceAdapter({"monotonous_openings": 0, "hedging": 2,
                             "missing_icelandic_chars": 0, "overformal_register": 1})
    block = compute_voice_counts(adapter, ["a", "b", "c"])
    assert block["family"] == "voice"
    assert block["tier"] == "A"
    assert block["n_goldens"] == 3
    assert block["checks"]["hedging"] == 2
    assert block["total_flagged"] == 3


def test_voice_counts_clean_is_zero():
    adapter = _VoiceAdapter({"monotonous_openings": 0, "hedging": 0,
                             "missing_icelandic_chars": 0, "overformal_register": 0})
    block = compute_voice_counts(adapter, ["a"])
    assert block["total_flagged"] == 0
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd ~/iseval && uv run --group dev python -m pytest tests/test_metrics_voice.py -q`
Expected: FAIL — `ImportError: cannot import name 'compute_voice_counts'`.

- [ ] **Step 3: Implement `compute_voice_counts`**

Append to `src/iseval/metrics.py`:

```python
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
```

- [ ] **Step 4: Wire voice into `_evaluate()`**

In `src/iseval/run_eval.py`, import the new metric (extend the existing metrics import) and add a voice block to `_evaluate()` after the datasets block:

```python
    if dataset_specs:
        metrics["datasets"] = _eval_datasets(adapter, dataset_specs, sample)
    if hasattr(adapter, "voice_checks"):
        metrics["voice"] = compute_voice_counts(adapter, [a.text for a in annotations])
    return metrics, flags_by_text
```

(Add `compute_voice_counts` to the `from iseval.metrics import (...)` block.)

- [ ] **Step 5: Document the optional Protocol method**

In `src/iseval/adapter.py`, add to the `PipelineAdapter` docstring / as an optional method note:

```python
    # Optional (voice family): aggregate the product's deterministic
    # translationese heuristics over a corpus of sentences.
    #
    #   def voice_checks(self, texts: list[str]) -> dict[str, int]:
    #       """Per-check flag counts over ``texts`` (0 on clean prose)."""
    #
    # Adapters without it are silently skipped for the voice family.
```

- [ ] **Step 6: Run the full suite**

Run: `cd ~/iseval && uv run --group dev python -m pytest -q`
Expected: PASS (existing `run`/`gate` tests still green — their fake adapters lack `voice_checks`, so voice is skipped; the new voice tests pass).

- [ ] **Step 7: Bump version + tag prep + commit**

In `pyproject.toml`: `version = "0.3.0"` → `version = "0.4.0"`.

```bash
cd ~/iseval && git add src/iseval/metrics.py src/iseval/run_eval.py \
  src/iseval/adapter.py tests/test_metrics_voice.py pyproject.toml && \
git commit -m "feat(iseval): voice family — compute_voice_counts + optional adapter.voice_checks (v0.4.0)" && \
git push origin master && git tag v0.4.0 && git push origin v0.4.0
```

---

### Task 11: Add `voice_checks` to both adapters, re-baseline, bump pins, extend CI

**Files:**
- Modify: `~/esbvaktin/eval/iseval_adapter.py`, `~/esbvaktin/eval/baseline.json`, `~/esbvaktin/pyproject.toml`, `~/esbvaktin/.github/workflows/ci.yml`
- Modify: `~/althingi/eval/iseval_adapter.py`, `~/althingi/eval/baseline.json`, `~/althingi/pyproject.toml`, `~/althingi/.github/workflows/ci.yml`

- [ ] **Step 1: esbvaktin — add `voice_checks` to `EsbvaktinAdapter`**

In `~/esbvaktin/eval/iseval_adapter.py`, add an import and a method. esbvaktin's heuristics are at `esbvaktin.corrections.naturalness.run_heuristic_checks(sentences: list[tuple[str,int]]) -> dict[str, list[dict]]`:

```python
from esbvaktin.corrections.naturalness import run_heuristic_checks
```

Add to the class:

```python
    def voice_checks(self, texts: list[str]) -> dict[str, int]:
        """Tier-A translationese heuristic counts over a corpus of sentences."""
        sentences = [(t, i + 1) for i, t in enumerate(texts)]
        results = run_heuristic_checks(sentences)
        return {name: len(items) for name, items in results.items()}
```

- [ ] **Step 2: esbvaktin — bump the iseval pin to v0.4.0 and re-sync**

In `~/esbvaktin/pyproject.toml`, change the `eval` extra pin `@v0.3.0` → `@v0.4.0`.

Run: `cd ~/esbvaktin && uv sync --extra icelandic --extra eval`

- [ ] **Step 3: esbvaktin — regenerate the baseline (now iseval-computed voice)**

```bash
cd ~/esbvaktin && uv run --extra icelandic --extra eval python -m iseval run \
  --product esbvaktin --family correction \
  --adapter eval.iseval_adapter:EsbvaktinAdapter \
  --golden eval/golden --out eval/baseline.json
```
Expected: prints `fp_rate 0.4198`; the new `metrics.voice` block now shows `total_flagged: 0` (matching the prior consumer-side number — verify it is 0; if non-zero, STOP and investigate before committing).

- [ ] **Step 4: esbvaktin — verify the gate passes with voice present**

```bash
cd ~/esbvaktin && uv run --extra icelandic --extra eval python -m iseval gate \
  --product esbvaktin --family correction \
  --adapter eval.iseval_adapter:EsbvaktinAdapter \
  --golden eval/golden --baseline eval/baseline.json --gate-config eval/gate.json; echo "exit=$?"
```
Expected: both `fp_rate` and `voice.total_flagged` rows show `PASS`; `exit=0`.

- [ ] **Step 5: esbvaktin — commit**

```bash
cd ~/esbvaktin && git add eval/iseval_adapter.py eval/baseline.json pyproject.toml uv.lock && \
git commit -m "feat(eval): voice via iseval v0.4.0 adapter.voice_checks; re-baseline (voice now harness-computed)"
```

- [ ] **Step 6: althingi — mirror Steps 1–5**

Adapter import (althingi's heuristics are at `corrections.naturalness`, importable from the althingi-content path that `eval/` already uses):

```python
from corrections.naturalness import run_heuristic_checks
```

Add the identical `voice_checks` method to `AlthingiAdapter`. Then:

```bash
# bump pin @v0.3.0 -> @v0.4.0 in ~/althingi/pyproject.toml, then:
cd ~/althingi && uv sync --group eval
uv run --group eval python -m iseval run \
  --product althingi --family correction \
  --adapter eval.iseval_adapter:AlthingiAdapter \
  --golden eval/golden --out eval/baseline.json
uv run --group eval python -m iseval gate \
  --product althingi --family correction \
  --adapter eval.iseval_adapter:AlthingiAdapter \
  --golden eval/golden --baseline eval/baseline.json --gate-config eval/gate.json; echo "exit=$?"
```
Expected: `voice.total_flagged: 0`; `GATE: PASS`; `exit=0`. (If the althingi adapter import path for `run_heuristic_checks` differs, confirm it against `eval/tests/test_iseval_adapter.py`, which already imports the corrections package.) Commit:

```bash
cd ~/althingi && git add eval/iseval_adapter.py eval/baseline.json pyproject.toml uv.lock && \
git commit -m "feat(eval): voice via iseval v0.4.0 adapter.voice_checks; re-baseline (voice now harness-computed)"
```

> The per-push CI jobs from Tasks 8–9 now automatically gate `voice.total_flagged` too (it is present in every run), with no workflow edit needed — the gate checks whatever metrics the run computed.

---

## MILESTONE E — Nightly corpus gate (IceErrorCorpus + gec)

### Task 12: Add the nightly `icelandic-eval-nightly` job to both repos

The corpus families need the gitignored datasets. The fetch script lives in iseval's `scripts/` (not shipped in the wheel), so the job does a **second checkout** of the public iseval repo to get it.

**Files:**
- Modify: `~/esbvaktin/.github/workflows/ci.yml`, `~/althingi/.github/workflows/ci.yml`

- [ ] **Step 1: Confirm the fetch script interface**

Run: `sed -n '1,60p' ~/iseval/scripts/eval_fetch_datasets`
Read its usage — confirm the destination dir flag/argument and the dataset subdir names it produces (expected `data/iceErrorCorpus/data/essays`, `data/gec-test-set/Type2`, per the committed baselines' recorded paths). Use the real paths it produces in Step 2.

- [ ] **Step 2: esbvaktin — add the nightly job**

Append to `~/esbvaktin/.github/workflows/ci.yml` (the workflow already has a Monday `schedule`; this job keys off `github.event_name == 'schedule'`):

```yaml
  icelandic-eval-nightly:
    if: github.event_name == 'schedule'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Fetch iseval (for dataset clone script)
        uses: actions/checkout@v4
        with:
          repository: bgautijonsson/iseval
          ref: v0.4.0
          path: _iseval
      - uses: astral-sh/setup-uv@v4
      - run: uv sync --extra icelandic --extra eval
      - name: Fetch evaluation corpora
        run: ./_iseval/scripts/eval_fetch_datasets _iseval/data
      - name: Gate correction quality (corpus families)
        run: |
          uv run python -m iseval gate \
            --product esbvaktin --family correction \
            --adapter eval.iseval_adapter:EsbvaktinAdapter \
            --golden eval/golden \
            --baseline eval/baseline.json \
            --gate-config eval/gate.json \
            --dataset iceerrorcorpus:_iseval/data/iceErrorCorpus/data/essays \
            --dataset gec:_iseval/data/gec-test-set/Type2 \
            --sample 300
```

> Adjust the `eval_fetch_datasets` destination arg and the two `--dataset` paths to match what Step 1 reports.

- [ ] **Step 3: althingi — add the nightly job**

althingi's `ci.yml` currently has **no** `schedule` trigger. Add one to its `on:` block:

```yaml
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  schedule:
    - cron: '0 6 * * 1'
```

Then append the nightly job (uses `uv sync --group eval` and `uv python install 3.12`, matching althingi's CI style):

```yaml
  icelandic-eval-nightly:
    if: github.event_name == 'schedule'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Fetch iseval (for dataset clone script)
        uses: actions/checkout@v4
        with:
          repository: bgautijonsson/iseval
          ref: v0.4.0
          path: _iseval
      - name: Install uv
        uses: astral-sh/setup-uv@v4
        with:
          version: "latest"
      - name: Set up Python
        run: uv python install 3.12
      - run: uv sync --group eval
      - name: Fetch evaluation corpora
        run: ./_iseval/scripts/eval_fetch_datasets _iseval/data
      - name: Gate correction quality (corpus families)
        run: |
          uv run python -m iseval gate \
            --product althingi --family correction \
            --adapter eval.iseval_adapter:AlthingiAdapter \
            --golden eval/golden \
            --baseline eval/baseline.json \
            --gate-config eval/gate.json \
            --dataset iceerrorcorpus:_iseval/data/iceErrorCorpus/data/essays \
            --dataset gec:_iseval/data/gec-test-set/Type2 \
            --sample 300
```

- [ ] **Step 4: Verify the corpus gate locally (datasets already present in ~/iseval/data)**

```bash
cd ~/esbvaktin && uv run --extra icelandic --extra eval python -m iseval gate \
  --product esbvaktin --family correction \
  --adapter eval.iseval_adapter:EsbvaktinAdapter \
  --golden eval/golden --baseline eval/baseline.json --gate-config eval/gate.json \
  --dataset iceerrorcorpus:$HOME/iseval/data/iceErrorCorpus/data/essays \
  --dataset gec:$HOME/iseval/data/gec-test-set/Type2 --sample 300; echo "exit=$?"
```
Expected: `fp_rate`, `voice.total_flagged`, the three iceerrorcorpus rows, and `detection_recall` all `PASS`; `exit=0`. (Run the althingi analogue too.)

- [ ] **Step 5: Commit (both repos)**

```bash
cd ~/esbvaktin && git add .github/workflows/ci.yml && \
git commit -m "ci(eval): nightly corpus gate (IceErrorCorpus P/R + gec detection)"
cd ~/althingi && git add .github/workflows/ci.yml && \
git commit -m "ci(eval): nightly corpus gate (IceErrorCorpus P/R + gec detection) + Monday schedule"
```

---

## MILESTONE F — Documentation

### Task 13: Document the re-baseline rule in both CLAUDE.md files

**Files:**
- Modify: `~/esbvaktin/CLAUDE.md`, `~/althingi/CLAUDE.md`

- [ ] **Step 1: Add an "Eval gate" section to each CLAUDE.md**

Append (adjust the product name / adapter / sync command per repo):

```markdown
## Eval gate (iseval)

CI runs `iseval gate` on every push: it re-scores the correction pipeline over
`eval/golden/` and fails the build if `fp_rate` rises >0.05 or any voice
heuristic newly fires (tolerances in `eval/gate.json`). A nightly job also gates
IceErrorCorpus precision/recall + gec detection.

**If your change legitimately moves a number**, re-baseline in the SAME PR:

    uv run --extra icelandic --extra eval python -m iseval run \
      --product esbvaktin --family correction \
      --adapter eval.iseval_adapter:EsbvaktinAdapter \
      --golden eval/golden --out eval/baseline.json

…then commit `eval/baseline.json` with the delta explained. Never widen
`eval/gate.json` to dodge a real regression. iseval is pinned by git ref in
`pyproject.toml` (`@vX.Y.Z`); bump the pin + re-baseline when adopting a new iseval.
```

- [ ] **Step 2: Commit (both repos)**

```bash
cd ~/esbvaktin && git add CLAUDE.md && git commit -m "docs: document the iseval CI gate + re-baseline rule"
cd ~/althingi && git add CLAUDE.md && git commit -m "docs: document the iseval CI gate + re-baseline rule"
```

- [ ] **Step 3: Update the estate handoff + global memory**

Append a `## [2026-06-08] iseval Phase 3 | CI gate shipped` entry to the ESB log; update `~/.claude/projects/-Users-brynjolfurjonsson/memory/iseval-harness.md` to mark Phase 3 done (public remote `github.com/bgautijonsson/iseval`, `iseval gate`, voice promoted to harness, per-push + nightly jobs in both repos). Leave Phase 2 (judge) deferred.

---

## Verification checklist (run before declaring Phase 3 done)

- [ ] `cd ~/iseval && uv run --group dev python -m pytest -q` → all pass.
- [ ] `gh repo view bgautijonsson/iseval` → exists, **public**, tags `v0.3.0` + `v0.4.0`.
- [ ] esbvaktin gate (goldens) exits 0; corpus gate (with datasets) exits 0.
- [ ] althingi gate (goldens) exits 0; corpus gate (with datasets) exits 0.
- [ ] Both `eval/baseline.json` have an iseval-computed `metrics.voice` block with `total_flagged: 0`.
- [ ] Push each consumer branch; confirm the `icelandic-eval` job runs and is green on GitHub (`gh run list`).
- [ ] Deliberately break a baseline locally (e.g. edit a golden to a misspelling) and confirm `iseval gate` exits 1 — proves the gate actually bites — then revert.

## Out of scope (do NOT do here)

- **Phase 2 LLM judge** — deferred pending the user's cost decision (`anthropic` dep + `ANTHROPIC_API_KEY`). No judge code, no API calls.
- **xrepo-01 registry deletion** — approved but held for a dedicated session.
- **Deploying esbvaktin-site** — the user's call (auto-deploys from `main`).
- **Inflection adapter / recursive corpus loader / the 3 exemplar typos** — opportunistic follow-ups, not gating work.

## Self-review notes

- Spec coverage: public remote ✅(T5), git-ref pins ✅(T6–7,11), `iseval gate` + tolerance bands ✅(T2–3), per-repo per-push job ✅(T8–9), nightly corpus job ✅(T12), re-baseline doc ✅(T13). Voice gating required promoting voice into iseval first ✅(T10–11) — flagged as added scope vs the original estimate.
- Type consistency: `compare_to_baseline(current_metrics, baseline_metrics, tolerances=None) -> GateReport`; `GateReport.passed`/`.checks`/`.skipped`/`.failures`; `MetricCheck.threshold`; `compute_voice_counts(adapter, texts) -> dict` with `total_flagged`; `_evaluate(...) -> (metrics, flags_by_text)`; `voice_checks(texts) -> dict[str,int]`. Used consistently across tasks.
- No placeholders: every code/CLI/YAML step is concrete. Two spots (`eval_fetch_datasets` destination arg in T12; althingi `run_heuristic_checks` import path in T11.6) are explicitly verified against source during execution rather than assumed.
