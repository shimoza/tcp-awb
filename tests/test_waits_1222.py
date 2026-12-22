"""Waits inside a lab (UX review 2026-12-21, fix 6): 64 hand-made sleeps in three days, most of them waits for pods
inside a cluster of the run, for a line on a guest's console or for a side session. `awb cloud wait --ready` counts
what is ready in a Kubernetes answer (with --cluster inside a cluster of the open run), `awb lab console NAME
--until TEXT` waits for a console line and `awb side wait NAME` for the end of a side session.

The key service is a stand-in function in place of labclient._request and the clock is a counter: no socket, no
sleep, no lab run. Every id and value here is invented."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from awb import labclient, labwait, side
from awb.tcp import cloud, cloudwait, lab
from tests.test_lr_lab_runs import _HARD_RUN, LAB, PROJECT, _hard_project

CLUSTER = "%08x-0000-4000-8000-%012x" % (0x0c1a57e2, 0xc1a5)       # invented ids, built here
SERVER = "%08x-0000-4000-8000-%012x" % (0x5e27e200, 0x5e27e2)
PASSWORD = "".join(("Lq4w", "Nz8x", "Pk2v", "Hy7j"))


def _pod(ready: bool) -> dict:
    return {"metadata": {"name": "lr-pod"}, "status": {"phase": "Running", "conditions": [
        {"type": "Initialized", "status": "True"}, {"type": "Ready", "status": "True" if ready else "False"}]}}


def _clocked(fn, *args, **kwargs):
    now = {"t": 0.0}
    lines: list[str] = []

    def sleep(s):
        now["t"] += s
    code = fn(*args, out=lines.append, clock=lambda: now["t"], sleep=sleep, **kwargs)
    return code, lines


def _answers(seq):
    seq = list(seq)
    return lambda: seq.pop(0) if len(seq) > 1 else seq[0]


# --------------------------------------------------------------------------- the ready count


@pytest.mark.parametrize("data, pair", [
    ({"items": [_pod(True), _pod(False), _pod(True)]}, (2, 3)),
    ({"items": []}, (0, 0)),
    ({"kind": "Pod", "status": {"phase": "Pending"}}, (0, 1)),
    ({"spec": {"replicas": 3}, "status": {"replicas": 3, "readyReplicas": 2}}, (2, 3)),      # a Deployment
    ({"spec": {"replicas": 2}, "status": {}}, (0, 2)),
    ({"status": {"desiredNumberScheduled": 4, "numberReady": 4}}, (4, 4)),                   # a DaemonSet
    ({"spec": {"completions": 1}, "status": {"succeeded": 1}}, (1, 1)),                      # a Job
    ({"items": [{"status": {"phase": "Active"}}, {"status": {"phase": "Installing"}}]}, (1, 2)),   # CCE nodes
    ({"items": [{"spec": {"replicas": 2}, "status": {"readyReplicas": 2}},
                {"spec": {"replicas": 1}, "status": {}}]}, (2, 3)),                          # a list of Deployments
    (None, (0, 1)),
])
def test_the_ready_count_of_a_kubernetes_answer(data, pair):
    assert cloudwait.ready_count(data) == pair


def test_ready_n_waits_for_the_count_and_prints_each_change_once():
    pods = lambda *ready: (200, {"items": [_pod(r) for r in ready]})  # noqa: E731
    code, lines = _clocked(cloudwait.wait, _answers([pods(), pods(False, False), pods(False, False),
                                                     pods(True, False, False), pods(True, True, True)]),
                           None, False, None, 300.0, 10.0, ready=3)
    assert code == cloudwait.EXIT_REACHED
    assert [l.split("s  ", 1)[1] for l in lines[:-1]] == ["ready 0 of 0", "ready 0 of 2", "ready 1 of 3",
                                                          "ready 3 of 3"], lines
    assert lines[-1].startswith("awb cloud wait: reached after 40 s")


def test_ready_all_needs_at_least_one_and_every_one():
    dep = lambda ready: (200, {"spec": {"replicas": 2}, "status": {"readyReplicas": ready}})  # noqa: E731
    code, lines = _clocked(cloudwait.wait, _answers([(200, {"items": []}), dep(1), dep(2)]), None, False, None,
                           300.0, 10.0, ready=None)
    assert code == cloudwait.EXIT_REACHED and "ready 2 of 2" in lines[-2], lines
    # an empty list is never "all ready": the timeout names what was seen
    code, lines = _clocked(cloudwait.wait, _answers([(200, {"items": []})]), None, False, None, 30.0, 10.0,
                           ready=None)
    assert code == cloudwait.EXIT_TIMEOUT and "ready 0 of 0" in lines[-1]


def test_a_failure_value_or_an_error_status_does_not_count_as_ready():
    fail = cloudwait.condition("status.phase=Failed")
    code, _ = _clocked(cloudwait.wait, _answers([(200, {"status": {"phase": "Failed", "conditions": [
        {"type": "Ready", "status": "True"}]}})]), None, False, fail, 30.0, 10.0, ready=1)
    assert code == cloudwait.EXIT_FAILED
    code, lines = _clocked(cloudwait.wait, _answers([(503, {"items": [_pod(True)]})]), None, False, None, 30.0,
                           10.0, ready=1)
    assert code == cloudwait.EXIT_TIMEOUT and "HTTP 503" in lines[-1]


@pytest.mark.parametrize("spec", ["", "0", "-1", "three", "1.5", "all of them"])
def test_a_bad_ready_count_is_refused(spec):
    with pytest.raises(cloudwait.WaitError):
        cloudwait.wanted_ready(spec)


def test_the_old_form_without_ready_still_reads_one_field():
    code, lines = _clocked(cloudwait.wait, _answers([(200, {"server": {"status": "BUILD"}}),
                                                     (200, {"server": {"status": "ACTIVE"}})]),
                           cloudwait.condition("server.status=ACTIVE"), False, None, 100.0, 10.0)
    assert code == cloudwait.EXIT_REACHED and "server.status=ACTIVE" in lines[-2]


# --------------------------------------------------------------------------- inside a cluster of the open run


def test_cloud_wait_with_a_cluster_reads_through_the_open_run_and_logs_one_block(tmp_path, monkeypatch, capsys):
    root, logs = _hard_project(tmp_path, monkeypatch)
    sent = []
    answers = [{"ok": True, "status": 200, "data": {"items": [_pod(False), _pod(False)]}},
               {"ok": True, "status": 200, "data": {"items": [_pod(True), _pod(True)]}}]

    def request(obj, where=None, fds=()):
        sent.append(obj)
        return answers[min(len(sent), len(answers)) - 1]
    monkeypatch.setattr(labclient, "_request", request)
    monkeypatch.setattr(cloudwait.time, "sleep", lambda s: None)
    code = cloud.main(["wait", "cce", "/api/v1/namespaces/default/pods", "--tenant", LAB, "--cluster", CLUSTER,
                       "--ready", "2", "--query", "labelSelector=app=lr-web", "--every", "5"])
    assert code == cloudwait.EXIT_REACHED, capsys.readouterr()
    assert len(sent) == 2 and all(r["op"] == "lab_call" and r["method"] == "GET" and r["body"] is None
                                  for r in sent)
    assert sent[0]["run"] == _HARD_RUN and sent[0]["project"] == PROJECT and sent[0]["tenant"] == LAB
    assert sent[0]["headers"] == {"X-Cluster-ID": CLUSTER}
    assert sent[0]["query"] == {"labelSelector": ["app=lr-web"]}
    out = capsys.readouterr().out
    assert "ready 0 of 2" in out and "ready 2 of 2" in out and "reached after" in out
    log = (logs / (_HARD_RUN + ".log")).read_text()
    assert log.count("## ") == 1 and "wait GET cce /api/v1/namespaces/default/pods" in log
    assert "ready 2 of 2" in log and "reached after" in log


def test_cloud_wait_with_a_cluster_needs_an_open_run_and_a_cluster_id(tmp_path, monkeypatch, capsys):
    root, logs = _hard_project(tmp_path, monkeypatch)
    monkeypatch.setattr(labclient, "_request", lambda *a, **k: pytest.fail("nothing is sent"))
    argv = ["wait", "cce", "/api/v1/nodes", "--tenant", LAB, "--ready", "all"]
    assert cloud.main(argv + ["--cluster", "my-cluster"]) == cloudwait.EXIT_USAGE
    assert "a UUID" in capsys.readouterr().err
    (logs / (LAB + ".open")).unlink()
    assert cloud.main(argv + ["--cluster", CLUSTER]) == cloudwait.EXIT_USAGE
    assert "no lab run is open" in capsys.readouterr().err
    assert cloud.main(["wait", "cce", "/api/v1/nodes", "--tenant", LAB, "--ready", "2", "--gone"]) \
        == cloudwait.EXIT_USAGE
    assert "one of --until" in capsys.readouterr().err


def test_a_refusal_of_the_key_service_ends_the_wait_with_its_line(tmp_path, monkeypatch, capsys):
    _hard_project(tmp_path, monkeypatch)
    monkeypatch.setattr(labclient, "_request", lambda *a, **k: {"ok": False, "error": "refused: no lab tenant"})
    assert cloud.main(["wait", "cce", "/api/v1/nodes", "--tenant", LAB, "--cluster", CLUSTER, "--ready", "1"]) \
        == cloudwait.EXIT_USAGE
    assert "refused" in capsys.readouterr().err


# --------------------------------------------------------------------------- the console of a server


BOOT = "[    0.000000] Linux version\n[   12.1] cloud-init running\n"
DONE = BOOT + "Initial login with ubuntu:%s\n[   88.0] AWB-READY step 3\n" % PASSWORD


def test_the_console_wait_ends_at_the_line_and_prints_growth_once():
    code, lines = _clocked(labwait.wait, _answers(["", BOOT, BOOT, DONE]), "AWB-READY", None, 300.0, 10.0)
    assert code == labwait.EXIT_REACHED
    assert lines[0].endswith("0 lines, last: (none yet)") and "2 lines, last: [   12.1] cloud-init running" in lines[1]
    assert lines[-2].endswith("[   88.0] AWB-READY step 3") and lines[-1] == "awb lab console: reached after 30 s"
    assert len(lines) == 4, lines


def test_the_console_wait_stops_at_the_failure_text_and_at_the_timeout():
    code, lines = _clocked(labwait.wait, _answers([BOOT, BOOT + "Kernel panic - not syncing\n"]), "AWB-READY",
                           "Kernel panic", 300.0, 10.0)
    assert code == labwait.EXIT_FAILED and "Kernel panic" in lines[-2]
    code, lines = _clocked(labwait.wait, _answers([BOOT]), "AWB-READY", None, 30.0, 10.0)
    assert code == labwait.EXIT_TIMEOUT and "not reached in 30 s (2 lines" in lines[-1]


def test_a_console_line_with_a_password_is_never_printed_in_clear():
    code, lines = _clocked(labwait.wait, _answers([DONE]), "Initial login", None, 30.0, 10.0)
    assert code == labwait.EXIT_REACHED
    assert PASSWORD not in "\n".join(lines) and "Initial login with ubuntu:" in lines[0]


def _console_service(monkeypatch, outputs, servers):
    sent = []

    def request(obj, where=None, fds=()):
        sent.append(obj)
        if obj["method"] == "GET":
            return {"ok": True, "status": 200, "data": {"servers": servers}}
        n = sum(1 for r in sent if r["method"] == "POST")
        return {"ok": True, "status": 200, "data": {"output": outputs[min(n, len(outputs)) - 1]}}
    monkeypatch.setattr(labclient, "_request", request)
    monkeypatch.setattr(labwait.time, "sleep", lambda s: None)
    return sent


def test_awb_lab_console_finds_the_server_by_name_and_reads_through_the_open_run(tmp_path, monkeypatch, capsys):
    root, logs = _hard_project(tmp_path, monkeypatch)
    sent = _console_service(monkeypatch, [BOOT, DONE], [{"id": SERVER, "name": "lr-vm"},
                                                         {"id": SERVER[:-1] + "f", "name": "lr-vm-2"}])
    code = lab.main(["console", "lr-vm", "--until", "AWB-READY", "--every", "5", "--lines", "100"])
    captured = capsys.readouterr()
    assert code == labwait.EXIT_REACHED, captured
    assert sent[0]["method"] == "GET" and sent[0]["path"] == "/v1/{project_id}/cloudservers/detail"
    assert sent[0]["query"] == {"name": "lr-vm"}
    posts = [r for r in sent if r["method"] == "POST"]
    assert len(posts) == 2 and all(r["op"] == "lab_call" and r["run"] == _HARD_RUN and r["service"] == "ecs"
                                   and r["path"] == "/v2.1/{project_id}/servers/%s/action" % SERVER
                                   and r["body"] == {"os-getConsoleOutput": {"length": 100}} for r in posts)
    assert "AWB-READY step 3" in captured.out and PASSWORD not in captured.out
    log = (logs / (_HARD_RUN + ".log")).read_text()
    assert log.count("## ") == 1 and "wait console of %s" % SERVER in log and PASSWORD not in log


def test_awb_lab_console_refuses_a_name_that_is_not_one_server(tmp_path, monkeypatch, capsys):
    _hard_project(tmp_path, monkeypatch)
    sent = _console_service(monkeypatch, [DONE], [{"id": SERVER, "name": "lr-vm-2"}])
    assert lab.main(["console", "lr-vm", "--until", "AWB-READY"]) == labwait.EXIT_USAGE
    assert "no server has this name" in capsys.readouterr().err
    assert [r["method"] for r in sent] == ["GET"]
    assert lab.main(["console", SERVER, "--until", "   "]) == labwait.EXIT_USAGE
    assert lab.main(["console", "lr vm; rm", "--until", "x"]) == labwait.EXIT_USAGE
    assert [r["method"] for r in sent] == ["GET"], "a refused name sends nothing"


# --------------------------------------------------------------------------- a side session


CODE = "tcp-q7m4"
FAKE = r"""#!%s
import os, subprocess, sys, time
sys.stdin.read()
while not os.path.exists(%r):
    time.sleep(0.05)
if os.path.exists(%r):
    sys.exit(3)
open("SIDE-RESULT.md", "w").write("result of the side work\n")
subprocess.run(["git", "add", "SIDE-RESULT.md"], check=True)
subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "side"],
               check=True)
print('{"result": "DONE", "num_turns": 3, "is_error": false}')
"""


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def proj(tmp_path, monkeypatch):
    root = tmp_path / CODE
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "CLAUDE.md").write_text("# rules\n")
    (root / "STATE.md").write_text("Status: x\nNext: y\n")
    (root / "notes").mkdir()
    (root / "notes" / "brief.md").write_text("the brief text\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "start")
    fake = tmp_path / "fake-client"
    fake.write_text(FAKE % (sys.executable, str(tmp_path / "go"), str(tmp_path / "fail")))
    fake.chmod(0o755)
    monkeypatch.setenv(side.CLIENT_ENV, str(fake))
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(k, "t")
    for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(k, "t@example.invalid")
    return root


def _side_wait(proj, names, release, timeout=60.0):
    """side.wait on a counter clock; the fake session ends when the wait has checked twice."""
    lines: list[str] = []
    now = {"t": 0.0, "n": 0}

    def sleep(s):
        now["t"] += s
        now["n"] += 1
        if now["n"] == 2:
            release()
        import time as real
        real.sleep(0.05)
    code = side.wait(names, timeout, 2.0, cwd=proj, out=lines.append, clock=lambda: now["t"], sleep=sleep)
    return code, lines


def test_side_wait_returns_when_the_session_is_done(proj, tmp_path):
    side.start("mail", "notes/brief.md", cwd=proj)
    code, lines = _side_wait(proj, ["mail"], lambda: (tmp_path / "go").write_text(""), timeout=600.0)
    assert code == side.WAIT_DONE, lines
    assert lines[0].endswith("mail  done") and lines[1].startswith("mail  done  ")
    assert "result: yes" in lines[1] and lines[-1] == "awb side wait: every session is done: awb side take NAME"


def test_side_wait_says_which_session_failed_and_which_still_runs(proj, tmp_path):
    side.start("one", "notes/brief.md", cwd=proj)

    def fail():
        (tmp_path / "fail").write_text("")
        (tmp_path / "go").write_text("")
    code, lines = _side_wait(proj, ["one"], fail, timeout=600.0)
    assert code == side.WAIT_NOT_DONE and lines[0].endswith("one  failed"), lines
    assert lines[-1] == "awb side wait: not done: one (failed)"
    (tmp_path / "go").unlink()
    (tmp_path / "fail").unlink()
    side.start("two", "notes/brief.md", cwd=proj)
    code, lines = _side_wait(proj, ["one", "two"], lambda: None, timeout=6.0)
    assert code == side.WAIT_TIMED_OUT, lines
    assert lines[-1] == "awb side wait: still running after 6 s: two; run it again, the sessions go on"
    (tmp_path / "go").write_text("")
    assert _side_wait(proj, ["two"], lambda: None, timeout=600.0)[0] == side.WAIT_DONE


def test_side_wait_refuses_a_name_that_is_no_side_session(proj, capsys):
    with pytest.raises(side.SideError, match="no side session ghost here"):
        side.wait(["ghost"], cwd=proj)
    with pytest.raises(side.SideError, match="NAME"):
        side.wait(["Bad_Name"], cwd=proj)
