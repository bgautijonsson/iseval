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
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from iseval.adapter import PipelineAdapter
from iseval.baseline import SCHEMA_VERSION, write_baseline
from iseval.loaders import load_golden_passages
from iseval.metrics import compute_fp_rate_on_goldens
from iseval.models import PipelineFlag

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


def run(args: argparse.Namespace) -> dict:
    """Execute an eval run and return the baseline dict (also written to disk)."""
    if args.family != "correction":
        raise SystemExit(
            f"Phase 0 only supports --family correction (got {args.family!r})"
        )

    adapter = _load_adapter(args.adapter)

    golden_path = Path(args.golden).expanduser()
    annotations = load_golden_passages(golden_path)
    if not annotations:
        raise SystemExit(f"no golden sentences found under {golden_path}")

    # Run the adapter over every golden sentence.
    flags_by_text: dict[str, list[PipelineFlag]] = {}
    for ann in annotations:
        flags_by_text[ann.text] = list(adapter.flags_for_sentence(ann.text))

    metrics = compute_fp_rate_on_goldens(annotations, flags_by_text)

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
    print(f"baseline written:  {out_path}")
    return baseline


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
    run_p.set_defaults(func=run)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
