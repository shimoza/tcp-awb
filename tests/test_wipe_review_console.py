"""The review queue of the wipe learning loop, fast and on the owner console (the owner's word of 2026-11-29):
`accept` runs the calibration pack once for a batch, `show` reads each private report and original once, the owner
console lists the waiting rows with codes only, fetches the value of a row for that answer alone (no-store, never in
the owner state), refuses the marked rows and learns the rest in one decision; a refused row never touches the
register. Names from tests/fixtures.py only; the harmless words are invented German nouns."""
from __future__ import annotations

import http.client
import json
import os
import socket
import threading
import time

import pytest

from awb import candidates, extract, intake, wipelearn, wipelearn_show
from awb.tcp import owner
from awb.tcp.web import gateway, materials_api, wipe_review
from tests import fixtures as fx
from tests.test_web_owner_api import OWNER, owner_headers, site  # noqa: F401  (the gateway with its two hosts)

WORDS = ("Sicherung", "Wartung", "Leitung")


def _text(words) -> str:
    return "".join("Herr %s hat am Montag angerufen, wegen der Anlage %d.\n\n" % (w, n) for n, w in enumerate(words))


@pytest.fixture
def queue(home, monkeypatch):
    """Three waiting rows from two imports; the pack is a stub that counts its calls and refuses what it is told."""
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    calls: list[list[str]] = []
    refuse: set[str] = set()

    def check(values):
        calls.append(list(values))
        return {v: (v not in refuse, "new leak in pack case x" if v in refuse else "") for v in values}

    monkeypatch.setattr(wipelearn, "pack_check", check)
    for n, words in enumerate((WORDS[:2], WORDS[2:])):
        f = home.inbox / ("anruf%d.md" % n)
        f.write_text(_text(words), encoding="utf-8")
        intake.run([f], fx.CUSTOMER_CODE, home, learn=True)
    rows = [r for r in wipelearn._read_rows(wipelearn.review_file(home), 10) if r[1] == wipelearn.WAITING]
    assert len(rows) == 3
    calls.clear()
    return rows, calls, refuse


def _value(home, row):
    return wipelearn.Reports(home).value(row)


# --------------------------------------------------------------------------- speed


def test_accept_runs_the_pack_once_for_the_batch_and_refuses_only_the_word_that_leaks(home, queue):
    rows, calls, refuse = queue
    values = {r[0]: _value(home, r) for r in rows}
    refuse.add(values[rows[1][0]])
    out = wipelearn.decide(home, [r[0] for r in rows], accept=True)
    assert len(calls) == 1 and sorted(calls[0]) == sorted(values.values())
    assert out[0] == (rows[0][0], "learned (keep list)") and out[2] == (rows[2][0], "learned (keep list)")
    assert out[1] == (rows[1][0], "refused by the pack: new leak in pack case x")
    kept = {intake.keep_key(v) for v in intake.load_keep(home)}
    assert intake.keep_key(values[rows[0][0]]) in kept and intake.keep_key(values[rows[1][0]]) not in kept


def test_show_reads_each_report_and_original_once(home, queue, monkeypatch):
    seen = {"report": 0, "extract": 0}
    read, ext = candidates.read_report, extract.extract

    def counted_read(path):
        seen["report"] += 1
        return read(path)

    def counted_extract(*a, **k):
        seen["extract"] += 1
        return ext(*a, **k)

    monkeypatch.setattr(candidates, "read_report", counted_read)
    monkeypatch.setattr(extract, "extract", counted_extract)
    out = wipelearn_show.show(home, tty=True)
    assert len(out) == 3 and all(">>" in line for line in out)
    reports = len(list((home.private_reports / fx.CUSTOMER_CODE).glob("*.md*")))
    assert seen["report"] <= reports and seen["extract"] == 2


def test_the_judge_folds_each_case_text_once(monkeypatch):
    folds = []
    real = wipelearn._fold

    def counted(text):
        folds.append(text)
        return real(text)

    monkeypatch.setattr(wipelearn, "_fold", counted)
    cases = [({"id": "a", "values": []}, "Wartungsfenster und Logbuch"), ({"id": "b", "values": []}, "nichts")]
    wipelearn.judge(["Wartungsfenster", "Logbuch", "Fehlwort"], cases, lambda case, ex: set())
    assert folds.count("Wartungsfenster und Logbuch") == 1 and folds.count("nichts") == 1


# --------------------------------------------------------------------------- the decision


def test_marked_rows_are_refused_the_rest_learned_and_the_register_stays(home, queue):
    rows, calls, _ = queue
    before = home.register.read_bytes()
    got = wipelearn.review(home, refuse=[rows[0][0]], accept=[rows[1][0], rows[2][0], "WL-9999"])
    kinds = {i: kind for i, kind, _ in got}
    assert kinds == {rows[0][0]: "refused-owner", rows[1][0]: "learned", rows[2][0]: "learned", "WL-9999": "none"}
    assert len(calls) == 1
    assert home.register.read_bytes() == before
    after = {r[0]: r for r in wipelearn._read_rows(wipelearn.review_file(home), 10)}
    assert after[rows[0][0]][1] == wipelearn.REFUSED and after[rows[0][0]][6] == wipelearn.OWNER_REFUSED
    assert wipelearn.review(home, accept=[rows[1][0]])[0][1] == "none"


def test_a_row_an_import_adds_during_the_decision_stays_waiting(home, queue, monkeypatch):
    rows, _, _ = queue
    real = wipelearn.pack_check

    def slow(values):
        f = home.inbox / "spaet.md"
        f.write_text(_text(["Planung"]), encoding="utf-8")
        monkeypatch.setattr(wipelearn, "pack_check", real)
        intake.run([f], fx.CUSTOMER_CODE, home, learn=True)
        return real(values)

    monkeypatch.setattr(wipelearn, "pack_check", slow)
    wipelearn.review(home, accept=[r[0] for r in rows])
    after = wipelearn._read_rows(wipelearn.review_file(home), 10)
    assert len(after) == 4 and [r[1] for r in after].count(wipelearn.WAITING) == 1


# --------------------------------------------------------------------------- the console


class Service:
    """The materials service's handler on a socket of its own, the peer check passing for this uid."""

    def __init__(self, home, root, run=None):
        self.path = str(root / "materials.sock")
        self.srv = materials_api.Server("", materials_api.Handler, bind_and_activate=False)
        self.srv.socket.close()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(self.path)
        sock.listen(8)
        self.srv.socket = sock
        self.srv.web_uid, self.srv.read_uids = os.getuid(), set()
        self.srv.store = type("Store", (), {"p": home})()
        self.srv.review = wipe_review.Review(home, run=run)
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
def service(home, queue, tmp_path):
    s = Service(home, tmp_path)
    yield s
    s.close()


def _wait(service):
    for _ in range(200):
        d = json.loads(service.call(wipe_review.ROWS)[2])
        if not d["running"]:
            return d
        time.sleep(0.05)
    raise AssertionError("the decision never ended")


def test_the_rows_carry_codes_only_and_the_value_comes_per_row_with_no_store(home, queue, service):
    rows, _, _ = queue
    status, headers, raw = service.call(wipe_review.ROWS)
    assert status == 200 and "no-store" in headers["Cache-Control"]
    d = json.loads(raw)
    assert [r["id"] for r in d["rows"]] == [r[0] for r in rows] and not d["running"]
    for w in WORDS:
        assert w.encode() not in raw
    status, headers, raw = service.call(wipe_review.VALUE + "?id=" + rows[0][0])
    assert status == 200 and "no-store" in headers["Cache-Control"]
    v = json.loads(raw)
    assert v["value"] == _value(home, rows[0]) and ">>%s<<" % v["value"] in v["line"]
    assert service.call(wipe_review.VALUE + "?id=WL-9999")[0] == 404
    assert service.call(wipe_review.VALUE + "?id=nothing")[0] == 400
    assert service.call(wipe_review.ROWS, level="reader")[0] == 403
    state = json.dumps(owner.wipe_learn(home))
    assert all(w not in state for w in WORDS)


def test_the_value_answer_writes_nothing(home, queue, service):
    rows, _, _ = queue
    before = {f: f.stat().st_mtime_ns for f in home.vault.rglob("*") if f.is_file()}
    assert service.call(wipe_review.VALUE + "?id=" + rows[1][0])[0] == 200
    after = {f: f.stat().st_mtime_ns for f in home.vault.rglob("*") if f.is_file()}
    assert before == after


def test_confirm_the_rest_refuses_the_marked_and_learns_the_rest_in_one_batch(home, queue, service):
    rows, calls, refuse = queue
    refuse.add(_value(home, rows[2]))
    status, _, raw = service.call(wipe_review.DECIDE, "POST", {"refuse": [rows[0][0]],
                                                              "accept": [rows[1][0], rows[2][0]]})
    assert status == 202 and json.loads(raw) == {"started": True, "refuse": 1, "accept": 2}
    d = _wait(service)
    assert {r["id"]: r["kind"] for r in d["results"]} == {rows[0][0]: "refused-owner", rows[1][0]: "learned",
                                                          rows[2][0]: "refused-pack"}
    assert len(calls) == 1 and not d["rows"]
    for w in WORDS:
        assert w not in json.dumps(d)


def test_a_decision_is_checked_and_one_runs_at_a_time(home, queue, tmp_path):
    rows, _, _ = queue
    gate = threading.Event()

    def held(p, refuse, accept):
        gate.wait(10)
        return [(i, "learned", "learned (keep list)") for i in accept]

    s = Service(home, tmp_path, run=held)
    try:
        assert s.call(wipe_review.DECIDE, "POST", {"accept": ["x"]})[0] == 400
        assert s.call(wipe_review.DECIDE, "POST", {"refuse": [rows[0][0]], "accept": [rows[0][0]]})[0] == 400
        assert s.call(wipe_review.DECIDE, "POST", {})[0] == 400
        assert s.call(wipe_review.DECIDE, "POST", {"accept": [rows[0][0]], "all": True})[0] == 400
        assert s.call(wipe_review.DECIDE, "POST", {"accept": [rows[0][0]]})[0] == 202
        status, _, raw = s.call(wipe_review.DECIDE, "POST", {"accept": [rows[1][0]]})
        assert status == 409 and json.loads(raw)["error"] == wipe_review.BUSY
        assert json.loads(s.call(wipe_review.ROWS)[2])["running"]
        gate.set()
        assert _wait(s)["results"] == [{"id": rows[0][0], "kind": "learned", "text": "learned (keep list)"}]
    finally:
        gate.set()
        s.close()


def test_the_gateway_sends_the_three_routes_to_the_materials_service_on_the_owner_host():
    assert gateway.owner_route_of("GET", wipe_review.ROWS) == ("materials_socket", False)
    assert gateway.owner_route_of("GET", wipe_review.VALUE) == ("materials_socket", True)
    assert gateway.owner_route_of("POST", wipe_review.DECIDE) == ("materials_socket", False)
    assert gateway.owner_route_of("POST", wipe_review.ROWS) is None
    assert wipe_review.ROWS not in gateway.OWNER_ACTIONS and len(gateway.OWNER_POSTS) == 1


def test_the_owner_page_marks_refusals_confirms_the_rest_and_keeps_no_value():
    page = (wipelearn.pack_dir().parents[2] / "awb" / "tcp" / "web" / "owner.html").read_text(encoding="utf-8")
    assert "/api/owner/wipe-review/value?id=" in page and "/api/owner/wipe-review/decide" in page
    assert "OK: refuse the marked rows, confirm the rest" in page and 'cache:"no-store"' in page
    assert "refuse:marked,accept:rest" in page
    for store in ("localStorage", "sessionStorage", "indexedDB", "caches."):
        assert store not in page


def test_the_rows_are_grouped_per_project_and_import_newest_first(home, queue, service):
    rows, _, _ = queue
    d = json.loads(service.call(wipe_review.ROWS)[2])
    assert [g["count"] for g in d["groups"]] == [1, 2]
    assert d["groups"][0]["stamp"] > d["groups"][1]["stamp"] and d["groups"][1]["rows"] == [rows[0][0], rows[1][0]]
    assert all(r["stamp"] in {g["stamp"] for g in d["groups"]} for r in d["rows"])


def test_only_the_owner_level_reaches_the_review_and_a_reader_sees_nothing_of_it(site):
    """The console's readers (user1, user2, ...) sign in on the main host: every route of the review answers 404
    there and nothing reaches the materials service, neither does a reader's cookie on the owner host. The admin
    (the owner level) on the owner host reaches it, with the level header the service checks."""
    reader = {"Cookie": "__Host-awb-session=" + site.reader_session(), "Content-Type": "application/json",
              "Origin": "https://awb.example.test", "Sec-Fetch-Site": "same-origin"}
    for method, path in (("GET", wipe_review.ROWS), ("GET", wipe_review.VALUE + "?id=WL-0001"),
                         ("POST", wipe_review.DECIDE), ("GET", "/api/owner/state")):
        body = b'{"accept":["WL-0001"]}' if method == "POST" else None
        assert site.request(path, method, headers=reader, body=body)[0] == 404
        assert site.request(path, method, host=OWNER, headers=reader, body=body)[0] != 200
    assert site.unix["materials"].calls == []
    token = site.owner_session()
    assert site.request(wipe_review.VALUE + "?id=WL-0001", host=OWNER, headers=owner_headers(site, token))[0] == 200
    status = site.request(wipe_review.DECIDE, "POST", host=OWNER, headers=owner_headers(site, token, post=True),
                          body=b'{"accept":["WL-0001"]}')[0]
    assert status == 200
    calls = site.unix["materials"].calls
    assert [(c[0], c[1]) for c in calls] == [("GET", wipe_review.VALUE + "?id=WL-0001"), ("POST", wipe_review.DECIDE)]
    assert all(c[2].get("X-AWB-Level") == "owner" for c in calls)


def test_rows_read_while_a_decision_ends_never_say_that_it_ended(home, queue, service, monkeypatch):
    review = service.srv.review
    review.running = True
    real = wipe_review.wipelearn._read_rows

    def read(*args):
        got = real(*args)
        review.running = False          # the decision ends right after its old rows were read
        return got

    monkeypatch.setattr(wipe_review.wipelearn, "_read_rows", read)
    first = review.rows()
    assert first["rows"] and first["running"], "the page asks again and does not show old rows as the result"
    assert not review.rows()["running"]
