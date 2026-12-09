"""Dev ask 2026-12-09: a "not recorded" create of a lab run stayed a leftover for good.

An action (a POST to `.../action/startup`, a restart) makes no resource: it is listed as an action of the run and
never as a leftover. For a create whose answer named no id, the end reads the class list of its service once: no item
of the run in it closes the row as gone with the read it relied on, one item of the run is deleted as usual, an item
that is not proven the run's (a colleague's cluster on the shared tenant) is never touched, and a list that cannot be
read leaves the row. The API is the stand-in of tests/test_lab_creates_table.py; every id and name is invented.
"""
from __future__ import annotations

import time

from awb import labruns
from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_creates_table import FLAGS, JOB, U1, U2, U3, api  # noqa: F401
from tests.test_lr_lab_runs import P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

RDS_ID = "c" * 32 + "in03"
WAF = "/v1/%s/premium-waf/instance" % P_DE
CLUSTERS = "/api/v3/projects/%s/clusters" % P_DE
LONG_AGO = "2026-01-05 10:00:00.123456 +0000 UTC"


def _now_text() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S.000000 +0000 UTC", time.gmtime())


def _deletes(api_) -> list[str]:
    return [p for m, p, *_rest in api_.sent if m == "DELETE"]


def _unrecorded_cluster(svc_, uid, api_):
    """A CCE cluster create whose answer named no uid: a "not recorded" row of the run."""
    run = run_op(svc_, uid, "start")["run"]
    api_.answers["clusters"] = (201, {"metadata": {"labels": {}}, "spec": {}})
    made = lab_call(svc_, uid, "POST", "cce", "/api/v3/projects/{project_id}/clusters", run, body={})
    assert made["created"] == ["cce clusters"]
    assert [c["state"] for r in run_op(svc_, uid, "status")["runs"] for c in r["left"]] == ["unrecorded"]
    return run


# --------------------------------------------------------------------------- 1: an action is no resource


def test_an_action_on_a_resource_is_no_create():
    for path in ("/v3/%s/instances/%s/action/startup" % (P_DE, RDS_ID),
                 "/v3/%s/instances/%s/action" % (P_DE, RDS_ID),
                 "/v3/%s/instances/%s/restart" % (P_DE, U1),
                 "/api/v3/projects/%s/clusters/%s/operation/hibernate" % (P_DE, U1)):
        assert labadmin.is_action("POST", "rds", path), path
        assert labadmin.creates("POST", "rds", path, {}, 202, {"job_id": JOB}, "eu-de") == [], path
    row = labadmin.action_row("POST", "rds", "/v3/%s/instances/%s/action/startup" % (P_DE, RDS_ID), 202)
    assert (row["label"], row["name"]) == ("rds startup", RDS_ID)
    # a create is still a create, and so is an image made by cloudimages/action
    assert not labadmin.is_action("POST", "rds", "/v3/%s/instances" % P_DE)
    assert not labadmin.is_action("POST", "ims", "/v2/cloudimages/action")
    assert not labadmin.is_action("POST", "rds", "/v3/%s/instances/start" % P_DE)


def test_an_rds_startup_is_listed_as_an_action_and_never_as_a_leftover(session, api):
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    api.answers["startup"] = (202, {"job_id": JOB})
    done = lab_call(svc_, uid, "POST", "rds", "/v3/{project_id}/instances/%s/action/startup" % RDS_ID, run, body={})
    assert done["created"] == [] and done["action"] == ["rds startup"], done
    assert [c for r in run_op(svc_, uid, "status")["runs"] for c in r["left"]] == []
    ended = run_op(svc_, uid, "end")
    assert ended["failed"] == [] and ended["actions"] == [{"label": "rds startup", "name": RDS_ID}], ended
    assert _deletes(api) == []


def test_an_action_recorded_as_not_recorded_before_the_rule_is_settled_at_the_next_end(session, api):
    """tcp-j5sy kept an RDS startup as "not recorded" from before this rule: the next end lists it as an action."""
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    p = svc_.paths_fn()
    with svc_.lab.lock:
        rec = next(r for r in labruns.load_runs(p) if r["id"] == run)
        rec["created"].append({"label": "rds startup", "name": "/v3/%s/instances/%s/action/startup" % (P_DE, RDS_ID),
                               "state": "unrecorded", "n": 1, "at": "2026-12-01T10:00:00Z",
                               "delete": {"method": "POST", "service": "rds", "region": "eu-de",
                                          "path": "/v3/%s/instances/%s/action/startup" % (P_DE, RDS_ID)}})
        labadmin.save(p, rec)
    ended = run_op(svc_, uid, "end")
    assert ended["failed"] == [] and [a["label"] for a in ended["actions"]] == ["rds startup"], ended
    assert [r for r in run_op(svc_, uid, "status")["runs"] if r["run"] == run] == []
    assert _deletes(api) == [] and not [m for m, *_r in api.sent if m == "GET" and "action" in _r[0]]


# --------------------------------------------------------------------------- 2: the class list settles a create


def test_no_item_of_the_run_in_the_class_list_closes_the_row_as_gone_with_its_read(session, api):
    """tcp-s2z5: no premium-waf instance exists, the row is closed and keeps the GET it relied on."""
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    api.answers["instance"] = (201, {"something_else": "x"})
    lab_call(svc_, uid, "POST", "premium-waf", "/v1/{project_id}/premium-waf/instance", run, body={})
    api.reads[WAF] = {"items": [], "total": 0}
    ended = run_op(svc_, uid, "end")
    assert ended["failed"] == [], ended
    [gone] = ended["removed"]
    assert gone["note"] == "%s: GET premium-waf %s answered 200 with 0 items" % (labadmin.SETTLE_GONE, WAF), gone
    rec = next(r for r in labruns.load_runs(svc_.paths_fn()) if r["id"] == run)
    assert rec["created"][0]["settled"]["read"].startswith("GET premium-waf " + WAF)
    assert _deletes(api) == []


def test_a_colleagues_cluster_on_the_shared_tenant_is_never_touched(session, api):
    """tcp-xjg4: the only cluster left belongs to someone else. Made before the run and without the project mark,
    it is no item of the run: the row closes as gone and no delete reaches the cluster."""
    svc_, uid = session
    _unrecorded_cluster(svc_, uid, api)
    foreign = "%s/%s" % (CLUSTERS, U2)
    api.live.add(foreign)
    api.reads[CLUSTERS] = {"kind": "Cluster", "items": [
        {"metadata": {"uid": U2, "name": "cce-cc", "creationTimestamp": LONG_AGO}, "spec": {}}]}
    ended = run_op(svc_, uid, "end")
    assert ended["failed"] == [] and ended["removed"][0]["note"].startswith(labadmin.SETTLE_GONE), ended
    assert _deletes(api) == [] and foreign in api.live


def test_a_foreign_cluster_made_during_the_run_is_not_proven_and_the_row_stays(session, api):
    """A colleague made a cluster while the run was open: it may be the run's, it may not. Nothing is deleted and
    the row stays with the reason."""
    svc_, uid = session
    _unrecorded_cluster(svc_, uid, api)
    foreign = "%s/%s" % (CLUSTERS, U2)
    api.live.add(foreign)
    api.reads[CLUSTERS] = {"items": [{"metadata": {"uid": U2, "name": "cce-cc", "creationTimestamp": _now_text()}}]}
    ended = run_op(svc_, uid, "end")
    assert [(c["label"], c["error"]) for c in ended["failed"]] == [("cce clusters", labadmin.SETTLE_DOUBT)], ended
    assert _deletes(api) == [] and foreign in api.live


def test_the_one_cluster_of_the_run_is_deleted_as_usual_and_the_colleagues_stays(session, api):
    svc_, uid = session
    _unrecorded_cluster(svc_, uid, api)
    ours, foreign = "%s/%s" % (CLUSTERS, U1), "%s/%s" % (CLUSTERS, U2)
    api.live |= {ours, foreign}
    api.reads[CLUSTERS] = {"items": [
        {"metadata": {"uid": U2, "name": "cce-cc", "creationTimestamp": LONG_AGO}},
        {"metadata": {"uid": U1, "name": "%s-lr" % PROJECT, "creationTimestamp": _now_text(),
                      "labels": {"awb-project": PROJECT}}}]}
    ended = run_op(svc_, uid, "end")
    assert ended["failed"] == [] and ended["removed"] == [{"label": "cce clusters", "name": "%s-lr" % PROJECT}], ended
    deletes = [(p, q) for m, p, _h, q, _b in api.sent if m == "DELETE"]
    assert deletes == [(ours, FLAGS)], deletes
    assert foreign in api.live and ours not in api.live


def test_an_item_another_run_records_or_another_project_tags_is_not_the_runs():
    since = time.time() - 600
    now = time.time()
    made = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 60))
    assert labadmin.item_of_run({"id": U1, "name": "x", "created": made, "tags": [{"key": "awb-project",
                                                                                     "value": PROJECT}]},
                                PROJECT, since, now) == "ours"
    assert labadmin.item_of_run({"id": U1, "name": "%s-db" % PROJECT, "created": made,
                                 "tags": ["awb-project=tcp-zz99"]}, PROJECT, since, now) == "no"
    assert labadmin.item_of_run({"id": U1, "name": "%s-db" % PROJECT, "created": "2026-01-05T10:00:00+0100"},
                                PROJECT, since, now) == "no"
    assert labadmin.item_of_run({"id": U1, "name": "%s-db" % PROJECT}, PROJECT, since, now) == "doubt"
    assert labadmin.item_of_run({"id": U1, "name": "someone", "created": made}, PROJECT, since, now) == "doubt"
    # a time with a zone is read in UTC
    assert labadmin._item_time("2026-12-09T12:00:00+0100") == labadmin._item_time("2026-12-09 11:00:00 UTC")


def test_a_list_that_cannot_be_read_or_is_one_page_leaves_the_row(session, api):
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    api.answers["instance"] = (201, {"something_else": "x"})
    lab_call(svc_, uid, "POST", "premium-waf", "/v1/{project_id}/premium-waf/instance", run, body={})
    ended = run_op(svc_, uid, "end")                     # the GET answers 404
    assert [(c["label"], c["error"]) for c in ended["failed"]] == [("premium-waf instance", "not recorded")], ended
    api.reads[WAF] = {"items": [{"id": U3, "name": "cce-cc"}], "total": 40}
    again = run_op(svc_, uid, "end")                     # one page of a longer list
    assert [(c["label"], c["error"]) for c in again["failed"]] == [("premium-waf instance", "not recorded")], again
    assert _deletes(api) == []


# --------------------------------------------------------------------------- 3: the rows of an ended run


def test_the_next_end_of_an_ended_run_settles_its_old_rows(session, api):
    """tcp-bj3o: the topic row stayed after the end. The next end reads the topics and closes it; awb-alerts, which
    is no item of the run, stays."""
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    api.answers["topics"] = (201, {"request_id": "r" * 32})
    lab_call(svc_, uid, "POST", "smn", "/v2/{project_id}/notifications/topics", run, body={"name": "x"})
    first = run_op(svc_, uid, "end")
    assert [c["error"] for c in first["failed"]] == ["not recorded"], first
    api.reads["/v2/%s/notifications/topics" % P_DE] = {"topics": [{"topic_urn": "urn:smn:eu-de:%s:awb-alerts" % P_DE,
                                                                    "name": "awb-alerts"}], "topic_count": 1}
    second = run_op(svc_, uid, "end")
    assert second["run"] == run and second["failed"] == [], second
    assert [r for r in run_op(svc_, uid, "status")["runs"] if r["run"] == run] == []
    assert _deletes(api) == []


# --------------------------------------------------------------------------- 4: objects inside a cluster (tcp-xjg4)

K8S_OBJECTS = "/api/v1/namespaces/default/configmaps"


def test_an_object_whose_answer_names_nothing_keeps_its_cluster_on_the_row():
    made = labadmin.creates("POST", "cce", K8S_OBJECTS, {}, 201, {"kind": "ConfigMap"}, "eu-de", headers={"X-Cluster-ID": U1})
    assert [(m["label"], m["state"], m["delete"]["headers"]) for m in made] == [
        ("cce configmaps", "unrecorded", {"X-Cluster-ID": U1})], made


def test_an_object_of_the_runs_cluster_is_gone_once_the_cluster_is_gone(session, api):
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    api.answers["clusters"] = (201, {"metadata": {"uid": U1, "name": "%s-lr" % PROJECT}, "spec": {}, "status": {}})
    lab_call(svc_, uid, "POST", "cce", "/api/v3/projects/{project_id}/clusters", run, body={})
    api.answers["configmaps"] = (201, {"kind": "ConfigMap"})
    lab_call(svc_, uid, "POST", "cce", K8S_OBJECTS, run, body={}, headers={"X-Cluster-ID": U1})
    ours, foreign = "%s/%s" % (CLUSTERS, U1), "%s/%s" % (CLUSTERS, U2)
    api.live |= {ours, foreign}
    api.reads[CLUSTERS] = {"items": [{"metadata": {"uid": U2, "name": "cce-cc", "creationTimestamp": LONG_AGO}}]}
    api.sent.clear()
    ended = run_op(svc_, uid, "end")
    assert ended["failed"] == [], ended
    gone = next(c for c in ended["removed"] if c["label"] == "cce configmaps")
    assert gone["note"].startswith(labadmin.CLUSTER_GONE) and U1 in gone["note"], gone
    assert _deletes(api) == [ours] and foreign in api.live
    assert not [p for m, p, *_r in api.sent if p.startswith("/api/v1")]


def test_an_object_of_a_cluster_that_is_still_there_stays(session, api):
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    api.answers["configmaps"] = (201, {"kind": "ConfigMap"})
    lab_call(svc_, uid, "POST", "cce", K8S_OBJECTS, run, body={}, headers={"X-Cluster-ID": U2})
    api.live.add("%s/%s" % (CLUSTERS, U2))
    api.reads[CLUSTERS] = {"items": [{"metadata": {"uid": U2, "name": "cce-cc", "creationTimestamp": LONG_AGO}}]}
    ended = run_op(svc_, uid, "end")
    assert [(c["label"], c["error"]) for c in ended["failed"]] == [("cce configmaps", "not recorded")], ended
    assert _deletes(api) == []


def _legacy_object_row(svc_, uid, at="2026-12-01T10:00:00Z"):
    """A row of before 2026-12-02: the object create kept no X-Cluster-ID."""
    run = run_op(svc_, uid, "start")["run"]
    p = svc_.paths_fn()
    with svc_.lab.lock:
        rec = next(r for r in labruns.load_runs(p) if r["id"] == run)
        rec["created"].append({"label": "cce configmaps", "name": K8S_OBJECTS, "state": "unrecorded", "n": 1, "at": at,
                               "delete": {"method": "POST", "service": "cce", "region": "eu-de", "path": K8S_OBJECTS}})
        labadmin.save(p, rec)
    return run


def test_an_object_without_its_cluster_stays_while_an_older_cluster_may_hold_it(session, api):
    """tcp-xjg4: the colleague's cluster is older than the object, so the object may be in it: the row stays and
    no call reaches the inside of a cluster."""
    svc_, uid = session
    _legacy_object_row(svc_, uid)
    api.reads[CLUSTERS] = {"items": [{"metadata": {"uid": U2, "name": "cce-cc", "creationTimestamp": LONG_AGO}}]}
    ended = run_op(svc_, uid, "end")
    assert [(c["label"], c["error"]) for c in ended["failed"]] == [("cce configmaps", labadmin.CLUSTER_UNKNOWN)], ended
    assert _deletes(api) == [] and not [p for m, p, *_r in api.sent if p.startswith("/api/v1")]


def test_an_object_without_its_cluster_is_gone_when_every_cluster_now_is_younger(session, api):
    svc_, uid = session
    _legacy_object_row(svc_, uid)
    api.reads[CLUSTERS] = {"items": [{"metadata": {"uid": U2, "name": "cce-cc", "creationTimestamp": _now_text()}}]}
    ended = run_op(svc_, uid, "end")
    assert ended["failed"] == [] and ended["removed"][0]["note"].startswith(labadmin.CLUSTER_GONE), ended
    assert _deletes(api) == []


# --------------------------------------------------------------------------- 5: the Workbench's own topic (tcp-bj3o)


def test_the_workbench_topic_is_never_the_runs_item_and_never_deleted(session, api):
    svc_, uid = session
    own = "urn:smn:eu-de:%s:awb-alerts" % P_DE
    topics = "/v2/%s/notifications/topics" % P_DE
    run = run_op(svc_, uid, "start")["run"]
    api.answers["topics"] = (201, {"request_id": "r" * 32})
    lab_call(svc_, uid, "POST", "smn", "/v2/{project_id}/notifications/topics", run, body={"name": "x"})
    api.reads[topics] = {"topics": [{"topic_urn": own, "name": "awb-alerts", "create_time": _now_text()}]}
    api.live.add("%s/%s" % (topics, own))
    first = run_op(svc_, uid, "end")                     # without the setting the topic is not proven: it stays
    assert [c["error"] for c in first["failed"]] == [labadmin.SETTLE_DOUBT], first
    svc_.settings = dict(svc_.settings or {}, notify_topic=own)
    second = run_op(svc_, uid, "end")
    assert second["failed"] == [], second
    assert second["removed"][0]["note"].endswith("%s: awb-alerts" % labadmin.WORKBENCH_ITEM), second
    assert _deletes(api) == [] and "%s/%s" % (topics, own) in api.live
