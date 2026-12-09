"""Resources on the test tenants, tracked over time (T-63).

    awb tenant setup ALIAS [--domain-id ID] [--region R] [--lab-key | --lab-user] [--alerts [--topic URN]]
                                                                        owner side: a new tenant in one command
    awb tenant password ALIAS                                           owner side: store and load an admin password
    awb tenant add ALIAS --keys pass:ENTRY|file:PATH [--region R]...   owner side: a tenant and its read-only key
    awb tenant add-readonly ALIAS --domain-id ID [--login | --key] [--region R]...   (default eu-de and eu-nl)
    awb tenant regions ALIAS --region R [--region R]...   owner side: the regions of a read-only tenant
    awb tenant projects ALIAS [--project CODE]            the projects a read-only tenant is read in, GET only
                                                                        owner side: a read-only tenant (RT)
    awb tenant remove ALIAS                                             owner side: forget a read-only tenant
    awb tenant grant ALIAS CODE, awb tenant revoke ALIAS CODE           owner side: a project reads a read-only tenant
    awb tenant mode ALIAS write|readonly [--note TEXT]                  owner side: a customer tenant to write and back
                                                                        (its helper key: pass insert
                                                                        awb/tenant/ALIAS/helper/ak|sk, docs/tenants.md)
    awb tenant bucket-grant TENANT BUCKET CODE --owner-word TEXT [--day YYYY-MM-DD]
                                                                        owner side: one existing bucket to one project
    awb tenant bucket-revoke TENANT BUCKET, awb tenant bucket-grants    owner side: take it back, list them
    awb tenant kit [ALIAS [BUCKET | --remove]]                          owner side: the kit bucket of a customer
                                                                        tenant (awb/tcp/kitbucket.py)
    awb tenant sqlserver ALIAS [--region R] [--yes]                     owner side: the SQL Server test user, key
                                                                        and bucket (awb/tcp/sqlserverkey.py)
    awb tenant snapshot [ALIAS]...                                      owner side: list the tenant, GET only
    awb tenant list                                                     every tenant, what runs there now
    awb tenant now ALIAS                                                what runs there now, oldest first
    awb tenant history ALIAS [--project CODE] [--since YYYY-MM-DD]      what appeared, changed and went, when
    awb tenant at ALIAS YYYY-MM-DD                                      what ran there on a day
    awb tenant project CODE                                             what a project runs and ran, on every tenant
    awb tenant tags [ALIAS]                                             resources per project tag next to the quotas (PT)
    awb tenant cost [--json]                                            owner side: the monthly estimate (B-048)
    awb tenant cost note HANDLE TEXT                                    owner side: a note on one item of it

A snapshot lists the servers, disks and elastic IPs of every region of the tenant (the sources of the sweep,
awb/tcp/sweep.py) and keeps them in `<shared>/tenants/<alias>/snapshots/<date>.json`. Each resource is kept as a
neutral handle (`ecs-3`), its kind, region, creation time, state, size and its two tags: `awb-project` (the project
code) and `awb-expiry`; a server also keeps its OS family (`os`: windows or linux from metadata.os_type, else
unknown) and a disk the handles of the servers it is attached to (`attached`, empty for none). Names and ids are never kept in the snapshot; the ids stay in the tenant's handle file
(mode 600, owner only). A snapshot is compared with the one before it and the difference goes to
`<shared>/tenants/<alias>/events.jsonl`, one line per event, never rewritten: `seen` (in the first snapshot, with its
own creation time), `appeared`, `changed` (state, project, size) and `gone`. A listing that could not be read is
recorded as unknown for that kind and region and never read as empty: nothing is reported gone because of it.

The key of a tenant is a read-only key (list rights only) so that a daily snapshot runs without anyone: `file:PATH`
names a file of the owner (mode 600) with `ak=` and `sk=` lines, `pass:ENTRY` the entries `ENTRY/ak` and `ENTRY/sk`
of the password store. The work user never gets a key: it reads what the snapshots recorded.

`setup` (T10) does it all from the admin login that the owner put into the password store once
(`awb/admin/ALIAS/domain`, `user`, `password`): a domain-scoped password token, the group awb-read with Tenant Guest
on all projects, the user awb-read-<number of the alias> with programmatic access in it, its key written to
`awb/tenant/ALIAS/ak|sk` through `pass insert -m` (standard input), with --lab-key a key of the admin user to
`awb/tenant/ALIAS/lab/ak|sk` (with --lab-user a user awb-lab-<number> instead, whose group awb-lab also holds the
custom policy awb-lab-notify: publish to the owner's mail topic and read the CTS alert, nothing else), with --alerts the CTS alert awb_new_access_key to the SMN topic of keys.conf, then
`add`, `awb keys unlock` and the first snapshot. Only what is missing is made; a second run says nothing to do.
It prints names and counts, never a value. Without --domain-id the domain is the one of the admin token, named with
the first 6 characters of its id (B-050). When the store holds a read key already that awb-read-<number> does not
own (a tenant connected before T10), setup finds the owner of that key with the admin token (GET
/v3.0/OS-CREDENTIAL/credentials/{key}, the key never shown) and puts that user into awb-read in place of a new user
and key, then takes a snapshot and the cost estimate. It deletes no key, user or group; a key of the admin user or
one that IAM does not know is refused.

`add-readonly` (task RT, awb/tcp/readonly.py) registers a tenant of a customer or partner where nothing may change:
it checks by name that the pass entries are there (`awb/tenant/ALIAS/ak|sk` for --key, `login/domain|user|password`
for --login), writes the readonly line of keys.conf and runs `awb keys unlock`. It is not in the register of
tenants.tsv, so no snapshot and no sweep reads it. `grant` lets one project's sessions read it; nothing else does.
Without --region it reads eu-de and eu-nl; `regions` changes the regions of a registered one without asking for its
login again and runs `awb keys unlock`. `projects` (a session of a granted project, or the owner) lists the region
projects and sub-projects of the tenant's domain in its regions through the key service (GET /v3/auth/projects);
`awb cloud call --tenant ALIAS --scope NAME GET ...` reads one of them.

`bucket-grant` (awb/tcp/bucketgrant.py) gives one bucket the owner made under another name than <code>-... to one
project alone, with his words and the day, in `<vault>/bucket-grants.json`: the key service then lets that project's
sessions read it (`awb cloud call GET obs /BUCKET`) and move files with `awb lab obs`, and refuses it for every other
project. It is refused for the work user; the desk runs it as the owner user on his word.

`mode` (task TW, B-031) switches a customer tenant to write once the customer gave the owner a written OK, with the
day and `--note` in the tenant_write line of keys.conf, after it checked by name that pass holds the write credential
(`awb/tenant/ALIAS/write/ak|sk` or `write/login/domain|user|password`); then it runs `awb keys unlock`. `mode ALIAS
readonly` takes the line out and tells the running key service at once (the admin op tenant_readonly). Both are
refused for the work user and in an assistant session. `list` shows every customer tenant with its mode.

`cost` (B-048, awb/tcp/tenantcost.py, loaded by name) prices the latest snapshot of every tenant with one fetch of
the live price API per region (730 hours a month) and writes `<shared>/tenants/cost.json` for the console; `snapshot`
runs it after the snapshots. `cost note HANDLE TEXT` keeps an owner note on one item in
`<shared>/tenants/cost-notes.tsv`.

The history is kept for good. The tenants are named by aliases (tcp-10491), never by their ids: a tenant id is an
identifier the commit gate refuses. A tenant alias is tcp- and the five or six digits of the tenant, never a project
code (tcp- and four characters). test-10491, the old name, is a synonym of tcp-10491 for 30 days from the date in
rules/tenant-alias-window.txt: it prints one line "test-10491 is the old name of tcp-10491, until DATE" and is refused
after that date (`resolve`). Every command takes either name for a tenant of the register.
"""
from __future__ import annotations

import datetime
import fcntl
import json
import os
import stat
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from awb import codes, config, jobs, obs, safefile, tenantname
from awb.tcp import sweep as _sweep

TENANTS_DIR = "tenants"
REGISTER = "tenants.tsv"
EVENTS = "events.jsonl"
SNAPSHOTS = "snapshots"
HANDLES = "handles.json"
_ALIAS_RE = re.compile("^" + codes.NOT_A_PROJECT + r"[a-z][a-z0-9-]{1,30}\Z")
"""An alias: small letters, digits and dashes (the end is Z, not $, which lets a trailing newline through). A
project code is never one (tcp-q7m4, also tcp-1049 with the older alphabet): a project and a tenant stay apart."""
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")
_PROJECT_TAG_RE = re.compile(codes.TCP_PROJECT_WIDE)          # as tenant_api.project_tag of the console
_CODE_RE = re.compile("^%s$" % codes.TCP_PROJECT_WIDE)       # pinned by test_codes: callers use fullmatch
_REGION_OK = re.compile(r"^[a-z]{2}-[a-z0-9]{2,10}\Z")       # check_region's "$" lets a trailing newline through
FIELDS = ("alias", "regions", "keys", "added")
PASS_REF, FILE_REF = "pass" + ":", "file" + ":"
"""The two ways a tenant names its read-only key."""
LOCK = ".lock"
_ERROR_CODE_RE = re.compile(r"^[A-Za-z0-9._-]{1,40}\Z")


class TenantError(Exception):
    """A tenant problem. The message names aliases, kinds and counts, never a key or an id."""


@dataclass
class Tenant:
    alias: str
    regions: tuple[str, ...]
    keys: str
    added: str


def root(p: config.Paths) -> Path:
    return p.shared / TENANTS_DIR


def folder(p: config.Paths, alias: str) -> Path:
    return root(p) / alias


# --------------------------------------------------------------------------- the register of tenants


def _shown_alias(alias) -> str:
    """The alias for a message: itself when it reads like one, else a neutral word (an error never echoes a value)."""
    return alias if isinstance(alias, str) and _ALIAS_RE.match(alias) else "that alias"


def _printable(text: str) -> str:
    """Text from outside (a domain name of a token) for one output line: control and line characters dropped."""
    return "".join(c for c in str(text) if c.isprintable())[:80]


def _read_regular(path: Path) -> str:
    """The text of a regular file, opened without following a link and without blocking on a FIFO."""
    data = safefile.read_regular(path, cloexec=True, refuse=lambda: TenantError("%s is no regular file" % path.name))
    return data.decode("utf-8")


def _append(path: Path, text: str) -> None:
    """Append to a file without following a link planted where it stands."""
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o666)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise TenantError("%s is no regular file" % path.name)
        data = text.encode("utf-8")
        while data:
            data = data[os.write(fd, data):]
    finally:
        os.close(fd)


class _Lock:
    """An exclusive lock on `folder/.lock` (opened without following a link): two runs at once go in turn."""

    def __init__(self, where: Path):
        self.path = where / LOCK
        self.fd = -1

    def __enter__(self):
        try:
            self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o660)
        except OSError:
            raise TenantError("the lock of %s cannot be taken" % self.path.parent.name) from None
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        os.close(self.fd)
        return False


def load(p: config.Paths) -> list[Tenant]:
    try:
        lines = _read_regular(root(p) / REGISTER).splitlines()
    except FileNotFoundError:
        return []
    except OSError:
        raise TenantError("the register of tenants cannot be read (a link or no regular file)") from None
    except UnicodeDecodeError:
        raise TenantError("the register of tenants is not UTF-8") from None
    out = []
    for line in lines[1:]:
        cols = line.split("\t")
        if len(cols) == len(FIELDS) and _ALIAS_RE.match(cols[0]):
            out.append(Tenant(cols[0], tuple(r for r in cols[1].split(",") if r), cols[2], cols[3]))
    return out


# tcp-NNNNN is the name of a tenant; test-NNNNN, its old name, is a synonym for a window (awb/tenantname.py)
window_end = tenantname.window_end
twin = tenantname.twin


def canonical(alias, today: datetime.date | None = None, say: Callable[[str], None] | None = None,
              window: Path | None = None):
    """tenantname.canonical with a TenantError: the old name is refused after its window."""
    try:
        return tenantname.canonical(alias, today, say, window)
    except tenantname.OldNameRefused as err:
        raise TenantError(str(err)) from None


def resolve(alias, known, today: datetime.date | None = None, say: Callable[[str], None] | None = None,
            window: Path | None = None):
    """The name in `known` (the aliases of a register or of the key service) that `alias` stands for: the alias
    itself or its other form; the canonical name when neither is there, for the caller to refuse."""
    name = canonical(alias, today, say, window)
    known = set(known)
    if name in known:
        return name
    other = twin(name)
    return other if other in known else name


def get(p: config.Paths, alias: str, today: datetime.date | None = None) -> Tenant:
    """The tenant of an alias. tcp-10491 and test-10491 are one tenant, whichever the register holds."""
    found = load(p)
    want = resolve(alias, [t.alias for t in found], today)
    for t in found:
        if t.alias == want:
            return t
    raise TenantError("no tenant with the alias %s (awb tenant list)" % _shown_alias(alias))


def add(p: config.Paths, alias: str, keys: str, regions: list[str], today: str | None = None) -> Tenant:
    if not _ALIAS_RE.match(alias or ""):
        raise TenantError("an alias reads like test-1: small letters, digits and dashes")
    # a tab or a line character in the reference would split the row: a second, forged tenant in the register
    if (not isinstance(keys, str) or not keys.startswith((PASS_REF, FILE_REF)) or len(keys) < 6
            or not keys.isprintable()):
        raise TenantError("the key reads pass:ENTRY or file:PATH")
    from awb.tcp.cloud import check_region

    regions = [check_region(r) for r in (regions or ["eu-de"])]
    if any(not _REGION_OK.match(r) for r in regions):
        raise TenantError("a region reads like eu-de")
    t = Tenant(alias, tuple(regions), keys, today or datetime.date.today().isoformat())
    config.make_dir(root(p), 0o770, shared=True)
    reg = root(p) / REGISTER
    # two adds at once: the second waits, sees the first row and writes no second head line
    with _Lock(root(p)):
        if any(x.alias in (alias, twin(alias)) for x in load(p)):
            raise TenantError("the alias %s is taken" % alias)
        try:
            new = reg.lstat().st_size == 0
        except FileNotFoundError:
            new = True
        _append(reg, ("\t".join(FIELDS) + "\n" if new else "")
                + "\t".join([t.alias, ",".join(t.regions), t.keys, t.added]) + "\n")
    return t


def keys_of(t: Tenant) -> obs.Keys:
    if t.keys.startswith(PASS_REF):
        try:
            return obs.keys_from_reference(t.keys)
        except obs.OBSError as err:
            raise TenantError("the key of %s: %s" % (t.alias, err)) from None
    path = Path(os.path.expanduser(t.keys[5:]))
    try:
        # one handle for the mode check and the read, never blocking on a FIFO, a regular file only
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_size > 1 << 16:
                raise OSError("no regular key file")
            if st.st_mode & 0o077:
                raise TenantError("the key file of %s is open to others: chmod 600 it" % t.alias)
            text = os.read(fd, (1 << 16) + 1).decode("utf-8")
        finally:
            os.close(fd)
    except (OSError, UnicodeDecodeError):
        raise TenantError("the key file of %s cannot be read" % t.alias) from None
    vals = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    ak, sk = vals.get("ak", "").strip(), vals.get("sk", "").strip()
    if not ak or not sk:
        raise TenantError("the key file of %s needs an ak= and an sk= line" % t.alias)
    return obs.Keys(ak, sk)


# --------------------------------------------------------------------------- snapshots


def _size(kind: str, raw: dict) -> str:
    if kind == "ecs":
        fl = raw.get("flavor")
        return str(fl.get("id") or fl.get("name") or "") if isinstance(fl, dict) else ""
    if kind == "evs":
        size, vtype = raw.get("size"), raw.get("volume_type")
        return ("%s GB %s" % (size, vtype or "")).strip() if size is not None else ""
    if kind == "eip":
        bw = raw.get("bandwidth_size")
        return "%s Mbit/s" % bw if bw is not None else ""
    return ""


def _os(raw: dict) -> str:
    """The OS family of a server from metadata.os_type: windows, linux or unknown, never the image name."""
    meta = raw.get("metadata")
    family = str(meta.get("os_type") or "").strip().lower() if isinstance(meta, dict) else ""
    return family if family in ("windows", "linux") else "unknown"


def _attached(raw: dict, handles: _sweep.Handles) -> str:
    """The handles of the servers a disk is attached to, comma separated; empty when it is attached to none."""
    found = []
    for a in raw.get("attachments") or ():
        sid = a.get("server_id") if isinstance(a, dict) else None
        if isinstance(sid, str) and sid:
            h = handles.handle("ecs", sid)
            if h not in found:
                found.append(h)
    return ",".join(found)


Lister = Callable[[str, str, str, str], jobs.Listing]


def take(t: Tenant, handles: _sweep.Handles, listers: dict[str, Lister], now: datetime.datetime,
         neutral_project: str | None = None) -> dict:
    """One snapshot of the tenant: every source in every region. `listers[region](service, path, key, paging)`.
    On a customer tenant `neutral_project` (the one project it is granted to) is the project of a resource with
    purpose=migration (sweep.attribute)."""
    items: list[dict] = []
    unknown: dict[str, list[str]] = {}
    foreign = 0
    for region in t.regions:
        lister = listers[region]
        for kind, service, path, key, paging in _sweep.SOURCES:
            listing = lister(service, path, key, paging)
            if listing.state == jobs.UNKNOWN:
                unknown.setdefault(region, []).append(kind)
                continue
            for raw in listing.items:
                if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
                    continue
                tags = _sweep.attribute(_sweep.tags(raw.get("tags") or (raw.get("metadata") or {}).get("tags")),
                                        neutral_project)
                # a tag value is anyone's text: kept only in the form the Workbench writes, else - and counted
                project, expiry = (tags.get(_sweep.PROJECT_TAG, ""), tags.get(_sweep.EXPIRY_TAG, ""))
                if project and not _PROJECT_TAG_RE.fullmatch(project):
                    project, foreign = "-", foreign + 1
                if expiry and not _DATE_RE.fullmatch(expiry):
                    expiry, foreign = "-", foreign + 1
                items.append({
                    "handle": handles.handle(kind, raw["id"]),
                    "kind": kind,
                    "region": region,
                    "created": _sweep._created(raw),
                    "state": _sweep._state(kind, raw),
                    "size": _size(kind, raw),
                    "project": project,
                    "expiry": expiry,
                })
                if kind == "ecs":
                    items[-1]["os"] = _os(raw)
                elif kind == "evs":
                    items[-1]["attached"] = _attached(raw, handles)
    items.sort(key=lambda i: (i["created"], i["handle"]))
    snap = {"alias": t.alias, "date": now.date().isoformat(), "taken": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "regions": list(t.regions), "unknown": unknown, "items": items}
    if foreign:
        snap["foreign_tags"] = foreign
    return snap


def snapshots(p: config.Paths, alias: str) -> list[Path]:
    d = folder(p, alias) / SNAPSHOTS
    try:
        return sorted(f for f in d.iterdir() if _DATE_RE.match(f.stem) and f.suffix == ".json")
    except FileNotFoundError:
        return []


def read_snapshot(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def diff(before: dict | None, after: dict) -> list[dict]:
    """The events between two snapshots. A kind that was unknown in a region in either snapshot reports nothing
    gone there."""
    date = after["date"]
    if before is None:
        return [dict(item, event="seen", date=date) for item in after["items"]]
    old = {i["handle"]: i for i in before["items"]}
    new = {i["handle"]: i for i in after["items"]}
    blind = {(r, k) for snap in (before, after) for r, kinds in snap.get("unknown", {}).items() for k in kinds}
    out: list[dict] = []
    for h, item in new.items():
        if h not in old:
            out.append(dict(item, event="appeared", date=date))
            continue
        changed = [f for f in ("state", "project", "size", "expiry") if old[h].get(f) != item.get(f)]
        if changed:
            out.append(dict(item, event="changed", date=date, fields=changed,
                            was={f: old[h].get(f) for f in changed}))
    for h, item in old.items():
        if h not in new and (item["region"], item["kind"]) not in blind:
            out.append(dict(item, event="gone", date=date))
    return out


def record(p: config.Paths, snap: dict) -> list[dict]:
    """Keep the snapshot of the day (a second one on the same day replaces the first) and append its events."""
    if not _ALIAS_RE.match(str(snap.get("alias"))) or not _DATE_RE.match(str(snap.get("date"))):
        raise TenantError("a snapshot names an alias and a day")
    d = folder(p, snap["alias"])
    config.make_dir(d / SNAPSHOTS, 0o770, shared=True)
    # two snapshots at once: the second waits, reads the first as its base and records no event twice
    with _Lock(d):
        earlier = [s for s in snapshots(p, snap["alias"]) if s.stem < snap["date"]]
        today = [s for s in snapshots(p, snap["alias"]) if s.stem == snap["date"]]
        base = read_snapshot(today[0]) if today else (read_snapshot(earlier[-1]) if earlier else None)
        events = diff(base, snap)
        target = d / SNAPSHOTS / ("%s.json" % snap["date"])
        # a fresh name, created exclusively: a link planted at a known temp name is never written through
        tmp = target.with_name(".%s.%d.%s.tmp" % (target.name, os.getpid(), os.urandom(4).hex()))
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o666)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(snap, indent=1) + "\n")
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        if events:
            _append(d / EVENTS, "".join(json.dumps(e, sort_keys=True) + "\n" for e in events))
    return events


def snapshot(p: config.Paths, t: Tenant, make_lister: Callable[[Tenant, str], Lister] | None = None,
             now: datetime.datetime | None = None) -> tuple[dict, list[dict]]:
    now = now or datetime.datetime.now(datetime.timezone.utc)
    config.make_dir(folder(p, t.alias), 0o770, shared=True)
    handles = _sweep.Handles(folder(p, t.alias) / HANDLES)
    make_lister = make_lister or _cloud_lister
    from awb.tcp import readonly

    snap = take(t, handles, {r: make_lister(t, r) for r in t.regions}, now, readonly.sole_project(p, t.alias))
    handles.save()
    try:
        os.chmod(folder(p, t.alias) / HANDLES, 0o600)
    except OSError:
        pass
    return snap, record(p, snap)


def _cloud_lister(t: Tenant, region: str) -> Lister:
    from awb.tcp.cloud import Client

    c = Client(keys_of(t), region, label=t.alias)
    return lambda service, path, key, paging: c.list(service, path, key, paging=paging)


# --------------------------------------------------------------------------- setting a tenant up (T10)

ADMIN_PREFIX = "awb/admin"
TENANT_PREFIX = "awb/tenant"
READ_GROUP = "awb-read"
READ_ROLE = "readonly"
LAB_GROUP = "awb-lab"
# The lab user of --lab-user (T12 part 3, P1): the system policies of the services a project's Terraform set may use
# (tf_services), by their display names in the IAM permissions reference of the docs mirror
# (identity-access-management/doc/permissions). Each is granted on the region's project only, but OBS, a global
# service, which IAM grants on the account. No IAM policy: the lab key creates no identity.
LAB_POLICIES = (("ecs", "ECS FullAccess"), ("evs", "EVS Admin"), ("vpc", "VPC FullAccess"), ("elb", "ELB FullAccess"),
                ("nat", "NAT FullAccess"), ("dns", "DNS FullAccess"), ("ims", "IMS FullAccess"),
                ("obs", "OBS OperateAccess"))
GLOBAL_SERVICES = ("obs",)
# The custom policy of the owner's mail (2026-12-09): the key service publishes to notify_topic and reads its
# subscriptions and the CTS alert with the lab key of bucket_tenant (keys.py _notify, _notify_check). The SMN
# permissions page of the docs mirror (simple-message-notification/umn/source/overview/permissions.rst) puts
# publishing under smn:topic:publish and querying topics and subscriptions under smn:topic:list; the CTS page names
# no action, cts:notification:list was proven live on test-10503. A lab key without it answers SMN.00308.
NOTIFY_POLICY = "awb-lab-notify"
NOTIFY_ACTIONS = ("smn:topic:publish", "smn:topic:list", "cts:notification:list")
"""The system role shown as Tenant Guest: list and read rights on every service, nothing else."""
ALERT_NAME = "awb_new_access_key"
ALERT_OPERATIONS = [{"service_type": "IAM", "resource_type": "credential", "trace_names": ["createCredential"]}]
_DOMAIN_ID_RE = re.compile(r"^[0-9a-f]{32}\Z")
_URN_RE = re.compile(r"^urn:smn:([a-z]{2}-[a-z0-9]{2,10}):([0-9a-f]{32}):[A-Za-z0-9_-]{1,255}\Z")


class Store:
    """The owner's password store, by entry name. A value goes in through standard input and comes out of
    `show` only; no value is ever an argument or a log line."""

    def __init__(self, root: Path | None = None, run=subprocess.run):
        self.root = root or Path(os.environ.get("PASSWORD_STORE_DIR", "~/.password-store")).expanduser()
        self.run = run

    def has(self, entry: str) -> bool:
        return (self.root / (entry + ".gpg")).is_file()

    def show(self, entry: str) -> str:
        try:
            r = self.run(["pass", "show", entry], capture_output=True, text=True, timeout=60,
                         stdin=subprocess.DEVNULL, check=False)
        except (OSError, subprocess.SubprocessError) as err:
            raise TenantError("the password store cannot be read (%s)" % type(err).__name__) from None
        lines = r.stdout.strip().splitlines() if r.returncode == 0 else []
        if not lines or not lines[0].strip():
            raise TenantError("the password store gives nothing for %s" % entry)
        return lines[0].strip()

    def insert(self, entry: str, value: str, replace: bool = False) -> None:
        try:
            r = self.run(["pass", "insert", "-m", entry] + (["-f"] if replace else []), input=value + "\n",
                         capture_output=True, text=True, timeout=60, check=False)
        except (OSError, subprocess.SubprocessError) as err:
            raise TenantError("the password store cannot be written (%s)" % type(err).__name__) from None
        if r.returncode != 0:
            raise TenantError("pass insert of %s failed (exit %d)" % (entry, r.returncode))


class Iam:
    """Token calls to IAM and CTS with the admin login of a tenant. The password goes into the body of the token
    request only; the token stays in this object. An error names the status and the error code, never a body."""

    def __init__(self, region: str = "eu-de", endpoint: str | None = None, timeout: float = 30.0):
        self.region = region
        self.endpoint = (endpoint or os.environ.get("AWB_CLOUD_ENDPOINT") or "").rstrip("/") or None
        self.timeout = timeout
        self.token = ""

    def base(self, service: str) -> str:
        return self.endpoint or "https://%s.%s.otc.t-systems.com" % (service, self.region)

    def _send(self, method: str, service: str, path: str, body=None, query: dict | None = None,
              token: str | None = None) -> tuple[int, dict, dict]:
        import http.client
        import urllib.error
        import urllib.parse
        import urllib.request

        url = self.base(service) + path + ("?" + urllib.parse.urlencode(query) if query else "")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json;charset=utf8")
        token = self.token if token is None else token
        if token:
            req.add_header("X-Auth-Token", token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                status, raw, headers = resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as err:
            status, raw, headers = err.code, err.read(), dict(err.headers or {})
        except (urllib.error.URLError, OSError, http.client.HTTPException) as err:
            raise TenantError("no answer from %s (%s)" % (service, type(err).__name__)) from None
        except ValueError:
            # http.client refuses a control character or a blank in the URL with the URL in its message: the path
            # may hold a key, so nothing of it is shown
            raise TenantError("the request to %s could not be sent: the path holds a character a URL cannot "
                              "carry" % service) from None
        try:
            parsed = json.loads(raw) if raw else {}
        except ValueError:
            parsed = {}
        return status, parsed if isinstance(parsed, dict) else {}, headers

    @staticmethod
    def _code(data: dict) -> str:
        err = data.get("error")
        code = str(err.get("code") or "") if isinstance(err, dict) else str(data.get("error_code") or "")
        # the code is the answer's text: shown only in the form of an error code, never a value it may carry
        return code if _ERROR_CODE_RE.match(code) else ("(code withheld)" if code else "")

    def login(self, domain: str, user: str, password: str, domain_id: str | None, project: str | None = None) -> dict:
        """A password token, scoped to the domain (by its id; without one by its name) or to the project named
        like the region. Returns the token body."""
        where = {"id": domain_id} if domain_id else {"name": domain}
        scope = {"project": {"name": project, "domain": where}} if project else {"domain": where}
        body = {"auth": {"identity": {"methods": ["password"], "password": {
            "user": {"name": user, "password": password, "domain": {"name": domain}}}}, "scope": scope}}
        status, data, headers = self._send("POST", "iam", "/v3/auth/tokens", body, token="")
        token = {k.lower(): v for k, v in headers.items()}.get("x-subject-token", "")
        if status != 201 or not token or not isinstance(data.get("token"), dict):
            raise TenantError("the admin login was refused (HTTP %d %s)" % (status, self._code(data)))
        if not project:
            self.token = token
        data["token"]["_id"] = token
        return data["token"]

    def call(self, method: str, service: str, path: str, body=None, query: dict | None = None,
             token: str | None = None, ok: tuple[int, ...] = (200, 201, 204), shown: str | None = None
             ) -> tuple[int, dict]:
        """One call. An error names `shown` (default: the path with its ids masked): a path that holds a key gives
        the path to print."""
        status, data, _ = self._send(method, service, path, body, query, token)
        if status not in ok:
            shown = shown or re.sub(r"[0-9a-f]{32}|[0-9a-f-]{36}", "{id}", path)
            raise TenantError("%s %s answered HTTP %d %s" % (method, shown, status, self._code(data)))
        return status, data


def read_user_name(alias: str) -> str:
    m = re.search(r"(\d+)$", alias)
    return "awb-read-%s" % (m.group(1) if m else alias)


def lab_user_name(alias: str) -> str:
    m = re.search(r"(\d+)$", alias)
    return "awb-lab-%s" % (m.group(1) if m else alias)


def _lab_user(iam: "Iam", store: "Store", domain_id: str, region: str, alias: str, prefix: str,
              done: list[str]) -> bool:
    """The lab user (P1): group awb-lab with the policies of LAB_POLICIES on the region's project (OBS on the
    account), the user awb-lab-<number> in it, its key under prefix/ak|sk. A lab key of another user there (the admin
    of --lab-key) is replaced; that key stays in IAM until the owner deletes it. True when anything changed."""
    changed = False
    _, data = iam.call("GET", "iam", "/v3/projects", query={"name": region, "domain_id": domain_id})
    project = _one(data.get("projects") or [], region)
    if not project:
        raise TenantError("IAM knows no project %s in this account" % region)
    _, data = iam.call("GET", "iam", "/v3/roles")
    by_name = {r.get("display_name"): r for r in data.get("roles") or [] if isinstance(r, dict)}
    missing = [name for _, name in LAB_POLICIES if name not in by_name]
    if missing:
        raise TenantError("IAM knows no system policy %s" % ", ".join(missing))
    _, data = iam.call("GET", "iam", "/v3/groups", query={"name": LAB_GROUP, "domain_id": domain_id})
    group = _one(data.get("groups") or [], LAB_GROUP)
    if group:
        done.append("group %s: present" % LAB_GROUP)
    else:
        _, data = iam.call("POST", "iam", "/v3/groups", {"group": {
            "name": LAB_GROUP, "domain_id": domain_id,
            "description": "Workbench lab key: the Terraform services in the lab project, no IAM"}})
        group, changed = data["group"], True
        done.append("group %s: created" % LAB_GROUP)
    for service, name in LAB_POLICIES:
        rid = by_name[name]["id"]
        where = ("/v3/domains/%s" % domain_id) if service in GLOBAL_SERVICES else ("/v3/projects/%s" % project["id"])
        path = "%s/groups/%s/roles/%s" % (where, group["id"], rid)
        status, _ = iam.call("HEAD", "iam", path, ok=(204, 404))
        if status == 404:
            iam.call("PUT", "iam", path)
            changed = True
            done.append("%s on %s: granted" % (name, "the account" if service in GLOBAL_SERVICES else region))
    changed |= _notify_policy(iam, project["id"], group["id"], region, done)
    name = lab_user_name(alias)
    _, data = iam.call("GET", "iam", "/v3/users", query={"name": name, "domain_id": domain_id})
    user = _one(data.get("users") or [], name)
    if user:
        done.append("user %s: present" % name)
    else:
        _, data = iam.call("POST", "iam", "/v3/users", {"user": {
            "name": name, "domain_id": domain_id, "enabled": True, "description": "Workbench lab key, no IAM"}})
        user, changed = data["user"], True
        iam.call("PUT", "iam", "/v3.0/OS-USER/users/%s" % user["id"], {"user": {"access_mode": "programmatic"}})
        done.append("user %s: created, programmatic access" % name)
    member = "/v3/groups/%s/users/%s" % (group["id"], user["id"])
    status, _ = iam.call("HEAD", "iam", member, ok=(204, 404))
    if status == 404:
        iam.call("PUT", "iam", member)
        changed = True
        done.append("user %s: put into %s" % (name, LAB_GROUP))
    has = [store.has(prefix + "/ak"), store.has(prefix + "/sk")]
    if all(has):
        _, data = iam.call("GET", "iam", "/v3.0/OS-CREDENTIAL/credentials", query={"user_id": user["id"]})
        owned = {c.get("access") for c in data.get("credentials") or [] if isinstance(c, dict)}
        if store.show(prefix + "/ak") in owned:
            done.append("lab key: present, of %s" % name)
            return changed
        _, data = iam.call("POST", "iam", "/v3.0/OS-CREDENTIAL/credentials",
                           {"credential": {"user_id": user["id"], "description": "awb lab key"}})
        cred = data.get("credential") or {}
        if not cred.get("access") or not cred.get("secret"):
            raise TenantError("IAM gave no key for the lab user")
        store.insert(prefix + "/ak", cred["access"], replace=True)
        store.insert(prefix + "/sk", cred["secret"], replace=True)
        done.append("lab key: replaced by the key of %s, written to %s; the key there before stays in IAM until "
                    "you delete it in the console" % (name, prefix))
        return True
    return _key(iam, store, user["id"], prefix, "lab key", done) or changed


def notify_policy_body() -> dict:
    """The custom policy NOTIFY_POLICY: project level, one Allow of NOTIFY_ACTIONS and nothing else."""
    return {"display_name": NOTIFY_POLICY, "type": "XA",
            "description": "Workbench lab key: publish to the owner's mail topic and read the CTS alert",
            "policy": {"Version": "1.1", "Statement": [{"Effect": "Allow", "Action": list(NOTIFY_ACTIONS)}]}}


def _notify_policy(iam: "Iam", project_id: str, group_id: str, region: str, done: list[str]) -> bool:
    """The custom policy NOTIFY_POLICY made or brought back to NOTIFY_ACTIONS and granted to the lab group on the
    region's project. True when anything changed."""
    changed, found, page = False, None, 1
    while found is None:
        _, data = iam.call("GET", "iam", "/v3.0/OS-ROLE/roles", query={"page": page, "per_page": 300})
        roles = [r for r in data.get("roles") or [] if isinstance(r, dict)]
        found = next((r for r in roles if r.get("display_name") == NOTIFY_POLICY), None)
        if len(roles) < 300:
            break
        page += 1
    body = notify_policy_body()
    if found is None:
        _, data = iam.call("POST", "iam", "/v3.0/OS-ROLE/roles", {"role": body})
        found, changed = data.get("role") or {}, True
        if not found.get("id"):
            raise TenantError("IAM gave no id for the policy %s" % NOTIFY_POLICY)
        done.append("policy %s: created" % NOTIFY_POLICY)
    elif (found.get("policy") or {}).get("Statement") != body["policy"]["Statement"] or found.get("type") != "XA":
        iam.call("PATCH", "iam", "/v3.0/OS-ROLE/roles/%s" % found["id"], {"role": body})
        changed = True
        done.append("policy %s: set back to %s" % (NOTIFY_POLICY, ", ".join(NOTIFY_ACTIONS)))
    else:
        done.append("policy %s: present" % NOTIFY_POLICY)
    path = "/v3/projects/%s/groups/%s/roles/%s" % (project_id, group_id, found["id"])
    status, _ = iam.call("HEAD", "iam", path, ok=(204, 404))
    if status == 404:
        iam.call("PUT", "iam", path)
        changed = True
        done.append("%s on %s: granted" % (NOTIFY_POLICY, region))
    return changed


def _one(items: list, name: str) -> dict | None:
    hits = [i for i in items if isinstance(i, dict) and i.get("name") == name]
    return hits[0] if hits else None


def _token_domain(iam: Iam, tok: dict, domain: str) -> tuple[str, str]:
    """The id and the name of the domain of the admin token (B-050): the token's domain, else the one domain of
    GET /v3/auth/domains. The name falls back to the domain of the login."""
    d = tok.get("domain") or {}
    domain_id, name = str(d.get("id") or ""), str(d.get("name") or "")
    if not domain_id:
        _, data = iam.call("GET", "iam", "/v3/auth/domains")
        found = [x for x in data.get("domains") or [] if isinstance(x, dict)]
        if len(found) == 1:
            domain_id, name = str(found[0].get("id") or ""), str(found[0].get("name") or name)
    if not _DOMAIN_ID_RE.match(domain_id):
        raise TenantError("the admin token names no domain: give --domain-id")
    return domain_id, name or domain


def _key_owner(iam: Iam, store: Store, prefix: str, reader: dict | None, admin_id: str) -> str | None:
    """The user to adopt (B-050): the owner of the key under prefix/ak when the read user setup would make does not
    own it, found with the admin token. None when the store holds no key or the read user owns it. The key goes into
    the path of one GET and is never shown."""
    has = [store.has(prefix + "/ak"), store.has(prefix + "/sk")]
    if has[0] != has[1]:
        raise TenantError("%s holds one half of a key: fix it by hand" % prefix)
    if not all(has):
        return None
    access = store.show(prefix + "/ak")
    if reader:
        _, data = iam.call("GET", "iam", "/v3.0/OS-CREDENTIAL/credentials", query={"user_id": reader["id"]})
        if access in {c.get("access") for c in data.get("credentials") or [] if isinstance(c, dict)}:
            return None
    import urllib.parse

    status, data = iam.call("GET", "iam", "/v3.0/OS-CREDENTIAL/credentials/%s" % urllib.parse.quote(access, safe=""),
                            ok=(200, 404),
                            shown="/v3.0/OS-CREDENTIAL/credentials/{the key of %s/ak}" % prefix)
    owner = str((data.get("credential") or {}).get("user_id") or "") if status == 200 else ""
    if not owner:
        raise TenantError("%s/ak holds a key that IAM does not know: fix it by hand" % prefix)
    if owner == admin_id:
        raise TenantError("%s/ak holds a key of the admin user, not a read key: fix it by hand" % prefix)
    return owner


def _key(iam: Iam, store: Store, user_id: str, prefix: str, what: str, done: list[str]) -> bool:
    """The key of a user under prefix/ak and prefix/sk: created when the store has neither, checked against the
    user's keys when it has both. True when a key was created."""
    has = [store.has(prefix + "/ak"), store.has(prefix + "/sk")]
    if has[0] != has[1]:
        raise TenantError("%s holds one half of a key: fix it by hand" % prefix)
    if all(has):
        _, data = iam.call("GET", "iam", "/v3.0/OS-CREDENTIAL/credentials", query={"user_id": user_id})
        owned = {c.get("access") for c in data.get("credentials") or [] if isinstance(c, dict)}
        if store.show(prefix + "/ak") not in owned:
            raise TenantError("%s/ak holds a key that the %s does not own" % (prefix, what))
        done.append("%s: present" % what)
        return False
    _, data = iam.call("POST", "iam", "/v3.0/OS-CREDENTIAL/credentials",
                       {"credential": {"user_id": user_id, "description": "awb %s" % what}})
    cred = data.get("credential") or {}
    if not cred.get("access") or not cred.get("secret"):
        raise TenantError("IAM gave no key for the %s" % what)
    store.insert(prefix + "/ak", cred["access"])
    store.insert(prefix + "/sk", cred["secret"])
    done.append("%s: created, written to %s" % (what, prefix))
    return True


def setup(p: config.Paths, alias: str, domain_id: str | None, *, region: str = "eu-de", lab_key: bool = False,
          lab_user: bool = False, alerts: bool = False, topic: str | None = None, store: Store | None = None, iam: Iam | None = None,
          loaded: Callable[[], dict] | None = None, unlock: Callable[[], dict] | None = None,
          make_lister: Callable[[Tenant, str], Lister] | None = None,
          estimate: Callable[[], list[str]] | None = None) -> tuple[list[str], bool]:
    """Set a test tenant up from the admin login in the password store: the read group, the read user and its key
    (or the user of a read key the store holds already, adopted into the group), with lab_key a key of the admin
    user, with alerts the CTS alert of a new access key, the register, the key service and a snapshot, `estimate`
    (the cost estimate) after it. Without domain_id the domain is the one of the admin token. Returns the lines to
    print, never a value, and whether anything changed."""
    if not _ALIAS_RE.match(alias or ""):
        raise TenantError("an alias reads like test-1: small letters, digits and dashes")
    if domain_id is not None and not _DOMAIN_ID_RE.match(domain_id):
        raise TenantError("--domain-id is the 32 hex characters of the account's domain")
    if lab_key and lab_user:
        raise TenantError("--lab-key and --lab-user are two ways to the lab key: choose one")
    from awb.tcp.cloud import CloudError, check_region

    try:
        check_region(region)
    except CloudError as err:
        raise TenantError(str(err)) from None
    store = store or Store()
    iam = iam or Iam(region)
    admin = "%s/%s" % (ADMIN_PREFIX, alias)
    for part in ("domain", "user", "password"):
        if not store.has("%s/%s" % (admin, part)):
            raise TenantError("%s/%s is missing: pass insert it first" % (admin, part))
    domain, user = store.show(admin + "/domain"), store.show(admin + "/user")
    password = store.show(admin + "/password")
    done: list[str] = []
    given = domain_id is not None
    try:
        tok = iam.login(domain, user, password, domain_id)
        if not given:
            domain_id, domain_name = _token_domain(iam, tok, domain)
            done.append("domain %s (id %s...): from the admin token" % (_printable(domain_name), domain_id[:6]))
        project_tok = iam.login(domain, user, password, domain_id, project=region) if alerts else None
    finally:
        del password
    token_domain = (tok.get("domain") or {}).get("id")
    if (given or token_domain) and token_domain != domain_id:
        raise TenantError("the admin login of %s belongs to another domain" % alias)
    admin_id = (tok.get("user") or {}).get("id") or ""
    changed = False

    _, data = iam.call("GET", "iam", "/v3/roles", query={"name": READ_ROLE})
    role = _one(data.get("roles") or [], READ_ROLE)
    if not role:
        raise TenantError("IAM knows no role %s (Tenant Guest)" % READ_ROLE)
    entry = "%s/%s" % (TENANT_PREFIX, alias)
    name = read_user_name(alias)
    _, data = iam.call("GET", "iam", "/v3/users", query={"name": name, "domain_id": domain_id})
    reader = _one(data.get("users") or [], name)
    # B-050: a read key of a user setup did not make (a tenant connected before T10) adopts that user into the
    # group: no new user, no second key, nothing deleted. Asked before any write, so a key it refuses changes nothing.
    owner = _key_owner(iam, store, entry, reader, admin_id)
    _, data = iam.call("GET", "iam", "/v3/groups", query={"name": READ_GROUP, "domain_id": domain_id})
    group = _one(data.get("groups") or [], READ_GROUP)
    if group:
        done.append("group %s: present" % READ_GROUP)
    else:
        _, data = iam.call("POST", "iam", "/v3/groups", {"group": {
            "name": READ_GROUP, "domain_id": domain_id, "description": "Workbench read keys, Tenant Guest"}})
        group, changed = data["group"], True
        done.append("group %s: created" % READ_GROUP)
    grant = "/v3/OS-INHERIT/domains/%s/groups/%s/roles/%s/inherited_to_projects" % (domain_id, group["id"],
                                                                                    role["id"])
    status, _ = iam.call("HEAD", "iam", grant, ok=(204, 404))
    if status == 404:
        iam.call("PUT", "iam", grant)
        changed = True
        done.append("Tenant Guest on all projects: granted")
    else:
        done.append("Tenant Guest on all projects: present")

    adopted = False
    if owner:
        reader, name = {"id": owner}, "the user of the read key"
    elif reader:
        done.append("user %s: present" % name)
    else:
        _, data = iam.call("POST", "iam", "/v3/users", {"user": {
            "name": name, "domain_id": domain_id, "enabled": True, "description": "Workbench read key"}})
        reader, changed = data["user"], True
        iam.call("PUT", "iam", "/v3.0/OS-USER/users/%s" % reader["id"], {"user": {"access_mode": "programmatic"}})
        done.append("user %s: created, programmatic access" % name)
    member = "/v3/groups/%s/users/%s" % (group["id"], reader["id"])
    status, _ = iam.call("HEAD", "iam", member, ok=(204, 404))
    if status == 404:
        iam.call("PUT", "iam", member)
        changed, adopted = True, bool(owner)
        done.append("read key: its user adopted into %s" % READ_GROUP if owner
                    else "user %s: put into %s" % (name, READ_GROUP))
    elif owner:
        done.append("read key: its user is in %s" % READ_GROUP)
    changed |= _key(iam, store, reader["id"], entry, "read key", done)
    if lab_key:
        if not admin_id:
            raise TenantError("the admin token names no user")
        changed |= _key(iam, store, admin_id, entry + "/lab", "lab key", done)
    if lab_user:
        changed |= _lab_user(iam, store, domain_id, region, alias, entry + "/lab", done)

    if alerts:
        changed |= _alert(iam, project_tok, region, topic, done)

    if not any(t.alias == alias for t in load(p)):
        add(p, alias, PASS_REF + entry, [region])
        changed = True
        done.append("tenant %s: added to the register" % alias)
    roles = {"read", "lab"} if store.has(entry + "/lab/ak") else {"read"}
    have = (loaded() if loaded else {}).get(alias) or {}
    if changed or not roles <= set(have.get("roles") or []):
        if unlock is None:
            raise TenantError("the key service needs the new keys: awb keys unlock")
        unlock()
        done.append("key service: unlocked, %s carries %s" % (alias, ", ".join(sorted(roles))))
    else:
        done.append("key service: %s carries %s" % (alias, ", ".join(sorted(roles))))

    first = not snapshots(p, alias)
    if first or adopted:
        # An adopted user reads what its key could not before: a snapshot now, so the cost estimate sees the tenant.
        snap, _ = snapshot(p, get(p, alias), make_lister)
        changed = True
        done.append("%s: %d resources" % ("first snapshot" if first else "snapshot", len(snap["items"])))
        if estimate:
            done.extend(estimate())
    _, data = iam.call("GET", "iam", "/v3/users", query={"domain_id": domain_id})
    users = len(data.get("users") or [])
    _, data = iam.call("GET", "iam", "/v3.0/OS-CREDENTIAL/credentials", query={"user_id": reader["id"]})
    keys = len(data.get("credentials") or [])
    snap = latest(p, alias)
    done.append("%s: %d users, %d key(s) of %s, %d resources in the snapshot of %s"
                % (alias, users, keys, name, len(snap["items"]) if snap else 0, snap["date"] if snap else "-"))
    if not changed:
        done.append("nothing to do: %s was set up already" % alias)
    return done, changed


def _alert(iam: Iam, tok: dict | None, region: str, topic: str | None, done: list[str]) -> bool:
    project_id = ((tok or {}).get("project") or {}).get("id") or ""
    if not project_id:
        raise TenantError("the project token of %s names no project" % region)
    path = "/v3/%s/notifications" % project_id
    _, data = iam.call("GET", "cts", path + "/smn", query={"notification_name": ALERT_NAME}, token=tok["_id"])
    if _one([dict(n, name=n.get("notification_name")) for n in data.get("notifications") or []
             if isinstance(n, dict)], ALERT_NAME):
        done.append("CTS alert %s: present" % ALERT_NAME)
        return False
    if not topic:
        from awb.tcp import xchg

        try:
            topic = xchg.read_settings().get("notify_topic") or ""
        except xchg.XchgError as err:
            raise TenantError(str(err)) from None
    m = _URN_RE.match(topic or "")
    if not m:
        raise TenantError("--alerts needs an SMN topic: notify_topic in keys.conf or --topic URN")
    if m.group(2) != project_id:
        raise TenantError("the SMN topic belongs to another project: create a topic on this tenant and give "
                          "--topic URN")
    iam.call("POST", "cts", path, {"notification_name": ALERT_NAME, "operation_type": "customized",
                                   "operations": ALERT_OPERATIONS, "topic_id": topic}, token=tok["_id"])
    done.append("CTS alert %s: created" % ALERT_NAME)
    return True


# --------------------------------------------------------------------------- questions


def events(p: config.Paths, alias: str) -> list[dict]:
    try:
        lines = (folder(p, alias) / EVENTS).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def latest(p: config.Paths, alias: str, on: str | None = None) -> dict | None:
    snaps = [s for s in snapshots(p, alias) if on is None or s.stem <= on]
    return read_snapshot(snaps[-1]) if snaps else None


def age_days(created: str, today: datetime.date) -> str:
    try:
        return str((today - datetime.date.fromisoformat(created[:10])).days)
    except ValueError:
        return "?"


def flags(item: dict, today: datetime.date) -> str:
    out = []
    if item.get("project") in (None, "", "-"):
        out.append("no project")
    exp = item.get("expiry", "")
    if exp and _DATE_RE.match(exp) and exp < today.isoformat():
        out.append("expired")
    if item.get("state") in _sweep.IDLE_STATES.get(item.get("kind", ""), ()):
        out.append("idle")
    return ", ".join(out)


def _row(cols: list[str], widths: list[int]) -> str:
    return "  ".join(c.ljust(w) for c, w in zip(cols, widths)).rstrip()


def table(rows: list[list[str]], head: list[str]) -> list[str]:
    widths = [max(len(str(r[i])) for r in [head] + rows) for i in range(len(head))]
    return [_row(head, widths)] + [_row([str(c) for c in r], widths) for r in rows]


def now_lines(p: config.Paths, alias: str, today: datetime.date) -> list[str]:
    snap = latest(p, alias)
    if snap is None:
        return ["%s: no snapshot yet (awb tenant snapshot %s)" % (alias, alias)]
    rows = [[i["handle"], i["kind"], i["region"], i.get("size", ""), i.get("project") or "-", i["created"][:10],
             age_days(i["created"], today), i.get("expiry") or "-", i.get("state", ""), flags(i, today)]
            for i in snap["items"]]
    out = ["%s: %d resources in the snapshot of %s" % (alias, len(rows), snap["date"])]
    for region, kinds in sorted(snap.get("unknown", {}).items()):
        out.append("  not readable in %s: %s (counted as unknown, not as none)" % (region, ", ".join(kinds)))
    if snap.get("foreign_tags"):
        out.append("  %d tag value(s) not in the Workbench form, kept as -" % snap["foreign_tags"])
    if rows:
        out += table(rows, ["handle", "kind", "region", "size", "project", "created", "days", "expiry", "state",
                            "flags"])
    return out


def history_lines(p: config.Paths, alias: str, project: str | None = None, since: str | None = None) -> list[str]:
    evs = [e for e in events(p, alias) if (not project or e.get("project") == project)
           and (not since or e.get("date", "") >= since)]
    if not evs:
        return ["%s: no event%s" % (alias, " for %s" % project if project else "")]
    rows = []
    for e in evs:
        what = e["event"]
        if what == "changed":
            what += " " + ", ".join("%s %s -> %s" % (f, (e.get("was") or {}).get(f) or "-", e.get(f) or "-")
                                    for f in e.get("fields", []))
        rows.append([e["date"], e["handle"], e["kind"], e.get("project") or "-", e.get("created", "")[:10], what])
    return table(rows, ["date", "handle", "kind", "project", "created", "event"])


def project_lines(p: config.Paths, code: str, today: datetime.date) -> list[str]:
    out = []
    for t in load(p):
        snap = latest(p, t.alias)
        running = [i for i in (snap or {}).get("items", []) if i.get("project") == code]
        past = [e for e in events(p, t.alias) if e.get("project") == code]
        if not running and not past:
            continue
        out.append("%s: %d running now, %d events" % (t.alias, len(running), len(past)))
        out += ["  " + line for line in history_lines(p, t.alias, project=code)]
    return out or ["%s: nothing on any tenant" % code]


def list_lines(p: config.Paths, today: datetime.date) -> list[str]:
    rows = []
    for t in load(p):
        snap = latest(p, t.alias)
        items = (snap or {}).get("items", [])
        kinds = {}
        for i in items:
            kinds[i["kind"]] = kinds.get(i["kind"], 0) + 1
        rows.append([t.alias, ",".join(t.regions), (snap or {}).get("date", "never"), str(len(items)),
                     " ".join("%s %d" % kv for kv in sorted(kinds.items())) or "-",
                     str(sum(1 for i in items if i.get("project") in (None, "", "-")))])
    if not rows:
        return ["no tenant yet (awb tenant add ALIAS --keys file:PATH)"]
    return table(rows, ["tenant", "regions", "snapshot", "resources", "by kind", "no project"])


# --------------------------------------------------------------------------- command line


def password(alias: str) -> None:
    """Store a changed lab admin password, load this alias and optionally test one login."""
    import getpass
    import warnings

    from awb import vault
    from awb.tcp import keys, labadmin, xchg

    if config.is_work_user() or vault.in_assistant_session():
        raise TenantError("tenant passwords are changed in the owner's own terminal")
    if not _ALIAS_RE.fullmatch(alias) or alias not in labadmin.of_settings(xchg.read_settings()):
        raise TenantError("the alias needs lab_admin in keys.conf: awb keys unlock")
    store = Store()
    entry = "%s/%s" % (ADMIN_PREFIX, alias)
    if not all(store.has("%s/%s" % (entry, part)) for part in ("domain", "user")):
        raise TenantError("the admin login needs its domain and user in the store")
    try:
        status = keys.request(keys.admin_socket(), {"op": "status"}, timeout=10)
        if not status.get("ok") or "load_alias" not in status.get("ops", []):
            raise TenantError("the key service needs alias loading: awb keys reload")
        if not status.get("tenants", {}).get(alias, {}).get("admin"):
            raise TenantError("the admin login is not loaded: awb keys unlock")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            value = getpass.getpass("%s new password: " % alias)
        if not value or value != value.strip() or any(c in value for c in "\r\n\x00"):
            raise TenantError("the password must be one nonempty line without surrounding whitespace")
        store.insert(entry + "/password", value, replace=True)
        value = None
        try:
            keys.unlock(alias=alias)
        except keys.KeysError:
            raise TenantError("%s password stored but not loaded: awb keys unlock" % alias) from None
        print("%s admin/password: stored and loaded" % alias)
        if input("test with one login now? [y/N] ").strip().lower() in ("y", "yes"):
            answer = keys.request(keys.admin_socket(), {"op": "test_login", "tenant": alias}, timeout=40)
            if not answer.get("ok"):
                raise TenantError("%s login failed: %s" % (alias, answer.get("error", "refused")))
            print("%s login: passed" % alias)
    except (EOFError, KeyboardInterrupt):
        raise TenantError("password command cancelled; awb keys status") from None
    except getpass.GetPassWarning:
        raise TenantError("a terminal with hidden password input is required") from None
    except keys.KeysError:
        raise TenantError("the key service is unavailable: awb keys status") from None


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb tenant", description="Resources on the test tenants, tracked over time.")
    sub = ap.add_subparsers(dest="command")
    pw = sub.add_parser("password", help="store and load a changed admin password; optional one login (owner side)")
    pw.add_argument("alias", metavar="ALIAS")
    a = sub.add_parser("add", help="a tenant and its read-only key (owner side)")
    a.add_argument("alias")
    a.add_argument("--keys", required=True)
    a.add_argument("--region", action="append", default=[])
    su = sub.add_parser("setup", help="a new tenant from its admin login in pass, in one command (owner side)")
    su.add_argument("alias")
    su.add_argument("--domain-id", help="the 32 hex characters of the account's domain (default: the domain of the "
                                        "admin token)")
    su.add_argument("--region", default="eu-de")
    su.add_argument("--lab-key", action="store_true", help="also a key of the admin user, the lab role")
    su.add_argument("--lab-user", action="store_true",
                    help="the lab role as its own user awb-lab-N: the Terraform services in the region's project, no "
                         "IAM but the custom policy awb-lab-notify of the owner's mail; replaces a lab key of the admin")
    su.add_argument("--alerts", action="store_true", help="the CTS alert of a new access key")
    su.add_argument("--topic", help="the SMN topic urn of the alert (default: notify_topic of keys.conf)")
    ro = sub.add_parser("add-readonly", help="a read-only tenant of a customer or partner: GET and HEAD only, with a "
                                             "read key or a console login from pass (owner side)")
    ro.add_argument("alias")
    ro.add_argument("--domain-id", required=True)
    how = ro.add_mutually_exclusive_group()
    how.add_argument("--login", action="store_true", help="awb/tenant/ALIAS/login/domain, user and password")
    how.add_argument("--key", action="store_true", help="awb/tenant/ALIAS/ak and sk, a read key")
    ro.add_argument("--region", action="append", default=[],
                    help="a region it is read in, once per region (default: eu-de and eu-nl)")
    rg = sub.add_parser("regions", help="change the regions of a read-only tenant; the login stays (owner side)")
    rg.add_argument("alias")
    rg.add_argument("--region", action="append", default=[], required=True,
                    help="a region it is read in, once per region (the list replaces the one before)")
    pj = sub.add_parser("projects", help="the projects of a read-only tenant a session can read, GET only")
    pj.add_argument("alias")
    pj.add_argument("--project", default=None, help="the project code (default: the project of the working folder)")
    rm = sub.add_parser("remove", help="forget a read-only tenant and its grants; the pass entries stay (owner side)")
    rm.add_argument("alias")
    gr = sub.add_parser("grant", help="let the sessions of one project read a read-only tenant (owner side); "
                                      "your own terminal")
    gr.add_argument("alias")
    gr.add_argument("code")
    rv = sub.add_parser("revoke", help="take a project's grant of a read-only tenant away (owner side)")
    rv.add_argument("alias")
    rv.add_argument("code")
    bg = sub.add_parser("bucket-grant", help="give one existing bucket of a tenant to one project alone, with the "
                                             "owner's word (owner side); your own terminal")
    bg.add_argument("tenant", help="tcp-NNNNN (the old name test-NNNNN is taken)")
    bg.add_argument("bucket")
    bg.add_argument("code")
    bg.add_argument("--owner-word", required=True, metavar="TEXT", help="his words, kept with the grant")
    bg.add_argument("--day", default=None, help="the day of his word, YYYY-MM-DD (default: today)")
    br = sub.add_parser("bucket-revoke", help="take the grant of a bucket back (owner side)")
    br.add_argument("tenant")
    br.add_argument("bucket")
    sub.add_parser("bucket-grants", help="every bucket grant with the owner's word (owner side)")
    kt = sub.add_parser("kit", help="the kit bucket of a customer tenant: awb lab obs put|get --kit reaches its kit/ "
                                    "and reports/ without a lab run and nothing deletes them (owner side, your own "
                                    "terminal); without ALIAS every kit bucket")
    kt.add_argument("alias", nargs="?", default=None)
    kt.add_argument("bucket", nargs="?", default=None, help="the bucket name or its token <bucket:CUST-XXXX:NAME>")
    kt.add_argument("--remove", action="store_true", help="the tenant has no kit bucket any more")
    sq = sub.add_parser("sqlserver", help="the IAM user awb-sqlserver, its key (role sqlserver of the key service) "
                                          "and the bucket awb-sqlserver-lab of the SQL Server tests on a lab tenant; "
                                          "a dry run without --yes (owner side)")
    sq.add_argument("alias")
    sq.add_argument("--region", default="eu-de")
    sq.add_argument("--yes", action="store_true", help="make what is missing; without it nothing changes")
    md = sub.add_parser("mode", help="switch a customer tenant to write after the customer's written OK, or back to "
                                     "readonly at once (owner side, his own terminal); a helper server with a key in "
                                     "its user data needs the narrow helper key of the tenant: pass insert "
                                     "awb/tenant/ALIAS/helper/ak and helper/sk, then awb keys unlock "
                                     "(docs/tenants.md)")
    md.add_argument("alias")
    md.add_argument("mode", choices=("write", "readonly"))
    md.add_argument("--note", default=None,
                    help="a short note on the customer's OK, kept with the day (letters, digits, blanks, . _ / ( ) # "
                         "+ -)")
    s = sub.add_parser("snapshot", help="list the tenants now, GET only (owner side)")
    s.add_argument("alias", nargs="*")
    sub.add_parser("list", help="every tenant and what runs there now")
    n = sub.add_parser("now", help="what runs on a tenant now")
    n.add_argument("alias")
    h = sub.add_parser("history", help="what appeared, changed and went")
    h.add_argument("alias")
    h.add_argument("--project")
    h.add_argument("--since")
    t_ = sub.add_parser("at", help="what ran on a tenant on a day")
    t_.add_argument("alias")
    t_.add_argument("date")
    pr = sub.add_parser("project", help="what a project runs and ran on every tenant")
    pr.add_argument("code")
    tg = sub.add_parser("tags", help="the resources per awb-project tag, the creates without it and the quotas now")
    tg.add_argument("alias", nargs="?")
    bi = sub.add_parser("billed", help="pull Financial Dashboard billed costs into the shared cache (owner side)")
    bi.add_argument("alias", nargs="?")
    bi.add_argument("--month", help="YYYY-MM; default current month and previous month on days 1 to 3")
    bi.add_argument("--hourly", action="store_true", help="pull hourly rows for today and yesterday")
    bi.add_argument("--date", help="YYYY-MM-DD with --hourly; Europe/Berlin")
    co = sub.add_parser("cost", help="the monthly estimate of every tenant from its latest snapshot and the live "
                                     "price API (owner side)")
    co.add_argument("--json", action="store_true", help="print the estimate as JSON, as kept for the console")
    cosub = co.add_subparsers(dest="cost_command")
    cn = cosub.add_parser("note", help="an owner note on one item; it is never in a waste group (owner side)")
    cn.add_argument("handle", help="ALIAS/HANDLE; HANDLE alone when the latest snapshot of one tenant alone has it")
    cn.add_argument("text", help="up to 200 letters, digits, blanks and . , : ; _ / ( ) # + ' -; codes, no names")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    if args.command is None:
        ap.print_usage(sys.stderr)
        return 2
    p = config.paths()
    today = datetime.date.today()
    try:
        if args.command == "password":
            password(args.alias)
        elif args.command == "add":
            if config.is_work_user():
                raise TenantError("tenants are added on the owner side")
            t = add(p, args.alias, args.keys, args.region)
            print("tenant %s added (%s); take the first snapshot: awb tenant snapshot %s"
                  % (t.alias, ",".join(t.regions), t.alias))
        elif args.command == "setup":
            if config.is_work_user():
                raise TenantError("tenants are set up on the owner side")
            from awb.tcp import keys as _keys

            def loaded() -> dict:
                try:
                    answer = _keys.request(_keys.call_socket(), {"op": "tenants"}, timeout=10)
                except _keys.KeysError:
                    return {}
                return answer.get("tenants") or {} if answer.get("ok") else {}

            def unlock() -> dict:
                try:
                    return _keys.unlock()
                except _keys.KeysError as err:
                    raise TenantError("awb keys unlock: %s" % err) from None

            lines, _ = setup(p, args.alias, args.domain_id, region=args.region, lab_key=args.lab_key,
                             lab_user=args.lab_user, alerts=args.alerts, topic=args.topic, loaded=loaded,
                             unlock=unlock, estimate=lambda: _cost_module().after_snapshot(p))
            print("\n".join(lines))
        elif args.command in ("add-readonly", "remove", "grant", "revoke", "regions"):
            return _readonly_command(p, args)
        elif args.command in ("bucket-grant", "bucket-revoke", "bucket-grants"):
            return _bucket_command(p, args)
        elif args.command == "kit":
            return _kit_command(p, args)
        elif args.command == "sqlserver":
            from awb.tcp import keys as _keys
            from awb.tcp import sqlserverkey

            def unlock() -> dict:
                try:
                    return _keys.unlock()
                except _keys.KeysError as err:
                    raise TenantError("awb keys unlock: %s" % err) from None

            alias = get(p, args.alias).alias
            lines, _ = sqlserverkey.run(alias, yes=args.yes, region=args.region, unlock=unlock)
            print("\n".join(lines))
        elif args.command == "mode":
            return _mode_command(args)
        elif args.command == "projects":
            return _readonly_projects(args)
        elif args.command == "snapshot":
            if config.is_work_user():
                raise TenantError("snapshots are taken on the owner side, with the tenant's read-only key")
            chosen = [get(p, a) for a in args.alias] if args.alias else load(p)
            if not chosen:
                raise TenantError("no tenant yet (awb tenant add ALIAS --keys file:PATH)")
            for t in chosen:
                snap, evs = snapshot(p, t)
                counts = {}
                for e in evs:
                    counts[e["event"]] = counts.get(e["event"], 0) + 1
                unknown = sum(len(v) for v in snap["unknown"].values())
                print("%s: %d resources, events %s%s" % (t.alias, len(snap["items"]),
                      " ".join("%s %d" % kv for kv in sorted(counts.items())) or "none",
                      "; %d listing(s) not readable" % unknown if unknown else ""))
            print("\n".join(_cost_module().after_snapshot(p)))
        elif args.command == "billed":
            return _billed_module().owner_command(p, args)
        elif args.command == "cost":
            if config.is_work_user():
                raise TenantError("the cost estimate is made on the owner side")
            return _cost_module().command(p, args)
        elif args.command == "tags":
            from awb.tcp import tenanttags

            print("\n".join(tenanttags.command(p, args.alias, today)))
        elif args.command == "list":
            print("\n".join(list_lines(p, today) + customer_lines(p)))
        elif args.command == "now":
            args.alias = get(p, args.alias).alias
            print("\n".join(now_lines(p, args.alias, today)))
        elif args.command == "history":
            args.alias = get(p, args.alias).alias
            if args.since and not _DATE_RE.match(args.since):
                raise TenantError("--since reads YYYY-MM-DD")
            if args.project and not _CODE_RE.fullmatch(args.project):
                raise TenantError("a project code reads like tcp-q7m4")
            print("\n".join(history_lines(p, args.alias, args.project, args.since)))
        elif args.command == "at":
            args.alias = get(p, args.alias).alias
            if not _DATE_RE.match(args.date):
                raise TenantError("the date reads YYYY-MM-DD")
            snap = latest(p, args.alias, on=args.date)
            if snap is None:
                print("%s: no snapshot on or before %s" % (args.alias, args.date))
            else:
                rows = [[i["handle"], i["kind"], i["region"], i.get("size", ""), i.get("project") or "-",
                         i["created"][:10], i.get("state", "")] for i in snap["items"]]
                print("%s on %s (snapshot of %s): %d resources" % (args.alias, args.date, snap["date"], len(rows)))
                if rows:
                    print("\n".join(table(rows, ["handle", "kind", "region", "size", "project", "created", "state"])))
        elif args.command == "project":
            if not _CODE_RE.fullmatch(args.code):
                raise TenantError("a project code reads like tcp-q7m4")
            print("\n".join(project_lines(p, args.code, today)))
    except (TenantError, _sweep.SweepError) as err:
        print("awb tenant: %s" % err, file=sys.stderr)
        return 1
    except OSError as err:
        print("awb tenant: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return 1
    except (ValueError, KeyError, TypeError) as err:
        # a broken file in the tenant folder: the kind of the error, never the text it read
        print("awb tenant: %s (a broken tenant file)" % type(err).__name__, file=sys.stderr)
        return 1
    return 0


def _billed_module():
    """awb/tcp/billed.py, loaded by name: it is command only, no unit imports it."""
    import importlib

    return importlib.import_module("awb.tcp.billed")


def _cost_module():
    """awb/tcp/tenantcost.py, loaded by name: it is command only and the console's inventory, which imports this
    module, never reaches it (deploy.DYNAMIC)."""
    import importlib

    return importlib.import_module("awb.tcp.tenantcost")


def _readonly_command(p: config.Paths, args) -> int:
    """The owner's commands of a read-only tenant (RT); the key service is unlocked again after a change."""
    from awb.tcp import keys as _keys, readonly

    def reload_keys(lines: list[str]) -> None:
        try:
            summary = _keys.unlock()
        except _keys.KeysError as err:
            lines.append("key service: not unlocked (%s): run awb keys unlock" % err)
            return
        t = summary.get(args.alias)
        lines.append("key service: unlocked, %s %s" % (args.alias, "carries %s (read-only)" % t.get("auth")
                                                         if t and t.get("kind") == "readonly" else "is not read-only"))

    try:
        if config.is_work_user():
            raise readonly.ReadonlyError("read-only tenants are the owner's: he runs this in his own terminal")
        if args.command == "add-readonly":
            auth = "login" if args.login else "key" if args.key else None
            asked = readonly.ask_login(args.alias, Store()) if args.login else []
            if asked:
                print("written to pass under awb/tenant/%s/login/: %s" % (args.alias, ", ".join(asked)))
            regions = args.region or list(readonly.DEFAULT_REGIONS)
            lines = readonly.add(args.alias, args.domain_id, auth, regions,
                                 registered={t.alias for t in load(p)})
            reload_keys(lines)
            if asked:
                passed, line = readonly.check_login(args.alias, regions[0])
                lines.append(line)
                if not passed:
                    lines.append("no grant yet. To enter the login again: pass rm -r awb/tenant/%s/login, then run "
                                 "this command again" % args.alias)
                lines.append(readonly.CUSTOMER_TEXT)
                if not passed:
                    print("\n".join(lines))
                    return 1
            lines.append("next: awb tenant grant %s tcp-xxxx for the project that reads it" % args.alias)
        elif args.command == "remove":
            lines = readonly.remove(p, args.alias)
            reload_keys(lines)
        elif args.command == "regions":
            lines = readonly.set_regions(args.alias, args.region)
            if "changed" in lines[0]:
                reload_keys(lines)
        elif args.command == "grant":
            from awb.tcp import xchg

            if args.alias not in readonly.of_settings(xchg.read_settings()):
                raise readonly.ReadonlyError("%s is not a read-only tenant (awb tenant add-readonly)" % args.alias)
            new = readonly.grant(p, args.alias, args.code)
            lines = ["%s reads %s: %s" % (args.code, args.alias, "granted" if new else "granted already")]
        else:
            n = readonly.revoke(p, args.alias, args.code)
            lines = ["%s reads %s: %s" % (args.code, args.alias, "revoked" if n else "was not granted")]
    except (readonly.ReadonlyError, TenantError) as err:
        print("awb tenant: %s" % err, file=sys.stderr)
        return 1
    except Exception as err:      # xchg.XchgError of a broken keys.conf line, an OS error
        print("awb tenant: %s" % (err if type(err).__name__ == "XchgError" else type(err).__name__), file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


def _kit_command(p: config.Paths, args) -> int:
    """`awb tenant kit` (awb/tcp/kitbucket.py), owner side only."""
    from awb import vault
    from awb.tcp import kitbucket

    try:
        if config.is_work_user() or vault.in_assistant_session():
            raise kitbucket.KitError(kitbucket.OWNER_LINE)
        if args.alias is None:
            if args.bucket is not None or args.remove:
                raise kitbucket.KitError("awb tenant kit ALIAS BUCKET, awb tenant kit ALIAS --remove or awb tenant kit")
            lines = kitbucket.list_lines(p)
        elif args.remove:
            if args.bucket is not None:
                raise kitbucket.KitError("--remove takes no bucket")
            gone = kitbucket.remove(p, args.alias)
            lines = ["%s: %s" % (args.alias, "kit bucket removed" if gone else "had no kit bucket")]
        elif args.bucket is None:
            from awb import handles

            kit = kitbucket.kit_of(p, args.alias)
            lines = ["%s: %s" % (args.alias, handles.mask(kit) if kit else "no kit bucket")]
        else:
            new = kitbucket.register(p, args.alias, args.bucket)
            lines = ["%s: kit bucket %s%s; awb lab obs put|get --kit reaches its kit/ and reports/ in write mode"
                     % (args.alias, args.bucket if args.bucket.startswith("<bucket:") else "set",
                        "" if new else " (already)")]
    except kitbucket.KitError as err:
        print("awb tenant: %s" % err, file=sys.stderr)
        return 1
    except OSError as err:
        print("awb tenant: %s" % type(err).__name__, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


def _bucket_command(p: config.Paths, args) -> int:
    """`awb tenant bucket-grant|bucket-revoke|bucket-grants` (awb/tcp/bucketgrant.py), owner side only."""
    from awb.tcp import bucketgrant

    say = lambda line: print(line, file=sys.stderr)   # noqa: E731
    try:
        if config.is_work_user():
            raise bucketgrant.BucketGrantError("a bucket grant is the owner's: he runs it in his own terminal")
        from awb import vault

        if vault.in_assistant_session():
            # U-2 of the review of 2026-11-28: the command writes into the vault and is not in the list of what an
            # assistant session of the owner user may run; a session hands it to him (awb owner last shows the run)
            raise bucketgrant.BucketGrantError("a bucket grant is the owner's: he runs awb tenant %s in his own "
                                               "terminal, not an assistant session" % args.command)
        if args.command == "bucket-grant":
            new = bucketgrant.grant(p, args.tenant, args.bucket, args.code, args.owner_word, args.day, say=say)
            tenant = bucketgrant._tenant(args.tenant, say=lambda _line: None)
            lines = ["%s owns %s on %s: %s" % (args.code, args.bucket, tenant, "granted" if new else "granted already")]
        elif args.command == "bucket-revoke":
            gone = bucketgrant.revoke(p, args.tenant, args.bucket, say=say)
            lines = ["%s: %s" % (args.bucket, "revoked" if gone else "was not granted")]
        else:
            lines = bucketgrant.list_lines(p)
    except bucketgrant.BucketGrantError as err:
        print("awb tenant: %s" % err, file=sys.stderr)
        return 1
    except OSError as err:
        print("awb tenant: %s" % type(err).__name__, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


def customer_lines(p: config.Paths) -> list[str]:
    """The customer tenants of keys.conf with their mode (TW), after a blank line; nothing where keys.conf has none
    or cannot be read (the work user has none)."""
    from awb.tcp import readonly, xchg

    try:
        lines = readonly.list_lines(xchg.read_settings(), readonly.load_grants(p))
    except Exception:         # xchg.XchgError of a broken line, an OS error
        return []
    return [""] + lines if lines else []


def _mode_command(args) -> int:
    """`awb tenant mode ALIAS write|readonly [--note TEXT]` (TW): keys.conf first, then the key service: write through
    `awb keys unlock` (the write credential comes from pass), readonly at once through the admin op tenant_readonly."""
    from awb.tcp import keys as _keys, readonly

    try:
        lines = readonly.set_mode(args.alias, args.mode, args.note)
    except readonly.ReadonlyError as err:
        print("awb tenant: %s" % err, file=sys.stderr)
        return 1
    except Exception as err:      # xchg.XchgError of a broken keys.conf line, an OS error
        print("awb tenant: %s" % (err if type(err).__name__ == "XchgError" else type(err).__name__), file=sys.stderr)
        return 1
    if args.mode == "readonly":
        try:
            answer = _keys.request(_keys.admin_socket(), {"op": "tenant_readonly", "tenant": args.alias}, timeout=30)
        except _keys.KeysError as err:
            lines.append("key service: not reached (%s); it signs nothing while it is down, and keys.conf says "
                         "read-only for its next unlock" % err)
            print("\n".join(lines))
            return 1
        if not answer.get("ok"):
            lines.append("key service: %s: run awb keys lock" % answer.get("error"))
            print("\n".join(lines))
            return 1
        jobs = answer.get("aborted") or []
        lines.append("key service: %s read-only now, the next write is refused, %d lab obs job(s) aborted%s" % (
            args.alias, len(jobs), ": %s" % " ".join(jobs) if jobs else ""))
    elif "write since" in lines[0]:
        try:
            summary = _keys.unlock()
        except _keys.KeysError as err:
            lines.append("key service: not unlocked (%s): run awb keys unlock" % err)
            print("\n".join(lines))
            return 1
        t = summary.get(args.alias) or {}
        if t.get("mode") != "write" or not t.get("write"):
            lines.append("key service: unlocked, but %s holds no write credential: it stays read-only there" %
                         args.alias)
            print("\n".join(lines))
            return 1
        lines.append("key service: unlocked, %s in write mode with the %s" % (
            args.alias, t["write"] if t["write"].startswith("registered") else "write " + t["write"]))
    print("\n".join(lines))
    return 0


def _readonly_projects(args) -> int:
    """`awb tenant projects ALIAS`: the projects of a read-only tenant, through the key service (T2)."""
    from awb.tcp import cloud, keys as _keys

    req = {"op": "projects", "tenant": args.alias, "project": cloud._project_code(args.project)}
    try:
        answer = _keys.request(_keys.call_socket(), req)
    except _keys.KeysError as err:
        print("awb tenant: %s" % err, file=sys.stderr)
        return 2
    if not answer.get("ok"):
        print("awb tenant: %s" % answer.get("error"), file=sys.stderr)
        return 1
    rows = [[str(r.get("name")), str(r.get("region")), str(r.get("id"))] for r in answer.get("projects") or []]
    print("%s: %d project(s) in %s" % (args.alias, len(rows), "+".join(answer.get("regions") or [])))
    if rows:
        print("\n".join(table(rows, ["project", "region", "id"])))
    if answer.get("other"):
        print("%d more the login sees, of another domain or region (not readable)" % answer["other"])
    print("read one: awb cloud call GET SERVICE PATH --tenant %s --scope PROJECT" % args.alias)
    return 0


if __name__ == "__main__":
    sys.exit(main())
