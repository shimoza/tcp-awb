"""Ask 2026-12-15-tcp-bqxi-23: a lab run made an OBS bucket by a call and imported it into Terraform; the record of
the call became the record of Terraform. PUT ?object-lock, the probe object PUT, HEAD and DELETE of its version still
pass on such a bucket (the record keeps origin "call"), and the end empties it by version (labobs.worm_left) whether
the destroy left it or a state-rm took it out of the state. A bucket Terraform made from the start keeps the
refusal. The stand-in is the one of tests/test_lr_lab_runs.py; every name is invented.
"""
from __future__ import annotations

from awb.tcp import labadmin, labobs
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_bqxi_1215_worm import LOCK, _worm_store
from tests.test_lr_lab_runs import PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

BUCKET_T = "opentelekomcloud_obs_bucket"
UNTIL = "2099-01-01T00:00:00Z"


def _record(svc, run):  # noqa: F811
    return next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)


def _row(bucket, **attrs):
    return {"type": BUCKET_T, "id": bucket, "address": "%s.audit" % BUCKET_T, "attrs": dict({"bucket": bucket}, **attrs)}


def _call_bucket(svc, uid, bucket):  # noqa: F811
    """A run that made `bucket` and the object keep.txt in it by calls."""
    run = run_op(svc, uid, "start")["run"]
    assert lab_call(svc, uid, "PUT", "obs", "/" + bucket, run)["created"] == ["obs bucket"]
    assert lab_call(svc, uid, "PUT", "obs", "/%s/keep.txt" % bucket, run, body="x")["created"] == ["obs object"]
    return run


def _imported(svc, uid, run, bucket, folder="terraform/audit", **attrs):  # noqa: F811
    assert run_op(svc, uid, "terraform", run=run, step="applied", dir=folder, resources=[_row(bucket, **attrs)])["ok"]
    c = next(c for c in _record(svc, run)["created"] if c.get("tf_id") == bucket)
    assert c["label"] == "terraform obs bucket" and c["tf_dir"] == folder
    return c


def _ends_with_worm_left(svc, uid, fake, monkeypatch, bucket):  # noqa: F811
    seen = _worm_store(monkeypatch, bucket, [("keep.txt", "v1", False)], {"v1": UNTIL[:-1] + ".000Z"})
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"], ended
    left = {f["name"]: f["error"] for f in ended["failed"]}
    assert left["keep.txt"] == labobs.WORM_OBJECT_LINE % UNTIL
    assert any(e == labobs.WORM_BUCKET_LINE % UNTIL for e in left.values()), left
    assert ("DELETE", "/%s/keep.txt" % bucket, {"versionId": "v1"}) in seen
    assert fake.deleted == []                   # no plain delete of the bucket that holds a retained version
    record = next(r for r in labadmin.load_runs(svc.paths_fn()) if r["state"] == "ended")
    c = next(c for c in record["created"] if c.get("tf_id") == bucket)
    assert (c["state"], c["retain_until"], c.get("kept_word")) == ("left", UNTIL, None)


def test_object_lock_and_the_probe_pass_on_an_imported_bucket_of_a_call(session, fake, monkeypatch):  # noqa: F811
    svc, uid = session
    bucket = "audit-worm-23a"           # not named after the project: only the record of the run lets it pass
    run = _call_bucket(svc, uid, bucket)
    c = _imported(svc, uid, run, bucket)
    assert c["origin"] == "call"
    put = lab_call(svc, uid, "PUT", "obs", "/" + bucket, run, query={"object-lock": ""}, body=LOCK)
    assert put["ok"] and put["status"] == 201, put
    probe = "/%s/probe.txt" % bucket
    assert lab_call(svc, uid, "PUT", "obs", probe, run, body="x")["ok"]
    assert lab_call(svc, uid, "HEAD", "obs", probe, run, query={"versionId": "v9"})["ok"]
    assert lab_call(svc, uid, "DELETE", "obs", probe, run, query={"versionId": "v9"})["ok"]
    c = next(c for c in _record(svc, run)["created"] if c.get("tf_id") == bucket)
    assert c["worm"] is True and "kept_word" not in c
    # the destroy failed (a retained version): the state still holds the bucket, the end deletes by REST
    assert run_op(svc, uid, "terraform", run=run, step="destroyed", dir="terraform/audit",
                  resources=[_row(bucket, worm="true")])["ok"]
    _ends_with_worm_left(svc, uid, fake, monkeypatch, bucket)


def test_an_import_of_a_worm_bucket_of_a_call_keeps_the_end_by_version(session, fake, monkeypatch):  # noqa: F811
    svc, uid = session
    bucket = "%s-worm-23b" % PROJECT
    run = _call_bucket(svc, uid, bucket)
    assert lab_call(svc, uid, "PUT", "obs", "/" + bucket, run, query={"object-lock": ""}, body=LOCK)["ok"]
    c = _imported(svc, uid, run, bucket, worm="true")
    # the Terraform rule of a WORM bucket that stays (labtf.TF_KEPT) is not the rule of a bucket of a call
    assert c["worm"] is True and "kept_word" not in c and "kept_if" not in c
    _ends_with_worm_left(svc, uid, fake, monkeypatch, bucket)


def test_state_rm_object_lock_and_a_second_import_end_the_same_way(session, fake, monkeypatch):  # noqa: F811
    svc, uid = session
    bucket = "audit-worm-23c"
    run = _call_bucket(svc, uid, bucket)
    _imported(svc, uid, run, bucket)
    rm = run_op(svc, uid, "terraform", run=run, step="state-rm", dir="terraform/audit",
                address="%s.audit" % BUCKET_T, type=BUCKET_T, id=bucket)
    assert rm["ok"], rm
    put = lab_call(svc, uid, "PUT", "obs", "/" + bucket, run, query={"object-lock": ""}, body=LOCK)
    assert put["ok"], put
    c = _imported(svc, uid, run, bucket, folder="terraform/audit2", worm="true")
    assert c["origin"] == "call" and c["worm"] is True and "kept_word" not in c
    assert len([x for x in _record(svc, run)["created"] if x.get("tf_id") == bucket]) == 1
    _ends_with_worm_left(svc, uid, fake, monkeypatch, bucket)


def test_a_bucket_terraform_made_from_the_start_is_still_refused(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    bucket = "%s-worm-23d" % PROJECT
    assert run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/audit", resources=[_row(bucket)])["ok"]
    c = next(c for c in _record(svc, run)["created"] if c.get("tf_id") == bucket)
    assert c["label"] == "terraform obs bucket" and "origin" not in c
    answer = lab_call(svc, uid, "PUT", "obs", "/" + bucket, run, query={"object-lock": ""}, body=LOCK)
    assert not answer["ok"] and answer["error"] == labadmin.OBJECT_LOCK_LINE % bucket
    assert not labadmin.call_bucket(c)
