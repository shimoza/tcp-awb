"""Checks that could not fail (hollow-class, 2026-12-02). Each test plants a fault in the production path a self-check
or a guard stands for and asserts the check now reports it. The dataset weekly publish: a crash of a kind the run did
not name, or a state file it cannot write, must reach the owner, not end in the journal alone. The guard selftest
(`awb hook selftest`, `awb seal check`): a browser guard that passes everything must fail it. Invented names only
(tests/fixtures.py)."""
from __future__ import annotations

import base64
import json

import pytest

from awb import browserguard, check, gate, grants, ownerwait, projects, toolguard
from awb.matcher import Matcher
from awb.tcp import dataset
from tests.test_ask_kind import granted, service  # noqa: F401  (the key service of the ask tests)
from tests.test_browser_guard import C, DEVICE, call, selected, world  # noqa: F401  (the fixture of the browser)
from tests.test_ks_fact_schedule import weekly  # noqa: F401  (the fixture of the weekly publish)


# --------------------------------------------------------------------------- the dataset weekly publish

def test_a_crash_of_the_weekly_build_of_any_kind_shows_in_owner_status(weekly, tmp_path, monkeypatch, capsys):  # noqa: F811
    home, calls, state, released = weekly

    def broken(p, **kw):
        raise KeyError("planted")

    monkeypatch.setattr(dataset, "build", broken)
    assert dataset.weekly(home) == 1
    assert json.loads(state.read_text(encoding="utf-8"))["state"] == "failed"
    items, parked = ownerwait.collect(home, tmp_path / "none.md", tmp_path / "runs")
    shown = "\n".join(ownerwait.render(items, parked))
    assert "dataset: weekly publish failed: build: KeyError" in shown
    assert "planted" not in shown                                     # the class only, never the content
    assert "failed" in capsys.readouterr().err


def test_a_weekly_publish_whose_state_cannot_be_written_does_not_end_clean(weekly, monkeypatch, capsys):  # noqa: F811
    home, calls, state, released = weekly
    monkeypatch.setattr(ownerwait, "write_dataset_state", lambda value, path=None: None)
    assert dataset.weekly(home) == 1
    assert "state" in capsys.readouterr().err


# --------------------------------------------------------------------------- the guard selftest

def test_the_guard_selftest_passes_on_the_real_guards():
    assert toolguard.selftest() == []


@pytest.mark.parametrize("plant", ["check", "page_class", "text_class"])
def test_the_guard_selftest_fails_when_the_browser_guard_passes_everything(monkeypatch, plant):
    monkeypatch.setattr(browserguard, plant, lambda *a, **k: None)
    problems = toolguard.selftest()
    assert problems and any("browser" in x or "connector" in x for x in problems), problems


# --------------------------------------------------------------------------- the browser guard (mutation sample)

def test_a_text_for_a_page_over_the_limit_is_refused_unread_even_when_clean(world):  # noqa: F811
    selected(world)
    long = "system requirements " * (browserguard.TEXT_LIMIT // 20 + 1)
    assert len(long) > browserguard.TEXT_LIMIT
    assert call(world, C + "find", {"tabId": 1, "query": long}) == browserguard.UNCHECKED_TEXT
    assert call(world, C + "find", {"tabId": 1, "query": "system requirements"}) is None


def test_a_browser_record_that_is_a_link_selects_nothing(world, tmp_path):  # noqa: F811
    planted = tmp_path / "elsewhere.json"
    planted.write_text(json.dumps({"device": DEVICE}), encoding="utf-8")
    state = browserguard.state_path(world["p"], "s-1")
    state.parent.mkdir(parents=True, exist_ok=True)
    state.symlink_to(planted)
    assert call(world, C + "navigate", {"url": "https://example.org"}) == browserguard.NOT_SELECTED


# --------------------------------------------------------------------------- the commit gate (mutation sample)

_KEY_ID = "QWERTY" + "12345ASDFG6789"                          # 20 capitals and digits, invented
_KEY_SECRET = "".join("aB3dE5fG7h"[i % 10] + "J9kL1mN3pQ"[i % 10] for i in range(20))   # 40 mixed, invented


@pytest.mark.parametrize("gap,found", [(1, True), (2, True), (5, False)])
def test_a_bare_key_pair_counts_only_within_two_lines(tmp_path, register_path, gap, found):
    f = tmp_path / "notes.md"
    f.write_text("id " + _KEY_ID + "\n" + "text\n" * (gap - 1) + "value " + _KEY_SECRET + "\n", encoding="utf-8")
    classes = {x.cls for x in gate.scan_files([f], register_path)}
    assert ("secret" in classes) is found, classes


def test_a_binary_lab_log_is_opaque_not_checked_for_secrets_only(tmp_path, register_path):
    log = tmp_path / "tcp-q7m4" / "notes" / "lab-runs" / "run-1.log"
    log.parent.mkdir(parents=True)
    log.write_bytes(b"\x00\x01\x02 lab output\n")
    assert [x.cls for x in gate.scan_files([log], register_path)] == ["opaque"]


# --------------------------------------------------------------------------- the key service (mutation sample)

def test_the_kind_ask_ends_with_the_project(home, service):  # noqa: F811
    folder = granted(home)
    token = projects.read_key_token(folder)
    assert service._kind({"op": "kind", "token": token})["kind"] == "ask"
    projects.close(home, folder.name, force=True)
    assert service._kind({"op": "kind", "token": token}) == {"ok": True, "kind": None}


def test_a_grant_the_key_service_cannot_read_reaches_nothing(home, service, monkeypatch):  # noqa: F811
    folder = granted(home, "project")
    assert service._granted(folder.name) is True

    def unreadable(p, code):
        raise OSError("planted")

    monkeypatch.setattr(grants, "reaches", unreadable)
    assert service._granted(folder.name) is False


# --------------------------------------------------------------------------- the one text screen (mutation sample)

_PEM = "-----BEGIN " + "PRI" + "VATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASC\n-----END " + "PRI" + "VATE KEY-----"


def test_the_screen_finds_a_private_key_behind_a_base64_block():
    hidden = base64.b64encode(_PEM.encode("ascii")).decode("ascii")
    assert "private-key" not in check.screen("plain words only", Matcher([])).found
    assert "private-key" in check.screen("attachment " + hidden, Matcher([])).found


def test_the_screen_finds_a_private_key_that_shows_only_in_the_normalised_text():
    split = _PEM.replace("BEGIN", "BE​GIN")               # a zero-width space the normalising drops
    assert not gate.DETECTORS["private-key"](split)
    assert "private-key" in check.screen(split, Matcher([])).found
