"""`awb clean doctor` on macOS (the owner's MacBook, 2026-12-14): it names Python, the laptop home, poppler and the local
model as on Windows; before, a Mac got the lines of Linux and no word about poppler or the model."""
import sys
from types import SimpleNamespace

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
