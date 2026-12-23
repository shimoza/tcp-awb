"""Two faults of the calculation rule of `awb review l0` (bug hunt of 2026-12-23).

1. A computed total with a currency ("so the total is 482.00 EUR per month") is of the kind price alone, and the
   rule "a computed number needs its calculation" asked for the kind number: the total passed with a file as
   evidence and no calculation.
2. The result of a calculation given as evidence was looked for in the sentence as the claims table holds it, cut
   to 200 characters: a long table row whose total stands at its end could never be satisfied."""
from __future__ import annotations

from awb import calc, review
from tests.test_review import fill, project, row_with, run, start, writing  # noqa: F401 (fixtures)

PRICED = "Each server costs 120.50 EUR per month, so the total is 482.00 EUR per month."
TEXT = "# Sizing for CUST-Q7M4\n\n%s\n" % PRICED
LONG = ("| " + " | ".join("a general purpose server of the compute service in the first zone %d" % n
                           for n in range(1, 5)) + " | in total 4 x 120.50 EUR | 482.00 EUR |")
TABLE = "# Sizing for CUST-Q7M4\n\n| what | what | what | what | how | total |\n|---|---|---|---|---|---|\n%s\n" % LONG


def _total(r) -> bool:
    return "482.00" in r["sentence"] or "in total" in r["sentence"] or "the total is" in r["sentence"]


def test_a_priced_total_with_a_file_as_evidence_blocks(project, tmp_path, writing, capsys):  # noqa: F811
    d = start(project, tmp_path, text=TEXT)
    assert "price" in row_with(project, "the total is")["kind"]
    fill(project)
    code, out, _ = run(["review", "l0", str(d)], capsys)
    assert code == 1 and "a computed number needs its calculation as evidence" in out


def test_a_priced_total_with_its_calculation_passes(project, tmp_path, writing, capsys):  # noqa: F811
    d = start(project, tmp_path, text=TEXT)
    rec = calc.record(project, "4 * 120.50", [], "482.00")
    fill(project, evidence="evidence/source.md;calc:%s" % rec.id)
    (project / "evidence" / "source.md").write_text("source notes for the claims\n", encoding="utf-8")
    code, out, err = run(["review", "l0", str(d)], capsys)
    assert code == 0, out + err


def test_the_result_at_the_end_of_a_long_row_is_found(project, tmp_path, writing, capsys):  # noqa: F811
    assert len(LONG) > review.MAX_SENTENCE + 40
    d = start(project, tmp_path, text=TABLE)
    assert "482.00" not in row_with(project, "in the first zone 1")["sentence"]     # the table holds the cut row
    rec = calc.record(project, "4 * 120.50", [], "482.00")
    fill(project, evidence="evidence/source.md;calc:%s" % rec.id)
    (project / "evidence" / "source.md").write_text("source notes for the claims\n", encoding="utf-8")
    code, out, err = run(["review", "l0", str(d)], capsys)
    assert "is not in the sentence" not in out and code == 0, out + err


def test_a_long_row_with_another_result_still_blocks(project, tmp_path, writing, capsys):  # noqa: F811
    d = start(project, tmp_path, text=TABLE)
    rec = calc.record(project, "4 * 120.75", [], "483.00")
    fill(project, evidence="evidence/source.md;calc:%s" % rec.id)
    (project / "evidence" / "source.md").write_text("source notes for the claims\n", encoding="utf-8")
    code, out, _ = run(["review", "l0", str(d)], capsys)
    assert code == 1 and "the result of the calculation given as evidence is not in the sentence" in out
