"""Console gap 1 of 2026-11-28: the owner page shows `running` and `ended` of GET /api/owner/state, the two blocks
`awb owner status` opens with. The answer carried both and the page dropped them, so a transfer, a lab run, the
budget switch, a lapsed login and every red end of the day were on no page. The page's own script runs under node
with a tiny DOM. The last test holds the page to the answer: every field of the owner state is read by the page or
named in STATE_NOT_SHOWN with its reason, so a field that is served and dropped is a red test."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from awb import events, status_shape
from awb.tcp.web import contract

PAGE = Path(__file__).resolve().parents[1] / "awb" / "tcp" / "web" / "owner.html"

STATE_NOT_SHOWN: dict[str, str] = {}
"""Fields of GET /api/owner/state the owner page does not read, each with the reason why not."""

HARNESS = r'''
const assert = require("assert");
const vm = require("vm");
class Element {
  constructor(tag) { this.tagName=tag; this.children=[]; this.listeners={}; this.textContent=""; this.className=""; }
  appendChild(c) { this.children.push(c); return c; }
  removeChild(c) { this.children.splice(this.children.indexOf(c),1); }
  get firstChild() { return this.children[0]; }
  setAttribute(k,v) { this[k]=v; }
  addEventListener(k,f) { (this.listeners[k] ||= []).push(f); }
}
const nodes={};
for (const id of INPUT.html.matchAll(/id="([^"]+)"/g)) nodes[id[1]]=new Element("div");
const document={getElementById:id=>nodes[id],createElement:tag=>new Element(tag)};
function response(data) {return {status:200,ok:true,headers:{get:()=>"application/json"},json:()=>Promise.resolve(data)};}
function fetch(path,opts) {
  let data={};
  if(path==="/api/owner/state") data=Object.assign({csrf:"c",vault:{state:"unlocked"},keys:{state:"unlocked"},written:"2026-11-28T18:10:00Z",stale:false},INPUT.state);
  if(path==="/api/owner/items") data={items:[]};
  if(path==="/api/health") data={health:[],now:[],generated_at:"2026-11-28T18:10:00Z"};
  if(path.endsWith("ui-runs")) data={runs:[]};
  if(path.endsWith("intake")||path.endsWith("customers")) data={customers:[]};
  if(path.endsWith("project-options")) data={kinds:[],tags:[]};
  if(path.endsWith("projects")) data={projects:[]};
  if(path.endsWith("tenants")) data={tenants:[]};
  return Promise.resolve(response(data));
}
const ctx={document,fetch,location:{},setInterval:()=>0,Intl,Date};
vm.runInNewContext(INPUT.script,ctx);
const settle=()=>new Promise(resolve=>setImmediate(resolve));
function text(node) {return node.textContent+node.children.map(text).join(" ");}
function marks(node) {return (/\bmark\b/.test(node.className)?[node.textContent+":"+node.className]:[]).concat(...node.children.map(marks));}
(async()=>{
 await settle(); await settle();
 const out={};
 for (const id of ["running","ended"]) out[id]=nodes[id].children.map(tr=>({cells:tr.children.map(text),marks:marks(tr)}));
 out.note=nodes["ended-note"].textContent;
 console.log(JSON.stringify(out));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


def render(state: dict) -> dict:
    html = PAGE.read_text()
    script = re.search(r"<script>(.*?)</script>", html, re.S)[1]
    result = subprocess.run(["node", "-"], input="const INPUT=" + json.dumps({"state": state, "html": html,
                             "script": script}) + ";\n" + HARNESS, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


RUNNING = [
    {"kind": "transfer", "id": "lab-1@4242", "project": "tcp-q7m4", "since": "2026-11-28T17:01:00Z", "eta": None,
     "overdue": False},
    {"kind": "labrun", "id": "run-20261128-071500-ab2c", "project": "tcp-ab2c", "since": "2026-11-28T07:15:00Z",
     "eta": None, "overdue": False},
    {"kind": "budget", "id": "key-fallback", "project": None, "since": "2026-11-28T16:00:00Z",
     "eta": "2026-11-28T17:30:00Z", "overdue": True},
    {"kind": "login", "id": "build-user", "project": None, "since": "2026-11-28T15:00:00Z", "eta": None,
     "overdue": False}]


def test_the_owner_page_lists_what_runs_now_with_start_eta_and_overdue():
    out = render({"running": RUNNING, "ended": []})
    rows = out["running"]
    assert [r["cells"][:3] for r in rows] == [
        ["winlab transfer", "lab-1@4242", "tcp-q7m4"], ["lab run", "run-20261128-071500-ab2c", "tcp-ab2c"],
        ["build budget", "key-fallback", "-"], ["login", "build-user", "-"]]
    assert rows[0]["cells"][3].startswith("2026-11-28 18:01 MEZ") and rows[0]["cells"][4] == "-"
    assert rows[2]["cells"][4].startswith("2026-11-28 18:30 MEZ") and rows[2]["marks"] == ["overdue:mark warn"]
    assert rows[0]["marks"] == []
    assert "Nothing ended" in out["ended"][0]["cells"][0]


def test_the_owner_page_lists_every_end_that_is_not_ok_and_five_ok_ones():
    ended = [{"kind": "job", "id": "awb-job-%d" % n, "project": None, "start": "2026-11-28T0%d:00:00Z" % n,
              "end": "2026-11-28T0%d:30:00Z" % n, "outcome": "ok"} for n in range(1, 8)]
    ended += [
        {"kind": "task", "id": "B-120", "project": None, "start": None, "end": "2026-11-28T00:10:00Z",
         "outcome": "red"},
        {"kind": "check", "id": "C-430", "project": None, "start": None, "end": "2026-11-28T00:20:00Z",
         "outcome": "stopped"},
        {"kind": "labrun", "id": "run-1", "project": "tcp-q7m4", "start": None, "end": "2026-11-28T00:30:00Z",
         "outcome": "needs-you"},
        # the same item ended twice: one line, the latest end
        {"kind": "task", "id": "B-121", "project": None, "start": None, "end": "2026-11-28T00:40:00Z",
         "outcome": "red"},
        {"kind": "task", "id": "B-121", "project": None, "start": None, "end": "2026-11-28T09:00:00Z",
         "outcome": "ok"}]
    ended.sort(key=lambda r: r["end"])
    out = render({"running": [], "ended": ended})
    rows = out["ended"]
    ids = [r["cells"][1] for r in rows]
    assert ids == ["B-121", "awb-job-7", "awb-job-6", "awb-job-5", "awb-job-4", "run-1", "C-430", "B-120"]
    assert out["note"] == "and 3 more ended ok"
    by = {r["cells"][1]: r for r in rows}
    assert by["B-120"]["marks"] == ["red:mark bad"] and by["C-430"]["marks"] == ["stopped:mark warn"]
    assert by["run-1"]["marks"] == ["needs-you:mark bad"] and by["run-1"]["cells"][2] == "tcp-q7m4"
    assert by["B-121"]["cells"][4] == "ok" and by["B-121"]["marks"] == []
    assert by["awb-job-7"]["cells"][3] == "2026-11-28 08:30 MEZ (started 2026-11-28 08:00 MEZ)"
    assert "Nothing runs" in out["running"][0]["cells"][0]


@pytest.mark.parametrize("kind", events.KINDS)
def test_the_page_names_a_kind_as_awb_owner_status_does(kind):
    eid = {"budget": "key-cap", "login": "build-user"}.get(kind, "x-1")
    out = render({"running": [{"kind": kind, "id": eid, "project": None, "since": "2026-11-28T17:01:00Z",
                               "eta": None, "overdue": False}], "ended": []})
    assert out["running"][0]["cells"][0] == events.KIND_SHOWN[kind]
    assert events.ENDED_OK_MAX == int(re.search(r"ENDED_OK_MAX=(\d+)", PAGE.read_text())[1])


def test_every_field_of_the_owner_state_is_read_by_the_page_or_named_with_a_reason():
    """Planted case: a new field of OwnerState in the contract that the page never reads."""
    script = re.search(r"<script>(.*?)</script>", PAGE.read_text(), re.S)[1]
    fields = set(contract._schemas()["OwnerState"]["properties"])
    assert {"running", "ended"} <= fields
    read = {f for f in fields if re.search(r"\bs\.%s\b" % re.escape(f), script)}
    assert not set(STATE_NOT_SHOWN) & read, "a field the page reads leaves STATE_NOT_SHOWN"
    assert fields - read - set(STATE_NOT_SHOWN) == set()
    # the rows too: every key of a running and an ended row
    for keys, name in ((status_shape.RUNNING_KEYS, "running"), (status_shape.ENDED_KEYS, "ended")):
        for key in keys:
            assert re.search(r"\bi\.%s\b" % key, script), "%s.%s is not shown" % (name, key)
