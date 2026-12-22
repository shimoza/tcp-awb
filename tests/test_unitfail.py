"""A failed unit stays on the owner's list until systemd says it ran again with success (awb/unitfail.py).

A row of failed.json leaves only when the unit is loaded, its result is success and its last run started after the
row's time. The unit names are invented; systemctl is a fake."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from awb import unitfail

UNIT = "awb-example-weekly.service"
TIMER = "awb-example-weekly.timer"
SINCE = "2026-12-21T06:04:00Z"
SINCE_EPOCH = 1797833040          # 2026-12-21T06:04:00Z


def _block(unit, load, result, start):
    lines = ["Id=%s" % unit, "LoadState=%s" % load, "Result=%s" % result]
    if unit.endswith(".service"):
        lines.append("ExecMainStartTimestamp=%s" % start)
    return "\n".join(lines) + "\n"


def _systemctl(*blocks, rc=0):
    def run(cmd, **kw):
        assert cmd[:2] == ["systemctl", "show"]
        return SimpleNamespace(returncode=rc, stdout="\n".join(blocks), stderr="")
    return run


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv(unitfail.STATE_ENV, str(tmp_path))

    def write(unit=UNIT):
        unitfail.save({unit: {"result": "exit-code", "since": SINCE, "mail": "sent"}})
        return [{"unit": unit, "result": "exit-code", "since": SINCE}]
    return write


def test_the_time_of_the_row_is_the_epoch_the_cases_use():
    import datetime as dt
    assert int(dt.datetime(2026, 12, 21, 6, 4, tzinfo=dt.timezone.utc).timestamp()) == SINCE_EPOCH


def test_a_unit_systemd_does_not_know_stays(state):
    rows = state()
    assert unitfail.current(run=_systemctl(_block(UNIT, "not-found", "success", ""))) == rows


def test_success_without_a_start_time_stays(state):
    rows = state()
    assert unitfail.current(run=_systemctl(_block(UNIT, "loaded", "success", ""))) == rows


def test_success_with_a_start_before_the_failure_stays(state):
    rows = state()
    run = _systemctl(_block(UNIT, "loaded", "success", "@%d" % (SINCE_EPOCH - 60)))
    assert unitfail.current(run=run) == rows
    run = _systemctl(_block(UNIT, "loaded", "success", "@%d" % SINCE_EPOCH))
    assert unitfail.current(run=run) == rows


def test_success_with_a_later_start_leaves(state):
    state()
    run = _systemctl(_block(UNIT, "loaded", "success", "@%d" % (SINCE_EPOCH + 60)))
    assert unitfail.current(run=run) == []


def test_a_start_time_in_another_form_stays(state):
    rows = state()
    run = _systemctl(_block(UNIT, "loaded", "success", "Tue 2026-12-22 07:04:00 UTC"))
    assert unitfail.current(run=run) == rows


def test_a_timer_leaves_by_the_start_of_its_service(state):
    rows = state(TIMER)
    service = TIMER[:-len(".timer")] + ".service"
    early = _systemctl(_block(TIMER, "loaded", "success", ""), _block(service, "loaded", "success", ""))
    assert unitfail.current(run=early) == rows
    late = _systemctl(_block(TIMER, "loaded", "success", ""),
                      _block(service, "loaded", "success", "@%d" % (SINCE_EPOCH + 3600)))
    assert unitfail.current(run=late) == []
    gone = _systemctl(_block(TIMER, "not-found", "success", ""),
                      _block(service, "loaded", "success", "@%d" % (SINCE_EPOCH + 3600)))
    assert unitfail.current(run=gone) == rows


def test_a_failed_result_and_a_silent_systemctl_keep_the_row(state):
    rows = state()
    run = _systemctl(_block(UNIT, "loaded", "exit-code", "@%d" % (SINCE_EPOCH + 60)))
    assert unitfail.current(run=run) == rows
    assert unitfail.current(run=_systemctl("", rc=1)) == rows


def test_the_question_asks_load_state_and_start_time_in_unix_form(state):
    state(TIMER)
    asked = []

    def run(cmd, **kw):
        asked.append(cmd)
        return SimpleNamespace(returncode=0, stdout=_block(TIMER, "loaded", "success", ""), stderr="")
    unitfail.current(run=run)
    assert "--timestamp=unix" in asked[-1] and "Id,Result,LoadState,ExecMainStartTimestamp" in asked[-1]
    assert asked[-1][-2:] == [TIMER, TIMER[:-len(".timer")] + ".service"]
