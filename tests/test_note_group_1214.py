"""A note from development written as the owner carries the group of the project folder (2026-12-14: three notes of one
project carried the owner's own group and its sessions could not read them)."""
import os
from pathlib import Path

import pytest

from awb import devnote


def test_a_note_takes_the_group_of_the_folder_or_is_refused(tmp_path, monkeypatch):
    note = tmp_path / "note.md"
    calls = []
    with open(note, "w") as fh:
        devnote._project_group(fh.fileno(), tmp_path)           # the same group: nothing to do
        other = Path("/")                                       # a folder of another group (root)
        assert os.stat(other).st_gid != os.fstat(fh.fileno()).st_gid
        monkeypatch.setattr(devnote.os, "fchown", lambda fd, uid, gid: calls.append((uid, gid)))
        devnote._project_group(fh.fileno(), other)
        assert calls == [(-1, os.stat(other).st_gid)]

        def refuse(*a):
            raise PermissionError
        monkeypatch.setattr(devnote.os, "fchown", refuse)
        with pytest.raises(devnote.NoteError, match="as the work user"):
            devnote._project_group(fh.fileno(), other)
