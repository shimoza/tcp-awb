"""`awb write translate` through the client of the user who runs it (tcp-bytg ask 2026-11-21-13).

The work user cannot read the key of the Ask path, so a working session had no model path: 67 German and Russian
copies were made by hand along prompt files. A session is a client with a login of its own, so the command now starts
that client once per language for one answer with no tool, and falls back to the prompt file when the client gives
none. The hooks read the mark of such a call: no project files, no claim and no hold, every check kept.

The client here is a planted script; no test starts a real one (tests/conftest.py names no client). Every text is
invented.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from awb import cli, hooks, sessions, translate
from awb.tcp import ask
from tests.test_dmz_hooks import PRIVATE_KEY
from tests.test_hooks import CODE, fake_review, project, run_hook  # noqa: F401
from tests.test_status import STATE_TEXT, T0, commit, git
from tests.test_translate import GERMAN, RUSSIAN, SOURCE, FakeModel, draft  # noqa: F401

CLIENT = r"""#!%(python)s -I
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
plan = json.load(open(os.path.join(here, "plan.json"), encoding="utf-8"))
argv = sys.argv[1:]
system = argv[argv.index("--system-prompt") + 1]
lang = next(k for k, name in plan["names"].items() if "into %%s" %% name in system)
with open(os.path.join(here, "calls.jsonl"), "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"argv": argv, "cwd": os.getcwd(), "stdin": sys.stdin.read(), "lang": lang,
                         "env": {k: v for k, v in os.environ.items() if k.startswith(("AWB_TRANSLATE", "CLAUDE"))}})
             + "\n")
time.sleep(plan.get("sleep", 0))
if plan.get("garbage"):
    print("not json")
    sys.exit(plan.get("rc", 0))
answer = {"type": "result", "subtype": "success", "is_error": bool(plan.get("error")),
          "stop_reason": plan.get("stop", "end_turn"), "num_turns": 1,
          "result": plan["error"] if plan.get("error") else plan["answers"].get(lang, "")}
print(json.dumps(answer))
sys.exit(plan.get("rc", 1 if plan.get("error") else 0))
"""


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A planted client: plan(**what) says what it answers, calls() what it was started with."""
    folder = tmp_path / "client"
    folder.mkdir()
    exe = folder / "claude"
    exe.write_text(CLIENT % {"python": sys.executable}, encoding="utf-8")
    exe.chmod(0o755)
    monkeypatch.setenv(translate.CLIENT_ENV, str(exe))
    monkeypatch.setattr(translate, "default_sender", lambda: None)          # the work user: no key of the Ask path

    class Planted:
        def plan(self, **what):
            what.setdefault("answers", {"de": GERMAN, "ru": RUSSIAN})
            what["names"] = translate.NAMES
            (folder / "plan.json").write_text(json.dumps(what), encoding="utf-8")

        def calls(self) -> list[dict]:
            f = folder / "calls.jsonl"
            return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines()] if f.is_file() else []

    planted = Planted()
    planted.plan()
    return planted


def run(draft, *more):  # noqa: F811
    return cli.main(["write", "translate", str(draft), "--to", "de", "--to", "ru", *more])


def test_the_suite_names_no_client_so_no_test_starts_a_model_call():
    assert os.environ.get(translate.CLIENT_ENV) == "" and translate.default_client() is None


def test_the_work_user_gets_both_versions_through_its_client(draft, client, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setenv("CLAUDECODE", "1")                  # the command runs inside a session of the client
    assert run(draft) == 0
    out = capsys.readouterr().out
    assert "model  sonnet through the client of this user" in out
    assert "German  written next to the source as <file>.de.md" in out
    assert "Russian  written next to the source as <file>.ru.md" in out
    assert (draft.parent / "offer.de.md").read_text(encoding="utf-8") == GERMAN
    assert (draft.parent / "offer.ru.md").read_text(encoding="utf-8") == RUSSIAN
    assert not (draft.parent.parent / "reviews").exists()                  # no prompt file: nothing to do by hand
    calls = client.calls()
    assert [c["lang"] for c in calls] == ["de", "ru"]
    for c in calls:
        a = c["argv"]
        # one answer: no tool, no MCP server, no command, no settings file, no saved session, the rules as system
        assert a[0] == "-p" and a[a.index("--model") + 1] == "sonnet" and a[a.index("--tools") + 1] == ""
        assert a[a.index("--setting-sources") + 1] == "" and a[a.index("--output-format") + 1] == "json"
        for flag in ("--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
            assert flag in a
        assert "Keep every number as digits" in a[a.index("--system-prompt") + 1]
        assert c["stdin"] == SOURCE and SOURCE not in " ".join(a)          # the draft on standard input only
        assert c["cwd"] == str(draft.parent.parent)                        # the project: a sealed host refuses others
        assert c["env"].get(translate.CALL_ENV) == "1" and "CLAUDECODE" not in c["env"]
    assert translate.CALL_ENV == hooks.ONE_ANSWER_ENV


def test_model_names_the_model_of_the_client_and_a_bad_one_is_refused(draft, client, capsys):  # noqa: F811
    assert run(draft, "--model", "opus") == 0
    assert "model  opus through the client of this user" in capsys.readouterr().out
    assert all(c["argv"][c["argv"].index("--model") + 1] == "opus" for c in client.calls())
    assert run(draft, "--model", "opus --dangerously-skip-permissions") == 2
    assert "MODEL is a model alias or id" in capsys.readouterr().err
    assert run(draft, "--model", "-p") == 2
    assert len(client.calls()) == 2


@pytest.mark.parametrize("plan, reason", [
    ({"error": "Failed to authenticate: OAuth session expired and could not be refreshed"},
     "the client ended with an error: Failed to authenticate: OAuth session expired"),
    ({"rc": 1}, "the client ended with exit 1 and no finished answer"),
    ({"garbage": True, "rc": 3}, "exit 3 and no answer the command can read"),
    ({"stop": "max_tokens"}, "the model gave no full translation (max_tokens)"),
    ({"stop": "refusal"}, "the model gave no full translation (refusal)"),
    ({"answers": {"de": "  \n", "ru": ""}}, "the model answered with no text"),
])
def test_a_client_without_an_answer_leaves_the_prompt_files_and_says_why(draft, client, capsys, plan, reason):  # noqa: F811
    client.plan(**plan)
    assert run(draft) == 3
    cap = capsys.readouterr()
    # standard output keeps its one line; the reason is one line per language on standard error
    assert cap.out.count("\n") == 1 and cap.out.startswith(
        "no model path for this user: the prompts are in reviews/.translate/ as <file>.de.prompt.md, "
        "<file>.ru.prompt.md")
    err = cap.err.splitlines()
    assert len(err) == 2 and err[0].startswith("awb write translate: the client gave no German translation: " + reason)
    assert err[1].startswith("awb write translate: the client gave no Russian translation: ")
    for text in (SOURCE, GERMAN, RUSSIAN):                 # a reason never carries a line of the draft
        assert text.splitlines()[2] not in cap.err
    prompt = (draft.parent.parent / "reviews" / ".translate" / "offer.de.prompt.md").read_text(encoding="utf-8")
    assert "into German" in prompt and SOURCE.strip() in prompt and "--verify" in prompt
    assert not (draft.parent / "offer.de.md").exists() and not (draft.parent / "offer.ru.md").exists()


def test_an_error_answer_is_never_taken_as_the_translation(draft, client, capsys):  # noqa: F811
    """The client puts its error text where the answer would be: with exit 0 it must still not land in the file."""
    client.plan(error="Credit balance is too low", rc=0)
    assert run(draft) == 3
    assert "Credit balance is too low" in capsys.readouterr().err
    assert not (draft.parent / "offer.de.md").exists()


def test_a_client_that_hangs_is_stopped_at_the_time_limit(draft, client, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(translate, "CLIENT_TIMEOUT", 1)
    client.plan(sleep=20)
    assert cli.main(["write", "translate", str(draft), "--to", "de"]) == 3
    assert "the client gave no German translation: no answer within 1 seconds" in capsys.readouterr().err


def test_one_language_without_an_answer_keeps_the_other(draft, client, capsys):  # noqa: F811
    client.plan(answers={"de": GERMAN, "ru": ""})
    assert run(draft) == 3
    cap = capsys.readouterr()
    assert "<file>.ru.prompt.md" in cap.out and "<file>.de.prompt.md" not in cap.out
    assert (draft.parent / "offer.de.md").read_text(encoding="utf-8") == GERMAN
    assert not (draft.parent / "offer.ru.md").exists()


def test_a_lost_number_in_the_client_answer_refuses_as_on_the_ask_path(draft, client, capsys):  # noqa: F811
    client.plan(answers={"de": GERMAN.replace("2,5 EUR", "3 EUR"), "ru": RUSSIAN})
    assert run(draft) == 1
    out = capsys.readouterr().out
    assert "German  refused, the model's text is in the prompt folder" in out
    assert not (draft.parent / "offer.de.md").exists()
    assert (draft.parent.parent / "reviews" / ".translate" / "offer.de.refused.md").is_file()
    assert (draft.parent / "offer.ru.md").is_file()


def test_the_ask_path_comes_first_and_the_client_second(draft, client, tmp_path, monkeypatch, capsys):  # noqa: F811
    """Replaces test_the_ask_path_is_the_only_model_path: the key decides the first path as before, and a user
    without it has the client."""
    model = FakeModel({"de": GERMAN, "ru": RUSSIAN})
    monkeypatch.setattr(translate, "default_sender", lambda: (model, "test-key"))
    assert run(draft) == 0
    assert len(model.bodies) == 2 and client.calls() == []
    assert "through the client" not in capsys.readouterr().out


def test_the_key_of_the_ask_path_decides_the_first_path(tmp_path, monkeypatch):
    """The asserts of test_the_ask_path_is_the_only_model_path, which this test replaces."""
    monkeypatch.setattr(ask, "KEY_FILE", tmp_path / "missing.key")
    assert translate.default_sender() is None
    key = tmp_path / "anthropic.key"
    key.write_text("planted-key\n", encoding="utf-8")
    monkeypatch.setattr(ask, "KEY_FILE", key)
    assert translate.default_sender() == (ask.post, "planted-key")


def test_without_a_client_binary_there_is_no_second_path(draft, tmp_path, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(translate, "default_sender", lambda: None)
    plain = tmp_path / "not-a-program"
    plain.write_text("text\n", encoding="utf-8")
    for named in ("", str(tmp_path / "missing"), str(plain), str(tmp_path)):
        monkeypatch.setenv(translate.CLIENT_ENV, named)
        assert translate.default_client() is None
    assert run(draft) == 3
    cap = capsys.readouterr()
    assert cap.out.startswith("no model path for this user: the prompts are in ") and cap.err == ""


def test_verify_starts_no_client(draft, client, capsys):  # noqa: F811
    (draft.parent / "offer.de.md").write_text(GERMAN, encoding="utf-8")
    assert cli.main(["write", "translate", str(draft), "--to", "de", "--verify"]) == 0
    assert client.calls() == [] and "German  proved next to the source" in capsys.readouterr().out


# --------------------------------------------------------------------------- the hooks of such a call


@pytest.fixture
def one_answer(monkeypatch):
    monkeypatch.setenv(hooks.ONE_ANSWER_ENV, "1")


def lagging(project, monkeypatch):  # noqa: F811
    (project / "STATE.md").write_text(STATE_TEXT, encoding="utf-8")
    git(project, "init", "-q")
    commit(project, "STATE.md", STATE_TEXT, T0)
    commit(project, "notes.md", "a finding\n", T0 + 100)
    fake_review(monkeypatch, [])


def test_the_stop_of_a_translate_call_is_never_held(project, monkeypatch, capsys):  # noqa: F811
    """A held stop makes the model answer again, and that second answer would be the translation."""
    lagging(project, monkeypatch)
    code, _, err = run_hook("stop", {"cwd": str(project)}, monkeypatch, capsys)
    assert code == 2 and "lag behind 1 commit(s)" in err                   # a session of the project is held
    monkeypatch.setenv(hooks.ONE_ANSWER_ENV, "1")
    assert run_hook("stop", {"cwd": str(project)}, monkeypatch, capsys) == (0, "", "")
    monkeypatch.setenv(hooks.ONE_ANSWER_ENV, "yes")                        # only the value the command sets
    assert run_hook("stop", {"cwd": str(project)}, monkeypatch, capsys)[0] == 2


def test_the_start_of_a_translate_call_carries_no_project_file_and_takes_no_claim(home, project, one_answer,  # noqa: F811
                                                                                  monkeypatch, capsys):
    assert run_hook("session-start", {"cwd": str(project), "session_id": "translate-call"}, monkeypatch, capsys) \
        == (0, "", "")
    # the project is still free for its own session
    assert sessions.claim(home, CODE, "main-session") is None
    monkeypatch.delenv(hooks.ONE_ANSWER_ENV)
    code, out, _ = run_hook("session-start", {"cwd": str(project), "session_id": "second"}, monkeypatch, capsys)
    assert code == 0 and "Workbench project %s." % CODE in out and "another session" in out


def test_the_prompt_of_a_translate_call_gets_no_note_and_keeps_the_key_check(home, project, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(hooks, "_kb_text", lambda data: "Known from the knowledge base: KB-0014 live")
    data = {"cwd": str(project), "session_id": "translate-call", "prompt": SOURCE}
    code, out, _ = run_hook("prompt", data, monkeypatch, capsys)
    assert code == 0 and "Known from the knowledge base" in out            # a session of the project gets the block
    monkeypatch.setenv(hooks.ONE_ANSWER_ENV, "1")
    assert run_hook("prompt", data, monkeypatch, capsys) == (0, "", "")
    code, out, err = run_hook("prompt", dict(data, prompt=SOURCE + PRIVATE_KEY), monkeypatch, capsys)
    assert code == 2 and "private-key" in err and out == ""
