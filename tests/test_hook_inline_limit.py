"""No hook note is longer than the client shows inline (tcp-bytg asks 2026-11-30-11 and -16).

The client shows a session about 2 KB of a hook answer and keeps the rest in a file of its own. The session start
of tcp-bytg had 12.9 KB (SCOPE.md, 60 lines of STATE.md, OPEN.md, 34 access checks) and its first prompt note
15.6 KB (133 notes from development and the knowledge block), so the session saw neither its checks nor the newest
note. `hooks._emit` now prints at most INLINE_LIMIT bytes: the essential lines first, then one line that names
.claude/hook-notes/<hook>.md of the project, which holds the whole note. Invented codes only.
"""
from __future__ import annotations

import uuid
import json
import subprocess

import pytest

from awb import devnote, hooks, toolguard
from tests.test_hooks import CODE, context_of, missing_module, project, run_hook  # noqa: F401

SID = str(uuid.UUID(int=0x3f0c9d52 << 96))
STATUS = "Status: the cutover plan waits on the network team, " + "the import of the second image runs " * 6
NEXT = "Next: the boot test of the appliance in the lab tenant"
ACCESS = ["%s test-1%04d/admin/password unknown store-age" % (CODE, n) for n in range(34)]


def big(project):  # noqa: F811
    """A project like tcp-bytg: a STATE.md of 600 lines, an OPEN.md of 6 KB, a git folder."""
    state = ["# State of %s" % CODE, "", STATUS, NEXT, ""] + [
        "- round %d: the server v%d boots after the driver fix, evidence in evidence/round-%d/" % (n, n, n)
        for n in range(600)]
    (project / "STATE.md").write_text("\n".join(state) + "\n", encoding="utf-8")
    (project / "OPEN.md").write_text("# Open items\n\n" + "".join(
        "- item %d waits on the customer side: the firewall rule set of site %d\n" % (n, n) for n in range(90)),
        encoding="utf-8")
    subprocess.run(["git", "-C", str(project), "init", "-q"], check=True, capture_output=True)
    return project


def notes(home, project, count):  # noqa: F811
    folder = project / devnote.FOLDER
    folder.mkdir(parents=True)
    for n in range(count):
        name = "2026-11-%02d-%d.md" % (1 + n // 10, 1 + n % 10)
        (folder / name).write_text("a note\n", encoding="utf-8")
        posted = devnote.post(home, CODE, name, "live in release %07x" % n)
        posted.rename(posted.with_name("note-20261101T%06dZ-%08x.json" % (n, n)))      # one a second, in order


def printed(out: str, event: str) -> str:
    assert len(out.encode("utf-8")) <= hooks.INLINE_LIMIT, "a hook answer of %d bytes" % len(out.encode("utf-8"))
    return context_of(out.strip(), event)["hookSpecificOutput"]["additionalContext"]


def test_the_session_start_of_a_big_project_stays_under_the_inline_limit(home, project, monkeypatch, capsys):  # noqa: F811
    big(project)
    missing_module(monkeypatch, "career")
    monkeypatch.setattr(hooks, "_preflight_notes", lambda p, root, sid: list(ACCESS))
    monkeypatch.setattr(hooks, "_kb_expired", lambda p: 134)
    code, out, err = run_hook("session-start", {"cwd": str(project), "session_id": SID}, monkeypatch, capsys)
    assert code == 0 and err == ""
    text = printed(out, "SessionStart")
    lines = text.splitlines()
    # the essential part first: the project, the footer rule, the scope, the order to read, the status, the checks
    order = [text.index(x) for x in ("Workbench project %s." % CODE, hooks.FOOTER_RULE, "## SCOPE.md",
                                     hooks.START_READ, "Status: the cutover plan", NEXT, "## Checks",
                                     hooks.PREFLIGHT_FOLD % (34, CODE))]
    assert order == sorted(order)
    assert "round 3:" not in text and "store-age" not in text and "only its start was loaded" not in text
    # the last line names the file with the whole note, and the file holds what the start held before
    note = project / ".claude" / "hook-notes" / "session-start.md"
    whole = note.read_text(encoding="utf-8")
    assert lines[-1] == hooks.NOTE_CUT % (len(whole.encode()), ".claude/hook-notes/session-start.md")
    assert len(whole.encode()) > 5 * hooks.INLINE_LIMIT
    for must in ("round 3:", "- item 5 waits", ACCESS[0], ACCESS[-1], "knowledge base: 134 expired entries",
                 "STATE.md is longer than 5000 characters"):
        assert must in whole, must
    # the file never enters a commit and the session may read it
    assert hooks.NOTES_EXCLUDE in (project / ".git" / "info" / "exclude").read_text().splitlines()
    status = subprocess.run(["git", "-C", str(project), "status", "--porcelain", "--", ".claude"],
                            capture_output=True, text=True).stdout
    assert "hook-notes" not in status
    assert toolguard.guard({"tool_name": "Read", "cwd": str(project), "tool_input": {"file_path": str(note)}},
                           home, sealed=True) is None


def test_the_first_prompt_note_of_a_big_project_stays_under_the_inline_limit(home, project, monkeypatch, capsys):  # noqa: F811
    big(project)
    notes(home, project, 133)
    facts = "Known from the knowledge base (314 facts on this topic):\n" + "\n".join(
        "KB-%04d live 2026-11-29: a fact of about one hundred characters on the backup of a database server %d ..."
        % (n, n) for n in range(15))
    monkeypatch.setattr(hooks, "_kb_text", lambda data: facts)
    code, out, err = run_hook("prompt", {"cwd": str(project), "session_id": SID,
                                         "prompt": "test the backup of the database server"}, monkeypatch, capsys)
    assert code == 0 and err == ""
    text = printed(out, "UserPromptSubmit")
    lines = text.splitlines()
    told = [line for line in lines if "note from development:" in line]
    assert len(told) == hooks.FOLD_KEEP and "notes/from-dev/2026-11-14-3.md" in told[-1]
    assert hooks.FOLD_LINE % (133 - hooks.FOLD_KEEP, devnote.FOLDER, devnote.FOLDER) in lines
    # the notes come before the knowledge block, which is a lead and may be cut
    assert text.index(told[-1]) < text.index("Known from the knowledge base")
    whole = (project / ".claude" / "hook-notes" / "prompt.md").read_text(encoding="utf-8")
    assert lines[-1] == hooks.NOTE_CUT % (len(whole.encode()), ".claude/hook-notes/prompt.md")
    assert whole.count("note from development:") == 133 and "KB-0014 live" in whole
    # each note once per session: the next prompt has nothing to fold
    code, out, _ = run_hook("prompt", {"cwd": str(project), "session_id": SID, "prompt": "go on"}, monkeypatch, capsys)
    assert code == 0 and "note from development" not in out and len(out.encode()) <= hooks.INLINE_LIMIT


def test_a_short_note_is_printed_whole_and_leaves_no_file(home, project, monkeypatch, capsys):  # noqa: F811
    notes(home, project, 3)
    monkeypatch.setattr(hooks, "_kb_text", lambda data: None)
    code, out, _ = run_hook("prompt", {"cwd": str(project), "session_id": SID, "prompt": "go on"}, monkeypatch, capsys)
    text = printed(out, "UserPromptSubmit")
    assert code == 0 and text.count("note from development:") == 3 and "cut here" not in text
    assert "earlier notes from development" not in text and not (project / ".claude" / "hook-notes").exists()


@pytest.mark.parametrize("context", [
    "one line " * 4000,
    "\n".join("line %d of a long note" % n for n in range(3000)),
    "Статус проекта " * 900,
    "a \"quoted\" line with a tab\t and a backslash \\ in it\n" * 800,
    "\n" * 5000 + "the only text",
])
@pytest.mark.parametrize("notice", [None, "awb: a notice for the owner"])
@pytest.mark.parametrize("with_root", [True, False])
def test_no_answer_of_a_hook_is_longer_than_the_inline_limit(home, project, capsys, context, notice, with_root):  # noqa: F811
    for event in ("SessionStart", "UserPromptSubmit", "PostToolUse"):
        hooks._emit(event, context, notice, root=project if with_root else None)
        out = capsys.readouterr().out
        text = printed(out, event)
        assert json.loads(out).get("systemMessage") == notice
        last = text.splitlines()[-1]
        if with_root:
            name = hooks._note_name(event)
            whole = (project / ".claude" / "hook-notes" / name).read_bytes()
            assert last == hooks.NOTE_CUT % (len(whole), ".claude/hook-notes/" + name)
            assert whole.decode("utf-8") in (context, context + "\n")
        else:
            assert last == hooks.NOTE_LOST % len(context.encode())


def test_a_link_in_place_of_the_notes_folder_is_never_followed(home, project, tmp_path, capsys):  # noqa: F811
    outside = tmp_path / "outside"
    outside.mkdir()
    (project / ".claude").mkdir(exist_ok=True)
    (project / ".claude" / "hook-notes").symlink_to(outside)
    hooks._emit("UserPromptSubmit", "x" * 9000, root=project)
    text = printed(capsys.readouterr().out, "UserPromptSubmit")
    assert text.splitlines()[-1] == hooks.NOTE_LOST % 9000 and list(outside.iterdir()) == []


def test_the_note_file_of_a_side_worktree_is_excluded_in_the_main_folder(home, project, capsys):  # noqa: F811
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.org", "PATH": "/usr/bin:/bin"}

    def git(*args, cwd=project):
        return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=env)
    git("init", "-q")
    git("add", "SCOPE.md")
    git("commit", "-q", "-m", "start")
    wt = project / ".side" / "audit"
    git("worktree", "add", "-q", "-b", "side/audit", str(wt))
    hooks._emit("UserPromptSubmit", "a long note\n" * 900, root=wt)
    text = printed(capsys.readouterr().out, "UserPromptSubmit")
    assert text.splitlines()[-1].startswith("(cut here:") and (wt / ".claude" / "hook-notes" / "prompt.md").is_file()
    assert hooks.NOTES_EXCLUDE in (project / ".git" / "info" / "exclude").read_text().splitlines()
    assert git("status", "--porcelain", cwd=wt).stdout == ""


def test_a_withheld_file_is_told_in_the_short_start(home, project, monkeypatch, capsys):  # noqa: F811
    big(project)
    missing_module(monkeypatch, "career")
    missing_module(monkeypatch, "kb")
    (project / "OPEN.md").write_text("# Open\n\n- an item \u202edesrever\u202c\n", encoding="utf-8")
    code, out, _ = run_hook("session-start", {"cwd": str(project)}, monkeypatch, capsys)
    text = printed(out, "SessionStart")
    checks = [line for line in text.split("## Checks")[1].splitlines() if line.startswith("- ")]
    assert checks[0].startswith("- OPEN.md is withheld: it carries a bidi override") and "\u202e" not in text
