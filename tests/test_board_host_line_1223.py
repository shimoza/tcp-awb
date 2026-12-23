"""The HTML page of `awb board write` had no host line (bug hunt of 2026-12-23): the Markdown board starts with it (a
failed unit, a file of the seal that differs), the page listed every other line and left this one out."""
from __future__ import annotations

import datetime as dt

from awb.tcp import board as board_mod

HOST = "host: 1 unit failed (awb-import-auto)"


def _board() -> dict:
    return {"generated_at": dt.datetime(2026, 12, 23, 9, 0, tzinfo=dt.timezone.utc).isoformat(), "projects": [],
            "parked": [], "summary": {"projects": 0, "current": 0, "lagging": 0, "without_status": 0},
            "host": HOST, "wipe": "wipe: no run yet"}


def test_the_page_carries_the_host_line_as_the_markdown_board_does():
    board = _board()
    assert HOST in board_mod.markdown(board)
    page = board_mod.page(board)
    assert HOST in page and page.index(HOST) < page.index("wipe: no run yet")

