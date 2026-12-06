"""Console gaps 2 and 5 of 2026-11-28. Gap 2: `sudo awb deploy` waits for a running winlab transfer (C-11) and the
Now block said "deploy pending" only; now GET /api/health lists the transfer (running holds the deploy, stale when
its process is gone) and the pending deploy names the project it waits for. Gap 5: the runner tile said "running
C-428" also when that run costs API money; now its detail carries the open budget item of the events file. Temporary
folders, invented codes; no live service and no real process is asked."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from awb import deploy, events
from awb.tcp.web import contract, nowhealth
from tests.test_console_now_health import LIVE, MAIN, NOW, fake_proc, local, opt_with, write_state

REPO = Path(__file__).resolve().parents[1]
CODE = "tcp-q7m4"


def board(home) -> Path:
    folder = events.folder(home)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def health(home, tmp_path, alive):
    if not (tmp_path / "opt").exists():
        opt_with(tmp_path, {"state": "done", "boot": "boot-a", "flip": 5_000_000_000})
        fake_proc(tmp_path, "boot-a", [6_000_000_000])
    opt, proc = tmp_path / "opt", tmp_path / "proc"
    return nowhealth.health(home, opt=opt, proc=proc, disk=tmp_path, now=NOW, pid_alive=alive,
                            vault_ping=lambda: {"state": "unlocked", "since": None}, keys_ping=lambda: "unlocked")


def test_a_running_transfer_is_in_now_and_the_pending_deploy_names_the_project_it_waits_for(home, tmp_path):
    write_state(home, ["queue\tok\t-", "live\t1111111", "main\t%s" % MAIN, "not_deployed\t2"])
    b = board(home)
    events.start("transfer", "lab-1@4242", project=CODE, board=b, now=NOW - dt.timedelta(minutes=25))
    events.start("transfer", "lab-1@4300", project="tcp-k2wd", board=b, now=NOW - dt.timedelta(minutes=10))
    events.start("transfer", "lab-1@4100", project=CODE, board=b, now=NOW - dt.timedelta(hours=25))    # too old
    events.start("transfer", "lab-1@4400", project=CODE, board=b, now=NOW - dt.timedelta(minutes=50))
    events.end("transfer", "lab-1@4400", "ok", project=CODE, board=b, now=NOW - dt.timedelta(minutes=40))
    asked = []

    def alive(pid):
        asked.append(pid)
        return pid == 4242

    now = health(home, tmp_path, alive)["now"]
    assert [(i["kind"], i["id"], i["state"], i["note"]) for i in now] == [
        ("transfer", "lab-1@4242", "running", "holds the deploy"),
        ("transfer", "lab-1@4300", "stale", "its process is gone, the deploy goes on"),
        ("deploy", MAIN, "pending", "2 commits on main, live 1111111; waits for the transfer of %s" % CODE)]
    assert now[0]["start"] == "2026-11-20T09:05:00Z" and now[0]["end"] is None
    assert all(set(i) == {"kind", "id", "state", "start", "end", "note"} for i in now)
    assert sorted(asked) == [4242, 4300]
    # the same rule as the deploy: the span of deploy.open_transfers
    assert deploy.TRANSFER_HOURS == events.TRANSFER_HOURS == 24


def test_a_stale_transfer_alone_leaves_the_pending_deploy_as_it_was(home, tmp_path):
    write_state(home, ["queue\tok\t-", "live\t1111111", "main\t%s" % MAIN, "not_deployed\t1"])
    events.start("transfer", "lab-1@4300", project=CODE, board=board(home), now=NOW - dt.timedelta(minutes=10))
    now = health(home, tmp_path, lambda pid: False)["now"]
    assert [(i["kind"], i["state"]) for i in now] == [("transfer", "stale"), ("deploy", "pending")]
    assert now[1]["note"] == "1 commit on main, live 1111111"
    # no events file at all: the answer is as before
    (board(home) / events.FILE).unlink()
    assert [i["kind"] for i in health(home, tmp_path, lambda pid: True)["now"]] == ["deploy"]


def test_the_runner_tile_says_when_the_build_spends_key_money(home, tmp_path):
    from awb.tcp import board as board_mod

    since = local(NOW - dt.timedelta(minutes=20))
    write_state(home, ["queue\tok\t-", "check\tC-428\trunning\t%s\t-" % since, "live\t1111111",
                       "main\t1111111", "not_deployed\t0"])
    b = board(home)
    tile = health(home, tmp_path, None)["health"][2]
    assert (tile["id"], tile["state"], tile["value"]) == ("runner", "ok", "running C-428")
    assert "API key" not in (tile["detail"] or "")
    events.start("budget", "key-fallback", eta=NOW + dt.timedelta(hours=2), board=b, now=NOW)
    tile = health(home, tmp_path, None)["health"][2]
    assert (tile["state"], tile["value"], tile["detail"]) == ("warn", "running C-428", "on the API key until 12:30 MEZ")
    events.start("budget", "key-cap", eta=NOW + dt.timedelta(days=3), board=b, now=NOW)
    tile = health(home, tmp_path, None)["health"][2]
    assert (tile["state"], tile["detail"]) == ("bad", "key cap reached until 11-23 10:30 MEZ")
    events.end("budget", "key-cap", "ok", board=b, now=NOW)
    events.end("budget", "key-fallback", "ok", board=b, now=NOW)
    assert health(home, tmp_path, None)["health"][2]["state"] == "ok"
    # a held queue stays bad under the key fallback; without an ETA the detail has no time
    build = board_mod.build_state(home)
    held = nowhealth.runner_tile(dict(build, queue="vault locked"), None,
                                 {"kind": "budget", "id": "key-fallback", "eta": None}, NOW)
    assert (held["state"], held["value"], held["detail"]) == ("bad", "held: vault locked", "on the API key")


def test_the_contract_and_both_pages_know_the_transfer_and_the_budget_detail():
    doc = contract.build()
    item = doc["components"]["schemas"]["NowItem"]["properties"]
    assert "transfer" in item["kind"]["enum"] and "stale" in item["state"]["description"]
    assert "API key" in doc["components"]["schemas"]["HealthTile"]["properties"]["detail"]["description"]
    kinds = [i["kind"] for i in contract.HEALTH_HELD["now"]]
    assert "transfer" in kinds and "waits for the transfer of" in contract.HEALTH_HELD["now"][-1]["note"]
    assert contract.check(doc) == []
    assert (REPO / "docs" / "api" / "openapi.yaml").read_text(encoding="utf-8") == contract.to_yaml(doc)
    for page in ("owner.html", "portal.html"):
        text = (REPO / "awb" / "tcp" / "web" / page).read_text(encoding="utf-8")
        assert re.search(r"""i\.state===["']stale["']""", text), page
    console = " ".join((REPO / "docs" / "console.md").read_text(encoding="utf-8").split())
    assert "waits for the transfer of" in console and "on the API key until" in console
    assert "lab-1@4242" in json.dumps(contract.HEALTH_HELD)
