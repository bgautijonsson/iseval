"""Loaders for eval inputs.

Phase 0 needs golden passages: known-good Icelandic sentences, one per line, in
markdown files. Headings and blank lines are skipped. Every loaded sentence is a
golden by definition — it carries ``errors=[]``.

Phase 1 adds three real-dataset loaders, each wired to the *actual* on-disk
format inspected from the cloned corpora (see ``scripts/eval_fetch_datasets``):

  - ``load_iceerrorcorpus`` — iceErrorCorpus TEI-XML, error-annotated. Each <s>
    is a stream of <w>/<c>/<revision>; the sentence text is reconstructed and
    each <revision> yields one :class:`Error` per <error xtype=...>.
  - ``load_gec_test_set``   — mideind/gec-test-set. Accepts either a TSV
    (``original<TAB>corrected``) or a directory of paired
    ``*_original.txt`` / ``*_corrected.txt`` files (the Type2 layout).
  - ``load_inflection_set`` — mideind/icelandic-inflection-all-flat. Accepts the
    real JSONL (``noun_phrase``/``plurality``/``case``/``inflection``) or a TSV
    (``lemma<TAB>tag<TAB>inflected``).

All three are pure stdlib: TEI is parsed with xml.etree.ElementTree (NOT lxml),
JSONL with json, TSV with csv.
"""

from __future__ import annotations

import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from iseval.models import Error, ErrorAnnotation

# TEI documents live in the TEI namespace; tags are reported as
# ``{http://www.tei-c.org/ns/1.0}s`` etc. We strip it with a known prefix.
_TEI_NS = "{http://www.tei-c.org/ns/1.0}"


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


# ---- iceErrorCorpus (TEI-XML) -------------------------------------------


def _local(tag: str) -> str:
    """Strip the TEI namespace prefix from an ElementTree tag."""
    return tag[len(_TEI_NS):] if tag.startswith(_TEI_NS) else tag


# Punctuation that attaches to the previous token with NO leading space, so the
# reconstructed text reads naturally and spans line up with the source.
_NO_SPACE_BEFORE = set(".,:;!?)]}»…")


def _append_token(text: str, token: str) -> str:
    """Append ``token`` to ``text`` with Icelandic-ish spacing.

    Words get a single leading space unless ``text`` is empty or already ends in
    whitespace; closing punctuation attaches directly. The exact rule does not
    matter for correctness as long as it is *consistent*, because error spans are
    computed against the very text this function builds.
    """
    if not text:
        return token
    if token and token[0] in _NO_SPACE_BEFORE:
        return text + token
    if text.endswith(" "):
        return text + token
    return text + " " + token


def _tokens_text(node: ET.Element) -> str:
    """Concatenate the <w>/<c> children of ``node`` into a text string.

    Used for both whole-sentence reconstruction and the <original>/<corrected>
    sides of a <revision>. Returns "" for an empty node (e.g. <corrected/> on a
    deletion).
    """
    text = ""
    for child in node:
        tag = _local(child.tag)
        if tag in ("w", "c"):
            text = _append_token(text, (child.text or ""))
    return text


def load_iceerrorcorpus(path: str | Path) -> list[ErrorAnnotation]:
    """Load the iceErrorCorpus TEI-XML into error-annotated sentences.

    ``path`` is a single ``.xml`` file or a directory of them (loaded in sorted
    order for determinism). For each ``<s>`` sentence:

      - the sentence **text** is reconstructed from its <w>/<c> tokens *and* the
        ``<original>`` side of every ``<revision>`` (the original is what appears
        in the erroneous source text);
      - each ``<revision>`` contributes one :class:`Error` per ``<error
        xtype=...>``. ``category`` is the raw dataset ``xtype`` (e.g.
        ``"nonword"``, ``"comma4period"``); ``original`` / ``corrected`` are the
        token texts of the two sides; ``start`` / ``end`` are character offsets
        of the original span within the reconstructed sentence text. A deletion
        (empty ``<original>``) yields a zero-width span at the insertion point.

    Returns one :class:`ErrorAnnotation` per sentence. Clean sentences (no
    revision) carry ``errors=[]``. Raises ``FileNotFoundError`` if ``path`` is
    missing.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"iceErrorCorpus path does not exist: {path}")

    files = (
        sorted(path.glob("*.xml")) if path.is_dir() else [path]
    )

    annotations: list[ErrorAnnotation] = []
    for xml_file in files:
        source = xml_file.name
        tree = ET.parse(xml_file)
        root = tree.getroot()
        for s in root.iter(f"{_TEI_NS}s"):
            text = ""
            errors: list[Error] = []
            for child in s:
                tag = _local(child.tag)
                if tag in ("w", "c"):
                    text = _append_token(text, (child.text or ""))
                elif tag == "revision":
                    orig_node = child.find(f"{_TEI_NS}original")
                    corr_node = child.find(f"{_TEI_NS}corrected")
                    err_node = child.find(f"{_TEI_NS}errors")
                    original = _tokens_text(orig_node) if orig_node is not None else ""
                    corrected = _tokens_text(corr_node) if corr_node is not None else ""
                    # The original span is appended to the sentence text using the
                    # same spacing rule, then we record where it landed.
                    before = text
                    text = _append_token(text, original) if original else text
                    # account for a possible leading space that _append_token added
                    if original:
                        start = text.index(original, len(before)) if original else len(before)
                        end = start + len(original)
                    else:
                        # deletion / pure insertion of a correction: zero-width
                        # span at the current cursor.
                        start = len(text)
                        end = len(text)
                    if err_node is not None:
                        for err in err_node:
                            if _local(err.tag) != "error":
                                continue
                            category = err.get("xtype", "")
                            errors.append(
                                Error(
                                    category=category,
                                    start=start,
                                    end=end,
                                    original=original,
                                    corrected=corrected,
                                )
                            )
            annotations.append(
                ErrorAnnotation(text=text, errors=errors, source=source)
            )
    return annotations


# ---- gec-test-set (TSV or paired files) ---------------------------------


def load_gec_test_set(path: str | Path) -> list[dict]:
    """Load the mideind gec-test-set as a list of original/corrected records.

    Two real shapes are supported:

      - a ``.tsv`` file with ``original<TAB>corrected`` rows (one pair per line);
      - a directory of paired files ``<stem>_original.txt`` /
        ``<stem>_corrected.txt`` (the Type2 layout — note IGC originals are not
        published, so only pairs where *both* files exist are returned).

    Returns ``[{"original": str, "corrected": str, "source": str}, ...]``.
    ``source`` is the TSV line number (``"row:N"``) or the file stem. Raises
    ``FileNotFoundError`` if ``path`` is missing.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"gec-test-set path does not exist: {path}")

    records: list[dict] = []

    if path.is_dir():
        # Pair *_original.txt with *_corrected.txt by stem.
        originals = sorted(path.rglob("*_original.txt"))
        for orig in originals:
            stem = orig.name[: -len("_original.txt")]
            corr = orig.with_name(stem + "_corrected.txt")
            if not corr.exists():
                continue
            records.append(
                {
                    "original": orig.read_text(encoding="utf-8").strip(),
                    "corrected": corr.read_text(encoding="utf-8").strip(),
                    "source": stem,
                }
            )
        return records

    # Single TSV file.
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh, delimiter="\t")
        for i, row in enumerate(reader, start=1):
            if not row or all(not c.strip() for c in row):
                continue
            original = row[0]
            corrected = row[1] if len(row) > 1 else row[0]
            records.append(
                {"original": original, "corrected": corrected, "source": f"row:{i}"}
            )
    return records


# ---- inflection set (JSONL or TSV) --------------------------------------

# Canonical Icelandic case / number codes used by the dataset.
_CASE_CODES = {"nf", "þf", "þgf", "ef"}
_NUMBER_CODES = {"et", "ft"}


def _split_tag(tag: str) -> tuple[str, str]:
    """Split a ``"<number>|<case>"`` tag back into (number, case).

    Tolerant: accepts ``"|"`` or whitespace separators and recognises the codes
    in any order. Returns ("", "") for the pieces it cannot identify.
    """
    parts = [p for p in tag.replace("|", " ").split() if p]
    number = next((p for p in parts if p in _NUMBER_CODES), "")
    case = next((p for p in parts if p in _CASE_CODES), "")
    return number, case


def load_inflection_set(path: str | Path) -> list[dict]:
    """Load the icelandic-inflection-all-flat dataset.

    Two real shapes are supported:

      - ``.jsonl`` (the published format): one JSON object per line with keys
        ``noun_phrase`` (lemma / nominative-singular base form), ``plurality``
        (``et``/``ft``), ``case`` (``nf``/``þf``/``þgf``/``ef``), ``inflection``
        (the target inflected form), and ``category`` (difficulty);
      - ``.tsv`` with ``lemma<TAB>tag<TAB>inflected`` rows, where ``tag`` is a
        ``"<number>|<case>"`` string (used by the optional seed generator).

    Returns a list of records normalised to::

        {"lemma": str, "number": str, "case": str, "tag": str,
         "inflected": str, "category": str, "source": str}

    where ``tag`` is the canonical ``"<number>|<case>"`` grouping key. Raises
    ``FileNotFoundError`` if ``path`` is missing.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"inflection set path does not exist: {path}")

    records: list[dict] = []
    source = path.name
    suffix = path.suffix.lower()

    if suffix in (".jsonl", ".json"):
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            number = obj.get("plurality", "")
            case = obj.get("case", "")
            records.append(
                {
                    "lemma": obj.get("noun_phrase", ""),
                    "number": number,
                    "case": case,
                    "tag": f"{number}|{case}",
                    "inflected": obj.get("inflection", ""),
                    "category": obj.get("category", ""),
                    "source": source,
                }
            )
        return records

    # TSV: lemma<TAB>tag<TAB>inflected
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh, delimiter="\t")
        for row in reader:
            if not row or all(not c.strip() for c in row):
                continue
            lemma = row[0]
            tag = row[1] if len(row) > 1 else ""
            inflected = row[2] if len(row) > 2 else ""
            number, case = _split_tag(tag)
            records.append(
                {
                    "lemma": lemma,
                    "number": number,
                    "case": case,
                    "tag": tag if tag else f"{number}|{case}",
                    "inflected": inflected,
                    "category": "",
                    "source": source,
                }
            )
    return records
