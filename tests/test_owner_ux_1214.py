"""The console review of 2026-12-14. `Take the default` answers the item the page shows and no other: the page sends
the handle and the digest of the item and the service looks the item up by both, so a settled item above it moves
nothing. The small fixes of the same review: project requests keep their own table, the first screen counts what is
red and says what it could not read, the lists are read again while their section is off screen and the portal finds a
fact from its search field and keeps the prices on a phone.

The tests of the old request body (code and position alone) in tests/test_owner_take_default.py,
tests/test_owner_page_decisions.py and tests/test_web_create_api.py are replaced here under new names.
"""
from __future__ import annotations

import io
import json
import os
import re
import struct
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest

from awb import config, devnote, ledger, owneranswer, ownerwait, projects, status_shape
from awb.tcp import owner
from awb.tcp.web import contract, create_api, gateway
from tests import fixtures as fx
from tests.test_owner_console_rail import STATE
from tests.test_owner_take_default import DOMAIN, OWNER, ROUTE, Site

WEB = Path(__file__).resolve().parents[1] / "awb" / "tcp" / "web"
PAGE = WEB / "owner.html"
PORTAL = WEB / "portal.html"
A = "owner: decide ecs-1. Default: keep ecs-1 stopped."
B = "owner: decide ecs-2. Default: delete ecs-2."
C = "owner: decide ecs-3. Default: keep ecs-3. " + "wait for capacity " * 8
NONE = "owner: decide ecs-4."
OPEN = [A, B, C, NONE]


def write_open(root, items):
    (root / "OPEN.md").write_text("## Waiting on the owner\n\n" + "".join("- %s\n" % i for i in items))


def seen(code, text, items):
    """What the page knows of an item and sends back: its place, its handle and its digest."""
    items = [projects._plain(i) for i in items]
    n = items.index(projects._plain(text))
    return {"code": code, "item": n, "handle": owneranswer.handles(code, items)[n],
            "digest": owneranswer.item_hash(items[n])}


@pytest.fixture
def take(home, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    pr = projects.spawn(home, "project", "check the cluster", fx.CUSTOMER_CODE, home.register)
    root = Path(pr.path)
    write_open(root, OPEN)
    site = Site(tmp_path, home)
    token = site.auth.new_owner_session("owner1")
    headers = {"Cookie": gateway.OWNER_COOKIE + "=" + token, "Origin": "https://" + OWNER,
               "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json",
               "X-AWB-CSRF": site.auth.owner_csrf(token)}

    def post(body=None, *, request_headers=None, host=OWNER):
        status, _, raw = site.request(json.dumps(seen(pr.code, B, OPEN) if body is None else body).encode(),
                                      headers if request_headers is None else request_headers, host)
        return status, raw.decode()

    def written():
        return sorted((root / devnote.FOLDER).glob("*.md")), ledger.load(home)

    return SimpleNamespace(home=home, pr=pr, root=root, site=site, headers=headers, post=post, written=written,
                           see=lambda text, items=OPEN: seen(pr.code, text, items))


# ----- finding 1, the service -----

def test_a_settled_item_above_never_moves_the_answer_to_another_item(take):
    """The page shows A, B, C; the session settles A. The place of A now holds B: nothing may be answered for A."""
    shown = take.see(A)
    write_open(take.root, [B, C, NONE])
    status, raw = take.post(shown)
    assert status == 409 and json.loads(raw)["error"] == create_api.DEFAULT_CHANGED
    assert create_api.DEFAULT_CHANGED.startswith("The list changed")          # the page knows the refusal by it
    assert take.written() == ([], [])


def test_an_item_that_only_moved_up_is_still_answered_as_itself(take):
    """B is the same decision with the same handle and text, only its place changed: the click on B takes B. The list
    of the page can be 15 minutes old, so a refusal here would come again after every reload."""
    shown = take.see(B)
    write_open(take.root, [B, C, NONE])
    status, raw = take.post(shown)
    assert status == 200 and json.loads(raw)["item"] == 0
    notes, entries = take.written()
    assert len(notes) == len(entries) == 1 and "ecs-2" in notes[0].read_text()


@pytest.mark.parametrize("drop", [("handle",), ("digest",), ("handle", "digest")])
def test_a_request_of_a_page_from_before_the_deploy_is_refused_and_never_guessed(take, drop):
    body = {k: v for k, v in take.see(B).items() if k not in drop}
    status, raw = take.post(body)
    assert status == 409 and json.loads(raw)["error"] == create_api.DEFAULT_CHANGED
    assert take.written() == ([], [])


def test_a_handle_that_now_belongs_to_another_text_answers_nothing(take):
    """A handle has three digits, so a later item can get the handle of a settled one: the digest tells them apart."""
    tries = ("owner: decide ecs-9. Default: delete volume %d." % n for n in range(100000))
    old = owneranswer.handle(take.pr.code, A)
    other = next(t for t in tries if owneranswer.handle(take.pr.code, t) == old)
    write_open(take.root, [other])
    status, raw = take.post(take.see(A, [A]))
    assert take.see(other, [other])["handle"] == take.see(A, [A])["handle"]
    assert status == 409 and json.loads(raw)["error"] == create_api.DEFAULT_CHANGED
    assert take.written() == ([], [])


def test_an_item_without_a_default_is_refused(take):
    assert take.post(take.see(NONE))[0] == 409
    assert take.written() == ([], [])


def test_a_parked_project_refuses_an_item_it_still_holds(take):
    rows = projects.load(take.home)
    next(row for row in rows if row.code == take.pr.code).state = "parked"
    projects._save(take.home, rows)
    status, raw = take.post()
    assert status == 409 and json.loads(raw)["error"] == create_api.DEFAULT_REFUSED
    assert take.written() == ([], [])


@pytest.mark.parametrize("change", [{"handle": 417}, {"handle": ["q7m4-417"]}, {"digest": 1}, {"digest": None},
                                    {"handle": None}])
def test_a_handle_or_digest_of_another_type_is_an_invalid_request(take, change):
    assert take.post({**take.see(B), **change})[0] == 400
    assert take.written() == ([], [])


def test_the_item_of_the_page_gets_one_fixed_note_one_ledger_line_and_a_prompt_notice(take):
    before = (take.root / "OPEN.md").read_text()
    status, raw = take.post(take.see(C))
    assert status == 200
    data = json.loads(raw)
    notes, entries = take.written()
    assert len(notes) == len(entries) == 1
    printed = ownerwait.open_items(take.home)[0][2].text
    assert len(printed) == 110 and printed.endswith("...")
    assert notes[0].read_text().split("\n\n", 1)[1] == "the owner takes the default of item: " + printed[:110] + "\n"
    assert data == {"code": take.pr.code, "item": 2, "note": devnote.FOLDER + "/" + notes[0].name, "taken": True}
    assert entries[0].project == take.pr.code and entries[0].deliverables == [data["note"]]
    notices = devnote.notices(take.home, "ux-1214", take.root)
    assert len(notices) == 1 and data["note"] in notices[0]
    assert devnote.notices(take.home, "ux-1214", take.root) == []
    assert (take.root / "OPEN.md").read_text() == before
    fx.assert_no_fixture_name(raw + notes[0].read_text())


def test_another_origin_is_refused_for_the_item_the_owner_may_answer(take):
    for change in ({"Origin": "https://" + DOMAIN}, {"Origin": "null"},
                   {"Sec-Fetch-Site": "same-site"}, {"Sec-Fetch-Site": "cross-site"}):
        assert take.post(request_headers={**take.headers, **change})[0] == 403
        assert take.written() == ([], [])
    assert take.post()[0] == 200


def test_the_owner_session_and_its_csrf_are_required_for_the_item_of_the_page(take):
    h = take.headers
    assert take.post(request_headers={k: v for k, v in h.items() if k != "Cookie"})[0] == 401
    assert take.post(request_headers={k: v for k, v in h.items() if k != "X-AWB-CSRF"})[0] == 403
    assert take.post(request_headers={**h, "X-AWB-CSRF": "invalid"})[0] == 403
    assert take.post(host=DOMAIN)[0] == 401
    reader = take.site.auth.new_session("owner1")
    assert take.post(host=DOMAIN, request_headers={**h, "Cookie": "__Host-awb-session=" + reader})[0] == 404
    assert take.written() == ([], [])
    assert take.post()[0] == 200


def test_a_repeat_of_the_same_item_uses_the_receipt_and_writes_nothing(take):
    assert take.post()[0] == 200
    notes, entries = take.written()
    before = {p: p.read_bytes() for p in take.home.shared.rglob("*") if p.is_file()}
    status, raw = take.post()
    assert status == 200
    assert json.loads(raw) == {"code": take.pr.code, "item": 1, "note": devnote.FOLDER + "/" + notes[0].name,
                               "taken": False}
    # a fresh service has no memory of the first request
    fresh = create_api.ProjectStore(take.home, take.site.projects.store.journal.path.parent)
    status, result, _ = fresh.take_default(**take.see(B))
    assert status == 200 and result == json.loads(raw)
    assert take.written() == (notes, entries)
    assert {p: p.read_bytes() for p in take.home.shared.rglob("*") if p.is_file()} == before


def test_extra_text_beside_the_handle_never_enters_the_note_or_the_ledger(take):
    planted = fx.PERSON_FORMS[0]
    status, raw = take.post({**take.see(B), "text": planted, "title": planted, "note": planted})
    assert status == 200
    notes, entries = take.written()
    assert len(notes) == len(entries) == 1
    fx.assert_no_fixture_name(raw + notes[0].read_text() + json.dumps(entries[0].as_dict()))


def test_an_item_is_taken_as_written_by_its_handle(take):
    """B-088: no content check inside."""
    item = "owner: " + fx.PERSON_FORMS[0] + ". Default: keep ecs-1."
    write_open(take.root, [item])
    assert take.post(take.see(item, [item]))[0] == 200
    notes, entries = take.written()
    assert len(notes) == len(entries) == 1


def test_concurrent_clicks_on_one_item_write_one_note(take):
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert [r[0] for r in pool.map(lambda _: take.post(), range(4))] == [200] * 4
    notes, entries = take.written()
    assert len(notes) == len(entries) == 1


def test_two_items_with_the_same_start_are_told_apart(take):
    same = "owner: " + "wait for capacity " * 8
    pair = [same + "Default: keep ecs-%d stopped." % n for n in (1, 2)]
    write_open(take.root, pair)
    assert [take.post(take.see(i, pair))[0] for i in pair] == [200, 200]
    notes, entries = take.written()
    assert len(notes) == len(entries) == 2 and entries[0].outcome != entries[1].outcome


def test_the_item_of_the_page_goes_to_the_project_socket_alone(take):
    assert take.post()[0] == 200
    assert take.site.forwarded == [("unix", take.site.server.project_socket)]


def test_take_default_by_handle_requires_project_role_web_peer_and_owner_level(home, tmp_path):
    pr = projects.spawn(home, "project", "check the cluster", fx.CUSTOMER_CODE, home.register)
    write_open(Path(pr.path), [A])
    server = SimpleNamespace(mode="projects", web_uid=os.getuid(),
                             store=create_api.ProjectStore(home, tmp_path / "default-state"))
    body = json.dumps(seen(pr.code, A, [A])).encode()

    def ask(level=None):
        answers = []
        handler = object.__new__(create_api.Handler)
        handler.server, handler.command, handler.path = server, "POST", ROUTE
        handler.connection = SimpleNamespace(getsockopt=lambda *args: struct.pack("3i", 0, os.getuid(), 0))
        handler.headers = Message()
        handler.headers["Content-Type"] = "application/json"
        handler.headers["Content-Length"] = str(len(body))
        if level is not None:
            handler.headers["X-AWB-Level"] = level
        handler.rfile = io.BytesIO(body)
        handler.reply = lambda status, result: answers.append((status, result))
        handler.do_POST()
        assert len(answers) == 1
        return answers[0]

    assert ask()[0] == 403 and ask("reader")[0] == 403
    server.web_uid += 10000
    assert ask("owner")[0] == 403
    server.web_uid = os.getuid()
    server.mode = "customers"
    assert ask("owner")[0] == 404
    assert not list((Path(pr.path) / "notes/from-dev").glob("*.md")) and not ledger.load(home)
    server.mode = "projects"
    status, result = ask("owner")
    assert status == 200 and result["taken"] is True and result["code"] == pr.code and result["item"] == 0


# ----- finding 1, the status file and the contract -----

def test_the_list_of_the_page_carries_the_digest_the_service_checks(take):
    rows = ownerwait.page_items(take.home)
    assert rows and all({k: r[k] for k in ("code", "item", "handle", "digest")} == take.see(OPEN[r["item"]])
                        for r in rows)
    ownerwait._validate_decisions({"decisions": rows})
    data = {"items": rows, "written": "2026-12-14T18:10:00+00:00", "stale": False}
    built = contract.build()
    assert contract.validate(built, data, contract.ref("OwnerItems")) == []
    assert contract.validate(built, take.see(B), contract.ref("TakeDefaultRequest")) == []
    assert contract.validate(built, {"code": take.pr.code, "item": 0}, contract.ref("TakeDefaultRequest")) != []
    for bad in ("", "xyz", "A" * 16, 7):
        with pytest.raises(status_shape.StatusError):
            ownerwait._validate_decisions({"decisions": [dict(rows[0], digest=bad)]})


def test_a_status_file_without_digests_is_rebuilt_at_once(tmp_path, monkeypatch):
    """After the deploy the list of the release before has no digest and its buttons answer nothing: the next run of
    the owner's timer builds it new and does not wait the 15 minutes."""
    import time

    row = {"code": "tcp-q7m4", "item": 0, "text": "owner: one", "has_default": True, "app": "app: x",
           "handle": "q7m4-417"}
    built = []
    monkeypatch.setattr(ownerwait, "page_items", lambda p: built.append(1) or [])
    path = tmp_path / "status.json"
    path.write_text(json.dumps({"decisions": [dict(row, digest="0" * 16)], "decisions_built": int(time.time())}))
    assert owner._decisions(None, path)[0][0]["digest"] == "0" * 16 and not built
    path.write_text(json.dumps({"decisions": [row], "decisions_built": int(time.time())}))
    assert owner._decisions(None, path)[0] == [] and built


# ----- the page: its own script under node with a tiny DOM and a fetch the test answers -----

HARNESS = r'''
const assert=require("assert"),vm=require("vm");
class Element {
  constructor(tag){this.tagName=tag;this.children=[];this.listeners={};this.disabled=false;this.value="";this.textContent="";this.className="";this.options=[];}
  appendChild(c){this.children.push(c);return c;}
  removeChild(c){this.children.splice(this.children.indexOf(c),1);}
  get firstChild(){return this.children[0];}
  setAttribute(k,v){this[k]=v;}
  addEventListener(k,f){(this.listeners[k] ||= []).push(f);}
  focus(){}
  fire(){for(const f of this.listeners.click||[])f({preventDefault(){}});}
}
const nodes={};
/* the first element of an id wins, as in a browser */
for(const m of INPUT.html.matchAll(/ id="([^"]+)"/g))if(!nodes[m[1]])nodes[m[1]]=new Element("div");
const document={getElementById:id=>nodes[id],createElement:tag=>new Element(tag)};
const location={hash:INPUT.hash||""};
const row={code:"tcp-q7m4",item:7,handle:"q7m4-417",digest:"0123456789abcdef",text:"owner: review ecs-1.",has_default:true,app:"app: SSH host awb-test, folder /work/tcp-q7m4"};
const answers={"/api/owner/state":{csrf:"csrf-test",vault:{state:"unlocked"},keys:{state:"unlocked"},written:"2026-12-14T10:00:00Z"},
 "/api/owner/items":{items:[row,{...row,item:8,handle:"q7m4-500",has_default:false}],stale:false},"/api/health":{health:[],now:[]},
 "/api/owner/intake":{customers:[]},"/api/customers":{customers:[]},"/api/project-options":{kinds:[],tags:[]},"/api/projects":{projects:[]},
 "/api/owner/tenants":{tenants:[]},"/api/owner/project-requests":{requests:[],open:0},...INPUT.answers};
let calls=[],pending=[],intervals=[],gets=[];
function response(status,data){return {status,ok:status>=200&&status<300,headers:{get:()=>"application/json"},json:()=>Promise.resolve(data)};}
function fetch(path,opts){
  if(opts.method==="POST"){calls.push({path,...opts});return new Promise(resolve=>pending.push(resolve));}
  gets.push(path);const a=answers[path];return Promise.resolve(a===undefined||a===null?response(503,{error:"The owner status cannot be read."}):response(200,a));
}
vm.runInNewContext(INPUT.script,{document,fetch,location,setInterval:f=>intervals.push(f),Intl,Date,crypto:{getRandomValues:b=>b}});
const settle=async()=>{for(let i=0;i<4;i++)await new Promise(resolve=>setImmediate(resolve));};
const minute=async()=>{for(const f of intervals)f();await settle();};
function all(node,tag){return (node.tagName===tag?[node]:[]).concat(...node.children.map(c=>all(c,tag)));}
function text(node){return node.textContent+node.children.map(text).join(" ");}
function tile(label){return nodes["home-tiles"].children.find(t=>t.children[0].textContent===label);}
const button=()=>all(nodes.decisions.children[0],"button")[0];
(async()=>{await settle();
CASE
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


def page(case, answers=None, hash_=""):
    html = PAGE.read_text(encoding="utf-8")
    script = re.search(r"<script>(.*?)</script>", html, re.S)[1]
    data = json.dumps({"html": html, "script": script, "answers": answers or {}, "hash": hash_})
    result = subprocess.run(["node", "-"], input="const INPUT=" + data + ";\n" + HARNESS.replace("CASE", case),
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr


PAGE_CASES = {
    "one call": r'''
 assert.equal(nodes.decisions.children.length,2);assert.equal(button().textContent,"Take the default");
 button().fire();assert.equal(calls.length,1);assert.equal(calls[0].path,"/api/owner/items/take-default");
 assert.deepEqual(JSON.parse(calls[0].body),{code:row.code,item:7,handle:row.handle,digest:row.digest});
 assert.equal(calls[0].headers["X-AWB-CSRF"],"csrf-test");assert.equal(calls[0].credentials,"same-origin");''',
    "disabled": r'''
 let b=button();b.fire();assert(b.disabled,"enabled during the request");b.fire();assert.equal(calls.length,1);
 pending.shift()(response(200,{taken:true,code:row.code,item:7}));await settle();
 assert(b.disabled&&text(nodes.decisions.children[0]).includes("sent to the session"));b.fire();assert.equal(calls.length,1);
 /* the list is read again and the item has another place now: it stays sent */
 answers["/api/owner/items"]={items:[{...row,item:3}],stale:false};await minute();
 assert.equal(nodes.decisions.children.length,1,"the list was not read again");
 assert(button().disabled&&text(nodes.decisions.children[0]).includes("sent to the session"),"the refresh revived a sent item");''',
    "refusal": r'''
 let b=button(),line=nodes.decisions.children[0];b.fire();
 pending.shift()(response(409,{error:"The project or owner item is unavailable."}));await settle();
 assert(text(line).includes("The project or owner item is unavailable.")&&!text(line).includes("sent to the session"));
 assert(!b.disabled,"a refusal prevents a retry");''',
    "no default": r'''
 assert.equal(all(nodes.decisions.children[1],"button").length,0);assert(text(nodes.decisions.children[1]).includes(row.app));''',
}


@pytest.mark.parametrize("case", sorted(PAGE_CASES))
def test_the_page_sends_the_handle_and_the_digest_of_the_item_it_shows(case):
    page(PAGE_CASES[case])


def test_a_changed_list_is_read_again_and_he_chooses_anew():
    page(r'''
 const b2={...row,item:7,handle:"q7m4-222",digest:"f".repeat(16),text:"owner: delete ecs-2."};
 button().fire();answers["/api/owner/items"]={items:[b2],stale:false};
 pending.shift()(response(409,{error:%s}));await settle();
 assert.equal(nodes.decisions.children.length,1,"the list was not read again");
 assert(text(nodes.decisions.children[0]).includes("ecs-2"));assert(!text(nodes.decisions.children[0]).includes("sent"));
 const said=nodes["decisions-note"].textContent;
 assert(said.includes("The list changed")&&said.includes("q7m4-417")&&said.includes("Nothing was sent"),said);
 assert(!button().disabled,"he cannot choose");button().fire();
 assert.equal(JSON.parse(calls[1].body).handle,"q7m4-222");''' % json.dumps(create_api.DEFAULT_CHANGED))


def test_a_refused_item_the_old_list_still_shows_has_no_live_button():
    """The server builds the list every 15 minutes, so the list read again can still hold the settled item."""
    page(r'''
 button().fire();pending.shift()(response(409,{error:%s}));await settle();
 assert(button().disabled&&text(nodes.decisions.children[0]).includes("settled or rewritten"));'''
         % json.dumps(create_api.DEFAULT_CHANGED))


def test_a_failed_reading_keeps_the_list_and_never_says_it_was_read_again():
    page(r'''
 button().fire();answers["/api/owner/items"]=null;
 pending.shift()(response(409,{error:%s}));await settle();
 assert.equal(nodes.decisions.children.length,2,"the list is gone");
 assert(nodes["decisions-note"].textContent.includes("could not be read again"),nodes["decisions-note"].textContent);'''
         % json.dumps(create_api.DEFAULT_CHANGED))


# ----- the small fixes of the owner page -----

REQUEST = {"id": "R-abcdef", "created": "2026-12-14T08:00:00Z", "login": "reader1", "kind": "project",
           "goal": "check the cluster", "notes": "", "state": "open"}
SIDE = {"readable": True, "since": None, "rows": [
    {"date": "2026-12-14", "start": "2026-12-14T09:00:00+01:00", "end": "2026-12-14T09:20:00+01:00", "minutes": 20,
     "inside": "tcp-q7m4", "kind": "other", "tags": [], "done": "a price table"}]}


@pytest.mark.parametrize("path", sorted(WEB.glob("owner*.html")), ids=lambda p: p.name)
def test_no_id_stands_twice_on_an_owner_page(path):
    html = re.sub(r"<script>.*?</script>", "", path.read_text(encoding="utf-8"), flags=re.S)
    assert [i for i, n in Counter(re.findall(r'\sid="([^"]+)"', html)).items() if n > 1] == []


def test_a_project_request_stays_on_screen_and_waits_on_the_first_screen():
    answers = {"/api/owner/state": {**STATE, "requests": SIDE, "dev_asks": [], "desk_asks": []},
               "/api/owner/project-requests": {"requests": [REQUEST, dict(REQUEST, id="R-222222", state="declined")],
                                               "open": 1}}
    page(r'''
 await minute();
 assert(text(nodes["project-requests"]).includes("R-abcdef"));assert.equal(all(nodes["project-requests"],"button").length,2);
 assert(text(nodes.requests).includes("a price table")&&!text(nodes.requests).includes("R-abcdef"));
 const asks=text(nodes["home-asks"]);
 assert(asks.includes("R-abcdef")&&asks.includes("reader1")&&!asks.includes("R-222222")&&!asks.includes("No open ask"),asks);
 /* two decisions, two drafts, two budget proposals and the request */
 assert.equal(nodes["n-home"].textContent,"7");''', answers)


@pytest.mark.parametrize("change,word,cls", [
    ({"host": {"state": "failed", "units": [], "drift": []}}, "1 red, 0 amber", "crit"),
    ({"channels": {"rows": [{"channel": "mail", "state": "silent", "why": "no beat"}]}}, "1 red, 0 amber", "crit"),
    ({"clients": {"rows": [{"user": "owner", "state": "over"}]}}, "1 red, 0 amber", "crit"),
    ({"clients": {"rows": [{"user": "owner", "state": "soon", "until": "2026-12-18"}]}}, "0 red, 1 amber", "warn"),
    ({"clients": {"rows": [{"user": "build", "state": "over"}]}}, "all green", "ok"),
    ({"import_failed": [{"project": "tcp-q7m4", "stamp": "s", "file": "1"}]}, "0 red, 1 amber", "warn"),
    ({"host": {"state": "ok"}}, "all green", "ok"),
    ({}, "all green", "ok"),
])
def test_the_system_tile_counts_the_state_tiles_that_need_him(change, word, cls):
    page("const t=tile('System');assert.equal(t.children[2].textContent,%s);assert.equal(t.className,'count-tile '+%s);"
         "assert.equal(nodes['dot-system'].className,'dot '+%s);" % (json.dumps(word), json.dumps(cls),
                                                                    json.dumps(cls)),
         {"/api/owner/state": {**STATE, **change}})


def test_what_could_not_be_read_is_said_on_the_first_screen_and_is_never_green():
    page(r'''
 assert(nodes["home-sub"].textContent.includes("could not be read: The owner status cannot be read."),nodes["home-sub"].textContent);
 for(const t of nodes["home-tiles"].children)assert(!/ ok$/.test(t.className),t.children[0].textContent+" is green");
 for(const id of ["home-docs","home-asks","home-decisions"])assert(text(nodes[id]).includes("Not read."),id);
 for(const d of ["home","system"])assert(!nodes["dot-"+d].className.includes("ok"),d);
 answers["/api/owner/state"]={csrf:"c",written:"2026-12-14T10:00:00Z"};answers["/api/owner/items"]={items:[],stale:false};
 answers["/api/health"]={health:[],now:[]};await minute();
 assert(!nodes["home-sub"].textContent.includes("could not")&&tile("System").className==="count-tile ok");''',
         {"/api/owner/state": None, "/api/owner/items": None, "/api/health": None})


def test_health_that_was_not_read_is_not_all_green():
    page("assert.equal(tile('System').children[2].textContent,'health not read');"
         "assert.equal(tile('System').className,'count-tile ');",
         {"/api/owner/state": STATE, "/api/health": None})


def test_the_lists_are_read_again_only_while_their_section_is_off_screen():
    for hash_, quiet in (("#decisions", "/api/owner/items"), ("#projects", "/api/owner/project-requests"), ("", "")):
        page(r'''
 gets=[];await minute();const lists=["/api/owner/items","/api/owner/project-requests"];
 assert.deepEqual(gets.filter(g=>lists.includes(g)).sort(),lists.filter(l=>l!==%s));
 /* the tenants are not read each minute: their reading asks the cloud again once it is five minutes old */
 assert(!gets.includes("/api/owner/tenants"));''' % json.dumps(quiet), hash_=hash_)


def test_the_number_of_a_draft_opens_the_review():
    page(r'''
 const a=all(nodes.docsrep.children[0],"a");assert.equal(a.length,1);assert.equal(a[0].href,"/docs#DR-0001");
 assert.equal(a[0].textContent,"DR-0001");''', {"/api/owner/state": STATE})


def test_a_tenant_shows_how_many_of_its_servers_run():
    tenants = [{"alias": "t1", "name": "tcp-10000", "domain_name": "d", "status": "complete",
                "counts": {"ecs": 5, "running": 2, "evs": 3}},
               {"alias": "t2", "name": "tcp-10001", "domain_name": "d", "status": "partial",
                "counts": {"ecs": None, "running": None, "evs": None}}]
    page(r'''
 const c=nodes.tenants.children.map(r=>r.children[3].textContent);assert.deepEqual(c,["2 of 5","? of ?"]);''',
         {"/api/owner/tenants": {"tenants": tenants}})
    assert "<th>Servers running</th>" in PAGE.read_text(encoding="utf-8")


def test_a_locked_vault_names_the_command():
    page("const n=nodes['state-note'].textContent;assert.equal(n.split('awb unlock').length,3,n);",
         {"/api/owner/state": {**STATE, "vault": {"state": "locked"}, "keys": {"state": "locked"}}})


def test_the_count_of_the_chosen_section_has_its_own_colour():
    assert '.cc .rail .item[aria-current="page"] .count{color:var(--ink-soft)}' in PAGE.read_text(encoding="utf-8")


# ----- the small fixes of the portal -----

PORTAL_HARNESS = r'''
const assert=require("assert"),vm=require("vm");
const src=INPUT.html,line=s=>{const l=src.split("\n").filter(x=>x.startsWith(s));assert.equal(l.length,1,s+" "+l.length);return l[0];};
const nodes={"#command-input":{value:""},"#command-results":{innerHTML:""},"#command":{open:true,close(){this.open=false;}},"#tenant-detail":{scrolled:0,scrollIntoView(){this.scrolled++;}}};
const on={},said=[];
const ctx={assert,nodes,said,on,document:{addEventListener:(k,f)=>{(on[k] ||= []).push(f);}},$:s=>s==="#command-results .command-item"?nodes.first:nodes[s],$$:()=>[],
 availableSections:()=>[["board","Board"]],projects:[{id:"tcp-q7m4",name:"check the cluster"}],knowledgeLive:{data:null},state:{},
 esc:s=>String(s).replace(/&/g,"&amp;").replace(/"/g,"&quot;").replace(/</g,"&lt;"),
 closeNav(){},navTo:r=>said.push("nav "+r),queueKnowledgeSearch:()=>said.push("search"),renderTenant:()=>said.push("tenant"),openCommand(){},searchKnowledge(){}};
vm.createContext(ctx);
vm.runInContext(line("function commandResults(")+"\n"+line("document.addEventListener('keydown',e=>{if((e.metaKey")+"\n"+line("document.addEventListener('click',e=>{const b=e.target.closest('button,a')"),ctx);
const find=q=>{nodes["#command-input"].value=q;vm.runInContext("commandResults()",ctx);return nodes["#command-results"].innerHTML;};
const click=dataset=>{const b={dataset,hasAttribute:()=>false,id:""};on.click[0]({target:{closest:s=>s==="button,a"?b:null}});};
CASE
'''


def portal(case):
    data = json.dumps({"html": PORTAL.read_text(encoding="utf-8")})
    result = subprocess.run(["node", "-"], input="const INPUT=" + data + ";\n" + PORTAL_HARNESS.replace("CASE", case),
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr


def test_the_search_field_of_the_portal_asks_the_knowledge_base():
    portal(r'''
 let html=find("CCE");assert(html.includes('data-topic="CCE"')&&html.includes("Search the knowledge base")&&!html.includes("No results"),html);
 assert(find('a"<b').includes('data-topic="a&quot;&lt;b"'));
 assert(!find("").includes("data-topic"));
 html=find("check");assert(html.indexOf("data-project")<html.indexOf("data-topic"),"the topic is not last");
 click({topic:"CCE"});assert.equal(ctx.state.query,"CCE");assert.deepEqual(said,["nav knowledge","search"]);
 assert(!nodes["#command"].open,"the dialog stays open");''')


def test_enter_in_the_search_field_opens_the_first_result():
    portal(r'''
 let opened=0,stopped=0;nodes.first={click(){opened++;}};
 const key=(id,k,c)=>on.keydown[0]({key:k,isComposing:!!c,target:{id},preventDefault(){stopped++;}});
 key("command-input","Enter");assert.equal(opened,1);assert.equal(stopped,1);
 key("command-input","Enter",true);key("other","Enter");key("command-input","a");assert.equal(opened,1);
 nodes.first=undefined;key("command-input","Enter");''')


def test_a_chosen_tenant_brings_its_resources_into_view():
    portal(r'''click({tenant:"t1"});assert.deepEqual(said,["tenant"]);assert.equal(nodes["#tenant-detail"].scrolled,1);''')


def test_the_portal_on_a_phone_hides_columns_of_the_project_list_alone():
    html = PORTAL.read_text(encoding="utf-8")
    assert ".pult-table th:nth-child(4)" not in html and ".pult-projects th:nth-child(4)" in html
    assert html.count('<table class="pult-table pult-projects">') == 1
    assert ".cost-section .pult-table,.board-extra .pult-table{min-width:640px}" in html


def test_the_portal_says_how_many_waiting_items_it_shows():
    assert "w.length<k.waiting?`${w.length} of ${k.waiting} shown`" in PORTAL.read_text(encoding="utf-8")
