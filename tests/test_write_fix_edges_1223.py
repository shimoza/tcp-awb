"""Four faults of `awb write check FILE --fix` (bug hunt of 2026-12-23), each seen in a run:

- a comma after inline code or a link went together with the blank behind it, so "and" stood glued to the literal:
  the rule read the masked text, where the literal is blanks;
- a file that is read-only for the user was rewritten, since a replace needs the folder alone;
- a dash followed by a comma before "and" needed two runs;
- a pair of dashes around words that start with "and" lost its first dash and kept a comma that closes nothing."""
from __future__ import annotations

import os
import stat

import pytest

from awb import writing
from tests import procbox
from tests.conftest import skip_as_root

DASH = "\u2014"


@pytest.mark.parametrize("before, after", [
    ("Run `awb status`, and then the board.\n", "Run `awb status` and then the board.\n"),
    ("See [the page](https://example.com/b), and the rest.\n", "See [the page](https://example.com/b) and the rest.\n"),
    ("Take `one` , or `two`.\n", "Take `one` or `two`.\n"),
    ("Fast, cheap, and simple.\n", "Fast, cheap and simple.\n"),
])
def test_the_comma_after_a_literal_goes_and_its_blank_stays(before, after):
    assert writing.fix_text(before)[0] == after


def test_one_run_reaches_the_fixed_point(tmp_path):
    text = "It is fast %s, and cheap.\n" % DASH
    once, fixes = writing.fix_text(text)
    assert once == "It is fast and cheap.\n" and writing.fix_text(once)[0] == once
    assert sorted(f.cls for f in fixes if f.done) == ["comma-and-or", "em-dash"]


def test_a_pair_of_dashes_before_and_stays_whole_for_the_writer():
    text = "He did not %s and will not %s pay.\n" % (DASH, DASH)
    fixed, fixes = writing.fix_text(text)
    assert fixed == text and [f.done for f in fixes] == [False, False]
    # a pair that sets a plain clause apart is two commas, as before
    assert writing.fix_text("The cluster %s three nodes %s runs.\n" % (DASH, DASH))[0] == \
        "The cluster, three nodes, runs.\n"


def test_a_read_only_file_is_refused_by_name_of_the_cause_and_not_rewritten(tmp_path):
    skip_as_root("root may write a read-only file")
    f = tmp_path / "ro.md"
    f.write_text("Fast, cheap, and simple.\n", encoding="utf-8")
    f.chmod(0o444)
    res = procbox.awb(tmp_path, "write", "check", str(f), "--fix", cwd=tmp_path)
    assert res.returncode == 2 and "--fix writes no file that is read-only for this user" in res.stderr
    assert f.read_text(encoding="utf-8") == "Fast, cheap, and simple.\n"
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o444


def test_a_read_only_folder_names_the_fix_as_the_cause(tmp_path):
    skip_as_root("root may write into a read-only folder")
    folder = tmp_path / "ro"
    folder.mkdir()
    f = folder / "a.md"
    f.write_text("Fast, cheap, and simple.\n", encoding="utf-8")
    folder.chmod(0o555)
    try:
        res = procbox.awb(tmp_path, "write", "check", str(f), "--fix", cwd=tmp_path)
    finally:
        folder.chmod(0o755)
    assert res.returncode == 2 and "its folder is read-only for this user" in res.stderr
    assert "PermissionError" not in res.stderr and f.read_text(encoding="utf-8") == "Fast, cheap, and simple.\n"
