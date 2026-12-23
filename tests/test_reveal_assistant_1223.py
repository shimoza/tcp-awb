"""`awb reveal` ran inside an assistant session of the owner user (bug hunt of 2026-12-23) and wrote the named text
where that session reads it, while `awb fetch`, `awb vault show`, `awb bucket put --reveal` and
`awb report --reveal` refuse there and awb/period.py says "like `awb reveal`". Names of tests/fixtures.py only."""
from __future__ import annotations

import pytest

from awb import reveal
from tests import fixtures as fx


def _text(home):
    from awb import register

    code = next(e.code for e in register.load(home.register) if e.form == fx.CUSTOMER_FORMS[0])
    return "The offer for %s is ready.\n" % code


@pytest.mark.parametrize("name", ["CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"])
def test_inside_an_assistant_session_nothing_is_written(home, tmp_path, monkeypatch, capsys, name):
    src, out = tmp_path / "offer.md", tmp_path / "named.md"
    src.write_text(_text(home), encoding="utf-8")
    monkeypatch.setenv(name, "1")
    assert reveal.main([str(src), "--out", str(out)]) == 2
    assert capsys.readouterr().err.strip() == ("awb reveal: the names are never put back inside an assistant "
                                               "session; run it in your own terminal")
    assert not out.exists()
    with pytest.raises(reveal.RevealError):
        reveal.write_named(_text(home), out, home)
    assert not out.exists()


def test_in_his_own_terminal_it_still_writes(home, tmp_path, capsys):
    src, out = tmp_path / "offer.md", tmp_path / "named.md"
    src.write_text(_text(home), encoding="utf-8")
    assert reveal.main([str(src), "--out", str(out)]) == 0
    assert fx.CUSTOMER_FORMS[0] in out.read_text(encoding="utf-8")
