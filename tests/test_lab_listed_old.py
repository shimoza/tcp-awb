"""One listed old resource in a lab run (dev ask 2026-12-09-tcp-j5sy-1): a bucket whose name does not carry the
project code may be listed, emptied and deleted only when the project's RESOURCES.md lists it and the run was opened
with --listed NAME and the owner's words (--owner-word). Everything goes into the run log and the run record.

The OBS is the stand-in of tests/test_lr_lab_runs.py. Every name and word here is invented.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from awb import config, labclient, labruns
from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import LAB, LAB2, PROJECT, fake, run_op, svc  # noqa: F401

OLD = "old-restore-bucket-91"
WORD = "go, delete 1-5"
HEAD = ("| handle | id | type | region | cost class | expiry | state | note |\n"
        "|---|---|---|---|---|---|---|---|\n")
ROW = "| obs-1 | %s | obs bucket | eu-de | - | - | live | made by the old project on tcp-10491 |\n" % OLD


@pytest.fixture
def project(svc, tmp_path, monkeypatch):  # noqa: F811
    folder = tmp_path / "projects" / PROJECT
    folder.mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n" % (PROJECT, PROJECT), encoding="utf-8")
    (folder / "RESOURCES.md").write_text("# Resources of %s\n\n%s%s" % (PROJECT, HEAD, ROW), encoding="utf-8")
    svc._project_row = lambda code: SimpleNamespace(code=code, kind="project", state="active", customer=None,
                                                    path=str(folder)) if code == PROJECT else None
    monkeypatch.chdir(folder)
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    return folder


def _old(fake):  # noqa: F811
    fake.store["/" + OLD] = {}
    fake.store["/%s/backup/a.bak" % OLD] = {}
    fake.store["/%s/backup/b.bak" % OLD] = {}


def test_lo_without_listing_the_old_bucket_stays_refused(project, fake, capsys):  # noqa: F811
    _old(fake)
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    with pytest.raises(labclient.LabClientError, match="reaches only a bucket named after the project"):
        labclient.call("GET", "obs", "/" + OLD)
    assert labclient.run_main(["end"]) == 0


def test_lo_listed_and_the_owner_word_allow_list_empty_delete_and_prove(project, fake, svc, capsys):  # noqa: F811
    _old(fake)
    assert labclient.run_main(["start", "--tenant", LAB, "--listed", OLD, "--owner-word", WORD]) == 0
    out = capsys.readouterr().out
    assert "listed old %s (row obs-1)" % OLD in out
    status, _h, _b = labclient.call("GET", "obs", "/" + OLD)
    assert status == 200
    for key in ("backup/a.bak", "backup/b.bak"):
        assert labclient.call("DELETE", "obs", "/%s/%s" % (OLD, key))[0] == 204
    with pytest.raises(labclient.LabClientError, match="list it, read it, empty it and delete it"):
        labclient.call("PUT", "obs", "/%s/new.txt" % OLD, body="x")
    with pytest.raises(labclient.LabClientError, match="give delete_listed=True"):
        labclient.call("DELETE", "obs", "/" + OLD)
    assert labclient.call("DELETE", "obs", "/" + OLD, delete_listed=True)[0] == 204
    assert "/" + OLD in fake.deleted and "/" + OLD not in fake.store
    run = labadmin.load_runs(svc.paths_fn())[0]
    assert run["listed_old"][0]["name"] == OLD and run["listed_old"][0]["owner_word"] == WORD
    assert run["listed_old"][0]["gone"] is True and run["listed_old"][0]["read"] == 404
    assert [g["handle"] for g in run["listed_removed"]] == ["obs-1"]
    text = (project / "RESOURCES.md").read_text(encoding="utf-8")
    assert "| obs-1 | %s | obs bucket | eu-de | - | - | deleted |" % OLD in text
    assert labclient.run_main(["end"]) == 0
    assert "removed  obs bucket obs-1" in capsys.readouterr().out
    log = next((project / "notes" / "lab-runs").glob("run-*.log")).read_text(encoding="utf-8")
    assert "listed old: %s (row obs-1 of RESOURCES.md)" % OLD in log and "owner's word: \"%s\"" % WORD in log
    assert "listed old %s: gone (the read after the delete answered 404)" % OLD in log
    assert "DELETE obs /%s/backup/a.bak" % OLD in log and "refused: refused: %s is an old resource" % OLD in log
    assert labruns.load_runs(svc.paths_fn())[0]["state"] == "ended"


def test_lo_a_copy_from_the_old_bucket_is_refused(project, fake):  # noqa: F811
    _old(fake)
    assert labclient.run_main(["start", "--tenant", LAB, "--listed", OLD, "--owner-word", WORD]) == 0
    with pytest.raises(labclient.LabClientError, match="is an old resource listed"):
        labclient.call("PUT", "obs", "/%s-copy/a.bak" % PROJECT,
                       headers={"x-obs-copy-source": "/%s/backup/a.bak" % OLD})
    assert "/%s/backup/a.bak" % OLD in fake.store


@pytest.mark.parametrize("extra,line", [
    ({"listed": [OLD]}, labadmin.LISTED_WORD_LINE),
    ({"listed": [OLD], "owner_word": "  "}, labadmin.LISTED_WORD_LINE),
    ({"listed": ["not-listed-bucket"], "owner_word": WORD},
     labadmin.LISTED_ROW_LINE % ("not-listed-bucket", PROJECT, "")),
    ({"listed": ["a", "b"], "owner_word": WORD}, labadmin.LISTED_NAME_LINE),
    ({"listed": [OLD] * 6, "owner_word": WORD}, labadmin.LISTED_NAME_LINE),
])
def test_lo_the_start_refuses_without_the_word_or_the_row(project, svc, extra, line):  # noqa: F811
    import os

    answer = run_op(svc, os.getuid(), "start", **extra)
    assert not answer["ok"] and answer["error"] == line
    assert labadmin.load_runs(svc.paths_fn()) == []


def test_lo_a_row_of_another_tenant_is_refused(project, svc):  # noqa: F811
    import os

    answer = run_op(svc, os.getuid(), "start", tenant=LAB2, listed=[OLD], owner_word=WORD)
    assert not answer["ok"] and answer["error"] == labadmin.LISTED_ROW_LINE % (OLD, PROJECT, " on %s" % LAB2)


def test_lo_the_client_takes_listed_and_the_word_together_only(project, capsys):
    assert labclient.run_main(["start", "--tenant", LAB, "--listed", OLD]) == 2
    assert "go together" in capsys.readouterr().err
    assert labclient.run_main(["start", "--tenant", LAB, "--owner-word", WORD]) == 2
