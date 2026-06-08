"""The product seam.

Each product (esbvaktin, frettasafn, althingi) implements ``PipelineAdapter``
to expose its correction pipeline to iseval without iseval depending on any
product. The adapter takes a sentence and returns the flags its pipeline would
raise — iseval scores those flags against goldens.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from iseval.models import PipelineFlag


@runtime_checkable
class PipelineAdapter(Protocol):
    """Structural type a product implements to be scored by iseval.

    Implementations expose:
      - ``product``: the product name (e.g. "esbvaktin"), used in baseline output.
      - ``flags_for_sentence(text)``: run the product's correction pipeline on a
        single sentence and return the flags it raised (empty list if clean).
    """

    product: str

    def flags_for_sentence(self, text: str) -> list[PipelineFlag]:
        """Return the correction flags the pipeline raises for ``text``."""
        ...
