"""A failed import is loud and recoverable (tcp-6edq asks 2026-12-02-5 and -6, awb/importfail.py).

A file whose extraction failed still moves into the vault, and nobody loses sight of it: its row stays in the intake
log of the outbox whatever is imported after it, the import, the timer's log line, the take of the project, the
prompt of its sessions, `awb owner status`, the board and the owner console name it with its file id, and
`awb import CODE --redo STAMP` brings its copy once the cause is fixed. Every name is an invented fixture name."""
from __future__ import annotations

import re
import time
from pathlib import Path

import pytest

from awb import cli, importauto, importcmd, importfail, intake, ownerwait, rulesync, status_shape, statusstep
from awb.extract import Extraction
from awb.tcp import board, owner, xchg
from awb.tcp.web import owner_actions
from tests import fixtures as fx
from tests.test_import import _copies, _files, _lines, _no_name, owner_terminal, project  # noqa: F401  (fixtures)

STAMP = re.compile(r"\d{4}-\d{2}-\d{2}-\d{6}")


@pytest.fixture
def broken(monkeypatch):
    """The cause of the day: every reader fails until `fix()` is called."""
    real = intake._extract.extract
    state = {"broken": True}

    def extract(path):
        if state["broken"]:
            return Extraction(Path(path), "pdf", "failed", notes=["sudo refused"])
        return real(path)

    monkeypatch.setattr(intake._extract, "extract", extract)
    return lambda: state.update(broken=False)


def _import(home, project, folder, n=1) -> None:
    folder.mkdir()
    _files(folder, n)
    assert importcmd.run(home, project.code, list(folder.iterdir())) == 0
    time.sleep(1.1)          # the private report is named by the second


def _failed(home, project) -> list[dict]:
    return importfail.open_failures(home, project.customer, project.code)


def test_a_failed_file_is_named_with_its_file_id_and_the_redo_command(home, project, broken, tmp_path, capsys):
    _import(home, project, tmp_path / "a", 2)
    out = _lines(capsys)
    _no_name(out)
    rows = _failed(home, project)
    assert len(rows) == 2 and all(r["state"] == "failed" and r["copy"] == "no" and r["original"] == "vault"
                                  for r in rows)
    stamp = rows[0]["stamp"]
    assert STAMP.fullmatch(stamp)
    line = next(x for x in out.splitlines() if x.startswith("files failed: 2, no copy ("))
    assert all(r["file"] in line for r in rows)
    assert "awb import %s --redo %s" % (project.code, stamp) in out
    assert _copies(home) == {}
    assert len([f for f in (home.originals / project.customer).iterdir() if f.is_file()]) == 2


def test_the_intake_log_and_the_reports_keep_every_import_of_the_day(home, project, broken, tmp_path, capsys):
    _import(home, project, tmp_path / "a", 1)
    (bad,) = _failed(home, project)
    broken()
    _import(home, project, tmp_path / "b", 2)
    box = home.outbox / project.customer
    rows = importfail.read(home, project.customer)
    assert [r["copy"] for r in rows] == ["no", "yes", "yes"] and len({r["stamp"] for r in rows}) == 2
    assert all(r["project"] == project.code for r in rows)
    # the report of the second import replaced intake-report.md; the first one is still there under its stamp
    assert bad["file"] not in (box / "intake-report.md").read_text(encoding="utf-8")
    first = (box / (importfail.REPORT_STAMPED % bad["stamp"])).read_text(encoding="utf-8")
    assert bad["file"] in first and "Originals moved to the vault" in first
    assert len(list(box.glob("intake-report-2*.md"))) == 2
    assert _failed(home, project) == [bad]              # the later import did not hide the failed file
    log = (box / importfail.LOG_NAME).read_text(encoding="utf-8")
    fx.assert_no_fixture_name(log, "the intake log")
    assert "note-" not in log
    assert xchg.is_report(importfail.LOG_NAME) and xchg.is_report(importfail.REPORT_STAMPED % bad["stamp"])


def test_one_redo_command_brings_the_copy_once_the_cause_is_fixed(home, project, broken, tmp_path, capsys):
    _import(home, project, tmp_path / "a", 1)
    (bad,) = _failed(home, project)
    broken()
    capsys.readouterr()
    assert importcmd.main([project.code, "--redo", bad["stamp"]]) == 0
    out = _lines(capsys)
    _no_name(out)
    assert "1 file(s) from the vault" in out and "copies written: 1" in out and "files failed" not in out
    assert list(_copies(home)) == [bad["file"]]
    assert _failed(home, project) == []


def test_a_redo_that_fails_again_names_its_own_stamp(home, project, broken, tmp_path, capsys):
    _import(home, project, tmp_path / "a", 1)
    (bad,) = _failed(home, project)
    capsys.readouterr()
    assert importcmd.main([project.code, "--redo", bad["stamp"]]) == 0
    (again,) = _failed(home, project)
    assert again["file"] == bad["file"] and again["stamp"] > bad["stamp"]
    broken()
    time.sleep(1.1)
    assert importcmd.main([project.code, "--redo", again["stamp"]]) == 0
    assert _failed(home, project) == [] and list(_copies(home)) == [bad["file"]]


def test_the_take_of_the_project_names_the_failed_file_and_the_redo(home, project, broken, tmp_path, monkeypatch,
                                                                    capsys):
    _import(home, project, tmp_path / "a", 1)
    (bad,) = _failed(home, project)
    monkeypatch.chdir(project.path)
    capsys.readouterr()
    assert cli.main(["inbox", "take", "--outbox"]) == 0
    out = _lines(capsys)
    assert bad["file"] in out and "awb import %s --redo %s" % (project.code, bad["stamp"]) in out
    assert "failed, no copy" in out and "redo unchanged" not in out
    _no_name(out)


def test_the_sessions_of_the_project_are_told_until_the_redo_brings_the_copy(home, project, broken, tmp_path):
    _import(home, project, tmp_path / "a", 1)
    (bad,) = _failed(home, project)
    root = Path(project.path)
    (line,) = rulesync.input_notices(home, "s1", root)
    assert line == rulesync.FAILED_INPUT % (bad["stamp"], 1, bad["file"], project.code, bad["stamp"])
    assert rulesync.input_notices(home, "s1", root) == []          # once per session
    broken()
    assert importcmd.main([project.code, "--redo", bad["stamp"]]) == 0
    lines = rulesync.input_notices(home, "s2", root)
    assert all("failed" not in x for x in lines)                    # a new session hears of the copy alone


def test_owner_status_the_board_and_the_console_show_it(home, project, broken, tmp_path):
    _import(home, project, tmp_path / "a", 1)
    (bad,) = _failed(home, project)
    command = "awb import %s --redo %s" % (project.code, bad["stamp"])
    (item,) = ownerwait.import_failed_items(home)
    assert item.label == project.code and item.block == command and bad["file"] in item.text
    assert item in ownerwait.collect(home)[0]
    line = board.imports_line(home)
    assert line == "imports: 1 file(s) failed, originals in the vault: %s %s %s" % (project.code, bad["stamp"],
                                                                                     bad["file"])
    assert statusstep.of(line) == [(statusstep.OWNER, command)]
    shown = board.markdown({"generated_at": "2026-12-02T13:10:00+00:00", "projects": [], "imports": line,
                            "summary": {"projects": 0, "current": 0, "lagging": 0, "without_status": 0}},
                           steps=True)
    assert line in shown and "step (your terminal): %s" % command in shown
    rows = owner.import_failed(home)
    assert rows == [{"project": project.code, "stamp": bad["stamp"], "file": bad["file"], "state": "failed"}]
    status_shape.validate_extras({"import_failed": rows})
    with pytest.raises(status_shape.StatusError):
        status_shape.validate_extras({"import_failed": [dict(rows[0], file="a name")]})
    status = {"written": "2026-12-02T13:10:00Z", "vault": {}, "keys": {}, "deployed": {}, "page": {},
              "import_failed": rows}
    assert owner_actions.answer("/api/owner/state", status, 0.0)[1]["import_failed"] == rows
    page = (Path(owner_actions.__file__).parent / "owner.html").read_text(encoding="utf-8")
    assert "s.import_failed" in page and "Failed imports" in page


def test_nothing_is_shown_while_no_file_is_failed_and_an_old_failure_ages_out(home, project, broken, tmp_path):
    assert board.imports_line(home) == "" and ownerwait.import_failed_items(home) == []
    assert owner.import_failed(home) == []
    _import(home, project, tmp_path / "a", 1)
    (bad,) = _failed(home, project)
    import datetime as dt

    later = dt.datetime.now() + dt.timedelta(days=importfail.FRESH_DAYS + 1)
    assert importfail.all_open(home, later) == [] and len(importfail.all_open(home)) == 1


def test_a_row_out_of_its_form_never_reaches_a_line(home, project):
    box = home.outbox / project.customer
    box.mkdir(parents=True, exist_ok=True)
    now = time.strftime("%Y-%m-%d-%H%M%S")
    (box / importfail.LOG_NAME).write_text(
        "| %s | %s | F-ABCD | pdf | failed | no | vault |\n"
        "| %s | %s | %s | pdf | failed | no | vault |\n"
        "| %s | %s | F-ABCE | pdf | failed | no | vault | %s |\n"
        % (now, project.code, now, project.code, fx.PLANTED_PERSON, now, project.code, fx.PLANTED_PERSON),
        encoding="utf-8")
    assert [r["file"] for r in importfail.all_open(home)] == ["F-ABCD"]
    fx.assert_no_fixture_name(board.imports_line(home), "the board line")


def test_the_timer_counts_failed_files_apart(home, project, broken, monkeypatch, tmp_path):
    """`awb import --auto` with a stand-in bucket client: the failed file leaves in/ (its original is in the vault)
    and the journal line counts it as failed, never as imported."""
    from awb import bucket

    folder = tmp_path / "pulled"
    folder.mkdir()
    files = _files(folder, 1)
    dropped = []

    class Client:
        def drop_in(self, key):
            dropped.append(key)

    monkeypatch.setattr(bucket, "find_folder", lambda c, code: "2026-12/%s/" % code)
    monkeypatch.setattr(bucket, "fetch", lambda p, c, code: {"files": list(files), "keys": ["k1"]})
    monkeypatch.setattr(importcmd, "_active_forms", lambda p, cust: 1)
    assert importauto.run(home, client=Client()) == 0
    line = (home.vault / importauto.LOG_NAME).read_text(encoding="utf-8").splitlines()[-1]
    assert "0 file(s) imported" in line and "1 dropped from in/" in line
    assert "1 failed, originals in the vault (%s: awb import CODE --redo-list)" % project.code in line
    assert dropped == ["k1"] and "note-" not in line
    (bad,) = _failed(home, project)
    assert importcmd.redo_list(home, project.customer)[0].split("  ")[1] == bad["stamp"]
