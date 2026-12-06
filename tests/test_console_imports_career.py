"""Console gaps 8 and 11 of 2026-11-28. Gap 8: which import to redo took a terminal (`awb import CODE
--redo-list`); now the intake rows of the status file carry `imports` and the Intake table prints them under the
customer. Gap 11: whether this week's career feed was written was on no page; now the owner state carries
`career_feed` and the State tiles show it. Temporary folders, the fixture register and invented codes only."""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import time
from pathlib import Path

import pytest

from awb import career, importcmd, ownerwait
from awb.status_shape import StatusError
from awb.tcp import owner, ownerextra
from awb.tcp.web import contract, owner_actions
from tests import fixtures as fx
from tests.test_web_owner_api import status_doc

PAGE = Path(__file__).resolve().parents[1] / "awb" / "tcp" / "web" / "owner.html"
REPO = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- gap 8: the imports of a customer


def test_the_intake_rows_carry_the_first_five_lines_of_the_redo_list(home, monkeypatch):
    found = [("2026-11-%02d-101500" % day, [("F-AAAA", Path("x"))] * (day % 3 + 1), {"F-AAAA": "a/b"} if day % 2
              else {}) for day in range(27, 20, -1)]
    asked = []

    def imports(p, customer):
        asked.append(customer)
        return found if customer == fx.CUSTOMER_CODE else []

    monkeypatch.setattr(importcmd, "_imports", imports)
    monkeypatch.setattr(owner, "read_counts", lambda p: {fx.CUSTOMER_CODE: {"waiting": 2, "time": None},
                                                         "CUST-AB2C": {"waiting": 0, "time": None}})
    found_imports = owner.imports(home)
    assert sorted(asked) == sorted(["CUST-AB2C", fx.CUSTOMER_CODE])
    assert set(found_imports) == {fx.CUSTOMER_CODE}
    imports = found_imports[fx.CUSTOMER_CODE]
    assert [i["n"] for i in imports] == [1, 2, 3, 4, 5]
    assert imports[0] == {"n": 1, "stamp": "2026-11-27-101500", "files": 1, "folder": True}
    assert imports[1] == {"n": 2, "stamp": "2026-11-26-101500", "files": 3, "folder": False}
    # the numbers and stamps are the ones --redo-list prints
    lines = importcmd.redo_list(home, fx.CUSTOMER_CODE)
    assert [line.split()[:2] for line in lines[:5]] == [[str(i["n"]), i["stamp"]] for i in imports]
    rows = owner.intake(home)
    assert all(set(r) == {"customer", "waiting", "time"} for r in rows)           # the intake rows stay as they were
    status = status_doc(intake=rows, imports=found_imports)
    ownerwait.validate_status(status)
    served = {r["customer"]: r for r in owner_actions.answer("/api/owner/intake", status, time.time())[1]["customers"]}
    assert served[fx.CUSTOMER_CODE]["imports"] == imports and "imports" not in served["CUST-AB2C"]
    assert all("imports" not in r for r in owner_actions.answer("/api/owner/intake", status_doc(intake=rows),
                                                              time.time())[1]["customers"])
    # a reader that fails gives no imports and never stops the status
    monkeypatch.setattr(importcmd, "_imports", lambda p, c: 1 / 0)
    assert owner.imports(home) == {}


@pytest.mark.parametrize("change", [
    lambda d: d[fx.CUSTOMER_CODE][0].update(n=2),
    lambda d: d[fx.CUSTOMER_CODE][0].update(stamp="2026-11-27"),
    lambda d: d[fx.CUSTOMER_CODE][0].update(files=-1),
    lambda d: d[fx.CUSTOMER_CODE][0].update(folder="yes"),
    lambda d: d[fx.CUSTOMER_CODE][0].update(path="in/a.pdf"),
    lambda d: d.update({fx.CUSTOMER_CODE: [dict(d[fx.CUSTOMER_CODE][0], n=n) for n in range(1, 7)]}),
    lambda d: d.update({"tcp-q7m4": d[fx.CUSTOMER_CODE]}),
    lambda d: d.update({"CUST-AB2C": []}),
])
def test_imports_of_another_shape_are_refused(change, tmp_path):
    imports = {fx.CUSTOMER_CODE: [{"n": 1, "stamp": "2026-11-27-101500", "files": 3, "folder": True}]}
    ownerwait.validate_status(status_doc(imports=imports))
    bad = json.loads(json.dumps(imports))
    change(bad)
    with pytest.raises(StatusError):
        ownerwait.validate_status(status_doc(imports=bad))
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status_doc(imports=bad)))
    assert owner_actions.read_status(path) is None


# --------------------------------------------------------------------------- gap 11: the career feed


def at(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text).replace(tzinfo=dt.timezone.utc)


def test_the_career_feed_of_the_week_its_records_and_late_after_saturday_noon(home):
    folder = home.shared / career.FEED_DIR
    # no folder: nothing yet, late only after Saturday 12:00 German time (11:00 UTC in winter)
    assert ownerextra.career_feed(home, at("2026-11-27T10:00:00")) == {"date": None, "records": None, "late": False}
    assert ownerextra.career_feed(home, at("2026-11-28T10:59:00"))["late"] is False
    assert ownerextra.career_feed(home, at("2026-11-28T11:00:00"))["late"] is True
    folder.mkdir(parents=True)
    (folder / (career.FEED_NAME % "2026-11-20")).write_text(
        "# evidence\n\n## Changes since the last feed\n\n- none\n\n## ev-0001\ntext\n\n## ev-0002\ntext\n")
    (folder / "cv-evidence-2026-13-40.md").write_text("## ev-1\n")              # no date: left out
    (folder / "notes.md").write_text("## ev-1\n")
    last_week = ownerextra.career_feed(home, at("2026-11-27T18:00:00"))         # Friday evening, not late yet
    assert last_week == {"date": "2026-11-20", "records": 2, "late": False}
    assert ownerextra.career_feed(home, at("2026-11-29T09:00:00")) == {"date": "2026-11-20", "records": 2,
                                                                         "late": True}
    (folder / (career.FEED_NAME % "2026-11-27")).write_text("## ev-0001\nt\n## ev-0002\nt\n## ev-0003\nt\n")
    assert ownerextra.career_feed(home, at("2026-11-29T09:00:00")) == {"date": "2026-11-27", "records": 3,
                                                                         "late": False}
    # Monday of the next week: the feed of last Friday is last week's, not late before Saturday
    assert ownerextra.career_feed(home, at("2026-11-30T09:00:00"))["late"] is False


def test_the_status_and_the_owner_state_carry_the_career_feed(tmp_path):
    feed = {"date": "2026-11-27", "records": 41, "late": False}
    status = status_doc(career_feed=feed)
    ownerwait.validate_status(status)
    assert owner_actions.answer("/api/owner/state", status, time.time())[1]["career_feed"] == feed
    old = owner_actions.answer("/api/owner/state", status_doc(), time.time())[1]
    assert old["career_feed"] == {"date": None, "records": None, "late": False}
    for bad in ({"date": "27.11.2026", "records": 1, "late": False}, {"date": None, "records": -1, "late": False},
                {"date": None, "records": None, "late": "no"}, {"date": None, "records": None}, []):
        with pytest.raises(StatusError):
            ownerwait.validate_status(status_doc(career_feed=bad))
    doc = contract.build()
    schemas = doc["components"]["schemas"]
    assert "career_feed" in schemas["OwnerState"]["properties"] and "imports" in schemas["IntakeCount"]["properties"]
    assert "imports" not in schemas["IntakeCount"]["required"]
    assert contract.check(doc) == []
    assert (REPO / "docs" / "api" / "openapi.yaml").read_text(encoding="utf-8") == contract.to_yaml(doc)


# --------------------------------------------------------------------------- the page

HARNESS = r'''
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
  if(path.endsWith("intake")) data={customers:INPUT.customers};
  if(path.endsWith("customers")) data={customers:[]};
  if(path.endsWith("project-options")) data={kinds:[],tags:[]};
  if(path.endsWith("projects")) data={projects:[]};
  if(path.endsWith("tenants")) data={tenants:[]};
  return Promise.resolve(response(data));
}
vm.runInNewContext(INPUT.script,{document,fetch,location:{},setInterval:()=>0,Intl,Date});
const settle=()=>new Promise(resolve=>setImmediate(resolve));
function text(node) {return node.textContent+node.children.map(text).join(" ");}
(async()=>{
 await settle(); await settle(); await settle();
 console.log(JSON.stringify({
   intake:nodes.intake.children.map(tr=>tr.children.map(td=>[text(td),td.colSpan||1,td.className])),
   tiles:nodes.state.children.map(d=>[d.children[0].textContent,d.children[1].textContent,d.children[1].className])}));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


def render(state: dict, customers: list) -> dict:
    html = PAGE.read_text()
    script = re.search(r"<script>(.*?)</script>", html, re.S)[1]
    result = subprocess.run(["node", "-"], input="const INPUT=" + json.dumps({"state": state, "customers": customers,
                             "html": html, "script": script}) + ";\n" + HARNESS,
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_page_prints_the_imports_under_the_customer_and_the_career_tile():
    customers = [{"customer": "CUST-Q7M4", "waiting": 3, "time": "2026-11-28T09:12:40Z", "imports": [
        {"n": 1, "stamp": "2026-11-27-101500", "files": 3, "folder": True},
        {"n": 2, "stamp": "2026-11-20-083000", "files": 1, "folder": False}]},
        {"customer": "CUST-AB2C", "waiting": 0, "time": None}]
    out = render({"career_feed": {"date": "2026-11-27", "records": 41, "late": False}}, customers)
    assert len(out["intake"]) == 3
    more = out["intake"][1]
    assert more == [["imports: 1 2026-11-27-101500 (3 files, folder) · 2 2026-11-20-083000 (1 file)", 3,
                     "muted mono"]]
    assert out["intake"][2][0][0] == "CUST-AB2C"
    tiles = {t[0]: t[1:] for t in out["tiles"]}
    assert tiles["Career feed"] == ["2026-11-27, 41 records", "ok"]
    late = render({"career_feed": {"date": "2026-11-20", "records": 2, "late": True}}, [])
    assert {t[0]: t[1:] for t in late["tiles"]}["Career feed"] == ["not written this week (last 2026-11-20)", "warn"]
    none = render({}, [])
    assert {t[0]: t[1:] for t in none["tiles"]}["Career feed"] == ["none yet", "muted"]
