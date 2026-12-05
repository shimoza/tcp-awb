"""Ask 2026-11-30-tcp-s2z5-1, the owner's word: tenant tcp-10498 takes no part in the project grants.

The key store still holds its keys (the owner and the console's inventory read it), but a session of a granted
project or of the question session gets no call, no lease and no line of the tenant list for it. The refusal names
its reason and the test tenants a project has. The API is a stand-in; every key and id here is invented.
"""
from __future__ import annotations

import os

from awb.tcp import keys, labadmin
from awb.tcp.web import contract, tenant_api
from tests.test_lr_lab_runs import (LAB, NOT_LAB, PROJECT, fake, session, svc,  # noqa: F401
                                    calls_logged_here, no_waiting, short_dir)

NEW_NAME = "tcp-10498"


def _call(svc, uid, tenant, method="GET", caller=PROJECT):
    return svc._call_socket({"op": "call", "tenant": tenant, "role": "read", "method": method, "service": "vpc",
                             "path": "/v1/{project_id}/vpcs", "project": PROJECT}, uid, caller=caller)


def test_the_tenant_is_out_by_both_of_its_names_and_the_lab_tenants_are_not():
    assert labadmin.no_grant(NOT_LAB) and labadmin.no_grant(NEW_NAME)
    assert not any(labadmin.no_grant(a) for a in labadmin.ALLOWED + ("tcp-10491", "cust-1", None, 7))
    assert not set(labadmin.NO_GRANT) & set(labadmin.ALLOWED)


def test_a_session_of_a_granted_project_gets_no_call_and_the_refusal_says_why(session):
    svc, uid = session
    for alias in (NOT_LAB, NEW_NAME):
        answer = _call(svc, uid, alias)
        assert not answer["ok"] and answer["error"] == labadmin.NO_GRANT_LINE % alias, answer
    line = labadmin.NO_GRANT_LINE % NOT_LAB
    assert line.startswith("refused: ") and "the owner's word of 2026-11-30" in line
    assert line.endswith("tcp-10491, tcp-10497 and tcp-10503") and len(line) <= 300


def test_a_session_gets_no_lease_for_it(session):
    svc, uid = session
    answer = svc._call_socket({"op": "lease", "tenant": NOT_LAB, "project": PROJECT, "minutes": 15}, uid,
                              caller=PROJECT)
    assert not answer["ok"] and answer["error"] == labadmin.NO_GRANT_LINE % NOT_LAB, answer


def test_the_question_session_gets_no_call_either(session):
    svc, uid = session
    svc._ask_project = lambda code: code == PROJECT
    answer = _call(svc, uid, NOT_LAB)
    assert not answer["ok"] and answer["error"] == labadmin.NO_GRANT_LINE % NOT_LAB, answer


def test_the_tenant_list_of_a_session_leaves_it_out_and_the_owner_and_the_console_keep_it(session):
    svc, uid = session
    seen = svc._call_socket({"op": "tenants"}, uid)
    assert seen["ok"] and NOT_LAB not in seen["tenants"] and LAB in seen["tenants"]
    own = svc._call_socket({"op": "tenants"}, os.getuid())
    assert NOT_LAB in own["tenants"] and own["tenants"][NOT_LAB]["roles"] == ["read"]
    svc._console_uid = lambda: uid
    assert NOT_LAB in svc._call_socket({"op": "tenants"}, uid)["tenants"]


def test_the_owner_and_the_console_inventory_still_read_it(session, fake):
    svc, uid = session
    own = _call(svc, os.getuid(), NOT_LAB, caller=keys._NOT_ASKED)
    assert own.get("error") != labadmin.NO_GRANT_LINE % NOT_LAB and "no part in the project grants" not in str(own)
    svc._console_uid = lambda: uid
    console = svc._call_socket({"op": "call", "tenant": NOT_LAB, "role": "read", "method": "GET", "service": "vpc",
                                "path": "/v1/{project_id}/vpcs"}, uid)
    assert "no part in the project grants" not in str(console)


def test_a_lab_tenant_of_the_session_is_not_touched_by_the_rule(session):
    svc, uid = session
    answer = _call(svc, uid, LAB)
    assert "no part in the project grants" not in str(answer)
    assert answer.get("error") == "the tenant has no read key"       # the store of this test holds none for it


def test_the_status_line_of_the_owner_marks_it(capsys):
    keys._print_summary({NOT_LAB: {"roles": ["read"], "secrets": [], "regions": ["eu-de"]},
                         LAB: {"roles": ["lab", "read"], "secrets": [], "regions": ["eu-de"], "admin": True}})
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith(LAB) and "out of the project grants" not in out[0]
    assert out[1].startswith(NOT_LAB) and out[1].endswith("out of the project grants")


def test_the_console_rows_carry_the_flag_and_both_pages_show_it():
    rows = tenant_api.named({"tenants": [{"alias": NOT_LAB}, {"alias": LAB}, {"alias": NEW_NAME}]})["tenants"]
    assert [r["project_grants"] for r in rows] == [False, True, False]
    tenant = contract.build()["components"]["schemas"]["Tenant"]
    assert tenant["properties"]["project_grants"]["type"] == "boolean"
    web = contract.REPO / "awb" / "tcp" / "web"
    assert 't.project_grants===false?t.status+", out of the project grants"' in (web / "owner.html").read_text("utf-8")
    assert "t.project_grants===false?' · out of the project grants'" in (web / "portal.html").read_text("utf-8")


def test_the_preflight_of_a_project_does_not_probe_or_list_it(home, tmp_path):
    """The source of the ask: the preflight that `awb start project` prints walked every tenant of the register and
    of the key service with the owner's own read, so tcp-10498 stood there with read and vpc lines."""
    from types import SimpleNamespace

    from awb import preflight
    from awb.tcp import tenanttags

    asked = []

    def request(sock, req, **kw):
        asked.append(req)
        if req["op"] == "tenants":
            return {"ok": True, "tenants": {a: {"roles": ["read"]} for a in (NOT_LAB, LAB)}}
        return {"ok": True, "status": 200, "data": {"quotas": {"resources": [
            {"type": t, "used": 1, "quota": 2} for t in ("floatingip", "vpc", "routetable")]}}}

    row = SimpleNamespace(code=PROJECT, kind="project", path=str(tmp_path))
    checks = tenanttags.preflight_access(home, row, preflight.Check("grant", "ok", "kind=project"),
                                         request=request, store=tmp_path / "store")
    handles = [c.handle for c in checks]
    assert LAB + "/read" in handles and LAB + "/vpc" in handles
    assert not [h for h in handles if h.startswith(NOT_LAB) or h.startswith(NEW_NAME)]
    assert not [r for r in asked if r.get("tenant") in (NOT_LAB, NEW_NAME)]
