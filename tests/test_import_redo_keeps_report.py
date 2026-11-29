"""awb import CODE --redo keeps the earlier public report as intake-report-before-STAMP.md, prints the awb compare
table of the old against the new report as its last block and leaves the totals for the owner console. Every name
is an invented fixture name."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

import awb
from awb import bucket, importcmd, intake, projects
from awb.tcp import ownerextra
from tests import fixtures as fx

ROOT = Path(awb.__file__).resolve().parent.parent
TEXT = "Termin mit Herrn %s am Montag, das Angebot der %s liegt vor.\n" % (fx.PLANTED_PERSON, fx.PLANTED_CANDIDATE)


@pytest.fixture(autouse=True)
def owner_terminal(monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    monkeypatch.setattr(bucket, "client", lambda: (_ for _ in ()).throw(bucket.BucketError("no bucket key here")))


@pytest.fixture
def project(home, register_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    return projects.spawn(home, "engagement", "move two app clusters", fx.CUSTOMER_CODE, register_path)


def test_a_redo_keeps_the_earlier_report_and_prints_the_comparison_last(home, project, capsys):
    (home.inbox / "note-0.txt").write_text(TEXT, encoding="utf-8")
    assert importcmd.run(home, project.code, []) == 0
    stamp = importcmd._imports(home, fx.CUSTOMER_CODE)[0][0]
    outbox = home.outbox / fx.CUSTOMER_CODE
    earlier = (outbox / "intake-report.md").read_text(encoding="utf-8")
    inp = Path(project.path) / "input"
    (inp / "intake-report.md").write_text(earlier, encoding="utf-8")
    intake.keep_phrase(home, fx.PLANTED_CANDIDATE)
    capsys.readouterr()
    time.sleep(1.1)
    assert importcmd.run(home, project.code, [], redo=True) == 0
    out = capsys.readouterr().out
    before = outbox / ("intake-report-before-%s.md" % stamp)
    assert before.read_text(encoding="utf-8") == earlier
    assert (inp / before.name).read_text(encoding="utf-8") == earlier
    assert out.rstrip().splitlines()[-1].startswith("| total |")
    assert "compared with the report of %s" % stamp in out
    assert fx.PLANTED_PERSON not in out and fx.PLANTED_CANDIDATE not in out
    last = importcmd.redo_compare(home, fx.CUSTOMER_CODE)
    assert last["before"] >= last["after"] and last["stamp"] != stamp
    rows = ownerextra.imports_of(home, fx.CUSTOMER_CODE)
    assert rows[0]["redo_tokens"] == {"before": last["before"], "after": last["after"]}
    assert "redo_tokens" not in rows[1]


def test_an_existing_before_file_is_never_overwritten(home, project, capsys):
    (home.inbox / "note-0.txt").write_text(TEXT, encoding="utf-8")
    importcmd.run(home, project.code, [])
    stamp = importcmd._imports(home, fx.CUSTOMER_CODE)[0][0]
    before = home.outbox / fx.CUSTOMER_CODE / ("intake-report-before-%s.md" % stamp)
    before.write_text("kept by hand\n", encoding="utf-8")
    time.sleep(1.1)
    importcmd.run(home, project.code, [], redo=True)
    assert before.read_text(encoding="utf-8") == "kept by hand\n"
