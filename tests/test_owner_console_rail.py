"""The owner console as sections (the owner's yes of 2026-12-05): a rail of eleven sections, one on screen at a time,
the section in the hash, the first screen Waits on you with its counter tiles, the merged sections, and the UI runs
of the dormant UI queue off the page while their routes stay. The page's own script runs under node with a tiny
DOM; nothing is copied from it."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from awb.tcp.web import gateway, owner_actions

PAGE = Path(__file__).resolve().parents[1] / "awb" / "tcp" / "web" / "owner.html"
SECTIONS = ["home", "decisions", "docsrep", "work", "names", "projects", "system", "budget", "lab", "tenants",
            "requests"]
"""The rail in its order, as the owner said yes to it."""
HOMES = {"asks": "work", "queue": "work", "wipe": "names", "intake": "names", "decisions": "decisions",
         "docsrep": "docsrep", "grants": "lab", "sent": "lab", "labruns": "lab", "health": "system",
         "running": "system", "state": "system", "budget": "budget", "customers": "projects",
         "new-project": "projects", "m-upload": "projects", "tenants": "tenants", "requests": "requests"}
"""Every module the old page had, by an id it carries, and the section it lives in now."""

HARNESS = r'''
const assert = require("assert");
const vm = require("vm");
class Element {
  constructor(tag,id) { this.tagName=tag; this.id=id; this.children=[]; this.listeners={}; this.textContent=""; this.className=""; this.hidden=false; this.attrs={}; }
  appendChild(c) { this.children.push(c); c.parent=this; return c; }
  removeChild(c) { this.children.splice(this.children.indexOf(c),1); }
  get firstChild() { return this.children[0]; }
  setAttribute(k,v) { this.attrs[k]=String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(k,f) { (this.listeners[k] ||= []).push(f); }
  focus() { focused=this.id; }
}
let focused=null;
const nodes={};
for (const m of INPUT.html.matchAll(/<([a-z0-9]+)\b([^>]*)\bid="([^"]+)"/g)) nodes[m[3]]=new Element(m[1],m[3]);
for (const m of INPUT.html.matchAll(/<section class="view" id="v-[a-z]+"[^>]*\bhidden/g)) nodes[/id="([^"]+)"/.exec(m[0])[1]].hidden=true;
/* the links of the rail, as the page has them */
for (const m of INPUT.html.matchAll(/<a class="item" href="#([a-z]+)" data-view="([a-z]+)"/g)) {
  const a=new Element("a"); a.attrs["data-view"]=m[2]; a.href="#"+m[1]; nodes.rail.appendChild(a);
}
const document={getElementById:id=>nodes[id],createElement:tag=>new Element(tag),title:""};
const listeners={};
const window={addEventListener:(k,f)=>{(listeners[k] ||= []).push(f);},scrollTo:()=>{}};
const location={hash:INPUT.hash};
function response(data) {return {status:200,ok:true,headers:{get:()=>"application/json"},json:()=>Promise.resolve(data)};}
let calls=[];
function fetch(path,opts) { calls.push(path); return Promise.resolve(response(INPUT.answers[path.split("?")[0]]||{})); }
vm.runInNewContext(INPUT.script,{document,window,location,fetch,setInterval:()=>0,Intl,Date,crypto:{getRandomValues:b=>b}});
const settle=()=>new Promise(resolve=>setImmediate(resolve));
function text(node) {return [node.textContent].concat(node.children.map(text)).join(" ");}
function shown() {return Object.keys(nodes).filter(k=>/^v-/.test(k)&&!nodes[k].hidden).map(k=>k.slice(2));}
function current() {return nodes.rail.children.filter(a=>a.attrs["aria-current"]==="page").map(a=>a.attrs["data-view"]);}
(async()=>{
  await settle(); await settle();
  const out={first:shown(),current:current(),title:document.title,calls};
  for (const h of INPUT.then) { location.hash=h; for (const f of listeners.hashchange||[]) f(); out[h]={shown:shown(),current:current(),focused}; }
  out.tiles=nodes["home-tiles"].children.map(t=>({href:t.href,cls:t.className,text:text(t)}));
  out.counts={}; out.dots={};
  for (const s of INPUT.sections) { out.counts[s]=nodes["n-"+s].textContent; out.dots[s]=nodes["dot-"+s].className; }
  out.docs=nodes["home-docs"].children.map(text); out.docLinks=nodes["home-docs"].children.map(li=>li.children.filter(c=>c.href).map(c=>c.href));
  out.asks=nodes["home-asks"].children.map(text); out.decisions=nodes["home-decisions"].children.map(text);
  out.themes=nodes.theme.children.map(b=>b.value);
  console.log(JSON.stringify(out));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''

STATE = {
    "written": "2026-12-05T18:00:00Z", "stale": False, "csrf": "t", "vault": {"state": "unlocked"},
    "keys": {"state": "unlocked"}, "deployed": {"release": "abc"}, "page": {},
    "dev_asks": [{"code": "tcp-q7m4", "title": "the import stops", "created": "2026-12-04T10:00:00Z",
                  "blocks": True, "reopened": 0}],
    "desk_asks": [{"code": "tcp-ab2c", "title": "a price lookup", "created": "2026-12-03T10:00:00Z",
                   "blocks": False, "reopened": 0}],
    "queue": {"readable": True, "rows": [{"id": "Q-0001", "who": "owner", "project": None, "what": "review",
                                          "next": "read it", "created": "2026-12-01T10:00:00Z",
                                          "next_changed": "2026-12-01T10:00:00Z", "stale": True}]},
    "docs_reports": {"readable": True, "folder": None, "rows": [
        {"id": "DR-0001", "state": "draft", "repo": "r/a", "title": "first", "url": None, "kb": "KB-1",
         "checked": "2026-12-01", "drafted": "2026-12-01"},
        {"id": "DR-0002", "state": "approved", "repo": "r/a", "title": "second", "url": None, "kb": "KB-2",
         "checked": "2026-12-01", "drafted": "2026-12-01"},
        {"id": "DR-0003", "state": "published", "repo": "r/a", "title": "third", "url": None, "kb": "KB-3",
         "checked": "2026-12-01", "drafted": "2026-12-01"}]},
    "wipe_learn": {"learned": 4, "waiting": 9, "refused": 1},
    "budget": {"readable": True, "warnings": ["w"], "proposals": ["p1", "p2"], "subscription": {}, "credit": {},
               "runner": {}, "models": {}},
    "lab_runs": [], "grants": {"readable": True, "bucket": [], "egress": []}, "kept": [],
    "requests": {"readable": True, "since": None, "rows": []},
}
ITEMS = {"items": [{"code": "tcp-q7m4", "item": 0, "handle": "q7m4-1", "text": "owner: one", "has_default": True,
                    "app": "app: x"},
                   {"code": "tcp-q7m4", "item": 1, "handle": "q7m4-2", "text": "owner: two", "has_default": False,
                    "app": "app: x"},
                   {"code": "tcp-ab2c", "item": 0, "handle": "ab2c-1", "text": "owner: three", "has_default": True,
                    "app": "app: x"}], "stale": False}
HEALTH = {"generated_at": "2026-12-05T18:00:00Z", "now": [],
          "health": [{"id": "vault", "label": "Vault", "state": "ok", "value": "unlocked", "detail": None},
                     {"id": "disk", "label": "Disk free", "state": "warn", "value": "9%", "detail": None}]}


def run(hash_="", then=(), answers=None):
    tmp = Path(tempfile.mkdtemp(prefix="owner-rail-"))
    html = PAGE.read_text(encoding="utf-8")
    script = re.search(r"<script>(.*?)</script>", html, re.S)[1]
    answers = answers if answers is not None else {
        "/api/owner/state": STATE, "/api/owner/items": ITEMS, "/api/health": HEALTH,
        "/api/owner/intake": {"customers": []}, "/api/customers": {"customers": []},
        "/api/project-options": {"kinds": [], "tags": []}, "/api/projects": {"projects": []},
        "/api/owner/tenants": {"tenants": []},
        "/api/owner/wipe-review": {"rows": [], "groups": [], "results": [], "running": False}}
    # the input goes through a file: page, script and answers together pass the 128 KiB limit of one argument
    data = tmp / "input.json"
    data.write_text(json.dumps({"html": html, "script": script, "hash": hash_, "then": list(then),
                                "answers": answers, "sections": SECTIONS}), encoding="utf-8")
    result = subprocess.run(["node", "-e", "const INPUT=JSON.parse(require('fs').readFileSync(process.argv[1],"
                             "'utf8'));\n" + HARNESS, str(data)], capture_output=True, text=True, timeout=30)
    shutil.rmtree(tmp, ignore_errors=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_rail_lists_the_eleven_sections_in_order_and_each_has_its_view():
    html = PAGE.read_text(encoding="utf-8")
    rail = re.findall(r'<a class="item" href="#([a-z]+)" data-view="([a-z]+)"', html)
    assert [h for h, _ in rail] == SECTIONS and all(h == v for h, v in rail)
    views = re.findall(r'<section class="view" id="v-([a-z]+)"', html)
    assert views == SECTIONS
    # only the first screen is shown before the script runs: never a page of all sections at once
    assert re.findall(r'<section class="view" id="v-([a-z]+)"(?![^>]*hidden)', html) == ["home"]


@pytest.mark.parametrize("old,section", sorted(HOMES.items()))
def test_every_kept_module_lives_in_its_section(old, section):
    html = PAGE.read_text(encoding="utf-8")
    start = html.index('<section class="view" id="v-%s"' % section)
    end = html.find('<section class="view" id="v-', start + 10)
    assert 'id="%s"' % old in html[start:end if end > 0 else len(html)]


def test_the_first_screen_is_waits_on_you_and_the_hash_chooses_a_section():
    out = run("", ["#docsrep", "#asks", "#wipe", "#nothing-like-this", "#system"])
    assert out["first"] == ["home"] and out["current"] == ["home"] and out["title"].startswith("Waits on you")
    assert out["#docsrep"]["shown"] == ["docsrep"] and out["#docsrep"]["current"] == ["docsrep"]
    assert out["#docsrep"]["focused"] == "t-docsrep"                 # the heading of the section takes the focus
    assert out["#asks"]["shown"] == ["work"] and out["#wipe"]["shown"] == ["names"]     # old names still land
    assert out["#nothing-like-this"]["shown"] == ["home"]
    assert out["#system"]["shown"] == ["system"]
    assert out["themes"] == ["system", "light", "dark"]


def test_a_deep_link_opens_its_section_at_once():
    assert run("#docsrep")["first"] == ["docsrep"]
    assert run("#decisions")["first"] == ["decisions"]


def test_the_counter_tiles_count_what_waits_and_link_to_their_section():
    out = run()
    tiles = {t["href"]: t for t in out["tiles"]}
    assert list(tiles) == ["#decisions", "#docsrep", "#work", "#names", "#budget", "#system"]
    assert " 3 " in tiles["#decisions"]["text"] and "2 with a default" in tiles["#decisions"]["text"]
    assert " 2 " in tiles["#docsrep"]["text"] and "2 of 3 wait for you" in tiles["#docsrep"]["text"]
    assert " 1 " in tiles["#work"]["text"] and "2 open asks, 1 queue rows" in tiles["#work"]["text"]
    assert "crit" in tiles["#work"]["cls"]                                  # an ask blocks: red, not amber
    assert " 9 " in tiles["#names"]["text"] and "warn" in tiles["#names"]["cls"]
    assert "1 warnings, 2 wait on you" in tiles["#budget"]["text"] and "crit" in tiles["#budget"]["cls"]
    assert "0 red, 1 amber" in tiles["#system"]["text"] and "warn" in tiles["#system"]["cls"]
    assert out["counts"]["decisions"] == "3" and out["counts"]["docsrep"] == "2" and out["counts"]["work"] == "3"
    assert out["counts"]["names"] == "9" and out["counts"]["home"] == "8"   # 3 decisions, 2 drafts, 1 blocking ask, 2 proposals
    assert "crit" in out["dots"]["work"] and "warn" in out["dots"]["system"]


def test_the_first_screen_lists_the_waiting_drafts_the_blocking_asks_and_the_decisions_per_project():
    out = run()
    assert len(out["docs"]) == 2 and "DR-0001" in out["docs"][0] and "waits for your yes" in out["docs"][0]
    assert "approved, not posted" in out["docs"][1] and not any("third" in d for d in out["docs"])
    assert out["docLinks"] == [["/docs#DR-0001"], ["/docs#DR-0002"]]      # each opens its draft in the review
    assert len(out["asks"]) == 1 and "the import stops" in out["asks"][0] and "tcp-q7m4" in out["asks"][0]
    assert "tcp-q7m4" in out["decisions"][0] and " 2" in out["decisions"][0] and "tcp-ab2c" in out["decisions"][1]


def test_an_empty_state_says_why_on_the_first_screen():
    state = dict(STATE, dev_asks=[], desk_asks=[], docs_reports={"readable": True, "folder": None, "rows": []},
                 queue={"readable": False, "rows": []})
    out = run(answers={"/api/owner/state": state, "/api/owner/items": {"items": [], "stale": False},
                       "/api/health": HEALTH})
    assert out["docs"] == ["No draft."] and out["asks"] == ["No open ask."]
    assert out["decisions"] == ["No open decision."]
    assert "queue not readable" in [t for t in out["tiles"] if t["href"] == "#work"][0]["text"]


def test_the_ui_runs_left_the_page_and_their_routes_stay():
    """The UI queue is dormant since 2026-11-19: its section and the Publish form left the owner page; the routes
    stay in the owner service and the gateway for the day it comes back (CLAUDE.local, the UI queue)."""
    html = PAGE.read_text(encoding="utf-8")
    for gone in ('id="runs"', 'id="publish"', 'id="pub-code"', "/api/owner/ui-runs", "/api/owner/publish",
                 "UI runs</h2>", "function loadRuns", "function publishRun"):
        assert gone not in html, gone
    assert "/api/owner/ui-runs" in owner_actions.ROUTES
    status = {"written": "2026-12-05T18:00:00Z", "vault": {}, "keys": {}, "deployed": {}, "page": {},
              "ui_runs": [], "intake": []}
    code, data = owner_actions.answer("/api/owner/ui-runs", status, 0.0)
    assert code == 200 and data["runs"] == []
    assert gateway.owner_route_of("GET", "/api/owner/ui-runs") is not None
    assert gateway.owner_route_of("POST", "/api/owner/publish") is not None
    assert "/api/owner/ui-runs" not in run()["calls"]                     # the page no longer asks for them


def test_a_phone_gets_the_rail_as_a_bar_and_no_sideways_scroll_of_the_page():
    css = re.search(r"<style>(.*?)</style>", PAGE.read_text(encoding="utf-8"), re.S)[1]
    phone = css[css.index("@media (max-width:820px)"):]
    assert ".cc .shell{grid-template-columns:minmax(0,1fr)}" in phone
    assert ".cc .rail .items{flex-direction:row;overflow-x:auto" in phone       # the bar scrolls inside itself
    assert ".cc .scroll{overflow-x:auto}" in css and ".cc .scroll table{min-width:" in css
    assert not re.search(r"(?<!\.scroll )table\{min-width", css.replace(".cc .scroll table{min-width", ""))
    # the themes: light, the system dark and an explicit dark choice, from the same tokens as /docs
    assert '@media (prefers-color-scheme:dark){.cc:not([data-theme="light"])' in css
    assert '.cc[data-theme="dark"]' in css
