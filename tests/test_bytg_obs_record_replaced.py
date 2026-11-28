"""A job record replaced while a reader holds it open is read again, never skipped (C-424, flaky obs put test).

The worker saves a record with os.replace. A status reader that opened the old inode just before the swap
sees st_nlink 0 on its descriptor. Before the fix the reader called that an unsafe record, load_jobs skipped
it and the status found no job. The tests run the swap between open and fstat, so the race is certain.

The same test failed a second way: the status settles a snapshot taken without the lock, and a worker that
saved done and left the live table in between had its done record overwritten as interrupted. Both
end-to-end tests of tests/test_bytg_run_log_place.py that wait for done hit these two paths: the late file
test (check C-424) and the put and get test (check C-428, interrupted instead of done)."""

from __future__ import annotations

import os
import threading
from types import SimpleNamespace

from awb.tcp import labobs

PROJECT = "tcp-ab2c"
JOB = "obs-20261128-120000-abcd"


def _job(**changes):
    return dict({"id": JOB, "project": PROJECT, "run": "run-20261128-120000-abcd", "tenant": "test-10491",
                 "region": "eu-de", "action": "put", "bucket": PROJECT + "-lab-1", "key": "images/disk.vhdx",
                 "state": "running", "size": 4, "done": 0, "etags": {}, "file": {}}, **changes)


def _swap_on_first_fstat(monkeypatch, action):
    """Run action once, right after the reader opened the file and before it checks the descriptor."""
    real = os.fstat
    fired = []

    def fstat(fd):
        if not fired:
            fired.append(True)
            action()
        return real(fd)

    monkeypatch.setattr(labobs.os, "fstat", fstat)
    return fired


def test_bytg_a_record_replaced_after_open_is_read_again(tmp_path, monkeypatch):
    p = SimpleNamespace(vault=tmp_path / "vault")
    labobs.save_job(p, _job())
    fired = _swap_on_first_fstat(monkeypatch, lambda: labobs.save_job(p, _job(state="done", done=4)))
    jobs = labobs.load_jobs(p)
    assert fired
    assert [(j["id"], j["state"], j["done"]) for j in jobs] == [(JOB, "done", 4)]


def test_bytg_a_record_removed_after_open_is_left_out_quietly(tmp_path, monkeypatch):
    p = SimpleNamespace(vault=tmp_path / "vault")
    labobs.save_job(p, _job())
    path = labobs.jobs_dir(p) / (JOB + ".json")
    fired = _swap_on_first_fstat(monkeypatch, path.unlink)
    assert labobs.load_jobs(p) == [] and fired


def test_bytg_a_hard_linked_record_stays_refused(tmp_path):
    p = SimpleNamespace(vault=tmp_path / "vault")
    labobs.save_job(p, _job())
    path = labobs.jobs_dir(p) / (JOB + ".json")
    os.link(path, tmp_path / "second-link")
    assert labobs.load_jobs(p) == []


def test_bytg_a_record_replaced_on_every_read_gives_up(tmp_path, monkeypatch):
    p = SimpleNamespace(vault=tmp_path / "vault")
    labobs.save_job(p, _job())
    real = os.fstat
    calls = []

    def fstat(fd):
        calls.append(fd)
        labobs.save_job(p, _job(done=len(calls) % 4))
        return real(fd)

    monkeypatch.setattr(labobs.os, "fstat", fstat)
    assert labobs.load_jobs(p) == []
    assert len(calls) == labobs.REPLACED_RETRIES


def test_bytg_the_vendor_host_list_replaced_after_open_is_read_again(tmp_path, monkeypatch):
    path = tmp_path / "rules" / "vendor-hosts.txt"
    path.parent.mkdir()
    path.write_text("old.example.com\n", encoding="utf-8")

    def replace():
        new = path.with_name("new.tmp")
        new.write_text("new.example.com\nportal portal.example.com\n", encoding="utf-8")
        os.replace(new, path)

    fired = _swap_on_first_fstat(monkeypatch, replace)
    assert labobs.vendor_hosts(path) == (["new.example.com"], ["portal.example.com"]) and fired


def test_bytg_a_job_that_ended_after_the_snapshot_keeps_its_end_state(tmp_path):
    p = SimpleNamespace(vault=tmp_path / "vault")
    svc = SimpleNamespace(obs_jobs=SimpleNamespace(lock=threading.Lock(), live={}))
    labobs.save_job(p, _job(pid=os.getpid()))
    [snapshot] = labobs.load_jobs(p)
    labobs.save_job(p, _job(pid=os.getpid(), state="done", done=4))
    assert labobs._settle(svc, p, snapshot)["state"] == "done"
    assert [j["state"] for j in labobs.load_jobs(p)] == ["done"]


def test_bytg_a_job_no_worker_runs_is_still_settled_as_interrupted(tmp_path):
    p = SimpleNamespace(vault=tmp_path / "vault")
    svc = SimpleNamespace(obs_jobs=SimpleNamespace(lock=threading.Lock(), live={}))
    labobs.save_job(p, _job(pid=os.getpid()))
    [snapshot] = labobs.load_jobs(p)
    assert labobs._settle(svc, p, snapshot)["state"] == "interrupted"
    assert [j["state"] for j in labobs.load_jobs(p)] == ["interrupted"]
