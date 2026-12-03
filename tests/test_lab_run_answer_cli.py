"""Ask 2026-12-02-tcp-j5sy-3: `awb lab run answer PATH --tenant T` went to the recipe parser and was refused with
"unrecognized arguments", so no run could be linked to its answer. These tests run the real `awb` parser with the
command line of the ask and check that the open run is linked; `--run` names the run and the service refuses a run
that is not the open one. Every code, path and word is invented."""
from __future__ import annotations

import pytest

from awb import cli, labclient
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import PROJECT, fake, run_op, session, svc  # noqa: F401

CODE = "tcp-j5sy"
TENANT = "tcp-10503"
RUN = "run-20261202-182941-3w7a"
ANSWER = "deliverables/tcp-j5sy-features-en.md"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    root = tmp_path / "projects" / CODE
    (root / "notes" / "lab-runs").mkdir(parents=True)
    (root / "SCOPE.md").write_text("# %s\n\n- code: %s\n- tenant: %s\n" % (CODE, CODE, TENANT), encoding="utf-8")
    (root / "notes" / "lab-runs" / ("%s.open" % TENANT)).write_text(RUN + "\n")
    monkeypatch.chdir(root)
    seen = []

    def request(req, root=None):
        seen.append(req)
        return {"ok": True, "run": req["run"], "answers": [req["answer"]]}

    monkeypatch.setattr(labclient, "_request", request)
    return root, seen


def test_the_command_of_the_ask_parses_and_links_the_run(folder, capsys):
    root, seen = folder
    assert cli.main(["lab", "run", "answer", ANSWER, "--tenant", TENANT]) == 0
    out = capsys.readouterr()
    assert "unrecognized arguments" not in out.err
    assert seen == [{"op": "lab_run", "action": "answer", "project": CODE, "tenant": TENANT, "run": RUN,
                     "answer": ANSWER}]
    assert "run %s backs %s" % (RUN, ANSWER) in out.out
    assert "answer %s" % ANSWER in (root / "notes" / "lab-runs" / ("%s.log" % RUN)).read_text()


def test_without_tenant_the_one_open_run_is_linked(folder):
    _root, seen = folder
    assert cli.main(["lab", "run", "answer", ANSWER]) == 0
    assert seen[-1]["run"] == RUN and seen[-1]["tenant"] == TENANT


def test_run_names_the_run(folder):
    _root, seen = folder
    assert cli.main(["lab", "run", "answer", ANSWER, "--tenant", TENANT, "--run", RUN]) == 0
    assert seen[-1]["run"] == RUN


def test_the_lab_help_names_answer(capsys):
    try:
        cli.main(["lab", "--help"])
    except SystemExit:
        pass
    assert "start|keep|answer|end|status" in " ".join(capsys.readouterr().out.split())


def test_the_service_refuses_a_run_that_is_not_the_open_one(session):
    svc, uid = session
    run = run_op(svc, uid, "start", note="answer link")["run"]
    path = "deliverables/%s-answer-en.md" % PROJECT
    refused = run_op(svc, uid, "answer", run="run-20261201-000000-zz9z", answer=path)
    assert not refused["ok"] and "not the open lab run" in refused["error"]
    linked = run_op(svc, uid, "answer", run=run, answer=path)
    assert linked["ok"] and linked["run"] == run and linked["answers"] == [path]
