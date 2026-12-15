"""The keyed run budget per tenant (S5 of REVIEW-SQLBACKUP-F5, awb/tcp/labadmin.py keyed_run_seconds).

The owner's word of 2026-12-15 for tcp-bytg: "да, 720 минут для RDSMA01 И для подобных машин там будут машины с
дисками по терабайту, поэтому открывай на более длительное время." The tenant bytg-key gets 720 minutes, every other
tenant keeps 115. The key service still ends a run that holds a keyed server once its tenant's budget is over.
"""
from __future__ import annotations

import time

from awb.tcp import labadmin
from awb.tcp import migrateveeam as mv
from tests import fixtures
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import LAB, fake, lab_call, run_op, session, svc  # noqa: F401

BYTG = "bytg-key"


def keyed_run(svc, uid) -> str:
    """An open run on LAB that holds a live keyed create."""
    run = run_op(svc, uid, "start")["run"]
    lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/vpcs", run, body={"vpc": {"name": "kv"}})
    p = svc.paths_fn()
    rec = next(r for r in labadmin.load_runs(p) if r["id"] == run)
    rec["created"][0]["keyed"] = True
    labadmin.save(p, rec)
    return run


def as_bytg(svc, run, monkeypatch) -> list:
    """The run moved to bytg-key; the end itself is recorded, not sent (no login of bytg-key in the fixture)."""
    p = svc.paths_fn()
    rec = next(r for r in labadmin.load_runs(p) if r["id"] == run)
    rec["tenant"] = BYTG
    labadmin.save(p, rec)
    ended = []
    tenant, end = labadmin._tenant, labadmin._end

    def fake_end(svc, run, alias, login, p, persist=True):
        if alias != BYTG:
            return end(svc, run, alias, login, p, persist)
        ended.append(alias)
        return {}

    monkeypatch.setattr(labadmin, "_tenant", lambda svc, alias, project: (alias, {}) if alias == BYTG
                        else tenant(svc, alias, project))
    monkeypatch.setattr(labadmin, "_end", fake_end)
    return ended


def test_the_budget_of_bytg_key_is_720_minutes_and_every_other_tenant_keeps_115():
    assert labadmin.keyed_run_seconds(BYTG) == 720 * 60
    for other in (LAB, "tcp-10491", "cust-1", None, ""):
        assert labadmin.keyed_run_seconds(other) == labadmin.KEYED_RUN_SECONDS == 115 * 60


def test_a_keyed_run_on_bytg_key_older_than_115_but_younger_than_720_minutes_is_not_ended(session, fake,
                                                                                          monkeypatch):
    svc, uid = session
    run = keyed_run(svc, uid)
    ended = as_bytg(svc, run, monkeypatch)
    assert labadmin.end_stale_keyed(svc, now=time.time() + 116 * 60) == []
    assert labadmin.end_stale_keyed(svc, now=time.time() + 719 * 60) == []
    assert ended == []
    rec = next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)
    assert rec["state"] == "open"


def test_a_keyed_run_on_bytg_key_older_than_720_minutes_is_ended(session, fake, monkeypatch):
    svc, uid = session
    run = keyed_run(svc, uid)
    ended = as_bytg(svc, run, monkeypatch)
    assert labadmin.end_stale_keyed(svc, now=time.time() + 719 * 60) == []
    assert labadmin.end_stale_keyed(svc, now=time.time() + 721 * 60) == [run]
    assert ended == [BYTG]
    rec = next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)
    assert rec["state"] == "ended" and "key service" in rec["ended_by"]


def test_a_keyed_run_on_another_tenant_still_ends_at_115_minutes(session, fake, monkeypatch):
    svc, uid = session
    bytg = keyed_run(svc, uid)
    ended = as_bytg(svc, bytg, monkeypatch)
    run = keyed_run(svc, uid)                                       # the same project on LAB, beside the bytg-key run
    assert labadmin.end_stale_keyed(svc, now=time.time() + 114 * 60) == []
    assert labadmin.end_stale_keyed(svc, now=time.time() + 116 * 60) == [run]
    assert ended == []
    rec = next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)
    assert rec["state"] == "ended" and rec["created"][0]["state"] == "removed"


def test_the_status_row_of_a_keyed_run_names_its_budget(session, fake):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/vpcs", run, body={"vpc": {"name": "kv"}})
    row = next(r for r in run_op(svc, uid, "status")["runs"] if r["run"] == run)
    assert row["keyed_minutes"] is None                             # no keyed server: no budget line
    p = svc.paths_fn()
    rec = next(r for r in labadmin.load_runs(p) if r["id"] == run)
    rec["created"][0]["keyed"] = True
    labadmin.save(p, rec)
    row = next(r for r in run_op(svc, uid, "status")["runs"] if r["run"] == run)
    assert row["keyed_minutes"] == 115


def test_a_migrate_veeam_run_on_bytg_key_may_wait_up_to_710_minutes():
    o = dict(project="tcp-q7m4", kit=fixtures.BUCKET_TOKEN, script="#!/bin/sh\n", helper_image="img-ubu",
             target_image="img-win", boot_minutes=15, phase1_minutes=400, phase2_minutes=200)
    assert mv.budget_refusal(mv.RunOptions(tenant=BYTG, **o)) is None
    assert "ends after 115 min" in mv.budget_refusal(mv.RunOptions(tenant="cust-1", **o))
    long = dict(o, phase1_minutes=600)
    assert "ends after 720 min on bytg-key" in mv.budget_refusal(mv.RunOptions(tenant=BYTG, **long))
