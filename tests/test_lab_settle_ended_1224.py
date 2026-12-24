"""The "not recorded" rows of an ended lab run are settled by a status read (2026-12-24): 17 rows of three projects
stayed in the owner status for weeks as failed deletes, although every one had gone with its parent. The status reads
and never deletes; what it cannot prove gone stays. Invented names only."""
from __future__ import annotations

import time

from awb import labruns, ownerwait
from awb.tcp import labadmin, owner
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_creates_table import U1, api  # noqa: F401
from tests.test_lab_settle_unrecorded import CLUSTERS, _deletes, _now_text, _unrecorded_cluster
from tests.test_lr_lab_runs import P_DE, PROJECT, fake, run_op, session, svc  # noqa: F401

NODES = CLUSTERS + "/%s/nodes" % U1


def _ended(svc_, uid, rows):
    """An ended run that holds `rows`, as an end before the rules left it."""
    run = run_op(svc_, uid, "start")["run"]
    p = svc_.paths_fn()
    with svc_.lab.lock:
        rec = next(r for r in labruns.load_runs(p) if r["id"] == run)
        rec["state"], rec["ended"] = "ended", "2026-12-10T10:00:00Z"
        rec["created"] = [dict(r, n=n, at="2026-12-10T09:00:00Z") for n, r in enumerate(rows, 1)]
        labadmin.save(p, rec)
    return run


def _row(label, state, service, path, method="DELETE"):
    return {"label": label, "name": path, "state": state,
            "delete": {"method": method, "service": service, "path": path, "region": "eu-de"}}


def _states(svc_, run):
    rec = next(r for r in labruns.load_runs(svc_.paths_fn()) if r["id"] == run)
    return [c["state"] for c in rec["created"]]


def test_a_node_of_a_removed_cluster_is_closed_by_a_status_and_leaves_the_owner_list(session, api):
    svc_, uid = session
    run = _ended(svc_, uid, [_row("cce clusters", "removed", "cce", CLUSTERS + "/" + U1),
                             _row("cce nodes", "unrecorded", "cce", NODES)])
    [item] = ownerwait.lab_run_items(svc_.paths_fn(), time.time())
    assert "1 create not recorded, not proven gone: cce nodes" in item.text and "failed" not in item.text
    run_op(svc_, uid, "status")
    assert _states(svc_, run) == ["removed", "removed"]
    assert ownerwait.lab_run_items(svc_.paths_fn(), time.time()) == []
    assert _deletes(api) == []


def test_a_node_whose_cluster_is_not_removed_stays(session, api):
    svc_, uid = session
    run = _ended(svc_, uid, [_row("cce clusters", "failed", "cce", CLUSTERS + "/" + U1),
                             _row("cce nodes", "unrecorded", "cce", NODES)])
    run_op(svc_, uid, "status")
    assert _states(svc_, run)[1] == "unrecorded" and _deletes(api) == []


def test_an_item_that_is_the_runs_own_stays_on_the_list_and_is_not_deleted(session, api):
    svc_, uid = session
    run = _unrecorded_cluster(svc_, uid, api)
    p = svc_.paths_fn()
    with svc_.lab.lock:
        rec = next(r for r in labruns.load_runs(p) if r["id"] == run)
        rec["state"] = "ended"
        labadmin.save(p, rec)
    api.reads[CLUSTERS] = {"items": [{"metadata": {"uid": U1, "name": "%s-lr" % PROJECT,
                                                   "creationTimestamp": _now_text()}}]}
    run_op(svc_, uid, "status")
    assert _states(svc_, run) == ["unrecorded"] and _deletes(api) == []
    assert ownerwait.lab_run_items(p, time.time())


def test_an_ended_run_is_read_once_a_day(session, api):
    svc_, uid = session
    _ended(svc_, uid, [_row("cce nodes", "unrecorded", "cce", NODES)])
    run_op(svc_, uid, "status")
    n = len(api.sent)
    run_op(svc_, uid, "status")
    assert len(api.sent) == n


def test_a_pod_goes_with_its_removed_cci_namespace_and_a_cce_object_does_not():
    for service, closed in (("cci", 1), ("cce", 0)):
        run = {"created": [_row("namespaces", "removed", service, "/api/v1/namespaces/lab-one"),
                           _row("pods", "unrecorded", service, "/apis/cci/v2/namespaces/lab-one/pods"),
                           _row("pods", "unrecorded", service, "/apis/cci/v2/namespaces/lab-two/pods")]}
        assert labadmin._settle_children(run) == closed, service
        assert run["created"][2]["state"] == "unrecorded"


def test_the_mail_goes_out_when_the_key_service_does_not_answer(monkeypatch):
    from awb import labclient

    def broken(_obj, _root=None):
        raise labclient.LabClientError("no answer")

    monkeypatch.setattr(labclient, "_request", broken)
    assert owner.reread_lab_runs() is False
    asked = []
    monkeypatch.setattr(labclient, "_request", lambda obj, _root=None: asked.append(obj) or {"ok": True})
    assert owner.reread_lab_runs() is True and asked[0]["action"] == "status"
