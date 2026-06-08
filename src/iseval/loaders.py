"""Loaders for eval inputs.

Phase 0 only needs golden passages: known-good Icelandic sentences, one per
line, in markdown files. Headings and blank lines are skipped. Every loaded
sentence is a golden by definition — it carries ``errors=[]``.
"""

from __future__ import annotations

from pathlib import Path

from iseval.models import ErrorAnnotation


def _iter_golden_files(path: Path) -> list[Path]:
    """Resolve ``path`` to a sorted list of markdown files.

    A directory yields all its ``*.md`` files (sorted for determinism); a single
    file yields just itself.
    """
    if path.is_dir():
        return sorted(path.glob("*.md"))
    return [path]


def load_golden_passages(path: str | Path) -> list[ErrorAnnotation]:
    """Load golden passages from a markdown file or directory of files.

    Each non-empty, non-heading line is one known-good sentence. Goldens contain
    no errors by definition, so every returned :class:`ErrorAnnotation` has
    ``errors=[]``. ``source`` is set to the originating filename so false
    positives can be traced back to their bank.

    Skips:
      - blank / whitespace-only lines
      - markdown headings (lines starting with ``#``)
      - markdown blockquote markers (a leading ``>`` is stripped, the rest kept)
      - markdown list bullets are kept as-is (the text is the sentence)

    Raises ``FileNotFoundError`` if ``path`` does not exist.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"golden path does not exist: {path}")

    annotations: list[ErrorAnnotation] = []
    for md_file in _iter_golden_files(path):
        source = md_file.name
        text = md_file.read_text(encoding="utf-8")
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("#"):
                continue
            # Strip a leading blockquote marker if present, then re-check.
            if line.startswith(">"):
                line = line[1:].strip()
                if not line:
                    continue
            annotations.append(
                ErrorAnnotation(text=line, errors=[], source=source)
            )
    return annotations
