"""awb/hooks.py: the heartbeat of a project claim moves on every write and at the end of every turn, not only on a
prompt (guard limit audit L-SES-1 of docs/limits.md).

A claim is stale after sessions.LIVE_MINUTES (30) without a beat. Until 2026-12-06 only the prompt hook moved it, so a
session that worked alone for longer (a build, a lab run of up to two hours) lost its claim in the middle of its turn
and a second session in the same project was not warned. Every id here is invented.
"""
from __future__ import annotations

import datetime
import json

import pytest

from awb import hooks, sessions

CODE = "tcp-q7m4"
SID = "a-session-of-7"
OTHER = "a-session-of-8"


@pytest.fixture
def project(home, monkeypatch):
    root = home.projects_root / CODE
    (root / "deliverables").mkdir(parents=True)
    (root / "SCOPE.md").write_text("# Scope\n\n- code: %s\n" % CODE, encoding="utf-8")
    monkeypatch.delenv(hooks.ONE_ANSWER_ENV, raising=False)
    return root


def old_claim(home, minutes: int) -> None:
    then = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)
    assert sessions.claim(home, CODE, SID, now=then) is None


def test_a_write_moves_the_heartbeat_of_a_long_turn(project, home):
    old_claim(home, sessions.LIVE_MINUTES + 10)
    assert sessions.owner(home, CODE) is None
    note = project / "notes.md"
    note.write_text("plain words\n", encoding="utf-8")
    hooks.hook_post_write({"cwd": str(project), "session_id": SID, "tool_input": {"file_path": str(note)}},
                          names=False)
    assert sessions.owner(home, CODE)["session"] == SID
    assert sessions.claim(home, CODE, OTHER)["session"] == SID


def test_the_end_of_a_turn_moves_the_heartbeat(project, home):
    old_claim(home, sessions.LIVE_MINUTES + 10)
    hooks.hook_stop({"cwd": str(project), "session_id": SID, "stop_hook_active": True})
    assert sessions.owner(home, CODE)["session"] == SID


def test_a_beat_never_takes_the_claim_of_another_session(project, home):
    old_claim(home, 5)
    hooks.hook_stop({"cwd": str(project), "session_id": OTHER, "stop_hook_active": True})
    claim = json.loads((home.shared / "sessions" / ("%s.json" % CODE)).read_text())
    assert claim["session"] == SID


def test_a_one_answer_run_moves_nothing(project, home, monkeypatch):
    old_claim(home, sessions.LIVE_MINUTES + 10)
    monkeypatch.setenv(hooks.ONE_ANSWER_ENV, "1")
    hooks.hook_stop({"cwd": str(project), "session_id": SID})
    assert sessions.owner(home, CODE) is None
