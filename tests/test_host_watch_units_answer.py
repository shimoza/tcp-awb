"""`awb host watch` counts the units as checked only when systemctl answered (awb/hostwatch.py).

A systemctl that ends with an error gives no answer. On a host with the watch timer a list without one awb
unit file gives none either: the state says the units were not checked and the line names them."""
from __future__ import annotations

import datetime as dt
import subprocess

from awb import hostwatch
from tests.test_host_watch import FILES, fake_systemctl, show

NOW = dt.datetime(2026, 12, 2, 14, 0, tzinfo=dt.timezone.utc)


def failing(argv, **kw):
    return subprocess.CompletedProcess(argv, 1, "", "Failed to connect to bus")


def test_a_systemctl_that_ends_with_an_error_is_no_answer():
    assert hostwatch.units(failing) is None
    st = hostwatch.collect(None, NOW, failing, plans=lambda: ("", ""), access=list)
    assert st["units"] == [] and st["units_checked"] is False


def test_an_error_of_the_second_question_is_no_answer_either():
    def run(argv, **kw):
        if "list-unit-files" in argv:
            return subprocess.CompletedProcess(argv, 0, FILES, "")
        return subprocess.CompletedProcess(argv, 1, "", "")
    assert hostwatch.units(run) is None


def test_the_line_and_the_view_name_the_units_as_not_checked(tmp_path):
    st = hostwatch.collect(None, NOW, failing, plans=lambda: ("", ""), access=list)
    path = hostwatch.write(st, tmp_path / "state.json")
    view = hostwatch.read(path, NOW + dt.timedelta(minutes=1))
    assert view["state"] == "bad" and "units" in view["unchecked"]
    assert "not checked: units" in hostwatch.line(view)


def test_an_empty_list_on_a_host_with_the_watch_timer_is_no_answer():
    silent = fake_systemctl("", "")
    assert hostwatch.units(silent, installed=True) is None
    assert hostwatch.units(silent, installed=False) == []


def test_a_full_answer_is_still_read():
    good = show(awb_owner_status_service=("inactive", "success"), awb_owner_status_timer=("active", "success"),
                awb_egress_timer=("active", "success"), awb_dataset_weekly_timer=("active", "success"))
    rows = hostwatch.units(fake_systemctl(FILES, good), installed=True)
    assert rows is not None and all(r["unit"] in FILES for r in rows)
