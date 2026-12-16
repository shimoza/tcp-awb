"""Ask 2026-12-14-tcp-bqxi-16, the owner's word of 2026-12-16 ("5 да"): a lab run may move resources it made into an
enterprise project it made, or back into the default project 0, with POST eps
/v1.0/enterprise-projects/{id}/resources-migrate and the domain token. Another project, a resource the run did not
make or a malformed body is refused; nothing is recorded, the end deletes the resources as before. Every id here is
invented."""
from __future__ import annotations

import pytest

from awb.tcp import labdomain

EP = "%08x-aaaa-4aaa-8aaa-%012x" % (0x911, 0x911)
OTHER_EP = "%08x-bbbb-4bbb-8bbb-%012x" % (0x912, 0x912)
VPC = "%08x-cccc-4ccc-8ccc-%012x" % (0x913, 0x913)
SG = "%08x-dddd-4ddd-8ddd-%012x" % (0x914, 0x914)
FOREIGN = "%08x-eeee-4eee-8eee-%012x" % (0x915, 0x915)

RUN = {"created": [
    {"label": labdomain.EP_LABEL, "delete": {"path": "/v1.0/enterprise-projects/%s/action" % EP, "rid": EP}},
    {"tf_type": "opentelekomcloud_vpc_v1", "tf_id": VPC, "label": "terraform vpc vpcs"},
    {"label": "vpc security-groups", "delete": {"path": "/v3/p1/vpc/security-groups/%s" % SG}},
    {"label": "vpc vpcs", "state": "removed", "delete": {"path": "/v1/p1/vpcs/%s" % FOREIGN}},
]}


def _path(ep):
    return "/v1.0/enterprise-projects/%s/resources-migrate" % ep


def _body(*ids):
    return {"resources": [{"resource_id": i, "resource_type": "vpcs", "project_id": "p1", "region_id": "eu-de"}
                          for i in ids], "associated": True}


def _why(ep, body):
    return labdomain.refusal("ep_migrate", RUN, "tcp-q7m4", _path(ep), body, lambda r: None)


def test_the_call_is_a_domain_write_of_the_run():
    assert labdomain.kind("POST", "eps", _path(EP)) == "ep_migrate"
    assert labdomain.kind("GET", "eps", _path(EP)) is None


@pytest.mark.parametrize("ep", [EP, "0"], ids=["run-project", "default"])
def test_own_resources_move_into_a_project_of_the_run_or_back_to_the_default(ep):
    assert _why(ep, _body(VPC, SG)) is None
    assert labdomain.entries("ep_migrate", _path(ep), None, _body(VPC), "eu-de") == []


def test_a_project_the_run_did_not_make_is_refused():
    assert "not an enterprise project this run made" in _why(OTHER_EP, _body(VPC))


@pytest.mark.parametrize("rid", [FOREIGN, "%08x-ffff-4fff-8fff-%012x" % (0x916, 0x916)], ids=["removed", "unknown"])
def test_a_resource_the_run_did_not_make_or_removed_is_refused(rid):
    assert "is not a resource this run made" in _why(EP, _body(VPC, rid))


@pytest.mark.parametrize("body", [{}, {"resources": []}, {"resources": [{"resource_type": "vpcs"}]},
                                  {"resources": [{"resource_id": "../x"}]},
                                  {"resources": [{"resource_id": VPC}] * (labdomain.MAX_MIGRATE + 1)}],
                         ids=["no-resources", "empty", "no-id", "bad-id", "too-many"])
def test_a_malformed_body_is_refused(body):
    assert "resources is a list" in _why(EP, body)
