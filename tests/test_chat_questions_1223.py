"""The owner's word of 2026-12-23: a question a session asked in the chat alone becomes an item of OPEN.md, and
`awb owner questions` lists the ones that did not. The chats are invented."""
from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

from awb import chatquestions, config, hooks, lessons, projects
from awb.tcp import owner
from tests import fixtures as fx

NOW = dt.datetime(2026, 12, 23, 18, 0, tzinfo=dt.timezone.utc)
ASKED = "The table is ready.\n\nShall the summary carry the long table or the short table?"


@pytest.fixture
def project(home, monkeypatch):
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    monkeypatch.setattr(config, "work_user", lambda: None)
    pr = projects.spawn(home, "project", "a goal", fx.CUSTOMER_CODE, home.register)
    items(Path(pr.path))
    return home, pr.code, Path(pr.path)


def items(root, *lines):
    (root / "OPEN.md").write_text("# Open\n\n## Waiting on the owner\n\n" + "\n".join(lines) + "\n", encoding="utf-8")


def user(text, at="2026-12-22T10:00:00Z", **kw):
    return dict({"type": "user", "timestamp": at, "message": {"role": "user", "content": text}}, **kw)


def said(text, at="2026-12-22T10:05:00Z", tool=None):
    blocks = [{"type": "text", "text": text}] if text else []
    if tool:
        blocks.append({"type": "tool_use", "id": "t1", "name": "Edit", "input": tool})
    return {"type": "assistant", "timestamp": at, "message": {"role": "assistant", "content": blocks}}


def chat(path, *entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
    return str(path)


def stop(root, transcript, sid="s1", **kw):
    return hooks.hook_stop(dict({"cwd": str(root), "session_id": sid, "transcript_path": transcript}, **kw))


def test_a_question_that_is_no_item_holds_the_turn_once(project, tmp_path, capsys):
    _home, _code, root = project
    path = chat(tmp_path / "t.jsonl", user("go"), said(ASKED))
    assert stop(root, path) == hooks.BLOCK
    err = capsys.readouterr().err
    assert "is no item of OPEN.md" in err and "repeat the question as the last line" in err and "Default: X." in err
    assert "long table" not in err and len(chatquestions.LINE) < 200
    # never a second time: not at the end of the held turn, not for the same question later
    assert stop(root, path, stop_hook_active=True) == hooks.OK
    capsys.readouterr()
    stop(root, path, sid="s2")
    assert "is no item of OPEN.md" not in capsys.readouterr().err


@pytest.mark.parametrize("case", ["item", "handle", "written", "statement", "short", "unreadable", "notified", "mark"])
def test_it_is_silent_when_the_question_is_an_item_or_it_cannot_decide(project, tmp_path, case, monkeypatch):
    home, code, root = project
    entries = [user("go"), said(ASKED)]
    if case == "item":
        items(root, "- 2026-12-22 owner: the long table or the short table in the summary. Default: short.")
    elif case == "handle":
        from awb import owneranswer
        items(root, "- 2026-12-22 owner: welche Form. Default: kurz.")
        name = owneranswer.handles(code, projects._owner_items((root / "OPEN.md").read_text(encoding="utf-8")))[0]
        entries[1] = said("%s: Shall the summary carry the long table or the short one?" % name)
    elif case == "written":
        entries.insert(1, said("", tool={"file_path": str(root / "OPEN.md")}))
    elif case == "statement":
        entries[1] = said("Which table? I took the short one. The work is done.")
    elif case == "short":
        entries[1] = said("Go?")
    elif case == "unreadable":
        (root / "OPEN.md").unlink()
    elif case == "notified":
        entries[0] = user("<task-notification>done</task-notification>")
    elif case == "mark":
        monkeypatch.setattr(chatquestions.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("full")))
    path = chat(tmp_path / "t.jsonl", *entries)
    if case == "notified":
        said_ = []
        monkeypatch.setattr(chatquestions, "due", lambda *a: said_.append(1))
        stop(root, path)
        assert said_ == []
    else:
        assert chatquestions.due(home, root, path) is None


def test_the_question_before_a_closing_line_of_steps_counts():
    assert chatquestions.question_of(ASKED + "\n\nYour steps: none") == \
        "Shall the summary carry the long table or the short table?"
    assert chatquestions.question_of("```\nis it?\n```\nDone.") == ""


def test_a_russian_question_is_found_by_the_names_in_it():
    text = "## owner\n- 2026-12-22 owner: keep ecs-31 or stop it. Default: keep."
    assert chatquestions.is_item("Оставить ecs-31 работать дальше?", text, "tcp-q7m4") is True
    assert chatquestions.is_item("Оставить другую машину работать дальше?", text, "tcp-q7m4") is False


def sessions(home_dir, root):
    return home_dir / ".claude" / "projects" / lessons.encoded(root)


def test_the_list_names_what_has_no_item_and_no_answer(project, tmp_path):
    home, code, root = project
    folder = sessions(tmp_path, root)
    chat(folder / "a.jsonl", user("go"), said(ASKED), user("the short one"), said("Done."))              # answered
    chat(folder / "b.jsonl", user("go"), said("Which colour shall the chart have, blue or green?"),
         user("<task-notification>x</task-notification>"), said("The check is green."))
    chat(folder / "c.jsonl", user("go"), said("Shall the old heading stay?", "2026-12-01T10:00:00Z"))      # too old
    chat(folder / "d.jsonl", user("go"), said("Is the text long enough?"), said("", tool={"file_path": "x"}))
    chat(folder / "e.jsonl", user("go"), said("Open points for them:\n\n- How many users do you have?\n\nThat is all."))
    chat(Path(str(folder) + "--side-x") / "f.jsonl", user("go"), said("Shall the side session go on with it?"))
    rows = chatquestions.scan(home, tmp_path, 7, NOW)
    assert rows == [{"project": code, "time": "2026-12-22T10:05:00Z",
                     "question": "Which colour shall the chart have, blue or green?"}]
    items(root, "- 2026-12-22 owner: colour of the chart, blue or green. Default: blue.")
    assert chatquestions.scan(home, tmp_path, 7, NOW) == []


def test_the_command_is_the_owners_and_an_unread_list_is_never_empty(project, tmp_path, monkeypatch, capsys):
    home, code, root = project
    monkeypatch.setattr(chatquestions.Path, "home", classmethod(lambda cls: tmp_path))
    assert owner.main(["questions"]) == 1 and "cannot be read" in capsys.readouterr().err
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    chat(sessions(tmp_path, root) / "a.jsonl", user("go", stamp), said(ASKED, stamp))
    assert owner.main(["questions", "--days", "3"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("1 question of the last 3 days") and out[1].startswith(code) and "The table is" not in out[1]
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    assert owner.main(["questions"]) == 2


def test_the_sealed_host_reads_the_sessions_as_the_work_user(project, monkeypatch):
    home, code, _root = project
    monkeypatch.setattr(config, "work_user", lambda: "worker")
    row = {"project": code, "time": "2026-12-22T10:05:00Z", "question": "x?"}
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, len(calls) - 1, json.dumps(row) + "\n" + '{"project": "x"}\n', "")
    assert chatquestions.fetch(home, 7, run) == [row]
    assert calls[0][:5] == ["sudo", "-n", "-u", "worker", "-H"] and calls[0][-3:] == ["--read", "--days", "7"]
    with pytest.raises(OSError):
        chatquestions.fetch(home, 7, run)
