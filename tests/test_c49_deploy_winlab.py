"""C-49 of the review of 2026-11-28: the winlab transfer hold of the deploy on its production path.

tests/test_deploy_winlab_transfer.py gives every deploy its own `pid_alive`, so the real one (`awb/deploy.py`
`pid_alive`) never runs and `dead_pid()` has no effect there; its `test_get_and_put_run_inside_a_transfer` greps the
source. Here the deploy asks the real `pid_alive`, and a real `awb winlab get` and `put` are seen running on the
board while their bytes move. Invented machine and content only.
"""
from __future__ import annotations

import os

import pytest

from awb import cli, events, winlabsession
from tests.conftest import not_as_root
from tests.test_deploy import World, world  # noqa: F401 (fixture)
from tests.test_deploy_winlab_transfer import CODE, HOLD, NOW, board, dead_pid, hm, minutes_ago, started  # noqa: F401
from tests.test_hooks import project  # noqa: F401 (fixture)
from tests.test_wl_session import WINDIR, lab  # noqa: F401 (fixture)


@not_as_root
def test_the_real_pid_check_holds_the_deploy_for_a_live_pid(world, board, capsys):
    """Planted: a `pid_alive` that always answers False cuts a running get off."""
    started(board, os.getpid(), ago=30)
    assert world.main([], wall=lambda: NOW) == 2
    assert capsys.readouterr().err.strip() == "awb deploy: " + HOLD % (CODE, hm(minutes_ago(30)))
    assert world.runner.calls == []


@not_as_root
def test_the_real_pid_check_calls_a_reaped_pid_stale(world, board, capsys):
    """Planted: a `pid_alive` that always answers True holds every deploy after a kill."""
    started(board, dead_pid(), ago=45)
    assert world.main([], wall=lambda: NOW) == 0, capsys.readouterr()
    assert "the winlab transfer for %s since %s is stale" % (CODE, hm(minutes_ago(45))) in capsys.readouterr().out


@pytest.fixture
def seen(lab, tmp_path, monkeypatch):
    """The board of the session, and what it shows as running each time the fake machine moves bytes."""
    folder = tmp_path / "board"
    folder.mkdir()
    monkeypatch.setattr(events, "folder", lambda p=None: folder)
    shots: list[list[str]] = []
    for name in ("put_chunk", "get_chunk"):
        def spy(*a, _real=getattr(lab, name), **k):
            shots.append([i["kind"] for i in events.running_now(events.read(folder))])
            return _real(*a, **k)
        setattr(lab, name, spy)
    return folder, shots


def test_a_real_get_and_put_run_as_a_transfer_on_the_board(lab, seen, capsys):
    """Planted: a get or put whose bytes move outside `_transfer` is invisible to the deploy."""
    folder, shots = seen
    lab.files[(WINDIR + "a.txt").lower()] = bytearray(b"invented lab text\n")
    assert cli.main(["winlab", "get", WINDIR + "a.txt", "winlab-out/a.txt"]) == 0, capsys.readouterr().err
    assert shots and all(s == ["transfer"] for s in shots)
    got = len(shots)
    assert cli.main(["winlab", "put", "winlab-out/a.txt", WINDIR + "b.txt"]) == 0, capsys.readouterr().err
    assert len(shots) > got and all(s == ["transfer"] for s in shots[got:])
    assert events.running_now(events.read(folder)) == []
