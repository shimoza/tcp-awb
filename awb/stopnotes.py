"""The notes of the stop hook that can wait (V22, 2026-12-23): the finished answer is the last thing the owner reads.

A stop hook that blocks makes the session write one more final message: the answer scrolls away under "lesson
recorded" or is printed a second time (17 of 20 sessions of the blind exam of 2026-12-23). So a reason holds the stop
only when the answer itself is wrong or incomplete. Every other one (WAITS) is kept in
`<shared>/sessions/later-<session id>.json` and the next prompt of the same session carries it once (`take`).

A note also waits when another reason holds the answer: the session repairs that one thing and nothing else. A note
holds as before when the turn has no finished answer yet (it then comes before the answer), in a side session (it gets
no next prompt) and when the note cannot be kept.

When he sends no other prompt in that session, nothing stays wrong in silence: the board and the console read the lag of
STATE.md from git ("may be out of date"), the start of the next session names it (hooks._project_notes) and `awb close`
distills the lessons from the transcript, which it reads by marks of its own (lessons.before_close). A resource name in
the two status lines holds as before: the lines leave the project at once (status.leaves_project)."""
from __future__ import annotations

from pathlib import Path

from awb import config

WAITS = ("ledger", "harvest", "contrib", "lessons", "late", "open")
"""The tokens (ux.HELD_TOKENS) of the reasons that wait for the next prompt."""
LEAD = "Left over from your last turn, do it before you answer this prompt so that your answer stays your last message: "


def _path(p: config.Paths, session_id) -> Path | None:
    from awb import lessons

    if not isinstance(session_id, str) or not session_id:
        return None
    return p.shared / "sessions" / ("later-%s.json" % lessons._sid(session_id))


def keep(p: config.Paths, session_id, notes: dict[str, str]) -> bool:
    """Keep the notes (token -> text) for the next prompt; the newest text of a token wins. False when they cannot
    be kept, then the caller holds the stop."""
    from awb import lessons

    path = _path(p, session_id)
    if path is None or path.is_symlink():
        return False
    try:
        lessons._save(path, {**lessons._load(path), **notes})
        return True
    except OSError:
        return False


def take(p: config.Paths, session_id, root: Path) -> str:
    """The kept notes as one text, once; "" when there are none. The lag of STATE.md is measured again: it may be gone."""
    from awb import lessons, status

    path = _path(p, session_id)
    if path is None or path.is_symlink() or not path.exists():
        return ""
    kept = lessons._load(path)
    if "late" in kept:
        kept["late"] = status.reminder(root)
    notes = [str(v) for v in kept.values() if v]
    try:
        path.unlink()
    except OSError:
        return ""
    return LEAD + "\n".join(notes) if notes else ""
