"""The verdict mail of a lab run and the wait for the deletes of CCE are two changes of one week that did not know
each other. The first end of a run with a cluster always holds the cluster back for its node and the network for
the cluster; the client waits a minute and sends the end again, for up to 40 minutes. The key service mailed its
verdict at that first end: every run with a cluster told the owner "ended red, 3 left" although the same command
ended clean (bug hunt of 2026-12-23)."""
from __future__ import annotations

from awb import config, labclient, labruns
from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_creates_table import U1, U2, U3, api  # noqa: F401
from tests.test_lr_lab_runs import LAB, P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401
from tests.test_review_1206_lab import CLUSTERS, _platform

VPCS = "/v1/%s/vpcs" % P_DE
CLUSTER, NODE, VPC = "%s/%s" % (CLUSTERS, U1), "%s/%s/nodes/%s" % (CLUSTERS, U1, U2), "%s/%s" % (VPCS, U3)


def _run_with_a_cluster(svc, api, tmp_path, monkeypatch) -> list:
    folder = tmp_path / "projects" / PROJECT
    folder.mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n" % (PROJECT, PROJECT), encoding="utf-8")
    monkeypatch.chdir(folder)
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    sent = []
    monkeypatch.setattr(svc, "_notify", lambda subject, message: sent.append((subject, message)) or True)
    assert labclient.run_main(["start", "--tenant", LAB, "--note", "cce"]) == 0
    api.answers["vpcs"] = (200, {"vpc": {"id": U3, "name": "lr-net"}})
    labclient.call("POST", "vpc", "/v1/{project_id}/vpcs", {"vpc": {"name": "lr-net"}})
    api.answers["clusters"] = (201, {"kind": "Cluster", "metadata": {"uid": U1, "name": "lr-cce"}, "spec": {},
                                     "status": {}})
    labclient.call("POST", "cce", "/api/v3/projects/{project_id}/clusters", {"kind": "Cluster"})
    api.answers["nodes"] = (201, {"kind": "Node", "metadata": {"uid": U2, "name": "lr-node"}, "spec": {},
                                  "status": {}})
    labclient.call("POST", "cce", "/api/v3/projects/{project_id}/clusters/%s/nodes" % U1, {"kind": "Node"})
    api.live |= {CLUSTER, NODE, VPC}
    return sent


def _record(svc) -> dict:
    return labruns.load_runs(svc.paths_fn())[0]


def test_a_run_with_a_cluster_that_ends_clean_after_the_wait_mails_no_red_verdict(svc, api, tmp_path, monkeypatch,
                                                                                    capsys):
    sent = _run_with_a_cluster(svc, api, tmp_path, monkeypatch)
    slow = {"node": True}
    # the node delete is accepted and the node stays a while, as on the platform
    _platform(monkeypatch, api, lambda m, p: (200, b"{}") if slow["node"] and (m, p) == ("DELETE", NODE) else None)
    during = []

    def sleep(seconds):
        if seconds == labclient.END_WAIT_EVERY:         # the client waits its minute: the node is gone by then
            during.append((list(sent), _record(svc).get("verdict_held") is not None))
            slow["node"] = False
            api.live.discard(NODE)
    monkeypatch.setattr(labclient.time, "sleep", sleep)
    assert labclient.run_main(["end"]) == 0
    out = capsys.readouterr().out
    assert "waiting for the CCE deletes of the platform: 3 left" in out and "failed 0" in out
    assert during == [([], True)]                       # nothing went out at the first end, the mail was held
    assert not [s for s in sent if "red" in s[0]]
    rec = _record(svc)
    assert [c["state"] for c in rec["created"]] == ["removed"] * 3


def test_a_run_that_is_still_left_after_the_wait_mails_its_red_verdict_once(svc, api, tmp_path, monkeypatch, capsys):
    sent = _run_with_a_cluster(svc, api, tmp_path, monkeypatch)
    _platform(monkeypatch, api, lambda m, p: (200, b"{}") if (m, p) == ("DELETE", NODE) else None)   # never goes
    clock = {"now": 1_800_000_000.0}
    monkeypatch.setattr(labadmin.time, "time", lambda: clock["now"])
    monkeypatch.setattr(labclient.time, "sleep", lambda s: clock.__setitem__("now", clock["now"] + s))
    assert labclient.run_main(["end"]) != 0
    red = [s for s in sent if "ended red" in s[0]]
    assert len(red) == 1 and "3 left" in red[0][0]
    assert _record(svc).get("verdict_mailed") not in (None, "not sent")
    # one more end by hand: the verdict went out, no second mail
    assert labclient.run_main(["end"]) != 0 and len([s for s in sent if "ended red" in s[0]]) == 1


def test_a_first_end_that_leaves_something_else_mails_at_once(svc, api, tmp_path, monkeypatch, capsys):
    sent = _run_with_a_cluster(svc, api, tmp_path, monkeypatch)
    # the network refuses its delete for a reason of its own: not a wait on CCE
    _platform(monkeypatch, api, lambda m, p: (403, b'{"code": "VPC.0001"}') if (m, p) == ("DELETE", VPC) else None)
    monkeypatch.setattr(labclient.time, "sleep", lambda s: None)
    labclient.run_main(["end"])
    assert len([s for s in sent if "ended red" in s[0]]) == 1


def test_the_rule_of_the_wait_is_one_for_the_client_and_the_key_service():
    assert labclient._waits_on_cce is labruns.waits_on_cce and labclient.END_WAIT_MAX == labruns.END_WAIT_MAX
