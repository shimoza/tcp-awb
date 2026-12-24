"""Tests of the licence check (awb/tcp/licences.py) and of the price row the estimate takes for it."""
from __future__ import annotations

from decimal import Decimal

import pytest

from awb import calc
from awb.tcp import licences, migrate, price
from tests import rvtools_sample as sample
from tests.test_migrate import FakeFetch, RECORDS, by_row, raw
from tests.test_migrate_vmware import mig, read  # noqa: F401 (fixture)
from tests.test_review import project, run  # noqa: F401 (fixtures)

MORE = RECORDS + [price.Record.from_raw(r) for r in (
    raw("m7n.2xlarge.8", "memo", 8, 64, os_="Windows", payg="0.900000"),
    raw("m7n.2xlarge.8", "memo", 8, 64, os_="Oracle Linux", payg="0.600000"),
    raw("c7n.xlarge.2", "ecsnoc", 4, 8, os_="Windows", payg="0.260000"),
    raw("c7n.xlarge.4", "ecsnoc", 4, 16, os_="SUSE Linux", payg="0.250000"),
    raw("c7n.xlarge.4", "ecsnoc", 4, 16, os_="RedHat Linux", payg="0.240000"),
    raw("c9.large.2", "ecsnoc", 2, 4, os_="RedHat Linux", payg="0.110000"),
)]


@pytest.mark.parametrize("text, said", [
    ("own licences with Software Assurance", licences.OWN), ("BYOL", licences.OWN), ("eigene Lizenzen", licences.OWN),
    ("from the provider", licences.IN_PRICE), ("licence included", licences.IN_PRICE),
    ("", licences.UNDECIDED), ("no own licences", licences.UNDECIDED), ("own or included", licences.UNDECIDED),
    ("own licences?", licences.UNDECIDED), ("see contract", licences.UNDECIDED)])
def test_what_the_customer_says(text, said):
    assert licences.statement(text) == said


@pytest.mark.parametrize("os_, licence, software, decided", [
    ("Red Hat Enterprise Linux 9 (64-bit)", "own subscription", "", licences.OWN),
    ("Microsoft Windows Server 2022 (64-bit)", "own licences", "", licences.OWN_HOST),
    ("Microsoft Windows Server 2022 (64-bit)", "from the provider", "", licences.IN_PRICE),
    ("SUSE Linux Enterprise 15 (64-bit)", "", "", licences.UNDECIDED),
    ("Oracle Linux 8 (64-bit)", "own licences", "Oracle Database 19c", licences.UNDECIDED),
    ("Oracle Linux 8 (64-bit)", "own licences for Linux", "Oracle Database 19c", licences.OWN),
    ("Ubuntu Linux (64-bit)", "own licences", "", licences.NO_LICENCE),
    ("Red Hat Fedora (64-bit)", "", "", licences.NO_LICENCE), ("Oracle Solaris 11 (64-bit)", "", "", licences.NO_LICENCE),
    ("SUSE openSUSE (64-bit)", "", "", licences.NO_LICENCE)])
def test_how_the_estimate_takes_the_licence_of_a_machine(os_, licence, software, decided):
    row = {"os": os_, "licence": licence, "software": software}
    assert licences.decision(row, migrate.os_tier(os_)) == decided


def _text(mig, facts=None):  # noqa: F811
    read(mig, sample.write_copy(mig / "input" / "copy.md"))
    return migrate.write_licences(mig, facts or sample.facts())


def _section(text: str, name: str) -> str:
    return text.split("## %s (" % name)[1].split("\n## ")[0]


def test_every_answer_carries_its_fact_and_the_rest_is_a_question(mig):  # noqa: F811
    text = _text(mig)
    assert text.count(licences.DISCLAIMER) == 1
    windows, sql = _section(text, "Windows Server"), _section(text, "SQL Server")
    assert "in the TCP price: yes" in windows and "shared ECS: no" in windows and "[KB-SOBG]" in windows
    assert "dedicated host: yes" in windows and "in the TCP price: no" in sql and "KB-752O" in sql
    assert "shared ECS: yes" in _section(text, "Red Hat Enterprise Linux")
    assert "has to show: open, no fact carries it" in _section(text, "SUSE Linux Enterprise")
    assert "shared ECS: open, no fact carries it" in _section(text, "Oracle Database")
    for line in text.splitlines():
        if line.startswith("- ") and (": yes" in line or ": no," in line):
            assert "[KB-" in line, line
    asked = text.split("## Questions")[1]
    assert "Customer: does he bring own licences or take them from TCP? (R-2, R-5, R-11, R-12)" in asked
    assert "cover the operating system or the database only? (R-12)" in asked
    assert "R-6" not in asked.split("Microsoft: which own")[1].splitlines()[0], "R-6 takes the licence from TCP"
    assert "only [KB-6EWX], what holds for the other versions? (R-5)" in asked


def test_an_answer_whose_fact_changed_is_open_and_asked(mig):  # noqa: F811
    changed = sample.entry("KB-SOBG", "The service description allows own licences on every server.")
    text = _text(mig, sample.facts({"KB-SOBG": changed}))
    assert "shared ECS: open" in _section(text, "Windows Server")
    assert "Knowledge base: Windows Server, own licence on a shared ECS: the fact is gone or changed" in text


def test_the_estimate_takes_the_row_with_or_without_the_licence_and_shows_both_when_open_at_730_hours(mig):  # noqa: F811
    """Replaces test_the_estimate_takes_the_row_with_or_without_the_licence_and_shows_both_when_open (2026-12-24: the calculator counts 730 hours, KB-YNDP)."""
    read(mig, sample.write_copy(mig / "input" / "copy.md"))
    rows = migrate.map_rows(migrate.load_inventory(mig), migrate.flavors_from_records(MORE))
    migrate.write_mapping(mig, rows, "eu-de", "price API, fetched 2026-09-30 06:00 UTC")
    res = migrate.estimate(mig, lambda region: FakeFetch(MORE), "PAYG")
    lines = by_row(res["rows"])
    assert (lines["R-1"]["os_tier"], lines["R-1"]["line_total"], lines["R-1"]["without_licence"]) == \
        ("open linux", "51.10", "")                                          # own Red Hat subscription
    assert (lines["R-2"]["line_total"], lines["R-2"]["without_licence"]) == ("219.00", "146.00")        # open
    assert (lines["R-3"]["licence"], lines["R-3"]["line_total"]) == (licences.OWN_HOST, "657.00")
    assert (lines["R-6"]["licence"], lines["R-6"]["without_licence"]) == (licences.IN_PRICE, "")
    assert lines["R-4"]["licence"] == "" and lines["R-12"]["without_licence"] == "365.00"
    # only the open Linux rows change in the second total: an own Windows licence cannot run on a shared machine
    linux = [lines[r] for r in ("R-11", "R-12") if lines[r]["status"] == "ok"]
    less = sum(Decimal(x["line_total"]) - Decimal(x["without_licence"]) for x in linux)
    assert less and Decimal(res["total"]) - Decimal(res["total_own"]) == less
    assert calc.find(mig, res["calc_own"]).result == res["total_own"]


def test_the_gate_of_the_estimate_wants_the_licences_and_a_word_on_each_open_one(mig):  # noqa: F811
    read(mig, sample.write_copy(mig / "input" / "copy.md"))
    rec = calc.record(mig, "1 + 1", [], "2", "a total")
    (mig / "migration" / "estimate-PAYG.tsv").write_text("x\n", encoding="utf-8")
    notes = mig / "migration" / "estimate-notes.md"
    notes.write_text("Total 2 (calc:%s). R-2 R-3 R-5 R-11\n" % rec.id, encoding="utf-8")
    assert "migration/licences.md is missing" in migrate._gate_estimate(mig)[0]
    migrate.write_licences(mig, sample.facts())
    assert migrate._gate_estimate(mig) == ["estimate-notes.md does not say how the licence of R-12 is taken"]
    notes.write_text("Total 2 (calc:%s). R-2 R-3 R-5 R-11 R-12\n" % rec.id, encoding="utf-8")
    assert migrate._gate_estimate(mig) == []


def test_the_command_prints_the_answers_and_an_azure_list_has_them_too(mig, capsys):  # noqa: F811
    path = mig / "input" / "azure.csv"
    path.write_text("VM name,Size,Memory GB,OS,Licence\nsql-01,Standard_E8s_v5,64,Windows Server 2022,BYOL\n",
                    encoding="utf-8")
    code, _, _ = run(["migrate", "--project", str(mig), "inventory", str(path)], capsys)
    assert code == 0
    code, out, _ = run(["migrate", "--project", str(mig), "licences"], capsys)
    assert code == 0 and "| R-1 | Windows Server | BYOL | own, dedicated host only |" in out
    assert "the machine name points to a database" in out and "sha256" not in out
