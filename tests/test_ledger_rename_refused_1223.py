"""A rename the entry rules refuse left a line in ledger/dropped/ all the same (bug hunt of 2026-12-23): the old
line was kept as dropped before the new one was made, so `--set-project` on a request ("a request has no project
of its own") wrote the record of a rename that never happened. Every code here is invented."""
from __future__ import annotations

from awb import ledger
from tests.test_ledger_drop import DAY, HOST, outside, request, run, week_rows  # noqa: F401
from tests.test_ledger_project_1219 import _in_project


def _request(home):
    return request("Looked at the quota of the test tenant", "10:00", "10:20", p=home)


def test_a_refused_rename_leaves_no_dropped_line_and_no_change(home, monkeypatch, tmp_path, capsys):
    _request(home)
    before = ledger.week_file(home, DAY).read_bytes()
    _in_project(monkeypatch, tmp_path)
    code, _out, err = run(["ledger", "rename", "--date", DAY, "--match", "looked", "--set-project", HOST], capsys)
    assert code != 0 and "a request has no project of its own" in err
    assert ledger.week_file(home, DAY).read_bytes() == before
    dropped = home.ledger / ledger.DROPPED_DIR / ledger.week_file(home, DAY).name
    assert not dropped.exists() or dropped.read_text(encoding="utf-8") == ""


def test_a_rename_that_is_done_still_keeps_the_old_line(home, monkeypatch, tmp_path, capsys):
    _request(home)
    _in_project(monkeypatch, tmp_path)
    code, _out, err = run(["ledger", "rename", "--date", DAY, "--match", "looked", "--done",
                           "Read the quota of the test tenant"], capsys)
    assert code == 0, err
    assert week_rows(home)[0]["done"] == "Read the quota of the test tenant"
    dropped = (home.ledger / ledger.DROPPED_DIR / ledger.week_file(home, DAY).name).read_text(encoding="utf-8")
    assert dropped.count('"action": "rename"') == 1 and "Looked at the quota" in dropped
