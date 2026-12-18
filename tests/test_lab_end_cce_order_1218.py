"""Ask 2026-12-18-tcp-7zmx-2: the end deleted CCE nodes and their cluster in one pass; the node delete is
asynchronous, so the cluster delete answered 400 and the VPC behind it 409. Now a cluster waits while a node of it is
not removed and the network (VPC, subnet, NAT) waits while a cluster of the run is not removed; a Kubernetes review
call (POST subjectaccessreviews) is a question and is never recorded. Every code and id is invented."""
from __future__ import annotations

from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_creates_table import U1, U2, U3, api  # noqa: F401
from tests.test_lr_lab_runs import P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401
from tests.test_review_1206_lab import CLUSTERS, _platform

VPCS = "/v1/%s/vpcs" % P_DE


def _stand(svc, uid, api):
    run = run_op(svc, uid, "start")["run"]
    api.answers["vpcs"] = (200, {"vpc": {"id": U3, "name": "lr-net"}})
    lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/vpcs", run, body={"vpc": {"name": "lr-net"}})
    api.answers["clusters"] = (201, {"kind": "Cluster", "metadata": {"uid": U1, "name": "lr-cce"}, "spec": {},
                                     "status": {}})
    lab_call(svc, uid, "POST", "cce", "/api/v3/projects/{project_id}/clusters", run, body={"kind": "Cluster"})
    api.answers["nodes"] = (201, {"kind": "Node", "metadata": {"uid": U2, "name": "lr-node"}, "spec": {},
                                  "status": {}})
    lab_call(svc, uid, "POST", "cce", "/api/v3/projects/{project_id}/clusters/%s/nodes" % U1, run,
             body={"kind": "Node"})
    cluster, node, vpc = "%s/%s" % (CLUSTERS, U1), "%s/%s/nodes/%s" % (CLUSTERS, U1, U2), "%s/%s" % (VPCS, U3)
    api.live |= {cluster, node, vpc}
    return cluster, node, vpc


def test_the_cluster_waits_for_its_node_and_the_vpc_for_the_cluster(session, api, monkeypatch):
    svc, uid = session
    cluster, node, vpc = _stand(svc, uid, api)
    slow = {"node": True, "sent": 0}

    def answer(m, p):
        # the node delete is accepted and the node stays a while, as on the platform
        if slow["node"] and (m, p) == ("DELETE", node):
            slow["sent"] += 1
            return 200, b"{}"
        return None
    _platform(monkeypatch, api, answer)
    api.sent.clear()
    ended = run_op(svc, uid, "end")
    errors = {f["label"]: f["error"] for f in ended["failed"]}
    assert errors["cce clusters"] == labadmin.NODES_WAIT and errors["vpc vpcs"] == labadmin.CLUSTER_WAIT, ended
    deletes = [p for m, p, *_ in api.sent if m == "DELETE"]
    assert cluster not in deletes and vpc not in deletes and slow["sent"] >= 1, deletes
    slow["node"] = False
    api.live.discard(node)
    api.sent.clear()
    again = run_op(svc, uid, "end")
    assert again["ok"] and again["failed"] == [], again
    deletes = [p for m, p, *_ in api.sent if m == "DELETE"]
    assert deletes.index(cluster) < deletes.index(vpc) and api.live == set(), deletes


def test_a_subject_access_review_is_not_recorded(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["subjectaccessreviews"] = (201, {"kind": "SubjectAccessReview", "metadata": {}, "spec": {},
                                                 "status": {"allowed": True}})
    made = lab_call(svc, uid, "POST", "cce", "/apis/authorization.k8s.io/v1/subjectaccessreviews", run,
                    body={"kind": "SubjectAccessReview"}, headers={"X-Cluster-ID": U1})
    assert made["created"] == [], made
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and ended["removed"] == [], ended
