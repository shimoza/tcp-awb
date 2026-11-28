"""UX review 2026-11-28, the console side of item 6 (the owner's word of 2026-11-28: every change also shows in the
web console): `GET /api/board` carries the steps of its lines and the console page prints them under the build line.
"""
from __future__ import annotations

from pathlib import Path

from awb import statusstep
from awb.tcp import board
from awb.tcp.web import contract
from awb.tcp.web import projects_api as api
from tests.test_board import fixture

PORTAL = Path(__file__).resolve().parents[1] / "awb" / "tcp" / "web" / "portal.html"


def test_the_board_answer_names_the_step_of_a_red_check_by_its_id_and_of_missing_review_records(monkeypatch, tmp_path):
    """Replaces test_the_board_answer_names_the_step_of_a_red_check_and_of_missing_review_records (U-3 of the review
    of 2026-11-28): the step of a red check is a command with the id of the check; no value of `steps` is a path."""
    line = "build: check C-426 red: tests lost; live eb928d2, main eb928d2, 0 not deployed"
    monkeypatch.setattr(board, "build_line", lambda p: line)
    t = fixture()
    try:
        monkeypatch.setattr(api, "review_rows", lambda root: [{"state": "missing"}, {"state": "missing"}])
        data = api.board(t.paths)
        code = data["projects"][0]["code"]
        assert data["steps"] == [
            {"about": "build", "who": statusstep.DEVELOPMENT, "what": "awb build wait C-426"},
            {"about": code, "who": statusstep.PROJECT, "what": "awb review status"}]
        assert not any("/" in s["what"] for s in data["steps"])
        assert contract.validate(contract.build(), data, contract.ref("Board")) == []
    finally:
        t.tearDown()


def test_a_board_without_a_line_that_needs_a_step_has_no_steps(monkeypatch):
    monkeypatch.setattr(board, "build_line", lambda p: "build: B-001 done 11:40; live eb928d2, main eb928d2, 0 not deployed")
    t = fixture()
    try:
        data = api.board(t.paths)
        assert data["steps"] == []
        assert contract.validate(contract.build(), data, contract.ref("Board")) == []
    finally:
        t.tearDown()


def test_a_step_of_another_shape_is_refused_by_the_contract(monkeypatch):
    monkeypatch.setattr(board, "build_line", lambda p: "build: no task yet; live eb928d2, main eb928d2, 0 not deployed")
    t = fixture()
    try:
        data = api.board(t.paths)
    finally:
        t.tearDown()
    data["steps"] = [{"about": "build", "who": "somebody", "what": "x"}]
    assert contract.validate(contract.build(), data, contract.ref("Board")) != []


def test_the_console_page_prints_the_steps_under_the_build_line():
    page = PORTAL.read_text(encoding="utf-8")
    assert "data.steps" in page and "step (${esc(s.who)}): ${esc(s.what)}" in page
    assert "s.about==='build'" in page
