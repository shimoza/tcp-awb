"""UX review 2026-11-28, the console side of items 4 and 1 (the owner's word of 2026-11-28: every change also shows
in the web console): the owner page prints German time with MEZ or MESZ and the handle of `awb owner answer` after
the project code of a decision. The page's own script runs under node with a tiny DOM; nothing is copied from it."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parents[1] / "awb" / "tcp" / "web" / "owner.html"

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
const row={code:"tcp-q7m4",item:2,handle:"q7m4-417",text:"owner: review ecs-1.",has_default:true,app:"app: SSH host awb-test, folder /work/tcp-q7m4"};
function response(data) {return {status:200,ok:true,headers:{get:()=>"application/json"},json:()=>Promise.resolve(data)};}
function fetch(path,opts) {
  let data={};
  if(path==="/api/owner/state") data={csrf:"c",vault:{state:"locked",since:"2026-11-28T17:01:00Z"},keys:{state:"unlocked"},written:"2026-11-28T18:10:00Z",stale:true};
  if(path==="/api/owner/items") data={items:[row,{...row,code:"tcp-ab2c",item:0,handle:"ab2c-25018",has_default:false},{code:"tcp-x7k2",item:0,text:"an old status file",has_default:false,app:"app"}],stale:true,written:"2026-07-01T17:01:00Z"};
  if(path==="/api/health") data={health:[],now:[{kind:"lab",id:"lab-1",state:"running",end:"2026-11-29T11:50:00Z"}],generated_at:"2026-11-28T18:10:00+00:00"};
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
(async()=>{
 await settle(); await settle();
 if(INPUT.case==="state") {
   const all=Object.values(nodes).map(text).join(" | ");
   assert(all.includes("locked since 2026-11-28 18:01 MEZ"),all);
   assert(!all.includes(" UTC"),all);
 } else if(INPUT.case==="page") {
   assert(text(nodes.now).includes("until 2026-11-29 12:50 MEZ"),text(nodes.now));
   assert(nodes["health-note"].textContent.includes("2026-11-28 19:10 MEZ"));
   assert(nodes["decisions-note"].textContent.includes("2026-07-01 19:01 MESZ"));
   assert(!text(nodes.now).includes("UTC") && !nodes["health-note"].textContent.includes("UTC"));
 } else if(INPUT.case==="handles") {
   const rows=nodes.decisions.children;
   assert.equal(rows.length,3);
   assert.equal(rows[0].children[0].textContent,"tcp-q7m4 q7m4-417");
   assert.equal(rows[1].children[0].textContent,"tcp-ab2c ab2c-25018");
   assert.equal(rows[2].children[0].textContent,"tcp-x7k2");   // a status file without handles: no handle is made up
   assert.equal(rows[0].children[1].textContent,row.text);
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


@pytest.mark.parametrize("case", ["state", "page", "handles"])
def test_the_owner_page_prints_german_time_and_the_handle_the_api_gives(case):
    """Replaces test_the_owner_page_prints_german_time_and_the_handle_of_a_decision (U-1 of the review of
    2026-11-28): the page prints the handle the API gives and builds none from the place of the item."""
    html = PAGE.read_text()
    script = re.search(r"<script>(.*?)</script>", html, re.S)[1]
    result = subprocess.run(["node", "-"], input="const INPUT=" + json.dumps({"case": case, "html": html,
                             "script": script}) + ";\n" + HARNESS, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr


def test_the_decisions_section_says_how_to_answer_by_a_text_handle():
    """Replaces test_the_decisions_section_says_how_to_answer_by_handle (U-1)."""
    html = PAGE.read_text()
    assert "awb owner answer" in html and "q7m4-417 default" in html
    assert "item.item+1" not in html                     # no handle from the place of an item


def test_the_status_file_and_the_api_carry_the_handle_of_the_list(home, monkeypatch):
    """Replaces test_the_handle_of_the_page_is_the_handle_of_the_command (U-1): the decisions of the status file
    carry the handle of `awb owner status`, the contract takes it and refuses another shape."""
    from awb import config, ownerwait, projects, status_shape
    from awb.tcp.web import contract
    from tests import fixtures as fx

    monkeypatch.setattr(config, "is_work_user", lambda: False)
    for name in ("winlab_items", "winlab_ending_items", "winlab_online_items", "tenant_mode_items", "export_items",
                 "lab_run_items"):
        monkeypatch.setattr(ownerwait, name, lambda *a, **k: [])
    proj = projects.spawn(home, "project", "move two app clusters to managed k8s", fx.CUSTOMER_CODE, home.register)
    (Path(proj.path) / "OPEN.md").write_text("## Owner\n\n- Decide the region. Default: eu-de\n", encoding="utf-8")
    rows = ownerwait.page_items(home)
    listed, _ = ownerwait.collect(home)
    assert [r["handle"] for r in rows] == [it.handle for it in listed if it.kind == "owner"] and rows[0]["handle"]
    ownerwait._validate_decisions({"decisions": rows})
    data = {"items": rows, "written": "2026-11-28T18:10:00+00:00", "stale": False}
    assert contract.validate(contract.build(), data, contract.ref("OwnerItems")) == []
    old = [{k: v for k, v in rows[0].items() if k != "handle"}]
    ownerwait._validate_decisions({"decisions": old})                       # a status file of before still reads
    for bad in ("q7m4-3", "tcp-q7m4", 417):
        with pytest.raises(status_shape.StatusError):
            ownerwait._validate_decisions({"decisions": [dict(rows[0], handle=bad)]})
    assert contract.validate(contract.build(), {**data, "items": [dict(rows[0], handle="q7m4-3")]},
                             contract.ref("OwnerItems")) != []
