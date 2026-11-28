"""C-44: `awb calc --project .` in a side worktree records into the record of its project, as the absolute path
does."""
from __future__ import annotations

from pathlib import Path

from awb import calc, side
from tests.test_side import _wait, proj, side_register  # noqa: F401


def test_calc_with_a_relative_project_in_a_side_worktree_records_into_the_project(proj, monkeypatch):
    side.start("r", "notes/brief-mail.md", cwd=proj)
    _wait(proj, "r")
    wt = proj / ".side" / "r"
    monkeypatch.chdir(wt)
    assert calc.path_of(Path(".")) == calc.path_of(wt) == proj / calc.FOLDER / calc.FILE
    rec = calc.record(Path("."), "1+1", [], "2")
    assert rec.id == "K-1" and not (wt / calc.FOLDER).exists()
    assert calc.find(proj, "K-1").result == "2"
