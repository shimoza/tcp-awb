"""A timer job stayed under "Running now" for good (bug hunt of 2026-12-23). The observer writes the start of a run
that lasts a minute and its end when a tick sees the unit finished. When the next run of the unit began before a
tick saw the long one end, the observer forgot the open start: the short run that followed wrote no end, and the
owner page showed "timer job awb-import-auto since 11:00" hours later."""
from __future__ import annotations

from awb import events
from tests.test_events_phase2 import _unit, at, board  # noqa: F401 (fixture)

UNIT = "awb-import-auto"


def test_the_start_of_a_long_run_is_closed_when_the_next_run_has_begun(board):  # noqa: F811
    seen = events.observe_jobs([_unit(UNIT, at(-30), False, exit_=at(-29))], None, board=board, now=at(0))
    # run A is long: its start is written while it runs
    seen = events.observe_jobs([_unit(UNIT, at(1), True)], seen, board=board, now=at(3))
    assert [r["id"] for r in events.running_now(events.read(board), at(3))] == [UNIT]
    # no tick sees A end: the next one finds run B, short and fine, already over
    seen = events.observe_jobs([_unit(UNIT, at(5), False, exit_=at(5.1))], seen, board=board, now=at(6))
    assert events.running_now(events.read(board), at(6)) == []
    rows = events.read(board)
    assert [(e["ev"], e["id"]) for e in rows] == [("start", UNIT), ("end", UNIT)]
    assert rows[1]["outcome"] == "ok" and rows[1]["t"] == events._z(at(5))
    # later short runs write nothing more, and hours later nothing runs
    for n in range(7, 12):
        seen = events.observe_jobs([_unit(UNIT, at(n), False, exit_=at(n + 0.1))], seen, board=board, now=at(n + 0.5))
    assert len(events.read(board)) == 2 and events.running_now(events.read(board), at(200)) == []


def test_a_run_whose_end_was_seen_gets_no_second_end(board):  # noqa: F811
    seen = events.observe_jobs([_unit(UNIT, at(-30), False, exit_=at(-29))], None, board=board, now=at(0))
    seen = events.observe_jobs([_unit(UNIT, at(1), True)], seen, board=board, now=at(3))
    seen = events.observe_jobs([_unit(UNIT, at(1), False, exit_=at(4))], seen, board=board, now=at(4.5))
    seen = events.observe_jobs([_unit(UNIT, at(5), False, exit_=at(5.1))], seen, board=board, now=at(6))
    assert [e["ev"] for e in events.read(board)] == ["start", "end"]
