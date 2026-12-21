"""The redo of a copy after an intake fix, by itself (decision U1, the owner's yes of 2026-12-21).

The UX review of 2026-12-21 found the owner as the test loop: an intake fix was live 19 minutes after its ask, but the
copy kept a name for 8.5 hours, because the dry run and the redo ran only in his terminal. Now the owner's timer
awb-import-auto runs the dry run of the files an ask names once a deploy closed the ask, and the redo of exactly that
import stamp only when the dry report shows the file ok, with no class of the final check and no count that went
down (awb/redoauto.py). Every name is an invented fixture name of tests/fixtures.py."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from awb import devask, devnote, importauto, importfail, intake, ownerwait, redoauto, redolog, status_shape
from awb.matcher import Span
from awb.tcp import owner
from awb.tcp.web import owner_actions
from tests import fixtures as fx
from tests.test_import import _no_name, owner_terminal, project  # noqa: F401  (fixtures)
from tests.test_import_dry_failed import _import_failed, _import_well, broken  # noqa: F401  (fixtures)

RELEASE = "c" * 40


def _ask(home, project, text: str, n: int = 1, closed: bool = True, created: datetime | None = None) -> str:
    """An ask of the project as `awb dev ask` writes it, closed by a deploy of RELEASE when `closed`."""
    created = created or datetime.now(timezone.utc)
    data = dict(project=project.code, title="the copy keeps a name", created=created.isoformat(), blocks=True,
                state="open")
    body = ("<!-- %s -->\n# %s\n\nProject: %s\nBlocks: yes\n\n## Text\n\n%s\n\n## Command\n\nnot supplied\n\n"
            "## Error\n\nnot supplied\n") % (json.dumps(data), data["title"], project.code, text)
    folder = home.shared / devask.FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    handle = "%s-%s-%d" % (created.date(), project.code, n)
    (folder / (handle + ".md")).write_text(body, encoding="utf-8")
    if closed:
        lines, ok = devask.released(home, [handle], RELEASE)
        assert ok and lines
    return handle


def _copy(home, project, fid) -> str:
    return (home.outbox / project.customer / (fid + ".md")).read_text(encoding="utf-8")


def _notes(project) -> list[str]:
    from pathlib import Path

    folder = Path(project.path) / devnote.FOLDER
    return [f.read_text(encoding="utf-8") for f in sorted(folder.glob("*.md"))]


def test_a_released_ask_on_a_failed_file_rebuilds_its_copy_once_with_a_line_everywhere(home, project, broken,
                                                                                         tmp_path):
    rows = _import_failed(home, project, tmp_path / "a", 2)
    fid, other = rows[0]["file"], rows[1]["file"]
    broken()                                      # the fix of development is live
    handle = _ask(home, project, "The copy %s has no text after the import." % fid)
    notes_before = len(_notes(project))
    importauto.run(home)                          # no bucket here: the import part fails, the redo still runs
    # exactly the named file got its copy, the other file of the same import stays as it was
    copy = _copy(home, project, fid)
    fx.assert_no_fixture_name(copy, "the rebuilt copy")
    assert not (home.outbox / project.customer / (other + ".md")).exists()
    newest = {r["file"]: r for r in importfail.read(home, project.customer)}
    assert newest[fid]["copy"] == "yes" and newest[other]["copy"] == "no"
    # one line in the timer's log, one row for the console, one note for the owner, one note in the project
    log = (home.vault / importauto.LOG_NAME).read_text(encoding="utf-8")
    want = "%s %s: copy rebuilt by itself after ask %s on release %s" % (project.code, fid, handle, RELEASE[:7])
    assert want in log
    _no_name(log)
    assert any(want in line for line in ownerwait.notes(p=home, view="decisions"))
    (row,) = owner.import_redone(home)
    assert row["file"] == fid and row["result"] == "redone" and row["ask"] == handle and row["release"] == "c" * 7
    status_shape.validate_extras({"import_redone": owner.import_redone(home)})
    notes = _notes(project)
    assert len(notes) == notes_before + 1 and fid in notes[-1] and "rebuilt" in notes[-1]
    # handled once: the next run of the timer leaves the copy alone
    stamp_rows = len(importfail.read(home, project.customer))
    importauto.run(home)
    assert len(importfail.read(home, project.customer)) == stamp_rows
    assert (home.vault / importauto.LOG_NAME).read_text(encoding="utf-8").count(want) == 1


def test_a_count_that_went_down_leaves_the_copy_and_says_why(home, project, tmp_path):
    rows = _import_well(home, project, tmp_path / "a", 1)
    fid = rows[0]["file"]
    before = _copy(home, project, fid)
    log_rows = len(importfail.read(home, project.customer))
    # the release keeps the person's words: the wipe would replace less, which can be a name it misses now
    from awb.intake import keep
    keep.keep_phrases(home, [fx.PLANTED_PERSON, "Herrn " + fx.PLANTED_PERSON] + fx.PLANTED_PERSON.split())
    handle = _ask(home, project, "Wrong replacements in %s." % fid)
    assert redoauto.run(home, log=lambda line: None) == 0
    assert _copy(home, project, fid) == before
    assert len(importfail.read(home, project.customer)) == log_rows
    (row,) = owner.import_redone(home)
    assert row["result"] == "left" and row["why"].startswith("replaced less now (person")
    line = redolog.note_lines(home)[0]
    assert "copy left after ask %s" % handle in line and "--dry-failed --file %s" % fid in line


def test_a_file_the_final_check_still_withholds_is_left(home, project, broken, tmp_path, monkeypatch):
    rows = _import_failed(home, project, tmp_path / "a", 1)
    fid = rows[0]["file"]
    broken()
    monkeypatch.setattr(intake, "_body_hits", lambda engine, text: [Span(0, 1, "person")])
    _ask(home, project, "Fix the reader of %s." % fid)
    assert redoauto.run(home, log=lambda line: None) == 0
    assert not (home.outbox / project.customer / (fid + ".md")).exists()
    (row,) = owner.import_redone(home)
    assert row["result"] == "left" and row["why"] == "dry run says withheld"


def test_only_a_fresh_released_ask_with_a_file_id_is_tried(home, project, broken, tmp_path):
    rows = _import_failed(home, project, tmp_path / "a", 1)
    fid = rows[0]["file"]
    broken()
    _ask(home, project, "The copy %s has no text." % fid, n=1, closed=False)        # still open
    _ask(home, project, "No file id in this ask.", n=2)                              # no copy named
    old = datetime.now(timezone.utc) - timedelta(days=redoauto.WINDOW_DAYS + 2)
    _ask(home, project, "The copy %s has no text." % fid, n=3, created=old)
    path = home.shared / devask.FOLDER / ("%s-%s-3.md" % (old.date(), project.code))
    head, _, rest = path.read_text(encoding="utf-8").partition("\n")
    data = json.loads(head[5:-4])
    data["answered"] = old.isoformat()                                               # closed long ago
    path.write_text("<!-- %s -->\n%s" % (json.dumps(data), rest), encoding="utf-8")
    assert redoauto.released_asks(home) == []
    assert redoauto.run(home, log=lambda line: None) == 0
    assert not (home.outbox / project.customer / (fid + ".md")).exists()


def test_the_redo_is_the_owners_job_and_never_runs_in_a_session(home, project, broken, tmp_path, monkeypatch):
    rows = _import_failed(home, project, tmp_path / "a", 1)
    fid = rows[0]["file"]
    broken()
    _ask(home, project, "The copy %s has no text." % fid)
    monkeypatch.setenv("CLAUDECODE", "1")
    assert redoauto.run(home, log=lambda line: None) == 0
    assert not redolog.state_path(home).exists()
    assert not (home.outbox / project.customer / (fid + ".md")).exists()


def test_the_console_carries_the_rows_in_their_own_checked_field(home, project, broken, tmp_path):
    rows = _import_failed(home, project, tmp_path / "a", 1)
    broken()
    _ask(home, project, "The copy %s has no text." % rows[0]["file"])
    redoauto.run(home, log=lambda line: None)
    redone = owner.import_redone(home)
    assert redone and redone[0]["result"] == "redone"
    for bad in (dict(redone[0], why="a Name"), dict(redone[0], result="maybe"), dict(redone[0], file="a name")):
        try:
            status_shape.validate_extras({"import_redone": [bad]})
        except status_shape.StatusError:
            continue
        raise AssertionError("a row out of its shape passed")
    status = {"written": "2026-12-21T10:00:00Z", "vault": {}, "keys": {}, "deployed": {}, "page": {},
              "import_redone": redone}
    assert owner_actions.answer("/api/owner/state", status, 0.0)[1]["import_redone"] == redone
    page = owner_actions.__file__.rsplit("/", 1)[0] + "/owner.html"
    assert "s.import_redone" in open(page, encoding="utf-8").read()


def test_the_note_goes_through_the_work_user_when_the_owner_cannot_write_the_project(home, project, broken,
                                                                                      tmp_path, monkeypatch):
    rows = _import_failed(home, project, tmp_path / "a", 1)
    broken()
    _ask(home, project, "The copy %s has no text." % rows[0]["file"])

    def refused(*a, **k):
        raise devnote.NoteError("cannot write into %s: run it as the work user (sudo ...)" % project.code)

    calls = []

    class Done:
        returncode = 0

    monkeypatch.setattr(devnote, "write", refused)
    monkeypatch.setattr(redoauto.config, "work_user", lambda: "awb")
    monkeypatch.setattr(redoauto, "RUN", lambda cmd, **k: calls.append((cmd, k.get("input"))) or Done())
    lines: list[str] = []
    assert redoauto.run(home, log=lines.append) == 1
    ((cmd, text),) = calls
    assert cmd[:4] == ["sudo", "-n", "-u", "awb"] and cmd[-5:-3] == ["note", project.code] and cmd[-1] == "-"
    assert rows[0]["file"] in text and not any("not written" in line for line in lines)
