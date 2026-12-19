"""Ask 2026-12-19-tcp-q4zj-1: `awb ledger add` without --project inside a project folder recorded project none and
no command could set it. Now add takes the project of the folder, and `awb ledger rename --set-project C` sets the
project of one entry; a project session sets only its own code, also on an entry recorded with project none.
Every code here is invented."""
from __future__ import annotations

import json

from awb import ledger
from tests.test_ledger_drop import DAY, HOST, OTHER, outside, run, week_rows  # noqa: F401


def _in_project(monkeypatch, tmp_path, code=HOST):
    d = tmp_path / code
    d.mkdir()
    monkeypatch.chdir(d)


def test_add_inside_a_project_folder_takes_its_code(home, monkeypatch, tmp_path, capsys):
    _in_project(monkeypatch, tmp_path)
    code, out, _err = run(["ledger", "add", "--kind", "proof", "--done", "A test plan", "--date", DAY], capsys)
    assert code == 0 and week_rows(home)[-1]["project"] == HOST, out
    code, _out, _err = run(["ledger", "add", "--kind", "proof", "--done", "Other work", "--date", DAY,
                            "--project", "none"], capsys)
    assert code == 0 and week_rows(home)[-1]["project"] == "none"


def test_add_outside_a_project_stays_none(home, outside, capsys):
    code, _out, _err = run(["ledger", "add", "--kind", "proof", "--done", "Desk work", "--date", DAY], capsys)
    assert code == 0 and week_rows(home)[-1]["project"] == "none"


def test_a_project_session_sets_its_own_project_on_a_none_entry(home, monkeypatch, tmp_path, capsys):
    ledger.add("proof", "A test plan and cost", project="none", day=DAY, p=home)
    ledger.add("proof", "A test plan of another", project=OTHER, day=DAY, p=home)
    _in_project(monkeypatch, tmp_path)
    code, _out, err = run(["ledger", "rename", "--date", DAY, "--match", "test plan", "--set-project", OTHER],
                          capsys)
    assert code != 0 and "only its own project" in err
    code, out, err = run(["ledger", "rename", "--date", DAY, "--match", "test plan", "--set-project", HOST],
                         capsys)
    assert code == 0, err
    rows = week_rows(home)
    assert [r["project"] for r in rows] == [HOST, OTHER] and rows[0]["done"] == "A test plan and cost", rows
    assert "new project: %s" % HOST in out
    dropped = (home.ledger / ledger.DROPPED_DIR / ledger.week_file(home, DAY).name).read_text(encoding="utf-8")
    assert json.loads(dropped.splitlines()[0])["entry"]["project"] == "none"


def test_rename_needs_a_new_text_or_a_project(home, outside, capsys):
    ledger.add("proof", "A test plan", project="none", day=DAY, p=home)
    code, _out, err = run(["ledger", "rename", "--date", DAY, "--match", "test plan"], capsys)
    assert code != 0 and "--done NEW or --set-project C" in err and week_rows(home)[0]["project"] == "none"
