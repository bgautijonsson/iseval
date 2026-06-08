"""Read and write baseline.json with a stable key order.

The baseline is the durable artifact of a run: the metrics plus enough context
(product, family, pipeline git sha, flagged examples) to interpret and diff them
later. Keys are written in a fixed order so successive baselines diff cleanly in
version control.
"""

from __future__ import annotations

import json
from pathlib import Path

SCHEMA_VERSION = 1

# Fixed top-level key order for stable diffs.
_TOP_LEVEL_ORDER = [
    "schema_version",
    "product",
    "family",
    "generated_at",
    "pipeline_git_sha",
    "n_goldens",
    "metrics",
    "flagged_examples",
]


def _ordered(baseline: dict) -> dict:
    """Return ``baseline`` with keys in the canonical order.

    Known keys come first in ``_TOP_LEVEL_ORDER``; any extra keys follow in
    sorted order so the output is deterministic even if callers add fields.
    """
    ordered: dict = {}
    for key in _TOP_LEVEL_ORDER:
        if key in baseline:
            ordered[key] = baseline[key]
    for key in sorted(baseline):
        if key not in ordered:
            ordered[key] = baseline[key]
    return ordered


def write_baseline(path: str | Path, baseline: dict) -> Path:
    """Write ``baseline`` to ``path`` as UTF-8 JSON with stable key order.

    Uses ``ensure_ascii=False`` so Icelandic text (þ, ð, æ, ö, „"…) is written
    verbatim rather than escaped. Returns the path written.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _ordered(baseline)
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False)
    path.write_text(text + "\n", encoding="utf-8")
    return path


def read_baseline(path: str | Path) -> dict:
    """Read and parse a baseline.json file."""
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8"))
