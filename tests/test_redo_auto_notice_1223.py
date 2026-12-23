"""The word to the project after an automatic redo (bug hunt of 2026-12-23, D3). In the owner's import unit of the
sealed host the project folders are read-only and the unit gains no privilege: the note of development could be
written neither by the owner (the write fails with a read-only file system, no PermissionError) nor through the work
user, and the project was told nothing but "replaced". The redo now leaves a notice of codes alone in the shared
side, which the unit can write, and each session of the project reads its line once."""
from __future__ import annotations

import errno

from awb import devnote, redoauto, rulesync
from tests.test_import import owner_terminal, project  # noqa: F401  (fixtures)
from tests.test_import_dry_failed import _import_failed, broken  # noqa: F401  (fixtures)
from tests.test_redo_auto import RELEASE, _ask, _notes


def _read_only(*a, **k):
    raise OSError(errno.EROFS, "Read-only file system")


def test_a_redo_in_the_sealed_unit_tells_the_sessions_by_a_notice(home, project, broken, tmp_path,  # noqa: F811
                                                                  monkeypatch):
    rows = _import_failed(home, project, tmp_path / "a", 1)
    broken()
    handle = _ask(home, project, "The copy %s has no text." % rows[0]["file"])
    monkeypatch.setattr(devnote, "write", _read_only)
    lines: list[str] = []
    assert redoauto.run(home, log=lines.append) == 1
    assert not any("not written" in line for line in lines)
    assert any("the sessions are told by a notice" in line for line in lines)
    assert not any("rebuilt" in note for note in _notes(project))
    line = devnote.REDO_LINE % (rows[0]["file"], RELEASE[:7], handle, rows[0]["stamp"])
    assert devnote.notices(home, "session-one", project.path).count(line) == 1
    assert devnote.notices(home, "session-one", project.path) == [], "told twice"
    assert devnote.notices(home, "session-two", project.path).count(line) == 1


def test_the_notice_carries_codes_alone_and_another_project_reads_nothing(home, project, tmp_path):  # noqa: F811
    import pytest

    for bad in (dict(file="F-ABCD; rm"), dict(release="main"), dict(ask="An Ask"), dict(stamp="2026-12-23")):
        args = dict(file="F-ABCD", release="c" * 7, ask="2026-12-23-%s-1" % project.code, stamp="2026-12-23-101500")
        args.update(bad)
        with pytest.raises(devnote.NoteError):
            devnote.post_redo(home, project.code, **args)
    assert not list(rulesync.notices_dir(home).glob("redo-*")) if rulesync.notices_dir(home).exists() else True
    devnote.post_redo(home, project.code, "F-ABCD", "c" * 7, "2026-12-23-%s-1" % project.code, "2026-12-23-101500")
    other = tmp_path / "tcp-zz99"
    other.mkdir()
    assert devnote.notices(home, "session-three", other) == []
