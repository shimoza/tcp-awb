"""The open decisions of the Workbench on the owner console (brief of 2026-12-23): the service takes an entry of the
build diary apart and writes "take the default" once as his word, the gateway holds the same checks as for every
owner POST, the page shows question, effect and default and asks before it sends and the first screen names a failed
unit and the lab runs. Every entry is invented."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import threading
from pathlib import Path

import pytest

from awb import owneranswer, ownerword
from awb.tcp.web import contract, gateway
from tests.test_crosscheck_review_console import Service
from tests.test_owner_console_rail import HARNESS, HEALTH, ITEMS, PAGE, SECTIONS, STATE
from tests.test_web_owner_api import DOMAIN, OWNER, owner_headers, site  # noqa: F401  (the gateway with its two hosts)

ROWS = "/api/owner/open-decisions"
TAKE = ROWS + "/take-default"
DIARY = """# Open

- 2026-12-19 Old releases (his decision): Shall the old releases go? They hold texts nobody checks any more. Needs
  his yes. Default: they stay until his yes.
- 2026-12-20 A second one: Shall the mail come at 07:00? Needs his yes. Default: 08:00 stays.
- 2026-12-01 DONE: Shall this one show? Needs his yes. Default: no.
"""


@pytest.fixture
def service(home, tmp_path, monkeypatch):
    from awb import ownerwait

    diary = tmp_path / "OPEN.md"
    diary.write_text(DIARY, encoding="utf-8")
    monkeypatch.setattr(ownerwait, "build_open_file", lambda *a: diary)
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    s = Service(home, tmp_path)
    s.srv.store.root, s.diary, s.answers = state, diary, state / "decision-answers.jsonl"
    yield s
    s.close()


def rows(service):
    status, headers, raw = service.call(ROWS)
    assert status == 200 and "no-store" in headers["Cache-Control"]
    data = json.loads(raw)
    assert contract.validate(contract.build(), data, contract.ref("OpenDecisions")) == []
    return data["rows"]


def test_an_entry_shows_its_question_its_effect_and_its_default(service):
    first, second = rows(service)
    assert first["question"] == "Shall the old releases go?"
    assert "They hold texts nobody checks any more." in first["effect"] and "your yes" in first["effect"]
    assert first["default"].startswith("They stay until your yes")
    assert first["topic"].startswith("Old releases") and first["waits"] > 0 and first["answered"] is None
    assert second["question"] == "Shall the mail come at 07:00?" and second["handle"] != first["handle"]


def test_take_the_default_writes_his_word_once_and_nothing_into_the_diary(service):
    row = rows(service)[0]
    body = {"handle": row["handle"], "digest": row["digest"]}
    before = service.diary.read_bytes()
    got = [None] * 4

    def click(i):
        got[i] = service.call(TAKE, "POST", body)

    clicks = [threading.Thread(target=click, args=(i,)) for i in range(4)]
    [t.start() for t in clicks]
    [t.join() for t in clicks]
    assert [g[0] for g in got] == [200] * 4
    assert sum(json.loads(g[2])["taken"] for g in got) == 1
    lines = service.answers.read_text().splitlines()
    assert len(lines) == 1
    saved = json.loads(lines[0])
    assert set(saved) == {"digest", "handle", "word"} and saved["digest"] == row["digest"]
    assert ownerword.LINE_RE.fullmatch(saved["word"]) and '"%s"' % owneranswer.DEFAULT_WORD in saved["word"]
    assert stat.S_IMODE(os.stat(service.answers).st_mode) == 0o600
    assert service.diary.read_bytes() == before
    shown = rows(service)
    assert shown[0]["answered"] == saved["word"] and shown[1]["answered"] is None


def test_a_rewritten_entry_a_foreign_body_and_a_reader_send_nothing(service):
    row = rows(service)[0]
    body = {"handle": row["handle"], "digest": row["digest"]}
    assert service.call(ROWS, level="reader")[0] == 403
    assert service.call(TAKE, "POST", body, level="reader")[0] == 403
    for bad in ({**body, "words": "yes"}, {"handle": row["handle"]}, {**body, "digest": "x"}, [body]):
        assert service.call(TAKE, "POST", bad)[0] == 400
    assert service.call(TAKE, "POST", {**body, "words": "x" * 2000})[0] == 413
    service.diary.write_text(DIARY.replace("old releases go", "new releases go"), encoding="utf-8")
    status, _, raw = service.call(TAKE, "POST", body)
    assert status == 409 and "The list changed" in raw.decode()
    assert not service.answers.exists()
    # an answer to the old text does not answer the new one
    assert rows(service)[0]["digest"] != row["digest"]


def test_what_cannot_be_read_is_never_an_empty_list(service):
    row = rows(service)[0]
    service.answers.write_text("not an answer\n")
    assert service.call(ROWS)[0] == 503
    assert service.call(TAKE, "POST", {"handle": row["handle"], "digest": row["digest"]})[0] == 503
    assert service.answers.read_text() == "not an answer\n"
    service.answers.unlink()
    service.answers.symlink_to(service.diary)
    assert service.call(TAKE, "POST", {"handle": row["handle"], "digest": row["digest"]})[0] == 503
    assert service.diary.read_text(encoding="utf-8") == DIARY
    service.answers.unlink()
    service.diary.unlink()
    assert service.call(ROWS)[0] == 503


def test_the_gateway_holds_the_checks_of_every_owner_post(site):  # noqa: F811
    calls = site.unix["materials"].calls
    body = json.dumps({"handle": "open-417", "digest": "0123456789abcdef"})
    token = site.owner_session()
    good = owner_headers(site, token, post=True)
    calls.clear()
    assert site.request(TAKE, "POST", OWNER, {**good, "Cookie": ""}, body)[0] in (302, 303, 401, 403)
    assert site.request(ROWS, host=OWNER)[0] in (302, 303, 401, 403)
    for name, value in (("Origin", "https://" + DOMAIN), ("Sec-Fetch-Site", "cross-site"), ("X-AWB-CSRF", "no")):
        assert site.request(TAKE, "POST", OWNER, {**good, name: value}, body)[0] == 403
    assert site.request(TAKE, "POST", OWNER, {k: v for k, v in good.items() if k != "X-AWB-CSRF"}, body)[0] == 403
    assert calls == []
    assert site.request(TAKE, "POST", OWNER, good, body)[0] == 200
    assert [(c[0], c[1], c[2]["X-AWB-Level"]) for c in calls] == [("POST", TAKE, "owner")]


# --------------------------------------------------------------------------- the page

DECISION = {"handle": "open-417", "digest": "0123456789abcdef", "waits": 96, "topic": "Old releases",
            "question": "Shall the old releases go?", "effect": "They hold old texts.",
            "default": "They stay.", "answered": None}
BODY = r'''
let posts=[]; const plain=fetch;
fetch=function(path,opts){ if(opts&&opts.method==="POST"){posts.push([path,JSON.parse(opts.body)]);
  if(INPUT.refuse){return Promise.resolve({status:409,ok:false,headers:{get:()=>"application/json"},json:()=>Promise.resolve({error:INPUT.refuse})});}
  return Promise.resolve(response({handle:"open-417",word:"w",taken:true}));}
  if(INPUT.down&&path===INPUT.down){return Promise.resolve({status:503,ok:false,headers:{get:()=>"application/json"},json:()=>Promise.resolve({error:"The decisions cannot be read."})});}
  return plain(path,opts); };
vm.runInNewContext(INPUT.script,{document,window,location,fetch,setInterval:()=>0,Intl,Date,crypto:{getRandomValues:b=>b}});
const settle=()=>new Promise(r=>setImmediate(r));
function text(n){return [n.textContent].concat(n.children.map(text)).join(" ");}
function all(n){return [n].concat(...n.children.map(all));}
const buttons=()=>all(nodes["open-decisions"]).filter(n=>n.tagName==="button"&&!n.hidden);
const click=b=>b.listeners.click.forEach(f=>f({}));
(async()=>{
  for(let i=0;i<20;i++) await settle();
  const out={list:text(nodes["open-decisions"]),note:nodes["open-note"].textContent,home:text(nodes["home-decisions"]),tiles:text(nodes["home-tiles"]),
    now:nodes["home-now"].children.map(li=>({cls:li.children[0].className,href:li.children[0].href,text:text(li)})),
    system:text(nodes["system-now"]),count:nodes["n-decisions"].textContent,buttons:buttons().map(b=>b.textContent),
    dot:nodes["dot-home"].className};
  if(INPUT.click){
    click(buttons()[0]); out.armed=buttons().map(b=>b.textContent); out.early=posts.length;
    click(buttons()[1]); out.cancelled=buttons().map(b=>b.textContent);
    click(buttons()[0]); click(buttons()[0]); for(let i=0;i<20;i++) await settle();
    out.after=text(nodes["open-decisions"]); out.left=buttons().map(b=>b.textContent); out.afterNote=nodes["open-note"].textContent;
  }
  out.posts=posts; console.log(JSON.stringify(out));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


def page(tmp_path, state=None, decisions=(DECISION,), **extra):
    html = PAGE.read_text(encoding="utf-8")
    answers = {"/api/owner/state": {**STATE, **(state or {})}, "/api/owner/items": ITEMS, "/api/health": HEALTH,
               ROWS: {"readable": True, "rows": list(decisions)}, "/api/customers": {"customers": []},
               "/api/projects": {"projects": []}, "/api/owner/tenants": {"tenants": []},
               "/api/owner/wipe-review": {"rows": [], "groups": [], "results": [], "running": False}}
    data = tmp_path / "input.json"
    data.write_text(json.dumps({"html": html, "script": re.search(r"<script>(.*?)</script>", html, re.S)[1],
                                "hash": "", "answers": answers, "sections": SECTIONS, **extra}), encoding="utf-8")
    head = HARNESS[:HARNESS.index("vm.runInNewContext")].replace("function fetch(", "var fetch=function(")
    assert shutil.which("node")
    r = subprocess.run(["node", "-e", "const INPUT=JSON.parse(require('fs').readFileSync(process.argv[1],'utf8'));\n"
                        + head + BODY, str(data)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_the_page_shows_the_decision_and_sends_only_after_the_second_tap(tmp_path):
    out = page(tmp_path, click=True)
    for part in ("open-417", "waits 4 days", "Shall the old releases go?", "Effect", "They hold old texts.",
                 "Default", "They stay."):
        assert part in out["list"]
    assert "Workbench" in out["home"] and out["count"] == str(len(ITEMS["items"]) + 1)
    assert out["buttons"] == ["Take the default"]
    assert out["armed"] == ["Yes, take it", "Cancel"] and out["early"] == 0
    assert out["cancelled"] == ["Take the default"]
    assert out["posts"] == [[TAKE, {"handle": "open-417", "digest": "0123456789abcdef"}]]
    assert "You took the default" in out["after"] and out["left"] == []


def test_a_refusal_and_an_unread_list_are_said(tmp_path):
    out = page(tmp_path, click=True, refuse="The list changed. Nothing was sent.")
    assert "Nothing was sent." in out["afterNote"] and out["left"] == ["Take the default"]
    out = page(tmp_path, down=ROWS)
    assert "Not read." in out["list"] and "No open decision" not in out["list"]
    assert "cannot be read" in out["note"] and "the Workbench not read" in out["tiles"]


def test_the_first_screen_names_a_failed_unit_red_and_a_lab_run_with_its_step(tmp_path):
    lab = {"project": "tcp-q7m4", "tenant": "tcp-10001", "run": "r1", "started": "2026-12-22T09:00:00Z",
           "live_creates": 1, "calls": 4, "progress": {"step": 3, "of": 7, "next": "2099-01-01T10:00:00Z"}}
    late = {**lab, "project": "tcp-ab2c", "progress": {"step": 1, "of": 2, "next": "2026-12-01T10:00:00Z"}}
    unit = {"unit": "awb-bucket-watch.service", "since": "2026-12-23T06:00:00Z", "result": "exit-code"}
    out = page(tmp_path, {"host": {"units": [unit]}, "lab_runs": [lab, late]})
    assert [(n["cls"], n["href"]) for n in out["now"]] == [("crit", "#system"), ("warn", "#lab"), ("", "#lab")]
    assert "awb-bucket-watch FAILED" in out["now"][0]["text"]
    assert "tcp-ab2c" in out["now"][1]["text"] and "tcp-q7m4" in out["now"][2]["text"]
    assert "3 of 7" in out["now"][2]["text"] and "next check" in out["now"][2]["text"]
    assert "journalctl -u awb-bucket-watch.service -n 50" in out["system"] and "crit" in out["dot"]
    many = page(tmp_path, {"host": {"units": [{**unit, "unit": "awb-u%d.service" % i} for i in range(5)]}})
    assert len(many["now"]) == 4 and "and 2 more FAILED" in many["now"][3]["text"]


def test_a_table_on_a_phone_is_a_list_of_cards_with_its_column_names():
    html = PAGE.read_text(encoding="utf-8")
    phone = html[html.index("@media(max-width:820px)") if "@media(max-width:820px)" in html
                 else html.index("@media (max-width:820px)"):]
    assert "attr(data-th)" in phone and "MutationObserver" in html
    assert gateway.owner_route_of("POST", TAKE) == ("materials_socket", False)
