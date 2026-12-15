"""Asks of tcp-bqxi of 2026-12-15 (-20, -22): `awb lab run terraform plan DIR -- -refresh=false` passes (plan only,
never with apply, destroy or -refresh-only, also in the unit's argument check); a report of a folder whose state no
longer holds a recorded resource sets it removed only when a read answers 404, else it stays live for the folder and a
restored state and its destroy pass; `awb lab run clear N ID` takes a stale Terraform record off once a read of its
id answers 404 and refuses one that still answers. The IAM and the API are the stand-in of tests/test_lr_lab_runs.py,
terraform the fake script of tests/test_lab_terraform.py. Every name and id is invented.
"""
from __future__ import annotations

import pytest

from awb import labclient, labterraform, labtfexec
from awb.tcp import labadmin, labtf
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import _plan, _resource, _seen, project  # noqa: F401
from tests.test_lab_tf_unit import _req
from tests.test_lr_lab_runs import LAB, PROJECT, fake, run_op, session, svc  # noqa: F401

ROLE_T = "opentelekomcloud_identity_role_v3"
DIR = "terraform/iam"
TYPES = sorted(labtf.TF_DELETES)


def _ids(n, base=0xe00):
    return ["%032x" % (base + i) for i in range(n)]


def _rows(ids):
    return [{"type": ROLE_T, "id": i, "address": "%s.r%d" % (ROLE_T, n), "attrs": {}} for n, i in enumerate(ids)]


def _path(rid):
    return "/v3.0/OS-ROLE/roles/%s" % rid


def _record(svc, run):  # noqa: F811
    return next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)


def _applied(svc, uid, run, ids, step="applied"):  # noqa: F811
    done = run_op(svc, uid, "terraform", run=run, step=step, dir=DIR, resources=_rows(ids))
    assert done["ok"], done
    return done


# ---------------------------------------------------------------- fix 1: plan -- -refresh=false


def test_a_plan_with_refresh_false_passes_to_terraform_and_the_unit_takes_it(project, monkeypatch, capsys):  # noqa: F811
    folder, tf = project
    sent = []
    real = labterraform._run

    def spy(cred, where, args, home, root=None):
        sent.append(list(args))
        return real(cred, where, args, home, root)
    monkeypatch.setattr(labterraform, "_run", spy)
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone", "--", "-refresh=false"]) == 0
    assert "plan of terraform/landing-zone is clean" in capsys.readouterr().out
    assert sent[0][0] == "plan" and "-refresh=false" in sent[0] and [s["cmd"] for s in _seen(tf)] == ["plan", "show"]
    labtfexec._check(_req(args=sent[0]))                         # the very args the unit gets
    labtfexec._check(_req(args=["plan", "-input=false", "-no-color", "-out=.awb-lab-run-x.tfplan",
                                "-refresh=false"]))
    labtfexec._check(_req(args=["plan", "-input=false", "-no-color", "-out=.awb-lab-run-x.tfplan",
                                "-refresh=false", "-lock=false"]))


def test_refresh_false_with_apply_destroy_or_refresh_only_is_refused(project, capsys):  # noqa: F811
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    capsys.readouterr()
    for action, flags in (("apply", ["-refresh=false"]), ("destroy", ["-refresh=false"]),
                          ("plan", ["-refresh=false", "-refresh-only"])):
        assert labclient.run_main(["terraform", action, "terraform/landing-zone", "--"] + flags) == 2
        assert "refused" in capsys.readouterr().err
    assert not (tf / "seen.jsonl").exists()
    plan_head = ["plan", "-input=false", "-no-color", "-out=.awb-lab-run-x.tfplan"]
    for args in (plan_head + ["-destroy", "-refresh=false"], plan_head + ["-refresh-only", "-refresh=false"],
                 ["apply", "-input=false", "-no-color", "-auto-approve", "-refresh=false", ".awb-lab-run-x.tfplan"],
                 ["show", "-json", "-refresh=false"]):
        with pytest.raises(labtfexec.ExecError):
            labtfexec._check(_req(args=args))


@pytest.mark.parametrize("flag", ["-refresh=true", "-target=x", "-replace=x", "-var=a=b", "-parallelism=1"])
def test_other_plan_flags_stay_refused(project, flag, capsys):  # noqa: F811
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone", "--", flag]) == 2
    assert "refused" in capsys.readouterr().err
    with pytest.raises(labtfexec.ExecError):
        labtfexec._check(_req(args=["plan", "-input=false", "-no-color", "-out=.awb-lab-run-x.tfplan", flag]))


# ---------------------------------------------------------------- fix 2 (a): an apply proves before it removes


def test_an_apply_against_an_empty_state_keeps_records_whose_read_answers(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    ids = _ids(3)
    _applied(svc, uid, run, ids)
    for rid in ids[:2]:
        fake.store[_path(rid)] = {"role": {"id": rid}}           # still there; the third answers 404
    done = _applied(svc, uid, run, [])                          # a test apply against a deleted state object
    assert [e["n"] for e in done["removed"]] == [3] and done["unproven"] == []
    assert sorted(e["n"] for e in done["still_there"]) == [1, 2]
    rec = _record(svc, run)
    assert [(c["n"], c["state"], c.get("tf_dir"), c.get("unproven")) for c in rec["created"]] == [
        (1, "live", DIR, None), (2, "live", DIR, None), (3, "removed", DIR, None)]
    # the state is restored: the run still holds both from Terraform, so their destroy passes the plan check
    cred = run_op(svc, uid, "credential", run=run, resources=[ROLE_T], data=[])
    assert cred["recorded"] == sorted(ids[:2])
    destroy = _plan(*[_resource(ROLE_T, "%s-r%d" % (PROJECT, n), rid, tags=None, actions=("delete",))
                      for n, rid in enumerate(ids[:2])], kind="destroy")
    assert labterraform.plan_check(destroy, PROJECT, cred["recorded"], TYPES, destroy=True) == []
    _applied(svc, uid, run, ids[:2])
    for rid in ids[:2]:
        fake.store.pop(_path(rid))
    gone = _applied(svc, uid, run, [], step="destroyed")
    assert sorted(e["n"] for e in gone["removed"]) == [1, 2] and gone["unproven"] == []
    assert len(_record(svc, run)["created"]) == 3


def test_a_restored_state_revives_an_unproven_record_once_and_the_end_deletes_it_once(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    ids = _ids(2, 0xe10)
    _applied(svc, uid, run, ids)
    for rid in ids:
        fake.store[_path(rid)] = {"role": {"id": rid}}
    # an earlier report left both removed and unproven (a destroy whose reads still answered)
    done = _applied(svc, uid, run, [], step="destroyed")
    assert len(done["unproven"]) == 2
    _applied(svc, uid, run, ids)                                # the restored state reported again
    rec = _record(svc, run)
    assert [(c["n"], c["state"], c.get("unproven"), c.get("tf_dir")) for c in rec["created"]] == [
        (1, "live", None, DIR), (2, "live", None, DIR)]
    assert run_op(svc, uid, "credential", run=run, resources=[ROLE_T], data=[])["recorded"] == sorted(ids)
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and sorted(fake.deleted) == sorted(_path(r) for r in ids), (ended, fake.deleted)


# ---------------------------------------------------------------- fix 2 (b): clear takes a stale Terraform record


def test_clear_takes_off_a_terraform_record_deleted_outside_terraform(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    ids = _ids(3, 0xe20)
    _applied(svc, uid, run, ids)
    for rid in ids[1:]:
        fake.store[_path(rid)] = {"role": {"id": rid}}
    _applied(svc, uid, run, ids[1:], step="destroyed")         # #1 left the state, its read answered 404
    fake.store.pop(_path(ids[1]))                               # #2 deleted by its id, its record still live
    rec = _record(svc, run)
    assert [(c["state"], bool(c.get("unproven"))) for c in rec["created"]] == [
        ("removed", False), ("live", False), ("live", False)]
    done = run_op(svc, uid, "clear", run=run, item="2", id=ids[1])
    assert done["ok"] and done["cleared"] == [{"n": 2, "label": "terraform iam custom-roles", "id": ids[1]}], done
    c = _record(svc, run)["created"][1]
    assert c["state"] == "removed" and c["cleared"]["id"] == ids[1] and c["tf_id"] == ids[1]
    assert run_op(svc, uid, "credential", run=run, resources=[ROLE_T], data=[])["recorded"] == [ids[2]]
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and fake.deleted == [_path(ids[2])], (ended, fake.deleted)


def test_clear_takes_a_removed_unproven_terraform_record_once_its_read_answers_404(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    rid = _ids(1, 0xe30)[0]
    _applied(svc, uid, run, [rid])
    fake.store[_path(rid)] = {"role": {"id": rid}}
    assert _applied(svc, uid, run, [], step="destroyed")["unproven"]
    fake.store.pop(_path(rid))
    assert run_op(svc, uid, "clear", run=run, item="1", id=rid)["ok"]
    c = _record(svc, run)["created"][0]
    assert c["state"] == "removed" and not c.get("unproven") and c["cleared"]["id"] == rid


def test_clear_refuses_a_terraform_record_whose_read_still_answers_or_another_id(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    ids = _ids(2, 0xe40)
    _applied(svc, uid, run, ids)
    fake.store[_path(ids[0])] = {"role": {"id": ids[0]}}
    done = run_op(svc, uid, "clear", run=run, item="1", id=ids[0])
    assert not done["ok"] and "still there" in done["error"], done
    wrong = run_op(svc, uid, "clear", run=run, item="1", id=ids[1])
    assert not wrong["ok"] and "give that id" in wrong["error"], wrong
    assert [c["state"] for c in _record(svc, run)["created"]] == ["live", "live"]
    fake.deleted.clear()
    assert run_op(svc, uid, "end")["ok"] and fake.deleted == [_path(ids[0])]
