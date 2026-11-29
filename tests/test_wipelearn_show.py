"""`awb wipe-learn show [ID...]` (awb/wipelearn.py): the owner sees the value of a waiting review row and the line of
the original around it, on his own terminal only. Names from tests/fixtures.py only."""
from __future__ import annotations

import pytest

from awb import intake, wipelearn, wipelearn_show
from tests import fixtures as fx

CALLER = "Sicherung"
TITLE = "Herr %s hat angerufen, %s auch.\n" % (CALLER, fx.CUSTOMER_FORMS[0])


@pytest.fixture
def waiting(home, monkeypatch):
    monkeypatch.setattr(wipelearn, "pack_check", lambda values: {v: (True, "") for v in values})
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    f = home.inbox / "anruf.md"
    f.write_text(TITLE, encoding="utf-8")
    intake.run([f], fx.CUSTOMER_CODE, home, learn=True)
    rows = [r for r in wipelearn._read_rows(wipelearn.review_file(home), 10) if r[1] == "waiting"]
    assert rows
    return rows


def test_show_prints_the_value_and_the_marked_line(home, waiting):
    out = wipelearn_show.show(home, tty=True)
    text = "\n".join(out)
    assert waiting[0][0] in text
    assert ">>%s<<" % CALLER in text and "Herr" in text and "angerufen" in text
    one = wipelearn_show.show(home, [waiting[0][0], "WL-9999"], tty=True)
    assert one[-1] == "WL-9999: no such review row"


def test_show_writes_nothing(home, waiting):
    before = {f: f.stat().st_mtime_ns for f in home.vault.rglob("*") if f.is_file()}
    wipelearn_show.show(home, tty=True)
    after = {f: f.stat().st_mtime_ns for f in home.vault.rglob("*") if f.is_file()}
    assert before == after


def test_show_refuses_a_pipe_an_assistant_session_and_the_work_user(home, waiting, monkeypatch):
    with pytest.raises(wipelearn.LearnError):
        wipelearn_show.show(home, tty=False)
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(wipelearn.LearnError):
        wipelearn_show.show(home, tty=True)
    monkeypatch.delenv("CLAUDECODE")
    monkeypatch.setattr(wipelearn_show.config, "is_work_user", lambda: True)
    with pytest.raises(wipelearn.LearnError):
        wipelearn_show.show(home, tty=True)


def test_the_cli_refuses_to_a_pipe_and_list_names_show(home, waiting, capsys):
    assert wipelearn.main(["show"]) == 1
    cap = capsys.readouterr()
    assert CALLER not in cap.out + cap.err
    assert wipelearn.main(["list"]) == 0
    out = capsys.readouterr().out
    assert out.rstrip().endswith("awb wipe-learn show to see the values (owner only)")
    assert CALLER not in out


def test_mark_line():
    assert wipelearn_show._mark_line("a\nb  Wort  c", "wort", 10) == "b >>Wort<< c"
    assert wipelearn_show._mark_line("nichts", "Wort") is None
