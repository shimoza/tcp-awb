"""`awb clean doctor` on macOS (the owner's MacBook, 2026-12-14): it names Python, the laptop home, poppler and the local
model as on Windows; before, a Mac got the lines of Linux and no word about poppler or the model."""
import sys
import warnings
from pathlib import Path
from types import SimpleNamespace

import pytest

from awb import clean, portable


def _refused(*args, **kwargs):
    raise OSError("no answer")


def test_the_doctor_on_a_mac_names_python_home_poppler_and_the_model(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("AWB_LAPTOP_HOME", str(tmp_path / "none"))
    monkeypatch.setattr(portable.shutil, "which", lambda name: None)
    monkeypatch.setattr(clean, "doctor_targets", lambda: [])
    silent = SimpleNamespace(open=_refused)
    text = "\n".join(clean.doctor(opener=silent, model_opener=silent)[0])
    assert "python: " in text and "awb clean init makes it" in text
    assert "pdftotext MISSING" in text and "brew install poppler" in text
    assert "local model: no answer" in text and "poppler-windows" not in text


def test_a_mac_gets_no_setx_line_for_the_model(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("AWB_CLEAN_LLM_MODEL", raising=False)

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self, n):
            return b'{"data": [{"id": "tiny-model-q4"}]}'

    lines = clean.model_lines(url="http://127.0.0.1:4891/v1/chat/completions",
                              opener=SimpleNamespace(open=lambda *a, **k: Answer()))
    assert "export AWB_CLEAN_LLM_MODEL" in lines[-1] and "setx" not in lines[-1]


def test_a_folder_stands_for_the_files_in_it(tmp_path):
    room = tmp_path / "transcripts"
    (room / "older").mkdir(parents=True)
    for name in ("b.vtt", "a.txt", ".DS_Store", "older/c.txt"):
        (room / name).write_text("x", encoding="utf-8")
    assert clean.expand_files([str(room)]) == [room / "a.txt", room / "b.vtt"]
    assert clean.expand_files([str(room / "a.txt")]) == [room / "a.txt"]
    empty = tmp_path / "empty"
    empty.mkdir()
    assert clean.expand_files([str(empty)]) == [empty], "an empty folder is reported, not passed over"


def test_a_pdf_without_poppler_on_a_mac_is_named_as_such(monkeypatch):
    from awb.extract import pdf

    monkeypatch.setattr(sys, "platform", "darwin")
    assert "brew install poppler" in pdf.missing_note()
    assert clean._pdf_missing(SimpleNamespace(notes=[pdf.missing_note()]))


def test_the_system_links_of_a_mac_pass_and_every_other_link_is_refused(monkeypatch):
    own = Path("/Volumes/work/link")                  # this host has neither folder of a Mac: the links are named
    links = ("/var", "/tmp", str(own), "/private/var/folders/x/link")
    monkeypatch.setattr(Path, "is_symlink", lambda p: str(p) in links)
    with pytest.raises(clean.CleanError):
        clean._no_links(Path("/var/folders/x/clean"))
    monkeypatch.setattr(sys, "platform", "darwin")
    clean._no_links(Path("/var/folders/x/clean"))
    with pytest.raises(clean.CleanError):
        clean._no_links(own / "clean")
    with pytest.raises(clean.CleanError):
        clean._no_links(Path("/var/folders/x/link/clean"))


def test_a_block_of_both_base64_alphabets_is_read_without_a_warning():
    from awb.extract import text

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert text._base64_bytes("ab-/cd_+") == text._base64_bytes("ab+/cd/+")
