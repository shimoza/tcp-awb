"""A copy counts as checked only when the second model answered in the asked form (awb/crosscheck.py).

The prompt asks for the word NONE or one finding object per line. Any other answer leaves the copy out of
checked.tsv and the run ends as failed. A run without a model path ends with the error exit, a cap with exit 3.
The control lines of the nightly run must give a finding. Invented names only; the model is a stand-in."""
from __future__ import annotations

import json

import pytest

from awb import crosscheck as cc
from tests import fixtures as fx
from tests.test_anon_crosscheck import CUST, PERSON, _copy, _finder


def _says(text: str):
    def send(system, user, cwd):
        return cc.Answer(text, tokens=10)
    return send


def _checked(home) -> list[list[str]]:
    return cc._rows(cc.folder(home) / cc.CHECKED_NAME, cc.CHECKED_HEAD)


ARRAY = json.dumps([{"line": 1, "kind": "person", "text": PERSON}])
CUT = json.dumps({"line": 1, "kind": "person", "text": PERSON})[:-9]


@pytest.mark.parametrize("answer", ["", "   \n", "I cannot help with this text.", ARRAY, CUT, "NONE found",
                                    json.dumps({"line": 1, "kind": "person", "text": PERSON}) + "\nThat is all."])
def test_an_answer_in_another_form_leaves_the_copy_unchecked_and_the_run_failed(home, answer):
    _copy(home, CUST, "F-AB2C.md", "The contact is %s.\n" % PERSON)
    res = cc.run(home, sender=_says(answer))
    assert _checked(home) == []
    assert (res.files, res.unread, res.cause) == (0, 1, "unread")
    assert res.end.startswith("failed: 1 copies not read")
    assert "1 not read" in cc.run_line(res)
    runs = (cc.folder(home) / cc.RUNS_NAME).read_text(encoding="utf-8").splitlines()
    assert "failed: 1 copies not read" in runs[-1]
    # the copy is sent again at the next run and is checked once the answer has the form
    again = cc.run(home, sender=_finder(PERSON))
    assert (again.files, again.unread, again.end) == (1, 0, "done")
    assert [r[:2] for r in _checked(home)] == [[CUST, "F-AB2C.md"]]


def test_the_asked_forms_are_read(home):
    assert cc.answer_read("NONE") and cc.answer_read(" NONE\n")
    assert cc.answer_read(json.dumps({"line": 1, "kind": "person", "text": "x"}) + ",\n\n"
                          + json.dumps({"line": 2, "kind": "odd", "text": "y"}))
    assert not cc.answer_read(json.dumps({"line": "1", "text": "x"}))
    assert not cc.answer_read(json.dumps({"line": True, "text": "x"}))
    _copy(home, CUST, "F-AB2C.md", "Nothing here.\n")
    res = cc.run(home, sender=_says("NONE"))
    assert (res.files, res.unread, res.end, res.cause) == (1, 0, "done", "")


def test_one_part_in_another_form_keeps_the_whole_copy_unchecked_and_its_findings(home):
    body = ["Line %d of the design." % i for i in range(1, 2001)]
    body[0] = "The contact is %s." % PERSON
    _copy(home, CUST, "F-AB2C.md", "\n".join(body) + "\n")
    good = _finder(PERSON)
    calls = []

    def send(system, user, cwd):
        calls.append(1)
        return good(system, user, cwd) if len(calls) == 1 else cc.Answer("", tokens=10)

    res = cc.run(home, sender=send)
    assert len(calls) > 1 and (res.files, res.unread, res.new) == (0, 1, 1)
    assert _checked(home) == [] and [r[4] for r in cc.findings(home)] == ["1"]


def test_the_exit_is_3_for_a_cap_only(home, monkeypatch):
    _copy(home, CUST, "F-AB2C.md", "The contact is %s.\n" % PERSON)
    monkeypatch.setattr(cc, "model_of", lambda override=None: ("test-model", "login"))
    monkeypatch.setattr(cc, "default_sender", lambda model, pot: None)
    assert cc.main(["crosscheck"]) == cc.EXIT_ERROR                      # no model path
    assert cc.run(home).cause == "no-path"
    assert cc.main(["crosscheck", "--max-tokens", "10"]) == cc.EXIT_STOPPED   # the cap, before any call

    def broken(system, user, cwd):
        raise cc.CrossError("the client ended with exit 1 and no finished answer")
    monkeypatch.setattr(cc, "default_sender", lambda model, pot: broken)
    assert cc.main(["crosscheck"]) == cc.EXIT_ERROR                      # a failed call
    monkeypatch.setattr(cc, "default_sender", lambda model, pot: _says(""))
    assert cc.main(["crosscheck"]) == cc.EXIT_ERROR                      # nothing read
    assert _checked(home) == []


def test_a_cap_after_a_read_copy_is_exit_3(home, monkeypatch):
    for n in "ABCD":
        _copy(home, CUST, "F-AB2%s.md" % n, "The contact is %s.\n" % PERSON)
    send = _finder(PERSON, cc.CANARY[0].split()[-2])
    monkeypatch.setattr(cc, "model_of", lambda override=None: ("test-model", "login"))
    monkeypatch.setattr(cc, "default_sender", lambda model, pot: send)
    assert cc.main(["crosscheck", "--max-usd", "0.03"]) == cc.EXIT_STOPPED
    assert len(_checked(home)) == 2                                      # the control lines and two copies


def test_the_control_lines_go_first_and_no_finding_on_them_fails_the_run(home, monkeypatch):
    _copy(home, CUST, "F-AB2C.md", "Nothing here.\n")
    sent = []

    def blind(system, user, cwd):
        sent.append(user)
        return cc.Answer("NONE", tokens=10)

    res = cc.run(home, sender=blind, canary=True)
    assert len(sent) == 1 and cc.CANARY[0] in sent[0]
    assert res.end == "failed: the model path reported no finding on the control lines" and res.cause == "failed"
    assert _checked(home) == [] and cc.findings(home) == []
    monkeypatch.setattr(cc, "model_of", lambda override=None: ("test-model", "login"))
    monkeypatch.setattr(cc, "default_sender", lambda model, pot: blind)
    assert cc.main(["crosscheck"]) == cc.EXIT_ERROR

    seeing = _finder("Pomblet")
    res = cc.run(home, sender=seeing, canary=True)
    assert len(seeing.sent) == 2 and (res.files, res.end) == (1, "done")
    assert cc.findings(home) == []                                       # the control lines are never logged
    assert fx.PLANTED_PERSON in cc.CANARY[0]                             # the invented name of the fixtures


def test_no_copy_to_read_sends_no_control_lines(home):
    sent = []

    def send(system, user, cwd):
        sent.append(user)
        return cc.Answer("NONE")
    assert cc.run(home, sender=send, canary=True).end == "done" and sent == []


def test_the_ask_path_refuses_an_answer_that_was_cut(home):
    class Ask:
        DAILY_TOKENS = 300_000
        AskError = RuntimeError
        spent = []
        reason = "max_tokens"

        @classmethod
        def budget_left(cls):
            return 40, 300_000

        @classmethod
        def post(cls, body, key):
            return {"content": [{"type": "text", "text": "NONE"}], "stop_reason": cls.reason,
                    "usage": {"input_tokens": 50, "output_tokens": 2}}

        @classmethod
        def spend(cls, tokens, questions=0):
            cls.spent.append((tokens, questions))

    path = cc.AskPath(Ask, "k", "m-1")
    with pytest.raises(cc.CrossError):
        path(cc.SYSTEM, "1| a line", home.shared)
    assert Ask.spent == [(52, 0)]                                        # the call is still counted
    Ask.reason = "end_turn"
    assert path(cc.SYSTEM, "1| a line", home.shared).text == "NONE"
