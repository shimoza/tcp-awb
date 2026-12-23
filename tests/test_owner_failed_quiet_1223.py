"""`awb owner failed UNIT` is the handler systemd starts for a failed awb unit. Since 2026-12-22 the third failure
inside six hours sends no mail on purpose (the word `quiet`), but the command still ended with exit 1 for every word
but `sent` and `skipped`: each planned silence left a failed handler unit behind, one a minute for a minute timer
(bug hunt of 2026-12-23)."""
from __future__ import annotations

import datetime as dt
import json

from awb import unitfail
from tests import procbox
from tests.conftest import not_as_build_user

UNIT = "awb-import-auto.service"


def _state(base, **row) -> None:
    folder = base / "unit-failed"
    folder.mkdir(parents=True)
    (folder / unitfail.STATE_FILE).write_text(json.dumps({"version": 1, "units": {UNIT: row}}), encoding="utf-8")


@not_as_build_user
def test_the_planned_silence_of_a_third_failure_ends_the_handler_with_success(tmp_path):
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _state(tmp_path, result="exit-code", since=now, mail="sent", again=now)
    res = procbox.awb(tmp_path, "owner", "failed", UNIT, MONITOR_SERVICE_RESULT="exit-code", MONITOR_EXIT_STATUS="1")
    assert res.stdout == "awb owner failed: %s, mail quiet\n" % UNIT and res.stderr == ""
    assert res.returncode == 0


@not_as_build_user
def test_a_planned_restart_ends_with_success_and_a_mail_that_did_not_go_out_does_not(tmp_path):
    res = procbox.awb(tmp_path, "owner", "failed", UNIT, MONITOR_SERVICE_RESULT="exit-code", MONITOR_EXIT_STATUS="75")
    assert (res.returncode, res.stdout) == (0, "awb owner failed: %s, mail skipped\n" % UNIT)
    # no key service in the box: the mail cannot go out, and that is a failure of the handler
    res = procbox.awb(tmp_path, "owner", "failed", UNIT, MONITOR_SERVICE_RESULT="exit-code", MONITOR_EXIT_STATUS="1")
    assert (res.returncode, res.stdout) == (1, "awb owner failed: %s, mail not-sent\n" % UNIT)
