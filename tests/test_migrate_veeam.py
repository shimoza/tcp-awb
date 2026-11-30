"""The recipe migrate-veeam (tcp-bytg 2026-11-30-9): the parameters of one VM, the read-only check of the isolated
network before any create, a timing line per step and one refusal line with its reason per step.

Every value here is invented; the bucket token comes from tests/fixtures.py.
"""
from __future__ import annotations

import copy

import pytest

from awb.tcp import keys, lab, migrateveeam as mv
from tests import fixtures

VID = "vpc-0001"
GOOD = {
    ("vpc", "/v1/{project_id}/vpcs"): {"vpcs": [{"id": VID, "name": mv.VPC}, {"id": "vpc-0002", "name": "other"}]},
    ("vpc", "/v1/{project_id}/subnets"): {"subnets": [{"id": "sn-1", "name": mv.SUBNET, "vpc_id": VID,
                                                      "cidr": "192.168.10.0/24"}]},
    ("vpc", "/v2.0/vpc/peerings"): {"peerings": []},
    ("nat", "/v2.0/nat_gateways"): {"nat_gateways": []},
    ("vpc", "/v1/{project_id}/publicips"): {"publicips": [{"id": "e-1", "private_ip_address": "10.0.0.5"}]},
    ("vpc", "/v1/{project_id}/routetables"): {"routetables": [{"id": "rt-1"}]},
    ("vpc", "/v1/{project_id}/routetables/rt-1"): {"routetable": {"routes": [{"type": "local"}]}},
    ("vpc", "/v2.0/vpc/routes"): {"routes": []},
    ("vpc", "/v1/{project_id}/security-groups"): {"security_groups": [
        {"name": mv.TARGET_SG, "security_group_rules": []},
        {"name": mv.HELPER_SG, "security_group_rules": [
            {"direction": "egress", "ethertype": "IPv4", "protocol": p, "port_range_min": lo, "port_range_max": hi,
             "remote_ip_prefix": net} for p, lo, hi, net in sorted(mv.HELPER_RULES, key=str)]}]},
}


def reader(world):
    calls = []

    def read(service, path, query):
        calls.append((service, path, query))
        if (service, path) not in world:
            raise mv.Refused("GET %s %s answered HTTP 404" % (service, path))
        return world[(service, path)]

    read.calls = calls
    return read


def world(**change):
    w = copy.deepcopy(GOOD)
    for key, value in change.items():
        w[key] = value
    return w


def refusal(w) -> str:
    with pytest.raises(mv.Refused) as exc:
        mv.isolation(reader(w))
    return str(exc.value)


# --------------------------------------------------------------------------- step 1


def test_an_isolated_network_passes_with_reads_only():
    read = reader(GOOD)
    note = mv.isolation(read)
    assert "no peering, NAT, EIP or route" in note
    assert all(len(c) == 3 for c in read.calls) and len(read.calls) == 9


def test_a_missing_vpc_is_refused_with_its_step():
    w = world()
    w[("vpc", "/v1/{project_id}/vpcs")] = {"vpcs": []}
    assert "no VPC named migr-vpc" in refusal(w)


def test_a_peering_of_the_vpc_is_refused():
    w = world()
    w[("vpc", "/v2.0/vpc/peerings")] = {"peerings": [{"request_vpc_info": {"vpc_id": "vpc-9"},
                                                      "accept_vpc_info": {"vpc_id": VID}}]}
    assert "1 peering(s)" in refusal(w)


def test_a_nat_gateway_is_refused():
    w = world()
    w[("nat", "/v2.0/nat_gateways")] = {"nat_gateways": [{"router_id": VID}]}
    assert "NAT gateway" in refusal(w)


def test_an_eip_into_the_subnet_is_refused():
    w = world()
    w[("vpc", "/v1/{project_id}/publicips")] = {"publicips": [{"private_ip_address": "192.168.10.7"}]}
    assert "1 EIP(s) point into the subnet" in refusal(w)


def test_a_route_beside_the_local_one_is_refused():
    w = world()
    w[("vpc", "/v1/{project_id}/routetables/rt-1")] = {"routetable": {"routes": [{"type": "local"},
                                                                                 {"type": "nat"}]}}
    assert "beside the local one (nat)" in refusal(w)


def test_a_rule_in_the_target_group_is_refused():
    w = world()
    w[("vpc", "/v1/{project_id}/security-groups")]["security_groups"][0]["security_group_rules"] = [
        {"direction": "egress", "ethertype": "IPv4"}]
    assert "migr-target-sg holds 1 rule(s)" in refusal(w)


def test_open_egress_on_the_helper_group_outside_a_run_is_refused():
    w = world()
    w[("vpc", "/v1/{project_id}/security-groups")]["security_groups"][1]["security_group_rules"].append(
        {"direction": "egress", "ethertype": "IPv4", "protocol": "tcp", "port_range_min": 443, "port_range_max": 443,
         "remote_ip_prefix": "0.0.0.0/0"})
    assert "egress beyond the standing rules: tcp 443 to 0.0.0.0/0" in refusal(w)


def test_an_ingress_rule_or_a_missing_standing_rule_on_the_helper_group_is_refused():
    w = world()
    rules = w[("vpc", "/v1/{project_id}/security-groups")]["security_groups"][1]["security_group_rules"]
    rules.append({"direction": "ingress", "ethertype": "IPv4", "remote_group_id": "sg-x"})
    assert "1 ingress rule(s)" in refusal(w)
    rules.pop()
    rules.pop(0)
    assert "lacks the standing egress rule(s)" in refusal(w)


def test_a_list_with_more_pages_is_refused_never_read_as_complete():
    w = world()
    w[("vpc", "/v1/{project_id}/publicips")] = {"publicips": [], "publicips_links": [{"rel": "next", "href": "x"}]}
    assert "more pages than one read" in refusal(w)


def test_the_service_read_uses_the_read_key_and_refuses_a_failed_call(monkeypatch):
    seen = []

    def request(sock, req):
        seen.append(req)
        return {"ok": True, "status": 403, "data": {}}

    monkeypatch.setattr(keys, "request", request)
    monkeypatch.setattr(keys, "call_socket", lambda: "/nowhere")
    with pytest.raises(mv.Refused, match="HTTP 403"):
        mv.service_read("tcp-00001", "tcp-q7m4")("vpc", "/v1/{project_id}/vpcs", {"vpc_id": "v"})
    assert seen[0]["role"] == "read" and seen[0]["method"] == "GET" and seen[0]["query"] == {"vpc_id": ["v"]}


# --------------------------------------------------------------------------- parameters, timing and refusal lines


def test_the_parameters_of_a_vm_take_a_bucket_token_and_refuse_bad_values():
    p = mv.vm_params("app-01", fixtures.BUCKET_TOKEN + "/jobs/app-01/", "veeam-enc", "s3.xlarge.2", deny=lambda v: None)
    assert p.bucket == fixtures.BUCKET_TOKEN and p.prefix == "jobs/app-01/" and p.boot is None
    for args, says in ((("App", "b-1/x", "s", "s3.large.2"), "--vm"),
                       (("app", "b-1", "s", "s3.large.2"), "object prefix"),
                       (("app", "b-1/../x", "s", "s3.large.2"), "object prefix"),
                       (("app", "<bucket:nope>/x", "s", "s3.large.2"), "bucket token"),
                       (("app", "b-1/x", "Pass word", "s3.large.2"), "never the password"),
                       (("app", "b-1/x", "s", "big"), "--flavor")):
        with pytest.raises(mv.Refused, match=says):
            mv.vm_params(*args, deny=lambda v: None)
    with pytest.raises(mv.Refused, match="line 3 of recipes/DENY.txt"):
        mv.vm_params("app", "b-1/x", "s", "p2s.large.2", deny=lambda v: 3)


def test_a_denied_flavor_is_refused_by_the_repository_deny_list():
    with pytest.raises(mv.Refused, match="cost guard"):
        mv.vm_params("app", "b-1/x", "s", "s3.8xlarge.2")


def test_each_step_writes_a_timing_line_or_one_refusal_line():
    ticks = iter([0.0, 3.2, 10.0, 75.0])
    out, err = [], []
    steps = mv.Steps(out=out.append, err=err.append, clock=lambda: next(ticks))
    assert steps.run(1, "isolation", lambda: "fine")
    assert not steps.run(2, "kit", lambda: (_ for _ in ()).throw(mv.Refused("no kit\nbucket")))
    assert out == ["step 1 isolation: ok in 3 s; fine"]
    assert err == ["refused: step 2 kit after 1 min 05 s: no kit bucket"]
    assert mv.duration(7300) == "2 h 01 min"


def test_the_plan_marks_what_waits_on_the_owner(capsys):
    assert lab.main(["migrate-veeam", "plan", "--vm", "app-01", "--backup", fixtures.BUCKET_TOKEN + "/jobs/a/",
                     "--password", "veeam-enc", "--flavor", "s3.xlarge.2"]) == 0
    out = capsys.readouterr().out
    assert "boot from the analysis of phase 1" in out
    # the owner decided D1 to D3 on 2026-11-30: every step but his console login runs in awb lab migrate-veeam run
    who = [line[24:34].strip() for line in out.splitlines()[1:15]]
    assert "waits D" not in out and who.count("built") == 13 and who.count("owner") == 1
    assert lab.main(["migrate-veeam", "plan", "--vm", "x", "--backup", "b-1/x", "--password", "s",
                     "--flavor", "s3.large.2"]) == 2
    assert capsys.readouterr().err.startswith("refused: --vm")
    assert "migrate-veeam" in "\n".join(lab.list_lines())
