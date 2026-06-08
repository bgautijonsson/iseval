"""Compare a fresh eval result against a committed baseline with tolerance bands.

The gate checks only metrics present in BOTH the fresh result and the baseline.
That is what lets one command serve both the per-push gate (fp_rate now (voice
once the voice family lands); no --dataset) and the nightly gate (also corpus
families; with --dataset): the set of checked metrics is exactly the set the
fresh run computed. A *required* metric (default ``fp_rate``) that is absent
fails the gate rather than being silently skipped — so the gate can never pass
vacuously.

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
    missing_required: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        if self.missing_required:
            return False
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
    for metric, cfg in merged.items():
        if "direction" not in cfg or "tol" not in cfg:
            raise SystemExit(
                f"gate tolerance for {metric!r} needs both 'direction' and 'tol'"
            )
        if cfg["direction"] not in ("lower_better", "higher_better"):
            raise SystemExit(
                f"gate tolerance for {metric!r}: direction must be "
                f"'lower_better' or 'higher_better', got {cfg['direction']!r}"
            )
    return merged


def compare_to_baseline(
    current_metrics: dict,
    baseline_metrics: dict,
    tolerances: dict | None = None,
    required: tuple[str, ...] = ("fp_rate",),
) -> GateReport:
    """Build a GateReport comparing current vs baseline metric blocks."""
    cfg_by_metric = _merge_tolerances(tolerances)
    report = GateReport()
    for metric, cfg in cfg_by_metric.items():
        cur = _dig(current_metrics, metric)
        base = _dig(baseline_metrics, metric)
        if cur is None or base is None:
            report.skipped.append(metric)
            if metric in required:
                report.missing_required.append(metric)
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
