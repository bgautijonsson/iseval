"""Tests for load_golden_passages."""

from __future__ import annotations

import pytest

from iseval.loaders import load_golden_passages


def test_parses_plain_lines(tmp_path):
    f = tmp_path / "bank.md"
    f.write_text(
        "Fyrsta setningin er góð.\nÖnnur setning líka.\n",
        encoding="utf-8",
    )
    anns = load_golden_passages(f)
    assert [a.text for a in anns] == [
        "Fyrsta setningin er góð.",
        "Önnur setning líka.",
    ]


def test_skips_headings_and_blanks(tmp_path):
    f = tmp_path / "bank.md"
    f.write_text(
        "# Heading\n\n## Subheading\n\nReal sentence one.\n\n   \nReal sentence two.\n",
        encoding="utf-8",
    )
    anns = load_golden_passages(f)
    assert [a.text for a in anns] == ["Real sentence one.", "Real sentence two."]


def test_goldens_have_no_errors(tmp_path):
    f = tmp_path / "bank.md"
    f.write_text("Allar setningar eru villulausar.\n", encoding="utf-8")
    anns = load_golden_passages(f)
    assert len(anns) == 1
    assert anns[0].errors == []


def test_source_is_filename(tmp_path):
    f = tmp_path / "golden_one.md"
    f.write_text("Setning.\n", encoding="utf-8")
    anns = load_golden_passages(f)
    assert anns[0].source == "golden_one.md"


def test_strips_blockquote_marker(tmp_path):
    f = tmp_path / "bank.md"
    f.write_text("> Tilvitnuð setning.\n>\n> Önnur tilvitnun.\n", encoding="utf-8")
    anns = load_golden_passages(f)
    assert [a.text for a in anns] == ["Tilvitnuð setning.", "Önnur tilvitnun."]


def test_directory_loads_all_md_sorted(tmp_path):
    (tmp_path / "b.md").write_text("Frá b skrá.\n", encoding="utf-8")
    (tmp_path / "a.md").write_text("Frá a skrá.\n", encoding="utf-8")
    (tmp_path / "ignore.txt").write_text("Not markdown.\n", encoding="utf-8")
    anns = load_golden_passages(tmp_path)
    # Sorted by filename: a.md before b.md; .txt ignored.
    assert [a.text for a in anns] == ["Frá a skrá.", "Frá b skrá."]
    assert [a.source for a in anns] == ["a.md", "b.md"]


def test_missing_path_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_golden_passages(tmp_path / "nope.md")
