"""Ask 2026-12-04-tcp-s2z5-2: a create whose ids sit in a list is recorded on every endpoint of its service, and a
"not recorded" create of an earlier run can be cleared by the id it made.

The project made two dedicated WAF engines with POST premium-waf /v1/{project_id}/premium-waf/instance. The answer
was 201 {"instances": [{"id": ..., "name": ...}]} (the shape below is the recorded one, the ids are invented). The
list rule knew the dedicated WAF only under the service name waf, so both engines were "not recorded" and the run end
could not delete them. The API is a stand-in function in place of labadmin._http, so no socket is used.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_creates_table import Api
from tests.test_lr_lab_runs import P_DE, fake, lab_call, run_op, session, svc  # noqa: F401

DOC = Path(__file__).resolve().parents[1] / "docs" / "lab-creates.md"
ENGINE1, ENGINE2 = "1" * 31 + "a", "2" * 31 + "b"
BASE = "/v1/%s/premium-waf/instance" % P_DE


def _answer(*ids):
    """The recorded answer of the dedicated WAF create: one row per engine, the name with a suffix of the platform."""
    return {"instances": [{"id": i, "name": "lr-waf-%s" % i[:4]} for i in ids]}


@pytest.fixture
def api(monkeypatch):
    a = Api()
    monkeypatch.setattr(labadmin, "_http", a)
    return a


@pytest.mark.parametrize("service", ["premium-waf", "waf"])
def test_s2z5_the_dedicated_waf_engine_is_recorded_on_both_endpoints(service):
    made = labadmin.creates("POST", service, BASE, {}, 201, _answer(ENGINE1), "eu-de")
    assert [(m["label"], m.get("state", "live"), m["delete"]["method"], m["delete"]["service"], m["delete"]["path"])
            for m in made] == [("%s instance" % service, "live", "DELETE", service, BASE + "/" + ENGINE1)], made


def test_s2z5_every_row_of_the_list_is_a_record_of_its_own():
    made = labadmin.creates("POST", "premium-waf", BASE, {}, 201, _answer(ENGINE1, ENGINE2), "eu-de")
    assert [m["delete"]["path"] for m in made] == [BASE + "/" + ENGINE1, BASE + "/" + ENGINE2]
    assert [m["name"] for m in made] == ["lr-waf-1111", "lr-waf-2222"]


def test_s2z5_the_family_counts_for_the_list_rule_only_where_the_family_has_it():
    """A list answer of a POST that is no known list create stays no record on the premium-waf endpoint too: a 200
    is no record, a 201 is a loud not recorded."""
    listed = _answer(ENGINE1)
    assert labadmin.creates("POST", "premium-waf", "/v1/%s/premium-waf/policy" % P_DE, {}, 200, listed, "eu-de") == []
    assert [m["state"] for m in labadmin.creates("POST", "premium-waf", "/v1/%s/premium-waf/policy" % P_DE, {}, 201,
                                                 listed, "eu-de")] == ["unrecorded"]
    assert labadmin.family("premium-waf") == "waf" and labadmin.family("rds") == "rds"


def test_s2z5_the_run_end_deletes_the_engines_made_through_premium_waf(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["instance"] = (201, _answer(ENGINE1))
    made = lab_call(svc, uid, "POST", "premium-waf", "/v1/{project_id}/premium-waf/instance", run,
                    body={"instancename": "lr-waf", "count": 1})
    assert made["created"] == ["premium-waf instance"], made
    api.live.add(BASE + "/" + ENGINE1)
    api.sent.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [], ended
    assert ended["removed"] == [{"label": "premium-waf instance", "name": "lr-waf-1111"}]
    assert [(m, p) for m, p, _h, _q, _b in api.sent if m == "DELETE"] == [("DELETE", BASE + "/" + ENGINE1)]
    assert api.live == set()


def _phantom(svc, uid, api) -> str:
    """An ended run that lists a "not recorded" create, as run-20261204-110042-rjyq did: a 201 whose ids sit in a
    list of a collection no rule reads."""
    run = run_op(svc, uid, "start")["run"]
    api.answers["gadgets"] = (201, {"gadgets": [{"id": ENGINE1}]})
    lab_call(svc, uid, "POST", "rds", "/v3/{project_id}/gadgets", run, body={"name": "lr-gadget"})
    ended = run_op(svc, uid, "end")
    assert [f["error"] for f in ended["failed"]] == ["not recorded"], ended
    return run


def test_s2z5_clear_takes_a_gone_not_recorded_create_off_the_run(session, api):
    svc, uid = session
    run = _phantom(svc, uid, api)
    left = [c for r in run_op(svc, uid, "status")["runs"] for c in r["left"]]
    assert [(c["state"], c["label"]) for c in left] == [("unrecorded", "rds gadgets")]
    api.sent.clear()
    done = run_op(svc, uid, "clear", run=run, item=str(left[0]["n"]), id=ENGINE1)
    assert done["ok"] and done["cleared"] == [{"n": left[0]["n"], "label": "rds gadgets", "id": ENGINE1}], done
    assert done["left"] == 0
    # one read, no delete
    assert [(m, p) for m, p, _h, _q, _b in api.sent] == [("GET", "/v3/%s/gadgets/%s" % (P_DE, ENGINE1))]
    assert run_op(svc, uid, "status")["runs"] == []


def test_s2z5_clear_refuses_what_is_still_there_and_deletes_nothing(session, api):
    svc, uid = session
    run = _phantom(svc, uid, api)
    n = str([c for r in run_op(svc, uid, "status")["runs"] for c in r["left"]][0]["n"])
    api.live.add("/v3/%s/gadgets/%s" % (P_DE, ENGINE1))
    api.sent.clear()
    done = run_op(svc, uid, "clear", run=run, item=n, id=ENGINE1)
    assert not done["ok"] and "still there" in done["error"], done
    assert [m for m, _p, _h, _q, _b in api.sent] == ["GET"]
    assert [c["state"] for r in run_op(svc, uid, "status")["runs"] for c in r["left"]] == ["unrecorded"]


@pytest.mark.parametrize("item, rid, word", [
    ("99", ENGINE1, "no \"not recorded\" create #99"),
    ("1", "../" + ENGINE1, "platform id"),
    ("1", "..", "platform id"),
])
def test_s2z5_clear_refuses_a_wrong_number_or_id_before_any_read(session, api, item, rid, word):
    svc, uid = session
    run = _phantom(svc, uid, api)
    api.sent.clear()
    done = run_op(svc, uid, "clear", run=run, item=item, id=rid)
    assert not done["ok"] and word in done["error"], done
    assert api.sent == []


def test_s2z5_clear_takes_only_a_run_of_the_project_on_the_tenant(session, api):
    svc, uid = session
    _phantom(svc, uid, api)
    done = run_op(svc, uid, "clear", run="run-20261204-000000-zzzz", item="1", id=ENGINE1)
    assert not done["ok"] and "no lab run of" in done["error"], done


def test_s2z5_the_docs_name_the_premium_waf_endpoint_and_clear():
    text = DOC.read_text(encoding="utf-8")
    assert ("| WAF dedicated instance (premium-waf endpoint) | `POST premium-waf /v1/{project_id}/premium-waf/instance` "
            "| `instances[].id` | yes | `DELETE /v1/{project_id}/premium-waf/instance/{id}`; after its domains |") in text
    assert "awb lab run clear N ID" in text


def test_s2z5_the_clear_command_line_reaches_the_key_service(tmp_path, monkeypatch, capsys):
    """`awb lab run clear N ID --run RUN --tenant T --project CODE` goes through the real `awb` parser to the lab run
    client (not to the recipe parser) and asks the key service with the number, the id and the named run."""
    from awb import cli, labclient

    seen = []

    def request(req, root=None):
        seen.append(req)
        return {"ok": True, "run": req["run"], "cleared": [{"n": 7, "label": "premium-waf instance",
                                                             "id": req["id"]}], "left": 1}

    monkeypatch.setattr(labclient, "_request", request)
    monkeypatch.chdir(tmp_path)
    run = "run-20261204-110042-zzzz"
    assert cli.main(["lab", "run", "clear", "7", ENGINE1, "--run", run, "--tenant", "test-10491",
                     "--project", "tcp-ab2c"]) == 0
    assert seen == [{"op": "lab_run", "action": "clear", "project": "tcp-ab2c", "tenant": "test-10491", "run": run,
                     "item": "7", "id": ENGINE1}]
    assert "cleared #7 premium-waf instance %s of run %s" % (ENGINE1, run) in capsys.readouterr().out
