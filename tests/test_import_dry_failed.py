"""The dry run of failed imports: an intake fix is checked on the vault originals without the owner (2026-12-09).

tcp-7c7b needed redo after redo between 2026-12-03 and 2026-12-09, each showing the next symptom. `awb import
--dry-failed` runs the intake of now on the originals of every file whose newest intake log row has no copy and
writes one report, `dry-failed-STAMP.md`, in the outbox; nothing else is written or marked (awb/dryfailed.py). A
deploy that changes the intake wishes it and the timer runs it; `awb import dry-report` reads it on any side. Every
name is an invented fixture name of tests/fixtures.py."""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import time
from pathlib import Path

import pytest

from awb import dryfailed, importauto, importcmd, importfail, intake
from awb.extract import Extraction
from awb.matcher import Span
from awb.tcp import xchg
from tests import fixtures as fx
from tests.test_import import _files, _no_name, owner_terminal, project  # noqa: F401  (fixtures)


@pytest.fixture
def broken(monkeypatch):
    """Every reader fails until `fix()` is called."""
    real = intake._extract.extract
    state = {"broken": True}

    def extract(path):
        if state["broken"]:
            return Extraction(Path(path), "pdf", "failed", notes=["sudo refused"])
        return real(path)

    monkeypatch.setattr(intake._extract, "extract", extract)
    return lambda: state.update(broken=False)


def _import_failed(home, project, folder, n=2) -> list[dict]:
    folder.mkdir()
    _files(folder, n)
    assert importcmd.run(home, project.code, list(folder.iterdir())) == 0
    rows = importfail.open_failures(home, project.customer, project.code)
    assert len(rows) == n and all(r["copy"] == "no" for r in rows)
    return rows


def _tree(*roots: Path) -> dict[str, str]:
    """Every file below the roots with the hash of its bytes."""
    out = {}
    for root in roots:
        for dirpath, _dirs, names in os.walk(root):
            for name in names:
                f = Path(dirpath) / name
                if f.is_file():
                    out[str(f)] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def _report(home, project) -> tuple[Path, str]:
    path = dryfailed.newest(home, project.customer)
    assert path is not None and dryfailed.REPORT_RE.fullmatch(path.name)
    return path, path.read_text(encoding="utf-8")


def test_a_failed_file_the_current_intake_passes_shows_ok(home, project, broken, tmp_path, capsys):
    rows = _import_failed(home, project, tmp_path / "a")
    broken()                                      # the fix of development is live
    capsys.readouterr()
    assert importcmd.main(["--dry-failed"]) == 0
    out = capsys.readouterr().out
    assert "dry run %s: 2 file(s), 2 would import now, 0 still failing" % project.customer in out
    _no_name(out)
    _path, text = _report(home, project)
    head, got = dryfailed.parse(text)
    assert head["files"].startswith("2, would import now (ok): 2")
    assert {r["file"] for r in got} == {r["file"] for r in rows}
    assert all(r["would"] == "ok" and r["was"] == "failed" and r["check"] == "-" for r in got)
    assert all(r["project"] == project.code and r["stamp"] == rows[0]["stamp"] for r in got)
    assert all("person" in r["replaced"] for r in got)            # counts of what the wipe would replace
    # the failure stays open: the dry run marked nothing, the owner's redo still brings the copies
    assert importfail.open_failures(home, project.customer, project.code) == rows


def test_a_still_failing_file_shows_its_state_and_the_class_of_the_final_check(home, project, broken, tmp_path,
                                                                                 monkeypatch):
    _import_failed(home, project, tmp_path / "a", 1)
    assert dryfailed.run(home, project.code, say=lambda line: None)
    _path, text = _report(home, project)
    (row,) = dryfailed.parse(text)[1]
    assert row["would"] == "failed" and row["check"] == "-"
    # the reader is fixed, but the final check now finds a person the wipe missed
    broken()
    monkeypatch.setattr(intake, "_body_hits", lambda engine, text: [Span(0, 1, "person"), Span(2, 3, "person")])
    time.sleep(1.1)                                # the report is named by the second
    dryfailed.run(home, project.code, say=lambda line: None)
    _path, text = _report(home, project)
    (row,) = dryfailed.parse(text)[1]
    assert row["would"] == "withheld" and row["check"] == "person 2"
    lines = dryfailed.report_lines(home, project.code)
    assert "1 file(s), 0 would import now, 1 still failing" in lines[0]
    assert "now withheld" in lines[1] and "final check person 2" in lines[1]


def test_nothing_is_written_outside_the_dry_report(home, project, broken, tmp_path):
    _import_failed(home, project, tmp_path / "a")
    broken()
    before = _tree(home.shared, home.vault, home.projects_root)
    vault_tmp = sorted(os.listdir(home.vault / "tmp"))
    written = dryfailed.run(home, say=lambda line: None)
    after = _tree(home.shared, home.vault, home.projects_root)
    new = set(after) - set(before)
    assert new == {str(written[project.customer])}
    assert {k: v for k, v in after.items() if k in before} == before   # nothing changed, nothing removed
    assert sorted(os.listdir(home.vault / "tmp")) == vault_tmp          # the temporary folders are gone
    assert not list((home.outbox / project.customer).glob("F-*.md"))   # no copy reached the outbox


def test_no_value_appears_in_the_report_or_the_reader(home, project, broken, tmp_path, capsys):
    _import_failed(home, project, tmp_path / "a")
    broken()
    dryfailed.run(home, say=lambda line: None)
    _path, text = _report(home, project)
    fx.assert_no_fixture_name(text, "the dry report")
    _no_name(text)
    capsys.readouterr()
    assert importcmd.main(["dry-report", project.code]) == 0
    out = capsys.readouterr().out
    _no_name(out)
    assert "2 would import now" in out
    # the take of the project counts it as a report, never as a copy
    assert xchg.is_report(_path.name)


def test_an_old_failure_is_skipped_unless_named(home, project, broken, tmp_path):
    (row,) = _import_failed(home, project, tmp_path / "a", 1)
    later = importfail._when(row["stamp"]) + dt.timedelta(days=dryfailed.SKIP_DAYS + 1)
    assert dryfailed.candidates(home, now=later) == {}
    assert dryfailed.candidates(home, files=[row["file"]], now=later)[project.customer][0]["file"] == row["file"]
    assert dryfailed.candidates(home, since=importfail._when(row["stamp"]).date(), now=later)
    assert dryfailed.candidates(home, "tcp-zzzz") == {}


def _import_well(home, project, folder, n=2) -> list[dict]:
    folder.mkdir()
    _files(folder, n)
    assert importcmd.run(home, project.code, list(folder.iterdir())) == 0
    rows = [r for r in importfail.read(home, project.customer) if r["copy"] == "yes"]
    assert len(rows) == n and not importfail.open_failures(home, project.customer, project.code)
    return rows


def test_a_named_file_that_imported_is_tried_with_its_counts_then_and_now(home, project, tmp_path, capsys,
                                                                          monkeypatch):
    """2026-12-10, tcp-x7k2: a file imported with wrong replacements has no failure row; naming it with --file
    still tries it, says was imported and shows the counts per class of its import next to those of now."""
    rows = _import_well(home, project, tmp_path / "a")
    fid = rows[0]["file"]
    # an unnamed run stays as it was: failures only
    assert dryfailed.candidates(home, project.code) == {}
    assert dryfailed.run(home, project.code, say=lambda line: None) == {}
    (got,) = dryfailed.candidates(home, project.code, files=[fid])[project.customer]
    assert got["file"] == fid and got["stamp"] == rows[0]["stamp"] and got["named"]
    capsys.readouterr()
    assert importcmd.main(["--dry-failed", project.code, "--file", fid]) == 0
    out = capsys.readouterr().out
    assert "dry run %s: 1 file(s), 1 would import now" % project.customer in out
    _no_name(out)
    _path, text = _report(home, project)
    fx.assert_no_fixture_name(text, "the dry report")
    (row,) = dryfailed.parse(text)[1]
    assert row["file"] == fid and row["was"] == "imported" and row["would"] == "ok"
    assert "person" in row["before"] and row["before"] == row["replaced"]    # same release: the same counts
    lines = dryfailed.report_lines(home, project.code)
    assert "was imported, now ok; replaced then %s, now %s" % (row["before"], row["replaced"]) in lines[1]
    _no_name("\n".join(lines))
    # a finder fix that keeps the person's words shows as a drop in that class, the other classes stay
    from awb.intake import keep
    keep.keep_phrases(home, [fx.PLANTED_PERSON, "Herrn " + fx.PLANTED_PERSON] + fx.PLANTED_PERSON.split())
    time.sleep(1.1)                                # the report is named by the second
    dryfailed.run(home, project.code, files=[fid], say=lambda line: None)
    (row,) = dryfailed.parse(_report(home, project)[1])[1]
    assert row["was"] == "imported" and "person" in row["before"] and "person" not in row["replaced"]


def test_a_named_file_needs_its_original_in_the_vault_and_the_project(home, project, tmp_path):
    rows = _import_well(home, project, tmp_path / "a", 1)
    fid = rows[0]["file"]
    assert dryfailed.candidates(home, "tcp-zzzz", files=[fid]) == {}           # another project
    assert dryfailed.candidates(home, files=["F-AAAA"]) == {}                  # a file id nobody has
    original = dryfailed.original_of(home, project.customer, fid)
    original.rename(original.with_name("moved-away"))
    assert dryfailed.candidates(home, project.code, files=[fid]) == {}        # the original is gone


def test_a_named_file_older_than_the_intake_log_comes_from_its_private_report(home, project, tmp_path):
    rows = _import_well(home, project, tmp_path / "a", 1)
    fid = rows[0]["file"]
    importfail.log_path(home, project.customer).unlink()
    (got,) = dryfailed.candidates(home, files=[fid])[project.customer]
    assert got["file"] == fid and got["named"] and importfail.STAMP_RE.fullmatch(got["stamp"])


def test_the_dry_run_is_the_owners_job(home, project, broken, tmp_path, monkeypatch, capsys):
    _import_failed(home, project, tmp_path / "a", 1)
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(dryfailed.DryError):
        dryfailed.run(home)
    assert importcmd.main(["--dry-failed"]) == 2
    assert dryfailed.newest(home, project.customer) is None
    # the reader is open on any side
    assert importcmd.main(["dry-report"]) == 0
    assert "no dry run of failed imports yet" in capsys.readouterr().out


def test_the_wish_of_a_deploy_is_run_by_the_timer_once(home, project, broken, tmp_path, capsys):
    _import_failed(home, project, tmp_path / "a", 1)
    broken()
    assert importcmd.main(["--dry-failed", "--want", "b" * 40]) == 0
    assert dryfailed.wanted(home) == "b" * 40
    importauto.run(home)                          # no bucket here: the import part fails, the wish still runs
    assert dryfailed.wanted(home) is None
    log = (home.vault / importauto.LOG_NAME).read_text(encoding="utf-8")
    assert "dry run after deploy %s: dry run %s: 1 file(s), 1 would import now" % ("b" * 40, project.customer) \
        in log
    _path, text = _report(home, project)
    assert "- release: %s" % ("b" * 40) in text
    n = len(log.splitlines())
    importauto.run(home)
    assert "dry run" not in "\n".join((home.vault / importauto.LOG_NAME).read_text().splitlines()[n:])


def test_the_options_are_checked(home, capsys):
    assert importcmd.main(["--since", "2026-12-01"]) == 2
    assert importcmd.main(["--dry-failed", "--file", "a name"]) == 2
    assert importcmd.main(["--dry-failed", "--since", "yesterday"]) == 2
    assert importcmd.main(["--dry-failed", "tcp-q7m4", "--want"]) == 2
    assert importcmd.main(["dry-report", "a name"]) == 2
    _no_name(capsys.readouterr().err.replace("a name", ""))


# --------------------------------------------------------------------------- the deploy wishes it


def test_the_deploy_wishes_it_when_the_intake_the_readers_or_the_rules_change():
    from awb import deploy

    assert deploy.dry_failed_wanted(["awb/intake.py"]) and deploy.dry_failed_wanted(["awb/intake/engine.py"])
    assert deploy.dry_failed_wanted(["awb/extract/pdf.py"]) and deploy.dry_failed_wanted(["rules/work.md"])
    assert not deploy.dry_failed_wanted(["awb/vault.py", "tests/test_intake.py", "docs/rules.md"])


def test_the_deploy_step_runs_as_the_owner_after_a_good_deploy(tmp_path, capsys):
    from awb import deploy
    from tests.test_deploy import BIN, World

    world = World(tmp_path)
    world.runner.plan = world.plan(actions={"awb-ask.service": "restart"}, dry_failed=True)
    assert world.main([]) == 0, capsys.readouterr()
    calls = [(c, k) for c, k in world.runner.calls if c[:3] == [BIN, "import", "--dry-failed"]]
    assert [c for c, _ in calls] == [[BIN, "import", "--dry-failed", "--want", world.c1]]
    assert calls[0][1]["env"]["HOME"] == str(world.home)
    world.runner.calls.clear()
    world.runner.plan = world.plan(actions={"awb-ask.service": "restart"})
    assert world.main([]) == 0
    assert not [c for c, _ in world.runner.calls if c[:2] == [BIN, "import"]]
    with pytest.raises(deploy.Refused):
        deploy.validate_plan(world.plan(dry_failed="yes"), {u["unit"] for u in world.plan()["units"]})


def test_a_named_file_of_the_customer_folder_is_found_by_the_project_code(home, project, tmp_path):
    """2026-12-10, tcp-x7k2: the rows of a named file from its import record carry no project; `dry-report CODE`
    said no report while the plain reader listed it under the customer."""
    rows = _import_well(home, project, tmp_path / "a", 1)
    fid = rows[0]["file"]
    importfail.log_path(home, project.customer).unlink()
    dryfailed.run(home, project.code, files=[fid], say=lambda line: None)
    (row,) = dryfailed.parse(_report(home, project)[1])[1]
    assert row["project"] == "-"
    lines = dryfailed.report_lines(home, project.code)
    assert lines and lines[0].startswith(project.customer + ":") and fid in lines[1]
    assert dryfailed.report_lines(home, "tcp-zzzz") == []


def test_a_run_that_names_no_release_reads_the_live_one(home, project, broken, tmp_path, monkeypatch):
    _import_failed(home, project, tmp_path / "a", 1)
    broken()
    from awb import version
    monkeypatch.setattr(version, "live", lambda *a, **k: {"release": "c" * 40})
    assert importcmd.main(["--dry-failed"]) == 0
    assert "- release: %s" % ("c" * 40) in _report(home, project)[1]
    monkeypatch.setattr(version, "live", lambda *a, **k: {"release": None})
    time.sleep(1.1)                                # the report is named by the second
    assert importcmd.main(["--dry-failed"]) == 0
    assert "- release: unknown" in _report(home, project)[1]


def test_replaced_then_of_a_named_file_comes_from_its_import_record(home, project, tmp_path):
    """2026-12-10: a named file that imported showed `-` as replaced then when the public report of its import was
    gone; the private report of the import (its Parts section) holds the counts."""
    rows = _import_well(home, project, tmp_path / "a", 1)
    fid, stamp = rows[0]["file"], rows[0]["stamp"]
    (home.outbox / project.customer / (importfail.REPORT_STAMPED % stamp)).unlink()
    importfail.log_path(home, project.customer).unlink()
    assert "person" in dryfailed.counts_then(home, project.customer, stamp)[fid]
    dryfailed.run(home, project.code, files=[fid], say=lambda line: None)
    (row,) = dryfailed.parse(_report(home, project)[1])[1]
    assert row["was"] == "imported" and "person" in row["before"] and row["before"] == row["replaced"]
