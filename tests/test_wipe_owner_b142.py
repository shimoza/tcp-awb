"""B-142 part 1 (dev ask 2026-12-14-tcp-bqxi-1, the owner's word of 2026-12-14): the owner of the host stays
recognisable in a clean copy. Every mention of his display name (`owner_name` of the host file, AWB_OWNER_NAME on a
laptop) becomes the one fixed token [owner]: the full name, the first name alone, the surname alone, in the case forms
and letter cases the person rules know, as a speaker label too. Never a number and never the name. His first name
alone is a numbered person when a second person of the text carries it; a registered form always wins. Every place
that reads the bracket tokens takes [owner] too.

The owner is an invented name of tests/fixtures.py, set through AWB_OWNER_NAME or a host file stand-in.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest

from awb import cleanlm, cleanlogs, doctrace, gate, intake, kbpattern, pastein, report, reveal, wipelearn
from awb.candidates import _token_key
from awb.crosscheck import _is_replacement
from awb.intake import copycheck
from awb.intake.engine import _Engine
from awb.intake.wipe import runstate as rs
from awb.report import Hit
from awb.tcp import xchg
from tests import fixtures as fx

OWNER, FIRST, LAST = fx.OWNER_NAME, fx.OWNER_FIRST, fx.OWNER_LAST
NUMBERED = re.compile(r"\[person \d+\]")


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setenv("AWB_OWNER_NAME", OWNER)
    doctrace.owner_name.cache_clear()
    yield OWNER
    doctrace.owner_name.cache_clear()


def _clean(*texts: str, entries=()) -> list[str]:
    engine = _Engine(list(entries))
    for i, t in enumerate(texts):
        engine.detect("%d detect" % i, t)
    return [engine.sanitize(t, "%d" % i)[0] for i, t in enumerate(texts)]


def _gone(copy: str, *values: str) -> None:
    for i, v in enumerate(values):
        assert not re.search(r"(?<![^\W_])%s(?![^\W_])" % re.escape(v), copy, re.IGNORECASE), "value %d left" % i


# --------------------------------------------------------------------------- the forms of his name


def test_every_form_of_the_owner_becomes_the_one_token(owner):
    text = ("%s  10:03\nHallo zusammen, hier ist %s. Herr %s hat das Angebot geschickt.\n\n"
            "%s  10:04\nDanke %s, und %ss Plan passt. %s sagt, %s weiß es.\n\n"
            "%s, %s: ok\n" % (OWNER, FIRST, LAST, fx.PLANTED_PERSON, FIRST, LAST, LAST.lower(), FIRST.lower(),
                              LAST.upper(), FIRST.upper()))
    (copy,) = _clean(text)
    _gone(copy, FIRST, LAST)
    assert copy.startswith("[owner]  10:03\n"), "the speaker label"
    assert "hier ist [owner]." in copy and "Herr [owner] hat" in copy
    assert "Danke [owner], und [owner] Plan" in copy, "the genitive goes with the name"
    assert "[owner] sagt, [owner] weiß" in copy, "in lower case"
    assert "[owner]: ok" in copy, "Last, First in capitals is one token"
    assert not re.search(r"\[owner \d+\]", copy), "never a number"
    assert NUMBERED.search(copy), "the other speaker keeps a numbered token"


def test_a_name_the_rules_found_around_the_owner_keeps_its_own_token(owner):
    (copy,) = _clean("Teilnehmer: %s und %s\nFrau %s und Herr %s sind dabei.\n"
                     % (OWNER, fx.SECOND_PERSON, fx.MEETING_LASTS[1], LAST))
    _gone(copy, FIRST, LAST, fx.SECOND_FIRST, fx.SECOND_LAST, fx.MEETING_LASTS[1])
    assert "Herr [owner] sind" in copy
    assert copy.count("[owner]") == 2


def test_his_first_name_alone_is_a_numbered_person_when_another_person_carries_it(owner):
    alone, shared = _clean("Danke %s, das passt.\n" % FIRST,
                           "%s hat mit %s gesprochen. Danke %s, das passt.\n" % (fx.OWNER_NAMESAKE, FIRST, FIRST))
    assert alone == "Danke [owner], das passt.\n"
    _gone(shared, FIRST, fx.MEETING_LASTS[3])
    assert "[owner]" not in shared, "with a second such person his first name stays a numbered person"
    assert len(set(NUMBERED.findall(shared))) == 1, "the namesake and the first name alone share one number"


def test_his_full_name_stays_his_next_to_a_namesake(owner):
    (copy,) = _clean("%s und %s waren da, %s hat das Protokoll.\n" % (OWNER, fx.OWNER_NAMESAKE, FIRST))
    _gone(copy, FIRST, LAST, fx.MEETING_LASTS[3])
    assert copy.startswith("[owner] und [person 1] waren da, [person 1] hat")


def test_a_surname_of_the_word_lists_goes_only_where_it_stands_as_a_name(monkeypatch):
    monkeypatch.setenv("AWB_OWNER_NAME", fx.OWNER_WORD_NAME)
    first, last = fx.OWNER_WORD_NAME.split()
    (copy,) = _clean("Laut " "Herr %s ist das Netz zu %s. %s meinte, %s hat recht. %s ist es nicht.\n"
                     % (last, last.lower(), first, last, last))
    assert copy == ("Laut " "Herr [owner] ist das Netz zu %s. [owner] meinte, [owner] hat recht. %s ist es nicht.\n"
                    % (last.lower(), last)), "the adjective and the word at the start of a sentence stay"


def test_a_particle_of_his_name_goes_with_it(monkeypatch):
    monkeypatch.setenv("AWB_OWNER_NAME", "%s van %s" % (FIRST, LAST))
    (copy,) = _clean("Laut %s van %s und Herrn van %s passt das.\n" % (FIRST, LAST, LAST))
    assert copy == "Laut [owner] und Herrn [owner] passt das.\n"


def test_a_registered_form_wins_over_the_owner(owner, register_path, home, tmp_path):
    with open(home.register, "a", encoding="utf-8") as fh:
        fh.write("\t".join((fx.CUSTOMER_CODE, "CUST", "%s Logistik" % LAST, fx.TODAY, "active")) + "\n")
    f = tmp_path / "notes.txt"
    f.write_text("Die %s Logistik liefert. %s hat das geprüft und %s bestätigt.\n" % (LAST, OWNER, FIRST),
                 encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    (copy,) = [o.read_text(encoding="utf-8") for o in res.outputs if o.name != "intake-report.md"]
    assert "Die %s liefert. [owner] hat das geprüft und [owner] bestätigt." % fx.CUSTOMER_CODE in copy
    _gone(copy, FIRST, LAST)


def test_the_count_line_of_the_import_names_the_owner(owner, home, tmp_path):
    f = tmp_path / "transcript.txt"
    f.write_text("%s  10:03\nHallo, hier ist %s.\n\n%s  10:04\nDanke %s.\n" % (OWNER, FIRST, fx.SECOND_PERSON, LAST),
                 encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    assert res.wiped["owner"] == 3
    assert "owner 3" in intake.wiped_text(res.wiped)
    assert intake.wiped_text(Counter({"person": 2, "owner": 3})) == "person 2, owner 3"
    public = res.public_report.read_text(encoding="utf-8")
    assert "[owner]" in public and LAST not in public, "the public report names the token, never the name"


def test_without_a_name_nothing_changes(monkeypatch):
    monkeypatch.delenv("AWB_OWNER_NAME", raising=False)
    assert doctrace.owner_name_set() == "", "a laptop without the variable and without a host file: no owner"
    assert rs.WipeState().owner is None
    (copy,) = _clean("%s  10:03\nHallo, hier ist %s.\n" % (OWNER, FIRST))
    assert "[owner]" not in copy and NUMBERED.search(copy)


def test_the_host_file_names_the_owner(monkeypatch, tmp_path):
    conf = tmp_path / "paths.conf"
    conf.write_text("owner_name = %s\n" % OWNER, encoding="utf-8")
    monkeypatch.setenv("AWB_CONF", str(conf))
    monkeypatch.delenv("AWB_OWNER_NAME", raising=False)
    assert doctrace.owner_name_set() == OWNER
    (copy,) = _clean("Hallo, hier ist %s.\n" % OWNER)
    assert copy == "Hallo, hier ist [owner].\n"


def test_awb_clean_on_a_laptop_reads_the_variable(owner):
    engine = cleanlm.engine([], [])
    (copy, counts) = engine.sanitize("Danke %s und %s.\n" % (LAST, fx.SECOND_PERSON), "x.clean.md")
    assert copy.startswith("Danke [owner] und ") and counts["owner"] == 1
    engine.wipe.trusted = True   # awb clean --kind logs guesses no name, his own is none
    assert engine.sanitize("login by %s\n" % OWNER, "x.clean.log")[0] == "login by [owner]\n"


def test_the_trusted_fast_path_writes_the_owner_too(owner, home, tmp_path):
    f = tmp_path / "notes.md"
    f.write_text("Protokoll von %s: der Server ist fertig.\n" % OWNER, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home, trusted=True)
    (copy,) = [o.read_text(encoding="utf-8") for o in res.outputs if o.name != "intake-report.md"]
    assert "Protokoll von [owner]: der Server" in copy


def test_a_pasted_transcript_gives_the_owner_his_token(owner):
    engine = _Engine([])
    text = ("00:00:05 %s: Hallo zusammen.\n00:00:21 %s: Danke %s.\n00:00:40 %s: Gern.\n"
            % (OWNER, fx.SECOND_PERSON, FIRST, OWNER))
    raw, spoken = pastein.tokenize_speakers(engine, text)
    assert spoken == 3
    engine.detect("paste detect", raw)
    body, _ = engine.sanitize(raw, "paste output")
    assert body == "00:00:05 [owner]: Hallo zusammen.\n00:00:21 [person 1]: Danke [owner].\n00:00:40 [owner]: Gern.\n"
    assert pastein._who(body, persons_only=True) == ["[owner]", "[person 1]"]
    assert pastein._WHOLE["person"].match("[owner]; [person 2]")


# --------------------------------------------------------------------------- every reader of the tokens


def test_the_token_grammar_takes_the_owner():
    assert rs.TOKEN_RE.fullmatch("[owner]") and _token_key("owner") == "[owner]"
    assert [s.cls for s in rs._token_spans("Danke [owner].")] == ["token"]
    assert rs.merge_customer_code("[owner] [owner] sagt") == "[owner] sagt"
    assert intake._safe_form("[owner]") == "wiped_owner"
    assert report.CLASS_WORDS["owner"] == "owner" and ("owner", "owner") in report.TOKEN_CLASSES
    assert rs.collect("[owner] sagt, [owner] hat recht.", []) == [], "no rule reads the token as a name"


def test_the_protected_spans_of_the_model_pass_hold_the_owner():
    text = "Danke [owner], das passt."
    assert (6, 13) in cleanlm._protected(text) and text[6:13] == "[owner]"
    assert "[owner]" in cleanlm.PROMPT
    assert _is_replacement("[owner]"), "an answer of the cross check that is the token is no finding"


def test_the_copy_checks_count_the_owner():
    assert copycheck.token_faults("[owner] [owner] hat") and copycheck.token_faults("[x [owner]]")
    assert copycheck.heading_tokens("# Plan von [owner]\n\nText.\n") == 1
    assert cleanlogs._TOKEN_VALUE.match("[owner]")
    assert kbpattern._INTAKE_TOKEN_RE.search("wie [owner] sagt")


def test_the_gate_and_the_put_check_let_the_owner_pass(register_path, tmp_path):
    text = "Das " "Passwort hat [owner] geändert, Passwort: [owner]\n"
    assert gate.prose_password_spans(text) == []
    assert gate.classes_left(text) == []
    f = tmp_path / "notes.md"
    f.write_text("# Protokoll\n\n[owner] und [person 1] prüfen das Netz.\n", encoding="utf-8")
    assert xchg.check_problems(f, register=register_path, mirror_image=True) == []


def test_reveal_puts_his_name_back(owner, register_path):
    from awb import register
    named, stats = reveal.reveal_text("Danke [owner], %s." % fx.CUSTOMER_CODE, register.load(register_path))
    assert named == "Danke %s, %s." % (OWNER, fx.CUSTOMER_FORMS[0]) and stats["replaced"] == 2
    kept, stats = reveal.reveal_text("Danke [owner].", [], owner="")
    assert kept == "Danke [owner]." and stats["unknown"] == 1


def test_the_map_names_the_owner_and_the_review_queue_never_sees_him(owner, home):
    engine = _Engine([])
    engine.sanitize("Danke %s und %s.\n" % (OWNER, fx.SECOND_PERSON), "1.clean.md")
    rows = {(h.token, h.cls) for h in engine.hits.values()}
    assert ("[owner]", "owner") in rows, "the map of awb clean gets the token with its class"
    hits = [Hit(token="[owner]", cls="owner", value=OWNER, where={"F-AAAA body": [0]}, rule=rs.OWNER_RULE)]
    assert wipelearn.after_run(home, fx.CUSTOMER_CODE, hits) == Counter()
    assert not Path(wipelearn.review_file(home)).exists() or OWNER not in Path(wipelearn.review_file(home)).read_text(
        encoding="utf-8")
