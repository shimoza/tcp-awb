"""`awb anon crosscheck` (awb/crosscheck.py, docs/pii-crosscheck.md): a second model reads the anonymised copies, a
finding is logged as kind and file:line without its value, nothing outside the outbox is read, the cap stops the
run and a confirmed miss becomes a register form. Every name is one of tests/fixtures.py; the model is a function
of the test.
"""
from __future__ import annotations

import builtins
import json
import os
from pathlib import Path

import pytest

from awb import config, crosscheck as cc, register
from tests import fixtures as fx

ROOT = Path(__file__).resolve().parent.parent
CUST = fx.CUSTOMER_CODE
PERSON = fx.PLANTED_PERSON            # unregistered: the name finder of this test "missed" it
COMPANY = fx.PLANTED_CANDIDATE


def _copy(p: config.Paths, code: str, name: str, text: str) -> Path:
    d = p.outbox / code
    d.mkdir(parents=True, exist_ok=True)
    f = d / name
    f.write_text(text, encoding="utf-8")
    return f


def _finder(*names: str):
    """A stand-in for the second model: it answers with every line that carries one of `names`, as the prompt asks.
    It records what it was sent."""
    sent: list[str] = []

    def send(system: str, user: str, cwd) -> cc.Answer:
        sent.append(user)
        out = []
        for line in user.split("\n"):
            n, _, body = line.partition("| ")
            for name in names:
                if name in body:
                    out.append(json.dumps({"line": int(n), "kind": "person" if name == PERSON else "company",
                                           "text": name}))
        return cc.Answer("\n".join(out) or "NONE", tokens=100, usd=0.01)

    send.sent = sent
    return send


def _state_text(p: config.Paths) -> str:
    return "".join(f.read_text(encoding="utf-8") for f in sorted(cc.folder(p).iterdir()))


def test_a_planted_name_is_found_and_logged_by_kind_and_place_without_its_value(home, capsys):
    _copy(home, CUST, "F-AB2C.md", "# Notes\n\n[person 1] asked for a call.\nThe contact is %s of %s.\n" % (
        PERSON, CUST))
    send = _finder(PERSON)
    lines: list[str] = []
    res = cc.run(home, sender=send, progress=lines.append)
    assert (res.files, res.new, res.end) == (1, 1, "done")
    row = cc.findings(home)[0]
    start = "The contact is ".__len__() + 1
    assert row[:10] == ["XC-0001", row[1], CUST, "F-AB2C.md", "4", str(start), str(start + len(PERSON) - 1),
                        "person", res.model, cc.CANDIDATE]
    # the value is in no file of the log, no line of the run and no line of the commands
    shown = _state_text(home) + "\n".join(lines) + cc.run_line(res) + "\n".join(cc.log_lines(home, True)) \
        + cc.status_line(home)
    fx.assert_no_fixture_name(shown, "the crosscheck log")
    for word in PERSON.split():
        assert word not in shown
    assert cc.main(["crosscheck", "log"]) == 0
    out = capsys.readouterr()
    assert "XC-0001 candidate person %s/F-AB2C.md:4" % CUST in out.out
    assert PERSON.split()[0] not in out.out + out.err


def test_a_replacement_of_the_filter_and_words_that_are_not_on_the_line_are_no_finding(home):
    _copy(home, CUST, "F-AB2C.md", "[person 1] of %s wrote.\nNothing else here.\n" % CUST)

    def send(system, user, cwd):
        return cc.Answer("\n".join(json.dumps(x) for x in (
            {"line": 1, "kind": "person", "text": "[person 1]"},
            {"line": 1, "kind": "company", "text": CUST},
            {"line": 2, "kind": "person", "text": PERSON},        # not in the text at all
            {"line": 99, "kind": "person", "text": "Nothing"},
        )) + "\nsome prose the model added", tokens=10)

    res = cc.run(home, sender=send)
    assert (res.new, res.lost) == (0, 4)
    assert cc.findings(home) == []


def test_an_unchanged_copy_is_not_sent_again_and_a_changed_one_is(home):
    f = _copy(home, CUST, "F-AB2C.md", "The contact is %s.\n" % PERSON)
    send = _finder(PERSON)
    assert cc.run(home, sender=send).files == 1
    again = cc.run(home, sender=send)
    assert (again.files, again.skipped, again.new) == (0, 1, 0) and len(send.sent) == 1
    f.write_text("Line one.\nThe contact is %s.\n" % PERSON, encoding="utf-8")
    third = cc.run(home, sender=send)
    assert (third.files, third.new) == (1, 1)
    assert [r[4] for r in cc.findings(home)] == ["1", "2"]


def test_only_copies_of_the_outbox_are_read_and_sent(home, tmp_path, monkeypatch):
    """A link out of the outbox, a report, a file with another name and the vault itself never reach the model, and
    no file outside the outbox and the state folder of the command is opened."""
    _copy(home, CUST, "F-AB2C.md", "Clean line.\nThe contact is %s.\n" % PERSON)
    _copy(home, "tcp-q7m4", "mail-2026-12-01-1.md", "A paste copy with %s.\n" % PERSON)
    # the traps: each carries the second planted name, which must never be sent
    trap = "from the vault: %s\n" % COMPANY
    original = home.originals / CUST
    original.mkdir(parents=True, exist_ok=True)
    (original / "F-AB2C.md").write_text(trap, encoding="utf-8")
    (home.vault / "reports").mkdir(exist_ok=True)
    (home.vault / "reports" / "F-ZZ22.md").write_text(trap, encoding="utf-8")
    os.symlink(original / "F-AB2C.md", home.outbox / CUST / "F-ZZ22.md")           # a link named like a copy
    os.symlink(original, home.outbox / "CUST-ZZ22")                                # a folder link named like a code
    _copy(home, CUST, "intake-report.md", trap)                                  # a report is not a copy
    _copy(home, CUST, "notes.md", trap)
    _copy(home, "not-a-code", "F-AB2C.md", trap)
    outside = tmp_path / "elsewhere" / CUST
    outside.mkdir(parents=True)
    (outside / "F-AB2C.md").write_text(trap, encoding="utf-8")

    opened: list[str] = []
    real_open, real_os_open = builtins.open, os.open

    def note(path, dir_fd=None):
        if isinstance(path, int):
            return
        path = os.fspath(path)
        if dir_fd is not None:
            path = os.path.join(os.readlink("/proc/self/fd/%d" % dir_fd), path)
        opened.append(os.path.abspath(path))

    def spy_open(file, *a, **k):
        note(file)
        return real_open(file, *a, **k)

    def spy_os_open(path, flags, mode=0o777, *, dir_fd=None):
        note(path, dir_fd)
        return real_os_open(path, flags, mode, dir_fd=dir_fd)

    send = _finder(PERSON, COMPANY)
    from awb import budget, projects, side, translate, vault     # noqa: F401  (loaded before the spy: imports open files)
    monkeypatch.setattr(cc, "model_of", lambda override=None: ("test-model", "login"))
    monkeypatch.setattr(cc, "_client_cwd", lambda p, code: p.shared)
    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(os, "open", spy_os_open)
    res = cc.run(home, sender=send)
    monkeypatch.setattr(builtins, "open", real_open)
    monkeypatch.setattr(os, "open", real_os_open)

    assert res.files == 2 and res.new == 2
    assert COMPANY not in "\n".join(send.sent) and "from the vault" not in "\n".join(send.sent)
    allowed = (os.path.realpath(home.outbox), os.path.realpath(cc.folder(home)))
    assert opened, "the spy saw no open"
    strays = [o for o in opened if not os.path.realpath(o).startswith(allowed) and os.path.realpath(o) != os.path.realpath(home.shared)]
    assert strays == []
    assert not any(os.path.realpath(o).startswith(os.path.realpath(home.vault)) for o in opened)
    with pytest.raises(cc.CrossError):
        cc.read_copy(home, CUST, "F-ZZ22.md")                    # the link
    with pytest.raises(cc.CrossError):
        cc.read_copy(home, "CUST-ZZ22", "F-AB2C.md")             # the folder link
    with pytest.raises(cc.CrossError):
        cc.read_copy(home, CUST, "../../tcp-vault/register.tsv")
    with pytest.raises(cc.CrossError):
        cc.read_copy(home, "..", "F-AB2C.md")


def test_the_token_cap_stops_the_run_before_the_call_that_would_pass_it(home):
    for n in "ABCD":
        _copy(home, CUST, "F-AB2%s.md" % n, "The contact is %s.\n" % PERSON)
    send = _finder(PERSON)
    one = cc.estimate(cc.SYSTEM, "1| The contact is %s.\n2| " % PERSON)
    res = cc.run(home, sender=send, max_tokens=one + 150)
    # each call reported 100 tokens: 200 used and the estimate of the third call would pass the cap
    assert len(send.sent) == 2 and res.files == 2
    assert res.end.startswith("stopped: the token cap") and res.tokens == 200
    assert cc.main(["crosscheck", "--max-tokens", "10"]) == cc.EXIT_STOPPED
    # the copies that were not read wait for the next run
    rest = cc.run(home, sender=send)
    assert rest.end == "done" and rest.files == 4 - res.files
    assert len(cc.findings(home)) == 4
    runs = (cc.folder(home) / cc.RUNS_NAME).read_text(encoding="utf-8").splitlines()
    assert len(runs) == 4 and "stopped" in runs[1] and runs[3].endswith("done")


def test_the_cost_cap_stops_the_run_by_the_cost_the_client_reports(home):
    for n in "ABCD":
        _copy(home, CUST, "F-AB2%s.md" % n, "The contact is %s.\n" % PERSON)
    send = _finder(PERSON)                 # 0.01 USD a call
    res = cc.run(home, sender=send, max_usd=0.02)
    assert len(send.sent) == 2 and res.end.startswith("stopped: the cost cap")
    assert abs(res.usd - 0.02) < 1e-9


def test_a_path_that_reports_no_usage_counts_with_the_estimate(home):
    for n in "ABC":
        _copy(home, CUST, "F-AB2%s.md" % n, "Nothing here.\n")
    calls = []

    def send(system, user, cwd):
        calls.append(1)
        return cc.Answer("NONE")

    one = cc.estimate(cc.SYSTEM, "1| Nothing here.\n2| ")
    res = cc.run(home, sender=send, max_tokens=2 * one)
    assert len(calls) == 2 and res.tokens == 2 * one and res.end.startswith("stopped")


def test_no_model_path_stops_the_run_and_never_takes_the_other_pot(home, monkeypatch):
    _copy(home, CUST, "F-AB2C.md", "The contact is %s.\n" % PERSON)
    asked = []
    monkeypatch.setattr(cc, "model_of", lambda override=None: ("test-model", "login"))
    monkeypatch.setattr(cc, "default_sender", lambda model, pot: asked.append(pot))
    res = cc.run(home)
    assert asked == ["login"] and res.end == "stopped: no model path for the pot login here" and res.files == 0


def test_a_long_copy_goes_in_parts_with_its_own_line_numbers(home):
    body = ["Line %d of the design." % i for i in range(1, 2001)]
    body[1499] = "The contact is %s." % PERSON
    _copy(home, CUST, "F-AB2C.md", "\n".join(body) + "\n")
    send = _finder(PERSON)
    res = cc.run(home, sender=send)
    assert res.parts == len(send.sent) > 1
    assert [r[4] for r in cc.findings(home)] == ["1500"]


def test_confirm_registers_the_missed_name_as_a_form_and_refuse_closes_a_false_alarm(home, capsys):
    _copy(home, CUST, "F-AB2C.md", "The contact is %s.\nThe partner is %s today.\nCall +49 30 1234567.\n" % (
        PERSON, COMPANY))

    def send(system, user, cwd):
        return cc.Answer("\n".join(json.dumps(x) for x in (
            {"line": 1, "kind": "person", "text": PERSON},
            {"line": 2, "kind": "company", "text": COMPANY},
            {"line": 3, "kind": "phone", "text": "+49 30 1234567"},
            {"line": 1, "kind": "other", "text": "contact"},
        )))

    cc.run(home, sender=send)
    by = {(r[4], r[7]): r[0] for r in cc.findings(home)}
    before = register.load(home.register)
    assert cc.main(["crosscheck", "confirm", by[("1", "person")], by[("2", "company")], by[("3", "phone")]]) == 0
    assert cc.main(["crosscheck", "refuse", by[("1", "other")]]) == 0
    out = capsys.readouterr()
    fx.assert_no_fixture_name(out.out + out.err, "the lines of confirm")
    assert "1234567" not in out.out + out.err + _state_text(home)
    new = [e for e in register.load(home.register) if e not in before]
    assert {(e.kind, e.form) for e in new} == {("PERS", PERSON), ("ORG", COMPANY)}
    assert [e.code for e in new if e.kind == "PERS"][0].startswith(CUST + "-PERS-")
    states = {r[0]: r[9] for r in cc.findings(home)}
    assert states == {by[("1", "person")]: cc.CONFIRMED, by[("2", "company")]: cc.CONFIRMED,
                      by[("3", "phone")]: cc.PATTERN, by[("1", "other")]: cc.REFUSED}
    # the name finder now knows the form: the matcher of the intake finds it
    from awb.matcher import Matcher
    spans = Matcher(register.forms_for_matching(register.load(home.register))).find("ask %s again" % PERSON)
    assert spans
    # a decided finding is not decided twice
    assert cc.main(["crosscheck", "confirm", by[("1", "person")]]) == cc.EXIT_REFUSED


def test_confirm_refuses_a_copy_that_changed_and_a_project_without_a_customer(home, capsys):
    f = _copy(home, CUST, "F-AB2C.md", "The contact is %s.\n" % PERSON)
    _copy(home, "tcp-q7m4", "F-AB2D.md", "The contact is %s.\n" % PERSON)
    cc.run(home, sender=_finder(PERSON))
    ids = {r[2]: r[0] for r in cc.findings(home)}
    f.write_text("Now another text stands on this line here.\n", encoding="utf-8")
    before = register.load(home.register)
    assert cc.main(["crosscheck", "confirm", ids[CUST], ids["tcp-q7m4"]]) == cc.EXIT_REFUSED
    out = capsys.readouterr().out
    assert "the copy changed since the finding" in out and "has no customer code" in out
    assert register.load(home.register) == before
    assert {r[9] for r in cc.findings(home)} == {cc.CANDIDATE}


def test_confirm_is_the_owners_and_never_runs_inside_an_assistant_session(home, monkeypatch, capsys):
    _copy(home, CUST, "F-AB2C.md", "The contact is %s.\n" % PERSON)
    cc.run(home, sender=_finder(PERSON))
    monkeypatch.setenv("CLAUDECODE", "1")
    before = register.load(home.register)
    assert cc.main(["crosscheck", "confirm", "XC-0001"]) == cc.EXIT_REFUSED
    assert capsys.readouterr().err.startswith("held: run awb anon crosscheck confirm XC-0001 as the owner")
    assert register.load(home.register) == before
    assert cc.main(["crosscheck", "refuse", "XC-0001"]) == 0        # a refusal changes no register


def test_the_model_is_the_one_of_the_cheapest_class_and_its_pot(monkeypatch):
    from awb import budget, budget_core as core

    monkeypatch.setattr(budget, "current", lambda now=None: None)
    assert cc.model_of() == core.model_for(None, "mechanical")
    monkeypatch.setattr(budget, "current", lambda now=None: {"models": {"mechanical": {"id": "m-1", "pot": "key"}}})
    assert cc.model_of() == ("m-1", "key")
    assert cc.model_of("other-model") == ("other-model", "key")

    def broken(now=None):
        raise OSError("no state folder")

    monkeypatch.setattr(budget, "current", broken)
    assert cc.model_of() == core.model_for(None, "mechanical")
    with pytest.raises(cc.CrossError):
        cc.model_of("a model; rm")


def test_the_client_path_sends_one_answer_call_and_reads_usage_and_cost(home, tmp_path):
    fake = tmp_path / "client"
    fake.write_text("#!/bin/sh\ncat > %s/stdin\necho \"$AWB_TRANSLATE_CALL $*\" > %s/argv\n"
                    "echo '{\"type\":\"result\",\"subtype\":\"success\",\"is_error\":false,\"result\":\"NONE\","
                    "\"total_cost_usd\":0.03,\"usage\":{\"input_tokens\":700,\"output_tokens\":5}}'\n"
                    % (tmp_path, tmp_path), encoding="utf-8")
    fake.chmod(0o755)
    answer = cc.Client(str(fake), "test-model")(cc.SYSTEM, "1| a line", tmp_path)
    assert (answer.text, answer.tokens, answer.usd) == ("NONE", 705, 0.03)
    argv = (tmp_path / "argv").read_text(encoding="utf-8")
    assert argv.startswith("1 -p --model test-model") and "--tools " in argv and "--no-session-persistence" in argv
    assert (tmp_path / "stdin").read_text(encoding="utf-8") == "1| a line"


def test_the_ask_path_keeps_half_of_the_day_for_the_ask_page_and_counts_no_question(home):
    class Ask:
        DAILY_TOKENS = 300_000
        AskError = RuntimeError
        left = 300_000
        spent = []

        @classmethod
        def budget_left(cls):
            return 40, cls.left

        @classmethod
        def post(cls, body, key):
            assert body["model"] == "m-1" and body["max_tokens"] == cc.MAX_OUT and key == "k"
            return {"content": [{"type": "text", "text": "NONE"}], "usage": {"input_tokens": 50, "output_tokens": 2}}

        @classmethod
        def spend(cls, tokens, questions=0):
            cls.spent.append((tokens, questions))

    path = cc.AskPath(Ask, "k", "m-1")
    assert path(cc.SYSTEM, "1| a line", home.shared).tokens == 52
    assert Ask.spent == [(52, 0)]
    Ask.left = 150_100
    with pytest.raises(cc.Stopped):
        path(cc.SYSTEM, "1| a line", home.shared)


def test_the_nightly_unit_is_in_the_repository_with_both_caps_and_nothing_installs_it():
    service = (ROOT / "seal" / "awb-anon-crosscheck.service").read_text(encoding="utf-8")
    timer = (ROOT / "seal" / "awb-anon-crosscheck.timer").read_text(encoding="utf-8")
    start = [l for l in service.splitlines() if l.startswith("ExecStart=")]
    assert start == ["ExecStart=/usr/local/bin/awb anon crosscheck --max-tokens 200000 --max-usd 1.00"]
    assert "User=awb\n" in service and "Type=oneshot" in service
    assert "OnCalendar=" in timer and "Unit=awb-anon-crosscheck.service" in timer
    assert "awb-anon-crosscheck" not in (ROOT / "seal" / "setup.sh").read_text(encoding="utf-8")
    args = cc._parser().parse_args(start[0].split()[2:])
    assert (args.max_tokens, args.max_usd, args.cmd) == (200000, 1.0, None)


def test_the_two_documents_are_there_in_the_house_style():
    design = (ROOT / "docs" / "pii-crosscheck.md").read_text(encoding="utf-8")
    note = (ROOT / "docs" / "residual-risk.md").read_text(encoding="utf-8")
    for text in (design, note):
        assert "—" not in text and ", and " not in text and ", or " not in text
    assert "Art. 25" in note and "awb anon crosscheck" in design
    for part in ("What the filter does", "Measured rate", "What remains", "The process"):
        assert part in note
