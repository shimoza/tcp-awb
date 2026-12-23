"""A held picture is held, not failed (bug hunt of 2026-12-23, I2). A file that is one picture of its own is kept
on the vault side until the owner releases it; its row of the intake log said "unreadable" with no copy, and every
reader of the log took it for a failed import: the same picture put again "ran again from the vault" and replaced
the public report with a one-file report, and each redo of another import named it as missing. Its row stays
as it is (the owner still reviews the original); the file ids with a picture held are read from the vault side
and are neither run again nor named as missing. Every picture is generated (tests/test_images.py)."""
from __future__ import annotations

import time

from awb import importcmd, importdupes
from tests.test_images import png
from tests.test_owner_screenshots_1217 import CUST, _import_shots, owner_terminal  # noqa: F401  (fixtures)
from tests.test_xchg import cust_project  # noqa: F401  (fixture)


def test_a_held_picture_is_never_missing_for_the_redo_of_another_import(home, cust_project, tmp_path,  # noqa: F811
                                                                         capsys):
    fids, _out = _import_shots(home, cust_project, capsys)
    assert importdupes.held_pictures(home, CUST) == set(fids)
    time.sleep(1.1)
    note = tmp_path / "note.md"
    note.write_text("The storage of the second site moves in March.\n", encoding="utf-8")
    assert importcmd.run(home, cust_project.code, [note]) == 0
    newest = importcmd._imports(home, CUST)[0][0]
    line = importcmd.redo_source_line(home, CUST, newest)
    assert line == "redo of the import %s: 1 file(s)" % newest, "a held picture was named as missing"
    assert importcmd.retry_failed(home, cust_project.code, CUST, fids) == 0 and importcmd.LAST_FAILED == []


def test_the_same_picture_again_is_known_and_runs_nothing(home, cust_project, capsys):  # noqa: F811
    fids, _out = _import_shots(home, cust_project, capsys)
    public = (home.outbox / CUST / "intake-report.md").read_bytes()
    (home.inbox / "again.png").write_bytes(png((200, 10, 10)))
    assert importcmd.run(home, cust_project.code, []) == 0
    out = "".join(capsys.readouterr())
    assert "the same picture as %s, held on the vault side" % fids[0] in out
    assert "failed" not in out and "runs again from the vault" not in out
    assert (home.outbox / CUST / "intake-report.md").read_bytes() == public
    assert importcmd.LAST_FAILED == [] and importcmd.RETRY == []
