"""The service demand heatmap reaches the owner console (2026-12-06): the owner's timer reads the demand file of
awb kb demand --write, the status carries it in its own checked field and the page draws one row per service. Every
row is invented."""
from __future__ import annotations

import datetime
import json
import os
import time

from awb import demand, status_shape
from awb.tcp import owner
from awb.tcp.web import owner_actions


def _write(target, services):
    today = datetime.date(2026, 12, 6)
    weeks = demand.week_keys(today, 3)
    v = {"today": today.isoformat(), "weeks": weeks, "classes": {"hot": 1, "warm": 0, "cold": 0, "on-request": 1},
         "services": services(weeks), "generated": "2026-12-06T16:45:00Z"}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(v), encoding="utf-8")
    return weeks


def _rows(weeks):
    return [{"service": "ecs", "class": "hot", "total": 7, "last": weeks[-1],
             "weeks": {weeks[0]: {"ledger": 2, "total": 2}, weeks[-1]: {"lab": 5, "total": 5}}},
            {"service": "mrs", "class": "on-request", "total": 0, "last": "", "weeks": {}}]


def test_the_status_carries_one_count_per_week_for_each_service(home, monkeypatch):
    target = demand.path(home)
    weeks = _write(target, _rows)
    view = owner.demand(home)
    assert view["readable"] is True and view["weeks"] == weeks
    assert view["services"][0] == {"service": "ecs", "class": "hot", "total": 7, "last": weeks[-1],
                                   "cells": [2, 0, 5]}
    assert view["services"][1]["cells"] == [0, 0, 0]
    status_shape.validate_extras({"demand": view})
    status = {"written": "2026-12-06T15:00:00Z", "vault": {}, "keys": {}, "deployed": {}, "page": {}, "demand": view}
    assert owner_actions.answer("/api/owner/state", status, 0.0)[1]["demand"] == view
    assert owner_actions.answer("/api/owner/state", dict(status, demand={"readable": False}), 0.0)[1]["demand"] \
        == {"readable": False}


def test_a_stale_or_broken_file_is_unreadable_and_a_text_in_a_row_is_refused(home):
    target = demand.path(home)
    assert owner.demand(home) == {"readable": False}
    _write(target, _rows)
    old = time.time() - (demand.STALE_DAYS + 1) * 86400
    os.utime(target, (old, old))
    assert owner.demand(home) == {"readable": False}
    target.write_text("{", encoding="utf-8")
    assert owner.demand(home) == {"readable": False}
    _write(target, _rows)
    view = owner.demand(home)
    for broken in (dict(view["services"][0], service="A Name"), dict(view["services"][0], cells=[1])):
        try:
            status_shape.validate_extras({"demand": dict(view, services=[broken])})
        except status_shape.StatusError:
            continue
        raise AssertionError("a row out of its shape passed")


def test_the_page_draws_the_heatmap_from_the_status_field():
    page = open(owner_actions.__file__.rsplit("/", 1)[0] + "/owner.html", encoding="utf-8").read()
    assert "showDemand(s.demand" in page and 'id="demand"' in page and "Service demand" in page
