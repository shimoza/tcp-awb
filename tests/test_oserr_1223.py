"""An operating system error names its cause and the next step (bug hunt of 2026-12-23). Every command printed the
class alone, `awb write: FileNotFoundError (operating system error)`: which file, of which place and what to do was
not said, on the laptop without a vault as for a mistyped path. The line keeps its first words and adds the cause;
it repeats no argument and no file name below a place."""
from __future__ import annotations

import errno
import os

import pytest

from awb import config, oserr
from tests import procbox
from tests.conftest import not_as_build_user


def _err(number: int, name=None) -> OSError:
    return OSError(number, os.strerror(number), name)


def test_a_path_of_the_command_line_is_named_by_its_position_and_never_repeated(tmp_path):
    f = tmp_path / "Offer of somebody.md"
    line = oserr.line(_err(errno.ENOENT, str(f)), ["write", "check", str(f)])
    assert line == ("FileNotFoundError (operating system error): the path given as word 3 of the command is not "
                    "there: check the path")
    assert "somebody" not in line
    # a relative word that names the same file is the same path
    os.chdir(tmp_path)
    assert "word 2" in oserr.line(_err(errno.EISDIR, str(tmp_path / "sub")), ["--mode", "sub"])


def test_a_file_of_a_place_is_named_by_the_place_and_never_by_its_own_name(home):
    inside = home.vault / "originals" / "tcp-q7m4" / "F-AB2C.docx"
    line = oserr.line(_err(errno.EACCES, str(inside)), [])
    assert line.startswith("PermissionError (operating system error): a file or folder of the vault (%s) is closed "
                           "to this user (" % home.vault)
    assert line.endswith("): run the command as the user the place belongs to") and "F-AB2C" not in line
    assert "a file or folder of the shared side (%s) is not there" % home.shared \
        in oserr.line(_err(errno.ENOENT, str(home.shared / "ledger" / "2026-W52.jsonl")), [])
    assert "of the knowledge base (%s)" % home.kb in oserr.line(_err(errno.EACCES, str(home.kb / "entries")), [])
    project = home.projects_root / "tcp-q7m4" / "input" / "a file with a name.md"
    line = oserr.line(_err(errno.ENOENT, str(project)), [])
    assert line.endswith("a file or folder of the project tcp-q7m4 is not there") and "a name" not in line


def test_a_machine_without_a_vault_says_that(tmp_path, monkeypatch):
    monkeypatch.setenv("AWB_CONF", str(tmp_path / "none.conf"))
    monkeypatch.setenv("AWB_VAULT", str(tmp_path / "no-vault"))
    line = oserr.line(_err(errno.ENOENT, str(tmp_path / "no-vault" / "quarantine" / "x" / "manifest.json")), [])
    assert line == ("FileNotFoundError (operating system error): the vault %s is not there (this machine has no "
                    "vault: run the command on the owner's side of the Workbench host)" % config.paths().vault)


def test_a_file_of_no_known_place_keeps_its_name_out_and_says_the_cause():
    assert oserr.line(_err(errno.ENOENT, "/somewhere/else/a name.txt"), []) == \
        "FileNotFoundError (operating system error): a file or folder the command needs is not there"
    assert oserr.line(_err(errno.ENOSPC, "/somewhere/else/a name.txt"), []).endswith(
        "could not be written: the disk is full: free space, then run the command again")
    # an error number without a line of its own: the words of the system, which hold no path
    line = oserr.line(_err(errno.ESTALE, "/somewhere/else/a name.txt"), [])
    assert line.startswith("OSError (operating system error): ") and "a name" not in line
    # no number at all, and an error that is no OSError
    assert oserr.line(OSError("a text with /a/path"), []) == "OSError (operating system error)"
    assert oserr.cause(ValueError("x"), []) == ""


def test_a_text_the_raiser_chose_is_never_printed():
    """Two texts and no number: the second one is what the raiser wrote, here a path (C-731, awb clean)."""
    assert oserr.line(PermissionError("a word", "/somewhere/a name.txt"), []) == \
        "PermissionError (operating system error)"
    assert "a name" not in oserr.line(OSError(errno.ESTALE, "/somewhere/a name.txt"), [])


@not_as_build_user
@pytest.mark.parametrize("argv, cause", [
    (("write", "check", "none.md"), "the path given as word 3 of the command is not there: check the path"),
    (("write", "check", "."), "the path given as word 3 of the command is a folder where a file is expected"),
    (("write", "keep", "a.md", "none.md"), "the path given as word 4 of the command is not there: check the path"),
])
def test_the_commands_say_it_as_a_process(tmp_path, argv, cause):
    (tmp_path / "a.md").write_text("One line.\n", encoding="utf-8")
    res = procbox.awb(tmp_path, *argv, cwd=tmp_path)
    assert res.returncode == 2
    assert res.stderr.strip() == "awb write: %s (operating system error): %s" % (
        "IsADirectoryError" if "folder" in cause else "FileNotFoundError", cause)
