"""Generate the small in-repo fixtures used by the Phase 1 loader tests.

Run once; the emitted files are committed. Kept as a script (not a test) so the
fixtures are stable bytes, not regenerated each run. The TEI snippet mirrors the
real iceErrorCorpus structure (a stream of <w>/<c>/<revision> inside <s>).

    python tests/fixtures/make_fixtures.py
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent

# A 3-sentence TEI snippet:
#   s1: a deletion error  (original "." -> corrected nothing), xtype double-punctuation
#   s2: a substitution    (original ",þetta" -> ".Þetta"),     xtype comma4period
#         + a nonword spelling error on a single word
#   s3: clean (no revision)
TEI_SNIPPET = """\
<?xml version='1.0' encoding='UTF-8'?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
<teiHeader>
  <fileDesc>
    <titleStmt><title>fixture-mini.xml</title></titleStmt>
  </fileDesc>
</teiHeader>
<text><body><p n="1">
<s n="1">
  <w>Halló</w>
  <w>heimur</w>
  <revision id="1">
    <original><c>.</c></original>
    <corrected/>
      <errors>
        <error xtype="double-punctuation" eid="0"/>
      </errors>
  </revision>
  <c>.</c>
</s><s n="2">
  <w>Hann</w>
  <revision id="2">
    <original><w>fOr</w></original>
    <corrected><w>fór</w></corrected>
      <errors>
        <error xtype="nonword" eid="0"/>
      </errors>
  </revision>
  <w>heim</w>
  <revision id="3">
    <original><c>,</c><w>þetta</w></original>
    <corrected><c>.</c><w>Þetta</w></corrected>
      <errors>
        <error xtype="comma4period" eid="0"/>
      </errors>
  </revision>
  <w>var</w>
  <w>gott</w>
  <c>.</c>
</s><s n="3">
  <w>Allt</w>
  <w>er</w>
  <w>í</w>
  <w>lagi</w>
  <c>.</c>
</s>
</p></body></text>
</TEI>
"""


def main() -> None:
    (HERE / "iec_mini.xml").write_text(TEI_SNIPPET, encoding="utf-8")

    # GEC: a tiny TSV (original<TAB>corrected) plus a paired-files directory.
    gec_tsv = (
        "Hann fOr heim\tHann fór heim\n"
        "Þetta er rangt ,\tÞetta er rangt.\n"
        "Allt er í lagi.\tAllt er í lagi.\n"
    )
    (HERE / "gec_mini.tsv").write_text(gec_tsv, encoding="utf-8")

    pair_dir = HERE / "gec_pairs"
    pair_dir.mkdir(exist_ok=True)
    (pair_dir / "doc01_original.txt").write_text(
        "Hann fOr heim. Þetta var rangt ,\n", encoding="utf-8"
    )
    (pair_dir / "doc01_corrected.txt").write_text(
        "Hann fór heim. Þetta var rangt.\n", encoding="utf-8"
    )

    # Inflection: a tiny JSONL (real format) plus a TSV form.
    infl_jsonl = (
        '{"noun_phrase": "góður hestur", "plurality": "et", "case": "nf", '
        '"inflection": "góður hestur", "category": "easy"}\n'
        '{"noun_phrase": "góður hestur", "plurality": "et", "case": "þf", '
        '"inflection": "góðan hest", "category": "easy"}\n'
        '{"noun_phrase": "góður hestur", "plurality": "ft", "case": "þf", '
        '"inflection": "góða hesta", "category": "hard"}\n'
        '{"noun_phrase": "góður hestur", "plurality": "ft", "case": "ef", '
        '"inflection": "góðra hesta", "category": "hard"}\n'
    )
    (HERE / "infl_mini.jsonl").write_text(infl_jsonl, encoding="utf-8")

    infl_tsv = (
        "góður hestur\tet|þf\tgóðan hest\n"
        "góður hestur\tft|þf\tgóða hesta\n"
    )
    (HERE / "infl_mini.tsv").write_text(infl_tsv, encoding="utf-8")


if __name__ == "__main__":
    main()
