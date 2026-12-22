"""The runner tile and the release tile count the age of state.tsv (awb/tcp/web/nowhealth.py).

An idle build runner writes state.tsv again on every poll. A file it has not written in time says nothing about the
runner or about main: the runner tile is then not ok and the release tile is unknown. Temporary folders and
invented ids only; no live service is reached."""
from __future__ import annotations

import datetime as dt
import os

from awb.tcp import board
from awb.tcp.web import nowhealth
from tests.test_console_now_health import LIVE, fake_proc, local, opt_with, write_state

NOW = dt.datetime(2026, 12, 22, 9, 30, 0, tzinfo=dt.timezone.utc)
OLD = "2026-11-01T08:00:00Z"
FRESH = "2026-12-22T09:29:30Z"
SINCE = local(NOW - dt.timedelta(minutes=20))
IDLE = ["queue\tok\t-", "live\t1111111", "main\t1111111", "not_deployed\t0"]
QUEUED = IDLE + ["check\tC-302\tqueued\t%s\t-" % SINCE]
RUNNING = IDLE + ["task\tB-077\t1\trunning\t%s\t-\t-" % SINCE]


def build_of(home, rows):
    write_state(home, rows)
    return board.build_state(home)


def test_an_old_state_with_a_queued_row_is_not_ok(home):
    build = build_of(home, QUEUED)
    tile = nowhealth.runner_tile(build, OLD, None, NOW)
    assert (tile["state"], tile["value"]) == ("bad", "not running")
    assert tile["detail"] == "runner not running since %s" % OLD


def test_an_old_idle_state_is_not_ok_and_a_fresh_one_is(home):
    build = build_of(home, IDLE)
    assert nowhealth.runner_tile(build, OLD, None, NOW)["state"] == "bad"
    edge = "2026-12-22T09:19:59Z"
    assert nowhealth.runner_tile(build, edge, None, NOW)["state"] == "bad"
    fresh = nowhealth.runner_tile(build, FRESH, None, NOW)
    assert (fresh["state"], fresh["value"], fresh["detail"]) == ("ok", "idle", "state of %s" % FRESH)
    assert nowhealth.runner_tile(build_of(home, QUEUED), FRESH, None, NOW)["value"] == "1 queued"


def test_a_running_row_keeps_the_tile_for_the_hours_a_run_may_take_and_no_longer(home):
    build = build_of(home, RUNNING)
    hour = "2026-12-22T08:30:00Z"
    tile = nowhealth.runner_tile(build, hour, None, NOW)
    assert (tile["state"], tile["value"]) == ("ok", "running B-077")
    old = nowhealth.runner_tile(build, OLD, None, NOW)
    assert old["state"] == "warn" and old["detail"] == "no state of the runner since %s" % OLD


def test_the_release_tile_is_unknown_without_a_state_written_in_time(home):
    build = build_of(home, IDLE)
    tile = nowhealth.release_tile(LIVE, {"state": "done"}, build, OLD, NOW)
    assert (tile["state"], tile["value"], tile["detail"]) == ("unknown", "1111111", "main not known since %s" % OLD)
    fresh = nowhealth.release_tile(LIVE, {"state": "done"}, build, FRESH, NOW)
    assert (fresh["state"], fresh["detail"]) == ("ok", "main 1111111")
    # a deploy that runs is still said first
    assert nowhealth.release_tile(LIVE, {"state": "running"}, build, OLD, NOW)["detail"] == "deploy running"


def test_health_takes_the_age_from_the_file(home, tmp_path):
    tsv = write_state(home, QUEUED)
    old = (NOW - dt.timedelta(days=51)).timestamp()
    os.utime(tsv, (old, old))
    opt = opt_with(tmp_path, {"state": "done", "boot": "boot-a", "flip": 5_000_000_000})
    proc = fake_proc(tmp_path, "boot-a", [6_000_000_000])
    kw = dict(opt=opt, proc=proc, disk=tmp_path, now=NOW, vault_ping=lambda: {"state": "unlocked"},
              keys_ping=lambda: "unlocked")
    tiles = {t["id"]: t for t in nowhealth.health(home, **kw)["health"]}
    assert tiles["runner"]["state"] == "bad" and tiles["runner"]["value"] == "not running"
    assert tiles["release"]["state"] == "unknown" and tiles["release"]["detail"].startswith("main not known since ")
    near = (NOW - dt.timedelta(seconds=40)).timestamp()
    os.utime(tsv, (near, near))
    tiles = {t["id"]: t for t in nowhealth.health(home, **kw)["health"]}
    assert tiles["runner"]["state"] == "ok" and tiles["runner"]["value"] == "1 queued"
    assert tiles["release"]["state"] == "ok"
