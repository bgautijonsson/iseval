"""Core data model for iseval.

Three frozen dataclasses form the eval vocabulary:

  - ``Error``           — a single known error in a sentence (ground truth).
  - ``ErrorAnnotation`` — a sentence plus its list of known errors and a source.
  - ``PipelineFlag``    — one thing a product's pipeline flagged about a sentence.

Goldens (known-good sentences) carry ``errors=[]`` by definition, so any
``PipelineFlag`` raised on a golden is a false positive.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Error:
    """A single ground-truth error within a sentence.

    ``start`` / ``end`` are character offsets into the sentence text
    (half-open: text[start:end] is the erroneous span).
    """

    category: str
    start: int
    end: int
    original: str
    corrected: str


@dataclass(frozen=True)
class ErrorAnnotation:
    """A sentence annotated with its known errors.

    For golden passages ``errors`` is empty by definition — the sentence is
    known-good, so the correct pipeline behaviour is to flag nothing.
    """

    text: str
    errors: list[Error] = field(default_factory=list)
    source: str = ""


@dataclass(frozen=True)
class PipelineFlag:
    """One flag a product's correction pipeline raised about a sentence.

    ``start`` / ``end`` are character offsets into the sentence text. ``layer``
    records which correction layer produced the flag (e.g. "greynir",
    "confusables", "eu_terms") so false positives can be attributed.
    """

    category: str
    start: int
    end: int
    message: str
    layer: str
