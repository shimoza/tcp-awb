"""`awb start` without --from failed after the spawn whenever the bucket folder could be read (bug hunt of
2026-12-23). The fetch of the folder in/ answers with a record (files, keys, etags, paths ...) since it carries the
folders; the import step of `awb start` still took the answer for the list of files. An empty folder was never seen
as empty, the eleven keys of the record went on as "11 file(s) from the command line" and the command ended with
"file 1 of 11 is not a readable regular file", exit 2. The older tests give a list, the shape of before."""
from __future__ import annotations

from awb import importcmd, projects, start
from tests import fixtures as fx
from tests.test_start import GOAL, _lines, _reader


def _record(files=(), paths=None) -> dict:
    """What bucket.fetch returns (awb/bucket.py)."""
    files = list(files)
    return {"new": len(files), "known": 0, "outside": 0, "intake": None, "files": files,
            "keys": ["2026-12/tcp-q7m4/in/%s" % f.name for f in files], "etags": ["e%d" % n for n, _ in enumerate(files)],
            "retry": [], "get_errors": 0, "folders": {}, "paths": dict(paths or {})}


def test_an_empty_folder_in_is_said_as_empty_and_the_start_ends_well(home, capsys, monkeypatch):
    monkeypatch.setattr(importcmd, "_from_bucket", lambda p, code: _record())
    assert start.start(home, "query", GOAL, None, read=_reader(["\n"]), tty=True) == 0
    out = _lines(capsys)
    (pr,) = projects.load(home)
    assert "%s: nothing in the bucket folder in/ yet; awb import %s takes what you drop there" % (pr.code, pr.code) in out
    assert "from the command line" not in out and "not a readable regular file" not in out


def test_the_files_of_the_record_are_imported(home, capsys, monkeypatch, tmp_path):
    f = tmp_path / "task.txt"
    f.write_text("Migrate the database cluster of %s.\n" % fx.CUSTOMER_FORMS[0], encoding="utf-8")
    monkeypatch.setattr(importcmd, "_from_bucket", lambda p, code: _record([f]))
    assert start.start(home, "project", GOAL, "new", read=_reader([fx.CUSTOMER_FORMS[0] + "\n", "\n"]),
                       tty=True) == 0
    out = _lines(capsys)
    assert "files taken: 1" in out and "copies written: 1" in out
    fx.assert_no_fixture_name(out, "the output of awb start")
