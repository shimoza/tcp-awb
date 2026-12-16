"""The owner's word of 2026-12-16: a quota increase mail template always tells the customer to send it from an e-mail
address registered in the TCP IAM (KB-ILQR). `awb write check` blocks a quota request without it in mail and doc, and
reports it in chat; a text that only names a quota, or that names the IAM, passes."""
from __future__ import annotations

import pytest

from awb import writing


def _quota(text, mode="mail"):
    return [t for t in writing.check_text(text, mode)[0] if t.cls == "quota-sender"]


@pytest.mark.parametrize("text", [
    "Please send this mail to support to request a quota increase for ECS in eu-de.",
    "We need more ECS quota in eu-de for the migration of 12 servers.",
    "Please raise the vCPU quota of the tenant to 80.",
    "Bitte erhöhen Sie das Kontingent für ECS in eu-de auf 40 vCPU.",
    "Antrag auf Quotenerhöhung für EVS in eu-de.",
])
def test_a_quota_request_without_the_iam_sender_blocks_in_mail_and_doc(text):
    for mode in ("mail", "doc"):
        got = _quota(text, mode)
        assert len(got) == 1 and got[0].blocking and "IAM" in got[0].hint


@pytest.mark.parametrize("text", [
    "Please request a quota increase for ECS. Send the mail from an e-mail address registered in the T Cloud Public IAM.",
    "Bitte erhöhen Sie das Kontingent. Senden Sie die Mail von einer Adresse, die im Identity and Access Management "
    "von T Cloud Public hinterlegt ist.",
    "The quota of the tenant allows 10 servers in eu-de.",
])
def test_a_text_with_the_iam_sender_or_without_a_request_passes(text):
    assert _quota(text) == []


def test_in_chat_it_is_reported_not_blocking():
    got = _quota("Please raise the vCPU quota of the tenant to 80.", "chat")
    assert len(got) == 1 and not got[0].blocking


def test_the_class_is_blocking_and_the_drafting_skill_names_the_rule():
    from pathlib import Path
    assert "quota-sender" in writing.BLOCKING
    skill = (Path(__file__).resolve().parents[1] / "plugin" / "skills" / "drafting" / "SKILL.md").read_text()
    assert "quota increase" in skill and "IAM" in skill
