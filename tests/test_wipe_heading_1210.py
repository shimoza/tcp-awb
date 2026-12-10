"""A company name in a heading, in every shape (dev ask 2026-11-29 and the dry run of 2026-12-10).

The dry run on the release of 2026-12-10 kept the replacement counts of the copies the ask named: a company name
still stood in their headings. The class behind it: the owner's blocklist was matched as he wrote its lines, in
their case and inside the boundaries they draw, so the name in capitals, glued to a product word or to a digit or
spread out passed the wipe; the final check read no blocklist at all and read a heading like any line, so the miss
was silent. A name no list knows
glued to a product word in a heading (NAMECloud) passed the heading rule too.

Now a plain blocklist form is found the way a registered form is (`gate.blocklist_spans`), the heading rule takes a
name glued to a product word or a digit, the final check withholds a copy with a registered or blocklist form
that starts a word of a heading (copycheck rule 4, class heading), and the dry run counts the
names wiped in the headings of each copy (its column headings). Every value is invented (tests/fixtures.py).
"""
from __future__ import annotations

import io
import time
from collections import Counter

import pytest

from awb import dryfailed, gate, importcmd, importfail, intake
from awb.intake import copycheck, keep
from tests import fixtures as fx
from tests.test_import import owner_terminal, project  # noqa: F401  (fixtures)

BODY = ("\n\nDer Kunde betreibt zwei Standorte mit je einem Serverraum und möchte in die Cloud wechseln. Die " "Server "
        "sind alt und die Lizenzen laufen aus. Das " "Zielbild sieht eine VPC mit drei Subnetzen vor und nicht mehr.\n")
KEPT = ("Serverraum", "Lizenzen", "Zielbild", "Subnetzen")

COMPANIES = {"registered": fx.HEADING_REGISTERED, "blocklist": fx.HEADING_BLOCKED, "unknown": fx.HEADING_UNKNOWN}


def _shapes(full: str) -> dict[str, str]:
    brand = full.split()[0]
    plain = " ".join(full.split()[:2])
    return {
        "markdown, the name alone": "# %s" % brand,
        "markdown, with its legal form": "# %s" % full,
        "markdown, without its legal form": "## %s" % plain,
        "markdown, in capitals": "# %s" % plain.upper(),
        "markdown, the name alone in capitals": "# %s" % brand.upper(),
        "markdown, glued to a hyphen": "## %s-Cloud " "Migration" % brand,
        "markdown, in capitals before a hyphen": "## %s-Migration" % brand.upper(),
        "markdown, glued to a product word": "## %sCloud " "Konzept" % brand,
        "markdown, glued to a digit": "## %s2 " "Migration" % brand,
        "markdown, numbered after a noun": "## 2.1 Netzwerk %s" % brand,
        "underlined title": "%s\n========" % brand,
        "underlined title with its legal form": "%s\n-----------" % full,
        "bold line": "**%s**" % brand,
        "bold line in capitals": "**%s MIGRATION**" % brand.upper(),
    }


SHAPES = sorted(_shapes(fx.HEADING_BLOCKED))


@pytest.fixture
def lists(home, tmp_path, monkeypatch):
    """The registered company in the register (its full name and its name alone) and the blocked one in a blocklist
    of the owner's shape: a name between the boundaries he draws, in his case."""
    with open(home.register, "a", encoding="utf-8") as fh:
        for form in (fx.HEADING_REGISTERED, fx.HEADING_REGISTERED.split()[0]):
            fh.write("\t".join((fx.CUSTOMER_CODE, "CUST", form, fx.TODAY, "active")) + "\n")
    blocklist = tmp_path / "owner-blocklist.txt"
    blocklist.write_text("(?<![A-Za-z0-9])%s(?![A-Za-z0-9])\n" % fx.HEADING_BLOCKED.split()[0], encoding="utf-8")
    monkeypatch.setattr(gate, "blocklist_files", lambda: [blocklist])
    return blocklist


def _import(home, folder, name: str, data) -> tuple:
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / name
    if isinstance(data, bytes):
        f.write_bytes(data)
    else:
        f.write_text(data, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    copies = [o.read_text(encoding="utf-8") for o in res.outputs if o.name != "intake-report.md"]
    return res, copies


def _body(copy: str) -> str:
    return copy.split("- notes:", 1)[1].split("\n", 1)[1]


@pytest.mark.parametrize("cls", sorted(COMPANIES))
@pytest.mark.parametrize("shape", SHAPES)
def test_a_company_name_in_a_heading_is_wiped_in_every_shape(home, lists, tmp_path, shape, cls):
    full = COMPANIES[cls]
    _, copies = _import(home, tmp_path / "in", "concept.md", _shapes(full)[shape] + BODY)
    assert copies, "the copy was withheld: the wipe missed what the final check found"
    body = _body(copies[0])
    assert full.split()[0].casefold() not in body.casefold(), "the company name is still in the heading"
    for kept in KEPT:
        assert kept in body, kept


def test_a_name_in_the_body_too_is_wiped_in_the_heading(home, lists, tmp_path):
    for cls, full in sorted(COMPANIES.items()):
        for i, (shape, head) in enumerate(sorted(_shapes(full).items())):
            _, copies = _import(home, tmp_path / cls / str(i), "concept.md",
                                head + BODY + "\nDie %s betreibt das Netz.\n" % full)
            assert copies, "%s, %s: withheld" % (cls, shape)
            assert full.split()[0].casefold() not in _body(copies[0]).casefold(), "%s, %s" % (cls, shape)


def _docx(heading: str) -> bytes:
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_heading(heading, 1)
    d.add_paragraph(BODY.strip())
    d.add_heading("Netzwerk", 2)
    d.add_paragraph("Im zweiten Raum steht die Firewall und das " "Backup läuft jede Nacht auf ein Band.")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


@pytest.mark.parametrize("cls", sorted(COMPANIES))
def test_a_company_name_in_a_docx_heading_style_is_wiped(home, lists, tmp_path, cls):
    full = COMPANIES[cls]
    brand = full.split()[0]
    for i, heading in enumerate((brand, full, brand.upper(), "%sCloud " "Konzept" % brand)):
        _, copies = _import(home, tmp_path / str(i), "concept.docx", _docx(heading))
        assert copies, "withheld"
        assert brand.casefold() not in _body(copies[0]).casefold(), heading.replace(brand, "NAME")
        assert "Serverraum" in _body(copies[0])


def test_the_words_of_a_heading_that_are_no_name_stay(home, lists, tmp_path):
    text = ("# Zielarchitektur\n\n## PostgreSQL Cluster\n\n## OpenStack " "Migration\n\n## Windows2019 Server\n\n"
            "## CloudFormation " "Vorlagen\n\n**Offene " "Punkte**" + BODY)
    _, copies = _import(home, tmp_path, "concept.md", text)
    body = _body(copies[0])
    for kept in ("Zielarchitektur", "PostgreSQL", "OpenStack", "Windows2019", "CloudFormation", "Offene " "Punkte"):
        assert kept in body, kept
    assert "[" not in body


# --------------------------------------------------------------------------- the blocklist forms


def test_a_blocklist_line_gives_the_plain_forms_it_spells_out():
    brand = fx.HEADING_BLOCKED.split()[0]
    two = " ".join(fx.HEADING_BLOCKED.split()[:2])
    assert gate.blocklist_line_forms("(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % brand) == [brand]
    assert gate.blocklist_line_forms(r"\b%s\b" % brand) == [brand]
    assert gate.blocklist_line_forms("(?i:%s)" % brand.lower()) == [brand.lower()]
    assert gate.blocklist_line_forms(two.replace(" ", r"\s+")) == [two]
    assert gate.blocklist_line_forms(two.replace(" ", "[-_ ]")) == [two]
    assert gate.blocklist_line_forms("(?i:%s|%s)" % (brand, two.replace(" ", "[-_]"))) == [brand, two]
    # a pattern of a naming scheme or a path names no plain form: its pattern alone finds it
    for line in ("(?<![A-Za-z0-9])(?:CLIENT|PARTNR)[0-9]+(?![A-Za-z0-9])", "(?<![A-Za-z0-9])MARKR_[A-Z0-9_]+",
                 "(?i:names[.](?:main|local))", "abc"):
        assert gate.blocklist_line_forms(line) == [], line


def test_a_blocklist_word_is_wiped_in_any_case_and_glued(lists):
    brand = fx.HEADING_BLOCKED.split()[0]
    for text in ("ticket of %s" % brand, "ticket of %s" % brand.upper(), "the %sCloud portal" % brand,
                 "host %s2 is down" % brand, "the %s-Netz" % brand.upper(), " ".join(brand.upper())):
        clean, counts = gate.wipe_gate_classes(text)
        assert brand.casefold() not in clean.replace(" ", "").casefold(), text.replace(brand, "N")
        assert gate.WITHHELD_TOKEN in clean and counts["blocklist"] == 1
    # the gate of a commit reads the lines as he wrote them
    assert gate._detect_blocklist(brand) and not gate._detect_blocklist(brand.upper())


# --------------------------------------------------------------------------- the final check: rule 4


def test_the_heading_check_finds_a_form_that_starts_a_word_of_a_heading():
    name, word = fx.HEADING_REGISTERED.split()[:2]
    keys = {name.lower(), "zqrt"}
    shapes = ["# %s" % name, "# %s %s" % (name.upper(), word.upper()), "## %sCloud Konzept" % name,
              "## %s2 Migration" % name, "## Netz-%s" % name, "**%s**" % " ".join(name.upper()),
              "%s %s\n=====" % (name, word), "\n\n%s Netz\n\n" % name]
    for i, text in enumerate(shapes):
        assert copycheck.heading_hits(text, keys) == 1, "shape %d" % i
    for text in ("# ZQRT Netz", "# Zqrt2", "# ZqrtNet"):
        assert copycheck.heading_hits(text, keys) == 1, text
    for text in ("Die %s betreibt das Netz." % name, "# Zqrtland", "# Netz", "# F-ABCD\n", "| %s | Wert |" % name):
        assert copycheck.heading_hits(text, keys) == 0, text
    assert copycheck.heading_hits("# %s" % name, {name.lower()[:3]}) == 0, "a form of three letters is no part"


def test_the_heading_tokens_count_the_names_wiped_in_headings():
    text = ("# F-ABCD\n\n# [company 1] Konzept\n\n## %s Netz\n\nDie [company 1] betreibt [name 2].\n\n**[withheld]**\n"
            % fx.CUSTOMER_CODE)
    assert copycheck.heading_tokens(text) == 3
    assert copycheck.heading_tokens("Die [company 1] betreibt das Netz.") == 0


def _miss(home, monkeypatch, brand: str) -> None:
    """A miss of the wipe: the word on the keep list (no rule of the wipe takes it) and the wipe of the blocklist
    off."""
    keep.keep_phrases(home, [brand, brand.upper()])
    monkeypatch.setattr(gate, "wipe_gate_classes", lambda text: (text, Counter()))


def test_a_miss_of_the_wipe_withholds_the_copy_with_the_class_heading(home, lists, tmp_path, monkeypatch):
    """The wipe misses (stands in for any future miss): the final check finds the word in the heading, withholds the
    copy and says its classes, never the value."""
    brand = fx.HEADING_BLOCKED.split()[0]
    _miss(home, monkeypatch, brand)
    res, copies = _import(home, tmp_path, "concept.md", "# %s\n" % brand.upper() + BODY)
    assert copies == []
    (fid,) = res.held
    rec = res.public_report.read_text(encoding="utf-8")
    assert "final check failed (heading 1)" in rec
    assert brand.casefold() not in rec.casefold()


# --------------------------------------------------------------------------- the dry run proves it


def _import_well(home, project, folder, text: str) -> str:
    folder.mkdir()
    f = folder / "concept.md"
    f.write_text(text, encoding="utf-8")
    assert importcmd.run(home, project.code, [f]) == 0
    (row,) = [r for r in importfail.read(home, project.customer) if r["copy"] == "yes"]
    return row["file"]


def test_the_dry_run_counts_the_names_wiped_in_headings(home, project, lists, tmp_path, monkeypatch, capsys):
    brand = fx.HEADING_BLOCKED.split()[0]
    text = ("# %s\n\n## %s-Migration\n\n## Netzwerk\n" % (brand, brand.upper())) + BODY
    fid = _import_well(home, project, tmp_path / "a", text)
    dryfailed.run(home, project.code, files=[fid], say=lambda line: None)
    report = dryfailed.newest(home, project.customer).read_text(encoding="utf-8")
    assert "| headings |" in report
    (row,) = dryfailed.parse(report)[1]
    assert row["would"] == "ok" and row["headings"] == "2"
    lines = dryfailed.report_lines(home, project.code)
    assert lines[1].endswith("final check -; heading 2")
    fx.assert_no_fixture_name(report + "\n".join(lines), "the dry report")
    assert brand.casefold() not in (report + "\n".join(lines)).casefold()
    # a miss of the wipe is withheld in the dry run, with the class heading, never silent
    _miss(home, monkeypatch, brand)
    time.sleep(1.1)                                # the report is named by the second
    dryfailed.run(home, project.code, files=[fid], say=lambda line: None)
    (row,) = dryfailed.parse(dryfailed.newest(home, project.customer).read_text(encoding="utf-8"))[1]
    assert row["would"] == "withheld" and row["check"] == "heading 2"


def test_a_dry_report_of_before_reads_without_its_headings_column():
    row = ("| F-ABCD | tcp-q7m4 | 2026-12-09-120000 | markdown | imported | ok | person 2 | person 2 | - |")
    (got,) = dryfailed.parse(row)[1]
    assert got["check"] == "-" and got["headings"] == "-" and got["replaced"] == "person 2"
