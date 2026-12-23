"""Two silent failures of the name finder from the security review of 2026-12-22 (P2 and P3).

P2: an opening code fence without a closing line made the rest of the document code, and code gives no name
candidates: every unregistered name after such a line stayed. A fence opens a block only with its closing line.
P3: a missing rules file read as an empty set. Without rules/first-names.txt the first name rules found nothing and
said nothing. A rules file that cannot be read, or a list of first names without an entry, now stops the name
finder with `RulesMissing`, which names the file and no value. The names come from tests/fixtures.py.
"""
from __future__ import annotations

import pytest

from awb import patterns
from awb.intake import wipe
from awb.intake.wipe import lexicon
from awb.intake.wipe import runstate as rs
from tests import fixtures as fx

PERSON = " ".join((fx.MEETING_FIRSTS[0], fx.MEETING_LASTS[0]))
COMPANY = fx.MEETING_COMPANIES[3]

BEFORE = "# Betriebshandbuch\n\nDer Server wird so gestartet:\n\n"
AFTER = ("\nVerantwortlich für den Betrieb ist Herr %s von der %s.\n\nMit freundlichen Grüßen\n%s\n"
         % (PERSON, COMPANY, PERSON))


def _wiped(text: str) -> list[str]:
    state = rs.WipeState()
    rs.learn(state, text, [], [])
    return [text[w.start:w.end] for w in rs.collect(text, [], state)]


@pytest.mark.parametrize("fence", ["```", "```bash", "~~~", "   ```yaml"])
def test_a_fence_that_is_never_closed_does_not_switch_the_name_finder_off(fence):
    text = BEFORE + fence + "\nsystemctl start app\n" + AFTER
    assert not any(a <= text.index(AFTER) < b for a, b in lexicon._code_ranges(text))
    wiped = " ".join(_wiped(text))
    assert fx.MEETING_LASTS[0] in wiped and fx.MEETING_BRANDS[3] in wiped


def test_a_closed_fence_is_code_as_before_and_the_text_after_it_is_prose():
    block = "```\nsystemctl start app\n```\n"
    text = BEFORE + block + AFTER
    a = text.index(block)
    assert (a, a + len(block) - 1) in lexicon._code_ranges(text)
    wiped = " ".join(_wiped(text))
    assert fx.MEETING_LASTS[0] in wiped and fx.MEETING_BRANDS[3] in wiped


def test_a_second_fence_without_an_end_leaves_the_first_block_code():
    block = "```\nsystemctl start app\n```\n"
    text = BEFORE + block + "Dann:\n\n```\n" + AFTER
    ranges = lexicon._code_ranges(text)
    assert (text.index(block), text.index(block) + len(block) - 1) in ranges
    assert not any(a <= text.index(AFTER) < b for a, b in ranges)


def test_a_missing_list_of_first_names_stops_the_name_finder_and_names_the_file(tmp_path, monkeypatch):
    monkeypatch.setattr(patterns, "RULES_DIR", tmp_path)
    with pytest.raises(wipe.RulesMissing) as err:
        wipe._list("first-names.txt")
    assert "first-names.txt" in str(err.value)
    # a list of exemptions that is missing gives fewer exemptions, never more: it reads as empty
    assert wipe._list("known-words-de.txt", section="compound-parts") == frozenset()


def test_a_list_of_first_names_without_an_entry_stops_the_name_finder(tmp_path, monkeypatch):
    monkeypatch.setattr(patterns, "RULES_DIR", tmp_path)
    (tmp_path / "first-names.txt").write_text("# first names\n\n", encoding="utf-8")
    with pytest.raises(wipe.RulesMissing):
        wipe._list("first-names.txt")
    (tmp_path / "first-names.txt").write_text("# first names\njonas\n", encoding="utf-8")
    assert wipe._list("first-names.txt") == frozenset({"jonas"})
    (tmp_path / "standards.txt").write_text("# nothing yet\n", encoding="utf-8")
    assert wipe._list("standards.txt") == frozenset()          # a list of known words may be empty


def test_the_lists_of_this_checkout_load_and_hold_first_names():
    assert len(lexicon._FIRST_NAMES) > 500 and fx.LISTED_FIRST.casefold() in lexicon._FIRST_NAMES


# P1: a person under a product label is no term of the run

def test_a_person_under_a_product_label_is_wiped_and_never_exempts_its_words():
    from awb.intake.wipe import runstate as rs
    from tests import fixtures as fx

    first, last = fx.BLIND_FIRSTS[2], fx.BLIND_LASTS[8]
    text = ("Steckbrief\n\nFirewall: %s %s\nMonitoring: Herr %s\nHypervisor: VMware vSphere 8\n\n"
            "und der Vertrag liegt bei %s.\n" % (first, last, last, last))
    state = rs.WipeState()
    rs.learn(state, text, [], [])
    assert last.casefold() not in state.run_exempt and "vsphere" in state.run_exempt
    wiped = " ".join(text[w.start:w.end] for w in rs.collect(text, [], state))
    assert wiped.count(last) == 3 and "vSphere" not in wiped
