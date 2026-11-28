"""The decision reasons of an import (wipe-learn, 2026-11-28): the public report says why each code and token of
the copies stands there and how many candidates the checks kept as written, per reason and `awb import` prints the
kept ones in one line. No report line and no line of the command carries a value: a row names the code or token,
its class, the reason and the count. Every name comes from tests/fixtures.py; the numbers are invented.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

import awb
from awb import bucket, importcmd, intake, patterns, projects, report, wipe
from tests import fixtures as fx

ROOT = Path(awb.__file__).resolve().parent.parent
FIRST, LAST = fx.PLANTED_PERSON.split()
PHONE = "030 5550 1234"
ARTICLE = "4711 0815 12"
NOUNS = ("Lieferantenportal", "Tarifverwaltung")
TEXT = ("Sehr geehrter Herr %s,\n\nArtikelnummer %s, Telefon %s.\nName: %s\nAutor: %s\n\n"
        "Mit freundlichen Grüßen\n%s\n" % (LAST, ARTICLE, PHONE, NOUNS[0], NOUNS[1], fx.PLANTED_PERSON))


@pytest.fixture(autouse=True)
def owner_terminal(monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    monkeypatch.setattr(bucket, "client", lambda: (_ for _ in ()).throw(bucket.BucketError("no bucket key here")))


@pytest.fixture
def project(home, register_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    return projects.spawn(home, "engagement", "move two app clusters to managed k8s", fx.CUSTOMER_CODE, register_path)


def _run(home):
    f = home.inbox / "stammdaten.txt"
    f.write_text(TEXT, encoding="utf-8")
    return intake.run([f], fx.CUSTOMER_CODE, home)


def _section(text: str, title: str) -> str:
    start = text.index("## %s\n" % title)
    end = text.find("\n## ", start + 1)
    return text[start:len(text) if end < 0 else end]


def _carries_no_value(text: str) -> None:
    fx.assert_no_fixture_name(text, "a report or a line of the import")
    for value in (FIRST, LAST, PHONE, ARTICLE) + NOUNS:
        assert value.casefold() not in text.casefold(), "a value stands in a text that carries codes only"


# --------------------------------------------------------------------------- the public report


def test_the_public_report_says_why_each_code_and_token_stands_in_the_copies(home, register_path):
    res = _run(home)
    public = res.public_report.read_text(encoding="utf-8")
    rows = [line for line in _section(public, "Decisions").splitlines() if line.startswith("| ") and "---" not in line][1:]
    cells = [[c.strip() for c in row.strip("|").split("|")] for row in rows]
    by_token = {(c[0], c[2]): c for c in cells}
    assert ("[person 1]", "rule: salutation") in by_token and ("[person 1]", "rule: sign-off") in by_token
    phone = [c for c in cells if c[1] == "phone"]
    assert len(phone) == 1 and patterns.codes.PLACEHOLDER_RE.fullmatch(phone[0][0])
    assert phone[0][2] == "phone pattern with a phone word or without a number label"
    for c in cells:
        assert int(c[3]) >= 1 and c[4].startswith("F-")
    _carries_no_value(public)
    copy = next(o for o in res.outputs if o.name != report.PUBLIC_NAME).read_text(encoding="utf-8")
    for token, _reason in by_token:
        assert token in copy, "the report names a code or token the copy does not carry"


def test_the_public_report_counts_what_the_checks_kept_as_written_per_reason(home, register_path):
    res = _run(home)
    public = res.public_report.read_text(encoding="utf-8")
    kept = _section(public, "Kept as written")
    assert "| %s | label | 2 |" % wipe.SPARED_NOUN in kept
    assert "| %s | phone pattern | 1 |" % report.NUMBER_LABEL in kept
    assert res.kept == Counter({wipe.SPARED_NOUN: 2, report.NUMBER_LABEL: 1})
    copy = next(o for o in res.outputs if o.name != report.PUBLIC_NAME).read_text(encoding="utf-8")
    for value in (ARTICLE,) + NOUNS:
        assert value in copy
    assert PHONE not in copy and LAST not in copy


def test_the_private_report_carries_the_kept_counts_too(home, register_path):
    res = _run(home)
    private = res.private_report.read_text(encoding="utf-8")
    assert "| %s | label | 2 |" % wipe.SPARED_NOUN in _section(private, "Kept as written")
    for value in NOUNS:
        assert value not in private, "a kept candidate is counted, its value is not stored"


def test_a_run_with_nothing_replaced_and_nothing_kept_has_neither_section(home, register_path):
    f = home.inbox / "plain.txt"
    f.write_text("drei server laufen, zwei stehen.\n", encoding="utf-8")
    public = intake.run([f], fx.CUSTOMER_CODE, home).public_report.read_text(encoding="utf-8")
    assert "## Decisions" not in public and "## Kept as written" not in public


# --------------------------------------------------------------------------- the rendering alone


def _hit(token, cls, value, rule="", reason="", count=1, where="F-AAAA output"):
    h = report.Hit(token=token, cls=cls, value=value, rule=rule, reason=reason, count=count)
    h.where[where] = [3]
    return h


def test_a_decision_row_carries_the_token_the_reason_and_the_count_and_never_the_value():
    run = report.Run(date="2026-11-28", time="12:00:00", customer=fx.CUSTOMER_CODE, new_customer=False)
    run.hits = [_hit("[person 1]", "person", fx.PLANTED_PERSON, rule="title", reason="rule: title", count=2),
                _hit("[person 1]", "person", LAST, rule="learned form", reason="rule: learned form"),
                _hit("PHONE-Q7M4", "phone", PHONE, reason="phone pattern with a phone word or without a number label")]
    rows = report.decisions(run)
    assert ("[person 1]", "person", "rule: title", 2, "F-AAAA") in rows
    assert ("[person 1]", "person", "rule: learned form", 1, "F-AAAA") in rows
    assert ("PHONE-Q7M4", "phone", "phone pattern with a phone word or without a number label", 1, "F-AAAA") in rows
    _carries_no_value(report.render_public(run))


def test_the_public_report_lists_at_most_the_limit_of_rows_and_says_how_many_more():
    run = report.Run(date="2026-11-28", time="12:00:00", customer=fx.CUSTOMER_CODE, new_customer=False)
    run.hits = [_hit("[name %d]" % i, "unknown", "x", rule="identifier", reason="rule: identifier")
                for i in range(report.MAX_DECISIONS + 7)]
    public = report.render_public(run)
    assert public.count("| rule: identifier |") == report.MAX_DECISIONS and "And 7 more rows" in public


def test_the_kept_rows_join_the_spared_candidates_and_the_kept_numbers():
    run = report.Run(date="2026-11-28", time="12:00:00", customer=fx.CUSTOMER_CODE, new_customer=False)
    run.spared = Counter({(wipe.SPARED_NOUN, "label"): 3, (wipe.SPARED_PLAIN, "run of capitalised words"): 1})
    run.numbers_kept = 2
    assert report.kept_rows(run) == [(wipe.SPARED_NOUN, "label", 3), (report.NUMBER_LABEL, "phone pattern", 2),
                                     (wipe.SPARED_PLAIN, "run of capitalised words", 1)]
    assert intake.kept_text(intake.kept_counts(run)) == "german-noun 3, number-label 2, plain-word 1"
    assert intake.kept_text(Counter()) == "nothing"


def test_the_count_of_kept_numbers_names_no_number():
    assert patterns.labelled_numbers("Artikelnummer %s, Telefon %s." % (ARTICLE, PHONE)) == 1
    assert patterns.labelled_numbers("Telefon %s" % PHONE) == 0 and patterns.labelled_numbers("kein Wert") == 0
    assert patterns.labelled_numbers("Bestellung 0171 5550123 / 0172 5550124") == 2


# --------------------------------------------------------------------------- awb import


def test_awb_import_prints_what_was_kept_as_written_per_reason_and_no_value(home, project, capsys):
    f = home.inbox / "stammdaten.txt"
    f.write_text(TEXT, encoding="utf-8")
    assert importcmd.run(home, project.code, []) == 0
    out, err = capsys.readouterr()
    lines = (out + err).splitlines()
    assert "kept as written: german-noun 2, number-label 1" in lines
    assert lines.index("kept as written: german-noun 2, number-label 1") == next(
        i for i, line in enumerate(lines) if line.startswith("wiped: ")) + 1
    _carries_no_value(out + err)
