"""The work rules (seal/work-claude/CLAUDE.md): what every working session reads first and what every spawned
project imports. The seal installs the file root-owned and immutable, so a rule missing here stays missing."""
from __future__ import annotations

from pathlib import Path

import pytest

from awb import gate, writing

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "seal" / "work-claude" / "CLAUDE.md"
BUDGET = 60
"""Lines the rules may take: they are loaded into every working session (T-64)."""


def text() -> str:
    return RULES.read_text(encoding="utf-8")


def test_the_work_rules_stay_within_their_line_budget():
    assert 0 < len(text().splitlines()) <= BUDGET


@pytest.mark.parametrize("must", [
    "Write TCP always",                     # the platform name his customers see
    "never repeat it",                      # a name the register does not know is never echoed
    "The prompt hook stops a prompt",        # a registered name never reaches the model
    "live price API",                       # prices are fetched, never recalled
    "`awb price check`",                    # a price sheet is checked to the cent before it leaves
    "shown that it can fail",               # a clean result counts only after the check failed once
    "say where it lands",                   # repository, remote, folder or account before acting
    "Only `awb kb` writes there",           # facts enter the knowledge base through its checks
    "never what it says",                   # a leak is flagged by kind and place, never repeated
    "`awb service check NAME`",              # offered is what the latest service description lists, nothing else
    "at most one question per reply",       # T13: one question, at the end of the reply
    "unless you say otherwise",             # T13: with the default the session takes
    "goes into OPEN.md with its default",   # T13: a question that does not stop the work is not asked in the chat
    "a \"go\" covers the whole list",        # T13: never re-ask after a go
    "the user and the window named",        # T13: a command for him names the user and the window
    "At most one command block per reply",  # T5: one block for him at most
    "one line naming the user and the command",  # T5: a held take or a blocked intake is one line, no explanation
    "goes through `awb paste`, not into the chat",  # T8: terminal output lands in a file, masked
    "the tag awb-project = the project code",  # PT: every create of a project carries its tag
])
def test_work_rules_keep_tcp_and_remaining_requirements(must):
    """Replaces test_the_work_rules_carry_each_rule (owner rule 2026-11-17): keep owner choices and remaining checks."""
    assert must in text()
    assert "T Cloud Public" not in text()


def test_the_work_rules_are_not_the_developer_instructions():
    t = text()
    assert "Build state lives in build/" not in t
    assert "first failing one" not in t


def test_the_work_rules_pass_the_writing_check():
    tells, _ = writing.check_file(RULES, mode="doc", scope="tcp")
    assert [(t.cls, t.line) for t in tells if t.blocking] == []


def test_the_work_rules_pass_the_gate():
    assert gate.scan_files([RULES], None) == []


def test_the_work_rules_keep_the_status_current_after_every_step():
    """2026-10-06: STATE.md lagged five days behind the work and the portal showed the old status."""
    t = text()
    assert "After every step that" in t and "Status: and Next: lines" in t and "in the same commit" in t


def test_the_work_rules_name_the_import_and_the_promise_of_wipe_mode():
    """T4: material comes in through his awb import; a hold is one line; the promise is "every name the rules
    recognise", never "every name"."""
    t = " ".join(text().split())
    assert "his `awb import CODE`" in t and "through `awb intake`" not in t
    assert "`held: run awb import tcp-xxxx as the owner in your own terminal`" in t
    assert "every name the rules recognise as a token" in t
    assert "never an `awb intake`, register or bucket block" in t


def test_drafts_are_checked_and_translated_without_pronoun_rules():
    """Replaces test_the_work_rules_check_every_draft_first_and_translate_in_one_step (owner rule 2026-11-17): keep owner choices and remaining checks."""
    t = " ".join(text().split())
    assert "He sees a draft only after `awb write check` of its file ran clean in the same turn" in t
    assert "a mail draft goes into a file" in t
    assert "`awb write translate FILE --to de --to ru`" in t and "never by rewriting" in t
    assert "I and never `we`" not in t and "first person singular" not in t.lower()


def test_he_is_talked_to_in_russian_and_reviews_a_russian_md_before_any_pdf():
    """Replaces test_chain_1_a_german_customer_gets_german_and_he_reads_russian and
    test_chain_2_he_asks_in_russian_or_english_and_gets_english_only (the owner's rule of 2026-12-18): the talk is
    Russian always, another language only on his word in the session; he reviews a Russian md copy; no PDF and no
    final German or English file before he says the document is fine; after his edits the whole Russian text."""
    t = " ".join(text().split())
    assert "You talk to him in Russian always; another language only when he asks for it in this session" in t
    assert "he reviews only its Russian copy as an md file" in t and "never a PDF" in t
    assert "No PDF and no final German or English file before he says the document is fine" in t
    assert "покажи результирующее письмо на русском" in t and "show the whole resulting text in Russian" in t
    assert "you talk to him in English" not in t and "Chain 2" not in t


def test_the_work_rules_carry_no_english_note():
    """LG2: the session never comments on his English, his dictation slips or his punctuation."""
    t = " ".join(text().split())
    assert "Never comment on his English, dictation slips or punctuation" in t
    assert "English note" not in t and "Reply in English" not in t


def test_the_drafting_skill_says_russian_talk_and_no_pdf_before_his_ok_in_both_copies():
    """Replaces test_the_drafting_skill_names_both_chains_in_both_copies (the owner's rule of 2026-12-18)."""
    for rel in ("seal/work-claude/skills/drafting/SKILL.md", "plugin/skills/drafting/SKILL.md"):
        s = " ".join((ROOT / rel).read_text(encoding="utf-8").split())
        assert "You talk to him in Russian always." in s and "Chain 2" not in s, rel
        assert "No PDF and no final German or English file until he says the document is fine" in s, rel
        assert "`awb write translate FILE --to de --to ru`" in s and "You never correct his English" in s, rel
        assert "English note" not in s, rel


def test_a_command_for_him_names_the_machine_too():
    """Fix of 2026-12-24: a block without the machine left him to guess where to run it."""
    assert "the machine (host awb unless said otherwise), the user and the window named" in " ".join(text().split())
