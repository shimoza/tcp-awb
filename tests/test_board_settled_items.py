"""UX review 2026-11-28, item 7: the board and the project API leave settled items out of the open items.

B-104 fixed this for `awb owner status`; the board listed `[x]` items as open and counted them.
"""
from __future__ import annotations

from awb import projects
from awb.tcp import board
from awb.tcp.web import projects_api as api
from tests.test_board import fixture

OPEN = "\n".join([
    "# Open", "",
    "- [x] 2026-11-25 the region is decided",
    "- One question",
    "- [X] the trial licence came",
    "- [ ] Another question",
    "",
    "## Closed", "",
    "- an old item",
    "",
])


def test_unsettled_bullets_drop_checked_items_and_closed_sections():
    assert projects.unsettled_bullets(OPEN) == ["- One question", "- [ ] Another question"]


def test_the_board_lists_and_counts_only_unsettled_items():
    t = fixture()
    try:
        (t.folder / "OPEN.md").write_text(OPEN, encoding="utf-8")
        data = api.board(t.paths)
        p = data["projects"][0]
        assert p["open"] == {"items": ["One question", "[ ] Another question"], "total": 2}
        assert p["open_items"] == 2
        md = board.markdown(data)
        assert "the region is decided" not in md and "the trial licence came" not in md
        assert "Open items, 2 in all" in md
    finally:
        t.tearDown()
