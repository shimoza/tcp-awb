"""Class B of the key-service sweep of 2026-12-02: every create of a lab run is recorded and ended.

CASES is the table of the create calls a recipe or a session sends (the services of rules/services.tsv a lab run
uses), each with the answer the platform documents, the id field and the delete the run end sends. docs/lab-creates.md
is the same table for a reader; a test holds the two equal. The asks behind it: 2026-11-30-tcp-xjg4-3 (a CCE cluster,
its node and the Kubernetes objects sent with X-Cluster-ID were "not recorded"), the route added to a table that is
there (next to 2026-11-28-tcp-j5sy-3) and the earlier single fixes (LTS, alarm_id, topic_urn).

The API is a stand-in function in place of labadmin._http, so no socket is used. Every id here is invented.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import P_DE, fake, lab_call, run_op, session, svc  # noqa: F401

DOC = Path(__file__).resolve().parents[1] / "docs" / "lab-creates.md"


def _u(n: int) -> str:
    return "%08x-0000-4000-8000-%012x" % (n, n)


U1, U2, U3 = _u(0x1a), _u(0x2b), _u(0x3c)
JOB = "ff8080818%023x" % 0x4d
URN = "urn:smn:eu-de:%s:lr-topic" % ("c" * 32)
SUB = URN + ":" + "d" * 32
ALARM = "al" + "1" * 20
P = "/v1/%s" % P_DE
FLAGS = {k: "true" for k in ("delete_evs", "delete_eni", "delete_net", "delete_obs", "delete_sfs", "delete_efs")}

# (service of services.tsv, method, service, path, answer, status, id field, label, the delete, end order note)
CASES = [
    ("ECS", "POST", "ecs", P + "/cloudservers", {"job_id": JOB, "serverIds": [U1]}, 200, "serverIds",
     "ecs cloudservers", ("POST", P + "/cloudservers/delete"), "with its disks and its elastic IP"),
    ("ECS", "POST", "ecs", "/v2.1/%s/servers" % P_DE, {"server": {"id": U1}}, 202, "server.id",
     "ecs servers", ("DELETE", "/v2.1/%s/servers/%s" % (P_DE, U1)), "newest first"),
    ("EVS", "POST", "evs", "/v2/%s/volumes" % P_DE, {"volume": {"id": U1, "name": "lr-vol"}}, 202, "volume.id",
     "evs volumes", ("DELETE", "/v2/%s/volumes/%s" % (P_DE, U1)), "after the server that holds it"),
    ("IMS", "POST", "ims", "/v2/images", {"id": U1, "name": "lr-image"}, 201, "id",
     "ims images", ("DELETE", "/v2/images/%s" % U1), "newest first"),
    ("VPC", "POST", "vpc", P + "/vpcs", {"vpc": {"id": U1, "name": "lr-vpc"}}, 200, "vpc.id",
     "vpc vpcs", ("DELETE", P + "/vpcs/" + U1), "last, after everything in it"),
    ("VPC subnet", "POST", "vpc", P + "/subnets", {"subnet": {"id": U2, "name": "lr-net", "vpc_id": U1}}, 200,
     "subnet.id, subnet.vpc_id", "vpc subnets", ("DELETE", P + "/vpcs/%s/subnets/%s" % (U1, U2)),
     "before its VPC"),
    ("VPC route table", "POST", "vpc", P + "/routetables", {"routetable": {"id": U1, "name": "lr-rt"}}, 200,
     "routetable.id", "vpc routetables", ("DELETE", P + "/routetables/" + U1),
     "its subnets are disassociated first"),
    ("VPC peering", "POST", "vpc", "/v2.0/vpc/peerings", {"peering": {"id": U1, "name": "lr-peer"}}, 201,
     "peering.id", "vpc peerings", ("DELETE", "/v2.0/vpc/peerings/" + U1), "before its VPCs"),
    ("NAT gateway", "POST", "nat", "/v2/%s/nat_gateways" % P_DE, {"nat_gateway": {"id": U1, "name": "lr-nat"}}, 201,
     "nat_gateway.id", "nat nat_gateways", ("DELETE", "/v2/%s/nat_gateways/%s" % (P_DE, U1)), "after its rules"),
    ("NAT gateway rule", "POST", "nat", "/v2/%s/snat_rules" % P_DE, {"snat_rule": {"id": U2}}, 201,
     "snat_rule.id", "nat snat_rules", ("DELETE", "/v2/%s/snat_rules/%s" % (P_DE, U2)), "before its gateway"),
    ("EIP", "POST", "vpc", P + "/publicips", {"publicip": {"id": U1}}, 200, "publicip.id",
     "vpc publicips", ("DELETE", P + "/publicips/" + U1), "after what it is bound to"),
    ("Security group", "POST", "vpc", P + "/security-groups", {"security_group": {"id": U1, "name": "lr-sg"}}, 200,
     "security_group.id", "vpc security-groups", ("DELETE", P + "/security-groups/" + U1), "after its servers"),
    ("ELB", "POST", "elb", "/v3/%s/elb/loadbalancers" % P_DE, {"loadbalancer": {"id": U1, "name": "lr-elb"},
                                                                 "request_id": "r" * 32}, 201, "loadbalancer.id",
     "elb loadbalancers", ("DELETE", "/v3/%s/elb/loadbalancers/%s" % (P_DE, U1)), "after listeners and pools"),
    ("ELB listener", "POST", "elb", "/v3/%s/elb/listeners" % P_DE, {"listener": {"id": U2}, "request_id": "r" * 32},
     201, "listener.id", "elb listeners", ("DELETE", "/v3/%s/elb/listeners/%s" % (P_DE, U2)), "before its ELB"),
    ("ELB member", "POST", "elb", "/v3/%s/elb/pools/%s/members" % (P_DE, U2), {"member": {"id": U3}}, 201,
     "member.id", "elb members", ("DELETE", "/v3/%s/elb/pools/%s/members/%s" % (P_DE, U2, U3)), "before its pool"),
    ("WAF domain", "POST", "waf", P + "/waf/instance", {"id": "a" * 32, "hostname": "lr.example"}, 200, "id",
     "waf instance", ("DELETE", P + "/waf/instance/" + "a" * 32), "newest first"),
    ("WAF dedicated instance", "POST", "waf", P + "/premium-waf/instance",
     {"instances": [{"id": "b" * 32, "name": "lr-waf"}]}, 200, "instances[].id",
     "waf instance", ("DELETE", P + "/premium-waf/instance/" + "b" * 32), "after its domains"),
    ("WAF dedicated domain", "POST", "waf", P + "/premium-waf/host", {"id": "a" * 32}, 200, "id",
     "waf host", ("DELETE", P + "/premium-waf/host/" + "a" * 32), "before its instance"),
    ("CCE cluster", "POST", "cce", "/api/v3/projects/%s/clusters" % P_DE,
     {"kind": "Cluster", "metadata": {"uid": U1, "name": "lr-cce"}, "spec": {}, "status": {"jobID": U3}}, 201,
     "metadata.uid", "cce clusters", ("DELETE", "/api/v3/projects/%s/clusters/%s" % (P_DE, U1)),
     "after its nodes and objects; delete_evs, delete_eni, delete_net, delete_obs, delete_sfs, delete_efs = true"),
    ("CCE node", "POST", "cce", "/api/v3/projects/%s/clusters/%s/nodes" % (P_DE, U1),
     {"kind": "Node", "metadata": {"uid": U2, "name": "lr-node"}, "spec": {}, "status": {"jobID": U3}}, 201,
     "metadata.uid", "cce nodes", ("DELETE", "/api/v3/projects/%s/clusters/%s/nodes/%s" % (P_DE, U1, U2)),
     "before its cluster"),
    ("CCE node pool", "POST", "cce", "/api/v3/projects/%s/clusters/%s/nodepools" % (P_DE, U1),
     {"kind": "NodePool", "metadata": {"uid": U2, "name": "lr-pool"}, "spec": {}, "status": {}}, 201,
     "metadata.uid", "cce nodepools",
     ("DELETE", "/api/v3/projects/%s/clusters/%s/nodepools/%s" % (P_DE, U1, U2)), "before its cluster"),
    ("RDS", "POST", "rds", "/v3/%s/instances" % P_DE, {"instance": {"id": "c" * 32 + "in04", "name": "lr-rds"},
                                                         "job_id": JOB}, 202, "instance.id",
     "rds instances", ("DELETE", "/v3/%s/instances/%s" % (P_DE, "c" * 32 + "in04")), "before its subnet"),
    ("LTS group", "POST", "lts", "/v2/%s/groups" % P_DE, {"log_group_id": U1}, 201, "log_group_id",
     "lts groups", ("DELETE", "/v2/%s/groups/%s" % (P_DE, U1)), "after its streams"),
    ("LTS stream", "POST", "lts", "/v2/%s/groups/%s/streams" % (P_DE, U1), {"log_stream_id": U2}, 201,
     "log_stream_id", "lts streams", ("DELETE", "/v2/%s/groups/%s/streams/%s" % (P_DE, U1, U2)),
     "before its group"),
    ("SMN topic", "POST", "smn", "/v2/%s/notifications/topics" % P_DE, {"request_id": "r" * 32, "topic_urn": URN},
     201, "topic_urn", "smn topics", ("DELETE", "/v2/%s/notifications/topics/%s" % (P_DE, URN)),
     "after its subscriptions"),
    ("SMN subscription", "POST", "smn", "/v2/%s/notifications/topics/%s/subscriptions" % (P_DE, URN),
     {"request_id": "r" * 32, "subscription_urn": SUB}, 201, "subscription_urn", "smn subscriptions",
     ("DELETE", "/v2/%s/notifications/subscriptions/%s" % (P_DE, SUB)), "before its topic"),
    ("CES alarm (v2)", "POST", "ces", "/v2/%s/alarms" % P_DE, {"alarm_id": ALARM}, 201, "alarm_id",
     "ces alarms", ("POST", "/v2/%s/alarms/batch-delete" % P_DE), "newest first; read back from the alarm list"),
    ("CES alarm (V1.0)", "POST", "ces", "/V1.0/%s/alarms" % P_DE, {"alarm_id": ALARM}, 201, "alarm_id",
     "ces alarms", ("DELETE", "/V1.0/%s/alarms/%s" % (P_DE, ALARM)), "newest first"),
    ("DNS zone", "POST", "dns", "/v2/zones", {"id": "e" * 32, "name": "lr.example."}, 202, "id",
     "dns zones", ("DELETE", "/v2/zones/" + "e" * 32), "after its record sets"),
    ("DNS record set", "POST", "dns", "/v2/zones/%s/recordsets" % U1, {"id": "f" * 32, "name": "a.lr.example."}, 202,
     "id", "dns recordsets", ("DELETE", "/v2/zones/%s/recordsets/%s" % (U1, "f" * 32)), "before its zone"),
    ("DCS (v2)", "POST", "dcs", "/v2/%s/instances" % P_DE,
     {"instances": [{"instance_id": U1, "instance_name": "lr-dcs"}]}, 200, "instances[].instance_id",
     "dcs instances", ("DELETE", "/v2/%s/instances/%s" % (P_DE, U1)), "before its subnet"),
    ("KMS key", "POST", "kms", "/v1.0/%s/kms/create-key" % P_DE, {"key_info": {"key_id": U1, "domain_id": "d" * 32}},
     200, "key_info.key_id", "kms keys", ("POST", "/v1.0/%s/kms/schedule-key-deletion" % P_DE),
     "pending deletion of 7 days, which counts as gone; read back by describe-key"),
    ("MRS cluster", "POST", "mrs", "/v2/%s/clusters" % P_DE, {"cluster_id": U1}, 200, "cluster_id",
     "mrs clusters", ("DELETE", "/v1.1/%s/clusters/%s" % (P_DE, U1)), "after its jobs"),
    ("MRS cluster (v1.1)", "POST", "mrs", "/v1.1/%s/run-job-flow" % P_DE, {"cluster_id": U1}, 200, "cluster_id",
     "mrs clusters", ("DELETE", "/v1.1/%s/clusters/%s" % (P_DE, U1)), "after its jobs"),
    ("DDS", "POST", "dds", "/v3/%s/instances" % P_DE, {"id": U1, "name": "lr-dds", "job_id": JOB}, 202, "id",
     "dds instances", ("DELETE", "/v3/%s/instances/%s" % (P_DE, U1)), "before its subnet"),
    ("DLI queue", "POST", "dli", "/v1.0/%s/queues" % P_DE, {"is_success": True, "message": "",
                                                             "queue_name": "lr_queue"}, 200, "queue_name",
     "dli queues", ("DELETE", "/v1.0/%s/queues/lr_queue" % P_DE), "newest first"),
    ("DCS (v1.0)", "POST", "dcs", "/v1.0/%s/instances" % P_DE, {"instance_id": U1,
                                                                 "instances": [{"instance_id": U1}]}, 200,
     "instance_id", "dcs instances", ("DELETE", "/v1.0/%s/instances/%s" % (P_DE, U1)), "before its subnet"),
]

# creates that answer a job and no id: recorded with the job, the end reads it for the id
JOBS = [
    ("ECS (job answer alone)", "ecs", P + "/cloudservers", "ecs cloudservers", "entities.sub_jobs[].entities.server_id",
     {"entities": {"sub_jobs": [{"entities": {"server_id": U1}}]}}, ("POST", P + "/cloudservers/delete")),
    ("EVS", "evs", "/v2/%s/cloudvolumes" % P_DE, "evs cloudvolumes", "entities.volume_id",
     {"entities": {"volume_id": U1}}, ("DELETE", "/v2/%s/cloudvolumes/%s" % (P_DE, U1))),
    ("IMS (image from a server or a file)", "ims", "/v2/cloudimages/action", "ims images", "entities.image_id",
     {"entities": {"image_id": U1}}, ("DELETE", "/v2/images/" + U1)),
]


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_every_create_of_the_table_is_recorded_with_its_delete(case):
    _name, method, service, path, answer, status, _field, label, (dmethod, dpath), _order = case
    made = labadmin.creates(method, service, path, {}, status, answer, "eu-de")
    assert [(m["label"], m.get("state", "live"), m["delete"]["method"], m["delete"]["path"]) for m in made] == [
        (label, "live", dmethod, dpath)], made
    assert made[0]["delete"]["service"] == service and made[0]["delete"]["region"] == "eu-de"


@pytest.mark.parametrize("case", JOBS, ids=[c[0] for c in JOBS])
def test_a_create_that_answers_a_job_alone_is_recorded_with_its_job(case):
    _name, service, path, label, _field, job_answer, (dmethod, dpath) = case
    made = labadmin.creates("POST", service, path, {}, 200, {"job_id": JOB}, "eu-de")
    assert [(m["label"], m["state"], m["job"]["service"], m["job"]["id"]) for m in made] == [
        (label, "unrecorded", service, JOB)], made
    ids = labadmin.job_ids(service, job_answer)
    assert ids == [U1]
    d = labadmin.job_deletes(service, P_DE, U1, False)
    assert (d["method"], d["path"]) == (dmethod, dpath)


def test_the_special_deletes_carry_what_the_platform_needs():
    cluster = labadmin.creates("POST", "cce", "/api/v3/projects/%s/clusters" % P_DE, {}, 201,
                               {"metadata": {"uid": U1, "name": "lr-cce"}, "spec": {}, "status": {}}, "eu-de")[0]
    assert cluster["delete"]["query"] == FLAGS and cluster["name"] == "lr-cce"
    alarm = labadmin.creates("POST", "ces", "/v2/%s/alarms" % P_DE, {}, 201, {"alarm_id": ALARM}, "eu-de")[0]
    assert alarm["delete"]["body"] == {"alarm_ids": [ALARM]}
    assert alarm["delete"]["read"] == {"path": "/v2/%s/alarms" % P_DE, "query": {"alarm_id": ALARM}}
    obj = labadmin.creates("POST", "cce", "/apis/apps/v1/namespaces/default/deployments", {}, 201,
                           {"kind": "Deployment", "metadata": {"name": "lr-web", "uid": U3}, "spec": {}, "status": {}},
                           "eu-de", headers={"X-Cluster-ID": U1})[0]
    assert obj["label"] == "cce deployments" and obj["name"] == "lr-web"
    assert obj["delete"]["path"] == "/apis/apps/v1/namespaces/default/deployments/lr-web"
    assert obj["delete"]["headers"] == {"X-Cluster-ID": U1}
    route = labadmin.creates("PUT", "vpc", P + "/routetables/" + U1, {}, 200, {"routetable": {"id": U1}}, "eu-de",
                             body={"routetable": {"routes": {"add": [{"type": "nat", "destination": "0.0.0.0/0",
                                                                      "nexthop": U2}]}}})[0]
    assert route["label"] == "vpc routes" and route["delete"]["method"] == "PUT"
    assert route["delete"]["body"] == {"routetable": {"routes": {"del": [{"destination": "0.0.0.0/0"}]}}}
    # a customer tenant keeps its rule: a PUT outside OBS makes no record there
    assert labadmin.creates("PUT", "vpc", P + "/routetables/" + U1, {}, 200, {}, "eu-de", customer=True,
                            body={"routetable": {"routes": {"add": [{"destination": "0.0.0.0/0"}]}}}) == []


@pytest.mark.parametrize("answer, status, path", [
    ({"something_else": U1}, 201, P + "/widgets"),              # a 201 without a known id key
    ({"job_id": JOB}, 200, "/v3/%s/gadgets" % P_DE),            # a job of a collection no rule reads
    ({"order_id": "CS" + "1" * 16}, 200, P + "/widgets"),       # an order
    ({"metadata": {"labels": {}}, "spec": {}}, 201, "/api/v3/projects/%s/clusters" % P_DE),   # no uid
])
def test_a_create_whose_id_is_not_found_is_a_loud_not_recorded(answer, status, path):
    made = labadmin.creates("POST", "rds", path, {}, status, answer, "eu-de")
    assert [m["state"] for m in made] == ["unrecorded"], made
    assert made[0]["name"] == path


def test_an_id_key_or_a_list_of_another_service_is_no_record():
    """A record makes the end delete: a list answer of a POST that is a query, or an instance_id in the answer of
    another service, must not become one."""
    listed = {"instances": [{"id": U1, "name": "not-ours"}]}
    assert labadmin.creates("POST", "rds", "/v3/%s/instances/filter" % P_DE, {}, 200, listed, "eu-de") == []
    assert labadmin.creates("POST", "ecs", P + "/widgets", {}, 200, {"instance_id": U1}, "eu-de") == []
    assert labadmin.creates("POST", "ecs", P + "/widgets", {}, 200, {"alarm_id": ALARM}, "eu-de") == []
    # a 201 of that shape is still named
    assert [m["state"] for m in labadmin.creates("POST", "rds", "/v3/%s/gadgets" % P_DE, {}, 201, listed,
                                                 "eu-de")] == ["unrecorded"]


@pytest.mark.parametrize("path, answer", [
    (P + "/cloudservers/%s/attachvolume" % U1, {"job_id": JOB}),         # a job below one resource
    (P + "/cloudservers/action", {"job_id": JOB}),                       # an action
    ("/v2/%s/alarms/batch-delete" % P_DE, {"alarm_ids": [ALARM]}),       # the delete of an alarm
    ("/v2.1/%s/servers/%s/action" % (P_DE, U1), {"output": "boot"}),     # the console output
])
def test_an_action_on_a_resource_that_is_there_makes_no_record(path, answer):
    assert labadmin.creates("POST", "ecs", path, {}, 200, answer, "eu-de") == []


def _row(name, method, service, path, field, delete, order):
    shown = path.replace(P_DE, "{project_id}")
    dshown = delete[1].replace(P_DE, "{project_id}")
    for value, word in ((U1, "{id}"), (U2, "{id}"), (U3, "{id}"), (URN, "{topic_urn}"), (SUB, "{subscription_urn}"),
                        (ALARM, "{alarm_id}"), ("a" * 32, "{id}"), ("b" * 32, "{id}"), ("c" * 32 + "in04", "{id}"),
                        ("e" * 32, "{id}"), ("f" * 32, "{id}")):
        shown, dshown = shown.replace(value, word), dshown.replace(value, word)
    return "| %s | `%s %s %s` | `%s` | yes | `%s %s`; %s |" % (name, method, service, shown, field, delete[0], dshown,
                                                               order)


OTHER_ROWS = [
    "| OBS bucket | `PUT obs /{bucket}` (the path answered 404 before) | the bucket name | yes | "
    "`DELETE /{bucket}`; after its objects and its open multipart uploads |",
    "| OBS object | `PUT obs /{bucket}/{key}` (the path answered 404 before) | the object key | yes | "
    "`DELETE /{bucket}/{key}`; before its bucket |",
    "| CCE Kubernetes object | `POST cce /api/v1/namespaces/{ns}/{kind}` or `/apis/{group}/{version}/namespaces/{ns}/"
    "{kind}` with the header `X-Cluster-ID` | `metadata.name` | yes | `DELETE {create path}/{name}` with the same "
    "header; before the nodes and the cluster |",
    "| VPC route in a table that is there | `PUT vpc /v1/{project_id}/routetables/{id}` with `routes.add` | the "
    "destinations | yes (not on a customer tenant) | `PUT` of the same path with `routes.del`; read back from the "
    "table |",
]
"""The rows of the creates that are no plain POST with an id in its answer; each is held by a test of this file."""


def table_rows() -> list[str]:
    rows = [_row(c[0], c[1], c[2], c[3], c[6], c[8], c[9]) for c in CASES]
    rows += [_row(c[0], "POST", c[1], c[2], "job_id, then %s of the job" % c[4], c[6], "read from the job at the end")
             for c in JOBS]
    return rows + OTHER_ROWS


def test_an_obs_bucket_and_its_object_are_recorded_by_their_put():
    bucket = labadmin.creates("PUT", "obs", "/tcp-ab2c-lr", {}, 200, None, "eu-de", absent=True)
    obj = labadmin.creates("PUT", "obs", "/tcp-ab2c-lr/a/b.txt", {}, 200, None, "eu-de", absent=True)
    assert [(m["label"], m["delete"]["method"], m["delete"]["path"]) for m in bucket + obj] == [
        ("obs bucket", "DELETE", "/tcp-ab2c-lr"), ("obs object", "DELETE", "/tcp-ab2c-lr/a/b.txt")]
    assert labadmin.creates("PUT", "obs", "/tcp-ab2c-lr", {}, 200, None, "eu-de", absent=False) == []


def test_every_service_the_task_names_has_a_row():
    """The services a lab run uses, from rules/services.tsv by their short names."""
    names = " ".join(row.split("|")[1] for row in table_rows())
    for service in ("ECS", "EVS", "IMS", "VPC", "subnet", "route table", "peering", "NAT", "EIP", "ELB", "WAF",
                    "CCE", "RDS", "OBS", "LTS", "SMN", "CES", "DNS", "DCS"):
        assert service in names, service


def test_the_table_in_docs_is_this_table():
    text = DOC.read_text(encoding="utf-8")
    missing = [row for row in table_rows() if row not in text]
    assert not missing, "docs/lab-creates.md lacks:\n" + "\n".join(missing)


# --------------------------------------------------------------------------- the run end, against a stand-in API


class Api:
    """What the platform answers: `answers` the body of a POST by its last path segment (status, data), `reads` the
    body of a GET by its path, `slow` paths that still answer one read after their delete."""

    def __init__(self):
        self.live: set[str] = set()
        self.answers: dict[str, tuple[int, dict]] = {}
        self.reads: dict[str, dict] = {}
        self.sent: list[tuple[str, str, dict, dict, object]] = []

    def __call__(self, method, url, headers, data, timeout=0):
        path, _, query = url.partition("//")[2].partition("/")[2].partition("?")
        path = "/" + path
        if path == "/v3/auth/tokens":
            body = {"token": {"expires_at": "2099-01-01T00:00:00.000000Z",
                              "project": {"id": P_DE, "name": "eu-de", "domain": {"id": "d" * 32}},
                              "domain": {"id": "d" * 32}}}
            return 201, {"X-Subject-Token": "MII" + "t" * 90}, json.dumps(body).encode()
        body = json.loads(data) if data else None
        self.sent.append((method, path, {k: v for k, v in headers.items() if k.lower() == "x-cluster-id"},
                          dict(p.split("=", 1) for p in query.split("&") if "=" in p), body))
        if method == "POST":
            if path.endswith("/batch-delete"):
                for aid in body["alarm_ids"]:
                    self.live.discard("%s/%s" % (path.rsplit("/", 1)[0], aid))
                return 200, {}, json.dumps(body).encode()
            if path.endswith("/cloudservers/delete"):
                for s in body["servers"]:
                    self.live.discard("%s/%s" % (path.rsplit("/", 1)[0], s["id"]))
                return 200, {}, b'{"job_id": "x"}'
            if path.endswith("/action") and "routetables" in path:
                self.reads[path[:-len("/action")]]["routetable"]["subnets"] = []
                return 200, {}, b"{}"
            if "/tags" in path or path.endswith("/action"):
                return 204, {}, b""                 # the project tag the key service sets after a create
            status, answer = self.answers[path.rsplit("/", 1)[-1]]
            return status, {}, json.dumps(answer).encode()
        if method == "GET":
            if path in self.reads:
                return 200, {}, json.dumps(self.reads[path]).encode()
            if path.endswith("/alarms"):
                want = dict(p.split("=", 1) for p in query.split("&") if "=" in p).get("alarm_id")
                return 200, {}, json.dumps({"alarms": [{"alarm_id": want}] if "%s/%s" % (path, want) in self.live
                                            else [], "count": 0}).encode()
            return (200, {}, b"{}") if path in self.live else (404, {}, b'{"error_msg": "not found"}')
        if method == "PUT":
            table = self.reads.get(path)
            dels = {r["destination"] for r in body["routetable"]["routes"].get("del", [])}
            if table is not None:
                table["routetable"]["routes"] = [r for r in table["routetable"]["routes"]
                                                 if r["destination"] not in dels] + body["routetable"]["routes"].get(
                                                     "add", [])
            return 200, {}, json.dumps(table or {}).encode()
        if method == "DELETE":
            if path in self.reads and self.reads[path].get("routetable", {}).get("subnets"):
                return 409, {}, b'{"code": "VPC.0000"}'
            if path not in self.live and path not in self.reads:
                return 404, {}, b"{}"
            self.live.discard(path)
            self.reads.pop(path, None)
            return 204, {}, b""
        return 405, {}, b"{}"


@pytest.fixture
def api(monkeypatch):
    a = Api()
    monkeypatch.setattr(labadmin, "_http", a)
    return a


def test_xjg4_a_cluster_its_node_and_its_objects_are_recorded_and_ended_objects_first(session, api):
    """Ask 2026-11-30-tcp-xjg4-3: the three creates were "not recorded" and a normal run would have left a billed
    cluster behind."""
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    base = "/api/v3/projects/%s/clusters" % P_DE
    api.answers["clusters"] = (201, {"kind": "Cluster", "metadata": {"uid": U1, "name": "lr-cce"}, "spec": {},
                                     "status": {"jobID": U3}})
    api.answers["nodes"] = (201, {"kind": "Node", "metadata": {"uid": U2, "name": "lr-node"}, "spec": {},
                                  "status": {"jobID": U3}})
    api.answers["deployments"] = (201, {"kind": "Deployment", "metadata": {"name": "lr-web", "uid": U3}, "spec": {},
                                        "status": {}})
    made = [lab_call(svc, uid, "POST", "cce", "/api/v3/projects/{project_id}/clusters", run, body={"kind": "Cluster"}),
            lab_call(svc, uid, "POST", "cce", "/api/v3/projects/{project_id}/clusters/%s/nodes" % U1, run,
                     body={"kind": "Node"}),
            lab_call(svc, uid, "POST", "cce", "/apis/apps/v1/namespaces/default/deployments", run,
                     body={"kind": "Deployment"}, headers={"X-Cluster-ID": U1})]
    assert [m["created"] for m in made] == [["cce clusters"], ["cce nodes"], ["cce deployments"]], made
    obj = "/apis/apps/v1/namespaces/default/deployments/lr-web"
    api.live |= {"%s/%s" % (base, U1), "%s/%s/nodes/%s" % (base, U1, U2), obj}
    api.sent.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and len(ended["removed"]) == 3, ended
    deletes = [(p, h, q) for m, p, h, q, _b in api.sent if m == "DELETE"]
    assert deletes == [(obj, {"X-Cluster-ID": U1}, {}), ("%s/%s/nodes/%s" % (base, U1, U2), {}, {}),
                       ("%s/%s" % (base, U1), {}, FLAGS)], deletes
    assert api.live == set()


def test_xjg4_the_delete_of_a_cluster_by_the_session_takes_its_objects_off_the_record(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    base = "/api/v3/projects/%s/clusters" % P_DE
    api.answers["clusters"] = (201, {"metadata": {"uid": U1, "name": "lr-cce"}, "spec": {}, "status": {}})
    api.answers["services"] = (201, {"kind": "Service", "metadata": {"name": "lr-svc", "uid": U3}, "spec": {},
                                     "status": {}})
    lab_call(svc, uid, "POST", "cce", "/api/v3/projects/{project_id}/clusters", run, body={})
    lab_call(svc, uid, "POST", "cce", "/api/v1/namespaces/default/services", run, body={},
             headers={"X-Cluster-ID": U1})
    # the same object path in another cluster is another object
    lab_call(svc, uid, "DELETE", "cce", "/api/v1/namespaces/default/services/lr-svc", run,
             headers={"X-Cluster-ID": U2})
    left = [c["label"] for r in run_op(svc, uid, "status")["runs"] for c in r["left"]]
    assert left == ["cce clusters", "cce services"], left
    api.live.add("%s/%s" % (base, U1))
    assert lab_call(svc, uid, "DELETE", "cce", "/api/v3/projects/{project_id}/clusters/" + U1, run)["status"] == 204
    assert [c for r in run_op(svc, uid, "status")["runs"] for c in r["left"]] == []


def test_a_job_answer_is_read_at_the_end_and_its_volume_deleted(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["cloudvolumes"] = (200, {"job_id": JOB})
    made = lab_call(svc, uid, "POST", "evs", "/v2/{project_id}/cloudvolumes", run, body={"volume": {"size": 10}})
    assert made["created"] == ["evs cloudvolumes"]
    assert [c["state"] for r in run_op(svc, uid, "status")["runs"] for c in r["left"]] == ["unrecorded"]
    volume = "/v2/%s/cloudvolumes/%s" % (P_DE, U1)
    api.reads["/v1/%s/jobs/%s" % (P_DE, JOB)] = {"status": "SUCCESS", "entities": {"volume_id": U1}}
    api.live.add(volume)
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and ended["removed"] == [{"label": "evs cloudvolumes", "name": U1}]
    assert volume not in api.live


def test_a_job_that_names_nothing_stays_a_loud_not_recorded(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["cloudvolumes"] = (200, {"job_id": JOB})
    lab_call(svc, uid, "POST", "evs", "/v2/{project_id}/cloudvolumes", run, body={})
    api.reads["/v1/%s/jobs/%s" % (P_DE, JOB)] = {"status": "FAIL", "entities": {}}
    ended = run_op(svc, uid, "end")
    assert [(c["label"], c["error"]) for c in ended["failed"]] == [("evs cloudvolumes", "not recorded")], ended


def test_a_job_create_sent_with_keep_or_on_a_customer_tenant_is_never_deleted_by_the_end(session, api, monkeypatch):
    """tcp-bytg runs a live migration in a customer tenant: a volume or an image its run made through a job was
    never deleted by the end and it stays so; the leftover is named, not silent."""
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["cloudvolumes"] = (200, {"job_id": JOB})
    monkeypatch.setattr(labadmin, "_keep_check", lambda *a, **k: None)
    lab_call(svc, uid, "POST", "evs", "/v2/{project_id}/cloudvolumes", run, body={}, keep="the data of the test")
    volume = "/v2/%s/cloudvolumes/%s" % (P_DE, U1)
    api.reads["/v1/%s/jobs/%s" % (P_DE, JOB)] = {"status": "SUCCESS", "entities": {"volume_id": U1}}
    api.live.add(volume)
    ended = run_op(svc, uid, "end")
    assert [(c["label"], c["error"]) for c in ended["failed"]] == [("evs cloudvolumes", "not recorded")], ended
    assert volume in api.live and not [m for m, *_ in api.sent if m == "DELETE"]
    entry = labadmin._job_entry("ims", "/v2/cloudimages/action", JOB, "eu-de", True)
    held = {"id": run, "created": [dict(entry, n=1)]}
    labadmin._resolve_jobs(svc, held, "test-10491", {})
    assert [c["state"] for c in held["created"]] == ["unrecorded"]


def test_a_route_added_to_a_table_that_is_there_is_taken_out_at_the_end(session, api):
    """The gap next to ask 2026-11-28-tcp-j5sy-3: a default route to a NAT gateway put into the table of a VPC the
    run did not make stayed after the run."""
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    table = "/v1/%s/routetables/%s" % (P_DE, U1)
    api.reads[table] = {"routetable": {"id": U1, "routes": [{"destination": "10.0.0.0/8", "type": "peering"}],
                                       "subnets": []}}
    put = lab_call(svc, uid, "PUT", "vpc", "/v1/{project_id}/routetables/" + U1, run,
                   body={"routetable": {"routes": {"add": [{"type": "nat", "destination": "0.0.0.0/0",
                                                            "nexthop": U2}]}}})
    assert put["created"] == ["vpc routes"], put
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and len(ended["removed"]) == 1, ended
    assert api.reads[table]["routetable"]["routes"] == [{"destination": "10.0.0.0/8", "type": "peering"}]


def test_a_route_the_session_took_out_itself_ends_clean_without_a_second_put(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    table = "/v1/%s/routetables/%s" % (P_DE, U1)
    api.reads[table] = {"routetable": {"id": U1, "routes": [], "subnets": []}}
    lab_call(svc, uid, "PUT", "vpc", "/v1/{project_id}/routetables/" + U1, run,
             body={"routetable": {"routes": {"add": [{"type": "nat", "destination": "0.0.0.0/0", "nexthop": U2}]}}})
    lab_call(svc, uid, "PUT", "vpc", "/v1/{project_id}/routetables/" + U1, run,
             body={"routetable": {"routes": {"del": [{"destination": "0.0.0.0/0"}]}}})
    api.sent.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [], ended
    assert [m for m, *_ in api.sent if m == "PUT"] == []


def test_a_route_table_of_the_run_gives_its_subnets_back_before_its_delete(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["routetables"] = (200, {"routetable": {"id": U1, "name": "lr-rt"}})
    lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/routetables", run, body={"routetable": {"name": "lr-rt"}})
    table = "/v1/%s/routetables/%s" % (P_DE, U1)
    api.reads[table] = {"routetable": {"id": U1, "routes": [], "subnets": [{"id": U2}]}}
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and len(ended["removed"]) == 1, ended
    assert ("POST", table + "/action", {}, {}, {"routetable": {"subnets": {"disassociate": [U2]}}}) in api.sent


def test_a_v2_alarm_is_deleted_by_the_batch_call_and_read_back_from_the_list(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["alarms"] = (201, {"alarm_id": ALARM})
    api.answers["topics"] = (201, {"request_id": "r" * 32, "topic_urn": URN})
    lab_call(svc, uid, "POST", "ces", "/v2/{project_id}/alarms", run, body={"name": "lr-alarm"})
    lab_call(svc, uid, "POST", "smn", "/v2/{project_id}/notifications/topics", run, body={"name": "lr-topic"})
    api.live |= {"/v2/%s/alarms/%s" % (P_DE, ALARM), "/v2/%s/notifications/topics/%s" % (P_DE, URN)}
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and len(ended["removed"]) == 2, ended
    assert api.live == set()


def test_bytg_a_server_create_with_server_ids_is_recorded_as_before_on_a_customer_tenant():
    """tcp-bytg runs a live migration: its create answers serverIds and its record keeps the form it had."""
    made = labadmin.creates("POST", "ecs", P + "/cloudservers", {}, 200, {"job_id": JOB, "serverIds": [U1]}, "eu-de",
                            customer=True)
    assert made == [{"label": "ecs cloudservers", "name": U1,
                     "delete": {"method": "POST", "service": "ecs", "path": P + "/cloudservers/delete",
                                "body": {"servers": [{"id": U1}], "delete_publicip": False, "delete_volume": False},
                                "region": "eu-de"}}]


def test_a_rename_of_a_subnet_is_no_create_even_when_the_read_before_answered_404():
    """tcp-qg4v ask 2026-12-05-1: PUT /v1/{project_id}/vpcs/{vpc_id}/subnets/{id} only renamed a subnet that was
    there; the read before it answers 404 at that path (VPC reads a subnet at /v1/{project_id}/subnets/{id}), and the
    run end listed it as created 1 and kept. A PUT to a platform id never makes a resource; OBS keeps its rule."""
    path = P + "/vpcs/%s/subnets/%s" % (U1, U2)
    body = {"subnet": {"name": "lr-net-renamed"}}
    assert labadmin.creates("PUT", "vpc", path, {}, 200, {"subnet": {"id": U2, "status": "ACTIVE"}}, "eu-de",
                            absent=True, body=body) == []
    assert labadmin.creates("PATCH", "ecs", "/v2.1/%s/servers/%s" % (P_DE, U3), {}, 200, {}, "eu-de",
                            absent=True) == []
    assert labadmin.creates("PUT", "vpc", "/v1/p/vpcs/abc", {}, 200, {}, "eu-de", absent=True) != []   # by name
    assert [m["label"] for m in labadmin.creates("PUT", "obs", "/tcp-ab2c-lr/" + U1, {}, 200, None, "eu-de",
                                                 absent=True)] == ["obs object"]


def test_a_dli_queue_create_without_its_name_is_a_loud_not_recorded():
    made = labadmin.creates("POST", "dli", "/v1.0/%s/queues" % P_DE, {}, 200, {"is_success": True}, "eu-de")
    assert [(m["label"], m["state"]) for m in made] == [("dli queues", "unrecorded")]
    assert labadmin.creates("POST", "dli", "/v1.0/%s/queues/lr_queue/action" % P_DE, {}, 200,
                            {"is_success": True, "queue_name": "lr_queue"}, "eu-de") == []


def test_an_mrs_cluster_create_without_its_id_is_a_loud_not_recorded():
    """The gap kb-recheck found on 2026-12-05: POST /v2/{project_id}/clusters answered 200 with cluster_id, nothing
    was recorded and the run end left the cluster running."""
    made = labadmin.creates("POST", "mrs", "/v2/%s/clusters" % P_DE, {}, 200, {"result": "succeeded"}, "eu-de")
    assert [(m["label"], m["state"]) for m in made] == [("mrs clusters", "unrecorded")]
    assert labadmin.creates("POST", "mrs", "/v2/%s/clusters/%s/steps" % (P_DE, U1), {}, 200,
                            {"cluster_id": U1}, "eu-de") == []   # a job on a cluster that is there


def test_a_kms_key_is_scheduled_for_deletion_at_the_end_and_counts_as_gone_in_pending_deletion(session, api):
    """The gap kb-recheck found on 2026-12-05: create-key was not recorded. The end schedules the deletion of the key
    (7 days) and a key in pending deletion (key_state 4) counts as gone."""
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["create-key"] = (200, {"key_info": {"key_id": U1, "domain_id": "d" * 32}})
    made = lab_call(svc, uid, "POST", "kms", "/v1.0/{project_id}/kms/create-key", run, body={"key_alias": "lr-key"})
    assert made["created"] == ["kms keys"], made
    api.answers["schedule-key-deletion"] = (200, {"key_id": U1, "key_state": "4"})
    api.answers["describe-key"] = (200, {"key_info": {"key_id": U1, "key_state": "4"}})
    api.sent.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and len(ended["removed"]) == 1, ended
    posts = [(p.rsplit("/", 1)[-1], b) for m, p, _h, _q, b in api.sent if m == "POST" and "/kms/" in p]
    assert posts == [("schedule-key-deletion", {"key_id": U1, "pending_days": "7"}),
                     ("describe-key", {"key_id": U1})], posts


def test_a_kms_key_still_enabled_after_the_schedule_is_still_there_and_another_keys_schedule_is_not_its_delete():
    d = labadmin.kms_delete(P_DE, U1)
    entry = {"label": "kms keys", "state": "live", "delete": dict(d, region="eu-de")}
    path = "/v1.0/%s/kms/schedule-key-deletion" % P_DE
    assert labadmin.matches_delete(entry, "POST", "kms", path, {}, {"key_id": U2, "pending_days": "7"}) is False
    assert labadmin.matches_delete(entry, "POST", "kms", path, {}, {"key_id": U1, "pending_days": "30"}) is True
    assert labadmin.entry_id(entry) == U1
    assert labadmin._kms_gone(json.dumps({"key_info": {"key_id": U1, "key_state": "2"}}).encode()) is False
    assert labadmin._kms_gone(json.dumps({"key_info": {"key_id": U1, "key_state": "4"}}).encode()) is True


def test_the_eip_cce_made_for_a_node_of_the_run_is_found_and_deleted_at_the_end(session, api):
    """The gap kb-recheck found on 2026-12-05: CCE makes the EIP of a node itself, the run never sees its create and
    the end left it. The end reads the nodes of the run's cluster and the EIPs of the project and deletes the EIP
    bound to a node of the run; an EIP of another address stays."""
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    base = "/api/v3/projects/%s/clusters" % P_DE
    api.answers["clusters"] = (201, {"kind": "Cluster", "metadata": {"uid": U1, "name": "lr-cce"}, "spec": {},
                                     "status": {}})
    lab_call(svc, uid, "POST", "cce", "/api/v3/projects/{project_id}/clusters", run, body={"kind": "Cluster"})
    api.reads["%s/%s/nodes" % (base, U1)] = {"items": [
        {"metadata": {"uid": U2, "name": "lr-node"}, "status": {"privateIP": "192.168.0.10",
                                                                "publicIP": "80.158.1.2"}}]}
    eips = "/v1/%s/publicips" % P_DE
    made = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())     # review of 2026-12-06, L1: only an EIP made in the run
    api.reads[eips] = {"publicips": [{"id": U3, "public_ip_address": "80.158.1.2", "status": "ACTIVE",
                                      "create_time": made},
                                     {"id": "e" * 32, "public_ip_address": "80.158.9.9", "status": "DOWN"}]}
    api.live |= {"%s/%s" % (base, U1), "%s/%s" % (eips, U3), "%s/%s" % (eips, "e" * 32)}
    api.sent.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and len(ended["removed"]) == 2, ended
    deletes = [p for m, p, *_ in api.sent if m == "DELETE"]
    assert "%s/%s" % (eips, U3) in deletes and "%s/%s" % (eips, "e" * 32) not in deletes, deletes
    assert api.live == {"%s/%s" % (eips, "e" * 32)}


def test_a_node_pool_covers_only_its_own_nodes():
    answer = {"items": [
        {"metadata": {"uid": U2, "annotations": {"kubernetes.io/node-pool.id": U3}}, "status": {"publicIP": "80.158.1.2"}},
        {"metadata": {"uid": U1, "annotations": {}}, "status": {"publicIP": "80.158.1.3"}}]}
    assert labadmin.node_addresses(answer, "nodepools", U3) == {"80.158.1.2"}
    assert labadmin.node_addresses(answer, "nodes", U1) == {"80.158.1.3"}
    assert labadmin.node_addresses(answer, "cluster", U1) == {"80.158.1.2", "80.158.1.3"}
