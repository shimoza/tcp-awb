"""The lab findings of the attacker review of 2026-12-06 (presentations/review-2026-12-06/FINDINGS.md): L1 the end
deletes only an elastic IP that CCE made during the run, L2 an IAM grant made with PUT is recorded again. Every id
here is invented."""
from __future__ import annotations

import time
from types import SimpleNamespace

from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_creates_table import U1, U2, U3, api  # noqa: F401
from tests.test_lr_lab_runs import P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

EIPS = "/v1/%s/publicips" % P_DE
CLUSTERS = "/api/v3/projects/%s/clusters" % P_DE
OLD, KEPT = "0a" * 16, "0b" * 16


def _stamp(offset: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + offset))


def _cluster_with_a_node(svc, uid, api, address: str) -> str:
    run = run_op(svc, uid, "start")["run"]
    api.answers["clusters"] = (201, {"kind": "Cluster", "metadata": {"uid": U1, "name": "lr-cce"}, "spec": {},
                                     "status": {}})
    lab_call(svc, uid, "POST", "cce", "/api/v3/projects/{project_id}/clusters", run, body={"kind": "Cluster"})
    api.reads["%s/%s/nodes" % (CLUSTERS, U1)] = {"items": [
        {"metadata": {"uid": U2, "name": "lr-node"}, "status": {"publicIP": address}}]}
    api.live.add("%s/%s" % (CLUSTERS, U1))
    return run


# --------------------------------------------------------------------------- L1


def test_l1_an_eip_that_was_there_before_the_run_is_not_deleted_with_the_node_it_is_bound_to(session, api):
    """A session bound an EIP of last month to a node of its run (PUT /v1/{project_id}/publicips/{id} with a port):
    the end read the node's public IP, found the EIP by its address and deleted it as if the run had made it."""
    svc, uid = session
    _cluster_with_a_node(svc, uid, api, "80.158.1.2")
    api.reads[EIPS] = {"publicips": [{"id": OLD, "public_ip_address": "80.158.1.2", "status": "ACTIVE",
                                      "create_time": _stamp(-40 * 86400)}]}
    api.live.add("%s/%s" % (EIPS, OLD))
    api.sent.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [], ended
    assert "%s/%s" % (EIPS, OLD) not in [p for m, p, *_ in api.sent if m == "DELETE"]
    assert "%s/%s" % (EIPS, OLD) in api.live
    assert [r["label"] for r in ended["removed"]] == ["cce clusters"]


def test_l1_an_eip_without_a_readable_create_time_is_left_alone(session, api):
    svc, uid = session
    _cluster_with_a_node(svc, uid, api, "80.158.1.2")
    api.reads[EIPS] = {"publicips": [{"id": OLD, "public_ip_address": "80.158.1.2"},
                                     {"id": KEPT, "public_ip_address": "80.158.1.2", "create_time": "soon"}]}
    api.live |= {"%s/%s" % (EIPS, OLD), "%s/%s" % (EIPS, KEPT)}
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and len(ended["removed"]) == 1, ended
    assert {"%s/%s" % (EIPS, OLD), "%s/%s" % (EIPS, KEPT)} <= api.live


def test_l1_an_eip_made_during_the_run_is_still_deleted(session, api):
    svc, uid = session
    _cluster_with_a_node(svc, uid, api, "80.158.1.2")
    api.reads[EIPS] = {"publicips": [{"id": U3, "public_ip_address": "80.158.1.2", "create_time": _stamp(5)}]}
    api.live.add("%s/%s" % (EIPS, U3))
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and len(ended["removed"]) == 2, ended
    assert "%s/%s" % (EIPS, U3) not in api.live


def test_l1_an_eip_a_live_row_of_the_project_lists_or_another_run_records_is_left_alone(session, api, tmp_path):
    """Even a fresh EIP stays when RESOURCES.md lists it live or a record of another run on the tenant names it."""
    svc, uid = session
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "RESOURCES.md").write_text(
        "# Resources of %s\n\n| Handle | Type | Region | ID | State | Note |\n|---|---|---|---|---|---|\n"
        "| eip-1 | vpc publicips | eu-de | `%s` | live | kept for the stand |\n" % (PROJECT, KEPT), encoding="utf-8")
    row = svc._project_row(PROJECT)
    svc._project_row = lambda code: SimpleNamespace(**dict(vars(row), path=str(folder))) if code == PROJECT else None
    assert [labadmin._row_id(r) for r in labadmin.listed_rows(svc, PROJECT)] == [KEPT]
    run = _cluster_with_a_node(svc, uid, api, "80.158.1.2")
    other = {"id": "run-20261201-101010-abcd", "project": "tcp-zz99", "tenant": "test-10491", "state": "ended",
             "created": [{"n": 1, "state": "kept", "label": "vpc publicips", "name": OLD,
                          "delete": {"method": "DELETE", "service": "vpc", "path": "%s/%s" % (EIPS, OLD)}}]}
    p = svc.paths_fn()
    mine = next(r for r in labadmin.load_runs(p) if r["id"] == run)
    other["tenant"] = mine["tenant"]
    labadmin.save(p, other)
    api.reads[EIPS] = {"publicips": [{"id": i, "public_ip_address": "80.158.1.2", "create_time": _stamp(5)}
                                     for i in (OLD, KEPT)]}
    api.live |= {"%s/%s" % (EIPS, OLD), "%s/%s" % (EIPS, KEPT)}
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and len(ended["removed"]) == 1, ended
    assert {"%s/%s" % (EIPS, OLD), "%s/%s" % (EIPS, KEPT)} <= api.live


def test_l1_the_time_of_an_eip_reads_both_forms():
    assert labadmin._eip_time("2026-12-05 21:10:03") == labadmin._eip_time("2026-12-05T21:10:03Z")
    assert labadmin._eip_time("") is None and labadmin._eip_time(None) is None and labadmin._eip_time(7) is None


# --------------------------------------------------------------------------- L2


def test_l2_an_iam_grant_made_with_put_is_recorded_with_the_delete_that_takes_it_back():
    """c68dd58 made every PUT to a platform id no create (the rename of a subnet). IAM grants a role and adds a user
    to a group exactly so; the end no longer took the grant back and reported clean."""
    domain, group, role, user = "d" * 32, "1c" * 16, "2d" * 16, "3e" * 16
    for path, label in (("/v3/domains/%s/groups/%s/roles/%s" % (domain, group, role), "iam roles"),
                        ("/v3/projects/%s/groups/%s/roles/%s" % (P_DE, group, role), "iam roles"),
                        ("/v3/groups/%s/users/%s" % (group, user), "iam users")):
        made = labadmin.creates("PUT", "iam", path, {}, 204, None, "eu-de", absent=True)
        assert [(m["label"], m["delete"]["method"], m["delete"]["path"]) for m in made] == [(label, "DELETE", path)]
        # a grant that was there (the read before answered 204) is no create
        assert labadmin.creates("PUT", "iam", path, {}, 204, None, "eu-de", absent=False) == []
    # the rename of a subnet stays no create
    assert labadmin.creates("PUT", "vpc", "/v1/%s/vpcs/%s/subnets/%s" % (P_DE, U1, U2), {}, 200, {}, "eu-de",
                            absent=True) == []


# --------------------------------------------------------------------------- L3


def _aged(svc, days: float, read_days: float | None = None):
    """The open run with every create `days` old (and last read `read_days` ago)."""
    from datetime import datetime, timedelta, timezone

    def stamp(d):
        return (datetime.now(timezone.utc) - timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ")

    p = svc.paths_fn()
    record = next(r for r in labadmin.load_runs(p) if r.get("state") == "open")
    for c in record["created"]:
        c["at"] = stamp(days)
        if read_days is not None and c.get("read_at"):
            c["read_at"] = stamp(read_days)
    labadmin.save(p, record)
    return p


def _states(svc):
    record = next(r for r in labadmin.load_runs(svc.paths_fn()) if r.get("state") == "open")
    return {c["label"]: (c["state"], bool(c.get("read_ok"))) for c in record["created"]}


def test_l3_the_read_of_a_subnet_goes_to_the_path_vpc_reads_it_at():
    d = {"method": "DELETE", "service": "vpc", "path": "/v1/%s/vpcs/%s/subnets/%s" % (P_DE, U1, U2)}
    assert labadmin._read_path(d) == "/v1/%s/subnets/%s" % (P_DE, U2)
    assert labadmin._read_path(dict(d, path="/v1/%s/vpcs/%s" % (P_DE, U1))) == "/v1/%s/vpcs/%s" % (P_DE, U1)


def test_l3_a_status_read_that_answers_404_at_a_path_never_read_before_leaves_the_create_live(session, api):
    """`awb lab run status` read a create that was live for a day at its delete path and set it to removed on a
    404. For a kind whose delete path is no read route the 404 says nothing: the create left the list the end
    deletes and the end reported clean while it ran on."""
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["instances"] = (200, {"instance": {"id": U1, "name": "lr-db"}})
    made = lab_call(svc, uid, "POST", "rds", "/v3/{project_id}/instances", run, body={"name": "lr-db"})
    assert made["created"] == ["rds instances"], made
    _aged(svc, 2)
    api.sent.clear()
    assert run_op(svc, uid, "status")["runs"][0]["left"][0]["state"] == "live"
    assert [m for m, *_ in api.sent] == ["GET"]                      # read once, the 404 proved nothing
    assert _states(svc) == {"rds instances": ("live", False)}
    # the end still sends its delete
    api.live.add("/v3/%s/instances/%s" % (P_DE, U1))
    ended = run_op(svc, uid, "end")
    assert [r["label"] for r in ended["removed"]] == ["rds instances"] and api.live == set(), ended


def test_l3_a_404_after_a_read_that_answered_200_removes_the_create(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["instances"] = (200, {"instance": {"id": U1, "name": "lr-db"}})
    lab_call(svc, uid, "POST", "rds", "/v3/{project_id}/instances", run, body={"name": "lr-db"})
    path = "/v3/%s/instances/%s" % (P_DE, U1)
    api.live.add(path)
    _aged(svc, 2)
    run_op(svc, uid, "status")
    assert _states(svc) == {"rds instances": ("live", True)}        # the read path answered: it is a read route
    api.live.discard(path)                                           # deleted in the console
    _aged(svc, 3, read_days=2)
    assert run_op(svc, uid, "status")["runs"][0]["left"] == []
    assert _states(svc)["rds instances"][0] == "removed"


# --------------------------------------------------------------------------- L5


def test_l5_a_delete_that_answers_404_under_another_project_id_does_not_end_the_record(session, fake):
    """A script deleted a VPC of the run with the project id of another region in the path: 404, the id never was
    there. The record said removed, the end sent nothing and reported clean while the VPC stayed."""
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    vpc = lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/vpcs", run, body={"vpc": {"name": "lr-l5"}})
    vid = vpc["data"]["vpc"]["id"]
    real = "/v1/%s/vpcs/%s" % (P_DE, vid)
    wrong = lab_call(svc, uid, "DELETE", "vpc", "/v1/%s/vpcs/%s" % ("f" * 32, vid), run)
    assert wrong["status"] == 404 and real in fake.store
    left = run_op(svc, uid, "status")["runs"][0]["left"]
    assert [c["label"] for c in left] == ["vpc vpcs"], left             # still listed: the read answered 200
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [], ended
    assert fake.deleted == [real] and real not in fake.store            # the end deleted it and proved it gone


def test_l5_a_delete_that_answers_404_for_a_resource_that_is_gone_ends_the_record(session, fake):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    vpc = lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/vpcs", run, body={"vpc": {"name": "lr-l5"}})
    real = "/v1/%s/vpcs/%s" % (P_DE, vpc["data"]["vpc"]["id"])
    fake.store.pop(real)                                                # deleted in the console
    assert lab_call(svc, uid, "DELETE", "vpc", real, run)["status"] == 404
    assert run_op(svc, uid, "status")["runs"][0].get("left") in ([], None)
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and fake.deleted == [], ended


# --------------------------------------------------------------------------- L7


def _platform(monkeypatch, api, answer):
    """The stand-in with `answer(method, path)` asked first: a (status, body) of it is sent instead."""
    def http(method, url, headers, data, timeout=0):
        path = "/" + url.partition("//")[2].partition("/")[2].partition("?")[0]
        special = answer(method, path)
        if special is not None:
            return special[0], {}, special[1]
        return api(method, url, headers, data, timeout)
    monkeypatch.setattr(labadmin, "_http", http)
    monkeypatch.setattr(labadmin.time, "sleep", lambda s: None)


def _node_eip(api, address="80.158.1.2"):
    api.reads[EIPS] = {"publicips": [{"id": U3, "public_ip_address": address, "create_time": _stamp(0)}]}
    api.live.add("%s/%s" % (EIPS, U3))


def test_l7_an_eip_list_that_cannot_be_read_leaves_a_row_and_the_next_end_reads_it_again(session, api, monkeypatch):
    """The lookup went on in silence when the EIP list answered an error: the end reported clean and the EIP of the
    node stayed, billed."""
    svc, uid = session
    _cluster_with_a_node(svc, uid, api, "80.158.1.2")
    _node_eip(api)
    down = {"on": True}
    _platform(monkeypatch, api, lambda m, p: (500, b'{"code": "VPC.0101"}') if down["on"] and (m, p) == ("GET", EIPS)
              else None)
    ended = run_op(svc, uid, "end")
    assert [(f["label"], f["error"], f["delete"]) for f in ended["failed"]] == [
        ("vpc publicips", "not recorded", "DELETE vpc %s" % EIPS)], ended
    assert "%s/%s" % (EIPS, U3) in api.live                             # nothing was deleted blind
    down["on"] = False
    again = run_op(svc, uid, "end")                                     # the row holds the address of the node
    assert again["ok"] and again["failed"] == [], again
    assert "%s/%s" % (EIPS, U3) not in api.live
    assert [(m, p) for m, p, *_ in api.sent if m == "DELETE"][-1] == ("DELETE", "%s/%s" % (EIPS, U3))


def test_l7_a_node_list_that_cannot_be_read_leaves_a_row(session, api, monkeypatch):
    svc, uid = session
    _cluster_with_a_node(svc, uid, api, "80.158.1.2")
    _node_eip(api)
    nodes = "%s/%s/nodes" % (CLUSTERS, U1)
    _platform(monkeypatch, api, lambda m, p: (503, b"{}") if (m, p) == ("GET", nodes) else None)
    ended = run_op(svc, uid, "end")
    assert [(f["label"], f["error"]) for f in ended["failed"]] == [("vpc publicips", "not recorded")], ended
    assert "%s/%s" % (EIPS, U3) in api.live
    record = next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == ended["run"])
    row = next(c for c in record["created"] if c["state"] == "unrecorded")
    assert row["node_eips"] == [] and row["error"] == labadmin.NODE_EIPS_UNREAD


def test_l7_the_eip_of_a_node_waits_for_its_node_and_goes_at_the_next_end(session, api, monkeypatch):
    """The EIP rows had the highest numbers, so the end sent their delete first, while the EIP was bound, and
    tried again only while its own time lasted."""
    svc, uid = session
    _cluster_with_a_node(svc, uid, api, "80.158.1.2")
    _node_eip(api)
    cluster, eip = "%s/%s" % (CLUSTERS, U1), "%s/%s" % (EIPS, U3)
    stuck = {"on": True}
    _platform(monkeypatch, api, lambda m, p: (202, b"{}") if stuck["on"] and (m, p) == ("DELETE", cluster) else None)
    api.sent.clear()
    ended = run_op(svc, uid, "end")
    errors = {f["label"]: f["error"] for f in ended["failed"]}
    assert errors == {"cce clusters": "still there after delete: %s" % U1, "vpc publicips": labadmin.NODE_WAIT}, ended
    assert ("DELETE", eip) not in [(m, p) for m, p, *_ in api.sent] and eip in api.live
    stuck["on"] = False
    again = run_op(svc, uid, "end")
    assert again["ok"] and again["failed"] == [], again
    deletes = [p for m, p, *_ in api.sent if m == "DELETE"]
    assert deletes[-2:] == [cluster, eip] and api.live == set()         # the node first, then its EIP
