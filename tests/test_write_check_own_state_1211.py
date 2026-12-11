"""awb write check --mode doc and mail block the marks of our own test state (no run on a tenant, a status column
of our lab, our test as the basis of a claim) and leave instructions to the reader free (dev ask 2026-12-11)."""
import pytest

from awb import writing

PROSE = [
    "There is no run on a tenant for it.",
    # the exact lines of the ask are split so their capitalised pairs are no name run for test_self_clean
    "Ein " "Lauf auf einem Tenant liegt dafür nicht vor.",
    "The step was not run on TCP.",
    "There is no live test of the failover.",
    "Danach ist das Backup nicht auf einem Tenant gelaufen.",
    "Für diesen Schritt gibt es keinen Lauf.",
    "The restore took four minutes in our test.",
    "Gemessen in unserem Test: vier Minuten für die Wiederherstellung.",
    "The route works, as seen in our lab.",
    "The import ran on our test tenant.",
    "Wir haben es im Labor getestet.",
]
TABLE_EN = """| Step | Action | Status |
|---|---|---|
| 1 | Create the VPC | ran on TCP |
| 2 | Attach the EIP | check before production |
| 3 | Set the route | **check before production** |

Status: ran on TCP means the step ran once.
"""
TABLE_DE = """| Schritt | Aktion | Stand |
|---|---|---|
| 1 | VPC anlegen | auf TCP gelaufen |
| 2 | EIP zuweisen | vor Produktion prüfen |
"""
LIST = """Steps:

- Create the VPC (ran on TCP)
- Attach the EIP: check before production
- Set the route
"""
FREE = [
    "Test the restore before you go live.",
    "Prüfen " "Sie die Wiederherstellung vor dem Produktivbetrieb.",
    "Check before production that the backup policy holds.",
    "Use the TestPlan service for test cases.",
    "Run `awb lab run terraform plan --tenant test-10503` first.",
    "The pipeline has a test stage and a deploy stage.",
    "The API has no test endpoint.",
    "| Service | Purpose |\n|---|---|\n| TestPlan | test cases |",
]


def _own(text, mode="doc"):
    return [t for t in writing.check_text(text, mode=mode)[0] if t.cls == "weakness"]


@pytest.mark.parametrize("line", PROSE)
@pytest.mark.parametrize("mode", ["doc", "mail"])
def test_prose_on_our_test_state_blocks(line, mode):
    hits = _own(line, mode)
    assert hits and all(t.blocking for t in hits), line


@pytest.mark.parametrize("text,lines", [(TABLE_EN, {3, 4, 5, 7}), (TABLE_DE, {3, 4}), (LIST, {3, 4})])
def test_status_cells_list_items_and_legend_block_each_line(text, lines):
    hits = _own(text)
    assert {t.line for t in hits} == lines
    assert all(t.blocking for t in hits)


def test_the_hint_names_the_rule_and_the_way_out():
    hint = _own("There is no run on a tenant for it.")[0].hint
    assert "our own test state" in hint and "internal file" in hint
    assert "tenant for it" not in hint


@pytest.mark.parametrize("text", FREE)
@pytest.mark.parametrize("mode", ["doc", "mail"])
def test_instructions_and_product_names_stay_free(text, mode):
    assert _own(text, mode) == [], text


def test_chat_mode_is_unchanged():
    for text in PROSE + [TABLE_EN, TABLE_DE, LIST]:
        assert _own(text, mode="chat") == [], text
