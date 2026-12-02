"""The class behind the import errors of 2026-11-29 to 2026-12-02: every path where an import, a redo, a take or
the timer could lose, skip or hide a file of in/ without a word.

- tcp-bytg ask 2026-11-30-14: a second file put under the name of the first was deleted by the drop of the first.
  The drop names the etag of the bytes the vault holds; another file under that name stays for the next run.
- tcp-6edq 2026-12-02: the same files put into in/ again after a failed import were "known" and skipped without a
  word. Their file ids run again from the vault; a known file that imported well is counted in one line.
- a file of in/ that cannot be downloaded no longer strands the ones that came down in the vault inbox;
- a file the fetch of one project left in the vault inbox is never taken by the import of another project;
- the take names the file ids of the redo copies that are unchanged.

A real key service in threads and the stand-in bucket of tests/obs_fake.py; invented names only."""
from __future__ import annotations

from pathlib import Path

import pytest

from awb import bucket, cli, importauto, importcmd, importfail, obs, projects, rulesync
from awb.tcp import keys
from tests import fixtures as fx
from tests.test_bucket_keys import GOAL, ROOT, STORE, short_dir  # noqa: F401
from tests.test_import_auto import _base, own, owner_terminal, project, svc  # noqa: F401  (fixtures)
from tests.test_import_failed_visible import broken  # noqa: F401  (fixture)

TEXT = ("The pilot ran with %s.\n" % fx.PLANTED_CANDIDATE).encode()
OTHER = ("A second note on %s, another file.\n" % fx.PLANTED_CANDIDATE).encode()


def _log(home) -> str:
    return (home.vault / importauto.LOG_NAME).read_text(encoding="utf-8").splitlines()[-1]


def _copies(home, project) -> list[str]:
    return sorted(f.stem for f in (home.outbox / project.customer).glob("F-*.md"))


def _open(home, project) -> list[dict]:
    return importfail.open_failures(home, project.customer, project.code)


def _put(own, project, name: str, data: bytes) -> str:
    key = _base(project) + "in/" + name
    own.objects[key] = data
    return key


# --------------------------------------------------------------------------- the drop names its bytes


def test_the_key_service_drops_only_the_bytes_the_vault_holds(svc, own, home, project):
    import hashlib

    key = _put(own, project, "a.md", b"first")
    first = hashlib.md5(b"first").hexdigest()
    own.objects[key] = b"second, put under the same name"
    assert bucket.client().drop_in(key, first) is False
    assert own.objects[key] == b"second, put under the same name"
    assert bucket.client().drop_in(key, hashlib.md5(own.objects[key]).hexdigest()) is True
    assert key not in own.objects
    assert bucket.client().drop_in(key, first) is True           # gone already: nothing to keep
    assert keys.request(svc.admin_path, {"op": "bucket_drop_in", "key": key, "etag": "no etag!"})["ok"] is False


def test_a_second_file_put_under_the_same_name_during_the_import_is_not_deleted(svc, own, home, project,
                                                                               monkeypatch):
    key = _put(own, project, "transcript.md", TEXT)
    real = importcmd.run

    def run(*args, **kwargs):
        out = real(*args, **kwargs)
        own.objects[key] = OTHER                                 # he puts the second transcript while the first runs
        return out

    monkeypatch.setattr(importcmd, "run", run)
    assert importauto.run(home) == 0
    assert own.objects.get(key) == OTHER, "the drop of the first file deleted the second one"
    assert "1 changed in in/ since the fetch and kept for the next run" in _log(home)
    assert len(_copies(home, project)) == 1
    monkeypatch.setattr(importcmd, "run", real)
    assert importauto.run(home) == 0
    assert key not in own.objects and len(_copies(home, project)) == 2
    assert "1 file(s) imported" in _log(home) and "1 dropped from in/" in _log(home)


# --------------------------------------------------------------------------- the same file put again


def test_a_failed_file_put_again_runs_again_under_its_file_id(svc, own, home, project, broken):
    key = _put(own, project, "scan.md", TEXT)
    assert importauto.run(home) == 0
    (bad,) = _open(home, project)
    assert key not in own.objects and _copies(home, project) == []
    assert "0 file(s) imported" in _log(home) and "1 failed, originals in the vault" in _log(home)
    broken()                                                     # the cause is fixed
    own.objects[key] = TEXT                                      # and he puts the same file again
    assert importauto.run(home) == 0
    line = _log(home)
    assert "1 put again after a failed import and run again from the vault" in line
    assert "1 file(s) imported" in line and "0 failed" in line and "scan" not in line
    assert _copies(home, project) == [bad["file"]]              # the copy carries the file id of the first import
    assert _open(home, project) == [] and key not in own.objects
    assert bucket.failed_objects(home) == {}
    assert len([f for f in (home.originals / project.customer).iterdir() if f.is_file()]) == 1


def test_a_file_put_again_while_the_cause_stays_is_named_again_and_never_loops(svc, own, home, project, broken):
    key = _put(own, project, "scan.md", TEXT)
    assert importauto.run(home) == 0
    (bad,) = _open(home, project)
    own.objects[key] = TEXT
    assert importauto.run(home) == 0
    (again,) = _open(home, project)
    assert again["file"] == bad["file"]
    assert "1 failed, originals in the vault (%s: awb import CODE --redo-list)" % project.code in _log(home)
    assert key not in own.objects                                # the original is in the vault: no loop of the timer
    assert importauto.run(home) == 0
    assert " 0 failed" in _log(home) and "put again" not in _log(home)


def test_awb_import_names_a_known_failed_file_and_runs_it_again(svc, own, home, project, broken, capsys):
    key = _put(own, project, "scan.md", TEXT)
    assert importcmd.run(home, project.code, []) == 0            # his terminal: nothing is dropped from in/
    (bad,) = _open(home, project)
    assert key in own.objects
    capsys.readouterr()
    assert importcmd.run(home, project.code, []) == 0            # the same file is still there, the cause too
    out = "".join(capsys.readouterr())
    assert "1 file(s) in in/ were put again after their import failed (%s)" % bad["file"] in out
    assert "no new file" not in out
    (again,) = _open(home, project)
    assert "awb import %s --redo %s" % (project.code, again["stamp"]) in out and "scan" not in out
    broken()
    capsys.readouterr()
    assert importcmd.run(home, project.code, []) == 0
    assert _copies(home, project) == [bad["file"]] and _open(home, project) == []
    capsys.readouterr()
    assert importcmd.run(home, project.code, []) == 0            # now it is a known file that imported well
    out = "".join(capsys.readouterr())
    assert "1 file(s) in in/ were imported before (the same name and content) and are not taken again" in out
    assert "put again" not in out


def test_a_new_file_under_the_name_of_a_failed_one_closes_the_failure(svc, own, home, project, broken, capsys):
    key = _put(own, project, "scan.md", TEXT)
    assert importauto.run(home) == 0
    (bad,) = _open(home, project)
    broken()
    own.objects[key] = OTHER                                     # saved again: other bytes under the same name
    capsys.readouterr()
    assert importcmd.run(home, project.code, []) == 0
    out = "".join(capsys.readouterr())
    (new,) = _copies(home, project)
    assert new != bad["file"] and "replaced: %s by the new file of the same name %s" % (bad["file"], new) in out
    assert _open(home, project) == [] and bucket.failed_objects(home) == {}


# --------------------------------------------------------------------------- nothing stranded in the vault inbox


class _Stub:
    """A bucket client whose second file cannot be downloaded."""

    def __init__(self, folder: str, objects: dict[str, bytes], broken_key: str):
        self.folder, self.objects, self.broken_key = folder, objects, broken_key

    def list(self, prefix="", delimiter="", page=0):
        import hashlib

        return obs.Listing([(k, len(v), hashlib.md5(v).hexdigest()) for k, v in sorted(self.objects.items())], [])

    def get(self, key, to, if_match=None):
        if key == self.broken_key:
            raise obs.OBSError("HTTP 500")
        Path(to).write_bytes(self.objects[key])
        return to


def test_a_file_that_cannot_be_downloaded_does_not_strand_the_others(home, project, monkeypatch):
    base = _base(project)
    c = _Stub(base, {base + "in/a.md": TEXT, base + "in/b.md": OTHER}, base + "in/b.md")
    monkeypatch.setattr(bucket, "find_folder", lambda client, code: base)
    got = bucket.fetch(home, c, project.code)
    assert [f.name for f in got["files"]] == ["a.md"] and got["keys"] == [base + "in/a.md"]
    assert got["get_errors"] == 1 and len(got["etags"]) == 1
    assert (base + "in/b.md") not in {k for k, _ in bucket.pulled(home)}     # the next fetch tries it again
    c.broken_key = base + "in/a.md"
    for f in got["files"]:
        f.unlink()
    with pytest.raises(obs.OBSError):                            # nothing came down: the error is not swallowed
        bucket.fetch(home, _Stub(base, {base + "in/c.md": TEXT}, base + "in/c.md"), project.code)


def test_the_timer_imports_what_came_down_and_counts_the_file_that_did_not(home, project, monkeypatch):
    base = _base(project)
    c = _Stub(base, {base + "in/a.md": TEXT, base + "in/b.md": OTHER}, base + "in/b.md")
    c.drop_in = lambda key, etag=None: c.objects.pop(key, None) is not None or True
    monkeypatch.setattr(bucket, "find_folder", lambda client, code: base)
    assert importauto.run(home, client=c) == 2
    line = _log(home)
    assert "1 file(s) imported" in line and "%s fetch 1 file(s) not downloaded" % project.code in line
    assert len(_copies(home, project)) == 1 and list(c.objects) == [base + "in/b.md"]
    assert not [f for f in home.inbox.iterdir() if f.is_file()]


def test_the_import_of_another_project_never_takes_a_file_fetched_for_this_one(svc, own, home, project,
                                                                              register_path, capsys):
    other = projects.spawn(home, "lab", GOAL, None, register_path)
    _put(own, project, "note.md", TEXT)
    got = bucket.fetch(home, bucket.client(), project.code)      # fetched, and the import did not run (it broke)
    (left,) = got["files"]
    assert bucket.inbox_origin(home) == {left.name: project.code}
    capsys.readouterr()
    assert importcmd.run(home, other.code, []) == 0
    out = "".join(capsys.readouterr())
    assert left.exists() and not list((home.outbox / other.code).glob("F-*.md")) if (home.outbox / other.code).is_dir() \
        else left.exists()
    assert "1 file(s) of the vault inbox came from in/ of %s and stay there" % project.code in out
    assert importcmd.run(home, project.code, []) == 0            # its own project takes it from the vault inbox
    assert not left.exists() and len(_copies(home, project)) == 1
    mine = home.inbox / "own.md"                                 # a file he put into the vault inbox himself
    mine.write_bytes(OTHER)
    assert bucket.inbox_origin(home) == {}
    assert importcmd.run(home, other.code, []) == 0 and not mine.exists()


# --------------------------------------------------------------------------- the take


def test_the_take_names_the_file_ids_of_unchanged_redo_copies(home, project, monkeypatch, capsys):
    """tcp-bj3o ask 2026-11-29-1: 11 replaced copies left the outbox as "unchanged" and nobody could say which."""
    monkeypatch.chdir(project.path)
    box = home.outbox / project.customer
    box.mkdir(parents=True, exist_ok=True)
    (Path(project.path) / "input").mkdir(exist_ok=True)
    for fid in ("F-HHHH", "F-JJJJ"):
        (Path(project.path) / "input" / (fid + ".md")).write_text("same\n", encoding="utf-8")
        (box / (fid + ".md")).write_text("same\n", encoding="utf-8")
    rulesync.post_input(home, project.customer, project.code, ["F-HHHH", "F-JJJJ"], replaced=True)
    assert cli.main(["inbox", "take", "--outbox"]) == 0
    out = capsys.readouterr().out
    assert "2 copy(ies) of awb import --redo unchanged (F-HHHH, F-JJJJ): input/ holds the same bytes" in out
