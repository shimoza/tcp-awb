"""awb/pathcheck.py: a folder this user cannot search is an error on Python 3.12 and 3.14 alike, never "not there"
(Q-0034: from 3.14 on Path.is_dir(), is_file() and exists() answer False for it)."""
from __future__ import annotations

import os

import pytest

from awb import config, pathcheck

needs_permissions = pytest.mark.skipif(os.geteuid() == 0, reason="root searches a folder of mode 000")


def test_there_and_not_there_answer_as_pathlib(tmp_path):
    (tmp_path / "f").write_text("x")
    (tmp_path / "loop").symlink_to(tmp_path / "loop")
    assert pathcheck.is_file(tmp_path / "f") and not pathcheck.is_dir(tmp_path / "f") and pathcheck.exists(tmp_path)
    assert pathcheck.is_dir(tmp_path) and not pathcheck.is_file(tmp_path)
    for gone in (tmp_path / "none", tmp_path / "f" / "below", tmp_path / "loop", "a\0b"):
        assert not pathcheck.exists(gone) and not pathcheck.is_dir(gone) and not pathcheck.is_file(gone)


@needs_permissions
def test_a_folder_that_cannot_be_searched_raises_and_ends_the_scope_walk(tmp_path):
    project = tmp_path / "tcp-q7m4"
    locked = project / "locked"
    (locked / "inner").mkdir(parents=True)
    (project / "SCOPE.md").write_text("scope\n")
    locked.chmod(0)
    try:
        for check in (pathcheck.exists, pathcheck.is_dir, pathcheck.is_file):
            with pytest.raises(PermissionError):
                check(locked / "inner")
        # the walk from inside the unreadable folder stops there and never climbs to the project above it
        assert config.scope_root(locked / "inner") is None
        with pytest.raises(PermissionError):
            config.scope_root(locked / "inner", strict=True)
    finally:
        locked.chmod(0o700)
