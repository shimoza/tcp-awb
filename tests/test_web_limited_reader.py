"""C2 of the security review of 2026-12-22: a reader limited to some projects gets nothing of another project in any
list, a key nobody allowed is hidden, a reader without a list keeps the whole answer. The answers are the examples of
the contract, widened with another project."""
from __future__ import annotations

import copy
import json

import pytest

from awb.tcp.web import contract, gateway
from tests.test_web_readers import MINE, OTHER, Projects, call, site  # noqa: F401

MARK = "tcp-9zzz"


def _board():
    b = copy.deepcopy(contract.P_BOARD)
    row = b["projects"][0]
    b["projects"] = [dict(copy.deepcopy(row), code=c) for c in (MINE, OTHER)]
    b["summary"] = {"projects": 2, "current": 2, "lagging": 0, "without_status": 0}
    b["parked"] = [{"code": c, "kind": "lab", "customer": "none", "reason": "waits " + c, "since": None,
                    "board_redacted": False} for c in (MINE, OTHER)]
    b["steps"] = [{"about": c, "who": "development", "what": "awb build wait C-001 " + c} for c in ("build", MINE, OTHER)]
    b["build"] = "build: B-001 done; live 1111111, main 1111111, 0 not deployed"
    return b


def _tenants():
    d = copy.deepcopy(contract.INVENTORY)
    t = d["tenants"][0]
    res = [{"handle": "ecs-%08x" % i, "kind": "ecs", "region": t["regions"][0], "state": "ACTIVE", "size": "s3.large.2",
            "amount": None, "project": c, "project_source": "tag", "expiry": "", "created": None}
           for i, c in enumerate((MINE, OTHER, ""))]
    t["resources"] = res
    d["tenants"] = [t, dict(copy.deepcopy(t), alias="tcp-10002", name="tcp-10002", resources=res[1:])]
    d["registered_count"] = 2
    d["cost"] = {"total": 1, "by_project": [{"project": OTHER}]}
    return d


@pytest.fixture
def full(site, monkeypatch):  # noqa: F811
    answers = {"/api/board": _board(), "/api/tenants": _tenants()}

    def answer(self):
        data = json.dumps({**answers[self.path.split("?")[0]], "added_later": MARK}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    monkeypatch.setattr(Projects, "answer", answer)
    auth, server, _, _ = site
    server.tenants_port = server.projects_port
    return lambda path, login: call(server, path, auth.new_session(login))


def test_the_board_of_a_limited_reader_is_about_his_projects_alone(full):
    status, raw = full("/api/board", "reader1")
    d = json.loads(raw)
    assert status == 200 and OTHER.encode() not in raw and MARK.encode() not in raw
    assert d["summary"]["projects"] == 1 and d["build"] == "" and d["limited"] is True
    assert [r["code"] for r in d["parked"]] == [MINE] and [s["about"] for s in d["steps"]] == [MINE]
    assert contract.validate(contract.build(), d, contract.ref("Board")) == []


def test_the_tenants_of_a_limited_reader_carry_his_resources_alone(full):
    for path in ("/api/tenants", "/api/tenants?refresh=1"):
        status, raw = full(path, "reader1")
        d = json.loads(raw)
        assert status == 200 and OTHER.encode() not in raw and MARK.encode() not in raw
        assert len(d["tenants"]) == 1 and [r["project"] for r in d["tenants"][0]["resources"]] == [MINE]
        assert d["tenants"][0]["counts"]["ecs"] == 1 and d["tenants"][0]["counts"]["running"] == 1
        assert d["registered_count"] == 1 and d["cost"] is None
        assert contract.validate(contract.build(), d, contract.ref("TenantInventory")) == []


def test_a_reader_without_a_list_keeps_the_whole_answer(full):
    assert json.loads(full("/api/board", "reader2")[1]) == {**_board(), "added_later": MARK}
    assert json.loads(full("/api/tenants", "reader2")[1]) == {**_tenants(), "added_later": MARK}


def test_an_answer_of_another_shape_is_refused_and_never_sent_whole():
    for path, view in gateway.LIMITED_VIEWS.items():
        with pytest.raises((ValueError, AttributeError)):
            view({"projects": "x", "tenants": None}, frozenset([MINE]))
    assert set(gateway.LIMITED_VIEWS) == {"/api/projects", "/api/board", "/api/tenants"}


# C4 --------------------------------------------------------------------------------------------------------------


def test_a_lab_run_on_a_customer_tenant_is_listed_and_the_project_page_names_no_alias(home):
    from awb import labruns, status_shape
    from awb.tcp import ownerextra
    from awb.tcp.web import holds

    alias = "cust-prod"
    run = {"id": "run-20261223-081500-ab2c", "project": MINE, "tenant": alias, "state": "open",
           "started": "2026-12-23T08:15:00Z", "calls": 3, "created": []}
    labruns.save(home, run)
    rows = ownerextra.lab_runs(home, [])
    assert [(r["project"], r["tenant"]) for r in rows] == [(MINE, alias)]
    status_shape.validate_extras({"grants": {"readable": True, "bucket": [], "egress": []}, "kept": [],
                                  "lab_runs": rows})
    data = ownerextra.holds({"readable": True, "bucket": [{"tenant": alias, "bucket": "kit-one", "project": MINE}]}, [],
                            rows)
    assert alias not in json.dumps(data)                 # readers see the project page
    hold = data["projects"][MINE]
    assert holds.hold_ok(hold) and hold["lab_run"]["tenant"] == "customer-tenant"
