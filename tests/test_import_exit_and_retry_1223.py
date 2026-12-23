"""The return code and the retry of an import (bug hunt of 2026-12-23, I1 and I5).

1. `awb import CODE FILE` returned 0 after "files failed: 1, no copy". The command now returns 3, a code of its
   own beside 1 (a file withheld) and 2 (the import did not run). `importcmd.run` keeps its result: the timer job,
   the automatic redo and `awb start` count the failed files by LAST_FAILED, so no timer unit turns red.
2. A retry of file ids the import named does not hold ran nothing and read as a success: the timer job counted the
   file as imported and dropped its object from in/. It is a failure now, said in one line.
3. A retry over the imports of two stamps kept the failed files of the last stamp only."""
from __future__ import annotations

from awb import cli, importcmd, importfail
from tests.test_import import _files, _lines, owner_terminal, project  # noqa: F401  (fixtures)
from tests.test_import_failed_visible import _failed, _import, broken  # noqa: F401  (fixtures)


def test_the_command_returns_3_when_a_file_failed_and_run_keeps_its_result(home, project, broken, tmp_path,  # noqa: F811
                                                                           capsys, owner_terminal):  # noqa: F811
    folder = tmp_path / "a"
    folder.mkdir()
    _files(folder, 1)
    assert cli.main(["import", project.code, "--trusted", str(folder)]) == importcmd.EXIT_FAILED == 3
    assert "files failed: 1, no copy" in _lines(capsys)
    _import(home, project, tmp_path / "b", 1)          # the helper of the older tests: run() gives 0 as before
    assert len(importcmd.LAST_FAILED) == 1


def test_the_command_returns_0_when_every_file_came(home, project, tmp_path, capsys, owner_terminal):  # noqa: F811
    folder = tmp_path / "a"
    folder.mkdir()
    _files(folder, 1)
    assert cli.main(["import", project.code, "--trusted", str(folder)]) == 0


def test_a_retry_of_file_ids_the_import_does_not_hold_is_a_failure(home, project, broken, tmp_path, capsys):  # noqa: F811
    _import(home, project, tmp_path / "a", 1)
    (bad,) = _failed(home, project)
    capsys.readouterr()
    assert importcmd.run(home, project.code, [], redo=bad["stamp"], tty=False, auto=True, only=["F-ZZZZ"]) == 0
    assert importcmd.LAST_FAILED == ["F-ZZZZ"]
    assert "the import %s holds none of F-ZZZZ: nothing ran again" % bad["stamp"] in _lines(capsys)


def test_a_retry_over_two_stamps_keeps_the_failed_files_of_both(home, project, broken, tmp_path, capsys):  # noqa: F811
    _import(home, project, tmp_path / "a", 1)
    _import(home, project, tmp_path / "b", 1)
    rows = _failed(home, project)
    assert len(rows) == 2 and len({r["stamp"] for r in rows}) == 2
    fids = [r["file"] for r in rows]
    importcmd.run(home, project.code, [], tty=False, auto=True, retry=fids)
    assert sorted(importcmd.LAST_FAILED) == sorted(fids)
    assert len(importfail.open_failures(home, project.customer, project.code)) == 2
