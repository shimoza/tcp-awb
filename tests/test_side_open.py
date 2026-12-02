import uuid
"""`awb side open NAME` (tcp-bytg 2026-11-30-10): the owner wants to talk to a side session himself.

A headless side session takes no message. When it has ended (done, stopped or failed) its worktree, its branch and
its conversation are still there, so the command prints the two ways for him, each one line: a session of the app
in the folder of the worktree, and the terminal command that goes on in the side session's own conversation.
"""
import json

import pytest

from awb import side
from tests.test_side import _record, proj  # noqa: F401 - the fixture

SID = str(uuid.UUID(int=0x5d2c8a10 << 96))


@pytest.fixture(autouse=True)
def side_register(home):
    return home.register


def test_open_names_the_conversation_of_the_client_answer(proj, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("HOME", str(tmp_path / "nohome"))
    p = _record(proj)
    p["out"].write_text(json.dumps({"num_turns": 3, "is_error": False, "session_id": SID}))
    said = side.open_lines("audit", cwd=proj)
    assert said[0].startswith("side session audit (done) is open for the owner")
    assert "cd %s && claude --resume %s" % (p["wt"], SID) in said[3]
    assert said[4].startswith("  from his own user: sudo -u ") and "claude --resume %s" % SID in said[4]
    meta = json.loads(p["state"].read_text())
    assert side._stamp(meta["opened"]) and meta["model"] == "sonnet"
    lines = side.status_lines(proj)
    assert lines[0].split()[1] == "done" and lines[1].startswith("  open for the owner since " + meta["opened"])


def test_the_command_prints_the_lines_and_refuses_outside_a_project(proj, monkeypatch, tmp_path, capsys):  # noqa: F811
    monkeypatch.setenv("HOME", str(tmp_path / "nohome"))
    _record(proj)
    monkeypatch.chdir(proj)
    assert side.main(["open", "audit"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("side session audit (done) is open for the owner") and "claude --continue" in out
    monkeypatch.chdir(tmp_path)
    assert side.main(["open", "audit"]) == 2 and capsys.readouterr().err.startswith("awb side: ")


def test_open_finds_the_newest_transcript_of_a_stopped_session(proj, monkeypatch, tmp_path):  # noqa: F811
    home_dir = tmp_path / "work-home"
    monkeypatch.setenv("HOME", str(home_dir))
    p = _record(proj)
    p["exit"].write_text("143\n")
    p["out"].write_text("")
    folder = home_dir / ".claude" / "projects" / "".join(c if c.isalnum() else "-" for c in str(p["wt"]))
    folder.mkdir(parents=True)
    older = str(uuid.UUID(int=0x11111111 << 96))
    for n, name in enumerate((older, SID)):
        f = folder / (name + ".jsonl")
        f.write_text("{}\n")
        import os
        os.utime(f, (1_800_000_000 + n, 1_800_000_000 + n))
    (folder / "notes.jsonl").write_text("{}\n")
    said = side.open_lines("audit", cwd=proj)
    assert "(stopped)" in said[0] and "claude --resume %s" % SID in said[3]


def test_open_without_a_conversation_id_continues_the_last_one(proj, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("HOME", str(tmp_path / "nohome"))
    p = _record(proj)
    p["exit"].write_text("1\n")
    p["out"].write_text(json.dumps({"is_error": True, "session_id": "not an id; rm -rf"}))
    said = side.open_lines("audit", cwd=proj)
    assert "(failed)" in said[0] and said[3].endswith("cd %s && claude --continue" % p["wt"])
    assert "rm -rf" not in "\n".join(said)


def test_open_refuses_an_unknown_name(proj):  # noqa: F811
    with pytest.raises(side.SideError, match="no side session of that name"):
        side.open_lines("nothing", cwd=proj)
