"""Two faults of `awb refresh` (bug hunt of 2026-12-23).

1. The projects part counted every line of OPEN.md that starts with "- ", the items `awb open close` moved under
   "## Closed" too, so a project with one open item read "3 open item(s)" while the board showed 1.
2. A second refresh that waited for the lock of the first ended with "cannot complete the run" and no cause, while
   the lock had said "another refresh is still running"."""
from __future__ import annotations

import fcntl
import os
from pathlib import Path

from awb import projects
from awb.tcp import refresh
from tests import fixtures as fx
from tests.test_refresh import ROOT, TODAY


def test_closed_items_are_not_counted_as_open(home, register_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    pr = projects.spawn(home, "engagement", "move two app clusters to managed k8s", fx.CUSTOMER_CODE, register_path)
    with open(Path(pr.path) / "OPEN.md", "a", encoding="utf-8") as f:
        f.write("- the backup window\n\n## Closed\n\n- [x] the sizing of the second cluster\n- [x] the region\n")
    text = (Path(pr.path) / "OPEN.md").read_text(encoding="utf-8")
    assert len(projects.open_bullets(text)) == 1                       # what the board counts
    part = refresh.part_projects(home, today=TODAY, max_age=14)
    assert "%s: STATE.md 0 day(s) old, 1 open item(s)" % pr.code in "\n".join(part.lines)


def test_a_second_refresh_says_that_another_one_runs(home, monkeypatch, capsys):
    monkeypatch.setattr(refresh, "LOCK_WAIT", 0.0)
    folder = home.shared / "refresh"
    folder.mkdir(parents=True, exist_ok=True)
    fd = os.open(folder / ".run.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert refresh.main(["--part", "projects", "--no-update"]) == 2
    finally:
        os.close(fd)
    assert capsys.readouterr().err.strip() == "awb refresh: cannot complete the run (another refresh is still running)"
