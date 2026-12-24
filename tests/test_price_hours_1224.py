"""The hours of a month (2026-12-24, KB-YNDP read again): the public price calculator counts 730, not 720. One constant
in awb/tcp/price.py, an equal one in the server that ships alone, and a difference of the default that shows itself as
hours in `awb pricebook diff`."""
from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

from awb.tcp import migrate, price, pricebook, tcp_facts_mcp
from tests.test_pricebook import DISKS, HEAD, WEB, api, folder, quiet, run, sheet_cells, spec_file  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


def test_every_part_counts_the_730_hours_of_the_calculator():
    assert price.CALCULATOR_HOURS == 730
    assert pricebook.DEFAULT_HOURS == migrate.HOURS_PER_MONTH == price.CALCULATOR_HOURS
    assert tcp_facts_mcp.HOURS["month"] == tcp_facts_mcp.HOURS["months"] == price.CALCULATOR_HOURS


def test_no_text_says_the_calculator_counts_720_hours():
    files = [*(ROOT / "awb").rglob("*.py"), *(ROOT / "docs").glob("*.md"), *(ROOT / "plugin").rglob("*.md"),
             ROOT / "README.md", ROOT / "COMMANDS.md", ROOT / "INTERFACES.md"]
    wrong = re.compile(r"720 (?:h\b|hours)[^.]{0,20}(?:a month|as the|unless)|month (?:is|=) 720|calculator counts 720"
                       r"|hours=720|720 when")
    assert [str(p.relative_to(ROOT)) for p in files if wrong.search(p.read_text(encoding="utf-8"))] == []


def test_a_workbook_of_before_against_its_specification_shows_the_hours(folder, api, monkeypatch, capsys):  # noqa: F811
    spec = spec_file(folder, HEAD + WEB % "4" + DISKS)
    monkeypatch.setattr(pricebook, "DEFAULT_HOURS", Decimal(720))
    assert run(["build", spec, "--out", folder / "old.xlsx", "--no-record"]) == 0
    monkeypatch.setattr(pricebook, "DEFAULT_HOURS", price.CALCULATOR_HOURS)
    capsys.readouterr()
    assert run(["diff", folder / "old.xlsx", spec]) == 1
    out = capsys.readouterr().out
    assert "changed  web servers  hours  720 -> 730" in out and "unit price" not in out
    assert "note: hours 720 and 730 on 1 line(s): a line without hours counts 730 hours a month since 2026-12-24" in out
    assert run(["diff", folder / "old.xlsx", spec, "--no-prices"]) == 1       # no price asked, the hours still show
    out = capsys.readouterr().out
    assert "changed  web servers  hours  720 -> 730" in out and "data disks" not in out
    assert run(["build", spec, "--against", folder / "old.xlsx", "--no-record"]) == 0
    assert "note      hours 720 and 730 on 1 line(s)" in capsys.readouterr().out


def test_a_specification_that_states_720_hours_keeps_them(folder, api, capsys):  # noqa: F811
    spec = spec_file(folder, HEAD + (WEB % "4") + "hours: 720\n")
    assert run(["build", spec, "--no-record"]) == 0
    assert sheet_cells(folder / "est.xlsx", values=True)["L5"] == 244.8
    capsys.readouterr()
    assert run(["diff", folder / "est.xlsx", spec]) == 0
    run(["diff", folder / "est.xlsx", spec, "--no-prices"])
    assert "hours" not in capsys.readouterr().out
