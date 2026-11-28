"""C-48 and C-49 of the review of 2026-11-28: files a command writes, checked where the older tests looked away.

- tests/test_images_release_group.py and tests/test_images_release_input_group.py skip for a user with one group;
  here the group given to a new input/ is seen without a second group.
- tests/test_ui5o_docx_h4.py `test_ui5o_pdf_and_docx_are_group_readable_in_a_project_and_private_in_scratch` checks
  only the PDF in the scratch folder; here the DOCX.
- tools/gen_docs.py put invented numbers only for test-NNNNN, so a help in the new form tcp-NNNNN would have put a
  real lab tenant number into COMMANDS.md (C-48).
Invented content only.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

from awb import docx, images, pdf
from tests.test_hooks import project  # noqa: F401 (fixture)
from tests.test_ui5o_docx_h4 import PAGE
from tests.test_generated_docs import GEN as gen_docs


def test_a_new_input_folder_gets_the_group_of_the_project_folder_with_one_group_too(tmp_path, monkeypatch):
    """Planted: `_open_folder(fds[-1], "input")` without the gid (C-43) leaves input/ to the owner's group."""
    project = tmp_path / "tcp-q7m4"
    project.mkdir()
    gid = project.stat().st_gid
    given = []
    real = images._share

    def share(fd, g):
        given.append((os.readlink("/proc/self/fd/%d" % fd), g))
        return real(fd, g)

    monkeypatch.setattr(images, "_share", share)
    images._land_in_project(project, "F-AB12", [(1, "img-001.png", b"\x89PNG-invented")])
    assert (str(project / "input"), gid) in given
    assert (str(project / "input" / "F-AB12-img"), gid) in given
    assert stat.S_IMODE((project / "input").stat().st_mode) & 0o057 == 0o050


def test_a_docx_in_the_scratch_folder_is_private(project, tmp_path, monkeypatch):
    """Planted: a DOCX writer that sets 0664 everywhere (the PDF one is checked by the older test)."""
    scratch = tmp_path / "scratch-%d"
    monkeypatch.setattr(pdf, "SCRATCH", str(scratch))
    inner = Path(str(scratch) % os.getuid()) / "guide.html"
    inner.parent.mkdir()
    inner.write_text(PAGE, encoding="utf-8")
    monkeypatch.chdir(inner.parent)
    assert stat.S_IMODE(docx.convert(inner)[0].stat().st_mode) == 0o600


def test_the_reference_gets_invented_numbers_for_both_tenant_forms():
    """Planted: a swap that knows only test-NNNNN prints tcp-10491 as it stands."""
    text = gen_docs._invented_tenants("tcp-10491 or test-10491, test-10503 and tcp-10503; tcp-q7m4 and tcp-1049")
    assert text == "tcp-10001 or test-10001, test-10002 and tcp-10002; tcp-q7m4 and tcp-1049"
