"""UX review 2026-12-18: the board of the console says how long the oldest open item of a project has waited on the
owner, from the summary of the wait history; nothing when the summary is missing."""
from __future__ import annotations

from awb import ownerwaits
from awb.tcp.web import projects_api as api
from tests.test_board_api_where import world  # noqa: F401


def test_the_board_row_carries_the_hours_of_the_oldest_wait(world, monkeypatch):
    paths, folder, _ = world
    (folder / "STATE.md").write_text("## Waiting on\n- Owner: discuss the result\n")
    monkeypatch.setattr(ownerwaits, "read_summary", lambda p: {"state": "ok", "written": "x",
                                                               "hours": {folder.name: 51.26}})
    assert api.board(paths)["projects"][0]["wait_hours"] == 51.3


def test_no_summary_gives_no_hours(world, monkeypatch):
    paths, folder, _ = world
    (folder / "STATE.md").write_text("## Waiting on\n- Owner: discuss the result\n")
    monkeypatch.setattr(ownerwaits, "read_summary", lambda p: {"state": "missing", "written": None, "hours": {}})
    assert api.board(paths)["projects"][0]["wait_hours"] is None


def test_the_portal_shows_the_age_beside_waits_on_you():
    from pathlib import Path
    html = (Path(api.__file__).parent / "portal.html").read_text(encoding="utf-8")
    assert "'waits on you'+pultAge(p.wait_hours)" in html and "function pultAge(h)" in html
