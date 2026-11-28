"""UX review 2026-11-28, item 4: the times the owner reads are German time with its zone.

The host clock is UTC. `awb owner status` printed `since 18:01, ETA 18:11` with no zone and a lab window
`until ... UTC`; `awb winlab open --until HH:MM` read the time of the host. His rule of 2026-11-25: Europe/Berlin
with MEZ or MESZ.
"""
from __future__ import annotations

import datetime as dt

import pytest

from awb import cli, config, events, ownerwait, when, winlab
from tests import test_winlab_extend as wx

UTC = dt.timezone.utc
WINTER = dt.datetime(2026, 11, 28, 17, 1, tzinfo=UTC)
SUMMER = dt.datetime(2026, 7, 1, 17, 1, tzinfo=UTC)

owner = wx.owner


def test_the_formatter_says_mez_in_winter_and_mesz_in_summer():
    assert when.hm(WINTER, when.today(WINTER)) == "18:01 MEZ"
    assert when.hm(SUMMER, when.today(SUMMER)) == "19:01 MESZ"
    assert when.hm(WINTER, when.today(WINTER + dt.timedelta(days=1))) == "11-28 18:01 MEZ"
    assert when.full(WINTER) == "2026-11-28 18:01 MEZ" and when.full(SUMMER) == "2026-07-01 19:01 MESZ"


def test_the_german_day_starts_at_23_utc_in_winter():
    late = dt.datetime(2026, 11, 28, 23, 30, tzinfo=UTC)
    assert when.today(late) == dt.date(2026, 11, 29) and when.hm(late, when.today(late)) == "00:30 MEZ"
    assert when.full(dt.datetime(2026, 11, 28, 23, 30)) == "2026-11-29 00:30 MEZ"      # a naive time is UTC


def test_the_status_lines_do_not_follow_the_clock_of_the_host(tmp_path, monkeypatch):
    import time

    board = tmp_path / "shared" / "build"
    board.mkdir(parents=True)
    events.start("check", "C-301", board=board, now=WINTER, eta=WINTER + dt.timedelta(minutes=10))
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        lines = events.status_lines(board, WINTER + dt.timedelta(minutes=5))
    finally:
        monkeypatch.delenv("TZ")
        time.tzset()
    assert lines[1] == "  check C-301 since 18:01 MEZ, ETA 18:11 MEZ"


def test_until_reads_german_time_without_a_zone_of_the_tests(owner, monkeypatch, capsys):
    monkeypatch.setattr(winlab, "LOCAL_TZ", None)
    # the clock of the fixture is 10:00 UTC, 11:00 MEZ: 18:00 is his 18:00, 17:00 UTC
    assert winlab.until_end("18:00", wx.T0) == dt.datetime(2026, 11, 5, 17, 0, tzinfo=UTC)
    assert winlab.until_end("18:00", dt.datetime(2026, 7, 1, 10, 0, tzinfo=UTC)) == dt.datetime(
        2026, 7, 1, 16, 0, tzinfo=UTC)
    assert cli.main(["winlab", "open", wx.MACHINE, "--until", "18:00", "--project", wx.PROJECT]) == 0
    out = capsys.readouterr().out.strip()
    assert out == ("lab machine %s: window open for %s until 2026-11-05 17:00 UTC (420 min): ends 18:00 MEZ"
                   % (wx.MACHINE, wx.PROJECT))


def test_until_echoes_the_end_of_an_extension_with_its_zone(owner, capsys):
    assert cli.main(["winlab", "open", wx.MACHINE, "--minutes", "60", "--project", wx.PROJECT]) == 0
    assert capsys.readouterr().out.strip().endswith("(60 min)")
    assert cli.main(["winlab", "open", wx.MACHINE, "--until", "20:00", "--project", wx.PROJECT]) == 0
    assert capsys.readouterr().out.strip().endswith("(was 2026-11-05 11:00 UTC): ends 20:00 MEZ")
    assert cli.main(["winlab", "open", wx.MACHINE, "--until", "19:00", "--project", wx.PROJECT]) == 0
    assert capsys.readouterr().out.strip().endswith("it ended later already: ends 20:00 MEZ")


def test_the_window_item_of_the_owner_status_is_german_time(owner):
    winlab.open_(wx.MACHINE, 30, wx.PROJECT, extend=True)
    assert [i.text for i in ownerwait.winlab_items(now=wx.minutes(10))] == [
        "lab machine window open for %s until 2026-11-05 11:30 MEZ" % wx.PROJECT]
