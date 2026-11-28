"""UX review 2026-11-28, item 3 (the part that changes no decision): a redo behind a running import waits in line.

On 2026-11-27 a redo was refused twice while the import of another project held the vault and he typed it again.
A redo now prints one line "waits for the import of tcp-xxxx" and goes on when the way is free. Who may run a redo
is not changed here. Invented codes only.
"""
from __future__ import annotations

import fcntl
import os
from pathlib import Path

from awb import importauto, importcmd
from tests.test_import import _copies, _files, owner_terminal, project  # noqa: F401  (fixtures)

OTHER = "tcp-x7k2"


def hold_import_lock(home, code):
    folder = Path(home.vault) / "locks"
    folder.mkdir(parents=True, exist_ok=True)
    fd = os.open(folder / ("import-%s.lock" % code), os.O_WRONLY | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def test_running_names_the_projects_whose_import_lock_is_held(home):
    assert importauto.running(home) == []
    fd = hold_import_lock(home, OTHER)
    try:
        assert importauto.running(home) == [OTHER]
    finally:
        os.close(fd)
    assert importauto.running(home) == []


def test_a_redo_waits_for_the_import_of_another_project_and_says_so_once(home):
    fd = [hold_import_lock(home, OTHER)]
    said, naps = [], []

    def sleep(seconds):
        naps.append(seconds)
        if len(naps) == 3 and fd:
            os.close(fd.pop())                       # the other import ends

    assert importcmd.wait_in_line(home, "tcp-q7m4", sleep=sleep, say=said.append) is True
    assert said == ["tcp-q7m4: waits for the import of %s" % OTHER]
    assert naps == [importcmd.REDO_POLL] * 3


def test_a_redo_waits_while_an_intake_holds_the_vault(home):
    fd = [os.open(home.vault, os.O_RDONLY | os.O_DIRECTORY)]
    fcntl.flock(fd[0], fcntl.LOCK_EX)
    said = []

    def sleep(seconds):
        os.close(fd.pop())

    assert importcmd.wait_in_line(home, "tcp-q7m4", sleep=sleep, say=said.append) is True
    assert said == ["tcp-q7m4: waits for the import of another project"]


def test_a_free_way_says_nothing_and_a_wait_that_runs_out_gives_up(home):
    said = []
    assert importcmd.wait_in_line(home, "tcp-q7m4", sleep=lambda s: None, say=said.append) is True
    assert said == []
    fd = hold_import_lock(home, OTHER)
    ticks = iter(range(0, 10_000, 600))
    try:
        assert importcmd.wait_in_line(home, "tcp-q7m4", wait=1800, sleep=lambda s: None, clock=lambda: next(ticks),
                                      say=said.append) is False
    finally:
        os.close(fd)
    assert len(said) == 1


def test_a_redo_through_the_command_waits_and_then_replaces_the_copies(home, project, monkeypatch, capsys):  # noqa: F811
    _files(home.inbox, 2)
    assert importcmd.run(home, project.code, []) == 0
    before = _copies(home)
    fd = [hold_import_lock(home, OTHER)]
    monkeypatch.setattr(importcmd.time, "sleep", lambda s: fd and os.close(fd.pop()))
    capsys.readouterr()
    assert importcmd.run(home, project.code, [], redo=True) == 0
    out = capsys.readouterr().out
    assert "%s: waits for the import of %s" % (project.code, OTHER) in out
    assert out.index("waits for the import") < out.index("files taken: 2")
    assert sorted(_copies(home)) == sorted(before)


def test_an_import_that_is_no_redo_does_not_wait(home, project, monkeypatch, capsys):  # noqa: F811
    _files(home.inbox, 1)
    fd = hold_import_lock(home, OTHER)
    monkeypatch.setattr(importcmd, "wait_in_line", lambda *a, **k: (_ for _ in ()).throw(AssertionError("waited")))
    try:
        assert importcmd.run(home, project.code, []) == 0
    finally:
        os.close(fd)
