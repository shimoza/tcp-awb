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
