"""Two tracebacks and one silent fault of a project session (bug hunt of 2026-12-23), as processes.

1. `awb paste` of bytes that are no UTF-8 under the C locale (the host runs C.UTF-8): the text stream takes the wrong
   byte in as a surrogate, the line "standard input is not UTF-8 text" was never said and the command ended in a
   traceback of UnicodeEncodeError.
2. `awb calc` with a calc/calc.tsv whose first line is no header added its line all the same and printed
   "evidence for the review: calc:K-1", an id `awb calc list` then refused to read. With a byte that is no UTF-8
   both commands ended in a traceback."""
from __future__ import annotations

import subprocess
import sys

import pytest

from tests import procbox
from tests.conftest import not_as_build_user

CODE = "tcp-q7m4"


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "home" / CODE
    folder.mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n- customer: none\n" % (CODE, CODE), encoding="utf-8")
    return folder


@not_as_build_user
@pytest.mark.parametrize("locale", ["C", "C.UTF-8"])
def test_a_paste_of_bytes_that_are_no_utf8_is_one_line(tmp_path, project, locale):
    res = subprocess.run([sys.executable, "-m", "awb", "paste"], input=b"a note \xff bad\n", capture_output=True,
                         timeout=110, cwd=str(project), env=procbox.env(tmp_path, LANG=locale, LC_ALL=locale))
    err = res.stderr.decode("utf-8", "replace")
    assert res.returncode == 2 and "Traceback" not in err
    assert err.strip() == "awb paste: standard input is not UTF-8 text"


@not_as_build_user
def test_a_calc_record_without_its_header_takes_no_line(tmp_path, project):
    (project / "calc").mkdir()
    record = project / "calc" / "calc.tsv"
    record.write_text("garbage\n", encoding="utf-8")
    res = procbox.awb(tmp_path, "calc", "1+1", cwd=project)
    assert res.returncode != 0 and "calc:K-" not in res.stdout
    assert "the calculation record has no valid header (calc/calc.tsv of the project)" in res.stderr
    assert "nothing was recorded" in res.stderr and record.read_text(encoding="utf-8") == "garbage\n"
    res = procbox.awb(tmp_path, "calc", "list", cwd=project)
    assert res.returncode != 0 and "git checkout calc/calc.tsv" in res.stderr


@not_as_build_user
@pytest.mark.parametrize("argv", [("calc", "list"), ("calc", "1+1")], ids=lambda a: " ".join(a))
def test_a_calc_record_that_is_no_utf8_is_one_line(tmp_path, project, argv):
    (project / "calc").mkdir()
    (project / "calc" / "calc.tsv").write_bytes(b"id\ttime\xff\n")
    res = procbox.awb(tmp_path, *argv, cwd=project)
    assert res.returncode != 0 and "Traceback" not in res.stderr
    assert "the calculation record is no UTF-8 text (calc/calc.tsv of the project)" in res.stderr


@not_as_build_user
def test_a_sound_record_still_takes_its_lines(tmp_path, project):
    assert "calc:K-1" in procbox.awb(tmp_path, "calc", "1+1", cwd=project).stdout
    assert "calc:K-2" in procbox.awb(tmp_path, "calc", "2*3", cwd=project).stdout
    assert procbox.awb(tmp_path, "calc", "list", cwd=project).stdout.count("K-") == 2
