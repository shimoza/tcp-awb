"""2026-12-22: after a deploy a timer of one minute failed six times in six minutes and mailed each time, and the build
runner's planned exit for its restart mailed as a failure. The nightly cross check sent its control lines from a folder
that is no project, where the prompt hook refuses every call."""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from types import SimpleNamespace

from awb import buildrun, crosscheck, unitfail
from tests import fixtures as fx

NOW = dt.datetime(2026, 12, 22, 20, 47, tzinfo=dt.timezone.utc)
UNIT = "awb-owner-status.service"


def _run(cmd, **kw):
    return SimpleNamespace(returncode=0, stdout="a line of the run\n", stderr="")


def _fail(sent, minutes, env=None, word="sent"):
    return unitfail.handle(UNIT, env=env or {"MONITOR_SERVICE_RESULT": "timeout"}, run=_run,
                           send=lambda s, b: sent.append(b) or word, check=lambda t: "passed",
                           now=NOW + dt.timedelta(minutes=minutes))


def test_a_unit_that_fails_every_minute_mails_twice_and_stays_on_the_list(monkeypatch, tmp_path):
    monkeypatch.setenv(unitfail.STATE_ENV, str(tmp_path))
    sent = []
    assert [_fail(sent, m) for m in range(6)] == ["sent", "sent", "quiet", "quiet", "quiet", "quiet"]
    assert len(sent) == 2 and unitfail.REPEAT_NOTE not in sent[0] and unitfail.REPEAT_NOTE in sent[1]
    row = unitfail.load()[UNIT]
    assert row["since"] == "2026-12-22T20:52:00Z" and row["result"] == "timeout"       # the list knows the last one
    assert _fail(sent, 1 + 6 * 60) == "sent" and len(sent) == 3                        # the window is over
    assert unitfail.REPEAT_HOURS == 6


def test_a_mail_that_did_not_go_out_never_starts_the_quiet_time(monkeypatch, tmp_path):
    monkeypatch.setenv(unitfail.STATE_ENV, str(tmp_path))
    sent = []
    assert [_fail(sent, m, word="locked") for m in range(4)] == ["not-sent"] * 4 and len(sent) == 4


def test_the_planned_exit_of_the_runner_is_no_failure(monkeypatch, tmp_path):
    monkeypatch.setenv(unitfail.STATE_ENV, str(tmp_path))
    sent = []
    env = {"MONITOR_SERVICE_RESULT": "exit-code", "MONITOR_EXIT_STATUS": "75"}
    assert _fail(sent, 0, env) == "skipped" and sent == [] and unitfail.load() == {}
    assert int(unitfail.PLANNED_EXIT) == buildrun.EXIT_RELEASE
    assert _fail(sent, 0, {"MONITOR_SERVICE_RESULT": "exit-code", "MONITOR_EXIT_STATUS": "1"}) == "sent"


def test_the_control_lines_go_from_the_project_of_the_first_copy(home, monkeypatch):
    out = home.shared / "outbox" / fx.CUSTOMER_CODE
    out.mkdir(parents=True, exist_ok=True)
    (out / "F-AB2C.md").write_text("Nothing here.\n", encoding="utf-8")
    monkeypatch.setattr(crosscheck, "_client_cwd", lambda p, code: Path("/of") / (code or "nowhere"))
    seen = []

    def send(system, user, cwd):
        seen.append(cwd)
        return crosscheck.Answer("NONE")
    crosscheck.run(home, sender=send, canary=True)
    assert seen == [Path("/of") / fx.CUSTOMER_CODE]
