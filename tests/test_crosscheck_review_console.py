"""The review of the cross-check candidates on the owner console (awb/tcp/web/crosscheck_review.py): the rows carry
codes only, the line of a candidate with its flagged words comes per row through the owner-authenticated API alone
(no-store, never in the owner status), Apply confirms the ticked rows through the confirm path and refuses every
other listed row, a refused row becomes a standing exception the next run drops, and the owner's decision survives
a run that was going on meanwhile. Names from tests/fixtures.py only; the model is a function of the test."""
from __future__ import annotations

import json
import os
import re
import socket
import threading
from pathlib import Path

import pytest

from awb import config, crosscheck as cc, register
from awb.tcp import owner
from awb.tcp.web import contract, crosscheck_review as xr, gateway, materials_api
from tests import fixtures as fx
from tests.test_web_owner_api import OWNER, owner_headers, site  # noqa: F401  (the gateway with its two hosts)

ROOT = Path(__file__).resolve().parent.parent
CUST = fx.CUSTOMER_CODE
PERSON = fx.PLANTED_PERSON
COMPANY = fx.PLANTED_CANDIDATE
HARMLESS = "Wartungsfenster Nord"       # an invented harmless term the stand-in model flags as a company


def _copy(p: config.Paths, name: str, text: str) -> Path:
    d = p.outbox / CUST
    d.mkdir(parents=True, exist_ok=True)
    f = d / name
    f.write_text(text, encoding="utf-8")
    return f


def _finder(*pairs):
    """A stand-in for the second model: every line that carries one of the words, with its kind."""
    def send(system, user, cwd):
        out = []
        for line in user.split("\n"):
            n, _, body = line.partition("| ")
            for words, kind in pairs:
                if words in body:
                    out.append(json.dumps({"line": int(n), "kind": kind, "text": words}))
        return cc.Answer("\n".join(out) or "NONE", tokens=10)
    return send


FINDER = _finder((PERSON, "person"), (COMPANY, "company"), (HARMLESS, "company"))


@pytest.fixture
def found(home, monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    _copy(home, "F-AB2C.md", "# Call notes\n\nThe contact is %s.\nThe window is the %s of the plant.\n" % (
        PERSON, HARMLESS))
    res = cc.run(home, sender=FINDER)
    assert res.new == 2
    return {r[7]: r[0] for r in cc.findings(home)}


class Service:
    """The materials service's handler on a socket of its own, the peer check passing for this uid."""

    def __init__(self, home, root):
        self.path = str(root / "materials.sock")
        self.srv = materials_api.Server("", materials_api.Handler, bind_and_activate=False)
        self.srv.socket.close()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(self.path)
        sock.listen(8)
        self.srv.socket = sock
        self.srv.web_uid, self.srv.read_uids = os.getuid(), set()
        self.srv.store = type("Store", (), {"p": home})()
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def call(self, path, method="GET", body=None, level="owner"):
        c = gateway.UnixConnection(self.path, timeout=20)
        headers = {"X-AWB-Level": level}
        if body is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(body).encode()
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        out = (r.status, dict(r.getheaders()), r.read())
        c.close()
        return out

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def service(home, found, tmp_path):
    s = Service(home, tmp_path)
    yield s
    s.close()


def _no_value(text: str, where: str) -> None:
    fx.assert_no_fixture_name(text, where)
    for word in PERSON.split() + HARMLESS.split():
        assert word not in text, where


def test_the_rows_carry_codes_only_and_the_line_comes_per_row_to_the_owner_alone(home, found, service):
    status, headers, raw = service.call(xr.ROWS)
    assert status == 200 and "no-store" in headers["Cache-Control"]
    d = json.loads(raw)
    assert [r["id"] for r in d["rows"]] == [found["person"], found["company"]] and d["count"] == 2
    assert d["counts"] == {"candidate": 2, "confirmed": 0, "pattern": 0, "refused": 0, "exceptions": 0}
    assert d["rows"][0] == {"id": found["person"], "found": d["rows"][0]["found"], "code": CUST, "file": "F-AB2C.md",
                            "line": 3, "start": 16, "end": 15 + len(PERSON), "kind": "person",
                            "model": d["rows"][0]["model"]}
    _no_value(raw.decode(), "the rows")
    status, headers, raw = service.call(xr.LINE + "?id=" + found["person"])
    assert status == 200 and "no-store" in headers["Cache-Control"]
    assert json.loads(raw) == {"id": found["person"], "before": "The contact is ", "words": PERSON, "after": "."}
    assert service.call(xr.LINE + "?id=XC-9999")[0] == 404
    assert service.call(xr.LINE + "?id=nothing")[0] == 400
    for path in (xr.ROWS, xr.LINE + "?id=" + found["person"]):
        assert service.call(path, level="reader")[0] == 403
    assert service.call(xr.APPLY, "POST", {"refuse": [found["person"]]}, level="reader")[0] == 403
    assert cc.findings(home)[0][9] == cc.CANDIDATE


def test_a_long_line_is_cut_around_the_words(home, found):
    f = home.outbox / CUST / "F-AB2D.md"
    f.write_text("x" * 400 + " %s " % PERSON + "y" * 400 + "\n", encoding="utf-8")
    cc.run(home, sender=FINDER)
    row = next(r for r in cc.findings(home) if r[3] == "F-AB2D.md")
    v = xr.Review(home).line(row[0])
    assert v["words"] == PERSON and v["before"].startswith("...") and v["after"].endswith("...")
    assert len(v["before"]) == xr.AROUND + 3 + 0 and len(v["after"]) == xr.AROUND + 3


def test_apply_confirms_the_ticked_rows_and_refuses_the_rest_as_exceptions(home, found, service):
    before = register.load(home.register)
    status, headers, raw = service.call(xr.APPLY, "POST", {"confirm": [found["person"]],
                                                          "refuse": [found["company"]]})
    assert status == 200 and "no-store" in headers["Cache-Control"]
    a = json.loads(raw)
    assert (a["confirmed"], a["exceptions"], a["refused"], a["held"]) == (1, 1, 1, 0)
    assert [r["id"] for r in a["results"]] == [found["person"], found["company"]]
    _no_value(raw.decode(), "the answer of apply")
    new = [e for e in register.load(home.register) if e not in before]
    assert [(e.kind, e.form) for e in new] == [("PERS", PERSON)]
    assert {r[0]: r[9] for r in cc.findings(home)} == {found["person"]: cc.CONFIRMED, found["company"]: cc.REFUSED}
    d = json.loads(service.call(xr.ROWS)[2])
    assert d["rows"] == [] and d["count"] == 0 and d["counts"]["exceptions"] == 1
    assert d["last"] == {"confirmed": 1, "exceptions": 1, "refused": 1, "held": 0}
    # the state files carry the digest of the refused words, never the words
    state = "".join(f.read_text(encoding="utf-8") for f in sorted(cc.folder(home).iterdir()))
    _no_value(state, "the state files")
    assert cc.digest(HARMLESS) in state
    # a decided row is not decided twice
    again = json.loads(service.call(xr.APPLY, "POST", {"refuse": [found["person"]]})[2])
    assert again["results"] == [{"id": found["person"], "outcome": "already confirmed"}] and again["held"] == 1


def test_a_refused_word_is_not_reported_by_the_next_run(home, found):
    xr.Review(home).apply({"confirm": [], "refuse": [found["company"]]})
    # the copy changes (a redo writes it again), the words move to another line and another file has them too,
    # in another case and spacing: the run sends both copies and logs neither
    _copy(home, "F-AB2C.md", "# Call notes\n\nNew first line.\nThe window is the %s of the plant.\n" % HARMLESS)
    _copy(home, "F-AB2E.md", "Again the %s.\n" % HARMLESS.upper().replace(" ", "  "))
    send = _finder((HARMLESS, "company"), (HARMLESS.upper().replace(" ", "  "), "company"))
    res = cc.run(home, sender=send)
    assert (res.files, res.new, res.excepted) == (2, 0, 2)
    assert "2 dropped as a standing exception" in cc.run_line(res)
    assert [r[9] for r in cc.findings(home)] == [cc.CANDIDATE, cc.REFUSED]
    # a word that is not excepted is still found
    _copy(home, "F-AB2F.md", "The partner is %s.\n" % COMPANY)
    assert cc.run(home, sender=FINDER).new == 1


def test_a_refusal_of_a_changed_copy_makes_no_exception(home, found):
    _copy(home, "F-AB2C.md", "All of it is new now.\n")
    out = cc.decide(home, [found["company"]], accept=False)
    assert out == [(found["company"], cc.REFUSED_PLAIN)] and cc.exceptions(home) == set()


def test_a_decision_during_a_run_stays(home, found):
    """The nightly run holds the rows in memory and saves after every copy: a decision made meanwhile wins."""
    _copy(home, "F-AB2G.md", "The partner is %s.\n" % COMPANY)

    def send(system, user, cwd):
        cc.decide(home, [found["company"]], accept=False)       # the owner clicks Apply while the run reads
        return FINDER(system, user, cwd)

    res = cc.run(home, sender=send)
    assert res.new == 1
    assert {r[0]: r[9] for r in cc.findings(home)}[found["company"]] == cc.REFUSED


def test_a_decision_is_checked_and_confirm_is_the_owners(home, found, monkeypatch):
    review = xr.Review(home)
    for bad in ({"confirm": ["x"]}, {"confirm": [found["person"]], "refuse": [found["person"]]}, {},
                {"refuse": [found["person"]], "all": True}, ["XC-0001"]):
        with pytest.raises(xr.Refused) as err:
            review.apply(bad)
        assert err.value.status == 400
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(xr.Refused) as err:
        review.apply({"confirm": [found["person"]], "refuse": [found["company"]]})
    assert err.value.status == 403
    assert {r[9] for r in cc.findings(home)} == {cc.CANDIDATE}


def test_the_owner_status_never_carries_a_value(home, found):
    xr.Review(home).apply({"confirm": [found["person"]], "refuse": [found["company"]]})
    _no_value(json.dumps(owner.collect(home)), "the owner status")


def test_only_the_owner_level_reaches_the_review(site):
    reader = {"Cookie": "__Host-awb-session=" + site.reader_session(), "Content-Type": "application/json",
              "Origin": "https://awb.example.test", "Sec-Fetch-Site": "same-origin"}
    for method, path in (("GET", xr.ROWS), ("GET", xr.LINE + "?id=XC-0001"), ("POST", xr.APPLY)):
        body = b'{"refuse":["XC-0001"]}' if method == "POST" else None
        assert site.request(path, method, headers=reader, body=body)[0] == 404
        assert site.request(path, method, host=OWNER, headers=reader, body=body)[0] != 200
    assert site.unix["materials"].calls == []
    token = site.owner_session()
    # an Apply without the CSRF of the session never reaches the service
    assert site.request(xr.APPLY, "POST", host=OWNER, headers=owner_headers(site, token),
                        body=b'{"refuse":["XC-0001"]}')[0] == 403
    assert site.unix["materials"].calls == []
    assert site.request(xr.LINE + "?id=XC-0001", host=OWNER, headers=owner_headers(site, token))[0] == 200
    assert site.request(xr.APPLY, "POST", host=OWNER, headers=owner_headers(site, token, post=True),
                        body=b'{"refuse":["XC-0001"]}')[0] == 200
    calls = site.unix["materials"].calls
    assert [(c[0], c[1]) for c in calls] == [("GET", xr.LINE + "?id=XC-0001"), ("POST", xr.APPLY)]
    assert all(c[2].get("X-AWB-Level") == "owner" for c in calls)


def test_the_gateway_routes_and_the_contract_name_the_three_routes():
    assert gateway.owner_route_of("GET", xr.ROWS) == ("materials_socket", False)
    assert gateway.owner_route_of("GET", xr.LINE) == ("materials_socket", True)
    assert gateway.owner_route_of("POST", xr.APPLY) == ("materials_socket", False)
    assert gateway.owner_route_of("POST", xr.ROWS) is None
    assert xr.ROWS not in gateway.OWNER_ACTIONS and gateway.OWNER_POSTS == ("/api/owner/publish",)
    ops = {(m.upper(), p) for m, p, _ in contract.operations(contract.build())}
    assert {("GET", xr.ROWS), ("GET", xr.LINE), ("POST", xr.APPLY)} <= ops


def test_the_owner_page_ticks_live_data_applies_and_keeps_no_line():
    page = (ROOT / "awb" / "tcp" / "web" / "owner.html").read_text(encoding="utf-8")
    assert "/api/owner/crosscheck/line?id=" in page and "/api/owner/crosscheck/apply" in page
    assert "confirm:ticked,refuse:rest" in page and ">Live customer data<" in page and ">Apply<" in page
    assert 'a.confirmed+" confirmed, "+a.exceptions+" exceptions"' in page
    for store in ("localStorage", "sessionStorage", "indexedDB", "caches."):
        assert store not in page


def test_the_name_review_tile_counts_the_open_candidates():
    from tests import test_owner_console_rail as rail

    answers = {"/api/owner/state": rail.STATE, "/api/owner/items": rail.ITEMS, "/api/health": rail.HEALTH,
               "/api/owner/wipe-review": {"rows": [], "groups": [], "results": [], "running": False},
               "/api/owner/crosscheck": {"rows": [{"id": "XC-0001", "found": "2026-12-06", "code": CUST,
                                                   "file": "F-AB2C.md", "line": 3, "start": 1, "end": 4,
                                                   "kind": "person", "model": "m"}] * 3,
                                         "count": 3, "counts": {"exceptions": 1}, "last": None},
               "/api/owner/crosscheck/line": {"id": "XC-0001", "before": "", "words": "Abcd", "after": ""}}
    out = rail.run("", [], answers)
    tile = next(t for t in out["tiles"] if t["href"] == "#names")
    assert re.search(r"\b12\b", tile["text"]) and "9 wipe, 3 cross-check" in tile["text"]
    assert out["counts"]["names"] == "12"


def test_the_materials_unit_may_write_the_folder_and_setup_makes_it_group_writable():
    unit = (ROOT / "seal" / "web" / "awb-materials.service").read_text(encoding="utf-8")
    assert "ReadWritePaths=@VAULT@ -@SHARED@/crosscheck\n" in unit
    setup = (ROOT / "seal" / "setup.sh").read_text(encoding="utf-8")
    assert 'run install -d -o "$WORK_USER" -g "$WORK_GROUP" -m 2770 "$work_home/tcp-shared/crosscheck"' in setup
    assert setup.count("    owner_waits_folder\n    crosscheck_folder\n") == 2
