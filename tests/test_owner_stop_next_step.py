"""C-08: B-099 reaches the owner's development session on a sealed host, where `main` takes the owner's hooks."""
from __future__ import annotations

import io
import json

from awb import hooks
from tests.test_dev_stop_next_step import NEXT, checkout, transcript, world  # noqa: F401


def test_the_owner_stop_on_a_sealed_host_holds_the_next_step(world, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(hooks, "for_this_user", lambda: False)
    data = {"cwd": str(checkout(tmp_path)), "transcript_path": transcript(tmp_path, NEXT)}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(data)))
    code = hooks.main(["stop"])
    assert code == hooks.BLOCK and hooks.NEXT_STEP_LINE in capsys.readouterr().err


def test_the_owner_stop_with_stop_hook_active_passes(world, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(hooks, "for_this_user", lambda: False)
    data = {"cwd": str(checkout(tmp_path)), "transcript_path": transcript(tmp_path, NEXT), "stop_hook_active": True}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(data)))
    assert hooks.main(["stop"]) == hooks.OK
