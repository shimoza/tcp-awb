"""The same file twice is harmless in `awb import` (awb/importdupes.py; tcp-6edq 2026-12-02: one PDF put into in/
twice became two file ids of the same size, and the redo output named imports nobody asked about).

A file is known by the sha256 of its content across every import of the project: a file that imported well gives
no new import and no new file id, a file whose import failed runs again under its file id, two files of one upload
are imported once. A redo prints one line per file and names another import only for a file really missing. The
timer's journal line and the intake log of the outbox count the duplicates. A real key service in threads and the
stand-in bucket of tests/obs_fake.py; invented names only."""
from __future__ import annotations

import re
import time

from awb import importauto, importcmd, importdupes, importfail, projects
from tests import fixtures as fx
from tests.test_bucket_keys import GOAL, ROOT, STORE, short_dir  # noqa: F401
from tests.test_import_auto import _base, own, owner_terminal, project, svc  # noqa: F401  (fixtures)
from tests.test_import_class_1202 import OTHER, TEXT, _copies, _log, _open, _put
from tests.test_import_failed_visible import broken  # noqa: F401  (fixture)

FID = re.compile(r"F-[A-Z2-7]{4}")
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}-\d{6}")


def _tick() -> None:
    """The next second: a private report is named by the second, and the timer fixtures stub time.sleep."""
    start = int(time.time())
    while int(time.time()) == start:
        pass


def _out(capsys) -> str:
    return "".join(capsys.readouterr())


def _dupe_rows(home, project) -> list[dict]:
    return [r for r in importfail.read(home, project.customer) if r["state"] == "duplicate"]


def _no_name(text: str) -> None:
    fx.assert_no_fixture_name(text, "the output of awb import")
    assert "scan" not in text and "renamed" not in text, "awb import printed a file name"


def test_the_timer_takes_a_file_put_again_under_another_name_once_and_drops_it(svc, own, home, project):
    _put(own, project, "scan.md", TEXT)
    assert importauto.run(home) == 0
    (fid,) = _copies(home, project)
    again = _put(own, project, "scan (1).md", TEXT)             # the same bytes under another name
    assert importauto.run(home) == 0
    assert _copies(home, project) == [fid], "a second file id for the same content"
    assert again not in own.objects, "the duplicate stayed in in/"
    assert not list(home.inbox.iterdir()), "the duplicate stayed in the vault inbox"
    line = _log(home)
    assert "0 file(s) imported" in line and "1 dropped from in/" in line
    assert "1 duplicate(s) by content not imported again (1 already in the project, 0 twice in one upload" in line
    assert "scan" not in line
    (row,) = _dupe_rows(home, project)
    assert row["file"] == fid and row["copy"] == "yes" and row["project"] == project.code
    assert importfail.open_failures(home, project.customer, project.code) == []


def test_a_plain_import_names_the_file_id_and_the_import_and_drops_it_from_in(svc, own, home, project, capsys):
    _put(own, project, "scan.md", TEXT)
    assert importcmd.run(home, project.code, []) == 0
    (fid,) = _copies(home, project)
    stamp = importcmd._imports(home, project.customer)[0][0]
    again = _put(own, project, "renamed.md", TEXT)
    capsys.readouterr()
    assert importcmd.run(home, project.code, []) == 0
    out = _out(capsys)
    assert "%s: already in the project as %s (import %s)" % (project.code, fid, stamp) in out
    assert "files taken" not in out, "an import ran for a duplicate"
    assert _copies(home, project) == [fid] and again not in own.objects
    assert len(importcmd._imports(home, project.customer)) == 1
    _no_name(out)


def test_a_file_of_the_command_line_with_known_content_is_left_out_and_never_deleted(svc, own, home, project,
                                                                                      tmp_path, capsys):
    first = tmp_path / "a.md"
    first.write_bytes(TEXT)
    assert importcmd.run(home, project.code, [first]) == 0
    (fid,) = _copies(home, project)
    second = tmp_path / "b.md"
    second.write_bytes(TEXT)
    capsys.readouterr()
    assert importcmd.run(home, project.code, [second]) == 0
    assert "already in the project as %s" % fid in _out(capsys)
    assert second.read_bytes() == TEXT and _copies(home, project) == [fid]


def test_a_duplicate_of_a_failed_file_runs_again_under_its_file_id(svc, own, home, project, broken, capsys):
    _put(own, project, "scan.md", TEXT)
    assert importauto.run(home) == 0
    (bad,) = _open(home, project)
    assert _copies(home, project) == []
    broken()                                                     # the cause is fixed
    again = _put(own, project, "scan-new.md", TEXT)              # he uploads the same file under a new name
    assert importauto.run(home) == 0
    assert _copies(home, project) == [bad["file"]], "not under the file id of the failed import"
    assert _open(home, project) == [] and again not in own.objects
    line = _log(home)
    assert "1 file(s) imported" in line and "0 failed" in line
    assert "1 of a failed file run again from the vault" in line
    assert len({FID.search(l).group(0) for l in (home.outbox / project.customer / "intake-log.md")
               .read_text(encoding="utf-8").splitlines() if l.startswith("| 2")}) == 1


def test_a_duplicate_of_a_failed_file_in_a_plain_import_says_so(svc, own, home, project, broken, tmp_path, capsys):
    first = tmp_path / "a.md"
    first.write_bytes(TEXT)
    assert importcmd.run(home, project.code, [first]) == 0
    (bad,) = _open(home, project)
    broken()
    _put(own, project, "other-name.md", TEXT)
    capsys.readouterr()
    assert importcmd.run(home, project.code, []) == 0
    out = _out(capsys)
    assert ("the same content as %s, whose import %s failed: it runs again from the vault under %s"
            % (bad["file"], bad["stamp"], bad["file"])) in out
    assert _copies(home, project) == [bad["file"]]


def test_two_identical_files_in_one_upload_are_imported_once(svc, own, home, project, capsys):
    _put(own, project, "scan.md", TEXT)
    _put(own, project, "scan (2).md", TEXT)
    _put(own, project, "other.md", OTHER)
    assert importcmd.run(home, project.code, []) == 0
    out = _out(capsys)
    copies = _copies(home, project)
    assert len(copies) == 2 and "files taken: 2" in out
    (line,) = [l for l in out.splitlines() if "second file of this upload" in l]
    fid = FID.search(line).group(0)
    assert fid in copies and line == ("%s: a second file of this upload has the same content as %s and was not "
                                      "imported twice" % (project.code, fid))
    (row,) = _dupe_rows(home, project)
    assert row["file"] == fid
    _no_name(out)


def test_the_timer_counts_two_identical_files_of_one_upload(svc, own, home, project):
    _put(own, project, "scan.md", TEXT)
    _put(own, project, "scan (2).md", TEXT)
    assert importauto.run(home) == 0
    left = [k for k in own.objects if "/in/" in k and not k.endswith(("/", ".keep"))]
    assert len(_copies(home, project)) == 1 and not left
    line = _log(home)
    assert "1 file(s) imported" in line and "2 dropped from in/" in line
    assert "1 duplicate(s) by content not imported again (0 already in the project, 1 twice in one upload" in line


def test_an_import_made_before_the_index_is_hashed_once_from_the_vault(svc, own, home, project, capsys):
    _put(own, project, "scan.md", TEXT)
    assert importcmd.run(home, project.code, []) == 0
    (fid,) = _copies(home, project)
    (home.vault / importdupes.INDEX).unlink()                    # the import of before this change
    _put(own, project, "scan again.md", TEXT)
    capsys.readouterr()
    assert importcmd.run(home, project.code, []) == 0
    assert "already in the project as %s" % fid in _out(capsys)
    assert importdupes.indexed(home, project.code) and _copies(home, project) == [fid]
    assert (home.vault / importdupes.INDEX).stat().st_mode & 0o777 == 0o600


def test_the_same_content_in_another_project_is_imported_there(svc, own, home, project, register_path, tmp_path,
                                                               monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    lab = projects.spawn(home, "lab", GOAL, None, register_path)
    a, b = tmp_path / "a.md", tmp_path / "b.md"
    a.write_bytes(TEXT)
    b.write_bytes(TEXT)
    assert importcmd.run(home, project.code, [a]) == 0
    assert importcmd.run(home, lab.code, [b]) == 0
    assert len(list((home.outbox / lab.code).glob("F-*.md"))) == 1


def test_a_redo_prints_one_line_per_file_and_no_other_import(svc, own, home, project, tmp_path, capsys):
    first = tmp_path / "first"
    first.mkdir()
    (first / "a.md").write_bytes(TEXT)
    (first / "b.md").write_bytes(OTHER)
    assert importcmd.run(home, project.code, list(first.iterdir())) == 0
    _tick()
    later = tmp_path / "later.md"
    later.write_bytes(b"A third note without any name.\n")
    assert importcmd.run(home, project.code, [later]) == 0
    newest = importcmd._imports(home, project.customer)[0]
    _tick()
    capsys.readouterr()
    assert importcmd.run(home, project.code, [], redo=True) == 0
    out = capsys.readouterr().out
    assert "redo of the import %s: 1 file(s)\n" % newest[0] in out
    assert "earlier import" not in out and "missing" not in out and "kept the earlier report" not in out
    (fid,) = [f for f, _ in newest[1]]
    assert re.search(r"^%s: \w[\w -]*, copy replaced$" % fid, out, re.M)
    _no_name(out)


def test_a_redo_names_another_import_only_for_a_file_really_missing(svc, own, home, project, broken, tmp_path,
                                                                    capsys):
    a = tmp_path / "a.md"
    a.write_bytes(TEXT)
    assert importcmd.run(home, project.code, [a]) == 0
    (bad,) = _open(home, project)
    broken()
    _tick()
    b = tmp_path / "b.md"
    b.write_bytes(OTHER)
    assert importcmd.run(home, project.code, [b]) == 0
    _tick()
    capsys.readouterr()
    assert importcmd.run(home, project.code, [], redo=True) == 0
    out = capsys.readouterr().out
    assert "; %s missing, no copy: --redo %s takes it" % (bad["file"], bad["stamp"]) in out
