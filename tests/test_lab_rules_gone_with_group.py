"""A record that says live while the cloud says gone (run-20261103-134717-6bq3 of tcp-bytg): two security group rules
answered 404 but the run record still listed them live, because they went with their deleted group and only a
direct DELETE of a resource marked it removed. Now a group delete that answers 2xx or 404 removes its rules, and
`awb lab run status` reads a create listed live for more than a day once and removes it on 404. The platform's
cascade is played by taking the rule out of the stand-in by hand. Every id here is invented."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import LAB, P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

GROUPS = "/v1/%s/security-groups" % P_DE
RULES = "/v1/%s/security-group-rules" % P_DE


def _left(svc, uid):
    return [(c["label"], c["state"]) for r in run_op(svc, uid, "status")["runs"] for c in r.get("left") or []]


def _group_and_rule(svc, uid, run):
    g = lab_call(svc, uid, "POST", "vpc", GROUPS, run, body={"security_group": {"name": "lr-sg"}})
    assert g["ok"] and g["created"], g
    gid = g["path"] and next(iter(g["data"].values()))["id"]
    r = lab_call(svc, uid, "POST", "vpc", RULES, run,
                 body={"security_group_rule": {"security_group_id": gid, "direction": "ingress"}})
    assert r["ok"] and r["created"], r
    rid = next(iter(r["data"].values()))["id"]
    return gid, rid


def _cascade(fake, rid):
    fake.store.pop("%s/%s" % (RULES, rid), None)        # the platform deletes the rules of a deleted group


def test_a_group_delete_removes_its_rules_from_the_record(session, fake):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    gid, rid = _group_and_rule(svc, uid, run)
    assert len(_left(svc, uid)) == 2
    _cascade(fake, rid)
    assert lab_call(svc, uid, "DELETE", "vpc", "%s/%s" % (GROUPS, gid), run)["status"] == 204
    assert _left(svc, uid) == []
    record = labadmin.open_run(svc.paths_fn(), PROJECT, LAB)
    rule = next(c for c in record["created"] if "rules" in c["label"])
    assert rule["state"] == "removed" and rule["parent"] == gid and rule["removed_with"] == gid
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and fake.deleted == [], ended


def test_a_group_404_in_a_later_run_removes_a_rule_recorded_without_its_parent(session, fake):
    svc, uid = session
    first = run_op(svc, uid, "start")["run"]
    gid, rid = _group_and_rule(svc, uid, first)
    # the record as run 6bq3 holds it: the rule without its parent, both left live after the end of the run
    p = svc.paths_fn()
    record = labadmin.open_run(p, PROJECT, LAB)
    for c in record["created"]:
        c.pop("parent", None)
    record["state"] = "ended"
    labadmin.save(p, record)
    second = run_op(svc, uid, "start")["run"]
    _cascade(fake, rid)
    fake.store.pop("%s/%s" % (GROUPS, gid))             # the group was deleted in the console
    assert lab_call(svc, uid, "DELETE", "vpc", "%s/%s" % (GROUPS, gid), second)["status"] == 404
    old = next(r for r in labadmin.load_runs(p) if r["id"] == first)
    states = {c["label"]: (c["state"], c.get("removed_in")) for c in old["created"]}
    assert states == {"vpc security-groups": ("removed", second), "vpc security-group-rules": ("removed", second)}


def test_a_rule_whose_read_still_answers_stays_live(session, fake):
    svc, uid = session
    first = run_op(svc, uid, "start")["run"]
    gid, _rid = _group_and_rule(svc, uid, first)
    p = svc.paths_fn()
    record = labadmin.open_run(p, PROJECT, LAB)
    for c in record["created"]:
        c.pop("parent", None)
    labadmin.save(p, record)
    other = "%032x" % 0x5eed
    fake.store["%s/%s" % (GROUPS, other)] = {}
    lab_call(svc, uid, "DELETE", "vpc", "%s/%s" % (GROUPS, other), first)
    rule = next(c for c in labadmin.open_run(p, PROJECT, LAB)["created"] if "rules" in c["label"])
    assert rule["state"] == "live"                      # the read answered 200: no proof, the record stays


def _age(p, days):
    record = labadmin.open_run(p, PROJECT, LAB)
    when = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for c in record["created"]:
        c["at"] = when
    labadmin.save(p, record)


def test_status_reads_a_day_old_live_create_and_removes_it_on_404(session, fake):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    gid, rid = _group_and_rule(svc, uid, run)
    p = svc.paths_fn()
    _cascade(fake, rid)
    _age(p, 0)
    assert len(_left(svc, uid)) == 2                    # a young record is not read
    _age(p, 2)
    assert _left(svc, uid) == [("vpc security-groups", "live")]
    rule = next(c for c in labadmin.open_run(p, PROJECT, LAB)["created"] if "rules" in c["label"])
    assert rule["state"] == "removed" and rule["removed_in"] == "status read" and rule.get("gone_read")
    group = next(c for c in labadmin.open_run(p, PROJECT, LAB)["created"] if "rules" not in c["label"])
    assert group.get("read_at")
    # read once a day: the group goes in the console now, the next status does not read it again yet
    fake.store.pop("%s/%s" % (GROUPS, gid))
    assert _left(svc, uid) == [("vpc security-groups", "live")]


def test_the_helpers_name_only_groups_and_rules():
    gid = "a" * 32
    assert labadmin.group_deleted("DELETE", "vpc", "/v1/p/security-groups/" + gid, 204) == gid
    assert labadmin.group_deleted("DELETE", "vpc", "/v2.0/security-groups/" + gid, 404) == gid
    assert labadmin.group_deleted("DELETE", "vpc", "/v1/p/security-groups/" + gid, 409) is None
    assert labadmin.group_deleted("DELETE", "vpc", "/v1/p/security-group-rules/" + gid, 204) is None
    assert labadmin.group_deleted("GET", "vpc", "/v1/p/security-groups/" + gid, 200) is None
    body = {"security_group_rule": {"security_group_id": gid}}
    assert labadmin.rule_parent("POST", "vpc", "/v1/p/security-group-rules", body) == gid
    assert labadmin.rule_parent("POST", "vpc", "/v1/p/security-groups", body) is None
