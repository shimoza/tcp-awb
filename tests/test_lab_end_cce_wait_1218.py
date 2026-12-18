"""Ask 2026-12-18-tcp-7zmx-3: with four CCE clusters the end needed three runs ten minutes apart. The end now sends
the end again while what is left only waits on the asynchronous CCE deletes, with one progress line per try; any
other failure ends at once. A Kubernetes object changed inside a cluster the run made is no change of something
that existed before. Every code and id is invented."""
from __future__ import annotations

from awb import labclient
from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_creates_table import U1, api  # noqa: F401
from tests.test_lr_lab_runs import PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401
from tests.test_review_1206_lab import _platform

NODE = {"label": "cce nodes", "name": "n1", "error": labadmin.NODE_WAIT.replace("CCE node", "CCE node"),
        "delete": "DELETE cce /api/v3/projects/p/clusters/c/nodes/n"}
CLUSTER = {"label": "cce clusters", "name": "c1", "error": labadmin.NODES_WAIT,
           "delete": "DELETE cce /api/v3/projects/p/clusters/c"}
VPC = {"label": "vpc vpcs", "name": "v1", "error": labadmin.CLUSTER_WAIT, "delete": "DELETE vpc /v1/p/vpcs/v"}
SUBNET_409 = {"label": "vpc subnets", "name": "s1", "error": "HTTP 409 VPC.0104",
              "delete": "DELETE vpc /v1/p/vpcs/v/subnets/s"}
ECS = {"label": "ecs cloudservers", "name": "e1", "error": "HTTP 500", "delete": "DELETE ecs /v1/p/cloudservers/e"}


def test_only_cce_waits_count_as_waiting():
    assert labclient._waits_on_cce([CLUSTER, VPC, SUBNET_409])
    assert not labclient._waits_on_cce([SUBNET_409])
    assert not labclient._waits_on_cce([CLUSTER, ECS])
    assert not labclient._waits_on_cce([])


def test_the_end_tries_again_until_the_cce_deletes_are_through(monkeypatch, capsys):
    answers = [{"ok": True, "run": "run-1", "failed": [CLUSTER, VPC], "removed": [{"label": "cce nodes"}],
                "calls": [{"n": 1}]},
               {"ok": True, "run": "run-1", "failed": [VPC], "removed": [{"label": "cce nodes"}],
                "calls": [{"n": 2}]},
               {"ok": True, "run": "run-1", "failed": [], "calls": [{"n": 3}],
                "removed": [{"label": "cce nodes"}, {"label": "cce clusters"}, {"label": "vpc vpcs"}]}]
    sent, slept = [], []
    monkeypatch.setattr(labclient, "_request", lambda req, root=None, fds=(): sent.append(req) or answers.pop(0))
    monkeypatch.setattr(labclient.time, "sleep", slept.append)
    got = labclient._end_until_settled({"op": "lab_run", "action": "end", "run": None}, None)
    assert len(sent) == 3 and sent[1]["run"] == "run-1" and slept == [labclient.END_WAIT_EVERY] * 2
    assert got["failed"] == [] and len(got["removed"]) == 3 and [c["n"] for c in got["calls"]] == [1, 2, 3]
    assert capsys.readouterr().out.count("waiting for the CCE deletes") == 2


def test_another_failure_ends_at_once_and_the_wait_has_a_limit(monkeypatch):
    sent = []
    monkeypatch.setattr(labclient, "_request",
                        lambda req, root=None, fds=(): sent.append(req) or {"ok": True, "run": "r", "failed": [ECS]})
    monkeypatch.setattr(labclient.time, "sleep", lambda s: None)
    assert labclient._end_until_settled({"run": None}, None)["failed"] == [ECS] and len(sent) == 1
    sent.clear()
    monkeypatch.setattr(labclient, "_request",
                        lambda req, root=None, fds=(): sent.append(req) or {"ok": True, "run": "r",
                                                                              "failed": [CLUSTER]})
    labclient._end_until_settled({"run": None}, None)
    assert len(sent) == 1 + int(labclient.END_WAIT_MAX // labclient.END_WAIT_EVERY)


def test_a_change_inside_a_cluster_the_run_made_is_not_reported(session, api, monkeypatch):
    svc, uid = session
    _platform(monkeypatch, api, lambda m, p: (200, b'{"kind": "DaemonSet", "metadata": {"name": "calico-node"}}')
              if p.rsplit("/", 1)[-1] in ("calico-node", "calico-typha") else None)
    run = run_op(svc, uid, "start")["run"]
    api.answers["clusters"] = (201, {"kind": "Cluster", "metadata": {"uid": U1, "name": "lr-cce"}, "spec": {},
                                     "status": {}})
    lab_call(svc, uid, "POST", "cce", "/api/v3/projects/{project_id}/clusters", run, body={"kind": "Cluster"})
    lab_call(svc, uid, "PATCH", "cce", "/apis/apps/v1/namespaces/kube-system/daemonsets/calico-node", run,
             body={"spec": {}}, headers={"X-Cluster-ID": U1})
    other = "0" * 31 + "9"
    lab_call(svc, uid, "PATCH", "cce", "/apis/apps/v1/namespaces/kube-system/daemonsets/calico-typha", run,
             body={"spec": {}}, headers={"X-Cluster-ID": other})
    ended = run_op(svc, uid, "end")
    assert len(ended["changed"]) == 1 and "typha" in str(ended["changed"][0]), ended
