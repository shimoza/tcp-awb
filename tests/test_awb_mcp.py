"""awb-mcp, the internal read-only MCP server of the Workbench (awb/tcp/awb_mcp.py, 2026-12-04), on an invented
host: one test tenant with a snapshot, events, an estimate and the caches of the Financial Dashboard pull, two
projects. Every tool answers from the files alone, names resources by handle, lets no id out, writes nothing and
opens no connection; the owner and the desk see every project, the session of a project its own alone."""
from __future__ import annotations

import datetime as dt
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from awb import cli, config, projects
from awb.tcp import awb_mcp as mcp
from awb.tcp import billed, tenants
from tests.fixtures import CUSTOMER_CODE, CUSTOMER_FORMS, TENANT_ONE_NEW

REPO = Path(__file__).resolve().parents[1]
ONE, TWO = "tcp-q7m4", "tcp-k2n5"
# invented ids of the kind the dashboard sends, put together here so that no line of this file reads like one
_ID = "-".join(("1" * 8, "2" * 4, "4333", "8444", "5" * 10)) + "%s"
VM, DISK, GONE = _ID % "01", _ID % "02", _ID % "ff"
REGION_PROJECT = "0123456789abcdef" * 2
CONTRACT = "contract-" + "4711"
KEY_REF = "pass" + ":awb/tenant/%s" % TENANT_ONE_NEW
NOW = dt.datetime(2026, 11, 18, 10, tzinfo=dt.timezone.utc)
IDS = (VM, DISK, GONE, REGION_PROJECT, CONTRACT, KEY_REF)


def _bucket(amount, unit, quantity, description=None, days=None):
    out = {"amount": amount, "quantities": {unit: quantity}}
    if description is not None:
        out["description"] = description
    if days is not None:
        out["days"] = {d: {"amount": a, "quantities": {unit: q}} for d, (a, q) in days.items()}
    return out


@pytest.fixture
def host(tmp_path, monkeypatch):
    """An invented host: the shared side, two project folders and the register, read as the owner of a plain host."""
    p = config.Paths(tmp_path / "shared", tmp_path / "vault-not-read", tmp_path / "projects", kb=tmp_path / "kb")
    p.shared.mkdir()
    p.projects_root.mkdir()
    rows = []
    for code, kind, customer, state in ((ONE, "lab", CUSTOMER_CODE, "active"), (TWO, "project", "none", "parked")):
        folder = p.projects_root / code
        folder.mkdir()
        (folder / "SCOPE.md").write_text("# Scope\n- goal: Test a sample deployment of %s\n" % code)
        (folder / "STATE.md").write_text("# State\nStatus: the lab runs\nNext: tear it down\n\n## Waiting on\n"
                                         "- the owner: a yes to the teardown\n")
        (folder / "OPEN.md").write_text("# Open items\n- One question\n")
        (folder / "RESOURCES.md").write_text("| handle | id | state |\n|---|---|---|\n| ecs-1 | %s | live |\n" % VM
                                             if code == ONE else "")
        rows.append((code, kind, customer, "tcp", str(folder), projects.memory_key(folder), state, "2026-11-01"))
    p.projects_register.write_text("\n".join("\t".join(r) for r in [projects.HEADER] + rows) + "\n")
    (p.shared / projects.PARK_FILE).write_text("%s\t2026-11-10\twaits on the customer, run %s\n" % (TWO, GONE))

    where = tenants.folder(p, TENANT_ONE_NEW)
    (where / "snapshots").mkdir(parents=True)
    (tenants.root(p) / tenants.REGISTER).write_text(
        "\t".join(tenants.FIELDS) + "\n" + "\t".join((TENANT_ONE_NEW, "eu-de", KEY_REF, "2026-11-01")) + "\n")
    items = [
        {"handle": "ecs-1", "kind": "ecs", "region": "eu-de", "created": "2026-11-01T08:00:00Z", "state": "ACTIVE",
         "size": "s3.large.2", "os": "linux", "project": ONE, "expiry": "2026-11-10"},
        {"handle": "evs-1", "kind": "evs", "region": "eu-de", "created": "2026-11-01T08:00:01", "state": "in-use",
         "size": "40 GB SSD", "project": "", "expiry": "", "attached": "ecs-1"},
        {"handle": "eip-1", "kind": "eip", "region": "eu-de", "created": "2026-10-01 09:00:00", "state": "DOWN",
         "size": "5 Mbit/s", "project": "", "expiry": ""},
        {"handle": "ecs-2", "kind": "ecs", "region": "eu-de", "created": "2026-11-12T08:00:00Z", "state": "SHUTOFF",
         "size": "s3.medium.2", "os": "windows", "project": TWO, "expiry": "2026-12-31"},
    ]
    (where / "snapshots" / "2026-11-17.json").write_text(json.dumps(
        {"alias": TENANT_ONE_NEW, "date": "2026-11-17", "taken": "2026-11-17T18:00:00Z", "regions": ["eu-de"],
         "unknown": {"eu-de": ["eip"]}, "items": items}))
    (where / tenants.HANDLES).write_text(json.dumps({"handles": {"ecs-1": VM, "evs-1": DISK}}))
    events = [
        {"date": "2026-11-01", "event": "seen", "handle": "ecs-1", "kind": "ecs", "region": "eu-de", "project": ONE,
         "created": "2026-11-01T08:00:00Z", "size": "s3.large.2", "state": "ACTIVE", "expiry": "2026-11-10"},
        {"date": "2026-11-12", "event": "appeared", "handle": "ecs-2", "kind": "ecs", "region": "eu-de",
         "project": TWO, "created": "2026-11-12T08:00:00Z", "size": "s3.medium.2", "state": "ACTIVE", "expiry": ""},
        {"date": "2026-11-15", "event": "changed", "handle": "ecs-2", "kind": "ecs", "region": "eu-de",
         "project": TWO, "state": "SHUTOFF", "fields": ["state"], "was": {"state": "ACTIVE"}},
        {"date": "2026-11-16", "event": "gone", "handle": "ecs-3", "kind": "ecs", "region": "eu-de", "project": ONE},
    ]
    (where / tenants.EVENTS).write_text("".join(json.dumps(e) + "\n" for e in events))
    (tenants.root(p) / "untagged-2026-11.tsv").write_text(
        "2026-11-02T09:00:00Z\t%s\t%s\telb\t/v3/{project_id}/elb/loadbalancers\tuntagged\n" % (TENANT_ONE_NEW, ONE))

    def est(handle, kind, project, monthly, record="", unit_price=None, unit="", **more):
        return dict({"tenant": TENANT_ONE_NEW, "handle": handle, "kind": kind, "region": "eu-de", "project": project,
                     "project_source": "tag", "status": "priced" if record else "stopped", "monthly": monthly,
                     "record": record, "unit_price": unit_price, "unit": unit, "reason": "", "remarks": [],
                     "note": None, "size": "", "os": "", "state": "", "attached": ""}, **more)
    cost_items = [est("ecs-1", "ecs", ONE, 37.23, "OTC_S3L2_LI", "0.051000", "h"),
                  est("evs-1", "evs", ONE, 4.0, "OTC_EVS_SSD", "0.100000", "GB", project_source="server"),
                  est("ecs-2", "ecs", TWO, 0.0),
                  est("eip-1", "eip", "no project", 2.92, "OTC_ELASTIC_IP", "0.004000", "h")]
    (tenants.root(p) / "cost.json").write_text(json.dumps({
        "computed": "2026-11-17T18:00:10Z", "currency": "EUR", "hours_per_month": 730, "total": 44.15,
        "no_price": 0, "complete": False, "unknown_tenants": [TENANT_ONE_NEW],
        "prices": [{"region": "eu-de", "state": "list", "fetched_at": "2026-11-17T18:00:08Z", "cached_at": None,
                    "age_days": 0, "records": 4, "reason": ""}],
        "tenants": [{"alias": TENANT_ONE_NEW, "snapshot": "2026-11-17", "status": "partial", "items": 4,
                     "no_price": 0, "total": 44.15}],
        "by_kind": [{"kind": "ecs", "amount": 37.23, "items": 2, "no_price": 0}],
        "by_project": [{"project": ONE, "amount": 41.23, "items": 2, "no_price": 0}],
        "top": [{"tenant": TENANT_ONE_NEW, "handle": "ecs-1", "kind": "ecs", "monthly": 37.23}],
        "waste": [{"group": "unbound_eips", "label": "elastic IPs not bound", "amount": 2.92,
                   "items": [{"tenant": TENANT_ONE_NEW, "handle": "eip-1", "kind": "eip", "monthly": 2.92}]}],
        "items": cost_items, "notes": []}))

    resources = {
        VM: {"OTC_S3L2_LI": _bucket("0.50", "h", "10", "General Purpose s3.large.2 Linux",
                                    {"2026-11-16": ("0.20", "4"), "2026-11-17": ("0.30", "6")})},
        DISK: {"OTC_EVS_SSD": _bucket("0.08", "GB", "0.8", "EVS SSD", {"2026-11-17": ("0.08", "0.8")})},
        VM + ".cbr": {"OTC_CBR_SERVER": _bucket("0.25", "GB", "5", "CBR Server Backup",
                                                {"2026-11-17": ("0.25", "5")})},
        GONE: {"OTC_ELASTIC_IP": _bucket("1.00", "h", "250", "Elastic IP", {"2026-11-16": ("1.00", "250")})},
    }
    (where / "billed-2026-11.json").write_text(json.dumps({
        "alias": TENANT_ONE_NEW, "source": billed.SOURCE, "pulled_at": "2026-11-18T09:20:00+00:00",
        "month": "2026-11", "rows": 6, "dropped_contract_rows": 0, "statuses": {"NEW": 6}, "contract": CONTRACT,
        "total": "1.83", "days": {"2026-11-16": {"amount": "1.20", "quantities": {}},
                                  "2026-11-17": {"amount": "0.63", "quantities": {}}},
        "products": {"OTC_S3L2_LI": {"amount": "0.50", "description": "General Purpose s3.large.2 Linux",
                                     "quantities": {"h": "10"}},
                     "OTC_ELASTIC_IP": {"amount": "1.00", "description": "Elastic IP", "quantities": {"h": "250"}},
                     "OTC_CBR_SERVER": {"amount": "0.25", "description": "CBR Server Backup",
                                        "quantities": {"GB": "5"}},
                     "OTC_EVS_SSD": {"amount": "0.08", "description": "EVS SSD", "quantities": {"GB": "0.8"}}},
        "regions": {"EU-DE": {"amount": "1.83", "quantities": {}}}, "consumption_types": {},
        "projects": {REGION_PROJECT: {"amount": "1.83", "quantities": {}}},
        "resources": resources, "resource_handles": {"ecs-1": VM, "evs-1": DISK}, "resource_disks": {VM: [DISK]}}))
    (where / "billed-contract.json").write_text(json.dumps({"contract": CONTRACT}))
    (where / billed.PULL_STATE).write_text(json.dumps({"state": "ok", "written": "2026-11-18T09:20:00Z"}))
    (where / "billed-hourly-2026-11-17.json").write_text(json.dumps({
        "alias": TENANT_ONE_NEW, "date": "2026-11-17", "pulled_at": "2026-11-18T09:20:00+00:00", "contract": CONTRACT,
        "rows": 3, "resource_handles": {"ecs-1": VM, "evs-1": DISK}, "resource_disks": {VM: [DISK]},
        "resources": {VM: {"OTC_S3L2_LI": [
            {"start": "2026-11-17T10:00:00+01:00", "quantity": "1", "quantity_type": "h", "amount": "0.05"},
            {"start": "2026-11-17T11:00:00+01:00", "quantity": "0.5", "quantity_type": "h", "amount": "0.025"}]},
            DISK: {"OTC_EVS_SSD": [
                {"start": "2026-11-17T10:00:00+01:00", "quantity": "0.05", "quantity_type": "GB", "amount": "0.01"}]}}}))

    monkeypatch.setattr(config, "paths", lambda *a, **k: p)
    monkeypatch.setattr(billed, "now", lambda: NOW)
    return p


def call(scope, name, **args):
    """One tools/call as a client of 2025-11-25 sends it: the answer as data and whether it is an error."""
    session = mcp._base.Session()
    session.version = "2025-11-25"
    out = mcp.handle(scope, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": name, "arguments": args}}, session)
    assert "result" in out, out
    return json.loads(out["result"]["content"][0]["text"]), out["result"]["isError"]


def ok(scope, name, **args):
    data, is_error = call(scope, name, **args)
    assert not is_error, data
    return data


EVERY_CALL = (
    ("awb_tenants", {}), ("awb_tenant_now", {}), ("awb_tenant_now", {"no_project": True}),
    ("awb_tenant_history", {"tenant": TENANT_ONE_NEW}), ("awb_tenant_tags", {"month": "2026-11"}),
    ("awb_project_resources", {"project": ONE}), ("awb_cost_billed", {}),
    ("awb_cost_billed", {"by": "resource"}), ("awb_cost_billed", {"by": "product", "project": ONE}),
    ("awb_cost_billed", {"tenant": TENANT_ONE_NEW, "resource": "ecs-1"}),
    ("awb_cost_hours", {"date": "2026-11-17", "project": ONE}), ("awb_cost_estimate", {}),
    ("awb_cost_estimate", {"project": ONE}), ("awb_cost_compare", {"project": ONE}), ("awb_projects", {}),
    ("awb_board", {}),
)


# --------------------------------------------------------------------------- the tools


def test_eleven_tools_all_declared_read_only_with_closed_schemas(host):
    out = mcp.handle(mcp.Scope(host), {"jsonrpc": "2.0", "id": 1, "method": "tools/list",
                                       "params": {"_meta": {mcp._base.META + "protocolVersion": "2025-11-25"}}})
    tools = out["result"]["tools"]
    assert [t["name"] for t in tools] == mcp.tool_names() and len(tools) == 11
    assert {t["name"] for t in tools} == {n for n, _ in EVERY_CALL}
    for t in tools:
        assert t["name"].startswith("awb_")
        assert t["annotations"]["readOnlyHint"] is True and t["annotations"]["destructiveHint"] is False
        assert t["annotations"]["openWorldHint"] is False
        assert t["inputSchema"]["additionalProperties"] is False


def test_the_overview_counts_the_snapshot_and_names_the_billed_month(host):
    row = ok(mcp.Scope(host), "awb_tenants")["tenants"][0]
    assert row["tenant"] == TENANT_ONE_NEW and row["snapshot"] == "2026-11-17" and row["snapshot_age_days"] == 1
    assert row["resources"] == 4 and row["by_kind"] == {"ecs": 2, "evs": 1, "eip": 1}
    assert row["no_project"] == 2 and row["expired"] == 1
    assert row["not_readable"] == {"eu-de": ["eip"]}
    assert row["billed"]["month"] == "2026-11" and row["billed"]["total"] == "1.83"
    assert row["billed"]["age_hours"] == 0.7 and row["pull"]["state"] == "ok"


def test_now_lists_oldest_first_with_age_tags_and_flags(host):
    data = ok(mcp.Scope(host), "awb_tenant_now")
    rows = data["resources"]
    assert [r["handle"] for r in rows] == ["eip-1", "ecs-1", "evs-1", "ecs-2"]
    by = {r["handle"]: r for r in rows}
    assert by["ecs-1"]["project"] == ONE and by["ecs-1"]["expiry"] == "2026-11-10"
    assert by["ecs-1"]["age_days"] == 17 and by["ecs-1"]["flags"] == ["expired"]
    assert by["eip-1"]["project"] is None and "no project" in by["eip-1"]["flags"] and "idle" in by["eip-1"]["flags"]
    assert by["ecs-2"]["flags"] == ["idle"] and by["evs-1"]["attached"] == "ecs-1"
    assert data["tenants"][0]["not_readable"] == {"eu-de": ["eip"]}


def test_now_filters_by_project_kind_flag_and_no_project(host):
    scope = mcp.Scope(host)
    assert [r["handle"] for r in ok(scope, "awb_tenant_now", project=ONE)["resources"]] == ["ecs-1"]
    assert [r["handle"] for r in ok(scope, "awb_tenant_now", no_project=True)["resources"]] == ["eip-1", "evs-1"]
    assert [r["handle"] for r in ok(scope, "awb_tenant_now", kind="ecs")["resources"]] == ["ecs-1", "ecs-2"]
    assert [r["handle"] for r in ok(scope, "awb_tenant_now", flag="expired")["resources"]] == ["ecs-1"]
    data, is_error = call(scope, "awb_tenant_now", project=ONE, no_project=True)
    assert is_error and "not both" in data["error"]


def test_history_of_a_project_and_of_a_tenant_newest_first(host):
    scope = mcp.Scope(host)
    mine = ok(scope, "awb_tenant_history", project=TWO)
    assert [(e["date"], e["event"]) for e in mine["events"]] == [("2026-11-15", "changed"), ("2026-11-12", "appeared")]
    assert mine["events"][0]["was"] == {"state": "ACTIVE"} and mine["events"][0]["tenant"] == TENANT_ONE_NEW
    assert ok(scope, "awb_tenant_history", tenant=TENANT_ONE_NEW)["events_total"] == 4
    assert ok(scope, "awb_tenant_history", tenant=TENANT_ONE_NEW, since="2026-11-15")["events_total"] == 2
    assert ok(scope, "awb_tenant_history", tenant=TENANT_ONE_NEW, handle="ecs-3")["events"][0]["event"] == "gone"
    data, is_error = call(scope, "awb_tenant_history")
    assert is_error and data["error"] == "give a tenant or a project"


def test_tags_count_per_project_and_name_the_untagged_creates(host):
    row = ok(mcp.Scope(host), "awb_tenant_tags", month="2026-11")["tenants"][0]
    assert row["by_project"] == [{"project": TWO, "total": 1, "ecs": 1}, {"project": ONE, "total": 1, "ecs": 1},
                                 {"project": "no project", "total": 2, "evs": 1, "eip": 1}]
    assert row["untagged_creates"] == {"month": "2026-11", "rows": [{"project": ONE, "service": "elb", "creates": 1}]}


def test_one_project_on_every_tenant(host):
    data = ok(mcp.Scope(host), "awb_project_resources", project=ONE)
    assert data["register"] == {"kind": "lab", "state": "active", "customer": CUSTOMER_CODE, "created": "2026-11-01"}
    row = data["tenants"][0]
    assert [r["handle"] for r in row["running"]] == ["ecs-1"] and row["events_total"] == 2
    assert row["estimate_month"] == "41.23"                                # the server and its disk
    assert row["billed"] == {"month": "2026-11", "total": "0.58", "age_hours": 0.7}    # the server and its disk
    nothing = ok(mcp.Scope(host), "awb_project_resources", project="tcp-zzzz")
    assert nothing["tenants"] == [] and nothing["note"] == "nothing on any tenant" and nothing["register"] is None


def test_billed_cost_of_a_month_by_day_and_by_product(host):
    scope = mcp.Scope(host)
    data = ok(scope, "awb_cost_billed")
    assert data["month"] == "2026-11" and data["total"] == "1.83"
    row = data["tenants"][0]
    assert row["days"] == {"2026-11-16": "1.20", "2026-11-17": "0.63"} and row["age_hours"] == 0.7
    products_ = ok(scope, "awb_cost_billed", by="product")["tenants"][0]["products"]
    assert products_[0] == {"product": "OTC_ELASTIC_IP", "description": "Elastic IP", "amount": "1.00"}
    assert [x["amount"] for x in products_] == ["1.00", "0.50", "0.25", "0.08"]


def test_billed_cost_of_a_project_and_of_one_resource_with_its_disks(host):
    scope = mcp.Scope(host)
    mine = ok(scope, "awb_cost_billed", project=ONE)["tenants"][0]
    assert mine["total"] == "0.58" and mine["tenant_total"] == "1.83" and mine["project"] == ONE
    assert mine["days"] == {"2026-11-16": "0.20", "2026-11-17": "0.38"}
    one = ok(scope, "awb_cost_billed", tenant=TENANT_ONE_NEW, resource="ecs-1")["tenants"][0]
    assert one["total"] == "0.58" and one["with_its_disks"] == ["evs-1"]
    assert {x["product"] for x in one["products"]} == {"OTC_S3L2_LI", "OTC_EVS_SSD"}
    none = ok(scope, "awb_cost_billed", tenant=TENANT_ONE_NEW, resource="ecs-9")["tenants"][0]
    assert "total" not in none and "no billed row of ecs-9" in none["note"]


def test_billed_resources_are_named_by_handle_or_a_neutral_label(host):
    rows = ok(mcp.Scope(host), "awb_cost_billed", by="resource")["tenants"][0]["resources"]
    names = [r["resource"] for r in rows]
    assert names[1:] == ["ecs-1", "ecs-1.cbr", "evs-1"] and names[0].startswith("unmapped-")
    assert len(names[0]) == len("unmapped-") + 8
    by = {r["resource"]: r for r in rows}
    assert by["ecs-1"]["project"] == ONE and by["ecs-1"]["amount"] == "0.50"
    assert by["ecs-1"]["products"][0]["quantity"] == {"h": "10"}
    assert by["ecs-1.cbr"]["project"] == ONE and by[names[0]]["project"] is None


def test_a_month_without_a_cache_says_so_and_is_never_zero(host):
    data = ok(mcp.Scope(host), "awb_cost_billed", month="2026-10")
    assert data["tenants"] == [{"tenant": TENANT_ONE_NEW, "month": "2026-10", "note": "no billed cache for this month"}]
    hours = ok(mcp.Scope(host), "awb_cost_hours", date="2026-11-01", project=ONE)["tenants"][0]
    assert "no hourly cache" in hours["note"] and "total" not in hours


def test_billed_hours_of_a_day_inside_a_window(host):
    scope = mcp.Scope(host)
    day = ok(scope, "awb_cost_hours", date="2026-11-17", tenant=TENANT_ONE_NEW, resource="ecs-1")["tenants"][0]
    assert set(day["resources"]) == {"ecs-1", "evs-1"} and day["total"] == "0.09"
    vm = day["resources"]["ecs-1"]["OTC_S3L2_LI"]
    assert vm["intervals"] == [["2026-11-17T10:00:00+01:00", "2026-11-17T11:30:00+01:00"]] and vm["amount"] == "0.08"
    window = ok(scope, "awb_cost_hours", date="2026-11-17", project=ONE, **{"from": "10:00", "to": "11:00"})
    assert window["tenants"][0]["resources"]["ecs-1"]["OTC_S3L2_LI"]["amount"] == "0.05"
    data, is_error = call(scope, "awb_cost_hours", date="2026-11-17")
    assert is_error and data["error"] == "give a project or a resource"
    data, is_error = call(scope, "awb_cost_hours", date="2026-11-17", project=ONE, **{"from": "10:00"})
    assert is_error and data["error"] == "give from and to together"


def test_the_estimate_as_a_whole_and_item_by_item(host):
    scope = mcp.Scope(host)
    whole = ok(scope, "awb_cost_estimate")
    assert whole["total"] == "44.15" and whole["computed"] == "2026-11-17T18:00:10Z" and whole["age_days"] == 0
    assert whole["complete"] is False and whole["unknown_tenants"] == [TENANT_ONE_NEW]
    assert whole["by_project"][0]["project"] == ONE and whole["waste"][0]["items"][0]["handle"] == "eip-1"
    mine = ok(scope, "awb_cost_estimate", project=ONE)
    assert mine["total"] == "41.23" and [i["handle"] for i in mine["items"]] == ["ecs-1", "evs-1"]
    assert mine["items"][0]["record"] == "OTC_S3L2_LI" and mine["items"][1]["project_source"] == "server"
    os.unlink(tenants.root(host) / "cost.json")
    assert "no estimate yet" in ok(scope, "awb_cost_estimate")["note"]


def test_billed_against_the_price_list_for_a_project(host):
    data = ok(mcp.Scope(host), "awb_cost_compare", project=ONE, month="2026-11")
    by = {(r["resource"], r["product"]): r for r in data["rows"]}
    vm = by[("ecs-1", "OTC_S3L2_LI")]
    assert vm["billed"] == "0.50" and vm["list_rate"] == "0.051" and vm["at_list"] == "0.51"
    assert vm["difference"] == "-0.01" and vm["billed_rate"] == "0.05" and vm["unit"] == "h"
    disk = by[("evs-1", "OTC_EVS_SSD")]                    # the disk without a tag, the project of its server
    assert disk["at_list"] == "0.08" and disk["difference"] == "0.00"
    assert data["billed_total"] == "0.58" and data["billed_compared"] == "0.58" and data["at_list"] == "0.59"
    assert data["difference"] == "-0.01" and data["billed_not_compared"] == "0.00"
    assert data["estimate_full_month"] == "41.23" and data["estimate"]["computed"] == "2026-11-17T18:00:10Z"


def test_a_billed_product_without_a_list_rate_is_named_and_not_compared(host):
    (host.projects_root / ONE / "RESOURCES.md").write_text(
        "| handle | id | state |\n|---|---|---|\n| ecs-1 | %s | live |\n| backup | %s.cbr | live |\n" % (VM, VM))
    data = ok(mcp.Scope(host), "awb_cost_compare", project=ONE, month="2026-11")
    row = next(r for r in data["rows"] if r["product"] == "OTC_CBR_SERVER")
    assert row["resource"] == "ecs-1.cbr" and row["compared"].startswith("no") and "at_list" not in row
    assert data["billed_total"] == "0.83" and data["billed_compared"] == "0.58"
    assert data["billed_not_compared"] == "0.25"


def test_the_project_register_with_codes_only(host):
    data = ok(mcp.Scope(host), "awb_projects")
    assert data["by_state"] == {"active": 1, "parked": 1}
    one, two = data["projects"]
    assert one == {"code": ONE, "kind": "lab", "customer": CUSTOMER_CODE, "state": "active", "created": "2026-11-01",
                   "goal": "Test a sample deployment of %s" % ONE}
    assert two["customer"] is None and two["parked"]["since"] == "2026-11-10"
    assert [r["code"] for r in ok(mcp.Scope(host), "awb_projects", state="parked")["projects"]] == [TWO]
    assert mcp._customer(CUSTOMER_FORMS[1]) == "[not a code]" and mcp._customer("none") is None


def test_the_board_of_every_project_and_of_one(host):
    scope = mcp.Scope(host)
    data = ok(scope, "awb_board")
    assert data["summary"]["projects"] == 1 and [r["code"] for r in data["projects"]] == [ONE]
    row = data["projects"][0]
    assert row["status"]["summary"] == "the lab runs" and row["status"]["next"] == "tear it down"
    assert row["waiting_on"]["total"] == 1 and row["open"]["total"] == 1 and row["customer"] == CUSTOMER_CODE
    assert "app" not in row
    assert [r["code"] for r in data["parked"]] == [TWO] and "build" in data and "platform" in data
    one = ok(scope, "awb_board", project=TWO)
    assert one["projects"] == [] and [r["code"] for r in one["parked"]] == [TWO] and "summary" not in one


# --------------------------------------------------------------------------- what never happens


def test_no_id_no_contract_and_no_key_reference_leaves_in_any_answer(host):
    scope = mcp.Scope(host)
    for name, args in EVERY_CALL:
        text = json.dumps(call(scope, name, **args)[0])
        for value in IDS:
            assert value not in text, (name, value)
        assert str(host.projects_root) not in text and str(host.shared) not in text, name
    parked = ok(scope, "awb_projects", state="parked")["projects"][0]["parked"]["reason"]
    assert parked == "waits on the customer, run [id]"                     # an id inside a free text is masked
    assert mcp.safe({VM: ["x %s y" % REGION_PROJECT]}) == {"[id]": ["x [id] y"]}


def test_every_tool_answers_without_a_write_and_without_a_connection(host, monkeypatch):
    def tree():
        return sorted((str(f), f.stat().st_size, f.stat().st_mtime_ns) for f in host.shared.parent.rglob("*"))

    def refuse(*a, **k):
        raise AssertionError("the server opened a connection")

    before = tree()
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    scope = mcp.Scope(host)
    for name, args in EVERY_CALL:
        ok(scope, name, **args)
    assert tree() == before


def test_the_server_holds_no_code_that_writes_or_calls(host):
    source = (REPO / "awb" / "tcp" / "awb_mcp.py").read_text(encoding="utf-8")
    for word in ("urllib", "socket", "subprocess", "write_text", "os.replace", "Store(", "keys.request", "open("):
        assert word not in source, word


def test_a_broken_argument_is_an_error_answer_and_names_no_value(host):
    scope = mcp.Scope(host)
    data, is_error = call(scope, "awb_cost_billed", month="november")
    assert is_error and "month" in data["error"] and "november" not in data["error"]
    data, is_error = call(scope, "awb_tenant_now", extra=1)
    assert is_error and data["error"] == "unknown argument: extra"
    data, is_error = call(scope, "awb_tenant_now", tenant="tcp-99999")
    assert is_error and "no tenant with the alias tcp-99999" in data["error"]
    out = mcp.handle(scope, {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "awb_delete"}})
    assert out["error"]["message"] == "unknown tool: awb_delete"


def test_a_long_answer_is_cut_and_says_how_much_it_left_out(host, monkeypatch):
    monkeypatch.setattr(mcp, "MAX_ROWS", 2)
    data = ok(mcp.Scope(host), "awb_tenant_now")
    assert len(data["resources"]) == 2 and data["left_out"] == 2 and "2 rows not shown" in data["note"]


# --------------------------------------------------------------------------- who runs it


def sealed(tmp_path, monkeypatch, owner="ownerperson", work="workperson"):
    conf = tmp_path / "paths.conf"
    conf.write_text("owner = %s\nwork_user = %s\n" % (owner, work))
    monkeypatch.setattr(config, "HOST_CONF", str(conf))


def test_on_a_sealed_host_the_owner_and_the_desk_see_every_project(host, tmp_path, monkeypatch):
    sealed(tmp_path, monkeypatch)
    assert mcp.access(host, tmp_path, user="ownerperson").project is None
    assert mcp.access(host, host.projects_root, user="workperson").project is None      # the desk: no project folder
    assert mcp.access(host, tmp_path, project=TWO, user="ownerperson").project == TWO


def test_the_session_of_a_project_gets_its_own_project_alone(host, tmp_path, monkeypatch):
    sealed(tmp_path, monkeypatch)
    inside = host.projects_root / ONE / "deliverables"
    inside.mkdir()
    assert mcp.access(host, inside, user="workperson").project == ONE
    assert mcp.access(host, inside, project=ONE, user="workperson").project == ONE
    with pytest.raises(mcp.AccessError, match="belongs to %s" % ONE):
        mcp.access(host, inside, project=TWO, user="workperson")
    assert mcp.access(host, inside, user="ownerperson").project is None                 # the owner is never narrowed


def test_anyone_else_is_refused_on_a_sealed_host(host, tmp_path, monkeypatch):
    sealed(tmp_path, monkeypatch)
    for user in ("buildperson", "root", ""):
        with pytest.raises(mcp.AccessError, match="the owner and the work user"):
            mcp.access(host, tmp_path, user=user)
    with pytest.raises(mcp.AccessError, match="no project tcp-zzzz"):
        mcp.access(host, tmp_path, project="tcp-zzzz", user="ownerperson")
    with pytest.raises(mcp.AccessError, match="reads like"):
        mcp.access(host, tmp_path, project="../etc", user="ownerperson")


def test_on_a_plain_host_the_user_is_the_owner(host, tmp_path):
    assert mcp.access(host, tmp_path, user="anyone").project is None


def test_a_project_session_is_refused_every_other_project(host):
    scope = mcp.Scope(host, ONE)
    for name, args in (("awb_tenant_now", {"project": TWO}), ("awb_tenant_history", {"project": TWO}),
                       ("awb_project_resources", {"project": TWO}), ("awb_cost_billed", {"project": TWO}),
                       ("awb_cost_hours", {"project": TWO}), ("awb_cost_estimate", {"project": TWO}),
                       ("awb_cost_compare", {"project": TWO}), ("awb_board", {"project": TWO})):
        data, is_error = call(scope, name, **args)
        assert is_error and data["error"] == "this server answers for the project %s alone" % ONE, name
        assert data["scope"] == ONE
    data, is_error = call(scope, "awb_tenant_now", no_project=True)
    assert is_error and "not shown to the session of one project" in data["error"]


def test_a_project_session_sees_only_what_carries_its_code(host):
    scope = mcp.Scope(host, ONE)
    row = ok(scope, "awb_tenants")["tenants"][0]
    assert row["resources"] == 1 and "billed" not in row and "no_project" not in row
    assert [r["handle"] for r in ok(scope, "awb_tenant_now")["resources"]] == ["ecs-1"]
    assert {e["project"] for e in ok(scope, "awb_tenant_history", tenant=TENANT_ONE_NEW)["events"]} == {ONE}
    assert [r["project"] for r in ok(scope, "awb_tenant_tags", month="2026-11")["tenants"][0]["by_project"]] == [ONE]
    billed_ = ok(scope, "awb_cost_billed")["tenants"][0]
    assert billed_["total"] == "0.58" and "tenant_total" not in billed_
    names = [r["resource"] for r in ok(scope, "awb_cost_billed", by="resource")["tenants"][0]["resources"]]
    assert names == ["ecs-1", "evs-1"]
    estimate = ok(scope, "awb_cost_estimate")
    assert estimate["total"] == "41.23" and "by_project" not in estimate and "waste" not in estimate
    assert [r["code"] for r in ok(scope, "awb_projects")["projects"]] == [ONE]
    board_ = ok(scope, "awb_board")
    assert [r["code"] for r in board_["projects"]] == [ONE] and board_["parked"] == [] and "build" not in board_
    text = json.dumps([call(scope, name, **args)[0] for name, args in EVERY_CALL])
    assert TWO not in text


# --------------------------------------------------------------------------- the command and the wire


def test_awb_mcp_is_a_command_and_tools_prints_the_names(host, capsys):
    assert cli.DELEGATED["mcp"][0] == "tcp.awb_mcp"
    assert cli.main(["mcp", "tools"]) == 0
    assert capsys.readouterr().out.split() == mcp.tool_names()
    assert cli.main(["mcp"]) == 2


def test_serve_is_refused_for_a_stranger_with_one_line_and_no_path(host, tmp_path, monkeypatch, capsys):
    sealed(tmp_path, monkeypatch)
    assert mcp.main(["serve"]) == 2
    err = capsys.readouterr().err
    assert err == "awb mcp: awb mcp serve runs for the owner and the work user of this host alone\n"


def test_the_server_speaks_mcp_over_stdio_as_a_process(host, tmp_path):
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
             {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "awb_tenants", "arguments": {}}},
             {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "awb_projects", "arguments": {}}}]
    code = ("import sys\nfrom awb import config\nconfig.HOST_CONF = sys.argv[1]\n"
            "from awb.tcp import awb_mcp\nsys.exit(awb_mcp.main(['serve']))\n")
    env = dict(os.environ, AWB_SHARED=str(host.shared), AWB_PROJECTS=str(host.projects_root),
               AWB_VAULT=str(host.vault), AWB_CONF=str(tmp_path / "no-conf"), PYTHONPATH=str(REPO))
    run = subprocess.run([sys.executable, "-c", code, str(tmp_path / "no-host-conf")], env=env, cwd=str(tmp_path),
                         input="".join(json.dumps(m) + "\n" for m in lines).encode(), capture_output=True,
                         timeout=60)
    assert run.returncode == 0, run.stderr.decode()
    assert run.stderr.decode() == "awb mcp: read-only, 11 tools, for every project\n"
    answers = [json.loads(line) for line in run.stdout.decode().splitlines()]
    assert [a["id"] for a in answers] == [1, 2, 3, 4]
    assert answers[0]["result"]["serverInfo"]["name"] == "awb-mcp"
    assert answers[0]["result"]["protocolVersion"] == "2025-11-25"
    assert len(answers[1]["result"]["tools"]) == 11
    tenants_ = json.loads(answers[2]["result"]["content"][0]["text"])
    assert tenants_["server"] == "awb-mcp" and tenants_["scope"] == "every project"
    assert tenants_["tenants"][0]["tenant"] == TENANT_ONE_NEW
    assert json.loads(answers[3]["result"]["content"][0]["text"])["projects_total"] == 2
    for value in IDS:
        assert value not in run.stdout.decode()


def test_the_modern_revision_and_the_errors_of_the_wire(host):
    scope = mcp.Scope(host)
    meta = {mcp._base.META + "protocolVersion": mcp._base.MODERN, mcp._base.META + "clientCapabilities": {}}
    found = mcp.handle(scope, {"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": {"_meta": meta}})
    assert found["result"]["supportedVersions"] == list(mcp._base.PROTOCOLS)
    assert found["result"]["cacheScope"] == "private" and found["result"]["resultType"] == "complete"
    listed = mcp.handle(scope, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {"_meta": meta}})
    assert listed["result"]["cacheScope"] == "private"
    assert listed["result"]["_meta"][mcp._base.META + "serverInfo"]["name"] == "awb-mcp"
    assert mcp.handle(scope, {"jsonrpc": "2.0", "id": 3, "method": "resources/list"})["error"]["code"] == -32601
    assert mcp.handle(scope, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert mcp.handle(scope, ["not a message"])["error"]["code"] == -32600


def test_the_readme_the_docs_and_the_console_name_the_server():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert "claude mcp add awb -- awb mcp serve" in readme
    tenants_doc = (REPO / "docs" / "tenants.md").read_text(encoding="utf-8")
    assert "awb mcp serve" in tenants_doc and "awb_cost_compare" in tenants_doc
    for page in ("owner.html", "portal.html"):
        assert "awb mcp serve" in (REPO / "awb" / "tcp" / "web" / page).read_text(encoding="utf-8"), page


def test_the_name_the_register_holds_is_taken_as_it_is_shown(host, monkeypatch):
    """Every answer shows the alias of the register, so an assistant hands that name back: it is taken as it is,
    also when `awb tenant` would send the caller to the other form of the name."""
    def refuse(p, alias, today=None):
        raise tenants.TenantError("%s is no tenant name any more" % alias)

    monkeypatch.setattr(tenants, "get", refuse)
    scope = mcp.Scope(host)
    assert ok(scope, "awb_tenant_now", tenant=TENANT_ONE_NEW)["tenants"][0]["tenant"] == TENANT_ONE_NEW
    data, is_error = call(scope, "awb_tenant_now", tenant="tcp-00002")
    assert is_error and "no tenant name any more" in data["error"]
