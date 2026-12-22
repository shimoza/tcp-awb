"""`awb write check FILE --fix` (UX review 2026-12-21, fix 5): the mechanical classes are repaired in the file by
rule, a comma before "and" or "or" and a dash between two words. A number, an identifier, a negation, a quote and a
code block are never changed, and `writing.keep` proves it. Every planted text is invented."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from awb import cli, writing

DASH = "\u2014"


def kept(before: str, after: str) -> bool:
    return all(k.same for k in writing.keep(before, after))


def classes(text: str) -> list[str]:
    return sorted(t.cls for t in writing.check_text(text)[0] if t.blocking)


def test_the_comma_before_and_or_goes_and_the_file_checks_clean(tmp_path, capsys):
    f = tmp_path / "note.md"
    f.write_text("The cluster in eu-de has 3 nodes, 2 disks, and 1 load balancer for the first test of the week.\n\n"
                 "It does not use ECS, or CCE for this part of the plan and that is fine for now.\n", encoding="utf-8")
    assert cli.main(["write", "check", str(f)]) == 1
    capsys.readouterr()
    assert cli.main(["write", "check", str(f), "--fix"]) == 0
    out = capsys.readouterr().out
    assert f.read_text(encoding="utf-8") == (
        "The cluster in eu-de has 3 nodes, 2 disks and 1 load balancer for the first test of the week.\n\n"
        "It does not use ECS or CCE for this part of the plan and that is fine for now.\n")
    assert "fix: 2 commas before and/or dropped, lines 1, 3" in out
    assert "fix: every number, identifier, negation and code block is kept" in out
    assert "result: 0 blocking" in out
    for word in ("cluster", "ECS", "eu-de", "note"):               # classes, counts and lines, never a value
        assert word not in out.split("metrics:")[0]


@pytest.mark.parametrize("line", [
    'He wrote "fast, cheap, and simple" in the mail.',
    "He wrote \u201cfast, cheap, and simple\u201d in the mail.",
    "He wrote \u00abfast, cheap, and simple\u00bb in the mail.",
    "He wrote 'fast, cheap, and simple' in the mail.",
    "He wrote 'it doesn't scale, and it's slow' in the mail.",
    "> The quota is fine, and the flavor is there.",
    "Run `openstack server list, and wait` first.",
    "See https://example.org/a,and/b for the list.",
    "```\nfirst, and second\n```",
    '"The quote starts here\nand goes on, and on" he said.',
])
def test_a_quote_and_a_literal_are_never_touched(line):
    fixed, fixes = writing.fix_text(line)
    assert fixed == line
    assert not any(f.done for f in fixes)


def test_a_dash_between_two_words_becomes_a_comma():
    text = ("The service is managed %s the customer runs no control plane.\n"
            "It scales by itself %s and it needs no agent.\n"
            "The flavor%sa small one%sis enough.\n" % (DASH, DASH, DASH, DASH))
    fixed, fixes = writing.fix_text(text)
    assert fixed == ("The service is managed, the customer runs no control plane.\n"
                     "It scales by itself and it needs no agent.\n"
                     "The flavor, a small one, is enough.\n")
    assert [(f.cls, f.line, f.done) for f in fixes] == [("em-dash", 1, True), ("em-dash", 2, True),
                                                        ("em-dash", 3, True), ("em-dash", 3, True)]
    assert kept(text, fixed) and "em-dash" not in classes(fixed) and "comma-and-or" not in classes(fixed)


@pytest.mark.parametrize("line", [
    "The range is 10 \u2013 20 nodes.",                   # a number next to the dash
    "It ends in 2028 %s the last year." % DASH,
    "The limit %s 500 requests." % DASH,
    "# Backup %s the plan" % DASH,                        # a heading
    "| ECS | %s | text %s more |" % (DASH, DASH),         # a table row
    "- %s an item" % DASH,                                # the edge of a line
    "The end %s" % DASH,
    'He said "wait %s not yet" again.' % DASH,            # a quote
])
def test_a_dash_next_to_a_number_in_a_heading_a_table_or_a_quote_stays(line):
    fixed, fixes = writing.fix_text(line)
    assert fixed == line
    assert fixes and not any(f.done for f in fixes)


def test_an_edit_that_would_add_another_tell_is_not_made():
    # a comma in place of this dash makes the banned phrase "it is not X, it is Y": the dash stays for the writer
    text = "It is not a bug %s it is a feature here.\nThe disk is fast, and cheap.\n" % DASH
    assert "banned-phrase" not in classes(text)
    fixed, fixes = writing.fix_text(text)
    assert fixed == "It is not a bug %s it is a feature here.\nThe disk is fast and cheap.\n" % DASH
    assert [(f.cls, f.line, f.done) for f in fixes] == [("em-dash", 1, False), ("comma-and-or", 2, True)]
    assert "banned-phrase" not in classes(fixed)
    lines = writing.fix_lines(fixes)
    assert lines[0] == "fix: 1 comma before and/or dropped, line 2"
    assert lines[1].startswith("fix: 1 left for you") and lines[1].endswith("line 1")


def test_an_edit_that_would_change_a_fact_is_not_made(monkeypatch):
    # the proof decides, not the rule: with a keep that sees a change in line 2, only the edit of line 1 is made
    text = "The disk is fast, and cheap.\nThe node is small, or large.\n"
    real = writing.keep

    def keep(before, after, across=False):
        out = real(before, after, across)
        if "small or" in after:
            out[0].lines_after.append(2)
        return out

    monkeypatch.setattr(writing, "keep", keep)
    fixed, fixes = writing.fix_text(text)
    assert fixed == "The disk is fast and cheap.\nThe node is small, or large.\n"
    assert [(f.line, f.done) for f in fixes] == [(1, True), (2, False)]


def test_every_fact_of_a_text_full_of_numbers_is_kept():
    text = ("Version 1.38, 1.37, and 1.36 run on eu-de, and eu-nl costs 1,000.50 EUR, or 2,5 EUR per hour.\n"
            "It runs on CCE %s ECS is not used ,and never both.\n" % DASH)
    fixed, fixes = writing.fix_text(text)
    assert fixed == ("Version 1.38, 1.37 and 1.36 run on eu-de and eu-nl costs 1,000.50 EUR or 2,5 EUR per hour.\n"
                     "It runs on CCE, ECS is not used and never both.\n")
    assert kept(text, fixed)
    assert writing.facts_of(text)["number"] == writing.facts_of(fixed)["number"]
    assert writing.facts_of(text)["identifier"] == writing.facts_of(fixed)["identifier"]


def test_line_breaks_the_mode_and_an_unchanged_file_stay(tmp_path, capsys):
    f = tmp_path / "mail.md"
    f.write_bytes(b"The disk is fast,\r\nand cheap, or free.\r\n\r\nNo more.\n")
    os.chmod(f, 0o600)
    assert cli.main(["write", "check", str(f), "--fix", "--mode", "chat"]) in (0, 1)
    assert f.read_bytes() == b"The disk is fast\r\nand cheap or free.\r\n\r\nNo more.\n"
    assert f.stat().st_mode & 0o777 == 0o600
    before = f.stat().st_ino
    capsys.readouterr()
    cli.main(["write", "check", str(f), "--fix", "--mode", "chat"])
    assert "fix: nothing to repair by rule" in capsys.readouterr().out
    assert f.stat().st_ino == before                              # not written again


def test_a_link_and_a_file_that_is_no_text_are_refused(tmp_path, capsys):
    real = tmp_path / "real.md"
    real.write_text("The disk is fast, and cheap.\n", encoding="utf-8")
    link = tmp_path / "link.md"
    link.symlink_to(real)
    assert cli.main(["write", "check", str(link), "--fix"]) == 2
    assert "--fix does not write through a link" in capsys.readouterr().err
    assert real.read_text(encoding="utf-8") == "The disk is fast, and cheap.\n"
    binary = tmp_path / "offer.docx"
    binary.write_bytes(b"PK\x03\x04 fast, and cheap")
    assert cli.main(["write", "check", str(binary), "--fix"]) == 2
    assert "--fix repairs a UTF-8 text file" in capsys.readouterr().err
    assert binary.read_bytes() == b"PK\x03\x04 fast, and cheap"


def test_without_the_flag_nothing_is_written(tmp_path, capsys):
    f = tmp_path / "note.md"
    f.write_text("The disk is fast, and cheap.\n", encoding="utf-8")
    assert cli.main(["write", "check", str(f)]) == 1
    assert f.read_text(encoding="utf-8") == "The disk is fast, and cheap.\n"
    out = capsys.readouterr().out
    assert ("fix: 1 of the blocking tells is mechanical (a comma before and/or, a dash between two words): run the "
            "same command with --fix\nresult: 1 blocking") in out
    # nothing to say when the flag would repair nothing: a quote stays with the writer
    f.write_text('He wrote "fast, and cheap" in the mail.\n', encoding="utf-8")
    assert cli.main(["write", "check", str(f)]) == 1
    assert "fix:" not in capsys.readouterr().out
    assert writing.FIXABLE == ("comma-and-or", "em-dash")
