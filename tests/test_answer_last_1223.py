"""V20, V22 and V23 of 2026-12-23: the finished answer is the last thing the owner reads, a decision is asked with the
question dialog, the project template says how to read him and a query closes without a word on lab buckets. The
chats and names are invented."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from awb import chatquestions, cli, config, harvest, hooks, opensweep, packages, projects, rulesync, side, stopnotes
from awb import status, toolguard, ux, writing
from tests import fixtures as fx
from tests.test_chat_questions_1223 import ASKED, chat, items, project, said, stop, user  # noqa: F401
from tests.test_rulesync import old_project

ROOT = Path(__file__).resolve().parent.parent
ANSWER = "The three machines fit into two flavors, the table is above."


def use(name, args, tid="q1"):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": name, "input": args}]}}


def result(tid="q1", error=False):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": "ok", "is_error": error}]}}


LIVE = use("Bash", {"command": "awb cloud call GET vpc /v1/x --tenant test-1"}, "b1")


def prompt(root, capsys, sid="s1", text="and the next one?"):
    capsys.readouterr()
    assert hooks.hook_prompt({"cwd": str(root), "session_id": sid, "prompt": text}) == hooks.OK
    out = capsys.readouterr().out
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out.strip() else ""


# --------------------------------------------------------------------------- V22: the answer stays last


def test_a_finished_answer_is_not_held_for_a_note_and_the_next_prompt_carries_it_once(project, tmp_path, capsys):
    _home, _code, root = project
    path = chat(tmp_path / "t.jsonl", user("size them"), LIVE, result("b1"), said(ANSWER))
    assert stop(root, path) == hooks.OK and capsys.readouterr().err == ""
    assert "Harvest before you stop" not in prompt(root, capsys, text="<task-notification>x</task-notification>")
    assert "Harvest before you stop" not in prompt(root, capsys, sid="s2")      # another session of the project
    text = prompt(root, capsys)
    assert stopnotes.LEAD in text and text.count("Harvest before you stop") == 1
    assert "Harvest before you stop" not in prompt(root, capsys)


@pytest.mark.parametrize("module,name", [(harvest, "due"), (packages, "due"), (opensweep, "reminder")])
def test_each_note_that_can_wait_waits(project, tmp_path, monkeypatch, capsys, module, name):
    _home, _code, root = project
    monkeypatch.setattr(module, name, lambda *a, **k: "a note that can wait")
    path = chat(tmp_path / "t.jsonl", user("go"), said(ANSWER))
    assert stop(root, path) == hooks.OK
    assert "a note that can wait" in prompt(root, capsys)


def test_a_refused_ledger_draft_waits_too(project, tmp_path, monkeypatch, capsys):
    from awb import ledger
    _home, _code, root = project

    def refuse(*a):
        raise ledger.Refused("done: 1 link")
    monkeypatch.setattr(hooks, "draft_ledger", refuse)
    assert stop(root, chat(tmp_path / "t.jsonl", user("go"), said(ANSWER))) == hooks.OK
    assert "awb ledger add --project" in prompt(root, capsys)


@pytest.mark.parametrize("case", ["no answer yet", "side", "no session", "not kept"])
def test_a_note_holds_as_before_when_nothing_is_lost_or_it_could_be(project, tmp_path, monkeypatch, capsys, case):
    _home, _code, root = project
    entries = [user("go"), LIVE, result("b1")] + ([] if case == "no answer yet" else [said(ANSWER)])
    if case == "side":
        monkeypatch.setattr(side, "is_side_worktree", lambda root: True)
    if case == "not kept":
        monkeypatch.setattr(stopnotes, "keep", lambda *a: False)
    assert stop(root, chat(tmp_path / "t.jsonl", *entries), sid=None if case == "no session" else "s1") == hooks.BLOCK
    assert "Harvest before you stop" in capsys.readouterr().err


def test_a_note_waits_when_the_answer_is_held_for_another_reason(project, tmp_path, monkeypatch, capsys):
    """Replaces test_a_note_goes_along_when_the_answer_is_held_anyway (2026-12-23: the lessons text came along with the
    hold of a mail). The protected use stays: the note is not lost, the next prompt carries it once."""
    _home, _code, root = project
    monkeypatch.setattr(hooks, "draft_gate", lambda *a: ["show deliverables/offer.md only after a clean check"])
    path = chat(tmp_path / "t.jsonl", user("go"), LIVE, result("b1"), said(ANSWER))
    assert stop(root, path) == hooks.BLOCK
    err = capsys.readouterr().err
    assert err == "show deliverables/offer.md only after a clean check\n"
    assert prompt(root, capsys).count("Harvest before you stop") == 1
    assert "Harvest before you stop" not in prompt(root, capsys)


def test_a_held_reply_ends_with_the_whole_answer():
    assert "Your last message is then the whole answer" in hooks.STOP_FOOTER
    assert "your last message is the whole corrected answer" in hooks.FOOTER_RULE


def test_only_what_makes_the_answer_wrong_holds():
    assert set(ux.HELD_TOKENS) - set(stopnotes.WAITS) == {"drafts", "question", "next-step"}


@pytest.fixture
def lagging(project):  # noqa: F811
    """The project with one commit after its STATE.md."""
    from tests.test_status import STATE_TEXT, commit
    home, code, root = project
    now = int(time.time())                              # the commit of the spawn is of now
    commit(root, "STATE.md", STATE_TEXT, now + 100)
    commit(root, "notes.md", "a finding\n", now + 200)
    return home, code, root


def test_without_another_prompt_the_board_and_the_next_start_show_the_lag(lagging, tmp_path, capsys):
    """Nobody writes again (also a one-shot `claude -p`): the board, the console and the next session say it."""
    from awb.tcp import board
    from awb.tcp.web import projects_api
    home, code, root = lagging
    assert stop(root, chat(tmp_path / "t.jsonl", user("go"), said(ANSWER))) == hooks.OK
    seen = projects_api.board(home)
    assert seen["summary"]["lagging"] == 1
    for shown in (board.markdown(seen), board.page(seen)):
        assert "1 change(s) since: may be out of date" in shown and "1 lagging behind their work" in shown
    assert any("STATE.md is 1 commit(s) behind the work" in n for n in hooks._project_notes(home, root, "s2"))


def test_a_lag_that_is_gone_is_not_told(lagging, tmp_path, capsys):
    from tests.test_status import STATE_TEXT, commit
    home, _code, root = lagging
    assert stop(root, chat(tmp_path / "t.jsonl", user("go"), said(ANSWER))) == hooks.OK
    commit(root, "STATE.md", STATE_TEXT + "- the finding\n", int(time.time()) + 300)
    assert "lag behind" not in prompt(root, capsys)
    assert not any("behind the work" in n for n in hooks._project_notes(home, root, "s2"))


def test_a_resource_name_in_the_status_lines_still_holds(lagging, tmp_path, monkeypatch, capsys):
    """The console shows the two lines at once, so this one is not left for a prompt that may never come."""
    _home, _code, root = lagging
    monkeypatch.setattr(status, "resource_names", lambda *a: "the Status: line holds 1 name")
    assert stop(root, chat(tmp_path / "t.jsonl", user("go"), said(ANSWER))) == hooks.BLOCK
    assert "leave the project" in capsys.readouterr().err


@pytest.mark.parametrize("text", [
    "The ledger entry was not written because the command was denied.",
    "The mapping is checked and committed; here is the finished slide text.",
    "The slides are committed.", "Here is the corrected wording:",
    "Der Ledger-Eintrag wurde nicht geschrieben.", "Hier ist der fertige Folientext:"])
def test_a_remark_on_our_own_work_blocks_in_a_text_for_others(text):
    for mode in ("mail", "doc"):
        tells, _ = writing.check_text(text + "\n", mode=mode)
        assert [t for t in tells if t.cls == "draft-history" and t.blocking and "own work" in t.hint], text
    assert not [t for t in writing.check_text(text + "\n", mode="chat")[0] if t.cls == "draft-history" and t.blocking]


@pytest.mark.parametrize("text", [
    "The transaction is written and committed to the database.", "The ledger entry is written after the payment.",
    "If the command was denied, check the role of the user.", "Every change is reviewed and committed to the repository.",
    "Here is the price sheet for the three machines.", "Here is the full text of section 4.4.",
    "The team is committed to the date.", "The document is committed to the archive after 30 days."])
def test_a_statement_about_the_customers_system_stays_free(text):
    assert not [t for t in writing.check_text(text + "\n", mode="mail")[0] if t.cls == "draft-history"], text


def test_the_drafting_skill_names_the_rule_in_both_copies():
    for rel in ("plugin/skills/drafting/SKILL.md", "seal/work-claude/skills/drafting/SKILL.md"):
        assert "No remark on your own work" in (ROOT / rel).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- V23: a decision as a dialog

DIALOG = {"questions": [{"question": "Shall the summary carry the long table or the short one?", "header": "Table",
                         "options": [{"label": "Short", "description": "one page"}]}]}


def test_a_question_asked_in_the_dialog_counts_as_asked(project, tmp_path):
    home, _code, root = project
    ask = use("AskUserQuestion", DIALOG)
    due = lambda *e: chatquestions.due(home, root, chat(tmp_path / "t.jsonl", user("go"), *e, said(ASKED)))  # noqa: E731
    assert due(ask, result()) is None
    other = use("AskUserQuestion", {"questions": [{"question": "Which region holds the backups?"}]})
    assert due(other, result()) is not None                    # another question is still asked in the chat alone
    broken = [use("AskUserQuestion", {"questions": q}) for q in (None, "x", [None, {"question": 3}])]
    items(root)
    assert chatquestions.asked([b for e in broken for b in e["message"]["content"]]) == []


def test_a_skipped_dialog_still_needs_its_item(project, tmp_path):
    home, _code, root = project
    path = chat(tmp_path / "t.jsonl", user("go"), use("AskUserQuestion", DIALOG), result(error=True), said(ASKED))
    assert chatquestions.due(home, root, path) == chatquestions.LINE % chatquestions.dt.date.today().isoformat()


def test_the_owners_list_leaves_a_dialog_out(tmp_path):
    ask = use("AskUserQuestion", DIALOG)
    path = tmp_path / "t.jsonl"
    chat(path, user("go"), ask, result(), said(ASKED))
    assert chatquestions.unanswered(path) == []
    chat(path, user("go"), ask, result(error=True), said(ASKED))
    assert len(chatquestions.unanswered(path)) == 1


def test_the_dialog_is_open_to_a_project_session():
    assert "AskUserQuestion" not in hooks.DENIED_TOOLS
    assert not re.fullmatch(toolguard.GUARD_MATCHER, "AskUserQuestion")
    for name in ("settings.json", "managed-settings.json"):
        assert "AskUserQuestion" not in (ROOT / "seal" / "work-claude" / name).read_text(encoding="utf-8")


def test_a_held_question_is_counted_by_its_token():
    assert "question" in ux.HELD_TOKENS


# --------------------------------------------------------------------------- V20 and V23: the rules of a project


@pytest.mark.parametrize("kind", ["project", "query"])
def test_the_template_carries_both_rules_once_within_its_lines(kind):
    text = projects._claude("tcp-q7m4", kind, fx.CUSTOMER_CODE)
    assert text.count(projects.READING_RULE) == 1 and text.count(projects.DIALOG_RULE) == 1
    assert text.count("\n") <= projects.MAX_CLAUDE_LINES
    assert text.count("Never open an original or the vault.") == 1
    for must in ("Понял так: ...", "Если ты про ..., скажи.", "cannot be undone", "two readings"):
        assert must in projects.READING_RULE
    for must in ("AskUserQuestion", "at most four", "recommended option first", "OPEN.md", "claude -p"):
        assert must in projects.DIALOG_RULE
    assert len(projects.READING_RULE) + len(projects.DIALOG_RULE) < 1000


def test_an_ask_project_is_told_how_to_read_him():
    assert projects.READING_RULE in projects._claude_ask("tcp-q7m4")


def test_the_sync_brings_both_rules_to_an_older_project_once(tmp_path):
    root = old_project(tmp_path)
    rulesync.sync_project(root)
    text = (root / "CLAUDE.md").read_text(encoding="utf-8")
    for rule in (projects.READING_RULE, projects.DIALOG_RULE, "Never open an original or the vault."):
        assert text.count(rule) == 1
    assert rulesync.sync_project(root) == []


def test_yesterdays_template_becomes_todays(tmp_path):
    new = projects._claude("tcp-q7m4", "project", fx.CUSTOMER_CODE)
    old = new.replace(" " + projects.NO_ORIGINAL, "").replace(
        "- %s %s\n" % (projects.READING_RULE, projects.DIALOG_RULE), "- " + projects.NO_ORIGINAL + "\n")
    assert old != new and old.count("\n") == new.count("\n")
    (tmp_path / "CLAUDE.md").write_text(old, encoding="utf-8")
    assert rulesync.sync_project(tmp_path) == ["CLAUDE.md"]
    assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8") == new


@pytest.mark.parametrize("kind", ["project", "query"])
def test_a_letter_is_never_an_open_item_in_a_project(kind, tmp_path):
    """His word of 2026-12-25: no line, question or reminder about a letter he sends himself."""
    text = projects._claude("tcp-q7m4", kind, fx.CUSTOMER_CODE)
    assert text.count(projects.LETTER_RULE) == 1 and "never an open item" in projects.LETTER_RULE
    assert projects.LETTER_RULE in projects._claude_ask("tcp-q7m4")
    (tmp_path / "CLAUDE.md").write_text(text.replace(" " + projects.LETTER_RULE, ""), encoding="utf-8")
    assert rulesync.sync_project(tmp_path) == ["CLAUDE.md"]
    assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8") == text
    assert rulesync.sync_project(tmp_path) == []


def test_the_work_rules_and_the_side_brief_say_the_same():
    rules = (ROOT / "seal" / "work-claude" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "by the question dialog" in rules and "in the text at most one question per reply" in rules
    assert "question dialog" in rulesync.NOTICE
    assert "question for the owner" in side.PREAMBLE


# --------------------------------------------------------------------------- awb close of a query


def refusal(code, caller):
    """The line a session reads for a project whose kind has no tenant, asked in its folder (caller) or elsewhere."""
    from awb import labclient
    from awb.tcp import keys, labadmin
    svc = SimpleNamespace(_console_uid=lambda: -2, _project_row=lambda c: SimpleNamespace(kind="query"),
                          _granted=lambda c: False, _unbound=lambda p, c, what: keys.Refused(what))
    with pytest.raises(Exception) as err:
        labadmin._project(svc, {"project": code}, -1, caller)
    return labclient._service_error({"ok": False, "error": str(err.value),
                                     "refusal": keys.refusal_line(str(err.value))})


@pytest.mark.parametrize("inside", [True, False])
@pytest.mark.parametrize("kind,runs,closes", [("query", False, True), ("query", True, False),
                                              ("project", False, False)])
def test_a_query_without_lab_runs_closes_without_a_word_on_buckets(home, register_path, monkeypatch, capsys, kind,
                                                                   runs, closes, inside):
    pr = projects.spawn(home, kind, "a goal", fx.CUSTOMER_CODE, register_path)
    if runs:
        folder = Path(pr.path) / "notes" / "lab-runs"
        folder.mkdir(parents=True)
        (folder / "lab-20261126-100000-abcd.log").write_text("x\n", encoding="utf-8")
    said_ = "awb lab: " + refusal(pr.code, pr.code if inside else None)
    monkeypatch.setattr(cli.config, "is_work_user", lambda: sys._getframe(1).f_code.co_name == "_kept_buckets")
    monkeypatch.setattr(cli, "_delegate", lambda *a: print(said_, file=sys.stderr) or 2)
    assert (cli.main(["close", pr.code]) == 0) is closes
    assert ("kept buckets" in capsys.readouterr().err) is not closes
