"""UX review 2026-12-18, finding 2: the guard reads a variable set once to a literal path at the top level of a
command (S=notes; cat $S/a.md) and checks the path it reaches; every form it cannot be sure of stays unreadable.
Invented paths only."""
from __future__ import annotations

from pathlib import Path

import pytest

from awb import toolguard


def _checks(command: str, tmp_path: Path) -> list:
    cwd = tmp_path / "tcp-aaaa"
    cwd.mkdir(exist_ok=True)
    try:
        return toolguard._tool_paths("Bash", {"command": command}, cwd, tmp_path)
    except toolguard._Refused as exc:
        return [str(exc)]


@pytest.mark.parametrize("command", [
    "S=notes; cat $S/a.md",
    "S=notes && grep -c word ${S}/b.md",
    "D=deliverables; ls $D; wc -l $D/x.md",
])
def test_a_literal_variable_is_read_as_its_path(command, tmp_path):
    checks = _checks(command, tmp_path)
    assert toolguard.UNREADABLE not in checks, checks
    assert any(isinstance(c, Path) and c.is_relative_to(tmp_path / "tcp-aaaa") and c != tmp_path / "tcp-aaaa"
               for c in checks), checks


def test_the_path_a_variable_reaches_is_checked_like_a_written_path(tmp_path):
    checks = _checks("S=%s/tcp-bbbb; cat $S/notes.md" % tmp_path, tmp_path)
    assert tmp_path / "tcp-bbbb" / "notes.md" in checks, checks


@pytest.mark.parametrize("command", [
    "cat $S/a; S=notes",
    "(S=notes); cat $S/a",
    "false || S=notes; cat $S/a",
    "S=notes cat $S/a",
    "S=notes; S=other; cat $S/a",
    "S=notes; source x.sh; cat $S/a",
    "S=notes; . ./x.sh; cat $S/a",
    "S=notes; read S; cat $S/a",
    "S=$(pwd); cat $S/a",
    "if true; then S=notes; fi; cat $S/a",
    "S=notes; cat ${S:-other}/a",
    "HOME=notes; cat $HOME/a",
])
def test_a_variable_the_guard_cannot_be_sure_of_stays_unreadable(command, tmp_path):
    assert toolguard.UNREADABLE in _checks(command, tmp_path), command
