"""UX review 2026-11-28, item 8: an owner command a session hands him leaves one line a session can read.

`cli.main` appends time, command name, project code, exit code and counts to `<shared>/ux/owner-runs.tsv`; no
argument text, no name. `awb owner last [CODE]` prints the newest runs. Invented codes only.
"""
from __future__ import annotations

import datetime as dt

import pytest

from awb import cli, config, ownerrun
from tests import fixtures as fx

UTC = dt.timezone.utc
AT = dt.datetime(2026, 11, 28, 18, 10, tzinfo=UTC)
CODE = "tcp-ab2c"
OTHER = "tcp-x7k2"


@pytest.fixture
def world(home, monkeypatch):
    monkeypatch.setattr(config, "paths", lambda: home)
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    monkeypatch.setattr(config, "is_build_user", lambda: False)
    monkeypatch.setattr(ownerrun, "now", lambda: AT)
    ownerrun._NOTED["code"], ownerrun._NOTED["counts"] = None, {}
    return home


def rows(home) -> list[list[str]]:
    path = home.shared / "ux" / "owner-runs.tsv"
    return [ln.split("\t") for ln in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_only_the_commands_a_session_hands_him_are_named():
    assert ownerrun.name_of(["import", CODE, "--redo"]) == "import"
    assert ownerrun.name_of(["start", "project", "--goal", "a move"]) == "start"
    assert ownerrun.name_of(["images", "release", "CUST-Q7M4", "F-1", "--all"]) == "images release"
    assert ownerrun.name_of(["register", "keep", "word"]) == "register keep"
    assert ownerrun.name_of(["tenant", "bucket-grant", "tcp-10491", "bucket", CODE]) == "tenant bucket-grant"
    for argv in (["import", "--help"], ["import", CODE, "--redo-list"], ["import", "--auto"], ["images", "list"],
                 ["register", "add"], ["tenant", "now"], ["owner", "status"], ["kb", "find", "import"], []):
        assert ownerrun.name_of(argv) is None, argv


def test_a_run_writes_one_line_with_the_code_the_exit_and_the_counts(world):
    ownerrun.note(files=3, copies=3, withheld=0, gate_left=1)
    assert ownerrun.record(["import", CODE, "--redo", "2"], 1) is True
    assert rows(world) == [["2026-11-28T18:10:00Z", "import", CODE, "1", "copies=3 files=3 gate-left=1 withheld=0"]]
    assert oct((world.shared / "ux" / "owner-runs.tsv").stat().st_mode & 0o777) == "0o664"


def test_no_argument_text_and_no_name_enters_the_line(world):
    name = fx.CUSTOMER_FORMS[0]
    ownerrun.note(name, files=2, **{"bad key": 1})
    ownerrun.note(note=name) if False else ownerrun.note(words=-1)            # a negative number is dropped
    assert ownerrun.record(["start", "project", "--goal", "a move for %s" % name, "--from", "/srv/%s" % name], 0)
    text = (world.shared / "ux" / "owner-runs.tsv").read_text(encoding="utf-8")
    assert name not in text and "a move" not in text and "/srv" not in text
    assert rows(world) == [["2026-11-28T18:10:00Z", "start", "-", "0", "files=2"]]


def test_the_code_a_command_noted_wins_and_the_notes_do_not_leak_into_the_next_run(world):
    ownerrun.note(CODE, files=1)
    ownerrun.record(["start", "project", "--goal", "x"], 0)
    ownerrun.record(["import", OTHER], 0)
    assert [r[2:] for r in rows(world)] == [[CODE, "0", "files=1"], [OTHER, "0", "-"]]


def test_the_work_user_and_a_command_outside_the_list_write_nothing(world, monkeypatch):
    assert ownerrun.record(["owner", "status"], 0) is False
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    assert ownerrun.record(["import", CODE], 2) is False
    assert rows(world) == []


def test_cli_main_records_a_refused_import_with_its_exit_code(world, capsys):
    assert cli.main(["import", "not-a-code"]) == 2
    capsys.readouterr()
    assert rows(world) == [["2026-11-28T18:10:00Z", "import", "-", "2", "-"]]
    assert cli.main(["import", "--help"]) == 0
    capsys.readouterr()
    assert len(rows(world)) == 1


def test_awb_owner_last_prints_the_newest_runs_in_german_time(world, monkeypatch, capsys):
    for minute, argv, code in ((0, ["import", CODE], 0), (5, ["import", OTHER, "--redo"], 1), (9, ["import", CODE], 0)):
        monkeypatch.setattr(ownerrun, "now", lambda m=minute: AT + dt.timedelta(minutes=m))
        ownerrun.note(files=minute)
        ownerrun.record(argv, code)
    assert cli.main(["owner", "last"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "2026-11-28 19:19 MEZ  import  %s  exit 0  files=9" % CODE,
        "2026-11-28 19:15 MEZ  import  %s  exit 1  files=5" % OTHER,
        "2026-11-28 19:10 MEZ  import  %s  exit 0  files=0" % CODE]
    assert cli.main(["owner", "last", OTHER]) == 0
    assert capsys.readouterr().out.splitlines() == ["2026-11-28 19:15 MEZ  import  %s  exit 1  files=5" % OTHER]
    monkeypatch.setattr(config, "is_work_user", lambda: True)                 # the desk reads it as either user
    assert cli.main(["owner", "last", CODE, "-n", "1"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1


def test_awb_owner_last_without_a_run_and_with_a_bad_code(world, capsys):
    assert cli.main(["owner", "last"]) == 0
    assert capsys.readouterr().out.strip() == "no owner command recorded"
    assert cli.main(["owner", "last", "somebody"]) == 2
    assert "a project code reads tcp-xxxx" in capsys.readouterr().err


def test_a_line_of_another_shape_is_not_read(world):
    path = world.shared / "ux" / "owner-runs.tsv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("2026-11-28T18:10:00Z\timport\t%s\t0\tfiles=1\n"
                    "2026-11-28T18:11:00Z\timport\tsomebody\t0\t-\n"
                    "2026-11-28T18:12:00Z\tshell\t-\t0\t-\n"
                    "2026-11-28T18:13:00Z\timport\t-\t0\ta free text\n" % CODE, encoding="utf-8")
    assert [(r["name"], r["code"], r["counts"]) for r in ownerrun.read(world)] == [("import", CODE, "files=1")]
