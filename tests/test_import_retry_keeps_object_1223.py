"""The timer job and a retry that finds no row (bug hunt of 2026-12-23, I1). A file put into in/ again after its
import failed runs again from the vault under its file id. When the import named for it held no row of that file
(the report of another import under the same stamp), nothing ran, the journal line said "1 file(s) imported ... 0
failed" and the object was dropped from in/. Nothing ran is a failure now, and the object stays in in/. Also here:
a redo is compared with the report of its own import, and its lines say what happened to each copy."""
from __future__ import annotations

from pathlib import Path

from awb import importauto, importcmd
from tests.test_bucket_keys import GOAL, ROOT, STORE, short_dir  # noqa: F401
from tests.test_import_auto import _base, own, owner_terminal, project, svc  # noqa: F401  (fixtures)
from tests.test_import_class_1202 import TEXT, _copies, _log, _open, _put
from tests.test_import_dupes import _out, _tick
from tests.test_import_failed_visible import broken  # noqa: F401  (fixture)


def test_a_retry_that_finds_no_row_is_a_failure_and_the_object_stays(svc, own, home, project, broken,  # noqa: F811
                                                                    monkeypatch, capsys):
    _put(own, project, "scan.md", TEXT)
    assert importauto.run(home) == 0
    (bad,) = _open(home, project)
    broken()                                                     # the cause is fixed
    again = _put(own, project, "scan-new.md", TEXT)
    # the import of that stamp holds another file: what two reports of one second led to
    monkeypatch.setattr(importcmd, "_last_report", lambda p, cust, n=1: ([("F-ZZZZ", Path("/nowhere"))], {}))
    assert importauto.run(home) == 0
    assert again in own.objects, "the object left in/ though nothing ran"
    assert _copies(home, project) == [] and [r["file"] for r in _open(home, project)] == [bad["file"]]
    line = _log(home)
    assert "0 file(s) imported" in line and "1 failed" in line
    assert importcmd.NOT_FOUND == [bad["file"]] and importcmd.LAST_FAILED == [bad["file"]]


def test_a_redo_is_compared_with_the_report_of_its_own_import(svc, own, home, project, tmp_path, capsys):  # noqa: F811
    first = tmp_path / "a.md"
    first.write_bytes(TEXT)
    assert importcmd.run(home, project.code, [first]) == 0
    old = importcmd._imports(home, project.customer)[0][0]
    _tick()
    second = tmp_path / "b.md"
    second.write_bytes(b"Another note about the storage of the second site.\n")
    assert importcmd.run(home, project.code, [second]) == 0
    newest = importcmd._imports(home, project.customer)[0][0]
    assert newest != old
    _tick()
    capsys.readouterr()
    assert importcmd.run(home, project.code, [], redo=old) == 0
    out = _out(capsys)
    assert "compared with the report of %s:" % old in out and "compared with the report of %s:" % newest not in out


def test_the_lines_of_a_redo_that_fails_say_it_once(svc, own, home, project, broken, tmp_path, capsys):  # noqa: F811
    first = tmp_path / "a.md"
    first.write_bytes(TEXT)
    assert importcmd.run(home, project.code, [first]) == 0
    (bad,) = _open(home, project)
    _tick()
    capsys.readouterr()
    assert importcmd.run(home, project.code, [], redo=bad["stamp"], tty=False, auto=True, only=[bad["file"]]) == 0
    out = _out(capsys)
    assert "redo of the import %s: 1 of its 1 file(s)" % bad["stamp"] in out
    assert "%s: failed, no copy\n" % bad["file"] in out and "failed, failed" not in out
