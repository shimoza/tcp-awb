"""Ask 2026-12-02-tcp-j5sy-2, the owner's rule of 2026-12-02: the resources of a lab run that backs a customer answer
stay until he has checked the answer and says so. `awb lab run answer PATH` or a file of the project that cites the
run id links the run to the answer; the end of a session is refused until `--owner-word`; the keyed run budget, the
owner's own end and a run older than ANSWER_HOLD_DAYS are not held; the console and the owner's list show the hold.
Every code, path and word is invented."""
from __future__ import annotations

import json
import re
import time
from types import SimpleNamespace

import pytest

from awb import labclient, labruns, ownerwait
from awb.tcp import labadmin, ownerextra
from awb.tcp.web import holds as holds_mod
from tests.test_console_grants_runs import GOOD, WEB, node, owner_page
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import LAB, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401
from tests.test_web_owner_api import status_doc

ANSWER = "deliverables/%s-answer-en.md" % PROJECT


@pytest.fixture
def held(session, tmp_path):
    """The session of PROJECT with a project folder the key service can read, a run open with one create."""
    svc, uid = session
    folder = tmp_path / "projects" / PROJECT
    (folder / "deliverables").mkdir(parents=True)
    (folder / "reviews").mkdir()
    rows = {PROJECT: SimpleNamespace(code=PROJECT, kind="project", state="active", customer=None, path=str(folder))}
    svc._project_row = lambda code: rows.get(code)
    run = run_op(svc, uid, "start")["run"]
    vpc = lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/vpcs", run, body={"vpc": {"name": "hold"}})
    assert vpc["created"] == ["vpc vpcs"]
    return svc, uid, folder, run


def _record(svc, run):
    return next(r for r in labruns.load_runs(svc.paths_fn()) if r["id"] == run)


def test_a_run_linked_to_an_answer_is_not_ended_without_his_word(held, fake):
    svc, uid, _folder, run = held
    linked = run_op(svc, uid, "answer", answer=ANSWER)
    assert linked["ok"] and linked["answers"] == [ANSWER], linked
    refused = run_op(svc, uid, "end")
    assert not refused["ok"] and fake.deleted == []
    line = refused["error"]
    assert "\n" not in line and run in line and ANSWER in line
    assert "awb lab run end --owner-word" in line and "resources stay" in line
    record = _record(svc, run)
    assert record["state"] == "open" and record["answers"] == [ANSWER]
    assert labruns.leftovers(record)


def test_his_word_ends_the_run_and_is_recorded(held, fake):
    svc, uid, _folder, run = held
    run_op(svc, uid, "answer", answer=ANSWER)
    ended = run_op(svc, uid, "end", owner_word="письмо выверено, можно удалять")
    assert ended["ok"], ended
    assert [c["label"] for c in ended["removed"]] == ["vpc vpcs"] and len(fake.deleted) == 1
    record = _record(svc, run)
    assert record["state"] == "ended"
    assert record["answer_checked"]["word"] == "письмо выверено, можно удалять" and record["answer_checked"]["at"]


def test_empty_words_are_refused_and_nothing_is_deleted(held, fake):
    svc, uid, _folder, _run = held
    run_op(svc, uid, "answer", answer=ANSWER)
    refused = run_op(svc, uid, "end", owner_word="   ")
    assert not refused["ok"] and "--owner-word" in refused["error"] and fake.deleted == []


def test_a_file_that_cites_the_run_links_it_too(held, fake):
    svc, uid, folder, run = held
    claims = folder / "reviews" / ("%s-answer-en.md" % PROJECT) / "claims.tsv"
    claims.parent.mkdir()
    claims.write_text("C-1\t3\tnumber\thigh\tThe restore took 4 minutes.\tnotes/lab-runs/%s.log\tlive\tsupported\n"
                      % run, encoding="utf-8")
    refused = run_op(svc, uid, "end")
    assert not refused["ok"] and fake.deleted == []
    rel = "reviews/%s-answer-en.md/claims.tsv" % PROJECT
    assert rel in refused["error"]
    assert _record(svc, run)["answers"] == [rel]


def test_a_run_no_answer_names_ends_as_before(held, fake):
    svc, uid, folder, run = held
    (folder / "deliverables" / "other.md").write_text("no run named here\n", encoding="utf-8")
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and len(fake.deleted) == 1, ended
    assert "answers" not in _record(svc, run)


def test_the_owner_ends_a_held_run_himself(held, fake):
    import os

    svc, uid, _folder, run = held
    run_op(svc, uid, "answer", answer=ANSWER)
    ended = svc._call_socket({"op": "lab_run", "action": "end", "tenant": LAB, "project": PROJECT},
                             os.getuid(), caller=PROJECT)
    assert ended["ok"] and len(fake.deleted) == 1, ended


@pytest.mark.parametrize("path", ["../x.md", "input/x.md", "deliverables/../input/x.md", "/etc/x", "", 7])
def test_an_answer_outside_deliverables_and_reviews_is_refused(held, path):
    svc, uid, _folder, run = held
    refused = run_op(svc, uid, "answer", answer=path)
    assert not refused["ok"] and "deliverables/ or reviews/" in refused["error"]
    assert "answers" not in _record(svc, run)


def test_the_hold_lapses_after_its_days_and_never_holds_an_ended_run():
    now = time.time()
    run = {"state": "open", "answers": [ANSWER], "started_ts": now - 3600}
    assert labruns.held_for_answer(run, now)
    assert not labruns.held_for_answer(dict(run, started_ts=now - labruns.ANSWER_HOLD_DAYS * 86400 - 1), now)
    assert not labruns.held_for_answer(dict(run, state="ended"), now)
    assert not labruns.held_for_answer(dict(run, answer_checked={"word": "ok", "at": "x"}), now)
    assert not labruns.held_for_answer(dict(run, answers=[]), now)


def test_answer_files_skips_links_and_other_folders(tmp_path):
    run = "run-20261202-162621-ab2c"
    (tmp_path / "deliverables").mkdir()
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / "cited.md").write_text(run)
    (tmp_path / "deliverables" / "a.md").write_text("evidence of %s\n" % run)
    (tmp_path / "deliverables" / "link.md").symlink_to(tmp_path / "input" / "cited.md")
    assert labruns.answer_files(tmp_path, run) == ["deliverables/a.md"]
    assert labruns.answer_files(tmp_path, "not-a-run") == []
    assert labruns.answer_files(tmp_path / "missing", run) == []


def test_the_keyed_budget_still_ends_a_held_run(held, fake, monkeypatch):
    svc, uid, _folder, run = held
    run_op(svc, uid, "answer", answer=ANSWER)
    record = _record(svc, run)
    record["created"][0]["keyed"] = True
    record["started_ts"] = time.time() - labadmin.KEYED_RUN_SECONDS - 60
    labruns.save(svc.paths_fn(), record)
    assert labadmin.end_stale_keyed(svc) == [run]
    assert _record(svc, run)["state"] == "ended"


def test_the_client_sends_his_word_and_links_the_answer(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "projects" / PROJECT
    (folder / "notes" / "lab-runs").mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n" % (PROJECT, PROJECT), encoding="utf-8")
    run = "run-20261202-162621-ab2c"
    (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).write_text(run + "\n")
    monkeypatch.chdir(folder)
    seen = []

    def request(req, root=None):
        seen.append(req)
        if req["action"] == "answer":
            return {"ok": True, "run": run, "answers": [req["answer"]]}
        return {"ok": True, "run": run, "created": 0, "removed": [], "failed": [], "kept": [], "calls": []}

    monkeypatch.setattr(labclient, "_request", request)
    assert labclient.run_main(["answer", ANSWER]) == 0
    assert seen[-1]["answer"] == ANSWER and seen[-1]["run"] == run
    assert "waits until the owner has checked the answer" in capsys.readouterr().out
    assert labclient.run_main(["end", "--owner-word", "geprüft, weg damit"]) == 0
    assert seen[-1]["owner_word"] == "geprüft, weg damit"
    log = (folder / "notes" / "lab-runs" / ("%s.log" % run)).read_text()
    assert "answer %s" % ANSWER in log and "owner's word: \"geprüft, weg damit\"" in log
    (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).write_text(run + "\n")
    assert labclient.run_main(["end"]) == 0
    assert "owner_word" not in seen[-1]


def test_the_refusal_reaches_the_session_as_one_line(monkeypatch, capsys, tmp_path):
    folder = tmp_path / "projects" / PROJECT
    (folder / "notes" / "lab-runs").mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n" % (PROJECT, PROJECT), encoding="utf-8")
    run = "run-20261202-162621-ab2c"
    (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).write_text(run + "\n")
    monkeypatch.chdir(folder)
    line = labadmin.HOLD_LINE % (run, ANSWER)
    monkeypatch.setattr(labclient, "_request", lambda req, root=None: {"ok": False, "error": line})
    assert labclient.run_main(["end"]) == 2
    err = capsys.readouterr().err.strip()
    assert len(err.splitlines()) == 1 and "awb lab run end --owner-word" in err


# --------------------------------------------------------------------------- the console and the owner's list


def test_the_console_marks_a_run_kept_for_an_answer(held):
    svc, uid, _folder, run = held
    p = svc.paths_fn()
    assert "for_answer" not in ownerextra.lab_runs(p, [])[0]
    run_op(svc, uid, "answer", answer=ANSWER)
    rows = ownerextra.lab_runs(p, [])
    assert rows[0]["id"] == run and rows[0]["for_answer"] is True
    summary = ownerextra.holds({"bucket": [], "readable": True}, [], rows)
    assert summary["projects"][PROJECT]["lab_run"]["for_answer"] is True
    assert holds_mod.hold_ok(summary["projects"][PROJECT])


def test_the_console_sees_a_citing_file_before_any_end(held, monkeypatch):
    from awb import projects

    svc, _uid, folder, run = held
    (folder / "deliverables" / "mail.md").write_text("tested in %s\n" % run, encoding="utf-8")
    monkeypatch.setattr(projects, "load", lambda p: [SimpleNamespace(code=PROJECT, path=str(folder))])
    assert ownerextra.lab_runs(svc.paths_fn(), [])[0]["for_answer"] is True


def test_the_shapes_take_for_answer_true_only():
    from awb.status_shape import StatusError

    good = status_doc(**json.loads(json.dumps(GOOD)))
    good["lab_runs"][0]["for_answer"] = True
    ownerwait.validate_status(good)
    for bad in (False, "yes", 1):
        doc = json.loads(json.dumps(good))
        doc["lab_runs"][0]["for_answer"] = bad
        with pytest.raises(StatusError):
            ownerwait.validate_status(doc)
    hold = {"bucket_grants": [], "kept_buckets": [], "lab_run": {k: v for k, v in GOOD["lab_runs"][0].items()
                                                                 if k != "project"}}
    assert holds_mod.hold_ok(hold)
    assert holds_mod.hold_ok(dict(hold, lab_run=dict(hold["lab_run"], for_answer=True)))
    assert not holds_mod.hold_ok(dict(hold, lab_run=dict(hold["lab_run"], for_answer=False)))


def test_the_pages_say_the_run_is_kept_for_an_answer():
    state = json.loads(json.dumps(GOOD))
    state["lab_runs"][0]["for_answer"] = True
    run = owner_page(state)["runs"][0]
    assert "kept for an answer" in run[-1]
    portal = (WEB / "portal.html").read_text(encoding="utf-8")
    fn = re.search(r"function holdsBlock\(p\)\{.*\}\n", portal)[0]
    lab_run = dict({k: v for k, v in GOOD["lab_runs"][0].items() if k != "project"}, for_answer=True)
    out = node("const esc=s=>String(s);const pultTime=t=>t;" + fn + "console.log(JSON.stringify([holdsBlock(%s)]));"
               % json.dumps({"code": PROJECT, "holds": {"bucket_grants": [], "kept_buckets": [], "lab_run": lab_run}}))
    assert "Kept for an answer" in out[0]


def test_the_owner_hears_of_a_held_run_as_his_step(held):
    svc, uid, _folder, run = held
    run_op(svc, uid, "answer", answer=ANSWER)
    later = time.time() + 3 * 3600
    items = ownerwait.lab_run_items(svc.paths_fn(), later)
    item = next(i for i in items if i.label == PROJECT)
    assert "kept for an answer" in item.source and "check the answer" in item.source and not item.quiet


def test_the_rules_carry_the_hold():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    work = (root / "seal" / "work-claude" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "`awb lab run answer PATH`" in work and "--owner-word" in work
    skill = (root / "plugin" / "skills" / "test-tenant" / "SKILL.md").read_text(encoding="utf-8")
    assert "awb lab run answer" in skill and "--owner-word" in skill and "15 days" in skill
