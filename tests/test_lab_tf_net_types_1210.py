"""Ask 2026-12-10-tcp-bqxi-25: the network modules of a landing zone name seven types the end of a run could not
delete, and the refusal of the folder was cut after about 300 characters. The end deletes them now (an accepter with
the peering connection it belongs to, a route of a route table by the PUT of its table, a bucket policy by its own
delete) and the client prints every reason of a refused credential in full, one per line. Every name and id here is
invented."""
from __future__ import annotations

import pytest

from awb import labclient, labterraform
from awb.tcp import labadmin, labtf
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import project  # noqa: F401
from tests.test_lab_tf_policy import HUB_DATA, HUB_RESOURCES
from tests.test_lr_lab_runs import LAB, fake, svc  # noqa: F401

NEW = ["opentelekomcloud_er_flow_log_v3", "opentelekomcloud_vpc_secgroup_v3", "opentelekomcloud_vpc_secgroup_rule_v3",
       "opentelekomcloud_vpc_route_table_route_v1", "opentelekomcloud_vpc_peering_connection_accepter_v2",
       "opentelekomcloud_vpc_route_v2", "opentelekomcloud_obs_bucket_policy"]
ER = "%032x" % 0x9a1
RT = "%032x" % 0x9a2
ID = "%032x" % 0x9a3


def _row(rtype, rid=ID, **attrs):
    return labtf._rows({"resources": [{"type": rtype, "id": rid, "address": "module.net.%s.a" % rtype,
                                       "attrs": attrs}]})[0]


def test_net_the_seven_types_get_rights_and_the_policy_still_fits():
    allow, refused = labtf.rights(NEW, [])
    assert refused == []
    assert {"vpc:*:*", "er:*:*", "obs:*:*"} <= set(allow)
    allow, refused = labtf.rights(sorted(set(NEW + ["opentelekomcloud_" + t for t in HUB_RESOURCES])),
                                  ["opentelekomcloud_" + t for t in HUB_DATA])
    assert refused == []
    assert labtf._size(labtf.policy(allow)) <= labtf.MAX_POLICY < 2048


@pytest.mark.parametrize("rtype, attrs, method, path", [
    ("opentelekomcloud_er_flow_log_v3", {"instance_id": ER}, "DELETE",
     "/v3/{project_id}/enterprise-router/%s/flow-logs/%s" % (ER, ID)),
    ("opentelekomcloud_vpc_secgroup_v3", {}, "DELETE", "/v3/{project_id}/vpc/security-groups/%s" % ID),
    ("opentelekomcloud_vpc_secgroup_rule_v3", {}, "DELETE", "/v3/{project_id}/vpc/security-group-rules/%s" % ID),
    ("opentelekomcloud_vpc_route_v2", {}, "DELETE", "/v2.0/vpc/routes/%s" % ID),
    ("opentelekomcloud_vpc_peering_connection_accepter_v2", {}, "DELETE", "/v2.0/vpc/peerings/%s" % ID),
])
def test_net_each_type_gets_its_rest_delete(rtype, attrs, method, path):
    e = labtf.entry(_row(rtype, **attrs), "eu-de", "terraform/net")
    assert e["state"] == "live" and e["delete"]["method"] == method and e["delete"]["path"] == path
    assert e["delete"]["service"] == labtf.TF_DELETES[rtype][1]


def test_net_a_flow_log_without_its_router_is_not_recorded():
    assert labtf.entry(_row("opentelekomcloud_er_flow_log_v3"), "eu-de", "t")["state"] == "unrecorded"


def test_net_a_route_of_a_table_is_taken_out_by_the_put_of_its_table_and_read_there():
    row = _row("opentelekomcloud_vpc_route_table_route_v1", rid="route-invented", route_table_id=RT,
               vpc_id=ER, destination="10.20.0.0/16")
    assert row["attrs"]["destination"] == "10.20.0.0/16"
    d = labtf.entry(row, "eu-de", "t")["delete"]
    assert d["method"] == "PUT" and d["path"] == "/v1/{project_id}/routetables/%s" % RT and d["check"] == "routes"
    assert d["body"] == {"routetable": {"routes": {"del": [{"destination": "10.20.0.0/16"}]}}}
    still = b'{"routetable": {"routes": [{"destination": "10.20.0.0/16", "type": "peering"}]}}'
    other = b'{"routetable": {"routes": [{"destination": "10.30.0.0/16", "type": "peering"}]}}'
    assert not labadmin._routes_gone(still, d) and labadmin._routes_gone(other, d)
    # no destination, or one that is no CIDR: the end cannot take it out and names it
    for bad in ({}, {"destination": "10.20.0.0/16; x"}):
        row = _row("opentelekomcloud_vpc_route_table_route_v1", route_table_id=RT, **bad)
        assert "destination" not in row["attrs"]
        assert labtf.entry(row, "eu-de", "t")["state"] == "unrecorded"


def test_net_a_bucket_policy_is_deleted_by_its_own_delete_and_read_with_get(monkeypatch):
    d = labtf.entry(_row("opentelekomcloud_obs_bucket_policy", rid="tcp-q7m4-logs", bucket="tcp-q7m4-logs"),
                    "eu-de", "t")["delete"]
    assert d["method"] == "DELETE" and d["service"] == "obs" and d["path"] == "/tcp-q7m4-logs"
    assert d["query"] == {"policy": ""} and d["read"]["query"] == {"policy": ""}
    sent = []

    def send(svc, signer, run_id, method, service, path, query, *rest):
        sent.append((method, path, query))
        return 404, {}, b"", path
    monkeypatch.setattr(labadmin, "_send", send)
    assert labadmin._read_gone(None, None, "run-x", d) == (True, 404)
    assert sent == [("GET", "/tcp-q7m4-logs", {"policy": ""})]
    # a bucket of the run is still read with HEAD
    bucket = labtf.entry(_row("opentelekomcloud_obs_bucket", rid="tcp-q7m4-logs"), "eu-de", "t")["delete"]
    labadmin._read_gone(None, None, "run-x", bucket)
    assert sent[-1][0] == "HEAD"


def test_net_every_reason_of_a_refused_folder_is_printed_whole_one_per_line(project, fake, capsys):  # noqa: F811
    folder, tf = project
    unknown = ["opentelekomcloud_invented_%s_with_a_long_name_v9" % w for w in ("alpha", "beta", "gamma", "delta",
                                                                                 "epsilon", "zeta")]
    (tf / "more.tf").write_text("".join('resource "%s" "a" {}\n' % t for t in unknown), encoding="utf-8")
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    capsys.readouterr()
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone"]) == labterraform.EXIT_REFUSED
    err = capsys.readouterr().err
    assert " ..." not in err and "(6 reasons)" in err
    lines = err.splitlines()
    for t in unknown:
        want = "  resource type %s: the end of a run cannot delete it (ask development to add it)" % t
        assert want in lines, want
