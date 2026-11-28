"""UX review 2026-11-28, item 10: the friction counter counts an event once.

From 2026-11-20 to 2026-11-27 every third owner event stood twice in events.tsv in the same second (the prompt hook
ran twice). A hook event that repeats the last line within two seconds is not written and `awb ux report` leaves
such pairs of the past weeks out.
"""
from __future__ import annotations

import datetime as dt

import pytest

from awb import cli, config, ux

UTC = dt.timezone.utc
FRIDAY = dt.datetime(2026, 11, 27, 9, 30, tzinfo=UTC)


@pytest.fixture
def world(home, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "paths", lambda: home)
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    monkeypatch.setattr(config, "is_build_user", lambda: False)
    clock = {"at": FRIDAY}
    monkeypatch.setattr(ux, "now", lambda: clock["at"])
    monkeypatch.setattr(ux, "classify", lambda text, phrases=None: "nudge" if text else None)
    desk = tmp_path / "desk"
    desk.mkdir()
    return home, clock, {"cwd": str(desk), "prompt": "go on"}


def rows(home) -> list[list[str]]:
    path = home.shared / "ux" / "events.tsv"
    return [ln.split("\t") for ln in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_the_same_prompt_event_within_two_seconds_is_written_once(world):
    home, clock, data = world
    assert ux.hook_event("prompt", data) == "nudge"
    clock["at"] = FRIDAY + dt.timedelta(seconds=2)
    assert ux.hook_event("prompt", data) is None
    assert [(r[1], r[2], r[4]) for r in rows(home)] == [("owner", "desk", "nudge")]


def test_the_same_event_three_seconds_later_is_a_new_event(world):
    home, clock, data = world
    ux.hook_event("prompt", data)
    clock["at"] = FRIDAY + dt.timedelta(seconds=3)
    assert ux.hook_event("prompt", data) == "nudge"
    assert len(rows(home)) == 2


def test_another_class_or_another_user_in_the_same_second_is_kept(world, monkeypatch):
    home, clock, data = world
    ux.hook_event("prompt", data)
    assert ux.hook_event("pre-compact", data) == "compaction"
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    assert ux.hook_event("pre-compact", data) == "compaction"
    assert [(r[1], r[4]) for r in rows(home)] == [("owner", "nudge"), ("owner", "compaction"), ("work", "compaction")]


def test_two_equal_notes_in_one_second_are_both_kept(world):
    home, clock, data = world
    for _ in range(2):
        ux.append(ux.line(ux.NOTE_CLASS, "desk", "-", "owner", "the same note"), home)
    assert len(rows(home)) == 2
    assert len(ux.without_doubles(ux.read(home))) == 2


def test_the_report_leaves_the_doubles_of_past_weeks_out(world, capsys):
    home, clock, data = world
    for seconds in (0, 0, 1, 60):
        ux.append(ux.line("nudge", "desk", "-", "owner", at=FRIDAY + dt.timedelta(seconds=seconds)), home)
    ux.append(ux.line("nudge", "project", "-", "work", at=FRIDAY + dt.timedelta(seconds=60)), home)
    assert len(ux.read(home)) == 5
    assert [e["at"].second + 60 * (e["at"].minute - 30) for e in ux.without_doubles(ux.read(home))] == [0, 60, 60]
    assert cli.main(["ux", "report", "--since", "2026-11-23"]) == 0
    out = capsys.readouterr().out
    assert [ln.split() for ln in out.splitlines() if ln.startswith("nudge")] == [["nudge", "3", "+3"]]


def test_the_report_keeps_equal_lines_of_the_work_side(world):
    home, clock, data = world
    for _ in range(2):
        ux.append(ux.line("nudge", "project", "-", "work", at=FRIDAY), home)
    assert len(ux.without_doubles(ux.read(home))) == 2
