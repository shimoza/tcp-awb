"""Service demand (the owner's word of 2026-12-06): `awb kb demand` counts how often each TCP service is needed, by
ISO week, from the ledger tags, the lab run logs of the projects and the disputes and additions of the check history;
it gives each service a class (hot, warm, cold, on-request), and the recheck queue reads the class as a hint: a fact
of a service on request stays out of a run of our own initiative unless a project disputes it or the run names it.

Every entry, id and value here is invented; nothing leaves the process.
"""
from __future__ import annotations

import datetime
import json
import os
import time
from pathlib import Path

import pytest

from awb import cli, demand, factqueue, factstats, kb, ledger, projects, reportcodes
from awb.tcp import recheck
from tests.test_recheck import OLD, PROJECT, READ_BLOCK  # noqa: F401

DAY = datetime.date(2026, 12, 2)            # a Wednesday of 2026-W49
NOW = datetime.date.today()


def lab_log(home, code: str, name: str, lines: list[str], full: bool = False) -> Path:
    folder = home.projects_root / code / "notes" / "lab-runs"
    if full:
        folder = folder / "full"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def register(home, code: str) -> None:
    folder = home.projects_root / code
    folder.mkdir(parents=True, exist_ok=True)
    home.projects_register.parent.mkdir(parents=True, exist_ok=True)
    projects._save(home, [projects.Project(code, "project", projects.NO_CUSTOMER, "tcp", str(folder),
                                           projects.memory_key(str(folder)), "active", "2026-10-11")])


def fact(statement: str, tag: str, **kw) -> kb.Entry:
    args = dict(scope="tcp", tags=[tag], grade="live", cls="availability", source="live API call, eu-de",
                checked=OLD, force_new=True)
    args.update(kw)
    e = kb.add(statement, **args)
    kb.how(e.id, READ_BLOCK)
    return kb.get(e.id)


def demand_file(classes: dict[str, str]) -> Path:
    return demand.write({"services": [{"service": s, "class": c} for s, c in classes.items()]})


# --------------------------------------------------------------------------- the heatmap


def test_the_heatmap_counts_each_signal_by_service_and_week(home):
    register(home, PROJECT)
    ledger.add("proof", "Built a network proof", project=PROJECT, tags=["ecs", "vpc", "security"], day="2026-12-01")
    ledger.add("inquiry", "Answered a flavor question", tags=["ecs"], day="2026-11-24")
    ledger.add("inquiry", "Long ago", tags=["ecs"], day="2026-06-01")              # before the window
    lab_log(home, PROJECT, "run-20261201-100000-abcd.log", [
        "# opened 2026-12-01T10:00:00Z",
        "## 2026-12-01T10:00:01Z GET ecs /v1/x/cloudservers/detail",
        "answer 200",
        "## 2026-12-01T10:00:02Z POST ecs /v1/x/cloudservers",
        "## 2026-12-01T10:00:03Z GET premium-waf /v1/x/waf/instance",
        "## 2026-12-01T10:00:04Z end of run run-20261201-100000-abcd",
    ])
    lab_log(home, PROJECT, "run-20261123-100000-efgh.log", [
        "## 2026-11-23T10:00:01Z GET mrs /v1.1/x/cluster_infos",
    ], full=True)
    a = fact("ECS flavor s9.medium.1 is offered in eu-de-01", "ecs")
    b = fact("ECS flavor s9.large.1 is offered in eu-de-01", "ecs")
    factstats.record([factstats.Check(a.id, "2026-11-26", "added", "live"),
                      factstats.Check(b.id, "2026-11-26", "added", "live"),     # same day, same service: one
                      factstats.Check(a.id, "2026-12-01", "disputed", "live", "dispute"),
                      factstats.Check(b.id, "2026-12-01", "confirmed", "live")])  # our own recheck: not demand
    v = demand.gather(DAY, weeks=4)
    rows = {r["service"]: r for r in v["services"]}
    assert v["weeks"] == ["2026-W46", "2026-W47", "2026-W48", "2026-W49"]
    assert rows["ecs"]["weeks"]["2026-W49"] == {"ledger": 1, "lab": 1, "kb": 1, "total": 3}
    assert rows["ecs"]["weeks"]["2026-W48"] == {"ledger": 1, "kb": 1, "total": 2}
    assert rows["vpc"]["weeks"] == {"2026-W49": {"ledger": 1, "total": 1}}
    assert rows["waf"]["weeks"] == {"2026-W49": {"lab": 1, "total": 1}}         # premium-waf is the waf tag
    assert rows["mrs"]["weeks"] == {"2026-W48": {"lab": 1, "total": 1}}          # the full/ copy of a large log
    assert "security" not in rows and rows["ecs"]["total"] == 5
    assert v["read"] == {"ledger": 2, "lab": 2, "kb": 3} and v["unreadable"] == {"ledger": 0, "lab": 0, "kb": 0}
    assert not any(PROJECT in json.dumps(r) for r in v["services"])               # counts only, no project code


def _cells(weeks: list[str]) -> dict:
    return {w: {"ledger": 1} for w in weeks}


@pytest.mark.parametrize("name, busy, cls", [
    ("ecs", ["2026-W47", "2026-W48", "2026-W49"], "hot"),            # 3 of the last 4 weeks
    ("ecs", ["2026-W45", "2026-W48", "2026-W49"], "warm"),           # only 2 of the last 4
    ("ecs", ["2026-W42"], "warm"),                                   # 8 weeks back, the first of the window
    ("ecs", ["2026-W41"], "cold"),                                   # 9 weeks back
    ("ecs", [], "cold"),
    ("mrs", [], "on-request"),
    ("mrs", ["2026-W49"], "on-request"),                             # a costly service asked once stays on request
    ("dli", ["2026-W47", "2026-W48", "2026-W49"], "hot"),            # until it is hot
])
def test_the_class_follows_the_written_rule(name, busy, cls):
    assert demand.classify(_cells(busy), name, DAY) == cls


def test_a_service_known_only_from_the_knowledge_base_is_listed_cold(home):
    fact("CCE keeps its node pool after an upgrade", "cce")
    rows = {r["service"]: r for r in demand.gather(DAY)["services"]}
    assert rows["cce"]["class"] == "cold" and rows["cce"]["total"] == 0 and rows["cce"]["last"] == ""


def test_the_command_prints_the_table_and_the_json(home, capsys):
    ledger.add("inquiry", "Answered a flavor question", tags=["ecs"], day=NOW.isoformat())
    assert cli.main(["kb", "demand", "--weeks", "2"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("service demand, weeks ") and out[1].startswith("classes: hot 0, warm 1")
    assert [x for x in out if x.startswith("ecs ")][0].split()[:3] == ["ecs", "warm", "1"]
    assert "on-request: costly to run live (dli, mrs) and not hot" in out
    assert cli.main(["kb", "demand", "--json"]) == 0
    v = json.loads(capsys.readouterr().out)
    assert len(v["weeks"]) == demand.WEEKS and v["services"][0]["service"] == "ecs"
    assert cli.main(["kb", "demand", "--weeks", "0"]) == 2


# --------------------------------------------------------------------------- the file


def test_refresh_writes_once_a_day_and_an_old_file_gives_no_hint(home):
    ledger.add("inquiry", "Answered a cluster question", tags=["mrs"], day=NOW.isoformat())
    target = demand.path()
    assert demand.refresh(NOW) is True and demand.refresh(NOW) is False
    assert oct(os.stat(target).st_mode & 0o777) == oct(0o664)
    v = json.loads(target.read_text(encoding="utf-8"))
    assert v["generated"].endswith("Z") and {"service": "mrs", "class": "on-request"}.items() <= \
        [r for r in v["services"] if r["service"] == "mrs"][0].items()
    assert demand.classes()["mrs"] == "on-request"
    old = time.time() - (demand.STALE_DAYS + 1) * 86400
    os.utime(target, (old, old))
    assert demand.classes() == {}
    assert demand.refresh(NOW) is True                                    # a file of an earlier day is written again


def test_the_hourly_work_side_report_job_refreshes_the_demand(home, monkeypatch):
    called = []
    monkeypatch.setattr(demand, "refresh", lambda *a, **k: called.append(1) or True)
    monkeypatch.setattr(reportcodes, "_codes", lambda args, prog, p_out: reportcodes.EXIT_ERROR)
    assert reportcodes.main(["--codes", "--to-shared"]) == reportcodes.EXIT_ERROR and called == [1]
    assert reportcodes.main(["--codes", "--out", str(home.shared / "x.csv")]) == reportcodes.EXIT_ERROR
    assert called == [1]                                                  # only the work side writes it


# --------------------------------------------------------------------------- the recheck queue


def test_a_fact_of_a_service_on_request_stays_out_of_a_run_unless_disputed_or_named(home):
    cluster = fact("MRS offers the cluster flavor c9.huge.1 in eu-de", "mrs")
    server = fact("ECS flavor s9.medium.1 is offered in eu-de-01", "ecs")
    demand_file({"mrs": "on-request", "ecs": "hot"})
    p = recheck.pick("read", today=NOW)
    assert [e.id for e in p.run] == [server.id] and [e.id for e in p.on_request] == [cluster.id]
    assert kb.get(cluster.id).id == cluster.id                            # nothing is deleted
    assert recheck.reason_counts(p) == {"timer": 1, "on request": 1}
    assert "service on request, waits for a dispute or --id (awb kb demand): 1 (%s)" % cluster.id \
        in recheck.list_lines(p)
    history = factstats.by_id(factstats.load())
    assert factqueue.counts(kb.load(), NOW, history) == {"timer": 1, "on request": 1}
    named = recheck.pick("read", [cluster.id], today=NOW)                 # a project's question names it
    assert [e.id for e in named.run] == [cluster.id] and not named.on_request
    assert recheck.dispute(cluster.id, "live read on %s, %s" % (PROJECT, NOW))
    p = recheck.pick("read", today=NOW)
    assert {e.id for e in p.run} == {cluster.id, server.id} and not p.on_request   # a dispute brings it back


def test_without_a_demand_file_nothing_is_held(home):
    cluster = fact("MRS offers the cluster flavor c9.huge.1 in eu-de", "mrs")
    p = recheck.pick("read", today=NOW)
    assert [e.id for e in p.run] == [cluster.id] and not p.on_request


def test_the_run_takes_hot_services_first(home):
    cold = fact("DCS offers the cache flavor r9.small in eu-de", "dcs", checked="2025-06-01")
    hot = fact("ECS flavor s9.medium.1 is offered in eu-de-01", "ecs")
    warm = fact("RDS flavor rds.pg.s9 is offered in eu-de-01", "rds")
    assert [e.id for e in recheck.pick("read", today=NOW).run][0] == cold.id      # no hint: by expiry
    demand_file({"dcs": "cold", "ecs": "hot", "rds": "warm"})
    assert [e.id for e in recheck.pick("read", today=NOW).run] == [hot.id, warm.id, cold.id]


def test_a_negative_and_a_short_lived_fact_of_a_service_on_request_keep_their_leave_rules(home):
    neg = fact("MRS offers no gadgets endpoint in eu-de", "mrs", cls="api",
               tried=["GET of the gadgets path answered 404", "the cluster list beside it answered 200"],
               checked=(NOW - datetime.timedelta(days=400)).isoformat())
    short = fact("MRS flavor c9.huge.1 is offered in eu-de-01", "mrs")
    for e in (neg, short):
        factstats.record([factstats.Check(e.id, d, "confirmed", "live") for d in
                          ("2026-09-01", "2026-10-01", "2026-11-01")])
    demand_file({"mrs": "on-request"})
    p = recheck.pick("read", today=NOW)
    assert not p.left and {e.id for e in p.on_request} == {neg.id, short.id}     # held, never left
