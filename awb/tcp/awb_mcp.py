"""awb-mcp: the internal read-only MCP server of the Workbench (2026-12-04). It is never public.

    awb mcp serve [--project CODE]      the server over stdio, for Claude Desktop, Claude Code and the desk
    awb mcp tools                       the names of the tools, one per line

The public TCP Facts server (awb/tcp/tcp_facts_mcp.py) stays offline, keyless and read-only and knows nothing of a
tenant. This second server answers what only this host knows: what runs on the test tenants, what it is billed, what
the price list says to it and where every project stands. An assistant asks it in place of a shell.

Tools, all read-only:

    awb_tenants            every test tenant: its last snapshot, the counts by kind, the resources without a project,
                           the billed month so far and the state of the hourly pull
    awb_tenant_now         what runs now, oldest first: age, the tags awb-project and awb-expiry, the flags no project,
                           expired and idle (awb tenant now)
    awb_tenant_history     what appeared, changed and went, per tenant or per project (awb tenant history|project)
    awb_tenant_tags        resources per project tag and the creates of the month that carry no tag (awb tenant tags,
                           without its live quotas)
    awb_project_resources  one project on every tenant: what runs, its events, its estimate and its billed month
    awb_cost_billed        billed cost of a month per tenant, project or resource, by day, product or resource
                           (awb cost billed)
    awb_cost_hours         the hourly rows of one day for the resources of a project or for one resource, with a time
                           window (awb cost billed --hourly)
    awb_cost_estimate      the monthly estimate from the price list (awb tenant cost, as last written)
    awb_cost_compare       billed cost of a project against the price list, product by product
    awb_projects           the project register: code, kind, customer code, state and goal (awb projects list)
    awb_board              the board: status, next step, waits and open items of every active project (awb board)

What it reads: the files of the shared side that the Workbench already keeps, and nothing else. The snapshots and
events of `awb tenant snapshot`, `<shared>/tenants/cost.json` of `awb tenant cost`, the caches `billed-YYYY-MM.json`
and `billed-hourly-YYYY-MM-DD.json` that the owner's hourly pull of the Financial Dashboard writes, the month's list
of untagged creates, the project register and the STATE.md, OPEN.md and RESOURCES.md of each project. It opens no
network connection, asks no key service, reads no password store and no vault, holds no key and writes no file. A
number is as old as its file: every answer says the date of the snapshot or the age of the cache.

What an answer carries: aliases of tenants, handles (`ecs-3`), project codes, customer codes, product codes, dates
and amounts in EUR net. A billed resource is named by its handle; one the snapshots do not know is named by a short
label (`unmapped-1a2b3c4d`) and its products. The id of a resource, of a tenant, of a region project and of the
contract never leaves: a last pass masks whatever still reads like one as `[id]`.

Who runs it (`access`). On a sealed host the owner user and the work user, nobody else (the build user, the ask user
and root are refused). The owner sees every project. The work user started inside a project folder is the session
of that project: the server answers for that project alone, a question about another one is refused and the tenant
tools show only what carries its tag. The work user outside a project folder (the desk) sees every project.
`--project CODE` narrows the server for anyone; it never widens a project session. This is a rule of the server and
no wall: the files are readable by the group of the work user as before, and the server adds no right to anyone.

Claude Code, on the host:

    claude mcp add awb -- awb mcp serve

Claude Desktop on a laptop, in claude_desktop_config.json, over the SSH alias of the host:

    {"mcpServers": {"awb": {"command": "ssh", "args": ["-T", "awb-host", "awb", "mcp", "serve"]}}}

The protocol is that of the TCP Facts server (JSON-RPC 2.0 over stdio, one message per line, the revision 2026-07-28
and the revisions of the initialize handshake); its parts are imported, the file itself is not changed. Standard
library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import pwd
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from awb import codes, config, projects, tenantname
from awb.tcp import billed, projecttags, tenantcost, tenants
from awb.tcp import tcp_facts_mcp as _base
from awb import jsonlimit

ArgError, RpcError, ToolError = _base.ArgError, _base.RpcError, _base.ToolError

SERVER = "awb-mcp"
TITLE = "Architect Workbench (internal)"
VERSION = "1.0"
RULE = ("Internal data of the Workbench, read-only. Codes and handles only. Amounts are EUR net. Give every number "
        "with the date of its snapshot or the age of its cache. Nothing here is a price offer.")
MAX_ROWS = 400
"""No answer lists more rows than this; it says how many it left out."""
MASK = "[id]"
_ID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{24,}")
"""What reads like the id of a resource, a tenant or a region project: a UUID or 24 and more hex characters."""
_RID_RE = re.compile(r"^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{32})\.?([A-Za-z.]{1,12})$")
"""A billed resource id with a suffix: the id of a resource and the part of it that is billed (a backup, a volume)."""
_CODE_RE = re.compile(codes.TCP_PROJECT_WIDE)
_CUST_RE = re.compile(codes.CUST)
_HANDLE_RE = re.compile(r"(?:ecs|evs|eip)-\d{1,6}")
_MONTH = r"^\d{4}-\d{2}$"
_DAY = r"^\d{4}-\d{2}-\d{2}$"
_TIME = r"^(?:[01]\d|2[0-3]):[0-5]\d$"
_ALIAS = r"^[a-z][a-z0-9-]{1,30}$"
_PROJECT = "^%s$" % codes.TCP_PROJECT_WIDE
EVENT_KEYS = ("date", "event", "handle", "kind", "region", "project", "created", "size", "state", "expiry", "os",
              "attached", "fields", "was")
ITEM_KEYS = ("handle", "kind", "region", "size", "os", "attached", "state")
ESTIMATE_KEYS = ("tenant", "handle", "kind", "region", "size", "os", "state", "project", "project_source", "status",
                 "monthly", "unit_price", "unit", "record", "reason", "remarks", "note")


class AccessError(Exception):
    """The server may not run for this user or this project. The message names users and codes, never a path."""


class Scope:
    """Whom the server answers for: every project (`project` None) or one."""

    def __init__(self, p: config.Paths, project: str | None = None, user: str = ""):
        self.p = p
        self.project = project
        self.user = user

    def want(self, asked: str | None) -> str | None:
        """The project a tool answers for: the one asked for, inside the scope. A project session gets its own."""
        if self.project and asked and asked != self.project:
            raise ToolError("this server answers for the project %s alone" % self.project)
        return self.project or asked

    def whole(self, what: str) -> None:
        if self.project:
            raise ToolError("%s is not shown to the session of one project (%s)" % (what, self.project))

    def text(self) -> str:
        return self.project or "every project"


def access(p: config.Paths, cwd: Path, project: str | None = None, user: str | None = None) -> Scope:
    """The scope of this run (the module text, "Who runs it"). Raises AccessError for anyone else."""
    if user is None:
        try:
            user = pwd.getpwuid(os.geteuid()).pw_name
        except KeyError:
            user = ""
    work = config.work_user()
    scoped = None
    if work:                                             # a sealed host: the owner and the work user alone
        owner = _host_owner()
        if user == work:
            scoped = project_of(p, cwd)
        elif not owner or user != owner:
            raise AccessError("awb mcp serve runs for the owner and the work user of this host alone")
    if project is not None:
        if not _CODE_RE.fullmatch(project):
            raise AccessError("a project code reads like tcp-q7m4")
        if scoped and project != scoped:
            raise AccessError("this session belongs to %s: the server answers for that project alone" % scoped)
        if not any(r.code == project and r.state != "deleted" for r in _register(p)):
            raise AccessError("no project %s in the register" % project)
        scoped = project
    return Scope(p, scoped, user)


def _host_owner() -> str:
    """The owner user the root host file names. AWB_CONF never counts here, as for the work user."""
    try:
        text = Path(config.HOST_CONF).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    m = re.search(r"(?m)^[ \t]*owner[ \t]*=[ \t]*(\S+)[ \t]*$", text)
    return m.group(1) if m else ""


def project_of(p: config.Paths, cwd: Path) -> str | None:
    """The project whose registered folder holds `cwd`, else None."""
    try:
        root = config.scope_root(Path(cwd).resolve())
    except OSError:
        return None
    if root is None:
        return None
    for r in _register(p):
        if r.state != "deleted" and Path(r.path) == root:
            return r.code
    return None


def _register(p: config.Paths) -> list:
    try:
        return projects.load(p)
    except projects.ProjectError:
        return []


# --------------------------------------------------------------------------- small helpers


def _now() -> dt.datetime:
    return billed.now()


def _today() -> dt.date:
    return _now().astimezone(billed.BERLIN).date()


def _eur(value) -> str:
    return billed.money(value)


def _dec(value) -> Decimal:
    try:
        return billed.number(value)
    except (InvalidOperation, ValueError, TypeError):
        return Decimal(0)


def _num(value: Decimal) -> str:
    """A quantity or a rate without a tail of zeros."""
    text = format(value.quantize(Decimal("0.000001")), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _cap(rows: list, result: dict, key: str) -> None:
    """Put `rows` under `key`, at most MAX_ROWS of them, and say how many were left out."""
    result[key] = rows[:MAX_ROWS]
    if len(rows) > MAX_ROWS:
        result["left_out"] = len(rows) - MAX_ROWS
        result["note"] = "%d rows not shown: narrow the question (tenant, project, since)" % (len(rows) - MAX_ROWS)


def safe(value):
    """The answer with everything that reads like an id masked, keys as well as values (the last pass)."""
    if isinstance(value, str):
        return _ID_RE.sub(MASK, value)
    if isinstance(value, dict):
        return {safe(k) if isinstance(k, str) else k: safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [safe(v) for v in value]
    return value


def _aliases(scope: Scope, asked: str | None) -> list[str]:
    """The tenants of the register, or the one asked for: by the name the register holds (the name every answer
    shows, so an assistant can hand it back) or by its other name (tcp-10491, test-10491) as `awb tenant` takes it."""
    try:
        known = [t.alias for t in tenants.load(scope.p)]
        if not asked:
            return known
        if asked in known:
            return [asked]
        return [tenants.get(scope.p, asked).alias]
    except tenants.TenantError as err:
        raise ToolError(str(err)) from None


def _snapshot(scope: Scope, alias: str) -> dict | None:
    try:
        return tenants.latest(scope.p, alias)
    except (OSError, ValueError):
        raise ToolError("the snapshot of %s cannot be read" % alias) from None


def _item(i: dict, today: dt.date) -> dict:
    age = tenants.age_days(i.get("created", ""), today)
    flags = tenants.flags(i, today)
    row = {k: i.get(k, "") for k in ITEM_KEYS if i.get(k) or k in ("handle", "kind", "region", "state")}
    row.update(project=i.get("project") or None, expiry=i.get("expiry") or None,
               created=str(i.get("created", ""))[:10], age_days=int(age) if age.lstrip("-").isdigit() else None,
               flags=flags.split(", ") if flags else [])
    return row


def _no_project(i: dict) -> bool:
    return i.get("project") in (None, "", "-")


def _billed_file(scope: Scope, alias: str, name: str) -> dict | None:
    """One cache of the Financial Dashboard pull, None when it is not there."""
    try:
        return billed.read(billed.folder(scope.p, alias) / name)
    except FileNotFoundError:
        return None
    except billed.BilledError as err:
        raise ToolError(str(err)) from None


def _age(data: dict) -> dict:
    try:
        seconds = billed.age(data)
    except (KeyError, ValueError, TypeError):
        return {"pulled_at": None, "age_hours": None}
    return {"pulled_at": data.get("pulled_at"), "age_hours": round(seconds / 3600, 1)}


def _month(value: str | None) -> str:
    try:
        return billed.month_value(value) if value else _today().strftime("%Y-%m")
    except billed.BilledError as err:
        raise ToolError(str(err)) from None


class Labels:
    """The names of the billed resources of one cache: the handle of the snapshots, else a short neutral label."""

    def __init__(self, data: dict):
        handles = data.get("resource_handles") if isinstance(data.get("resource_handles"), dict) else {}
        self.by_handle = {h: rid for h, rid in handles.items() if isinstance(h, str) and isinstance(rid, str)}
        self.by_rid = {rid: h for h, rid in self.by_handle.items()}

    def of(self, rid: str) -> str:
        if rid in self.by_rid:
            return self.by_rid[rid]
        if not rid:
            return "no resource"
        m = _RID_RE.match(rid)
        if m:
            base = self.by_rid.get(m.group(1)) or _label(m.group(1))
            return "%s.%s" % (base, m.group(2).strip(".").lower())
        return _label(rid)


def _label(rid: str) -> str:
    return "unmapped-" + hashlib.sha256(rid.encode("utf-8", "replace")).hexdigest()[:8]


def _project_ids(scope: Scope, alias: str, code: str, data: dict) -> set[str]:
    """The billed resources of a project on one tenant: its tag in the snapshot and its RESOURCES.md
    (billed.project_resources) and the disks the estimate gives it through their server."""
    try:
        ids = set(billed.project_resources(scope.p, alias, code, data))
    except billed.BilledError as err:
        raise ToolError(str(err)) from None
    except (projects.ProjectError, OSError, ValueError, tenants.TenantError):
        ids = set()
    labels = Labels(data)
    for item in _estimate_items(scope, alias, code):
        rid = labels.by_handle.get(item.get("handle"))
        if rid:
            ids.add(rid)
    return ids


def _cost(scope: Scope) -> dict | None:
    """cost.json as `awb tenant cost` wrote it last, None when it was never written."""
    try:
        data = jsonlimit.loads(tenants._read_regular(tenantcost.cost_path(scope.p)))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, tenants.TenantError):
        raise ToolError("the cost estimate cannot be read") from None
    return data if isinstance(data, dict) else None


def _estimate_items(scope: Scope, alias: str | None, code: str | None) -> list[dict]:
    cost = _cost(scope) or {}
    return [i for i in cost.get("items", []) if isinstance(i, dict)
            and (alias is None or tenantname.same(i.get("tenant"), alias))
            and (code is None or i.get("project") == code)]


def _estimate_age(cost: dict) -> dict:
    out = {"computed": cost.get("computed"), "age_days": None}
    try:
        then = dt.datetime.strptime(cost["computed"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        out["age_days"] = max(0, (_now() - then).days)
    except (KeyError, ValueError, TypeError):
        pass
    return out


# --------------------------------------------------------------------------- the tenant tools


def tenant_list(scope: Scope) -> dict:
    today, month, rows = _today(), _month(None), []
    for alias in _aliases(scope, None):
        snap = _snapshot(scope, alias)
        items = (snap or {}).get("items", [])
        if scope.project:
            items = [i for i in items if i.get("project") == scope.project]
        kinds: dict[str, int] = {}
        for i in items:
            kinds[i.get("kind", "")] = kinds.get(i.get("kind", ""), 0) + 1
        row = {"tenant": alias, "snapshot": (snap or {}).get("date"), "taken": (snap or {}).get("taken"),
               "resources": len(items), "by_kind": kinds}
        if snap and snap.get("date"):
            age = tenants.age_days(snap["date"], today)
            row["snapshot_age_days"] = int(age) if age.isdigit() else None
        if snap and snap.get("unknown"):
            row["not_readable"] = {r: list(k) for r, k in sorted(snap["unknown"].items()) if k}
        if not scope.project:
            row["no_project"] = sum(1 for i in items if _no_project(i))
            row["expired"] = sum(1 for i in items if "expired" in tenants.flags(i, today))
            data = _billed_file(scope, alias, "billed-%s.json" % month)
            row["billed"] = dict({"month": month, "total": data.get("total")}, **_age(data)) if data else \
                {"month": month, "total": None, "note": "no billed cache for this month"}
            state = _billed_file(scope, alias, billed.PULL_STATE)
            if isinstance(state, dict):
                row["pull"] = {k: state[k] for k in ("state", "word", "since", "written") if isinstance(state.get(k),
                                                                                                       str)}
        rows.append(row)
    return {"today": today.isoformat(), "tenants": rows}


def tenant_now(scope: Scope, tenant: str | None, project: str | None, no_project: bool, kind: str | None,
               flag: str | None) -> dict:
    project = scope.want(project)
    if no_project:
        scope.whole("the list of resources without a project")
        if project:
            raise ToolError("ask for a project or for the resources without one, not both")
    today, out, rows = _today(), [], []
    for alias in _aliases(scope, tenant):
        snap = _snapshot(scope, alias)
        if snap is None:
            out.append({"tenant": alias, "snapshot": None, "note": "no snapshot yet"})
            continue
        items = [_item(i, today) for i in snap.get("items", [])
                 if (not project or i.get("project") == project) and (not no_project or _no_project(i))
                 and (not kind or i.get("kind") == kind)]
        items = [i for i in items if not flag or flag in i["flags"]]
        head = {"tenant": alias, "snapshot": snap.get("date"), "taken": snap.get("taken"), "resources": len(items)}
        if snap.get("unknown"):
            head["not_readable"] = {r: list(k) for r, k in sorted(snap["unknown"].items()) if k}
        out.append(head)
        rows += [dict(i, tenant=alias) for i in items]
    rows.sort(key=lambda r: (r["created"] or "9999", r["tenant"], r["handle"]))
    result = {"today": today.isoformat(), "order": "oldest first", "tenants": out}
    _cap(rows, result, "resources")
    return result


def tenant_history(scope: Scope, tenant: str | None, project: str | None, since: str | None,
                   handle: str | None) -> dict:
    project = scope.want(project)
    if not tenant and not project:
        raise ToolError("give a tenant or a project")
    rows = []
    for alias in _aliases(scope, tenant):
        for e in tenants.events(scope.p, alias):
            if not isinstance(e, dict) or (project and e.get("project") != project) \
                    or (since and str(e.get("date", "")) < since) or (handle and e.get("handle") != handle):
                continue
            rows.append(dict({k: e[k] for k in EVENT_KEYS if e.get(k) not in (None, "", [])}, tenant=alias))
    rows.sort(key=lambda r: (str(r.get("date", "")), r["tenant"]), reverse=True)
    result = {"order": "newest first", "events_total": len(rows)}
    _cap(rows, result, "events")
    return result


def tenant_tags(scope: Scope, tenant: str | None, month: str | None) -> dict:
    month, out = _month(month), []
    for alias in _aliases(scope, tenant):
        snap = _snapshot(scope, alias)
        by: dict[str, dict[str, int]] = {}
        for i in (snap or {}).get("items", []):
            name = i.get("project") or "no project"
            if scope.project and name != scope.project:
                continue
            k = by.setdefault(name, {})
            k[i.get("kind", "")] = k.get(i.get("kind", ""), 0) + 1
        count: dict[tuple[str, str], int] = {}
        for n in projecttags.untagged(scope.p.shared, month):
            if tenantname.same(n["tenant"], alias) and (not scope.project or n["project"] == scope.project):
                count[(n["project"], n["service"])] = count.get((n["project"], n["service"]), 0) + 1
        out.append({"tenant": alias, "snapshot": (snap or {}).get("date"),
                    "by_project": [dict({"project": name, "total": sum(k.values())}, **k)
                                   for name, k in sorted(by.items(), key=lambda kv: (kv[0] == "no project", kv[0]))],
                    "untagged_creates": {"month": month, "rows": [{"project": pr, "service": sv, "creates": c}
                                                                 for (pr, sv), c in sorted(count.items())]}})
    return {"tenants": out, "note": "the live quotas of awb tenant tags are not read here: this server calls no API"}


def project_resources(scope: Scope, code: str) -> dict:
    code = scope.want(code)
    row = next((r for r in _register(scope.p) if r.code == code), None)
    today, month, out = _today(), _month(None), []
    for alias in _aliases(scope, None):
        snap = _snapshot(scope, alias)
        running = [_item(i, today) for i in (snap or {}).get("items", []) if i.get("project") == code]
        events = [e for e in tenants.events(scope.p, alias) if isinstance(e, dict) and e.get("project") == code]
        estimate = _estimate_items(scope, alias, code)
        data = _billed_file(scope, alias, "billed-%s.json" % month)
        report = _billed_report(scope, alias, data, code, "day") if data else None
        if not running and not events and not estimate and not (report and _dec(report["total"])):
            continue
        entry = {"tenant": alias, "snapshot": (snap or {}).get("date"), "running": running,
                 "events": [{k: e[k] for k in EVENT_KEYS if e.get(k) not in (None, "", [])} for e in events][-50:],
                 "events_total": len(events),
                 "estimate_month": _eur(sum((_dec(i.get("monthly")) for i in estimate if i.get("monthly") is not
                                             None), Decimal(0)))}
        if report:
            entry["billed"] = {"month": month, "total": report["total"], "age_hours": report["age_hours"]}
        out.append(entry)
    return {"project": code, "today": today.isoformat(),
            "register": {"kind": row.kind, "state": row.state, "customer": _customer(row.customer),
                         "created": row.created} if row else None,
            "tenants": out, "note": None if out else "nothing on any tenant"}


# --------------------------------------------------------------------------- the cost tools


def _billed_report(scope: Scope, alias: str, data: dict, code: str | None, by: str, resource: str | None = None,
                   ) -> dict:
    """One month of one tenant from its cache: the total and the rows by day, product or resource."""
    labels = Labels(data)
    ids = _project_ids(scope, alias, code, data) if code else None
    if resource:
        rid = labels.by_handle.get(resource)
        if rid is None:
            return {"tenant": alias, "month": data.get("month"), "note": "no billed row of %s in this month"
                    % resource}
        mine = {rid, *[d for d in (data.get("resource_disks") or {}).get(rid, []) if isinstance(d, str)]}
        ids = mine if ids is None else mine & ids
    try:
        report = billed.daily_report(data, ids)
    except (KeyError, ValueError, TypeError, InvalidOperation):
        raise ToolError("the billed cache of %s cannot be read" % alias) from None
    out = {"tenant": alias, "month": report["month"], "total": report["total"], **_age(data)}
    if code:
        out["project"] = code
    if resource:
        out["resource"] = resource
        out["with_its_disks"] = sorted(labels.of(r) for r in ids if labels.of(r) != resource)
    if ids is not None and not scope.project and not resource:
        out["tenant_total"] = data.get("total")
    if by == "day" or resource:
        out["days"] = dict(sorted(report["days"].items()))
    if by == "product" or resource:
        out["products"] = [{"product": k, "description": v["description"], "amount": v["amount"]} for k, v in
                           sorted(report["products"].items(), key=lambda kv: (-_dec(kv[1]["amount"]), kv[0]))]
    if by == "resource" and not resource:
        projects_of = {i.get("handle"): i.get("project") or None
                       for i in (_snapshot(scope, alias) or {}).get("items", [])}
        rows = []
        for rid, products_ in (data.get("resources") or {}).items():
            if ids is not None and rid not in ids:
                continue
            name = labels.of(rid)
            amount = sum((_dec(v.get("amount")) for v in products_.values()), Decimal(0))
            rows.append({"resource": name, "project": projects_of.get(name.split(".")[0]), "amount": _eur(amount),
                         "products": [{"product": k, "description": v.get("description", ""),
                                       "amount": _eur(_dec(v.get("amount"))),
                                       "quantity": {u: _num(_dec(q)) for u, q in (v.get("quantities") or {}).items()}}
                                      for k, v in sorted(products_.items())]})
        rows.sort(key=lambda r: (-_dec(r["amount"]), r["resource"]))
        _cap(rows, out, "resources")
    return out


def cost_billed(scope: Scope, tenant: str | None, month: str | None, project: str | None, by: str,
                resource: str | None) -> dict:
    project = scope.want(project)
    month = _month(month)
    if resource and not tenant and len(_aliases(scope, None)) > 1:
        raise ToolError("a resource needs its tenant: each tenant numbers its own handles")
    reports = []
    for alias in _aliases(scope, tenant):
        data = _billed_file(scope, alias, "billed-%s.json" % month)
        reports.append(_billed_report(scope, alias, data, project, by, resource) if data
                       else {"tenant": alias, "month": month, "note": "no billed cache for this month"})
    return {"source": "Financial Dashboard, the owner's hourly pull", "month": month, "by": by,
            "total": _eur(sum((_dec(r.get("total")) for r in reports if r.get("total")), Decimal(0))),
            "note": "the dashboard is about 1.5 h behind; a running month grows", "tenants": reports}


def cost_hours(scope: Scope, tenant: str | None, date: str | None, project: str | None, resource: str | None,
               start: str | None, end: str | None) -> dict:
    project = scope.want(project)
    if not project and not resource:
        raise ToolError("give a project or a resource")
    if bool(start) != bool(end):
        raise ToolError("give from and to together")
    if resource and not tenant and len(_aliases(scope, None)) > 1:
        raise ToolError("a resource needs its tenant: each tenant numbers its own handles")
    date = date or _today().isoformat()
    try:
        lo, hi = billed.window(date, start, end)
    except billed.BilledError as err:
        raise ToolError(str(err)) from None
    reports = []
    for alias in _aliases(scope, tenant):
        data = _billed_file(scope, alias, "billed-hourly-%s.json" % date)
        if data is None:
            reports.append({"tenant": alias, "date": date, "note": "no hourly cache for this day (kept for 61 days)"})
            continue
        labels = Labels(data)
        ids = _project_ids(scope, alias, project, data) if project else None
        if resource:
            rid = labels.by_handle.get(resource)
            mine = {rid, *[d for d in (data.get("resource_disks") or {}).get(rid, []) if isinstance(d, str)]} \
                if rid else set()
            ids = mine if ids is None else mine & ids
        try:
            report = billed.hourly_report(data, ids or set(), lo, hi)
        except (KeyError, ValueError, TypeError, InvalidOperation):
            raise ToolError("the hourly cache of %s cannot be read" % alias) from None
        total = sum((_dec(v["amount"]) for pr in report["resources"].values() for v in pr.values()), Decimal(0))
        reports.append({"tenant": alias, "date": date, "window": report["window"], "total": _eur(total),
                        "age_hours": round(report["age_seconds"] / 3600, 1),
                        "resources": {labels.of(rid): pr for rid, pr in report["resources"].items() if pr},
                        "no_row": sorted(labels.of(rid) for rid in report["no_row_resources"])})
    return {"source": "Financial Dashboard, hourly rows", "time_zone": "Europe/Berlin",
            "note": "the dashboard is about 1.5 h behind", "tenants": reports}


def cost_estimate(scope: Scope, tenant: str | None, project: str | None) -> dict:
    project = scope.want(project)
    cost = _cost(scope)
    if cost is None:
        return {"note": "no estimate yet: the owner runs awb tenant snapshot or awb tenant cost"}
    alias = _aliases(scope, tenant)[0] if tenant else None
    out = {"source": "price list (live price API at the time of the estimate), PAYG",
           "hours_per_month": cost.get("hours_per_month"), "currency": cost.get("currency"),
           **_estimate_age(cost), "prices": [{k: pr.get(k) for k in ("region", "state", "fetched_at", "age_days")}
                                             for pr in cost.get("prices", []) if isinstance(pr, dict)]}
    if alias is None and project is None:
        out.update(total=_eur(_dec(cost.get("total"))), complete=cost.get("complete"), no_price=cost.get("no_price"),
                   unknown_tenants=cost.get("unknown_tenants"),
                   tenants=[{k: t.get(k) for k in ("alias", "snapshot", "status", "items", "no_price", "total")}
                            for t in cost.get("tenants", []) if isinstance(t, dict)],
                   by_kind=cost.get("by_kind"), by_project=cost.get("by_project"), top=cost.get("top"),
                   waste=cost.get("waste"))
        return out
    items = _estimate_items(scope, alias, project)
    rows = [{k: i.get(k) for k in ESTIMATE_KEYS if i.get(k) not in (None, "", [])} for i in items]
    out.update(tenant=alias, project=project, items_total=len(rows),
               total=_eur(sum((_dec(i.get("monthly")) for i in items if i.get("monthly") is not None), Decimal(0))),
               no_price=sum(1 for i in items if i.get("status") == tenantcost.NO_PRICE))
    _cap(rows, out, "items")
    return out


def cost_compare(scope: Scope, code: str, month: str | None) -> dict:
    """Billed cost of a project against the price list. A billed product is compared when the estimate priced the
    same resource with the record of the same code: the list rate times the billed quantity is what the price list
    says to that use. Everything else billed to the project (backups, traffic, licences) is listed as not compared."""
    code = scope.want(code)
    month = _month(month)
    cost = _cost(scope) or {}
    rows, tenants_out = [], []
    sums = {"billed": Decimal(0), "at_list": Decimal(0), "compared": Decimal(0), "estimate": Decimal(0)}
    for alias in _aliases(scope, None):
        estimate = {i.get("handle"): i for i in _estimate_items(scope, alias, code)}
        sums["estimate"] += sum((_dec(i.get("monthly")) for i in estimate.values() if i.get("monthly") is not None),
                                Decimal(0))
        data = _billed_file(scope, alias, "billed-%s.json" % month)
        if data is None:
            if estimate:
                tenants_out.append({"tenant": alias, "note": "no billed cache for %s" % month})
            continue
        labels = Labels(data)
        ids = _project_ids(scope, alias, code, data)
        seen = 0
        for rid in ids:
            name = labels.of(rid)
            item = estimate.get(name)
            for product, value in sorted((data.get("resources") or {}).get(rid, {}).items()):
                seen += 1
                amount = _dec(value.get("amount"))
                quantities = {u: _dec(q) for u, q in (value.get("quantities") or {}).items()}
                row = {"tenant": alias, "resource": name, "product": product,
                       "description": value.get("description", ""), "billed": _eur(amount),
                       "quantity": {u: _num(q) for u, q in quantities.items()}}
                sums["billed"] += amount
                if item and item.get("record") == product and item.get("unit_price") and len(quantities) == 1:
                    rate = _dec(item["unit_price"])
                    quantity = next(iter(quantities.values()))
                    at_list = rate * quantity
                    row.update(list_rate=_num(rate), unit=item.get("unit", ""), at_list=_eur(at_list),
                               difference=_eur(amount - at_list),
                               billed_rate=_num(amount / quantity) if quantity else None)
                    sums["at_list"] += at_list
                    sums["compared"] += amount
                else:
                    row["compared"] = "no: the estimate has no record of this code for this resource"
                rows.append(row)
        if seen or estimate:
            tenants_out.append(dict({"tenant": alias, "billed_rows": seen, "estimate_items": len(estimate)},
                                    **_age(data)))
    rows.sort(key=lambda r: (-_dec(r["billed"]), r["tenant"], r["resource"], r["product"]))
    result = {"project": code, "month": month,
              "billed_total": _eur(sums["billed"]), "billed_compared": _eur(sums["compared"]),
              "at_list": _eur(sums["at_list"]), "difference": _eur(sums["compared"] - sums["at_list"]),
              "billed_not_compared": _eur(sums["billed"] - sums["compared"]),
              "estimate_full_month": _eur(sums["estimate"]),
              "estimate": _estimate_age(cost) if cost else {"note": "no estimate yet"},
              "how": "at_list is the PAYG list rate of the estimate times the billed quantity; difference is billed "
                     "minus at_list, for the compared rows alone. estimate_full_month is the estimate of what the "
                     "project runs now for %s hours, not a share of this month." % (cost.get("hours_per_month", 730)),
              "tenants": tenants_out}
    _cap(rows, result, "rows")
    return result


# --------------------------------------------------------------------------- the project tools


def _customer(value) -> str | None:
    """The customer of a register row: its code, "none", never anything else."""
    if isinstance(value, str) and _CUST_RE.fullmatch(value):
        return value
    return None if value in (None, "", "none", "-") else "[not a code]"


def project_list(scope: Scope, state: str | None, kind: str | None) -> dict:
    try:
        found = projects.load(scope.p)
    except projects.ProjectError as err:
        raise ToolError(str(err)) from None
    service = config.service_project()
    rows = []
    for r in found:
        if r.state == "deleted" or (state and r.state != state) or (kind and r.kind != kind) \
                or (scope.project and r.code != scope.project):
            continue
        row = {"code": r.code, "kind": r.kind, "customer": _customer(r.customer), "state": r.state,
               "created": r.created, "goal": projects.short_goal(projects.goal_of(r.path), 160)}
        if r.code == service:
            row["service_project"] = True
        if r.state == "parked":
            since, reason = projects.park_info(scope.p, r.code) or ("", "")
            row["parked"] = {"since": since or None, "reason": reason or None}
        rows.append(row)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
    return {"projects_total": len(rows), "by_state": counts, "projects": rows}


def board(scope: Scope, project: str | None) -> dict:
    from awb import ownerwaits
    from awb.tcp.web import projects_api

    project = scope.want(project)
    try:
        data = projects_api.board(scope.p)
    except projects_api.Unavailable as err:
        raise ToolError(str(err)) from None
    except projects.ProjectError as err:
        raise ToolError(str(err)) from None
    rows = [{k: v for k, v in r.items() if k not in ("app", "goal_redacted", "board_redacted")}
            for r in data["projects"] if not project or r["code"] == project]
    for r in rows:
        r["customer"] = _customer(r.get("customer"))
    parked = [dict({k: v for k, v in r.items() if k != "board_redacted"}, customer=_customer(r.get("customer")))
              for r in data.get("parked", []) if not project or r["code"] == project]
    out = {"generated_at": data["generated_at"], "projects": rows, "parked": parked}
    waits = ownerwaits.read_summary(scope.p)
    hours = waits.get("hours", {}) if isinstance(waits, dict) else {}
    out["waits_on_the_owner_hours"] = {c: h for c, h in hours.items() if not project or c == project}
    if not project:
        out.update(summary=data["summary"], build=data.get("build"), platform=data.get("platform"),
                   steps=data.get("steps"))
    elif not rows and not parked:
        out["note"] = "%s is not an active or parked project" % project
    return out


# --------------------------------------------------------------------------- the tools as MCP says them

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_TENANT = {"type": "string", "pattern": _ALIAS, "description": "the alias of a test tenant, such as tcp-10491 "
           "(awb_tenants lists them); without it every tenant"}
_PROJECT_ARG = {"type": "string", "pattern": _PROJECT, "description": "a project code, such as tcp-q7m4"}
_MONTH_ARG = {"type": "string", "pattern": _MONTH, "description": "the month as YYYY-MM (default: this month)"}
_HANDLE_ARG = {"type": "string", "pattern": "^%s$" % _HANDLE_RE.pattern, "description": "the handle of a resource, "
               "such as ecs-3; it needs its tenant"}


def _tool(name: str, title: str, description: str, properties: dict, required: tuple = ()) -> dict:
    return {"name": name, "title": title, "annotations": dict(READ_ONLY, title=title), "description": description,
            "inputSchema": {"type": "object", "properties": properties, "required": list(required),
                            "additionalProperties": False}}


TOOLS = [
    _tool("awb_tenants", "Test tenants at a glance",
          "Every test tenant of the Workbench: the date of its last snapshot, the resources by kind, how many carry "
          "no project tag or an expired one, the billed cost of this month so far and whether the hourly pull of "
          "the Financial Dashboard works. Start here.", {}),
    _tool("awb_tenant_now", "What runs on a test tenant",
          "The servers, disks and elastic IPs of the last snapshot, oldest first: handle, kind, size, state, age in "
          "days, the tags awb-project and awb-expiry and the flags no project, expired and idle. Filter by "
          "project, by kind or ask for the resources without a project.",
          {"tenant": _TENANT, "project": _PROJECT_ARG,
           "no_project": {"type": "boolean", "description": "only the resources without the tag awb-project"},
           "kind": {"type": "string", "enum": ["ecs", "evs", "eip"], "description": "servers, disks or elastic IPs"},
           "flag": {"type": "string", "enum": ["no project", "expired", "idle"],
                    "description": "only the resources with this flag"}}),
    _tool("awb_tenant_history", "What appeared, changed and went",
          "The events between the snapshots, newest first: seen, appeared, changed (state, project, size) and "
          "gone, each with its date and handle. Give a tenant or a project; a project is read on every tenant.",
          {"tenant": _TENANT, "project": _PROJECT_ARG, "handle": _HANDLE_ARG,
           "since": {"type": "string", "pattern": _DAY, "description": "only events from this day on (YYYY-MM-DD)"}}),
    _tool("awb_tenant_tags", "Resources per project tag",
          "Per tenant: how many servers, disks and elastic IPs each project tag holds and the creates of the month "
          "that went out without the tag, per project and service.",
          {"tenant": _TENANT, "month": _MONTH_ARG}),
    _tool("awb_project_resources", "One project on every tenant",
          "What a project runs now and what it ran: its resources with age and expiry, its events, the monthly "
          "estimate of what runs and the billed cost of this month.", {"project": _PROJECT_ARG}, ("project",)),
    _tool("awb_cost_billed", "Billed cost of a month",
          "Real billed cost from the Financial Dashboard cache, EUR net: per tenant, with project for the "
          "resources of one project, with resource (and its tenant) for one server and its disks. by says the "
          "rows: day (default), product or resource.",
          {"tenant": _TENANT, "month": _MONTH_ARG, "project": _PROJECT_ARG, "resource": _HANDLE_ARG,
           "by": {"type": "string", "enum": ["day", "product", "resource"], "description": "the rows of the answer"}}),
    _tool("awb_cost_hours", "Billed hours of one day",
          "The hourly rows of one day for the resources of a project or for one resource with its disks: the "
          "intervals with rows, the gaps without one, the quantities and the amount, optionally inside a time "
          "window in Europe/Berlin. Kept for 61 days.",
          {"tenant": _TENANT, "project": _PROJECT_ARG, "resource": _HANDLE_ARG,
           "date": {"type": "string", "pattern": _DAY, "description": "the day as YYYY-MM-DD (default: today)"},
           "from": {"type": "string", "pattern": _TIME, "description": "the start of the window, HH:MM"},
           "to": {"type": "string", "pattern": _TIME, "description": "the end of the window, HH:MM"}}),
    _tool("awb_cost_estimate", "Monthly estimate from the price list",
          "What the resources of the last snapshots cost in a full month at PAYG list prices, as awb tenant cost "
          "wrote it last: the total, by tenant, kind and project, the most expensive items and the waste groups. "
          "With tenant or project: the items one by one with their price record.",
          {"tenant": _TENANT, "project": _PROJECT_ARG}),
    _tool("awb_cost_compare", "Billed cost against the price list",
          "For one project and month: every billed product of its resources next to the list rate of the "
          "estimate, the amount the list says to the billed quantity and the difference; what is billed and has "
          "no list rate in the estimate (backups, traffic) is named apart.",
          {"project": _PROJECT_ARG, "month": _MONTH_ARG}, ("project",)),
    _tool("awb_projects", "The project register",
          "Every project of the Workbench: code, kind, customer code, state, the day it was made and its goal; a "
          "parked one with the day and the reason.",
          {"state": {"type": "string", "enum": ["active", "parked", "closed"], "description": "only this state"},
           "kind": {"type": "string", "maxLength": 20, "pattern": "^[a-z]{1,20}$",
                    "description": "only this kind, such as lab or engagement"}}),
    _tool("awb_board", "The board",
          "The status of every active project as awb board shows it: the recorded status and next step with "
          "their time, how far the status lags behind the work, what the project waits on, its open items, its "
          "deliverables by review state, its live resources and how long it waits on the owner; then the parked "
          "projects, the build line and the TCP platform. With project: that one alone.",
          {"project": _PROJECT_ARG}),
]


def tool_names() -> list[str]:
    return [t["name"] for t in TOOLS]


def run_tool(scope: Scope, name: str, a: dict) -> dict:
    if name == "awb_tenants":
        return tenant_list(scope)
    if name == "awb_tenant_now":
        return tenant_now(scope, a.get("tenant"), a.get("project"), bool(a.get("no_project")), a.get("kind"),
                          a.get("flag"))
    if name == "awb_tenant_history":
        return tenant_history(scope, a.get("tenant"), a.get("project"), a.get("since"), a.get("handle"))
    if name == "awb_tenant_tags":
        return tenant_tags(scope, a.get("tenant"), a.get("month"))
    if name == "awb_project_resources":
        return project_resources(scope, a["project"])
    if name == "awb_cost_billed":
        return cost_billed(scope, a.get("tenant"), a.get("month"), a.get("project"), a.get("by", "day"),
                           a.get("resource"))
    if name == "awb_cost_hours":
        return cost_hours(scope, a.get("tenant"), a.get("date"), a.get("project"), a.get("resource"), a.get("from"),
                          a.get("to"))
    if name == "awb_cost_estimate":
        return cost_estimate(scope, a.get("tenant"), a.get("project"))
    if name == "awb_cost_compare":
        return cost_compare(scope, a["project"], a.get("month"))
    if name == "awb_projects":
        return project_list(scope, a.get("state"), a.get("kind"))
    return board(scope, a.get("project"))


def frame(scope: Scope, payload: dict) -> dict:
    """The answer of a tool with the server, its scope, the time and the rule in front, every id masked."""
    out = {"server": SERVER, "scope": scope.text(),
           "asked_at": _now().astimezone(billed.BERLIN).isoformat(timespec="seconds"), "rule": RULE}
    out.update(payload)
    return safe(out)


def _text_result(scope: Scope, payload: dict, is_error: bool) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(frame(scope, payload), ensure_ascii=False, indent=1,
                                                            default=str)}], "isError": is_error}


def call_tool(scope: Scope, name, args, arg_errors_are_results: bool = False) -> dict:
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if tool is None:
        raise RpcError(_base.INVALID_PARAMS, "unknown tool: %s" % (name if isinstance(name, str) else "(none)"))
    args = {} if args is None else args
    try:
        _base.validate(tool["inputSchema"], args)
    except ArgError as err:
        if not arg_errors_are_results:
            raise
        return _text_result(scope, {"error": err.message}, True)
    try:
        payload = run_tool(scope, name, args)
    except ToolError as err:
        return _text_result(scope, {"error": str(err)}, True)
    except (tenants.TenantError, billed.BilledError) as err:    # fixed texts: aliases, kinds and counts
        return _text_result(scope, {"error": str(err)}, True)
    return _text_result(scope, payload, False)


# --------------------------------------------------------------------------- JSON-RPC over stdio


def _instructions(scope: Scope) -> str:
    return ("The internal server of the Architect Workbench, read-only, for %s. It reads the files the Workbench "
            "keeps on this host (snapshots of the test tenants, the Financial Dashboard cache, the price estimate, "
            "the project register) and calls nothing. %s" % (scope.text(), RULE))


def handle(scope: Scope, msg, session=None) -> dict | None:
    """The response to one message, or None for a notification or a response (as the TCP Facts server answers)."""
    session = session or _base.Session()
    info = {"name": SERVER, "title": TITLE, "version": VERSION}
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _base._error(None, _base.INVALID_REQUEST, "not a JSON-RPC 2.0 message")
    rid = msg.get("id")
    valid_id = isinstance(rid, (str, int)) and not isinstance(rid, bool)
    if "method" not in msg:
        if "result" in msg or "error" in msg:
            return None
        return _base._error(rid if valid_id else None, _base.INVALID_REQUEST,
                            "a message needs a method (or a result or error)")
    method, params = msg["method"], msg.get("params")
    if "id" not in msg:
        return None
    if not isinstance(method, str) or not valid_id:
        return _base._error(rid if valid_id else None, _base.INVALID_REQUEST, "a request needs a method and an id")
    if params is not None and not isinstance(params, dict):
        return _base._error(rid, _base.INVALID_PARAMS, "params must be an object")
    params = params or {}
    try:
        if method == "initialize":
            asked = params.get("protocolVersion")
            if not isinstance(asked, str):
                raise RpcError(_base.INVALID_PARAMS, "initialize needs a protocolVersion")
            session.version = asked if asked in _base.LEGACY else _base.LEGACY[0]
            result = {"protocolVersion": session.version, "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": info, "instructions": _instructions(scope)}
        else:
            era = _base._era(params, session)
            modern = era == _base.MODERN
            if method == "server/discover":
                modern = True
                result = {"supportedVersions": list(_base.PROTOCOLS), "capabilities": {"tools": {}},
                          "instructions": _instructions(scope), "ttlMs": 0, "cacheScope": "private"}
            elif method == "ping" and era != _base.MODERN:
                result = {}
            elif method == "tools/list":
                if params.get("cursor") is not None:
                    raise RpcError(_base.INVALID_PARAMS, "invalid cursor: the list has one page")
                result = {"tools": TOOLS}
                if modern:
                    result.update(ttlMs=3_600_000, cacheScope="private")
            elif method == "tools/call":
                result = call_tool(scope, params.get("name"), params.get("arguments"),
                                   arg_errors_are_results=era is not None and era >= "2025-11-25")
            else:
                raise RpcError(_base.METHOD_NOT_FOUND, "method not found: %s" % method)
            if modern:
                result = dict(result, resultType="complete", _meta={_base.META + "serverInfo": info})
    except RpcError as err:
        return _base._error(rid, err.code, err.message, err.data)
    except Exception as err:                         # never a value of a file in the message
        return _base._error(rid, _base.INTERNAL_ERROR, "the server failed (%s)" % type(err).__name__)
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def serve(scope: Scope, stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    session = _base.Session()
    while True:
        got = _base._read_line(stdin)
        if got is None:
            break
        line, too_long = got[0].strip(), got[1]
        if not line and not too_long:
            continue
        if too_long:
            out = _base._error(None, _base.PARSE_ERROR, "a line longer than %d bytes" % _base.MAX_LINE)
        else:
            try:
                msg = jsonlimit.loads(line.decode("utf-8"))
            except (ValueError, UnicodeDecodeError, RecursionError):
                out = _base._error(None, _base.PARSE_ERROR, "not JSON")
            else:
                if isinstance(msg, list):
                    out = [r for r in (handle(scope, m, session) for m in msg) if r is not None] if msg else \
                        _base._error(None, _base.INVALID_REQUEST, "an empty batch")
                    out = out or None
                else:
                    out = handle(scope, msg, session)
        if out is not None:
            try:
                stdout.write(_base._encode(out))
                stdout.flush()
            except (BrokenPipeError, ValueError):
                return


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="awb mcp", description="The internal read-only MCP server of the Workbench: "
                                 "test tenants, billed cost and projects for an assistant. Never public.")
    sub = ap.add_subparsers(dest="command")
    s = sub.add_parser("serve", help="the server over stdio (claude mcp add awb -- awb mcp serve)")
    s.add_argument("--project", help="answer for this project alone; a project session is narrowed by itself")
    sub.add_parser("tools", help="the names of the tools, one per line")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    if args.command == "tools":
        print("\n".join(tool_names()))
        return 0
    if args.command != "serve":
        ap.print_usage(sys.stderr)
        return 2
    try:
        scope = access(config.paths(), Path.cwd(), args.project)
    except AccessError as err:
        print("awb mcp: %s" % err, file=sys.stderr)
        return 2
    print("awb mcp: read-only, %d tools, for %s" % (len(TOOLS), scope.text()), file=sys.stderr)
    try:
        serve(scope)
    except KeyboardInterrupt:
        pass
    try:
        sys.stdout.flush()
    except (BrokenPipeError, ValueError):
        sys.stdout = None
    return 0


if __name__ == "__main__":
    sys.exit(main())
