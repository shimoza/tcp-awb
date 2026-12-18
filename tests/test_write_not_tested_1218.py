"""The owner's rule of 2026-12-18: a point of a customer's question is tested with its result, or it cannot be tested
for a named reason; a text for others never says "we did not test it". `awb write check` in doc and mail mode blocks
the first-person forms of a negated test verb in English, German and Russian; an instruction to the reader and a
product fact stay free. Invented text only."""
from __future__ import annotations

import pytest

from awb import writing


def _classes(text: str, mode: str = "mail") -> set[str]:
    return {t.cls for t in writing.check_text("# Reply\n\n" + text + "\n", mode=mode)[0]}


@pytest.mark.parametrize("text", [
    "We did not test the operator mode.",
    "We couldn't verify it on the cluster.",
    "I have not tried the second network type.",
    "Das haben wir nicht testen können.",
    "Wir haben den zweiten Fall nicht getestet.",
    "Это мы не тестировали.",
    "Мы это не проверяли.",
])
def test_a_first_person_admission_of_no_test_blocks(text):
    assert "weakness" in _classes(text), text


@pytest.mark.parametrize("text", [
    "Do not test on production.",
    "The API does not check the size of the body.",
    "Nicht prüfen, sondern direkt starten.",
    "Не проверяйте настройку на рабочей системе.",
    "This cannot be tested on TCP because the quota of the tenant is too small.",
    "Это нельзя проверить: квоты тенанта не хватает.",
])
def test_an_instruction_a_product_fact_or_a_named_reason_stays_free(text):
    assert "weakness" not in _classes(text), text
