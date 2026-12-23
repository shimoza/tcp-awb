"""The minute timer reads an import report once, the layout of a PDF measures a word once (2026-12-23).

Each sealed report is a decryption in the vault daemon: 115 of them took 36 of the 45 seconds of
`awb owner status --write`, every minute. Codes and invented names only.
"""
from __future__ import annotations

import json
import os

import pytest

from awb import candidates, importcmd, offered, pdf
from awb.tcp import owner, ownerextra
from tests import fixtures as fx

CODE = fx.CUSTOMER_CODE


@pytest.fixture
def reports(home, monkeypatch, tmp_path):
    """Seven reports of one customer, 21 to 27 November: the 24th wrote no copy; and the reads of the run."""
    folder = home.private_reports / CODE
    folder.mkdir(parents=True)
    for day in range(21, 28):
        rows = "" if day == 24 else "".join("| F-AAA%d | a | b | c | d | /x/F-AAA%d.txt |\n" % (n, n)
                                             for n in range(2, 2 + day % 3 + 1))
        (folder / ("2026-11-%d-101500.md" % day)).write_text("# report\n\n## Files\n\n" + rows, encoding="utf-8")
    monkeypatch.setattr(owner, "read_counts", lambda p: {CODE: {}})
    monkeypatch.setattr(owner, "REUSE", tmp_path / "status" / "status.json")
    (tmp_path / "status").mkdir()
    read = []
    real = candidates.read_report
    monkeypatch.setattr(candidates, "read_report", lambda path: read.append(path.name) or real(path))
    return folder, read


def without_memory(home, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(owner, "REUSE", None)
        return owner.imports(home)


def test_the_second_run_reads_no_report_and_says_the_same(home, reports, monkeypatch):
    _, read = reports
    want = without_memory(home, monkeypatch)
    assert [r["stamp"][8:10] for r in want[CODE]] == ["27", "26", "25", "23", "22"]
    read.clear()
    assert owner.imports(home) == want
    assert len(read) == 6                       # the oldest is past the five the page shows
    read.clear()
    assert owner.imports(home) == want
    assert read == []


def test_a_new_and_a_changed_report_are_read(home, reports, monkeypatch):
    folder, read = reports
    owner.imports(home)
    read.clear()
    one = "## Files\n\n| F-AAA2 | a | b | c | d | /x/F-AAA2.txt |\n"
    (folder / "2026-11-28-101500.md").write_text(one, encoding="utf-8")
    (folder / "2026-11-26-101500.md").write_text(one * 2, encoding="utf-8")
    got = owner.imports(home)
    assert sorted(read) == ["2026-11-26-101500.md", "2026-11-28-101500.md"]
    assert got == without_memory(home, monkeypatch)


def test_other_code_or_a_file_others_can_read_voids_the_counts(home, reports, monkeypatch):
    _, read = reports
    owner.imports(home)
    kept = owner.REUSE.parent / ownerextra.MEMORY_FILE
    assert os.stat(kept).st_mode & 0o777 == 0o600
    text = kept.read_text(encoding="utf-8")
    assert CODE not in text and "F-AAA" not in text and "101500" not in text
    read.clear()
    kept.chmod(0o640)
    owner.imports(home)
    assert len(read) == 6
    kept.unlink()
    owner.imports(home)
    read.clear()
    monkeypatch.setattr(ownerextra.ReportCounts, "_mark", staticmethod(lambda: "another release"))
    owner.imports(home)
    assert len(read) == 6


def test_a_broken_memory_file_is_read_as_empty(home, reports, monkeypatch):
    want = without_memory(home, monkeypatch)
    kept = owner.REUSE.parent / ownerextra.MEMORY_FILE
    for broken in ("", "[]", '{"mark": 1}', json.dumps({"mark": ownerextra.ReportCounts._mark(), "reports": []})):
        kept.write_text(broken, encoding="utf-8")
        kept.chmod(0o600)
        assert owner.imports(home) == want


def test_a_report_that_cannot_be_read_gives_no_import_of_that_customer(home, reports, monkeypatch):
    monkeypatch.setattr(candidates, "read_report", lambda path: 1 / 0)
    assert owner.imports(home) == {}


def test_every_other_caller_reads_the_reports(home, reports, monkeypatch):
    monkeypatch.setattr(owner, "REUSE", None)
    monkeypatch.setattr(importcmd, "_imports", lambda p, c: [("2026-11-27-101500", [1], {})])
    assert owner.imports(home) == {CODE: [{"n": 1, "stamp": "2026-11-27-101500", "files": 1, "folder": False}]}


# ------------------------------------------------------------------ the two caches of the dataset build


def test_the_comparing_form_of_a_name_is_made_once(monkeypatch):
    offered.key.cache_clear()
    made = []
    real = offered.norm
    monkeypatch.setattr(offered, "norm", lambda text: made.append(text) or real(text))
    assert [offered.key("Elastic Load Balancing") for _ in range(3)] == ["elasticloadbalanc"] * 3
    assert made == ["Elastic Load Balancing"]


def test_a_word_is_measured_once_per_pdf_and_no_text_is_kept_after_it(monkeypatch):
    encoded = []
    real = pdf._encode
    monkeypatch.setattr(pdf, "_encode", lambda text: encoded.append(text) or real(text))
    assert pdf._width("Straße", "r", 10) * 2 == pdf._width("Straße", "r", 20)
    assert encoded == ["Straße"]
    assert pdf._width("Straße", "b", 10) != pdf._width("Straße", "r", 10)
    pdf.render([pdf.plain("p", "some words of a text " * 50)], "title")
    assert pdf._units.cache_info().currsize == 0
