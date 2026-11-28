"""UX review 2026-11-28, item 5: the owner's list drops what is not a step of his.

A lab window with a transfer or a job in the last hour, a lab run a project called in the last 24 hours and creates
kept more than a day ago are quiet (only `--all` lists them); an owner item that reports the scrub of an import is
marked unclear; a dev ask open for more than three days gets its own line. Invented codes and machine names only.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path

import pytest

from awb import config, devask, events, labruns, ownerwait, projects
from awb.tcp import labadmin
from tests import fixtures as fx

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 28, 18, 0, tzinfo=UTC)
MACHINE = "lab-1"
PROJECT = "tcp-ab2c"
LAB = "test-10491"


def at(minutes: int) -> dt.datetime:
    return NOW + dt.timedelta(minutes=minutes)


@pytest.fixture
def board(tmp_path):
    b = tmp_path / "shared" / "build"
    b.mkdir(parents=True)
    return b


@pytest.fixture
def world(home, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    monkeypatch.setattr(config, "paths", lambda: home)
    for name in ("winlab_items", "winlab_ending_items", "winlab_online_items", "tenant_mode_items", "export_items"):
        monkeypatch.setattr(ownerwait, name, lambda *a, **k: [])
    proj = projects.spawn(home, "project", "move two app clusters to managed k8s", fx.CUSTOMER_CODE, home.register)
    return home, proj, tmp_path / "runs", tmp_path / "none.tsv"


# --------------------------------------------------------------------------- a window in use


def test_a_window_with_a_running_transfer_is_in_use(board, tmp_path):
    assert not ownerwait.window_in_use(MACHINE, PROJECT, NOW, board, tmp_path)
    events.start("transfer", "%s@4711" % MACHINE, project=PROJECT, board=board, now=at(-200))
    assert ownerwait.window_in_use(MACHINE, PROJECT, NOW, board, tmp_path)
    assert not ownerwait.window_in_use("lab-2", PROJECT, NOW, board, tmp_path)


def test_a_transfer_that_ended_within_the_hour_counts_and_an_older_one_does_not(board, tmp_path):
    events.start("transfer", "%s@4711" % MACHINE, project=PROJECT, board=board, now=at(-200))
    events.end("transfer", "%s@4711" % MACHINE, "ok", project=PROJECT, board=board, now=at(-50))
    assert ownerwait.window_in_use(MACHINE, PROJECT, NOW, board, tmp_path)
    assert not ownerwait.window_in_use(MACHINE, PROJECT, at(20), board, tmp_path)


def test_a_job_of_the_machine_without_an_end_or_changed_within_the_hour_counts(board, tmp_path):
    jobs = tmp_path / "notes" / "winlab" / "jobs"
    jobs.mkdir(parents=True)
    record = jobs / "wl-20261128-170000-abcd.json"
    record.write_text(json.dumps({"job": record.stem, "machine": MACHINE, "started": "2026-11-28T17:00:00Z"}))
    stamp = at(-90).timestamp()
    os.utime(record, (stamp, stamp))
    assert ownerwait.window_in_use(MACHINE, PROJECT, NOW, board, tmp_path)          # runs: no end yet
    assert not ownerwait.window_in_use("lab-2", PROJECT, NOW, board, tmp_path)
    record.write_text(json.dumps({"job": record.stem, "machine": MACHINE, "started": "2026-11-28T17:00:00Z",
                                  "ended": "2026-11-28T17:10:00Z"}))
    os.utime(record, (stamp, stamp))
    assert not ownerwait.window_in_use(MACHINE, PROJECT, NOW, board, tmp_path)      # ended 90 minutes ago
    os.utime(record, (at(-30).timestamp(), at(-30).timestamp()))
    assert ownerwait.window_in_use(MACHINE, PROJECT, NOW, board, tmp_path)


def test_a_window_in_use_leaves_the_list_and_stays_under_all(monkeypatch):
    from tests import test_winlab_extend as wx

    used = ownerwait.Item(MACHINE, "lab machine window open for %s until 2026-11-29 12:50 MEZ" % PROJECT,
                          ownerwait.WHERE_TERMINAL, "awb winlab close %s" % MACHINE, quiet=True)
    idle = ownerwait.Item("lab-2", "lab machine window open for %s until 2026-11-29 12:50 MEZ" % wx.OTHER,
                          ownerwait.WHERE_TERMINAL, "awb winlab close lab-2")
    assert ownerwait.decide([used, idle]) == [idle]
    assert ownerwait.decide([used, idle], "all") == [used, idle]
    assert ownerwait.waiting([used, idle]) == [idle]


def test_winlab_items_mark_the_window_in_use(monkeypatch):
    from awb import winlab

    monkeypatch.setattr(winlab, "windows", lambda path, now: [(MACHINE, {"project": PROJECT,
                                                                          "end": "2026-11-29T11:50:00Z"})])
    monkeypatch.setattr(ownerwait, "window_in_use", lambda name, project, now=None: name == MACHINE)
    assert [i.quiet for i in ownerwait.winlab_items()] == [True]
    monkeypatch.setattr(ownerwait, "window_in_use", lambda name, project, now=None: False)
    assert [i.quiet for i in ownerwait.winlab_items()] == [False]


# --------------------------------------------------------------------------- a lab run in use, kept creates


def _run(home, project, started_hours, last_call_hours, now):
    run = {"id": "run-20261103-060000-abcd", "project": project, "tenant": LAB, "state": "open", "note": "",
           "started": "2026-11-03T06:00:00Z", "started_ts": now - started_hours * 3600, "calls": 4,
           "created": [{"n": 1, "label": "vpc vpcs", "name": "lr", "state": "live",
                        "delete": {"method": "DELETE", "service": "vpc", "path": "/v1/x/vpcs/y"}}]}
    labadmin.save(home, run)
    record = labruns.runs_dir(home) / ("%s.json" % run["id"])
    os.utime(record, (now - last_call_hours * 3600,) * 2)
    return run


def test_an_open_run_with_a_call_in_the_last_day_is_no_item_of_his(world):
    home, proj, runs, queue = world
    now = time.time()
    _run(home, proj.code, 604, 3, now)
    assert [(i.text, i.quiet) for i in ownerwait.lab_run_items(home, now)] == [
        ("lab run on %s open 604 h, 1 left: vpc vpcs" % LAB, True)]
    listed, _ = ownerwait.collect(home, queue, runs)
    assert not [i for i in listed if i.text.startswith("lab run on")]
    everything, _ = ownerwait.collect(home, queue, runs, view="all")
    assert [i.block for i in everything if i.text.startswith("lab run on")] == ["awb lab run end --tenant %s" % LAB]


def test_an_open_run_without_a_call_for_a_day_stays_his_item(world):
    home, proj, runs, queue = world
    now = time.time()
    _run(home, proj.code, 604, 25, now)
    listed, _ = ownerwait.collect(home, queue, runs)
    assert [i.label for i in listed if i.text.startswith("lab run on")] == [proj.code]


def test_kept_creates_show_for_a_day_and_then_only_under_all(world, monkeypatch):
    home, proj, runs, queue = world
    now = time.time()
    kept = [dict(tenant=LAB, project=proj.code, label="vpc", id="resource", reason="for the stand",
                 kept_ts=now - hours * 3600) for hours in (2, 30, 58)]
    monkeypatch.setattr(labruns, "attention", lambda *a: [])
    monkeypatch.setattr(labruns, "kept", lambda *a: kept)
    listed, _ = ownerwait.collect(home, queue, runs)
    assert [i.text for i in listed if i.kind == "kept"] == ["1 create kept on %s, listed in RESOURCES.md" % LAB]
    for k in kept:
        k["kept_ts"] = now - 58 * 3600
    listed, _ = ownerwait.collect(home, queue, runs)
    assert not [i for i in listed if i.kind == "kept"]
    everything, _ = ownerwait.collect(home, queue, runs, view="all")
    assert len([i for i in everything if i.kind == "kept"]) == 3


# --------------------------------------------------------------------------- a scrub report


OVER = "2026-11-27 owner: F-4XZV is over-scrubbed (about a dozen terms tokenised). Default: `awb import --redo`"
UNDER = "2026-11-27 owner: import 2 is under-scrubbed, see `notes/scrub.md`"
DECISION = "Decide the region for the move. Default: eu-de"


def test_a_scrub_report_is_marked_unclear_and_a_decision_is_not(world):
    home, proj, runs, queue = world
    (Path(proj.path) / "OPEN.md").write_text("## Owner\n\n- %s\n- %s\n- %s\n" % (OVER, UNDER, DECISION),
                                             encoding="utf-8")
    assert ownerwait.is_scrub_report(OVER) and ownerwait.is_scrub_report(UNDER)
    assert not ownerwait.is_scrub_report(DECISION)
    listed, _ = ownerwait.collect(home, queue, runs)
    assert [(i.source, i.unclear) for i in listed if i.kind == "owner"] == [(OVER, True), (UNDER, True),
                                                                            (DECISION, False)]
    text = "\n".join(ownerwait.render(listed, 0))
    assert text.count(ownerwait.UNCLEAR_MARK) == 2
    assert [i.source for i in ownerwait.waiting(listed)] == [DECISION]


def test_the_project_is_told_once_to_send_a_scrub_report_to_development(world):
    home, proj, runs, queue = world
    root = Path(proj.path)
    (root / "OPEN.md").write_text("## Owner\n\n- %s\n- %s\n" % (UNDER, DECISION), encoding="utf-8")
    told = ownerwait.unclear_notices(home, root)
    assert len(told) == 1 and "awb dev ask" in told[0] and "under-scrubbed" in told[0]
    assert ownerwait.unclear_notices(home, root) == []


# --------------------------------------------------------------------------- a late dev ask


def _ask(home, code, name, days, now):
    folder = home.shared / devask.FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    return folder / name, {"project": code, "title": "a fix", "blocks": False,
                           "created": (now - dt.timedelta(days=days)).isoformat()}


def test_a_dev_ask_open_over_three_days_gets_its_own_line(world, monkeypatch):
    home, proj, runs, queue = world
    now = dt.datetime.now(UTC)
    old = _ask(home, proj.code, "2026-11-21-%s-13.md" % proj.code, 7, now)
    two = _ask(home, proj.code, "2026-11-26-%s-2.md" % proj.code, 2, now)
    new = _ask(home, proj.code, "2026-11-28-%s-1.md" % proj.code, 0, now)
    monkeypatch.setattr(devask, "open_asks", lambda p: [old, two, new])
    listed, _ = ownerwait.collect(home, queue, runs)
    lines = ownerwait.render(listed, 0)
    assert "development owes %s an answer" % proj.code in lines
    assert "development is late: 2026-11-21-%s-13" % proj.code in lines
    assert not [ln for ln in lines if ln.startswith("development is late") and "-13" not in ln]
