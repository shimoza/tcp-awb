"""Console gaps 6 and 9 of 2026-11-28. Gap 6: he decides grants and closes and the console showed neither the grants
(bucket, egress) nor what blocks a close (a bucket grant, a kept bucket). Gap 9: an open lab run of a project, which
costs money on the lab tenant, was on no page. Now the status file carries `grants`, `kept` and `lab_runs`, the
owner page shows them and the owner's timer writes a summary per project into the shared side that the project API
serves as `holds`. A temporary vault and shared side, invented codes and hosts only."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import time
from pathlib import Path

import pytest

from awb import labruns, ownerwait
from awb.status_shape import StatusError
from awb.tcp import bucketgrant, owner, ownerextra
from awb.tcp.web import contract, owner_actions, projects_api
from tests import fixtures as fx
from tests.test_web_owner_api import status_doc

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / "awb" / "tcp" / "web"
CODE, OTHER = "tcp-q7m4", "tcp-k2wd"
TENANT = fx.TENANT_ONE_NEW
NOW = dt.datetime(2026, 11, 28, 12, 0, 0, tzinfo=dt.timezone.utc)
RUN = "run-20261128-071500-ab2c"


def plain(text):
    return text, None


def plant(home, tmp_path) -> Path:
    bucketgrant.path(home).parent.mkdir(parents=True, exist_ok=True)
    bucketgrant.path(home).write_text(json.dumps([
        {"tenant": TENANT, "bucket": "lab-images", "project": CODE, "word": "yes, give it the image bucket",
         "day": "2026-11-27"},
        {"tenant": TENANT, "bucket": "backup-probe", "project": OTHER, "word": "ok", "day": "2026-11-28"}]))
    folder = tmp_path / "owner-config"
    folder.mkdir(mode=0o700)
    grants = folder / "egress-grants.tsv"
    grants.write_text("docs.example.org\t%s\t2026-12-05\t2026-11-28\tthe vendor guide\n"
                      "old.example.org\t%s\t2026-11-20\t2026-11-10\tan old one\n" % (CODE, OTHER))
    os.chmod(grants, 0o600)
    labruns.save_kept(home, CODE, [
        {"tenant": TENANT, "region": "eu-de", "kind": "obs bucket", "name": "awb-lab-kept-one", "run": RUN,
         "date": "2026-11-26", "deletes": []},
        {"tenant": TENANT, "region": "eu-de", "kind": "obs bucket", "name": "awb-lab-kept-two", "run": RUN,
         "date": "2026-11-27", "deletes": []}])
    labruns.save(home, {"id": RUN, "project": CODE, "tenant": TENANT, "note": "", "state": "open",
                        "started": "2026-11-28T07:15:00Z", "started_ts": 1795850100.0, "calls": 12,
                        "created": [{"label": "ecs", "state": "live"}, {"label": "eip", "state": "deleted"},
                                    {"label": "evs", "state": "failed"}]})
    labruns.save(home, {"id": "run-20261120-071500-zz22", "project": OTHER, "tenant": TENANT, "note": "",
                        "state": "ended", "started": "2026-11-20T07:15:00Z", "started_ts": 1.0, "calls": 3,
                        "created": []})
    return folder


def test_the_grants_the_kept_buckets_and_the_open_runs(home, tmp_path):
    folder = plant(home, tmp_path)
    data = ownerextra.grants(home, plain, folder, NOW.timestamp())
    assert data["readable"] is True
    assert data["bucket"] == [
        {"tenant": TENANT, "bucket": "backup-probe", "project": OTHER, "day": "2026-11-28", "word": "ok",
         "withheld": None},
        {"tenant": TENANT, "bucket": "lab-images", "project": CODE, "day": "2026-11-27",
         "word": "yes, give it the image bucket", "withheld": None}]
    assert data["egress"] == [
        {"host": "old.example.org", "project": OTHER, "until": "2026-11-20", "active": False, "why": "an old one",
         "withheld": None},
        {"host": "docs.example.org", "project": CODE, "until": "2026-12-05", "active": True,
         "why": "the vendor guide", "withheld": None}]
    kept = ownerextra.kept(home)
    assert kept == [
        {"project": CODE, "tenant": TENANT, "region": "eu-de", "bucket": "awb-lab-kept-one", "run": RUN,
         "date": "2026-11-26"},
        {"project": CODE, "tenant": TENANT, "region": "eu-de", "bucket": "awb-lab-kept-two", "run": RUN,
         "date": "2026-11-27"}]
    runs = ownerextra.lab_runs(home, kept)
    assert len(runs) == 1 and runs[0]["last_call"] is not None
    assert {k: v for k, v in runs[0].items() if k != "last_call"} == {
        "project": CODE, "id": RUN, "tenant": TENANT, "started": "2026-11-28T07:15:00Z", "calls": 12,
        "live_creates": 2, "kept": 2}
    # a text with a finding is withheld with its class, the row stays
    held = ownerextra.grants(home, lambda text: (None, "name") if "image" in text else (text, None), folder,
                             NOW.timestamp())
    assert held["bucket"][1]["word"] is None and held["bucket"][1]["withheld"] == "name"
    assert held["bucket"][0]["word"] == "ok"
    # a grants file that is there and broken is never shown as "no grant" (C-47)
    bucketgrant.path(home).write_text("{broken")
    broken = ownerextra.grants(home, plain, folder, NOW.timestamp())
    assert broken["bucket"] == [] and broken["readable"] is False and len(broken["egress"]) == 2


def test_the_status_file_and_the_owner_state_carry_them(home, tmp_path, monkeypatch):
    folder = plant(home, tmp_path)
    monkeypatch.setattr(owner, "EGRESS_FOLDER", folder)
    queue = tmp_path / "q" / "queue.tsv"
    queue.parent.mkdir()
    monkeypatch.setenv("AWB_WORK_QUEUE", str(queue))
    for name, value in (("daemons", {"vault": status_doc()["vault"], "keys": status_doc()["keys"]}),
                        ("deployed", status_doc()["deployed"]), ("page", status_doc()["page"]), ("ui_runs", [])):
        monkeypatch.setattr(owner, name, lambda *a, _value=value, **k: _value)
    monkeypatch.setattr(ownerwait, "page_items", lambda p: [])
    data = owner.collect(home)
    assert [g["bucket"] for g in data["grants"]["bucket"]] == ["backup-probe", "lab-images"]
    assert [k["bucket"] for k in data["kept"]] == ["awb-lab-kept-one", "awb-lab-kept-two"]
    assert [r["id"] for r in data["lab_runs"]] == [RUN]
    path = tmp_path / "status.json"
    owner.write(data, path, checker=lambda text: "passed")
    assert owner_actions.read_status(path) == data
    code, state = owner_actions.answer("/api/owner/state", data, time.time())
    assert code == 200 and state["grants"] == data["grants"] and state["kept"] == data["kept"]
    assert state["lab_runs"] == data["lab_runs"]
    # a status file of before: empty lists, readable
    old = owner_actions.answer("/api/owner/state", status_doc(), time.time())[1]
    assert old["grants"] == {"readable": True, "bucket": [], "egress": []} and old["kept"] == []
    assert old["lab_runs"] == []
    # the name check of the whole status cannot run: his word and the reason are withheld
    owner.write(data, path, checker=lambda text: "unavailable")
    held = owner_actions.read_status(path)
    assert held["grants"]["bucket"][0]["word"] is None and held["grants"]["bucket"][0]["withheld"] == "unavailable"
    assert held["grants"]["egress"][0]["why"] is None and held["grants"]["bucket"][0]["bucket"] == "backup-probe"
    # within five minutes the timer reuses them from its own file and reads no grant again
    owner.write(data, path, checker=lambda text: "passed")
    monkeypatch.setattr(ownerextra, "grants", lambda *a, **k: pytest.fail("rebuilt"))
    again = owner._extras(home, path, data["lists_built"])
    assert again["grants"] == data["grants"] and again["lab_runs"] == data["lab_runs"]


GOOD = {"grants": {"readable": True,
                   "bucket": [{"tenant": TENANT, "bucket": "lab-images", "project": CODE, "day": "2026-11-27",
                               "word": "yes", "withheld": None}],
                   "egress": [{"host": "docs.example.org", "project": CODE, "until": "2026-12-05", "active": True,
                               "why": "the vendor guide", "withheld": None}]},
        "kept": [{"project": CODE, "tenant": TENANT, "region": "eu-de", "bucket": "awb-lab-kept-one", "run": RUN,
                  "date": "2026-11-26"}],
        "lab_runs": [{"project": CODE, "id": RUN, "tenant": TENANT, "started": "2026-11-28T07:15:00Z",
                      "last_call": "2026-11-28T09:00:00Z", "calls": 12, "live_creates": 2, "kept": 1}]}


@pytest.mark.parametrize("change", [
    lambda s: s["grants"]["bucket"][0].update(tenant="tenant one"),
    lambda s: s["grants"]["bucket"][0].update(bucket="../x"),
    lambda s: s["grants"]["bucket"][0].update(word="a\nb"),
    lambda s: s["grants"]["bucket"][0].update(withheld="name"),
    lambda s: s["grants"]["egress"][0].update(host="not a host"),
    lambda s: s["grants"]["egress"][0].update(active="yes"),
    lambda s: s["grants"].update(readable=1),
    lambda s: s["grants"].update(extra=[]),
    lambda s: s["kept"][0].update(project="TCP-1"),
    lambda s: s["kept"][0].update(date="26.11.2026"),
    lambda s: s["lab_runs"][0].update(id="run-1"),
    lambda s: s["lab_runs"][0].update(calls=-1),
    lambda s: s["lab_runs"][0].update(note="free text"),
    lambda s: s.update(kept={}),
])
def test_a_grant_a_kept_bucket_or_a_run_of_another_shape_is_refused(change, tmp_path):
    good = status_doc(**json.loads(json.dumps(GOOD)))
    ownerwait.validate_status(good)
    bad = json.loads(json.dumps(good))
    change(bad)
    with pytest.raises(StatusError):
        ownerwait.validate_status(bad)
    path = tmp_path / "status.json"
    path.write_text(json.dumps(bad))
    assert owner_actions.read_status(path) is None


def test_the_summary_for_the_project_pages_is_written_read_and_goes_stale(home, tmp_path):
    folder = plant(home, tmp_path)
    grants = ownerextra.grants(home, plain, folder, NOW.timestamp())
    kept = ownerextra.kept(home)
    summary = ownerextra.holds(grants, kept, ownerextra.lab_runs(home, kept), NOW)
    assert "word" not in json.dumps(summary) and "yes, give it" not in json.dumps(summary)
    assert ownerextra.write_holds(home, summary) is False                       # the seal makes the folder, never we
    assert projects_api.holds_for(CODE, home, NOW) is None                      # not measured
    ownerextra.holds_path(home).parent.mkdir(parents=True)
    assert ownerextra.write_holds(home, summary) is True
    assert oct(ownerextra.holds_path(home).stat().st_mode & 0o777) == "0o640"
    hold = projects_api.holds_for(CODE, home, NOW)
    assert hold["bucket_grants"] == [{"tenant": TENANT, "bucket": "lab-images"}]
    assert hold["kept_buckets"] == ["awb-lab-kept-one", "awb-lab-kept-two"]
    assert hold["lab_run"]["id"] == RUN and hold["lab_run"]["live_creates"] == 2 and hold["lab_run"]["kept"] == 2
    assert projects_api.holds_for(OTHER, home, NOW) == {
        "bucket_grants": [{"tenant": TENANT, "bucket": "backup-probe"}], "kept_buckets": [], "lab_run": None}
    # a project the summary does not name holds nothing; an old summary is not a measurement
    assert projects_api.holds_for("tcp-ab2c", home, NOW) == {"bucket_grants": [], "kept_buckets": [],
                                                             "lab_run": None}
    assert projects_api.holds_for(CODE, home, NOW + dt.timedelta(hours=4)) is None
    # an entry of another shape is left out, the others stay
    data = json.loads(ownerextra.holds_path(home).read_text())
    data["projects"][CODE]["kept_buckets"] = ["../../etc"]
    ownerextra.holds_path(home).write_text(json.dumps(data))
    assert projects_api.holds_for(CODE, home, NOW) == {"bucket_grants": [], "kept_buckets": [], "lab_run": None}
    assert projects_api.holds_for(OTHER, home, NOW)["bucket_grants"]


def test_the_contract_carries_the_grants_the_kept_buckets_the_runs_and_the_holds():
    doc = contract.build()
    schemas = doc["components"]["schemas"]
    state = schemas["OwnerState"]
    assert {"grants", "kept", "lab_runs"} <= set(state["properties"])
    assert not {"grants", "kept", "lab_runs"} & set(state["required"])
    for name in ("ProjectSummary", "ProjectDetail"):
        assert "holds" in schemas[name]["properties"] and "holds" not in schemas[name]["required"]
    assert contract.validate(doc, GOOD["grants"], contract.ref("OwnerGrants")) == []
    assert contract.check(doc) == []
    assert (REPO / "docs" / "api" / "openapi.yaml").read_text(encoding="utf-8") == contract.to_yaml(doc)


def node(script: str) -> dict:
    out = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, timeout=15)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_project_page_says_what_blocks_a_close_and_shows_the_open_run():
    portal = (WEB / "portal.html").read_text(encoding="utf-8")
    fn = re.search(r"function holdsBlock\(p\)\{.*\}\n", portal)[0]
    helpers = "const esc=s=>String(s);const pultTime=t=>'T('+t+')';"
    hold = {"bucket_grants": [{"tenant": TENANT, "bucket": "lab-images"}],
            "kept_buckets": ["awb-lab-kept-one", "awb-lab-kept-two"],
            "lab_run": {"id": RUN, "tenant": TENANT, "started": "2026-11-28T07:15:00Z",
                        "last_call": "2026-11-28T09:00:00Z", "calls": 12, "live_creates": 2, "kept": 2}}
    out = node(helpers + fn + "console.log(JSON.stringify([holdsBlock(%s),holdsBlock({code:'tcp-q7m4',holds:null}),"
               "holdsBlock({code:'tcp-q7m4',holds:{bucket_grants:[],kept_buckets:[],lab_run:null}}),"
               "holdsBlock({code:'tcp-q7m4'})]));" % json.dumps({"code": CODE, "holds": hold}))
    full, unknown, clean, old = out
    assert "close is blocked by: 1 bucket grant, 2 kept buckets" in full
    assert "awb tenant bucket-revoke %s lab-images" % TENANT in full
    assert "awb lab kept drop awb-lab-kept-one" in full and "awb lab kept drop awb-lab-kept-two" in full
    assert "Lab run <code>%s</code>" % RUN in full and "2 live creates" in full and "12 calls" in full
    assert "T(2026-11-28T07:15:00Z)" in full and "T(2026-11-28T09:00:00Z)" in full
    assert unknown == "" and clean == "" and old == ""                           # not measured: nothing is claimed
    assert "${holdsBlock(p)}" in portal


OWNER_HARNESS = r'''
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
vm.runInNewContext(INPUT.script,{document,fetch,location:{},setInterval:()=>0,Intl,Date});
const settle=()=>new Promise(resolve=>setImmediate(resolve));
function text(node) {return node.textContent+node.children.map(text).join(" ");}
(async()=>{
 await settle(); await settle();
 const rows=id=>nodes[id].children.map(tr=>tr.children.map(text));
 console.log(JSON.stringify({grants:rows("grants"),runs:rows("labruns"),note:nodes["grants-note"].textContent}));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


def owner_page(state: dict) -> dict:
    html = (WEB / "owner.html").read_text()
    script = re.search(r"<script>(.*?)</script>", html, re.S)[1]
    return node("const INPUT=" + json.dumps({"state": state, "html": html, "script": script}) + ";\n"
                + OWNER_HARNESS)


def test_the_owner_page_lists_grants_kept_buckets_and_lab_runs():
    state = json.loads(json.dumps(GOOD))
    state["grants"]["egress"].append({"host": "old.example.org", "project": OTHER, "until": "2026-11-20",
                                      "active": False, "why": None, "withheld": "name"})
    out = owner_page(state)
    assert out["grants"] == [
        ["bucket grant", TENANT, "lab-images", CODE, "2026-11-27", "yes"],
        ["egress grant", "docs.example.org", "-", CODE, "until 2026-12-05", "the vendor guide"],
        ["egress grant", "old.example.org", "-", OTHER, "until 2026-11-20 expired",
         "withheld by the name check (name)"],
        ["kept bucket", TENANT + " eu-de", "awb-lab-kept-one", CODE, "2026-11-26", RUN]]
    assert out["note"] == ""
    assert len(out["runs"]) == 1
    run = out["runs"][0]
    assert run[:3] == [CODE, RUN, TENANT] and run[3].startswith("2026-11-28 08:15 MEZ")
    assert run[4].startswith("2026-11-28 10:00 MEZ") and run[5:] == ["12", "2", "1"]
    empty = owner_page({"grants": {"readable": False, "bucket": [], "egress": []}, "kept": [], "lab_runs": []})
    assert "No grant and no kept bucket." in empty["grants"][0][0] and "No open lab run." in empty["runs"][0][0]
    assert "could not be read" in empty["note"]
    older = owner_page({})
    assert "No grant and no kept bucket." in older["grants"][0][0] and older["note"] == ""
