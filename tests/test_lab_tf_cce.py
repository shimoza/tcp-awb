"""Ask 2026-12-14-tcp-bqxi-12: a CCE test runs through Terraform. The end of a run deletes a cluster, a node pool and a
key pair, the node pool before the cluster and both before the network, and proves them gone; a plan that would put a
private key into the state or leave volumes behind is refused. Every name, id and key here is invented."""
from __future__ import annotations

import json
import time

import pytest

from awb import egress, labclient, labterraform
from awb.tcp import labadmin, labtf
from tests.test_egress import EGRESS
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_creates_table import FLAGS, api  # noqa: F401
from tests.test_lab_terraform import TAGS, _plan, _resource, _state, project  # noqa: F401
from tests.test_lr_lab_runs import LAB, P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

CLUSTER_T = "opentelekomcloud_cce_cluster_v3"
POOL_T = "opentelekomcloud_cce_node_pool_v3"
KEY_T = "opentelekomcloud_compute_keypair_v2"
VPC_T = "opentelekomcloud_vpc_v1"
CLUSTER, POOL, VPC, NODE, EIP = ("%08x-aaaa-4aaa-8aaa-%012x" % (0xcce0 + i, 0xcce0 + i) for i in range(5))
KEY = "%s-cce" % PROJECT
CLUSTERS = "/api/v3/projects/{project_id}/clusters"
CLUSTER_PATH = "%s/%s" % (CLUSTERS, CLUSTER)
POOL_PATH = "%s/nodepools/%s" % (CLUSTER_PATH, POOL)
KEY_PATH = "/v2.1/{project_id}/os-keypairs/%s" % KEY
VPC_PATH = "/v1/{project_id}/vpcs/%s" % VPC
PUBLIC = "ssh-ed25519 " + "A" * 40 + " invented"
ROWS = [(CLUSTER_T + ".c", CLUSTER_T, CLUSTER, {"vpc_id": VPC}),
        (POOL_T + ".p", POOL_T, POOL, {"cluster_id": CLUSTER, "key_pair": KEY}),
        (KEY_T + ".k", KEY_T, KEY, {"public_key": PUBLIC}),
        (VPC_T + ".v", VPC_T, VPC, None)]
GOOD = {"ignore_certificate_users_data": True, "delete_all_storage": "true", "delete_all_network": "true"}


def _real(path: str) -> str:
    return path.replace("{project_id}", P_DE)


def _entry(rtype, rid, **attrs):
    row = labtf._rows({"resources": [{"type": rtype, "id": rid, "address": rtype + ".a", "attrs": attrs}]})[0]
    return labtf.entry(row, "eu-de", "terraform/cce")


def _check(*changes):
    return labterraform.plan_check(_plan(*changes), PROJECT, [], sorted(labtf.TF_DELETES))


def _change(rtype, over=None, **kw):
    extra = {CLUSTER_T: GOOD, POOL_T: {"user_tags": TAGS, "key_pair": KEY}, KEY_T: {"public_key": PUBLIC}}[rtype]
    return _resource(rtype, KEY, tags=None, extra=dict(extra, **(over or {})), **kw)


# --------------------------------------------------------------------------- the delete of each type


def test_cce_the_cluster_goes_with_what_it_made_and_is_read_without_the_flags():
    e = _entry(CLUSTER_T, CLUSTER)
    d = e["delete"]
    assert (e["state"], d["method"], d["service"], d["path"]) == ("live", "DELETE", "cce", CLUSTER_PATH)
    assert d["query"] == labadmin.CLUSTER_DELETE_QUERY and d["read"] == {"path": CLUSTER_PATH}


@pytest.mark.parametrize("rid, attrs", [(POOL, {"cluster_id": CLUSTER}), ("%s/%s" % (CLUSTER, POOL), {}),
                                        ("%s/%s" % (CLUSTER, POOL), {"cluster_id": CLUSTER})])
def test_cce_a_node_pool_is_deleted_below_its_cluster(rid, attrs):
    e = _entry(POOL_T, rid, **attrs)
    assert (e["state"], e["delete"]["method"], e["delete"]["service"], e["delete"]["path"]) == (
        "live", "DELETE", "cce", POOL_PATH)


def test_cce_a_node_pool_without_its_cluster_is_not_recorded():
    assert _entry(POOL_T, POOL)["state"] == "unrecorded"


def test_cce_a_key_pair_is_deleted_by_its_name():
    e = _entry(KEY_T, KEY)
    assert (e["state"], e["delete"]["method"], e["delete"]["service"], e["delete"]["path"]) == (
        "live", "DELETE", "ecs", KEY_PATH)


def test_cce_the_state_row_holds_the_cluster_and_no_key():
    rows = labterraform.state_rows(_state(
        (POOL_T + ".p", POOL_T, POOL, {"cluster_id": CLUSTER, "password": "invented-value"}),
        (KEY_T + ".k", KEY_T, KEY, {"public_key": PUBLIC, "private_key": "invented-value"})))
    assert rows[0]["attrs"] == {"cluster_id": CLUSTER} and rows[1]["attrs"] == {}


def test_cce_the_three_types_get_rights_and_the_terraform_uid_reaches_cce():
    allow, refused = labtf.rights([CLUSTER_T, POOL_T, KEY_T], [])
    assert refused == [] and {"cce:*:*", "ecs:*:*"} <= set(allow)
    hosts = {e.dest for e in egress.read_tf((EGRESS / "ALLOW.md").read_text(encoding="utf-8"))}
    assert "cce.eu-de.otc.t-systems.com" in hosts


# --------------------------------------------------------------------------- the plan check


def test_cce_a_plan_of_the_three_types_passes():
    assert _check(_change(CLUSTER_T), _change(POOL_T), _change(KEY_T)) == []
    single = dict({k: "true" for k in labadmin.CLUSTER_DELETE_QUERY}, delete_all_storage=None, delete_all_network=None)
    assert _check(_change(CLUSTER_T, single)) == []


@pytest.mark.parametrize("rtype, over, word", [
    (KEY_T, {"public_key": None}, "its public_key is not given"),
    (KEY_T, {"public_key": ""}, "its public_key is not given"),
    (KEY_T, {"public_key": "-----BEGIN INVENTED-----"}, "its public_key is not given"),
    (KEY_T, {"shared": True}, "the run did not make it"),
    (KEY_T, {"name": "plain"}, "does not carry"),
    (CLUSTER_T, {"ignore_certificate_users_data": None}, "ignore_certificate_users_data = true"),
    (CLUSTER_T, {"authenticating_proxy": [{"ca": "x"}]}, "authenticating_proxy carries a private key"),
    (CLUSTER_T, {"delete_all_storage": None}, "delete_all_storage"),
    (CLUSTER_T, {"delete_all_network": "try"}, "delete_all_network"),
    (CLUSTER_T, {"delete_all_storage": None, "delete_all_network": None, "delete_evs": "true"}, "delete_all_storage"),
    (CLUSTER_T, {"enable_deletion_protection": True}, "keeps the cluster from its delete"),
    (POOL_T, {"user_tags": None}, "user_tags awb-project=%s" % PROJECT),
    (POOL_T, {"user_tags": {"awb-project": PROJECT}}, "awb-expiry=DATE are missing"),
])
def test_cce_the_plan_check_refuses(rtype, over, word):
    out = _check(_change(rtype, over))
    assert len(out) == 1 and word in out[0], out


def test_cce_a_node_password_is_refused():
    out = " ".join(_check(_change(POOL_T, {"key_pair": None, "password": "Invented-1"})))
    assert "log in with key_pair" in out and "Invented-1" not in out


def test_cce_a_public_key_known_only_after_the_apply_is_refused():
    change = _change(KEY_T)
    del change["change"]["after"]["public_key"]
    change["change"]["after_unknown"] = {"public_key": True, "private_key": True}
    assert "its public_key is not given" in " ".join(_check(change))


def test_cce_an_update_cannot_take_the_flags_back():
    change = _change(CLUSTER_T, {"ignore_certificate_users_data": False}, rid=CLUSTER, actions=("update",))
    out = labterraform.plan_check(_plan(change), PROJECT, [CLUSTER], sorted(labtf.TF_DELETES))
    assert len(out) == 1 and "ignore_certificate_users_data" in out[0]


# --------------------------------------------------------------------------- the end of the run


def _report(svc, uid, run, rows, step="applied"):
    got = run_op(svc, uid, "terraform", run=run, step=step, dir="terraform/cce",
                 resources=labterraform.state_rows(_state(*rows)))
    assert got["ok"], got
    return got


def test_cce_the_end_takes_the_node_pool_then_the_cluster_then_the_network(session, api):  # noqa: F811
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    _report(svc_, uid, run, ROWS)
    api.live |= {_real(p) for p in (CLUSTER_PATH, POOL_PATH, KEY_PATH, VPC_PATH)}
    api.sent.clear()
    ended = run_op(svc_, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and len(ended["removed"]) == 4, ended
    deletes = [(p, q) for m, p, _h, q, _b in api.sent if m == "DELETE"]
    assert deletes == [(_real(POOL_PATH), {}), (_real(CLUSTER_PATH), FLAGS), (_real(VPC_PATH), {}),
                       (_real(KEY_PATH), {})]
    reads = [(p, q) for m, p, _h, q, _b in api.sent if m == "GET"]
    assert {(_real(p), ()) for p in (CLUSTER_PATH, POOL_PATH, KEY_PATH)} <= {(p, tuple(q)) for p, q in reads}
    assert api.live == set()


def test_cce_the_eip_of_a_node_of_the_pool_goes_after_the_cluster(session, api):  # noqa: F811
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    _report(svc_, uid, run, ROWS[:2])
    api.reads[_real(CLUSTER_PATH) + "/nodes"] = {"items": [
        {"metadata": {"uid": NODE, "annotations": {"kubernetes.io/node-pool.id": POOL}},
         "status": {"publicIP": "80.158.1.2"}}]}
    eips = "/v1/%s/publicips" % P_DE
    api.reads[eips] = {"publicips": [{"id": EIP, "public_ip_address": "80.158.1.2",
                                      "create_time": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())}]}
    api.live |= {_real(CLUSTER_PATH), _real(POOL_PATH), "%s/%s" % (eips, EIP)}
    api.sent.clear()
    ended = run_op(svc_, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and len(ended["removed"]) == 3, ended
    assert [p for m, p, *_ in api.sent if m == "DELETE"] == [_real(POOL_PATH), _real(CLUSTER_PATH),
                                                            "%s/%s" % (eips, EIP)]


def test_cce_an_eip_terraform_made_is_not_recorded_a_second_time(session, api):  # noqa: F811
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    _report(svc_, uid, run, ROWS[:1] + [("opentelekomcloud_vpc_eip_v1.e", "opentelekomcloud_vpc_eip_v1", EIP, None)])
    api.reads[_real(CLUSTER_PATH) + "/nodes"] = {"items": [
        {"metadata": {"uid": NODE}, "status": {"publicIP": "80.158.1.2"}}]}
    eips = "/v1/%s/publicips" % P_DE
    api.reads[eips] = {"publicips": [{"id": EIP, "public_ip_address": "80.158.1.2",
                                      "create_time": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())}]}
    api.live |= {_real(CLUSTER_PATH), "%s/%s" % (eips, EIP)}
    ended = run_op(svc_, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and len(ended["removed"]) == 2, ended


def test_cce_the_order_keeps_objects_first_and_a_run_without_terraform_newest_first():
    def rec(n, label, path, **kw):
        return dict({"n": n, "label": label, "delete": {"service": "cce", "path": path}}, **kw)
    obj = rec(1, "cce deployments", "/apis/apps/v1/namespaces/default/deployments/lr-web")
    node = rec(2, "cce nodes", CLUSTER_PATH + "/nodes/" + NODE)
    eip = rec(9, "vpc publicips", "/v1/p/publicips/" + EIP, cce_node_eip=True)
    key = rec(7, "terraform ecs os-keypairs", KEY_PATH, tf_type=KEY_T)
    cluster = rec(5, "terraform cce clusters", CLUSTER_PATH, tf_type=CLUSTER_T)
    pool = rec(6, "terraform cce nodepools", POOL_PATH, tf_type=POOL_T)
    assert labadmin._end_order([eip, key, cluster, pool, node, obj]) == [obj, pool, node, cluster, key, eip]
    assert [c["n"] for c in labadmin._end_order([obj, eip, node, key])] == [7, 2, 1, 9]


def test_cce_a_key_pair_and_a_bucket_of_one_name_are_both_recorded(session, api):  # noqa: F811
    svc_, uid = session
    run = run_op(svc_, uid, "start")["run"]
    bucket = ("opentelekomcloud_obs_bucket.b", "opentelekomcloud_obs_bucket", KEY, {"bucket": KEY})
    assert [r["label"] for r in _report(svc_, uid, run, [ROWS[2], bucket])["recorded"]] == [
        "terraform ecs os-keypairs", "terraform obs bucket"]
    assert _report(svc_, uid, run, [ROWS[2], bucket])["recorded"] == []
    gone = _report(svc_, uid, run, [bucket], step="destroyed")
    assert [r["label"] for r in gone["removed"]] == ["terraform ecs os-keypairs"]


def test_cce_apply_and_end_through_the_commands(project, fake, capsys):  # noqa: F811
    _folder, tf = project
    (tf / "main.tf").write_text('provider "opentelekomcloud" {\n  region = "eu-de"\n}\n' + "".join(
        'resource "%s" "a" {}\n' % t for t in (CLUSTER_T, POOL_T, KEY_T)), encoding="utf-8")
    (tf / "plan.json").write_text(json.dumps(_plan(_change(CLUSTER_T), _change(POOL_T), _change(KEY_T))),
                                  encoding="utf-8")
    (tf / "state.json").write_text(json.dumps(_state(*ROWS[:3])), encoding="utf-8")
    (tf / "fail.json").write_text(json.dumps({"destroy": True}), encoding="utf-8")
    (tf / "destroy-plan.json").write_text(json.dumps(_plan(
        _resource(POOL_T, KEY, POOL, actions=("delete",)), kind="destroy")), encoding="utf-8")
    for p in (CLUSTER_PATH, POOL_PATH, KEY_PATH):
        fake.store[_real(p)] = {"there": True}
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 0
    assert "recorded #2 terraform cce nodepools" in capsys.readouterr().out
    assert labclient.run_main(["end"]) == 0                     # the destroy failed: the end deletes what is left
    assert "removed 3" in capsys.readouterr().out
    assert fake.deleted == [_real(p) for p in (POOL_PATH, CLUSTER_PATH, KEY_PATH)]
