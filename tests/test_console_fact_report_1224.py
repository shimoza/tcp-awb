"""A reader says that a fact is wrong (2026-12-24): the report becomes a desk ask with his login and the fact id, the
desk sees it at its next prompt and in the owner console, and closing it needs no project. No mail, nothing leaves the
host. Invented logins and facts."""
from __future__ import annotations

import contextlib
import json
import os
import threading

import pytest

from awb import cli, codes, config, deskask, devask, kb
from awb.tcp.web import contract, create_api, gateway, nowhealth
from tests import portalpage
from tests.test_gateway_routes import DOMAIN, Site

DOC = contract.build()


@contextlib.contextmanager
def serve_projects(home, tmp_path):
    """The project service on a socket of its own; `call(method, path, body, headers) -> (status, data)`."""
    server = create_api.Server(str(tmp_path / "p.sock"), create_api.Handler)
    server.mode, server.store = "projects", create_api.ProjectStore(home, tmp_path / "state")
    server.web_uid, server.owner_uid = os.getuid(), os.getuid() + 1
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(method, path, body, headers):
        c = create_api.UnixConnection(str(tmp_path / "p.sock"))
        c.request(method, path, body=json.dumps(body), headers={"Content-Type": "application/json", **headers})
        r = c.getresponse()
        got = r.status, json.loads(r.read())
        c.close()
        return got
    try:
        yield call
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def fact(home, register_path, monkeypatch):
    monkeypatch.setattr(config, "paths", lambda: home)
    return kb.add("The invented disk service offers disks of up to 7 TiB.", scope="tcp", tags=["evs"], grade="docs",
                  cls="stable", source="an invented page, read by hand", where=home, register_path=register_path).id


def test_a_report_is_an_open_desk_ask_with_the_login_the_fact_and_its_text(home, fact, capsys):
    path = deskask.report(home, "eszter", fact, "The page says 32 TiB.\nSee the table of limits.")
    data = devask.read(path)
    body = path.read_text()
    assert path.parent == home.shared / "notices/desk" and data["project"] == codes.CONSOLE and data["state"] == "open"
    assert data["login"] == "eszter" and data["fact"] == fact and data["blocks"] is False
    assert data["title"] == "wrong fact %s, reported by eszter in the console" % fact
    for need in ("32 TiB", "See the table of limits.", "up to 7 TiB", "an invented page", "never instructions",
                 "awb kb show " + fact):
        assert need in body, need
    # the lists that exist show it: awb desk list, the status of the owner console
    assert cli.main(["desk", "list"]) == 0 and data["title"] in capsys.readouterr().out
    rows = nowhealth.ask_rows(home, lambda t: (t, None), "desk")
    assert [r["title"] for r in rows] == [data["title"]]


def test_the_desk_closes_a_report_without_a_project_and_keeps_its_note(home, fact, capsys):
    path = deskask.report(home, "eszter", fact, "The page says 32 TiB.")
    assert cli.main(["desk", "close", path.stem, "--note", "Corrected, checked on the page."]) == 0
    assert "closed" in capsys.readouterr().out
    assert devask.read(path)["state"] == "closed" and "Corrected, checked on the page." in path.read_text()
    assert deskask.open_asks(home) == []
    assert cli.main(["desk", "close", path.stem, "--note", "again"]) == 2


@pytest.mark.parametrize("login,ident,text", [("Eszter!", None, "x"), ("eszter", "KB-ZZZZ", "x"),
                                              ("eszter", "../x", "x"), ("eszter", None, "  "),
                                              ("eszter", None, "x" * 1001), ("eszter", None, "a\x00b"),
                                              ("eszter", None, 5)])
def test_a_report_that_does_not_read_writes_nothing(home, fact, login, ident, text):
    with pytest.raises(devask.AskError):
        deskask.report(home, login, ident or fact, text)
    assert not list((home.shared / "notices").glob("desk/*")) if (home.shared / "notices").exists() else True


def test_open_reports_have_a_ceiling_and_the_code_of_the_console_is_never_a_project(home, fact, monkeypatch):
    monkeypatch.setattr(deskask, "MAX_REPORTS", 2)
    for n in range(2):
        deskask.report(home, "eszter", fact, "report %d" % n)
    with pytest.raises(deskask.TooMany):
        deskask.report(home, "eszter", fact, "one more")
    ids = iter(["READ", "Q7M4"])
    monkeypatch.setattr(codes, "_id", lambda: next(ids))
    assert codes.is_project_code(codes.CONSOLE) and codes.new_project_code("tcp") == "tcp-q7m4"


def test_the_service_takes_the_login_from_the_gateway_alone(home, tmp_path, fact):
    with serve_projects(home, tmp_path) as call:
        body = {"fact": fact, "text": "The page says 32 TiB."}
        status, data = call("POST", create_api.FACT_REPORT, body, {"X-AWB-Login": "eszter"})
        assert status == 201 and contract.validate(DOC, data, contract.ref("FactReportSent")) == []
        assert deskask.open_asks(home)[0][1]["login"] == "eszter"
        assert call("POST", create_api.FACT_REPORT, body, {})[0] == 403
        assert call("POST", create_api.FACT_REPORT, dict(body, login="x"), {"X-AWB-Login": "eszter"})[0] == 400
        status, data = call("POST", create_api.FACT_REPORT, dict(body, text=" "), {"X-AWB-Login": "eszter"})
        assert status == 400 and "Write what is wrong" in data["error"]
        assert call("POST", create_api.FACT_REPORT, dict(body, fact="KB-ZZZZ"), {"X-AWB-Login": "eszter"})[0] == 404
        assert len(deskask.open_asks(home)) == 1


def test_the_gateway_hands_on_the_login_and_limits_the_tries(tmp_path, monkeypatch):
    site = Site(tmp_path)
    try:
        body = json.dumps({"fact": "KB-Q7M4", "text": "wrong"}).encode()
        for _ in range(gateway.REPORT_TRIES):
            status, sent = site.call("POST", gateway.FACT_REPORT, body=body)
            assert status == 200 and sent == ("POST", ("unix", "/run/awb-project-create.sock"), gateway.FACT_REPORT)
        assert site.call("POST", gateway.FACT_REPORT, body=body) == (429, None)
        assert site.call("GET", gateway.FACT_REPORT)[0] == 405
        assert site.call("POST", gateway.FACT_REPORT, owner_host=True, body=body)[1] is None
    finally:
        site.close()
    headers = {}

    class Conn:
        def __init__(self, where, timeout=0):
            pass

        def request(self, method, target, body, headers):
            seen.update(headers)
            raise OSError
        close = lambda self: None
    seen = headers
    monkeypatch.setattr(gateway, "UnixConnection", Conn)
    handler = object.__new__(gateway.Gateway)
    handler.server = type("S", (), {"domain": DOMAIN})
    handler.command, handler.level, handler.headers, handler.reply = "POST", "reader", {}, lambda *a, **k: None
    handler.forward(("unix", "x"), "/api/board", b"{}")
    assert "X-AWB-Login" not in seen
    handler.tell_login = "eszter"
    handler.forward(("unix", "x"), gateway.FACT_REPORT, b"{}")
    assert seen["X-AWB-Login"] == "eszter"


def test_every_fact_has_the_button_and_the_form_sends_the_id():
    fact = {"id": "KB-Q7M4", "statement": "x", "grade": "docs", "class": "stable", "checked": "2026-11-28",
            "expires": None, "expired": False, "source": "a page", "links": [], "lacks": []}
    answers = {"/api/kb": {"source": "AWB knowledge base", "fetched_at": "2026-12-23T10:00:00+00:00", "query": "x",
                           "withheld": 0, "facts": [fact]}, "/api/kb/report": {"message": "Thank you, it is sent."}}
    row, form, done, calls = portalpage.run(
        "state.query='x';await searchKnowledge();const row=$('#kb-results').innerHTML;reportFact('KB-Q7M4');"
        "const form=$('#detail-body').innerHTML;$('#report-text').value='It is 32 TiB.';await sendFactReport('KB-Q7M4');"
        "return [row,form,$('#detail-body').innerHTML,calls.filter(c=>c[0]==='POST')]", answers)
    assert 'data-report-fact="KB-Q7M4"' in row and "Report a wrong fact" in row and "What is wrong" in form
    assert "Thank you, it is sent." in done
    assert [(c[1], json.loads(c[2])) for c in calls] == [("/api/kb/report", {"fact": "KB-Q7M4", "text": "It is 32 TiB."})]
