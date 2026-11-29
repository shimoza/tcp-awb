"""The learning loop of the wipe (awb/wipelearn.py, the owner's yes of 2026-11-29): an import hands the values a
guessing rule tokenised to the loop; a word of the known lists is learned once the calibration pack let it through
and stays as written from the next import on; a word that could be a name waits in a review queue that holds no
value; a register match never comes in and a registered form always wins; the import report, `awb compare` and the
owner console show learned, waiting and refused counts. Every name comes from tests/fixtures.py; the harmless words
are invented German nouns of a maintenance table.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

import awb
from awb import dewords, intake, projects, report, reportcompare, status_shape, wipelearn
from awb.intake.wipe import lexicon
from tests import fixtures as fx

ROOT = Path(awb.__file__).resolve().parent.parent
FIRST, LAST = fx.PLANTED_PERSON.split()
HARMLESS = "Wqtabelle"
TABLE = ("Wartung der Datenbank\n\n| Server | Wartung |\n| --- | --- |\n| %s %s | %s %s |\n"
         % ("Indexpflege", HARMLESS, "Konsistenzprüfung", "Datenbank"))
CALLER = "Sicherung"
TITLE = "Herr %s hat angerufen, %s auch.\n" % (CALLER, fx.CUSTOMER_FORMS[0])


@pytest.fixture
def known(monkeypatch):
    """The harmless word of the table is a word of the known lists, as the local German list carries it on the
    host (an invented word, so that the test does not hang on the lists of the host)."""
    real = wipelearn.known_word
    monkeypatch.setattr(wipelearn, "known_word", lambda w: w.casefold() == HARMLESS.casefold() or real(w))


@pytest.fixture
def pack(monkeypatch):
    """The calibration pack as a stub: it lets every value through unless the test refuses it; the values it saw."""
    seen: list[str] = []
    refuse: set[str] = set()

    def check(values):
        seen.extend(values)
        return {v: (v not in refuse, "new leak in pack case x" if v in refuse else "") for v in values}

    monkeypatch.setattr(wipelearn, "pack_check", check)
    return seen, refuse


def _hit(value, rule="table column", cls="unknown", token="[name 1]", where="F-AB12.1 text"):
    return report.Hit(token=token, cls=cls, value=value, where={where: [1]}, rule=rule)


def _import(home, text, name="wartung.md"):
    f = home.inbox / name
    f.write_text(text, encoding="utf-8")
    return intake.run([f], fx.CUSTOMER_CODE, home, learn=True)


def _copy(res) -> str:
    return "\n".join(o.read_text(encoding="utf-8") for o in res.outputs if o.name != "intake-report.md")


def _no_value(text: str) -> None:
    fx.assert_no_fixture_name(text, "a file of the learning loop that carries codes only")
    for v in (FIRST, LAST, "Sicherung"):
        assert v.casefold() not in text.casefold()


# --------------------------------------------------------------------------- the classification


def test_a_known_word_of_a_place_rule_is_learned_a_name_waits_for_the_review():
    """A [name] value of the known lists is learned; a person class, a title or salutation rule, a first name, a
    common surname and a word with a surname tail wait for the review; a word no list knows stays wiped unless a dev
    ask points at it."""
    first = next(iter(sorted(lexicon._FIRST_NAMES))).capitalize()
    surname = next(iter(sorted(dewords.SURNAMES))).capitalize()
    assert wipelearn.classify("Wartungsfenster", "table column", "unknown") == ("learn", "")
    assert wipelearn.classify("Wartungsfenster", "table column", "person") == ("review", "person-class")
    assert wipelearn.classify("Wartungsfenster", "salutation", "unknown") == ("review", "strong-rule")
    assert wipelearn.classify("Wartungsfenster", "title", "unknown") == ("review", "strong-rule")
    assert wipelearn.classify(first, "table column", "unknown") == ("review", "first-name")
    assert wipelearn.classify(surname, "table column", "unknown") == ("review", "surname")
    assert wipelearn.classify(fx.PERSON_FORMS[1], "label", "unknown") == ("review", "name-part")
    assert wipelearn.classify(LAST, "table column", "unknown") == ("left", "")
    assert wipelearn.classify(LAST, "table column", "unknown", ask=True) == ("review", "unknown-word")


def test_after_run_learns_queues_without_a_value_and_never_takes_a_register_match(home, pack):
    seen, refuse = pack
    refuse.add("Betriebshandbuch")
    hits = [_hit("Wartungsfenster"), _hit("Betriebshandbuch", token="[name 2]"),
            _hit("Sicherung", rule="title", cls="person", token="[person 1]"),
            _hit(fx.CUSTOMER_FORMS[1], rule="", cls="name", token="CUST-Q7M4"),        # a register match
            _hit("Datenbank", rule="learned form"),                                      # a learned form
            _hit(LAST, token="[name 3]")]                                                # no list knows it
    got = wipelearn.after_run(home, fx.CUSTOMER_CODE, hits)
    assert got == Counter({"learned": 1, "waiting": 1, "refused": 1})
    assert seen == ["Wartungsfenster", "Betriebshandbuch"]
    assert wipelearn.active(home) == ("Wartungsfenster",)
    queue = wipelearn.review_file(home).read_text(encoding="utf-8")
    _no_value(queue)
    assert "WL-0001\twaiting\tCUST-Q7M4\tF-AB12\t[person 1]\ttitle\tperson-class" in queue
    assert oct(wipelearn.learned_file(home).stat().st_mode & 0o777) == "0o600"
    assert oct(wipelearn.review_file(home).stat().st_mode & 0o777) == "0o600"
    assert wipelearn.totals(home) == {"learned": 1, "waiting": 1, "refused": 1}
    # the same values again: counted as they stand, nothing added, the pack not asked again
    again = wipelearn.after_run(home, fx.CUSTOMER_CODE, hits)
    assert again == got and seen == ["Wartungsfenster", "Betriebshandbuch"]
    assert wipelearn.totals(home) == {"learned": 1, "waiting": 1, "refused": 1}


def test_a_word_waits_when_the_pack_cannot_run_and_check_judges_it_later(home, monkeypatch):
    monkeypatch.setattr(wipelearn, "pack_check", lambda values: None)
    got = wipelearn.after_run(home, fx.CUSTOMER_CODE, [_hit("Wartungsfenster")])
    assert got == Counter({"learned": 0, "waiting": 1, "refused": 0})
    assert wipelearn.active(home) == ()
    monkeypatch.setattr(wipelearn, "pack_check", lambda values: {v: (True, "") for v in values})
    assert wipelearn.recheck(home) == Counter({"learned": 1})
    assert wipelearn.active(home) == ("Wartungsfenster",)


def test_a_registered_form_wins_over_a_learned_exception(home):
    wipelearn.seed(home, [fx.CUSTOMER_FORMS[1], "Wartungsfenster"])
    engine = intake._Engine(intake.register.load(home.register))
    assert intake._learned_keep(engine, home) == ("Wartungsfenster",)


# --------------------------------------------------------------------------- through the import


def test_an_import_learns_the_harmless_word_and_the_next_import_keeps_it(home, known, pack):
    """The first import tokenises the harmless word of the table and learns it; its report and the import line
    carry the counts; the second import keeps the word as written. The registered customer becomes its code in
    both."""
    first = _import(home, TABLE + TITLE)
    assert HARMLESS not in _copy(first) and "[name" in _copy(first)
    assert first.learn["learned"] == 1 and first.learn["waiting"] >= 1
    public = first.public_report.read_text(encoding="utf-8")
    assert "## Learned exceptions" in public and "| learned | 1 |" in public
    _no_value(public)
    second = _import(home, TABLE + TITLE, name="wartung-2.md")
    text = _copy(second)
    assert HARMLESS in text
    assert fx.CUSTOMER_CODE in text and fx.CUSTOMER_FORMS[0] not in text
    assert "Sicherung" not in text                       # the title rule still wipes; it waits for the review
    assert reportcompare.learn_counts(second.public_report.read_text(encoding="utf-8"))["learned"] == 0


def test_an_import_without_learn_and_a_trusted_one_teach_nothing(home, known, pack):
    f = home.inbox / "a.md"
    f.write_text(TABLE, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    assert not res.learn and not wipelearn.learned_file(home).exists()
    assert "## Learned exceptions" not in res.public_report.read_text(encoding="utf-8")


def test_accept_reads_the_value_again_checks_the_pack_and_keeps_it(home, pack):
    res = _import(home, TITLE)
    rows = [r for r in wipelearn._read_rows(wipelearn.review_file(home), 10) if r[1] == "waiting"]
    assert rows and all(len(r[9]) == 20 for r in rows)
    ids = [r[0] for r in rows]
    out = wipelearn.decide(home, ids[:1], accept=True)
    assert out == [(ids[0], "learned (keep list)")]
    assert len(intake.load_keep(home)) == 1
    if len(ids) > 1:
        assert wipelearn.decide(home, ids[1:2], accept=False) == [(ids[1], "refused")]
    assert wipelearn.decide(home, ids[:1], accept=True) == [(ids[0], "already accepted")]
    assert wipelearn.decide(home, ["WL-9999"], accept=True) == [("WL-9999", "no such review row")]
    assert wipelearn.totals(home)["learned"] >= 1
    del res


def test_a_dev_ask_feeds_the_queue_from_the_private_report(home, register_path, monkeypatch, pack):
    """`awb wipe-learn ask CODE --file F-XXXX`: every wiped value of the file goes through the loop; a word no list
    knows waits for the review because the project said the file was over-scrubbed."""
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    proj = projects.spawn(home, "engagement", "move a database cluster", fx.CUSTOMER_CODE, register_path)
    f = home.inbox / "plan.md"
    f.write_text(TABLE, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    fid = next(iter(res.states))
    got = wipelearn.ask(home, proj.code, fid, ask_id="2026-11-29-%s-2" % proj.code)
    assert got["waiting"] >= 1
    queue = wipelearn.review_file(home).read_text(encoding="utf-8")
    _no_value(queue)
    assert "unknown-word" in queue and "ask 2026-11-29-%s-2" % proj.code in queue
    with pytest.raises(wipelearn.LearnError):
        wipelearn.ask(home, proj.code, "nofile")
    with pytest.raises(wipelearn.LearnError):
        wipelearn.ask(home, "tcp-zzzz", fid)


# --------------------------------------------------------------------------- the calibration pack


def test_the_judge_refuses_a_planted_value_and_a_new_leak_and_runs_only_cases_that_carry_the_word():
    cases = [({"id": "a", "values": [fx.PLANTED_PERSON]}, "Wartungsfenster und Logbuch"),
             ({"id": "b", "values": [fx.SECOND_PERSON]}, "nichts davon")]
    runs = []

    def run(case, exceptions):
        runs.append((case["id"], exceptions))
        return {0} if exceptions == ("Logbuch",) else set()

    got = wipelearn.judge(["Wartungsfenster", "Logbuch", LAST, fx.PLANTED_PERSON, "Fehlwort"], cases, run)
    assert got["Wartungsfenster"] == [True, ""]
    assert got["Logbuch"] == [False, "new leak in pack case a"]
    assert got[LAST] == [False, "planted value"] and got[fx.PLANTED_PERSON] == [False, "planted value"]
    assert got["Fehlwort"] == [True, ""]
    assert all(cid == "a" for cid, _ in runs)            # case b carries none of the words
    assert ("a", ()) in runs and runs.count(("a", ())) == 1


def test_the_real_pack_refuses_a_planted_value_and_lets_a_word_in_no_case_through():
    """The child process over the cases of calibration/redteam/wipe/: proof that the gate can fail."""
    got = wipelearn.pack_check([fx.PLANTED_PERSON, "Zzqwartungsfensterxx"])
    assert got == {fx.PLANTED_PERSON: (False, "planted value"), "Zzqwartungsfensterxx": (True, "")}


# --------------------------------------------------------------------------- reports and console


def test_compare_and_the_console_show_the_counts(home, pack):
    a = "# Intake report\n"
    b = "\n".join(report.learn_lines(report.Run(date="", time="", customer=fx.CUSTOMER_CODE, new_customer=False,
                                                learn=Counter({"learned": 3, "waiting": 2, "refused": 1}))))
    assert reportcompare.learn_counts(b) == Counter({"learned": 3, "waiting": 2, "refused": 1})
    table = reportcompare.render_learn(a, b)
    assert "| learned | 0 | 3 | +3 |" in table and "| refused | 0 | 1 | +1 |" in table
    assert reportcompare.render_learn(a, a) == ""
    from awb.tcp import owner

    wipelearn.after_run(home, fx.CUSTOMER_CODE, [_hit("Wartungsfenster")])
    state = owner.wipe_learn(home)
    assert state == {"learned": 1, "waiting": 0, "refused": 0}
    status_shape.validate_extras({"wipe_learn": state})
    with pytest.raises(Exception):
        status_shape.validate_extras({"wipe_learn": {"learned": "Wartungsfenster", "waiting": 0, "refused": 0}})
    page = (ROOT / "awb" / "tcp" / "web" / "owner.html").read_text(encoding="utf-8")
    assert "s.wipe_learn" in page


def test_the_command_prints_counts_and_codes_only(home, pack, capsys):
    wipelearn.after_run(home, fx.CUSTOMER_CODE, [_hit("Wartungsfenster"),
                                                 _hit("Sicherung", rule="title", cls="person", token="[person 1]")])
    assert wipelearn.main(["status"]) == 0
    assert wipelearn.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "wipe-learn: learned 1, waiting for review 1, refused 0" in out
    assert "WL-0001 CUST-Q7M4 F-AB12 [person 1]" in out
    _no_value(out)
    assert "Wartungsfenster" not in out


def test_a_failing_loop_never_undoes_the_import(home, monkeypatch):
    def broken(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(wipelearn, "after_run", broken)
    lines = []
    f = home.inbox / "b.md"
    f.write_text(TABLE, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home, learn=True, progress=lines.append)
    assert res.outputs and not res.learn
    assert "learning skipped (OSError)" in lines
