"""Hook notes stay in the session: the reply to the owner carries no "Notes:" tail (U6, the owner's yes of 2026-12-21).

Row 9 of the UX review of 2026-12-21: 102 of 321 project replies ended with a "Notes:" line (commit, guards,
lessons) that the owner read on his phone. The session start and the first note of a held stop now tell the session
to act on the notes and keep what is worth keeping in STATE.md or notes/ of the project, never in the reply. Every
check, block, refusal and the held stop run as before.
"""
from __future__ import annotations

import json
from pathlib import Path

from awb import hooks
from tests.test_hook_notes_footer import lagging, transcript
from tests.test_hooks import context_of, fake_review, project, run_hook  # noqa: F401


def test_the_rule_keeps_the_notes_in_the_session_and_asks_for_no_footer():
    for text in (hooks.FOOTER_RULE, hooks.STOP_FOOTER):
        assert "footer" not in text.lower() and "under your answer" not in text and '"; "' not in text
        assert "for this session only" in text.lower() and "STATE.md" in text and "notes/" in text
        assert 'no "Notes:" line' in text
        assert "—" not in text
    assert "a lesson, a commit, a guard note" in hooks.FOOTER_RULE and "notification" in hooks.FOOTER_RULE
    assert "Notes: " in hooks.NOTES_PREFIX


def test_the_session_start_no_longer_asks_for_a_notes_footer(project, monkeypatch, capsys):  # noqa: F811
    code, out, _ = run_hook("session-start", {"cwd": str(project)}, monkeypatch, capsys)
    text = context_of(out, "SessionStart")["hookSpecificOutput"]["additionalContext"]
    assert code == 0 and hooks.FOOTER_RULE in text.splitlines()
    assert "footer line" not in text and "notes joined" not in text
    assert 'no "Notes:" line' in text


def test_a_stop_with_notes_holds_once_and_a_reply_without_a_notes_line_passes(project, tmp_path, monkeypatch,  # noqa: F811
                                                                            capsys):
    lagging(project)
    fake_review(monkeypatch, [])
    asked = {"cwd": str(project), "transcript_path": transcript(tmp_path, "and the backup?")}
    code, _, err = run_hook("stop", asked, monkeypatch, capsys)
    # the held stop is unchanged: the note names the lag and asks for the commit, and it says where the note goes
    assert code == 2 and err.startswith(hooks.STOP_FOOTER) and "lag behind 1 commit(s)" in err
    assert "footer" not in err.lower() and 'no "Notes:" line' in err
    plain = {"cwd": str(project), "stop_hook_active": True,
             "transcript_path": transcript(tmp_path, "and the backup?", reply="The backup runs nightly at 02:00.")}
    assert run_hook("stop", plain, monkeypatch, capsys) == (0, "", "")
    rows = [json.loads(line) for line in Path(plain["transcript_path"]).read_text().splitlines()]
    assert "Notes:" not in rows[-1]["message"]["content"][0]["text"]
