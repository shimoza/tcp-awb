"""`awb xchg put` named a wrong cause (bug hunt of 2026-12-23). The helper that pins a folder turned every operating
system error of its body into "a file in the exchange folder could not be read or written (its mode or owner)", so
the lines its callers kept for their own case were never said: a put of a path that does not exist and a command
outside a project both read as a fault of file modes. Run as a process, as the session types it."""
from __future__ import annotations

import pytest

from awb.tcp import xchg
from tests import procbox
from tests.conftest import not_as_build_user

CODE = "tcp-q7m4"


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "home" / CODE
    (folder / "deliverables").mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n- customer: none\n" % (CODE, CODE), encoding="utf-8")
    (folder / "deliverables" / "answer.md").write_text("# Answer\n\nThree nodes.\n", encoding="utf-8")
    return folder


@not_as_build_user
def test_a_put_of_a_file_that_is_not_there_says_so(tmp_path, project):
    res = procbox.awb(tmp_path, "xchg", "put", "deliverables/none.md", cwd=project)
    assert res.returncode == 1
    assert res.stderr.strip() == ("awb xchg: the file to put is not there: check the path (it is read from the "
                                  "folder the command runs in)")
    res = procbox.awb(tmp_path, "xchg", "put", "no-such-folder/none.md", cwd=project)
    assert res.returncode == 1 and "the file to put is not there" in res.stderr
    assert "mode or owner" not in res.stderr


@not_as_build_user
def test_a_put_outside_a_project_says_where_to_run_it(tmp_path, project):
    (project / "SCOPE.md").unlink()
    res = procbox.awb(tmp_path, "xchg", "put", "deliverables/answer.md", cwd=project)
    assert res.returncode == 1 and "not inside a project (no SCOPE.md that can be read)" in res.stderr
    assert "exchange folder" not in res.stderr


@not_as_build_user
def test_a_file_that_is_there_goes_on_to_the_key_service(tmp_path, project):
    """The control: the same command with a file that exists passes the reads and stops at the key service the box
    does not have."""
    res = procbox.awb(tmp_path, "xchg", "put", "deliverables/answer.md", cwd=project)
    assert res.returncode == 2 and res.stderr.strip() == "awb xchg: the key service is not running"


def test_the_helper_names_a_missing_file_and_a_closed_one_apart(tmp_path):
    with pytest.raises(xchg.FolderError) as err:
        with xchg._directory(tmp_path) as fd, xchg._regular(fd, "none.md"):
            pass
    assert err.value.missing and "is not there" in str(err.value)
    with pytest.raises(xchg.FolderError) as err:
        with xchg._directory(tmp_path / "no" / "folder"):
            pass
    assert err.value.missing
    with pytest.raises(xchg.FolderError) as err:
        with xchg._directory(tmp_path):
            raise IsADirectoryError()
    assert not err.value.missing and "IsADirectoryError" in str(err.value)
