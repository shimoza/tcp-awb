"""awb ledger drop and rename, and the folded smaller steps of the report (dev ask 2026-12-11-tcp-bqxi-13).

The owner's word of 2026-12-11: the report holds large blocks of work, quanta per task or per project, not every
small step. Every code here is invented; the ledger lives in the temporary `home` fixture.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from awb import cli, ledger, period, when
from tests import fixtures

HOST = "tcp-j5sy"
OTHER = "tcp-b3np"
DAY = "2026-12-09"
BERLIN = when.zone()


def run(argv, capsys):
    code = cli.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def berlin(hhmm: str) -> datetime:
    return datetime.fromisoformat("%sT%s" % (DAY, hhmm)).replace(tzinfo=BERLIN)


def request(done, a, b, inside=HOST, p=None):
    return ledger.add("inquiry", done, request=True, inside=inside, start=berlin(a), end=berlin(b), p=p)


def week_rows(home) -> list[dict]:
    f = ledger.week_file(home, DAY)
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def dropped_rows(home) -> list[dict]:
    f = home.ledger / ledger.DROPPED_DIR / ledger.week_file(home, DAY).name
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


@pytest.fixture
def outside(monkeypatch, tmp_path):
    """The owner's shell: no project folder."""
    d = tmp_path / "anywhere"
    d.mkdir()
    monkeypatch.chdir(d)
    return d


@pytest.fixture
def planted(home, outside):
    request("Looked at a firewall table for a colleague", "09:00", "09:20", p=home)
    request("Fixed a sizing sheet for the partner", "10:00", "10:30", p=home)
    request("Looked at a VPN question", "11:00", "11:15", inside=OTHER, p=home)
    ledger.add("proof", "lab network built", project=HOST, day=DAY, p=home)
    return home


def test_drop_removes_the_match_and_keeps_the_line_whole_in_the_dropped_file(planted, capsys):
    before = week_rows(planted)
    code, out, err = run(["ledger", "drop", "--date", DAY, "--match", "FIREWALL", "--reason", "too small"], capsys)
    assert code == 0, err
    assert "dropped 1 entry" in out and "09:00-09:20 Looked at a firewall table" in out
    after = week_rows(planted)
    assert len(after) == 3 and all("firewall" not in r["done"] for r in after)
    gone = dropped_rows(planted)
    assert len(gone) == 1 and set(gone[0]) == set(ledger.DROP_FIELDS)
    assert gone[0]["entry"] == before[0] and gone[0]["reason"] == "too small" and gone[0]["action"] == "drop"
    assert gone[0]["dropped_at"].startswith("20")
    assert len(ledger.load(planted)) == 3      # the dropped folder is no week file


def test_drop_dry_run_lists_without_change(planted, capsys):
    before = ledger.week_file(planted, DAY).read_bytes()
    code, out, _ = run(["ledger", "drop", "--date", DAY, "--match", "looked", "--dry-run"], capsys)
    assert code == 0 and "would drop 2 entries" in out
    assert ledger.week_file(planted, DAY).read_bytes() == before
    assert not (planted.ledger / ledger.DROPPED_DIR).exists()


def test_drop_filters_by_inside_and_project(planted, capsys):
    assert run(["ledger", "drop", "--date", DAY, "--match", "looked", "--inside", OTHER], capsys)[0] == 0
    assert [r["inside"] for r in week_rows(planted) if r.get("request")] == [HOST, HOST]
    code, out, _ = run(["ledger", "drop", "--date", DAY, "--match", "lab", "--project", HOST], capsys)
    assert code == 0 and "lab network built" in out
    code, _, err = run(["ledger", "drop", "--date", DAY, "--match", "x", "--inside", HOST, "--project", HOST], capsys)
    assert code == 2 and "not both" in err


def test_drop_refuses_nothing_and_more_than_five_and_names_each(home, outside, capsys):
    code, _, err = run(["ledger", "drop", "--date", DAY, "--match", "nothing"], capsys)
    assert code == 2 and "no ledger file" in err
    for n in range(6):
        ledger.add("other", "step %d of the lab" % n, project=HOST, day=DAY, p=home)
    code, _, err = run(["ledger", "drop", "--date", DAY, "--match", "nothing"], capsys)
    assert code == 2 and "0 entries of %s match" % DAY in err
    long_text = "step " + "y" * 120
    ledger.add("other", long_text, project=HOST, day=DAY, p=home)
    code, _, err = run(["ledger", "drop", "--date", DAY, "--match", "STEP"], capsys)
    assert code == 2 and "7 entries of %s match; drop takes 1 to 5" % DAY in err
    assert "%s - step 0 of the lab" % DAY in err
    assert long_text[:80] + "..." in err and long_text not in err
    assert len(week_rows(home)) == 7


def test_rename_sets_the_done_text_of_exactly_one(planted, capsys):
    code, _, err = run(["ledger", "rename", "--date", DAY, "--match", "looked", "--done", "x"], capsys)
    assert code == 2 and "2 entries" in err and "exactly 1" in err
    code, out, err = run(["ledger", "rename", "--date", DAY, "--match", "sizing", "--done",
                          "  Sizing sheet and firewall review for the partner  "], capsys)
    assert code == 0, err
    assert "renamed 1 entry" in out
    rows = week_rows(planted)
    assert rows[1]["done"] == "Sizing sheet and firewall review for the partner"
    assert rows[1]["start"].startswith(DAY + "T10:00") and rows[1]["minutes"] == 30
    gone = dropped_rows(planted)
    assert gone[0]["action"] == "rename" and gone[0]["entry"]["done"] == "Fixed a sizing sheet for the partner"
    code, _, err = run(["ledger", "rename", "--date", DAY, "--match", "lab", "--done", "a\x07b"], capsys)
    assert code == 2 and "control" in err


def test_a_project_session_drops_only_its_own_entries(planted, monkeypatch, capsys):
    folder = Path(planted.projects_root) / HOST
    folder.mkdir(parents=True)
    monkeypatch.chdir(folder)
    code, _, err = run(["ledger", "drop", "--date", DAY, "--match", "looked", "--inside", OTHER], capsys)
    assert code == 2 and "only entries of its own project %s" % HOST in err
    code, _, err = run(["ledger", "rename", "--date", DAY, "--match", "vpn", "--done", "x"], capsys)
    assert code == 2 and "0 entries" in err
    code, out, _ = run(["ledger", "drop", "--date", DAY, "--match", "looked", "--dry-run"], capsys)
    assert code == 0 and "would drop 1 entry" in out and "VPN" not in out


def test_the_report_by_project_folds_smaller_steps_of_one_day(home, outside, capsys):
    for n in range(3):
        ledger.add("other", "small step %d" % n, project=HOST, tags=["ecs"], day=DAY, p=home)
    ledger.add("proof", "proof with a file", project=HOST, deliverables=["deliverables/a.md"], day=DAY, p=home)
    ledger.add("pricing", "price sheet", project=HOST, day=DAY, p=home)
    ledger.add("inquiry", "one lone question", project=HOST, day="2026-12-10", p=home)
    code, out, _ = run(["report", "--by", "project"], capsys)
    assert code == 0
    assert "small step" not in out and "3 smaller steps" in out
    assert "| %s | other 3 | %s |" % (DAY, HOST) in out
    assert out.index("price sheet") < out.index("3 smaller steps")
    assert out.index("proof with a file") < out.index("3 smaller steps")
    assert "one lone question" in out                      # a single step stays as written
    assert "## %s (6 entries)" % HOST in out
    assert "Smaller steps" in out
    code, out, _ = run(["report", "--by", "project", "--steps"], capsys)
    assert "small step 2" in out and "smaller steps" not in out
    _, out, _ = run(["report", "--by", "kind"], capsys)
    assert "small step 1" in out


def test_a_request_is_never_folded(home, outside):
    request("first side task", "09:00", "09:10", p=home)
    request("second side task", "09:20", "09:30", p=home)
    rows = ledger.fold(ledger.load(home))
    assert [e.done for e in rows] == ["first side task", "second side task"]


def test_the_period_report_lists_work_with_steps_folded(home, outside, capsys):
    for n in range(2):
        ledger.add("proof", "lab try %d" % n, project=HOST, customer=fixtures.CUSTOMER_CODE, day=DAY, p=home)
    ledger.add("tender", "tender text written", project=HOST, customer=fixtures.CUSTOMER_CODE, day=DAY, p=home)
    text = period.report("2026-12-01", "2026-12-11", "md", home)
    assert "- work:" in text and "  - %s tender: tender text written" % DAY in text
    assert "  - %s 2 smaller steps (proof 2)" % DAY in text and "lab try" not in text
    assert ledger.FOLD_RULE in text
    full = period.report("2026-12-01", "2026-12-11", "md", home, steps=True)
    assert "  - %s proof: lab try 1" % DAY in full and "smaller steps" not in full
    page = period.report("2026-12-01", "2026-12-11", "html", home)
    assert "2 smaller steps (proof 2)" in page
    code, out, _ = run(["report", "--period", "--from", "2026-12-01", "--to", "2026-12-11", "--steps"], capsys)
    assert code == 0 and "lab try 0" in out
