"""C-41 and C-46 of the review of 2026-11-28 (awb/side.py): the reason line of a failed side session carries the
client's message with its API status; a merge git refuses to start for local changes is not called a conflict."""
from __future__ import annotations

import json
import subprocess

import pytest

from awb import side
from tests.test_side import _git, _record, _wait, proj, side_register  # noqa: F401


def test_a_failed_session_with_an_api_status_shows_the_message_too(proj):
    p = _record(proj)
    p["exit"].write_text("1")
    p["out"].write_text(json.dumps({"is_error": True, "subtype": "error", "num_turns": 0, "api_error_status": 529,
                                    "result": "API Error: 529 Overloaded, try again later\nmore"}))
    assert side.status_lines(proj)[1] == "  reason: API Error: 529 Overloaded, try again later"
    p["out"].write_text(json.dumps({"is_error": True, "subtype": "error", "num_turns": 0, "api_error_status": 401,
                                    "result": "Invalid key"}))
    assert side.status_lines(proj)[1] == "  reason: Invalid key (API status 401)"


def test_a_merge_git_refuses_for_local_changes_is_not_called_a_conflict(proj):
    side.start("y", "notes/brief-mail.md", cwd=proj)
    _wait(proj, "y")
    wt = proj / ".side" / "y"
    (wt / "notes" / "brief-mail.md").write_text("the side changed the brief\n")
    r = subprocess.run(["git", "-C", str(wt), "commit", "-qam", "side change"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    (proj / "notes" / "brief-mail.md").write_text("a local change not committed\n")
    with pytest.raises(side.SideError) as err:
        side.take("y", merge=True, cwd=proj)
    assert "conflict" not in str(err.value) and "uncommitted changes" in str(err.value)
    assert (proj / ".side" / "y").is_dir()
    assert (proj / "notes" / "brief-mail.md").read_text() == "a local change not committed\n"
