"""A damaged project register (bug hunt of 2026-12-23): `awb projects list` says "projects.tsv is not valid UTF-8"
in one line, but the commands with a module of their own let the same error out as a traceback, among them the two
the owner reads every day, `awb owner status` and `awb board show`. Run as processes."""
from __future__ import annotations

import pytest

from tests import procbox
from tests.conftest import not_as_build_user


def _damage(tmp_path) -> None:
    shared = tmp_path / "home" / "tcp-shared"
    shared.mkdir(parents=True)
    (shared / "projects.tsv").write_bytes(b"\xff\xfe not a register\n")


@not_as_build_user
@pytest.mark.parametrize("argv", [("owner", "status"), ("owner", "status", "--json"), ("board", "show")],
                         ids=lambda a: " ".join(a))
def test_a_register_that_is_no_text_is_one_line_with_its_place_and_no_traceback(tmp_path, argv):
    _damage(tmp_path)
    res = procbox.awb(tmp_path, *argv)
    assert res.returncode == 2, res.stderr[-400:]
    assert "Traceback" not in res.stderr
    line = res.stderr.strip().splitlines()[-1]
    assert line.startswith("awb: projects.tsv is not valid UTF-8 (the project register ")
    assert line.endswith("tcp-shared/projects.tsv)")


@not_as_build_user
def test_the_built_in_command_says_the_same_cause(tmp_path):
    _damage(tmp_path)
    res = procbox.awb(tmp_path, "projects", "list")
    assert res.returncode == 2 and res.stderr.strip() == "awb: projects.tsv is not valid UTF-8"
