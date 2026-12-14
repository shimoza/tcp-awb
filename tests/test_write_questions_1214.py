"""The owner's word of 2026-12-14 (asks 2026-12-14-tcp-bqxi-8, -9 and -10): no heading, table head or lead line in the form
of an indirect question, and a translation may write a small number as a word."""
import pytest

from awb import writing


def _tells(text, mode="doc"):
    return [t for t in writing.check_text(text, mode=mode)[0] if t.cls == "indirect-question"]


@pytest.mark.parametrize("text", [
    "What you need:\n\n- a key\n", "What you decide:\n", "Good to know:\n\n- one\n", "The following applies:\n",
    "What stays after a removal: you cannot delete the project.\n", "## 1.1 Where it is covered\n",
    "# 1. Where you stand\n", "## 2.2 A name of your own: What you need\n",
    "| What you see | Action |\n|---|---|\n| a | b |\n", "| Way | When to deviate |\n|---|---|\n| a | b |\n",
    "Was man braucht:\n\n- ein Konto\n", "| Wer sie bekommt | Rolle |\n|---|---|\n| a | b |\n", "Что вам нужно:\n\n- ключ\n",
])
def test_a_title_as_an_indirect_question_blocks_in_a_document(text):
    found = _tells(text)
    assert len(found) == 1 and found[0].blocking
    assert not any(t.blocking for t in _tells(text, "chat"))


@pytest.mark.parametrize("text", [
    "Prerequisites:\n\n- a key\n", "Enter these values in the input files:\n", "## How to connect a spoke\n",
    "## What does it cost?\n", "When the run ends, the state is in the bucket.\n",
    "Where you use two zones:\n\n- add a subnet\n", "| Symptom | Action |\n|---|---|\n| What you see is empty | b |\n",
    "What you enter there is the account ID.\n", "```\nWhat you need:\n```\n", "Voraussetzungen:\n",
])
def test_a_noun_an_instruction_a_real_question_and_a_plain_clause_pass(text):
    assert _tells(text) == []


def _differ(before, after):
    return [k.kind for k in writing.keep(before, after, across=True) if not k.same]


def test_a_translation_may_write_a_small_number_as_a_word():
    assert _differ("Use two tenants and four networks.", "Es sind zwei Tenants und vier Netze.") == []
    assert _differ("It needs five VPCs.", "Нужны пять VPC.") == []
    assert _differ("It needs five VPCs.", "Нужны 5 VPC.") == []
    assert _differ("The VMs run.", "Die virtuellen Maschinen laufen.") == []
    assert _differ("It takes 3 steps.", "Es sind drei Schritte.") == ["number"]
    assert _differ("Use two tenants.", "Es sind drei Tenants.") == ["number"]
    assert _differ("Two zones.\n\nA node.\n", "Zonen.\n\nZwei Knoten.\n") == ["number"]
