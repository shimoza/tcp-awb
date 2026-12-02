"""The classes behind the wipe asks of 2026-11-27 to 2026-11-30 (tcp-7c7b, tcp-s5i3, tcp-xjg4, tcp-bytg).

Each ask was one case of a rule the wipe had no check for. The rules, each with the shapes that broke it and a
property check where one can be written:

1. A code file still parses after the wipe and keeps its lines (awb/intake/copycheck.py); a copy that does not is
   written with the fault in its notes and in the reports.
2. Every token is written once and whole, and one company has one token across an import.
3. A name the body of a document would lose is lost in a heading too, and the abbreviation of a wiped company goes
   with it.
4. A first name is wiped wherever a spoken sentence puts it; the words of a transcript of numbered speakers stay.
5. A registered form is wiped in the spellings a speech recognition gives it.

Every value here is invented (tests/fixtures.py).
"""
from __future__ import annotations

import ast
import json
import re

import pytest

from awb import intake
from awb.intake import copycheck
from tests import fixtures as fx

COMPANY = fx.SECOND_COMPANY                       # three words, the last one a legal form
BRAND = COMPANY.split()[0]
PLAIN = " ".join(COMPANY.split()[:2])             # the name as a heading writes it, with no legal form
SHORT = fx.SECOND_COMPANY_SHORT
FIRSTS = fx.MEETING_FIRSTS
UNLISTED, UNLISTED_TWO = fx.UNLISTED_FIRSTS

BODY = ("\n\nDer Kunde betreibt zwei Standorte mit je einem Serverraum und möchte in die Cloud wechseln. Die " "Server "
        "sind alt und die Lizenzen laufen aus. Das " "Zielbild sieht eine VPC mit drei Subnetzen vor und nicht mehr.\n")
TALK = ("Besprechung zur Migration, Transkript der Aufnahme. Wir haben die Server und das Netz besprochen und dann "
        "die Kosten.\n\n")
TALK_END = ("\nDas Backup läuft durch und die Firewall ist noch nicht fertig, das klären wir mit dem Kunden in der "
            "nächsten Woche.\n")


def _body(text: str) -> str:
    return text.split("- notes:", 1)[1].split("\n", 2)[2]


def _notes(text: str) -> str:
    return text.split("- notes:", 1)[1].split("\n", 1)[0]


def _import(home, tmp_path, name: str, text: str, register=()):
    if register:
        with open(home.register, "a", encoding="utf-8") as fh:
            for code, kind, form in register:
                fh.write("\t".join((code, kind, form, fx.TODAY, "active")) + "\n")
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    (copy,) = [o.read_text(encoding="utf-8") for o in res.outputs if o.name != "intake-report.md"]
    return res, copy


def _gone(body: str, *values: str) -> None:
    for i, value in enumerate(values):
        assert value.casefold() not in body.casefold(), "value %d is still in the copy" % i


# --------------------------------------------------------------------------- 1: a code file still parses


PY_OK = 'def greet(name):\n    text = "hello %s" % name\n    return text\n'
JSON_OK = '{"server": {"name": "app01", "ports": [80, 443]}}\n'


def test_the_check_says_nothing_about_a_copy_that_still_parses():
    assert copycheck.faults("py", PY_OK, PY_OK.replace("hello", "[person 1]")) == []
    assert copycheck.faults("json", JSON_OK, JSON_OK.replace("app01", "[name 1]")) == []
    assert copycheck.faults("", "plain text", "plain [person 1] text") == []


def test_a_python_copy_that_no_longer_parses_is_a_fault():
    broken = PY_OK.replace("def greet(name)", "def [secret](name)")
    (fault,) = copycheck.faults("py", PY_OK, broken)
    assert fault.startswith(copycheck.PREFIX) and "Python" in fault and "line 1" in fault
    flat = PY_OK.replace("\n    ", "\n")       # the indentation lost, as a reader of pages loses it
    assert copycheck.parse_fault("py", PY_OK, flat)
    # an original that never parsed has nothing to keep
    assert copycheck.faults("py", "def broken(:\n", "def [secret](:\n") == []


def test_a_json_copy_that_no_longer_parses_is_a_fault():
    (fault,) = copycheck.faults("json", JSON_OK, JSON_OK.replace('"ports": [80, 443]', '"ports": [secret]'))
    assert "JSON" in fault
    assert copycheck.faults("json", "{not json", "{not [secret]") == []


def test_a_script_that_lost_lines_or_indentation_is_a_fault():
    script = "if [ -f a ]; then\n    echo one\n    echo two\nfi\n"
    assert copycheck.faults("sh", script, script.replace("one", "[name 1]")) == []
    (lines,) = copycheck.faults("sh", script, script.replace("    echo two\n", ""))
    assert "4 lines" in lines and "copy 3" in lines
    (indent,) = copycheck.faults("yaml", "a:\n  b: 1\n  c: 2\n", "a:\nb: 1\n  c: 2\n")
    assert "indentation of 1 line" in indent


def test_a_token_written_twice_or_inside_another_is_a_fault():
    assert copycheck.token_faults("see %s and [person 1], [person 1]" % fx.CUSTOMER_CODE) == []
    twice = "BIC-BIC-%s" % fx.CUSTOMER_CODE.split("-")[1]
    assert any("coded a second time" in f for f in copycheck.token_faults("server %s is down" % twice))
    assert any("inside another token" in f for f in copycheck.token_faults("the [person [company 1]] wrote"))
    assert any("twice in a row" in f for f in copycheck.token_faults("offer of [company 2] [company 2] today"))


CODE_SHAPES = {
    "html in a string": '''def render(rows):
    page = """<html><body>
    <table>%s</table>
</body></html>"""
    if rows:
        return page % "".join(rows)
    return ""
''',
    "calls and reads with secret words": '''import os
import re

TOKEN_RE = re.compile(r"token=(\\S+)")


def read(cfg, name, line):
    password = cfg.read_password(name)
    api_token = token_for(name)
    token = TOKEN_RE.search(line)
    pw = os.environ.get("PW")
    return password, api_token, token, pw
''',
    "names in comments, strings and keys": '''# written by %(person)s for %(company)s
OWNERS = {"%(first)s_%(last)s": "%(person)s", "site": "%(company)s"}


def owner_of(key):
    """Ask %(person)s when the key is missing."""
    return OWNERS.get(key, "%(brand)s")
''' % {"person": fx.SECOND_PERSON, "company": COMPANY, "first": fx.SECOND_FIRST, "last": fx.SECOND_LAST,
       "brand": BRAND},
    "a registered form in an identifier": '''%(short)s_total = 3


def %(short)s_report(rows):
    return [r for r in rows if r.owner == "%(form)s"][:%(short)s_total]
''' % {"short": fx.CUSTOMER_FORMS[2], "form": fx.CUSTOMER_FORMS[0]},
}


@pytest.mark.parametrize("shape", sorted(CODE_SHAPES))
def test_every_python_copy_still_parses(home, tmp_path, shape):
    source = CODE_SHAPES[shape]
    ast.parse(source)
    res, copy = _import(home, tmp_path, "module.py", source)
    ast.parse(_body(copy))
    assert copycheck.PREFIX not in copy
    assert copycheck.PREFIX not in res.public_report.read_text(encoding="utf-8")
    _gone(_body(copy), fx.SECOND_PERSON, COMPANY, fx.CUSTOMER_FORMS[0])


def test_every_json_copy_still_parses(home, tmp_path):
    source = json.dumps({"owner": fx.SECOND_PERSON, "company": COMPANY, "contact": {"name": fx.FIRST_LAST},
                         "hosts": ["app01", "db01"], "note": "Angebot von %s" % COMPANY}, indent=2,
                        ensure_ascii=False) + "\n"
    res, copy = _import(home, tmp_path, "inventory.json", source)
    json.loads(_body(copy))
    assert copycheck.PREFIX not in copy
    _gone(_body(copy), fx.SECOND_PERSON, COMPANY, fx.FIRST_LAST)


def test_a_copy_that_no_longer_parses_is_reported_not_shipped_silently(home, tmp_path, monkeypatch):
    """The wipe broken on purpose (the secret wipe of a code file without its guard, as before 2026-11-29): the
    copy is written, and its notes and both reports say that it no longer parses."""
    monkeypatch.setattr(intake, "code_secret_guard", lambda profile: None)
    res, copy = _import(home, tmp_path, "users.py", CODE_SHAPES["calls and reads with secret words"])
    with pytest.raises(SyntaxError):
        ast.parse(_body(copy))
    assert copycheck.PREFIX in _notes(copy) and "Python" in _notes(copy)
    assert copycheck.PREFIX in res.public_report.read_text(encoding="utf-8")
    assert copycheck.PREFIX in res.private_report.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- 2: one token, written once


def test_one_company_has_one_token_across_the_import(home, tmp_path):
    text = ("# Projektstatus %(full)s\n\n## 1. Ausgangslage bei %(plain)s\n\nDie %(full)s betreibt zwei "
            "Rechenzentren. Der " "Kunde will die Umgebung in die Cloud verschieben und fragt nach den Kosten dafür. "
            "Bei %(brand)s gibt es dazu noch keine Entscheidung.\n" % {"full": COMPANY, "plain": PLAIN, "brand": BRAND})
    _, copy = _import(home, tmp_path, "status.md", text)
    body = _body(copy)
    _gone(body, BRAND)
    assert set(re.findall(r"\[company \d+\]", body)) == {"[company 1]"}, "one company, one token"
    assert "[company 1] [company 1]" not in body, "a name of two words is one token"
    assert copycheck.token_faults(body) == []


# --------------------------------------------------------------------------- 3: headings and abbreviations


HEADINGS = {
    "heading alone": "# %s" % PLAIN,
    "heading with a colon": "## %s: Ist-Zustand" % PLAIN,
    "heading after a noun": "## Zielbild %s" % PLAIN,
    "heading after a preposition": "## Ausgangslage bei %s" % BRAND,
    "numbered heading": "## 1. Ausgangslage %s" % BRAND,
    "heading with a dash": "## %s - Netzwerk" % BRAND,
    "heading in capitals": "# %s" % PLAIN.upper(),
    "heading before known words": "## %s Cloud " "Migration" % BRAND,
    "underlined title": "%s Cloud " "Migration\n======================" % BRAND,
    "bold line": "**%s**" % PLAIN,
}


@pytest.mark.parametrize("shape", sorted(HEADINGS))
def test_a_company_that_stands_only_in_a_heading_is_wiped(home, tmp_path, shape):
    _, copy = _import(home, tmp_path, "concept.md", HEADINGS[shape] + BODY)
    body = _body(copy)
    _gone(body, BRAND)
    for kept in ("Serverraum", "Lizenzen", "Zielbild", "Subnetzen"):
        assert kept in body, kept


def test_the_words_of_a_heading_that_are_no_name_stay(home, tmp_path):
    text = ("# Zielarchitektur\n\n## Netzwerk und Firewall\n\n## Kubernetes " "Cluster\n\n## Backup mit Veeam\n\n"
            "## Offene " "Punkte" + BODY)
    _, copy = _import(home, tmp_path, "concept.md", text)
    body = _body(copy)
    for kept in ("Zielarchitektur", "Netzwerk und Firewall", "Kubernetes " "Cluster", "Veeam", "Offene " "Punkte"):
        assert kept in body, kept
    assert "[" not in body


def test_the_abbreviation_of_a_wiped_company_is_wiped(home, tmp_path):
    text = ("# Angebot\n\nDie %(full)s betreibt zwei Standorte." + BODY + "\n## %(short)s Netzwerk\n\nDas Netz der "
            "%(short)s hat vier VLANs.\n\n## %(short)s-Server\n\n| Server | Rolle |\n|---|---|\n| %(short)s-APP01 | "
            "Anwendung |\n\n### Offene " "Punkte %(short)s\n") % {"full": COMPANY, "short": SHORT}
    _, copy = _import(home, tmp_path, "offer.md", text)
    body = _body(copy)
    _gone(body, BRAND)
    assert SHORT not in body, "the initials of the company are still in the copy"
    assert set(re.findall(r"\[company \d+\]", body)) == {"[company 1]"}, "the abbreviation has the company's token"
    for kept in ("VLANs", "VPC", "Netzwerk", "APP01"):
        assert kept in body, kept


def test_an_abbreviation_in_brackets_after_a_company_is_wiped(home, tmp_path):
    short = fx.SECOND_COMPANY_BRACKET_SHORT
    text = ("# Angebot\n\nDie %(full)s (%(short)s) betreibt zwei Standorte." + BODY
            + "\n## Netz der %(short)s\n\nDie %(short)s hat vier VLANs.\n") % {"full": COMPANY, "short": short}
    _, copy = _import(home, tmp_path, "offer.md", text)
    assert short not in _body(copy)


def test_a_technical_abbreviation_is_never_the_short_form_of_a_company(home, tmp_path):
    company = "%s Private " "Cloud GmbH" % BRAND      # its initials without the legal form read as a known term
    text = ("# Angebot\n\nDie %s betreibt zwei Standorte." % company + BODY
            + "\nDas Zielbild nutzt eine VPC und ein NAT Gateway und ein VPN.\n")
    _, copy = _import(home, tmp_path, "offer.md", text)
    body = _body(copy)
    _gone(body, BRAND)
    for kept in ("VPC", "NAT Gateway", "VPN"):
        assert kept in body, kept


# --------------------------------------------------------------------------- 4: first names in a transcript


SPOKEN = {
    "after an article that opens the sentence": ("Der %s hat das am Freitag geprüft.", FIRSTS[9]),
    "after an article, a woman": ("Die %s macht bei uns die Datenbanken.", FIRSTS[8]),
    "after a conjunction that opens the sentence": ("Und %s macht dann die Firewall.", FIRSTS[6]),
    "at the end of a sentence": ("Das macht dann %s. Wir warten darauf.", FIRSTS[5]),
    "after thanks and a comma": ("Danke, %s. Dann machen wir weiter.", FIRSTS[5]),
    "before a weekday": ("Dann kommt %s Montag wieder.", FIRSTS[3]),
    "before a noun": ("Morgen hat %s Urlaub, dann geht es weiter.", FIRSTS[9]),
    "after a preposition": ("Das klären wir mit %s nächste Woche.", FIRSTS[3]),
    "unlisted, before a person's verb": ("%s sagt, das geht so nicht.", UNLISTED),
    "unlisted, after a request to ask": ("Dann frag ich den %s, der kennt das.", UNLISTED),
}


@pytest.mark.parametrize("shape", sorted(SPOKEN))
def test_a_first_name_in_a_spoken_sentence_is_wiped(home, tmp_path, shape):
    sentence, name = SPOKEN[shape]
    _, copy = _import(home, tmp_path, "transcript.txt", TALK + sentence % name + TALK_END)
    body = _body(copy)
    _gone(body, name)
    assert "[person 1]" in body
    for kept in ("Backup", "Firewall", "Kunden", "Woche"):
        assert kept in body, kept


def test_an_unlisted_first_name_is_wiped_in_every_place_of_the_transcript(home, tmp_path):
    text = (TALK + "Sprecher 1: Dann frag ich den %(n)s.\nSprecher 2: Ja, der %(n)s weiß das sicher.\n"
            "Sprecher 1: Gut, das klären wir mit %(n)s nächste Woche.\n" % {"n": UNLISTED} + TALK_END)
    _, copy = _import(home, tmp_path, "transcript.txt", text)
    body = _body(copy)
    _gone(body, UNLISTED)
    assert set(re.findall(r"\[person \d+\]", body)) == {"[person 1]"}


def test_a_participant_with_one_line_and_an_unlisted_name_is_a_speaker(home, tmp_path):
    text = (TALK + "%(a)s: Wir fangen an, okay?\n%(b)s: Ja, das passt so.\n%(u)s: Einverstanden, das machen wir.\n"
            "%(a)s: Gut.\n" % {"a": FIRSTS[5], "b": FIRSTS[8], "u": UNLISTED_TWO} + TALK_END)
    _, copy = _import(home, tmp_path, "transcript.txt", text)
    body = _body(copy)
    _gone(body, FIRSTS[5], FIRSTS[8], UNLISTED_TWO)
    assert "Einverstanden, das machen wir." in body


def test_the_words_of_a_transcript_of_numbered_speakers_stay(home, tmp_path):
    lines = ("Sprecher 1: Guten " "Morgen zusammen. %(a)s, kannst du kurz den Stand zeigen?\n"
             "Sprecher 2: Ja, gerne. Sie meint, das Backup läuft durch.\n"
             "Sprecher 1: Okay. Und was sagt %(b)s dazu?\n"
             "Sprecher 3: Danke %(a)s. Ich habe noch eine Frage an %(c)s.\n"
             "Sprecher 1: %(c)s ist heute nicht da.\n"
             "Sprecher 2: Gut, dann frag ich nach.\n" % {"a": FIRSTS[5], "b": FIRSTS[8], "c": FIRSTS[6]})
    res, copy = _import(home, tmp_path, "transcript.txt", TALK + lines + TALK_END)
    body = _body(copy)
    _gone(body, FIRSTS[5], FIRSTS[8], FIRSTS[6])
    for kept in ("Guten " "Morgen zusammen.", "Ja, gerne. Sie meint, das Backup läuft durch.", "Okay. Und was sagt",
                 "Ich habe noch eine Frage an", "ist heute nicht da.", "Gut, dann frag ich nach.",
                 "Sprecher 1:", "Sprecher 2:", "Sprecher 3:"):
        assert kept in body, kept
    assert len(set(re.findall(r"\[person \d+\]", body))) == 3, "three people, three tokens"


def test_a_legend_of_numbered_speakers_still_names_them(home, tmp_path):
    text = (TALK + "Sprecher 1: %s\nSprecher 2: %s\n\nSprecher 1 sagt, das Backup läuft durch und ist geprüft.\n"
            % (fx.FIRST_LAST, fx.SECOND_PERSON) + TALK_END)
    _, copy = _import(home, tmp_path, "transcript.txt", text)
    _gone(_body(copy), fx.FIRST_LAST, fx.SECOND_PERSON, fx.SECOND_LAST)


# --------------------------------------------------------------------------- 5: a registered form as it is heard


HEARD = ("%(b)s IT", "%(b)s-IT", "%(b)s I T", "%(b)s it", "%(b)sIT", "%(h)s %(t)s IT", "%(h)s-%(T)s IT")


def test_a_registered_form_is_wiped_in_the_spellings_of_a_speech_recognition(home, tmp_path):
    brand = fx.MEETING_BRANDS[1]
    parts = {"b": brand, "h": brand[:4], "t": brand[4:], "T": brand[4:].capitalize()}
    spellings = [h % parts for h in HEARD] + [(HEARD[0] % parts).lower()]
    text = (TALK + "".join("Früher hat das die %s gemacht, die haben den Server aufgebaut.\n" % s for s in spellings)
            + "Am " "Ende noch einmal als eigene Zeile:\n%s\n" % spellings[1] + TALK_END)
    _, copy = _import(home, tmp_path, "transcript.txt", text,
                      register=[(fx.SERVICE_COMPANY_CODE, "ORG", fx.SERVICE_COMPANY_FORM)])
    body = _body(copy)
    _gone(body, brand, brand[:4] + " " + brand[4:])
    assert body.count(fx.SERVICE_COMPANY_CODE) == len(spellings) + 1, "every spelling became the code, once"
    assert "die %s gemacht, die haben den Server aufgebaut." % fx.SERVICE_COMPANY_CODE in body
