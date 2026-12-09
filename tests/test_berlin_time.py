"""His word of 2026-12-02: every time he reads is German time (Europe/Berlin) with MEZ or MESZ.

A project session told him "send 1519 and 1520, versions 1419 and 1501 are outdated": the put names carried the UTC
minute. The board said CET, the wait history UTC, `awb import CODE --redo-list` UTC. The stamp of an import stays UTC:
it names the private report and he types it, so it is shown with its German time beside it and every old stamp works.
"""
from __future__ import annotations

import datetime as dt

from awb import bucket_layout, build, handover, importcmd, importfail, projects, rulesync, when
from awb.tcp import board, keys_exchange

UTC = dt.timezone.utc


def test_the_helper_follows_both_switch_dates():
    # 2026-03-29 01:00 UTC: 02:00 MEZ becomes 03:00 MESZ
    assert when.full(dt.datetime(2026, 3, 29, 0, 59, tzinfo=UTC)) == "2026-03-29 01:59 MEZ"
    assert when.full(dt.datetime(2026, 3, 29, 1, 0, tzinfo=UTC)) == "2026-03-29 03:00 MESZ"
    # 2026-10-25 01:00 UTC: 03:00 MESZ becomes 02:00 MEZ, the hour 02:xx comes twice and the zone tells them apart
    assert when.german(dt.datetime(2026, 10, 25, 0, 30, tzinfo=UTC)) == "25.10.2026 02:30 MESZ"
    assert when.german(dt.datetime(2026, 10, 25, 1, 30, tzinfo=UTC)) == "25.10.2026 02:30 MEZ"
    assert when.hhmm(dt.datetime(2026, 12, 2, 14, 19, tzinfo=UTC)) == "1519"
    assert when.hhmm(dt.datetime(2026, 7, 2, 14, 19, tzinfo=UTC)) == "1619"


def test_a_shown_time_reads_back_on_both_sides_of_the_switch():
    for t in (dt.datetime(2026, 3, 29, 0, 59, tzinfo=UTC), dt.datetime(2026, 3, 29, 1, 0, tzinfo=UTC),
              dt.datetime(2026, 10, 25, 0, 30, tzinfo=UTC), dt.datetime(2026, 10, 25, 1, 30, tzinfo=UTC)):
        assert when.parse_full(when.full(t)) == t
    assert when.parse_full("2026-12-02 16:16") == dt.datetime(2026, 12, 2, 16, 16, tzinfo=UTC)   # the old form
    assert when.parse_full("tomorrow") is None


def test_an_old_utc_stamp_is_still_a_stamp_and_shows_its_german_time():
    assert when.of_stamp("2026-12-02-151628") == dt.datetime(2026, 12, 2, 15, 16, 28, tzinfo=UTC)
    assert when.stamp_shown("2026-12-02-151628") == "2026-12-02-151628 (16:16 MEZ)"
    assert when.stamp_shown("2026-07-02-151628") == "2026-07-02-151628 (17:16 MESZ)"
    assert when.stamp_shown("2026-12-02-233000") == "2026-12-02-233000 (2026-12-03 00:30 MEZ)"
    assert when.stamp_shown("not-a-stamp") == "not-a-stamp"
    # --redo still takes the stamp as he reads it, unchanged
    assert importcmd.redo_choice("2026-12-02-151628") == "2026-12-02-151628"
    assert importfail.redo_command("tcp-q7m4", "2026-12-02-151628") == "awb import tcp-q7m4 --redo 2026-12-02-151628"


def test_the_redo_list_and_the_failure_lines_show_german_time(monkeypatch):
    rows = [{"stamp": "2026-12-02-151628", "project": "tcp-q7m4", "file": "F-ABCD", "kind": "pdf", "state": "failed",
             "copy": "-", "original": "vault", "customer": "CUST-Q7M4"}]
    line = importfail.lines(rows)[0]
    assert "import 2026-12-02-151628 (16:16 MEZ): 1 file(s) failed" in line
    assert line.endswith("awb import tcp-q7m4 --redo 2026-12-02-151628")
    monkeypatch.setattr(importcmd, "_imports", lambda p, c: [("2026-07-02-151628", [1, 2], {})])
    assert importcmd.redo_list(None, "CUST-Q7M4") == [
        "1  2026-07-02-151628  2026-07-02 17:16 MESZ  2 file(s)  folder import: no"]


def test_a_put_name_carries_the_german_minute_and_date(monkeypatch):
    class Body:
        pass

    monkeypatch.setattr(keys_exchange, "_now", lambda: dt.datetime(2026, 12, 2, 23, 19, tzinfo=UTC))
    req = {"project": "tcp-q7m4", "kind": "offer", "lang": "en", "name": "x.md"}
    base, ext, kind, lang, notes = keys_exchange.put_key_parts(None, req, Body())
    # the layout of 2026-12-05: the month folder and, for a second issue, the stamp are German time; a Markdown
    # lies in src/ of the folder (2026-12-09)
    assert base == "2026-12/tcp-q7m4/src/offer" and ext == ".md"
    assert bucket_layout.stamp(keys_exchange._now()) == "2026-12-03-0019"
    monkeypatch.setattr(keys_exchange, "_now", lambda: dt.datetime(2026, 7, 2, 14, 19, tzinfo=UTC))
    assert keys_exchange.put_key_parts(None, req, Body())[0] == "2026-07/tcp-q7m4/src/offer"
    assert bucket_layout.stamp(keys_exchange._now()) == "2026-07-02-1619"


def test_the_board_names_mez_and_mesz_never_cet():
    assert board.when("2026-12-02T09:52:00+00:00") == "02.12.2026 10:52 MEZ"
    assert board.when("2026-07-02T09:52:00Z".replace("Z", "+00:00")) == "02.07.2026 11:52 MESZ"


def test_build_lines_show_german_time_and_the_hand_over_reads_both_forms():
    since = dt.datetime(2026, 12, 2, 15, 16, tzinfo=UTC)
    assert build._since_shown(since) == "2026-12-02 16:16 MEZ"
    assert build._since(since.replace(tzinfo=None)) == "2026-12-02 15:16"     # the mark files keep their form
    now = dt.datetime(2026, 12, 2, 16, 0, tzinfo=UTC)
    lines = ["C-101  failed  since 2026-12-02 16:16 MEZ  a check of a branch, result in runs/C-101/1/",
             "C-102  failed  since 2026-11-29 16:16 MEZ  a check of a branch, result in runs/C-102/1/"]
    assert handover.open_build_lines(lines, now) == lines[:1]


def test_the_rules_tell_sessions_to_give_german_time():
    assert "MEZ or MESZ" in projects.TIME_RULE and "import stamp" in projects.TIME_RULE
    line = "- Files for him leave with `awb xchg put FILE` (the lab bucket, from-session/<date>/). " + \
        projects.PUT_KEY_RULE
    starts = [(start, marker, text) for start, marker, text in rulesync.CLAUDE_APPEND if text == projects.TIME_RULE]
    assert starts and line.startswith(starts[0][0]) and starts[0][1] not in line
