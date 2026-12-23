"""The laptop's measure of 2026-12-23: one leak that the cleaning itself does not have (the Russian dictionary was read
only after the laptop home had become a throw-away one), and 41 of 66 pieces missed by the model with no word why."""
from __future__ import annotations

import io
import json
import os
import socket
import urllib.error

import pytest

from awb import cleanlm, dewords, laptop
from awb.intake.wipe import talk


def test_the_measure_reads_the_russian_dictionary_of_the_laptop_not_of_its_throw_away_home(tmp_path, monkeypatch):
    home = tmp_path / "awb-laptop"
    home.mkdir()
    monkeypatch.setenv(laptop.HOME_ENV, str(home))
    seen = []
    real = dewords.load_russian
    monkeypatch.setattr(dewords, "load_russian", lambda *a: seen.append(os.environ.get(laptop.HOME_ENV)) or real(*a))
    talk._russian_words.cache_clear()
    try:
        cleanlm.measure(only=["harmless_de"], say=lambda line: None)
    finally:
        talk._russian_words.cache_clear()
    assert seen == [str(home)]


class _Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _model(monkeypatch, answer):
    m = cleanlm.Model("http://127.0.0.1:9/v1/chat/completions", "a-model", 1.0)

    def opened(req, timeout=None):
        if isinstance(answer, Exception):
            raise answer
        return _Answer(json.dumps({"choices": [{"message": {"content": answer}}]}).encode())
    monkeypatch.setattr(m.opener, "open", opened)
    return m


@pytest.mark.parametrize("answer, cause", [
    ("There are no names in this text about Quellwerk.", "answer without JSON"),
    ("  ", "empty answer"),
    (TimeoutError("timed out"), "timeout"),
    (urllib.error.URLError(socket.timeout("timed out")), "timeout"),
    (urllib.error.URLError(ConnectionRefusedError(61, "refused")), "no connection"),
    (urllib.error.HTTPError("http://127.0.0.1:9/", 500, "no", None, None), "HTTP 500"),
])
def test_a_missed_piece_names_its_cause_and_never_the_answer(monkeypatch, answer, cause):
    m = _model(monkeypatch, answer)
    assert m.ask("a piece") is None and m.missed == 1 and dict(m.causes) == {cause: 1}
    line = cleanlm.causes_text(m)
    assert line == " (asks without a list: %s 1)" % cause and "Quellwerk" not in line


def test_an_answer_that_is_read_has_no_cause(monkeypatch):
    m = _model(monkeypatch, "[]")
    assert m.ask("a piece") == [] and not m.causes and cleanlm.causes_text(m) == ""
