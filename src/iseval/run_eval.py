"""CLI entry point for iseval.

Usage::

    iseval run --product esbvaktin --family correction \\
        --adapter eval.iseval_adapter:EsbvaktinAdapter \\
        --golden ~/esbvaktin/eval/golden \\
        --out ~/esbvaktin/eval/baseline.json

The run:
  1. imports the adapter class via its ``module.path:ClassName`` string,
  2. loads goldens from ``--golden``,
  3. runs the adapter over each golden sentence,
  4. computes fp_rate on goldens,
  5. writes baseline.json.

Pure stdlib; the adapter brings its own (product) dependencies.
"""

from __future__ import annotations

import argparse
import importlib
import json
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from iseval.adapter import PipelineAdapter
from iseval.baseline import SCHEMA_VERSION, read_baseline, write_baseline
from iseval.gate import GateReport, compare_to_baseline
from iseval.loaders import (
    load_gec_test_set,
    load_golden_passages,
    load_iceerrorcorpus,
    load_inflection_set,
)
from iseval.metrics import (
    compute_fp_rate_on_goldens,
    compute_inflection_accuracy,
    compute_precision_recall,
    compute_voice_counts,
)
from iseval.models import PipelineFlag

# Default cap for sampled corrector-over-corpus evals. Bounded so a slow
# corrector cannot hang on the full corpus; the exact n is recorded in output.
DEFAULT_SAMPLE = 300

# Recognised --dataset names.
_DATASET_NAMES = ("iceerrorcorpus", "gec", "inflection")

def _load_adapter(spec: str) -> PipelineAdapter:
    """Import and instantiate an adapter from a ``module.path:ClassName`` spec."""
    if ":" not in spec:
        raise ValueError(
            f"--adapter must be 'module.path:ClassName', got: {spec!r}"
        )
    module_path, class_name = spec.split(":", 1)
    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)
    adapter = cls()
    return adapter


def _pipeline_git_sha(adapter_spec: str) -> str:
    """Best-effort git SHA of the adapter's repo; 'unknown' if unavailable.

    Resolves the adapter's module file and runs ``git rev-parse HEAD`` from its
    directory, so the SHA reflects the *product* pipeline being scored rather
    than iseval itself.
    """
    module_path = adapter_spec.split(":", 1)[0]
    try:
        module = importlib.import_module(module_path)
        module_file = getattr(module, "__file__", None)
        cwd = Path(module_file).parent if module_file else Path.cwd()
    except Exception:
        cwd = Path.cwd()
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except Exception:
        pass
    return "unknown"


def _flag_to_dict(flag: PipelineFlag) -> dict:
    return asdict(flag)


def _parse_dataset_spec(spec: str) -> tuple[str, Path]:
    """Parse a ``<name>:<path>`` dataset spec into (name, path).

    ``name`` must be one of the recognised dataset names. Note paths may contain
    ``:`` on Windows, but on POSIX they do not; we split on the FIRST ``:`` and
    validate the name, which is unambiguous for our names.
    """
    if ":" not in spec:
        raise SystemExit(
            f"--dataset must be '<name>:<path>' (name in {_DATASET_NAMES}), "
            f"got: {spec!r}"
        )
    name, raw_path = spec.split(":", 1)
    name = name.strip().lower()
    if name not in _DATASET_NAMES:
        raise SystemExit(
            f"unknown dataset {name!r}; expected one of {_DATASET_NAMES}"
        )
    return name, Path(raw_path).expanduser()


def _eval_iceerrorcorpus(adapter, path: Path, sample: int) -> dict:
    """Span precision/recall of the adapter's flags vs iceErrorCorpus gold.

    Loads the corpus, takes the first ``sample`` sentences (a bounded, ordered
    slice — deterministic and cheap), runs the adapter over each, and scores.
    """
    annotations = load_iceerrorcorpus(path)
    n_available = len(annotations)
    sampled = annotations[:sample]
    flags_by_text: dict[str, list[PipelineFlag]] = {}
    for ann in sampled:
        flags_by_text[ann.text] = list(adapter.flags_for_sentence(ann.text))
    pr = compute_precision_recall(sampled, flags_by_text)
    return {
        "dataset": "iceerrorcorpus",
        "path": str(path),
        "n_available": n_available,
        "n_sampled": len(sampled),
        "precision_recall": pr,
    }


def _eval_gec(adapter, path: Path, sample: int) -> dict:
    """Span precision/recall over gec-test-set documents.

    The gec-test-set gives original/corrected document pairs (not span
    annotations), so we cannot compute span P/R directly. We instead report
    detection coverage: how many sampled documents the adapter flagged at all,
    against documents that actually changed (a real, if coarse, signal). This is
    documented as ``detection`` rather than precision/recall to avoid implying a
    span-level score the data does not support.
    """
    records = load_gec_test_set(path)
    n_available = len(records)
    sampled = records[:sample]
    n_changed = 0
    n_flagged_changed = 0
    n_flagged_clean = 0
    for rec in sampled:
        changed = rec["original"] != rec["corrected"]
        flags = list(adapter.flags_for_sentence(rec["original"]))
        if changed:
            n_changed += 1
            if flags:
                n_flagged_changed += 1
        elif flags:
            n_flagged_clean += 1
    detection_recall = (n_flagged_changed / n_changed) if n_changed else 0.0
    return {
        "dataset": "gec",
        "path": str(path),
        "n_available": n_available,
        "n_sampled": len(sampled),
        "detection": {
            "n_changed": n_changed,
            "n_flagged_changed": n_flagged_changed,
            "n_flagged_clean": n_flagged_clean,
            "detection_recall": detection_recall,
        },
    }


def _eval_inflection(adapter, path: Path, sample: int) -> dict:
    """Per-case inflection accuracy, if the adapter exposes ``inflect``.

    Requires ``adapter.inflect(lemma, number, case) -> str``. Adapters that do
    not implement it (most correction-only pipelines) get a documented skip
    rather than a crash.
    """
    inflect = getattr(adapter, "inflect", None)
    records = load_inflection_set(path)
    n_available = len(records)
    sampled = records[:sample]
    if not callable(inflect):
        return {
            "dataset": "inflection",
            "path": str(path),
            "n_available": n_available,
            "n_sampled": len(sampled),
            "skipped": True,
            "reason": "adapter has no inflect(lemma, number, case) method",
        }
    predictions: dict[tuple[str, str, str], str] = {}
    for rec in sampled:
        key = (rec["lemma"], rec["number"], rec["case"])
        predictions[key] = inflect(rec["lemma"], rec["number"], rec["case"])
    acc = compute_inflection_accuracy(predictions, sampled)
    return {
        "dataset": "inflection",
        "path": str(path),
        "n_available": n_available,
        "n_sampled": len(sampled),
        "inflection_accuracy": acc,
    }


_DATASET_EVALUATORS = {
    "iceerrorcorpus": _eval_iceerrorcorpus,
    "gec": _eval_gec,
    "inflection": _eval_inflection,
}


def _eval_datasets(adapter, specs: list[str], sample: int) -> dict:
    """Run each requested dataset eval, returning a name -> result-block map.

    A dataset that fails to load/parse is SKIPPED with a documented error block
    rather than aborting the run, so a partial set of dataset metrics still
    lands alongside the always-computed fp_rate-on-goldens.
    """
    out: dict[str, dict] = {}
    for spec in specs:
        name, path = _parse_dataset_spec(spec)
        evaluator = _DATASET_EVALUATORS[name]
        try:
            out[name] = evaluator(adapter, path, sample)
        except FileNotFoundError as exc:
            out[name] = {
                "dataset": name,
                "path": str(path),
                "skipped": True,
                "reason": f"not found: {exc}",
            }
        except Exception as exc:  # pragma: no cover - defensive
            out[name] = {
                "dataset": name,
                "path": str(path),
                "skipped": True,
                "reason": f"{type(exc).__name__}: {exc}",
            }
    return out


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
    if hasattr(adapter, "voice_checks"):
        metrics["voice"] = compute_voice_counts(adapter, [a.text for a in annotations])
    return metrics, flags_by_text


def run(args: argparse.Namespace) -> dict:
    """Execute an eval run and return the baseline dict (also written to disk)."""
    if args.family != "correction":
        raise SystemExit(
            f"run supports --family correction (got {args.family!r})"
        )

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

    product = args.product or getattr(adapter, "product", "unknown")

    baseline = {
        "schema_version": SCHEMA_VERSION,
        "product": product,
        "family": "correction",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_git_sha": _pipeline_git_sha(args.adapter),
        "n_goldens": metrics["n_goldens"],
        "metrics": metrics,
        "flagged_examples": flagged_examples,
    }

    out_path = Path(args.out).expanduser()
    write_baseline(out_path, baseline)

    # Human-readable summary to stdout.
    print(f"product:           {product}")
    print(f"family:            correction")
    print(f"adapter:           {args.adapter}")
    print(f"golden source:     {golden_path}")
    print(f"n_goldens:         {metrics['n_goldens']}")
    print(f"n_flagged_goldens: {metrics['n_flagged_goldens']}")
    print(f"n_flags_total:     {metrics['n_flags_total']}")
    print(f"fp_rate:           {metrics['fp_rate']:.4f}")
    for name, block in metrics.get("datasets", {}).items():
        if block.get("skipped"):
            print(f"dataset {name}:     SKIPPED ({block.get('reason', '')})")
            continue
        n = block.get("n_sampled", "?")
        if "precision_recall" in block:
            pr = block["precision_recall"]
            print(
                f"dataset {name}:     n={n} "
                f"P={pr['precision']:.3f} R={pr['recall']:.3f} F1={pr['f1']:.3f} "
                f"(tp={pr['tp']} fp={pr['fp']} fn={pr['fn']})"
            )
        elif "inflection_accuracy" in block:
            acc = block["inflection_accuracy"]
            print(
                f"dataset {name}:     n={n} accuracy={acc['accuracy']:.3f} "
                f"({acc['n_correct']}/{acc['n']})"
            )
        elif "detection" in block:
            det = block["detection"]
            print(
                f"dataset {name}:     n={n} "
                f"detection_recall={det['detection_recall']:.3f} "
                f"({det['n_flagged_changed']}/{det['n_changed']})"
            )
    print(f"baseline written:  {out_path}")
    return baseline


def _load_gate_config(path: str | None) -> dict | None:
    """Load a per-repo tolerance override file (JSON: metric -> partial cfg)."""
    if not path:
        return None
    p = Path(path).expanduser()
    if not p.exists():
        raise SystemExit(f"--gate-config not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _print_gate_report(report: GateReport, product: str) -> None:
    print(f"iseval gate — {product}")
    print(f"{'metric':<52} {'baseline':>10} {'current':>10} {'thresh':>10}  result")
    for c in report.checks:
        verdict = "PASS" if c.passed else "FAIL"
        print(
            f"{c.metric:<52} {c.baseline:>10.4f} {c.current:>10.4f} "
            f"{c.threshold:>10.4f}  {verdict}"
        )
    for m in report.missing_required:
        print(f"{m:<52} {'—':>10} {'MISSING':>10} {'—':>10}  FAIL (required, not computed)")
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
    if "metrics" not in baseline:
        raise SystemExit(f"baseline {args.baseline} has no 'metrics' block")
    tolerances = _load_gate_config(getattr(args, "gate_config", None))
    report = compare_to_baseline(current, baseline["metrics"], tolerances)

    product = args.product or getattr(adapter, "product", "unknown")
    _print_gate_report(report, product)
    return 0 if report.passed else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="iseval", description="Shared Icelandic eval harness (Phase 0)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="run an eval and write a baseline")
    run_p.add_argument("--product", required=True, help="product name, e.g. esbvaktin")
    run_p.add_argument(
        "--family",
        required=True,
        choices=["correction"],
        help="metric family (Phase 0: correction only)",
    )
    run_p.add_argument(
        "--adapter",
        required=True,
        help="adapter spec 'module.path:ClassName'",
    )
    run_p.add_argument(
        "--golden",
        required=True,
        help="golden markdown file or directory",
    )
    run_p.add_argument("--out", required=True, help="output baseline.json path")
    run_p.add_argument(
        "--dataset",
        action="append",
        default=None,
        metavar="NAME:PATH",
        help=(
            "optional labelled dataset to also score, as '<name>:<path>' where "
            f"name in {_DATASET_NAMES}. Repeatable. Adds precision/recall "
            "(iceerrorcorpus), detection coverage (gec), or inflection accuracy "
            "(inflection) under metrics.datasets — fp_rate-on-goldens is "
            "unaffected."
        ),
    )
    run_p.add_argument(
        "--sample",
        type=int,
        default=DEFAULT_SAMPLE,
        help=(
            f"cap on sentences/records scored per dataset (default {DEFAULT_SAMPLE}); "
            "bounds slow corrector-over-corpus runs. The exact n is recorded as "
            "n_sampled in output."
        ),
    )
    run_p.set_defaults(func=run)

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
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    result = args.func(args)
    return result if isinstance(result, int) else 0


if __name__ == "__main__":
    sys.exit(main())
