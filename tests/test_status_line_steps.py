"""UX review 2026-11-28, item 6: a status line says whose step it is and the command of that step.

The lines are the ones of the board and of `awb owner status` of 2026-11-28 that named no step. Invented ids only.
"""
from __future__ import annotations

from awb import ownerwait, statusstep
from awb.tcp import board, refresh

DEV, DESK, PROJECT = statusstep.DEVELOPMENT, statusstep.DESK, statusstep.PROJECT


def test_each_line_of_the_review_names_whose_step_it_is_and_the_command(tmp_path):
    assert statusstep.of("refresh: weekly run failed: dataset: the part could not be completed") == [
        (DEV, "awb refresh --part dataset"), (DEV, "journalctl -u awb-refresh-weekly.service -n 50")]
    assert statusstep.of("refresh: weekly run failed: the run broke off (RuntimeError)")[0] == (
        DEV, "awb refresh weekly")
    assert statusstep.of("recheck: read 2026-11-21 45 undecided; 50 for the owner") == [
        (DESK, "awb kb recheck-run --dry-run lists the 50 entries, each with what it needs from you")]
    assert statusstep.of("3 hosts added on the host, not in the repository") == [
        (DEV, "awb doc hosts lists them; they go into rules/allow-domains.txt with the next commit")]
    assert statusstep.of("wipe: not measured yet") == [(DEV, "awb refresh --part wipe")]
    assert statusstep.of("- Deliverables: 163 missing, 1 unreadable") == [(PROJECT, "awb review status")]


def test_a_line_that_needs_no_step_has_none():
    for line in ("recheck: read 2026-11-21 45 confirmed; 0 for the owner", "recheck: no run yet",
                 "wipe: 7 leaks, 7 losses of 405 (2026-11-21)", "- Deliverables: 3 valid", "- Deliverables: none",
                 "build: B-001 done 11:40, check C-002 passed; live eb928d2, main eb928d2, 0 not deployed",
                 "dataset: weekly publish failed: put: no answer", ""):
        assert statusstep.of(line) == [], line


def test_the_part_a_refresh_step_names_is_a_part_of_the_refresh():
    for part in refresh.PARTS:
        steps = statusstep.of("refresh: weekly run failed: %s: SomeError: no answer" % part)
        assert steps[0] == (DEV, "awb refresh --part %s" % part)


def test_a_red_check_names_its_id_and_a_command_and_no_path_of_the_host():
    """Replaces test_a_red_check_names_the_path_of_its_result (U-3 of the review of 2026-11-28): the step of a red
    check is `awb build wait C-NNN`, ids only; the path of the result was a path of the host on the board."""
    line = "build: B-003 red: suite, check C-426 red: tests lost, check C-427 red: protected path; live eb928d2"
    assert statusstep.of(line) == [(DEV, "awb build wait C-426"), (DEV, "awb build wait C-427")]
    assert statusstep.lines(line, "  ") == ["  step (development): awb build wait C-426",
                                            "  step (development): awb build wait C-427"]
    assert not any("/" in what for _, what in statusstep.of(line))


BOARD = {"generated_at": "2026-11-28T18:10:00+00:00",
         "summary": {"projects": 1, "current": 1, "lagging": 0, "without_status": 0},
         "wipe": "wipe: not measured yet", "recheck": "recheck: read 2026-11-21 45 undecided; 50 for the owner",
         "build": "build: check C-426 red: tests lost; live eb928d2, main eb928d2, 0 not deployed",
         "projects": [{"code": "tcp-q7m4", "kind": "project", "customer": "CUST-Q7M4", "goal": "a move",
                       "created": "2026-11-01",
                       "status": {"summary": "at work", "next": "the test", "behind": 0, "as_of": None},
                       "open_items": 0, "live_resources": 0, "waiting_on": {"items": [], "total": 0},
                       "open": {"items": [], "total": 0},
                       "deliverables": {"status": "available", "counts": {"missing": 163, "unreadable": 1}}}]}


def test_awb_board_show_prints_the_step_under_each_line():
    """Replaces test_the_board_prints_the_step_under_each_line (U-3 of the review of 2026-11-28): the steps are what
    `awb board show` prints (`markdown(board, steps=True)`), the step of a red check is a command with its id."""
    md = board.markdown(BOARD, steps=True).splitlines()
    assert md[md.index("wipe: not measured yet") + 1] == "  step (development): awb refresh --part wipe"
    assert md[md.index(BOARD["recheck"]) + 1].startswith("  step (desk): awb kb recheck-run --dry-run")
    assert md[md.index(BOARD["build"]) + 1] == "  step (development): awb build wait C-426"
    assert md[md.index("- Deliverables: 163 missing, 1 unreadable") + 1] == (
        "  - step (project session): awb review status")


def test_the_board_file_for_management_carries_no_step_line(tmp_path):
    md, page = board.write(BOARD, tmp_path)
    for text in (md.read_text(encoding="utf-8"), page.read_text(encoding="utf-8"), board.markdown(BOARD)):
        assert "step (" not in text and "awb refresh" not in text and "awb build wait" not in text
        assert "wipe: not measured yet" in text


def test_a_line_whose_step_is_not_his_leaves_his_list_and_stays_on_the_dev_view(monkeypatch):
    refresh_item = ownerwait.Item("refresh", "weekly run failed: dataset: the part could not be completed", "")
    dataset_item = ownerwait.Item("dataset", "weekly publish failed: put: no answer", "")
    for name in ("open_items",):
        monkeypatch.setattr(ownerwait, name, lambda p: ([], 0))
    for name in ("queue_items", "export_items", "build_items", "dataset_items", "refresh_items", "report_items",
                 "lab_run_items", "tenant_mode_items", "winlab_items", "winlab_ending_items", "winlab_online_items"):
        monkeypatch.setattr(ownerwait, name, lambda *a, **k: [])
    monkeypatch.setattr(ownerwait, "refresh_items", lambda *a, **k: [refresh_item, dataset_item])
    from awb import devask, projects

    monkeypatch.setattr(devask, "status_items", lambda p, view: [])
    monkeypatch.setattr(projects, "held_notes", lambda p: [])
    monkeypatch.setattr(projects, "note_commits", lambda: set())
    mine, _ = ownerwait.collect(object())
    assert mine == [dataset_item]
    dev, _ = ownerwait.collect(object(), view="dev")
    assert dev == [refresh_item]
    assert ownerwait.render(dev, 0)[1:] == [
        "refresh: weekly run failed: dataset: the part could not be completed",
        "    step (development): awb refresh --part dataset",
        "    step (development): journalctl -u awb-refresh-weekly.service -n 50"]


def test_the_hosts_note_carries_its_step_and_leaves_the_decisions_view(monkeypatch):
    monkeypatch.setattr(ownerwait, "doc_host_lines", lambda: ["3 hosts added on the host, not in the repository"])
    monkeypatch.setattr(ownerwait, "_publish_notes", lambda *a: [])
    monkeypatch.setattr(ownerwait, "_ux_lines", lambda *a: [])
    assert ownerwait.notes(view="decisions") == []
    assert ownerwait.notes(view="dev") == ownerwait.notes() == ["3 hosts added on the host, not in the repository"]
    shown = ownerwait.render([], 0, ownerwait.notes(view="dev"))
    assert shown[-1].startswith("    step (development): awb doc hosts lists them")


def test_notes_for_a_view_calls_notes_without_arguments(monkeypatch):
    """`awb owner status` reads its notes through `notes_for`, which calls `notes()` plain: a caller that replaces
    `notes` with a function of no argument keeps working."""
    hosts = "3 hosts added on the host, not in the repository"
    monkeypatch.setattr(ownerwait, "doc_host_lines", lambda: [hosts])
    monkeypatch.setattr(ownerwait, "notes", lambda: ["dataset tcp-facts-2026-11-23: 1 added, 0 amended, 0 retired", hosts])
    assert ownerwait.notes_for("decisions") == ["dataset tcp-facts-2026-11-23: 1 added, 0 amended, 0 retired"]
    assert ownerwait.notes_for("dev")[-1] == hosts and ownerwait.notes_for("all")[-1] == hosts
