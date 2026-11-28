"""C-49 of the review of 2026-11-28: tests that drive the production path where the older tests called a part.

- tests/test_dev_stop_next_step.py calls `hooks.hook_stop` itself; here the hold goes through `hooks.main(["stop"])`
  for a guarded user, the way the client calls the hook (the sealed owner path is tests/test_owner_stop_next_step.py).
- tests/test_dev_reopen.py finds any start event of the handle, and `awb dev ask` wrote one already; here the ask is
  not running after its release and is running again after `awb dev reopen`.
"""
from __future__ import annotations

import io
import json

from awb import cli, devask, events, hooks
from tests.test_close_the_loops import asks  # noqa: F401 (fixture)
from tests.test_dev_stop_next_step import NEXT, checkout, transcript, world  # noqa: F401 (fixture)

RELEASE = "c" * 40


def test_a_guarded_stop_through_main_holds_a_reply_that_ends_on_its_own_next_step(world, tmp_path, capsys,
                                                                                    monkeypatch):
    """Planted: a `main` that routes stop past hook_stop (C-08 did that for the owner) passes the reply."""
    monkeypatch.setattr(hooks, "for_this_user", lambda: True)
    data = {"cwd": str(checkout(tmp_path)), "transcript_path": transcript(tmp_path, NEXT)}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(data)))
    assert hooks.main(["stop"]) == hooks.BLOCK
    assert hooks.NEXT_STEP_LINE in capsys.readouterr().err
    data["stop_hook_active"] = True
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(data)))
    assert hooks.main(["stop"]) == hooks.OK


def _running(home) -> set[str]:
    return {i["id"] for i in events.running_now(events.read(home.shared / "build")) if i["kind"] == "ask"}


def test_a_reopened_ask_runs_again_on_the_board(asks, capsys):
    """Planted: a reopen without its `events.start` leaves the ask off "Running now" after its release ended it."""
    home, _ = asks
    assert cli.main(["dev", "ask", "missing docs filter", "--command", "awb doc find --kind x",
                     "--error", "unsupported filter"]) == 0
    path = sorted((home.shared / "notices/dev").glob("*.md"))[-1]
    assert path.stem in _running(home)
    _, ok = devask.released(home, [path.stem], RELEASE)
    assert ok and path.stem not in _running(home)
    capsys.readouterr()
    assert cli.main(["dev", "reopen", path.stem, "--error", "still the same filter error"]) == 0
    assert path.stem in _running(home)
