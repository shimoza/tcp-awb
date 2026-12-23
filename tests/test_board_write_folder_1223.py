"""`awb board write` ended in a traceback when its folder could not be made (bug hunt of 2026-12-23): `--out` that
names a file, or the default folder in a tree this user may not write. One line and exit 2 now. As a process."""
from __future__ import annotations

from tests import procbox
from tests.conftest import not_as_build_user


@not_as_build_user
def test_an_out_that_is_a_file_is_one_line(tmp_path):
    taken = tmp_path / "taken"
    taken.write_text("a file\n", encoding="utf-8")
    res = procbox.awb(tmp_path, "board", "write", "--out", str(taken))
    assert res.returncode == 2, res.stderr[-300:]
    assert "Traceback" not in res.stderr
    assert res.stderr.strip().startswith("awb board: the board cannot be written to the folder given with --out: "
                                         "FileExistsError (operating system error)")
    assert "taken" not in res.stderr


@not_as_build_user
def test_a_folder_that_can_be_made_gets_the_board(tmp_path):
    res = procbox.awb(tmp_path, "board", "write", "--out", str(tmp_path / "out"))
    assert res.returncode == 0, res.stderr[-300:]
    assert len(list((tmp_path / "out").glob("board-*.md"))) == 1
