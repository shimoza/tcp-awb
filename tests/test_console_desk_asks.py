"""Console gap 3 of 2026-11-28: since the split of dev and desk asks the owner page listed the asks of
<shared>/notices/dev/ only and a reopened ask looked like a new one. Now the status file carries `desk_asks` (the
open asks of awb desk ask, the same row) and a row of an ask that came back carries `reopened`; the page shows one
table "Asks" with a Kind column and a "reopened N" mark. Temporary folders and invented codes only."""
from __future__ import annotations

import json
import time

import pytest

from awb import ownerwait, status_shape
from awb.status_shape import StatusError
from awb.tcp import owner
from awb.tcp.web import contract, nowhealth, owner_actions
from tests.test_console_now_health import run_owner_page
from tests.test_web_owner_api import status_doc

CODE, OTHER = "tcp-q7m4", "tcp-k2wd"


def ask_file(home, sub: str, name: str, title: str, created: str, blocks: bool = False, **more) -> None:
    folder = home.shared / "notices" / sub
    folder.mkdir(parents=True, exist_ok=True)
    data = dict({"project": name[11:19], "title": title, "created": created, "blocks": blocks, "state": "open"},
                **more)
    (folder / name).write_text("<!-- %s -->\n# %s\n\n## Text\n\nsome text\n" % (json.dumps(data), title))


def plant(home) -> None:
    ask_file(home, "dev", "2026-11-18-%s-1.md" % OTHER, "the import stops", "2026-11-18T08:00:00+00:00", True,
             reopened=2, reopened_at="2026-11-27T08:00:00+00:00", reopened_release=None)
    ask_file(home, "dev", "2026-11-19-%s-1.md" % CODE, "a plain ask", "2026-11-19T08:00:00+00:00")
    ask_file(home, "desk", "2026-11-17-%s-1.md" % CODE, "move the image to the lab bucket",
             "2026-11-17T08:00:00+00:00", True)
    ask_file(home, "desk", "2026-11-16-%s-1.md" % CODE, "done already", "2026-11-16T08:00:00+00:00", state="closed")


def test_the_rows_of_both_folders_and_the_count_of_an_ask_that_came_back(home):
    plant(home)
    screen = owner.summary_screen()
    dev = nowhealth.ask_rows(home, screen)
    assert [(r["code"], r.get("reopened")) for r in dev] == [(OTHER, 2), (CODE, None)]
    assert "reopened" not in dev[1]
    desk = nowhealth.ask_rows(home, screen, "desk")
    assert desk == [{"code": CODE, "file": "2026-11-17-%s-1.md" % CODE, "title": "move the image to the lab bucket",
                     "withheld": None, "created": "2026-11-17T08:00:00Z", "blocks": True}]
    status_shape.validate_lists({"dev_asks": dev, "desk_asks": desk})


def test_the_status_file_and_the_owner_state_carry_the_desk_asks(home, tmp_path, monkeypatch):
    plant(home)
    queue = tmp_path / "q" / "queue.tsv"
    queue.parent.mkdir()
    monkeypatch.setenv("AWB_WORK_QUEUE", str(queue))
    for name, value in (("daemons", {"vault": status_doc()["vault"], "keys": status_doc()["keys"]}),
                        ("deployed", status_doc()["deployed"]), ("page", status_doc()["page"]), ("ui_runs", [])):
        monkeypatch.setattr(owner, name, lambda *a, _value=value, **k: _value)
    monkeypatch.setattr(ownerwait, "page_items", lambda p: [])
    data = owner.collect(home)
    assert [a["code"] for a in data["desk_asks"]] == [CODE] and data["dev_asks"][0]["reopened"] == 2
    path = tmp_path / "status.json"
    owner.write(data, path, checker=lambda text: "passed")
    assert owner_actions.read_status(path) == data
    code, state = owner_actions.answer("/api/owner/state", data, time.time())
    assert code == 200 and state["desk_asks"] == data["desk_asks"] and state["dev_asks"] == data["dev_asks"]
    # a status file of before: no desk asks, still served
    assert owner_actions.answer("/api/owner/state", status_doc(), time.time())[1]["desk_asks"] == []
    # the name check of the whole status cannot run: the desk titles are withheld too
    owner.write(data, path, checker=lambda text: "unavailable")
    held = owner_actions.read_status(path)
    assert held["desk_asks"][0]["title"] is None and held["desk_asks"][0]["withheld"] == "unavailable"
    # within five minutes the timer reuses the desk asks of its own file
    owner.write(data, path, checker=lambda text: "passed")
    monkeypatch.setattr(nowhealth, "ask_rows", lambda *a: pytest.fail("rebuilt"))
    assert owner._desk_asks(home, path, data["lists_built"]) == data["desk_asks"]


ROW = {"code": CODE, "file": "2026-11-18-%s-1.md" % CODE, "title": "t", "withheld": None,
       "created": "2026-11-18T08:00:00Z", "blocks": False}


@pytest.mark.parametrize("change", [
    lambda s: s["desk_asks"][0].update(code="TCP-1"),
    lambda s: s["desk_asks"][0].update(kind="desk"),
    lambda s: s["desk_asks"][0].update(reopened=0),
    lambda s: s["dev_asks"][0].update(reopened=True),
    lambda s: s["dev_asks"][0].update(reopened=1000),
    lambda s: s.update(desk_asks={}),
])
def test_a_desk_ask_or_a_count_of_another_shape_is_refused(change, tmp_path):
    good = status_doc(dev_asks=[dict(ROW, reopened=3)], desk_asks=[dict(ROW)], lists_built=1)
    ownerwait.validate_status(good)
    bad = json.loads(json.dumps(good))
    change(bad)
    with pytest.raises(StatusError):
        ownerwait.validate_status(bad)
    path = tmp_path / "status.json"
    path.write_text(json.dumps(bad))
    assert owner_actions.read_status(path) is None


def test_the_page_shows_one_table_of_asks_with_the_kind_and_the_reopened_mark():
    old = "2026-11-20T08:00:00Z"
    state = {"csrf": "c", "vault": {"state": "unlocked"}, "keys": {"state": "unlocked"}, "written": old,
             "stale": False, "queue": {"rows": [], "readable": True},
             "dev_asks": [dict(ROW, title="the import stops", created="2026-11-18T08:00:00Z", reopened=2)],
             "desk_asks": [dict(ROW, title="move the image", created="2026-11-17T08:00:00Z", blocks=True)]}
    out = run_owner_page({"/api/owner/state": state, "/api/health": contract.HEALTH_ANSWER})
    assert out["askRows"] == 2
    assert out["asks"].index("desk") < out["asks"].index("move the image") < out["asks"].index("dev") \
        < out["asks"].index("the import stops") < out["asks"].index("reopened 2")
    assert "mark warn" in out["asksCls"] and "mark bad" in out["asksCls"]
    none = run_owner_page({"/api/owner/state": dict(state, dev_asks=[], desk_asks=[]),
                           "/api/health": contract.HEALTH_ANSWER})
    assert "No open ask." in none["asks"]


def test_the_contract_carries_the_desk_asks_and_the_count():
    doc = contract.build()
    schemas = doc["components"]["schemas"]
    assert "desk_asks" in schemas["OwnerState"]["properties"] and "desk_asks" not in schemas["OwnerState"]["required"]
    ask = schemas["OwnerDevAsk"]
    assert "reopened" in ask["properties"] and "reopened" not in ask["required"]
    assert contract.check(doc) == []
