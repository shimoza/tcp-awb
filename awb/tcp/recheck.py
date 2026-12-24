"""The recheck run of the fact-check service: expired entries checked again by their check block (design F4 of
2026-10-14, section 3).

    awb kb recheck-run [--tier read|write] [--id KB-XXXX]... [--project CODE] [--tenant ALIAS] [--cap-minutes N]
                       [--dry-run]
    awb kb recheck-run --try --id KB-XXXX... [--block FILE] [--out DIR] [--project CODE] [--tenant ALIAS]

Without --tenant a run takes the tenant from `recheck_tenant` of the host file (awb/config.py: AWB_CONF or the root
host file, the root file alone for the work user), so that no tenant alias of a host is written into the
repository; with neither it stops. The service project is --project, else `recheck_project` of the host file.

The steps, each a line of the run's RESULT.md:

1. Pick: the entries that expire before the next weekly run (`kb.due`: expired or expiring within DUE_DAYS, the
   7 days to the next run plus 1 day of margin, task KS) or whose recheck the refresh requested (a line `ID<TAB>DATE
   <TAB>REASON` of `<shared>/recheck/requested.tsv` dated up to that limit and no check on or after that date) with a
   check block of the tier (default read), oldest expiry first;
   `--id` narrows them to the ids given. An entry without a block, with another tier or whose block is a decision
   tier or needs what the host cannot give goes to the lists "no block", "other tier" and "for the owner" and is not
   touched; so does an entry whose grade is not live: a run checks live facts again and never raises a grade, so a
   statement of the grade said, docs or contract with a check block waits for the owner (review of 2026-10-16,
   finding R3). An id given that is not due goes to "not expired". `--dry-run` stops here and prints the calls
   or the recipe and its parameters of every entry it would check.
2. Inventory before, for a write run: `sweep.inventory` over the sources the key service can list (every source of
   the sweep and the named sources, but the ELB and NAT v2.0 listings, which need a header the key service does not
   send), with the read key, to inventory-before.txt. A listing that cannot be read stops the run before any create.
   A read run creates nothing and takes no inventory.
3. Check, one entry at a time. A read tier sends its calls (`GET service path`, `;`-separated) through the key
   service with the read key; its lines confirms, refutes and control are tests the run reads (below). A write tier
   runs its recipe as a lab run (the class Run of awb/tcp/lab.py) in the project, with the rows in RESOURCES.md, the
   tags and the teardown the lab does, within the lifetime of the recipe's own guard (at most lab.MAX_LIFETIME, 120
   minutes). `--cap-minutes N` cuts every recipe of the run to N minutes (`lab.capped`, 1 to lab.MAX_LIFETIME); a
   recipe whose teardown does not fit in N is undecided with that line. Until 2026-12-06 every recipe was cut to 30
   minutes and the recipes that need longer (a server that boots and writes, an RDS, a disk reader) could never be
   rechecked (docs/limits.md, L-LAB-3). Its verdict follows the
   recipe's checks: every check passed is confirmed, a failed check whose id is `control` is undecided, another
   failed check is refuted, a run that stopped is undecided.
4. Delete: the recipe's own teardown, proven gone with a read. A resource left live sets the run to exit 4 and every
   further entry is skipped.
5. Inventory after: the same listing. Digests that differ end the run with "inventory differs: TYPE +n/-n" (counts,
   never ids), exit 4 and no write-back of a write-tier entry.
6. Write back through the checks of the knowledge base: confirmed without an event is `kb.recheck` (the entry's own
   grade, never a higher one, the evidence path as the source, for a negative the calls and the control as the tried
   texts of the new check);
   confirmed or refuted with an event is `kb.amend` with one more line "On DATE the state is: ..." (the confirms or
   the refutes line in words, `test_words`: the call and what its answer held, never the test syntax) and the run's
   date as the check date, the oldest such line dropped when there are three already; a confirmed entry without an
   event whose statement names a date more than kb.STALE_DAYS older than the run gets the same words as the line
   "Checked again on DATE: ..." (`kb.recheck` with `proved`), so the new check date never stands over a dated reading
   the run did not make again (facts audit of 2026-12-22, pattern P2);
   refuted or undecided without an event writes nothing: the entry stays expired and the result lists it (D2).
   A refuted entry also gets a line `ID<TAB>DATE` in `<shared>/recheck/refuted.tsv`: `awb dataset build` leaves an
   entry out whose refute is not older than its check date (task KS: a fact leaves the dataset only when something
   invalidates it).

A test of a read tier reads `[N:]PATH OP VALUE`: N the number of the call (1 when left out), PATH `status` or a
dotted path into the call's answer in which `list[key=value]` picks the first item whose key has that value (a dot
inside the brackets is part of the value), OP one of `is`, `is not`, `has`, `lacks` (has: the value holds VALUE as a
part of its text or as an item of its list), VALUE the rest of the line. Example:
`flavors[name=s9.medium.1].os_extra_specs.cond:operation:az has eu-de-01(normal)`; a selector may hold spaces
(`roles[display_name=OBS Buckets Viewer].type is XA`). A block may name `region: eu-nl` (the calls go to that region
of the tenant, else to its first) and `expect: 404` or `expect: 2:403` (statuses other than 2xx that count as an
answer of that call, so a missing endpoint is proven by its status). The verdict: a call that was refused, did not
answer or answered other than 2xx or an expected status is undecided; a line that is not a test is undecided; a control
that does not hold is undecided; confirms true and refutes false is confirmed, the reverse refuted, anything else
undecided.

The evidence goes to `evidence/recheck-<date>-<n>/` of the project: RESULT.md, the two inventories, calls.log
(answers cut at 1500 characters, the query of every web address cut off, ids as handles; no name check and no
secret check) and one file per checked entry (a write tier's
file is its lab evidence). Every run that got past the pick writes one line to `<shared>/recheck/state.tsv`:
date, tier, confirmed, refuted, undecided, for the owner, exit, inventory (equal, differs, unknown or none). The
board reads it (awb/tcp/board.py). A `--dry-run` of the whole queue writes one line to `<shared>/recheck/queue.tsv`:
date, tier, for the owner; the board takes that count, with its date, when it is newer than the newest run.

Exit codes: 0 the run went through (whatever the verdicts); 2 a usage error or a run refused or stopped before its
first call; 4 a resource is left live or the inventory differs.

`--try` (`try_run`) runs the read tier of the entries named now, due or not, by step 3 and its verdict rules, prints
the verdict and the three test lines of each entry and writes nothing back: no kb change, no line in state.tsv or
refuted.tsv, no handle saved; the evidence goes to --out or the session scratch folder. `--block FILE` tries a block
before `kb how` attaches it.
"""
from __future__ import annotations

import contextlib
import datetime
import json
import os
import re
import stat
import sys
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from awb import codes, jobs, kb, safefile, tenantname
from awb.factqueue import (DEMAND_RANK, DUE_DAYS, REFUTED_TSV, REQUEST_KINDS, REQUESTED_TSV,  # noqa: F401
                           held_on_request, queue_reasons, refuted, refuted_path, request_kind, requested_path, requests)

PROJECT_KEY = "recheck_project"
"""The key of the host file that names the standing service project of the design (kind project, no customer,
granted on the lab test tenant). No code is written in the runtime: the owner sets it with the project he made."""
TIERS = ("read", "write")
EXIT_OK, EXIT_STOPPED, EXIT_LEFT = 0, 2, 4
ANSWER_CHARS = 1500
ERROR_CHARS = 200
MAX_STATE_SENTENCES = 3
STATE_TSV = ("recheck", "state.tsv")
QUEUE_TSV = ("recheck", "queue.tsv")
"""One line per `--dry-run` of the whole queue: date, tier, entries for the owner. The board reads it when it is newer
than the newest run (2026-12-10: the board said 39 for the owner of the run of 2026-12-05, the dry run of that day 6)."""
_REASON_CHARS = 160
VERDICTS = ("confirmed", "refuted", "undecided")
_TEST_RE = kb._READ_TEST_RE
_STATE_RE = re.compile(r"^On \d{4}-\d{2}-\d{2} the state is: ")
_URL_QUERY_RE = re.compile(r"(https?://[^\s\"'<>?#]+)[?#][^\s\"'<>]*")


class RecheckError(Exception):
    """A refusal before the first call, with one line for the owner."""


FOLDER_MODE = safefile.SHARED_DIR
"""`<shared>/recheck` is written by both sides: the work user (state.tsv, refuted.tsv of a run) and the owner, another
uid in the same group (requested.tsv of the weekly refresh). Group writable with the setgid bit, so that what one side
creates keeps the group and the other side can write it (a folder of mode 2755 stopped the refresh of 2026-11-14)."""
FILE_MODE = safefile.SHARED
"""The mode of a file of `<shared>/recheck`: the other side appends to it through the group."""


class SharedModeError(RecheckError):
    """The shared folder recheck or a file in it is too narrow for the other side and this user may not widen it."""


def shared_folder(path: Path | None = None) -> Path:
    """`<shared>/recheck`, created with FOLDER_MODE. An existing folder this process owns is widened to FOLDER_MODE
    (its wider bits stay); one of another user that is narrower raises SharedModeError with one line for the owner
    of the folder. A link where the folder should be is refused."""
    from awb import config

    path = Path(path) if path is not None else config.paths().shared / STATE_TSV[0]
    if os.path.islink(path):
        raise SharedModeError("a link stands where the shared folder recheck should be")
    try:
        path.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        raise SharedModeError("the shared folder recheck is missing and this user may not create it: the work user "
                              "creates it with mode %o" % FOLDER_MODE) from None
    st = os.lstat(path)
    mode = stat.S_IMODE(st.st_mode)
    if mode & FOLDER_MODE != FOLDER_MODE:
        if st.st_uid != os.geteuid():
            raise SharedModeError("the shared folder recheck has mode %o and another user owns it: its owner runs "
                                  "chmod %o on it so that both sides can write in it" % (mode, FOLDER_MODE))
        config.chmod_dir(path, mode | FOLDER_MODE)
    return path


def append_shared(path: Path, text: str) -> None:
    """Append `text` to a file of `<shared>/recheck` (the folder made by shared_folder), the file group writable
    (FILE_MODE) and no link followed. A file this process owns is widened to FILE_MODE; one of another user it may
    not write raises SharedModeError with one line."""
    path = Path(path)
    shared_folder(path.parent)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC, FILE_MODE)
    except PermissionError:
        raise SharedModeError("%s in the shared folder recheck cannot be written by this user: its owner runs chmod "
                              "%o on it so that both sides can write it" % (path.name, FILE_MODE)) from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise SharedModeError("%s in the shared folder recheck is not a regular file" % path.name)
        mode = stat.S_IMODE(st.st_mode)
        if mode & FILE_MODE != FILE_MODE and st.st_uid == os.geteuid():
            os.fchmod(fd, mode | FILE_MODE)
        data = text.encode("utf-8")
        while data:
            data = data[os.write(fd, data):]
    finally:
        os.close(fd)


def service_project(project: str | None = None) -> str:
    """--project when given, else `recheck_project` of the host file; RecheckError with one line when neither names a
    project code."""
    from awb import config

    code = project or config.service_project()
    if not code:
        raise RecheckError("a run needs --project or %s in the host file: a project code reads like tcp-q7m4"
                           % PROJECT_KEY)
    if not codes.is_project_code(code):
        raise RecheckError("a project code reads like tcp-q7m4")
    return code


def _sources():
    """The sources of the inventory: every source of the sweep and the named ones the key service can list. The ELB
    and NAT v2.0 listings send an X-Project-Id header, which a call of the key service does not carry."""
    from awb.tcp import sweep

    return tuple(s for s in sweep.ALL_SOURCES + sweep.NAMED_SOURCES if not s[6])


# --------------------------------------------------------------------------- pick


@dataclass
class Pick:
    run: list[kb.Entry] = field(default_factory=list)
    no_block: list[kb.Entry] = field(default_factory=list)
    other_tier: list[kb.Entry] = field(default_factory=list)
    owner: list[kb.Entry] = field(default_factory=list)
    not_expired: list[str] = field(default_factory=list)
    reasons: dict = field(default_factory=dict)        # id -> the reasons it is in the queue, the first one leads
    kinds: dict = field(default_factory=dict)          # id -> the kind of its first reason (queue_reasons)
    never_live: list[kb.Entry] = field(default_factory=list)   # docs or contract, never checked live, nothing else due
    left: list[kb.Entry] = field(default_factory=list)  # confirmed unchanged LEAVE_AFTER times, due by its timer only
    on_request: list[kb.Entry] = field(default_factory=list)  # its service is on request: waits for a question


def pick(tier: str, ids=(), *, where=None, today: datetime.date | None = None, history_path=None) -> Pick:
    """Step 1: the entries with a reason (`queue_reasons`), sorted into the run and the lists that are not touched. An
    entry whose grade is not live goes to the owner's list whatever its block says: a run never raises a grade; one
    whose only reason is that it was never checked live goes to the list never_live. An entry due by its timer alone
    that was confirmed unchanged factstats.LEAVE_AFTER times in a row leaves the queue (the list left) until a reason
    appears; a short-lived one (price, availability, stock, flavor list, quota) and a negative never leave it (factstats.can_leave). The run is ordered by the error rate of the entry's service and class (factstats.priority), highest
    first, then by expiry. An id that is not in the knowledge base raises KBError.

    The demand of the services (awb/demand.py) is a hint on top: the run takes the facts of hot services first
    (factqueue.DEMAND_RANK before the error rate), and a fact of a service on request goes to the list on_request
    instead of the run unless a project disputes it or `ids` names it (factqueue.held_on_request)."""
    from awb import demand as _demand, factstats

    today = today or datetime.date.today()
    rows = requests()
    refutes = refuted()
    checks = factstats.load(history_path)
    history = factstats.by_id(checks)
    entries = [e for e in kb.load(where) if not e.is_retired]
    table = factstats.rates(entries, checks)
    classes = _demand.classes()
    queued: list[kb.Entry] = []
    out = Pick()
    for e in entries:
        why = queue_reasons(e, today, rows, history.get(e.id, []), refutes)
        if not why:
            continue
        kinds = {k for k, _ in why}
        out.reasons[e.id] = [w for _, w in why]
        out.kinds[e.id] = why[0][0]
        n = factstats.streak(history.get(e.id, []))
        if ("timer" in kinds and kinds <= {"timer", "never live"} and n >= factstats.LEAVE_AFTER
                and factstats.can_leave(e)):
            out.left.append(e)
            out.reasons[e.id] = ["confirmed unchanged %d times in a row: out of the queue until a reason appears" % n]
            out.kinds[e.id] = "left"
            continue
        if kinds == {"never live"}:
            out.never_live.append(e)
            continue
        if held_on_request(e, why, classes, ids):
            out.on_request.append(e)
            continue
        queued.append(e)
    queued.sort(key=lambda e: (DEMAND_RANK.get(classes.get(factstats.service_of(e), ""), 1),
                               -factstats.priority(e, table), e.expires, e.id))
    if ids:
        for i in ids:
            kb.get(i, where)
        known = {e.id for e in queued}
        out.not_expired = [i for i in dict.fromkeys(ids) if i not in known]
        queued = [e for e in queued if e.id in set(ids)]
        out.left = [e for e in out.left if e.id in set(ids)]
        out.never_live = [e for e in out.never_live if e.id in set(ids)]
        out.on_request = [e for e in out.on_request if e.id in set(ids)]
    expired = queued
    for e in expired:
        b = e.block
        if not b:
            out.no_block.append(e)
        elif b.get("tier") == "decision" or b.get("needs", "none") != "none" or e.grade != "live":
            out.owner.append(e)
        elif b.get("tier") != tier:
            out.other_tier.append(e)
        else:
            out.run.append(e)
    return out


def recipe_call(calls: str) -> tuple[str, list[str]]:
    """(recipe name, its k=v parameters) of a write tier's calls line."""
    parts = calls.split()
    if len(parts) < 2 or parts[0] != "recipe":
        raise RecheckError("the calls line names no recipe")
    return parts[1], parts[2:]


def read_calls(calls: str) -> list[tuple[str, str, str, dict]]:
    """(method, service, path, query) of each call of a read tier's calls line."""
    out = []
    for part in calls.split(";"):
        bits = part.strip().split(" ", 2)
        if len(bits) != 3 or bits[0] not in ("GET", "HEAD"):
            raise RecheckError("a read tier sends GET or HEAD calls only")
        path, _, query = bits[2].partition("?")
        out.append((bits[0], bits[1], path, {k: v for k, v in urllib.parse.parse_qs(query).items()}))
    return out


def dry_run_lines(p: Pick, tier: str, paths: dict[str, list[str]] | None = None) -> list[str]:
    """What a run would do: the calls or the recipe of each entry, the reason it is in the queue and, where a project
    already runs what its check needs, that resource as a read-only path (`read_only_paths`); then the lists."""
    out = []
    paths = paths or {}
    for e in p.run:
        calls = e.block["calls"]
        if tier == "write":
            try:
                name, params = recipe_call(calls)
                out.append("%s: recipe %s%s" % (e.id, name, (" with " + " ".join(params)) if params else ""))
            except RecheckError as err:
                out.append("%s: %s" % (e.id, err))
        else:
            out.append("%s: %s" % (e.id, calls))
        out += reason_lines(p, e, paths)
    return out + list_lines(p, paths)


def reason_lines(p: Pick, e: kb.Entry, paths: dict[str, list[str]] | None = None) -> list[str]:
    why = p.reasons.get(e.id, [])
    out = ["  reason: %s" % why[0]] if why else []
    out += ["  and: %s" % w for w in why[1:]]
    out += ["  read-only path: %s" % x for x in (paths or {}).get(e.id, [])]
    return out


def owner_reason(e: kb.Entry) -> str:
    """Why an entry is the owner's: what its block needs, else its grade (a run checks live facts only)."""
    b = e.block
    if b.get("tier") == "decision" or b.get("needs", "none") != "none":
        return "needs %s" % b.get("needs", "none")
    return "grade %s, not live: a run never raises a grade" % e.grade


def list_lines(p: Pick, paths: dict[str, list[str]] | None = None) -> list[str]:
    out = ["checked: %d" % len(p.run)]
    for label, entries in (("no block", p.no_block), ("other tier", p.other_tier)):
        out.append("%s: %d%s" % (label, len(entries), (" (%s)" % " ".join(e.id for e in entries)) if entries else ""))
    out.append("for the owner: %d" % len(p.owner))
    for e in p.owner:
        out.append("  %s (%s): %s" % (e.id, e.block.get("tier"), owner_reason(e)))
        out += ["    read-only path: %s" % x for x in (paths or {}).get(e.id, [])]
    if p.not_expired:
        out.append("not expired, not checked: %s" % " ".join(p.not_expired))
    if p.never_live:
        out.append("never checked live, docs or contract only: %d (%s)" % (
            len(p.never_live), " ".join(e.id for e in p.never_live[:40]) + (" and %d more" % (len(p.never_live) - 40)
                                                                            if len(p.never_live) > 40 else "")))
    if p.left:
        out.append("left the queue, confirmed unchanged %d times: %d (%s)" % (
            _leave_after(), len(p.left), " ".join(e.id for e in p.left)))
    if p.on_request:
        out.append("service on request, waits for a dispute or --id (awb kb demand): %d (%s)" % (
            len(p.on_request), " ".join(e.id for e in p.on_request)))
    return out


def _leave_after() -> int:
    from awb import factstats

    return factstats.LEAVE_AFTER


def reason_counts(p: Pick) -> dict[str, int]:
    """The queue by the kind of its leading reason: the request kinds (dispute, service description, docs mirror,
    release note), unsettled, timer, never live, left and on request."""
    out: dict[str, int] = {}
    held = {e.id for e in p.on_request}
    for e in p.run + p.no_block + p.other_tier + p.owner + p.never_live + p.left + p.on_request:
        kind = p.kinds.get(e.id, "timer")
        if e.id in held:
            kind = "on request"
        elif kind == "request":
            kind = request_kind(p.reasons[e.id][0])
        out[kind] = out.get(kind, 0) + 1
    return out


# the resource kinds of the tenant snapshots a check may read instead of building a stand: (kind, words that name it)
RESOURCE_WORDS = (
    ("gpu", re.compile(r"(?i)\bgpus?\b|\bp[0-9]s?\.|\bpi[0-9]\.|\bg[0-9]\.")),
    ("rds", re.compile(r"(?i)\brds\b|relational database")),
    ("ecs", re.compile(r"(?i)\becs\b|elastic cloud server|\bserver\b|\bflavou?r")),
    ("evs", re.compile(r"(?i)\bevs\b|\bdisks?\b|\bvolumes?\b")),
    ("elb", re.compile(r"(?i)\belb\b|load balancer")),
    ("nat", re.compile(r"(?i)\bnat\b")),
)
_GPU_SIZE = re.compile(r"^(?:p|pi|g)[0-9]")
KIND_SERVICE = {"gpu": "ecs"}
"""The service of a resource kind where the two differ: a GPU server is an ECS."""
_FLAVOR_RE = re.compile(r"(?i)(?<![\w.])((?:rds\.[a-z]+)|[a-z]{1,3}[0-9][a-z]?)\.[a-z0-9][a-z0-9.]*")


def flavor_family(size: str) -> str:
    """The family of a flavor name: the part before the first dot (s3 of s3.large.2, pi2 of pi2.2xlarge.4), the engine
    of an RDS flavor (rds.mysql of rds.mysql.x1.large.2); "" for a size that is no flavor name."""
    m = _FLAVOR_RE.fullmatch(str(size or "").strip())
    return m.group(1).lower() if m else ""


def _entry_text(e: kb.Entry) -> str:
    return " ".join((e.statement, e.block.get("needs", ""), e.block.get("calls", "")))


def matches(e: kb.Entry, kind: str, item: dict) -> bool:
    """A running resource fits the check of an entry only when it is of the entry's own service (its first tag) and
    the entry names its flavor family or the resource itself (its handle); a GPU entry takes any GPU flavor, since
    the GPU is its family (2026-12-10: an ECS of another project was offered for OBS, MRS, HSS and DRS facts)."""
    service = e.tags[0].lower() if e.tags else ""
    if service != KIND_SERVICE.get(kind, kind):
        return False
    text = _entry_text(e)
    handle = str(item.get("handle") or "")
    if handle and re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(handle), text):
        return True
    if kind == "gpu":
        return True
    family = flavor_family(str(item.get("size") or ""))
    return bool(family) and family in {m.group(1).lower() for m in _FLAVOR_RE.finditer(text)}


def _is_kind(item: dict, kind: str) -> bool:
    if kind == "gpu":
        return item.get("kind") == "ecs" and bool(_GPU_SIZE.match(str(item.get("size", ""))))
    return item.get("kind") == kind


def needed_kinds(e: kb.Entry) -> list[str]:
    """The resource kinds the check of an entry needs, from its tags, its statement and its block (needs, calls)."""
    text = " ".join((" ".join(e.tags), e.statement, e.block.get("needs", ""), e.block.get("calls", "")))
    return [kind for kind, rx in RESOURCE_WORDS if rx.search(text)]


def read_only_paths(entries, p=None) -> dict[str, list[str]]:
    """For each entry whose check needs a resource kind that the newest tenant snapshot (awb tenant list) shows
    running in a project, that resource as a read-only path: tenant, project code, handle, size. Only a resource that
    `matches` the entry: its service, and its flavor family or its handle named by the entry. A suggestion for the
    dry run, never a call: on a customer tenant only that project's session reads it, GET only. Empty when no snapshot
    can be read."""
    from awb import config, codes as _codes
    from awb.tcp import sweep, tenants

    try:
        p = p or config.paths()
        running = []
        for t in tenants.load(p):
            snap = tenants.latest(p, t.alias) or {}
            for item in snap.get("items", []):
                if not _codes.is_project_code(str(item.get("project", ""))):
                    continue
                if item.get("state") in sweep.IDLE_STATES.get(item.get("kind", ""), ()):
                    continue
                running.append((t.alias, item))
    except Exception:
        return {}
    out: dict[str, list[str]] = {}
    for e in entries:
        for kind in needed_kinds(e):
            hits = [(a, i) for a, i in running if _is_kind(i, kind) and matches(e, kind, i)]
            for alias, i in hits[:2]:
                since = str(i.get("created") or "")[:10]
                out.setdefault(e.id, []).append(
                    "%s %s runs in %s on %s (size %s%s): read it with GET instead of a new stand; on a customer tenant "
                    "only that project's session reads it" % (kind, i.get("handle", "-"), i.get("project"), alias,
                                                              i.get("size") or "-",
                                                              ", since %s" % since if since else ""))
            if e.id in out:
                break
    return out


# --------------------------------------------------------------------------- the tests of a read tier


def _split_path(path: str) -> list[str]:
    parts, cur, depth = [], "", 0
    for ch in path:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if ch == "." and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return parts


def dig(obj, path: str):
    """The value at PATH in an answer, None when a part is absent."""
    for part in _split_path(path):
        key, _, sel = part.partition("[")
        if key:
            if isinstance(obj, dict) and key in obj:
                obj = obj[key]
            elif isinstance(obj, list) and key.isdigit() and int(key) < len(obj):
                obj = obj[int(key)]
            else:
                return None
        if sel:
            name, eq, want = sel.rstrip("]").partition("=")
            if not eq or not isinstance(obj, list):
                return None
            obj = next((x for x in obj if isinstance(x, dict) and str(x.get(name)) == want), None)
            if obj is None:
                return None
    return obj


def parse_test(line: str):
    """(call number, path, op, value) of a test line, None when the line is not a test."""
    m = _TEST_RE.match(line.strip())
    if not m:
        return None
    return int(m.group("n") or 1), m.group("path"), m.group("op"), m.group("value").strip()


def holds(test, answers: list[dict]) -> bool | None:
    """True or False for a test over the answers; None when it names a call that was not made."""
    n, path, op, want = test
    if n > len(answers):
        return None
    answer = answers[n - 1]
    value = int(answer.get("status") or 0) if path == "status" else dig(answer.get("data"), path)
    if op in ("is", "is not"):
        same = value is not None and (str(value).lower() if isinstance(value, bool) else str(value)) == want
        return same if op == "is" else not same
    if isinstance(value, list):
        inside = any(str(x) == want for x in value) or any(want in str(x) for x in value)
    else:
        inside = value is not None and want in (value if isinstance(value, str) else json.dumps(value))
    return inside if op == "has" else not inside


def read_verdict(block: dict, answers: list[dict]) -> tuple[str, str]:
    """(verdict, why) of a read tier from its answers. A status the expect line names for a call counts as an
    answer of that call."""
    exp = kb.expected(block["expect"]) if block.get("expect") else {}
    for i, a in enumerate(answers, start=1):
        if not a.get("ok"):
            return "undecided", "call %d was refused by the key service" % i
        st = int(a.get("status") or 0)
        if not 200 <= st < 300 and st not in exp.get(i, ()):
            return "undecided", "call %d answered %s" % (i, st or "nothing")
    results = {}
    for key in ("confirms", "refutes", "control"):
        test = parse_test(block.get(key, ""))
        if test is None:
            return "undecided", "the %s line is not a test the run reads" % key
        results[key] = holds(test, answers)
        if results[key] is None:
            return "undecided", "the %s line names a call the block does not make" % key
    if not results["control"]:
        return "undecided", "the control does not hold: the answer cannot tell a confirm from a refute"
    if results["confirms"] and not results["refutes"]:
        return "confirmed", "confirms holds, refutes does not"
    if results["refutes"] and not results["confirms"]:
        return "refuted", "refutes holds, confirms does not"
    return "undecided", "confirms and refutes both %s" % ("hold" if results["confirms"] else "fail")


def test_lines(block: dict, answers: list[dict]) -> list[str]:
    """The confirms, refutes and control lines of a read tier with what each gave over the answers: holds, fails,
    not a test or names a call that was not made. A try run prints them (`awb kb recheck-run --try`)."""
    out = []
    for key in ("confirms", "refutes", "control"):
        line = block.get(key, "")
        test = parse_test(line)
        if test is None:
            said = "not a test the run reads"
        else:
            got = holds(test, answers)
            said = "names a call the block does not make" if got is None else ("holds" if got else "fails")
        out.append("%s: %s: %s" % (key, line, said))
    return out


# --------------------------------------------------------------------------- the run


@dataclass
class Outcome:
    entry: kb.Entry
    verdict: str = "undecided"
    why: str = ""
    file: str = ""
    written: str = ""          # what the write-back did, empty before step 6
    answers: list = field(default_factory=list)   # the answers of a read tier's calls, in order
    resources: int = 0         # what the lab run of a write tier made and how long it took, for the check history
    minutes: int = 0


def _clean_text(text: str, handles) -> str:
    """A text for the evidence: the query of every address cut off, ids as handles. No name check and no secret
    check runs (B-089, no content check inside)."""
    text = _URL_QUERY_RE.sub(r"\1", text)
    return "\n".join(handles.mask(text).splitlines())


def _lister(send, tenant: str, project: str, max_pages: int = 200):
    """A lister of the sweep over the key service, with the read key."""
    def lister(service, path, key, paging, query=None, project_header=False):
        q = dict(query or {})
        limit = 100
        if paging != "none":
            q["limit"] = str(limit)
        items: list = []
        for _ in range(max_pages):
            try:
                a = send({"op": "call", "tenant": tenant, "role": "read", "method": "GET", "service": service,
                          "path": path, "region": None, "query": q, "body": None, "project": project})
            except Exception as err:
                return jobs.Listing.unknown("no answer (%s)" % type(err).__name__)
            if not a.get("ok") or not 200 <= int(a.get("status") or 0) < 300:
                return jobs.Listing.unknown("HTTP %s" % (a.get("status") or "refused"))
            page = jobs.dig(a.get("data"), key)
            if not isinstance(page, list):
                return jobs.Listing.unknown("the answer holds no list under %s" % key)
            items.extend(page)
            if paging == "none" or len(page) < limit:
                return jobs.Listing.of(items)
            if paging == "marker":
                last = jobs.dig(page, -1, "id")
                if not isinstance(last, str) or not last:
                    return jobs.Listing.unknown("the last item of a page has no id to go on from")
                q["marker"] = last
            else:
                q["offset"] = str(int(q.get("offset", "0")) + len(page))
        return jobs.Listing.unknown("more than %d pages" % max_pages)
    return lister


def evidence_dir(folder: Path, day: datetime.date) -> Path:
    base = folder / "evidence"
    base.mkdir(parents=True, exist_ok=True)
    stem = "recheck-%s-" % day.isoformat()
    taken = [int(p.name[len(stem):]) for p in base.glob(stem + "*") if p.name[len(stem):].isdigit()]
    out = base / ("%s%d" % (stem, max(taken + [0]) + 1))
    out.mkdir()
    return out


_OP_WORDS = {"is": "%(path)s equal to %(value)s", "is not": "%(path)s other than %(value)s",
             "has": "%(value)s in %(path)s", "lacks": "%(path)s without %(value)s"}


def test_words(block: dict, line: str) -> str:
    """A test line of a check block as a sentence part a reader of the fact understands: the call and what its
    answer held, in place of the test syntax `N:PATH OP VALUE` (facts audit of 2026-12-22, pattern P2: five statements
    ended in raw check syntax). A line that is no test (the prose of a write tier) comes back as it is."""
    test = kb._read_test(line)
    if test is None:
        return line.strip()
    n, path, op, value = test
    calls = [c.strip() for c in str(block.get("calls", "")).split(";") if c.strip()]
    call = calls[n - 1] if 0 < n <= len(calls) else "call %d" % n
    if path == "status":
        return "%s answered with %s" % (call, "status %s" % value if op in ("is", "has")
                                        else "another status than %s" % value)
    return "%s answered with %s" % (call, _OP_WORDS[op] % {"path": path, "value": value})


def state_sentence(statement: str, day: datetime.date, line: str) -> str:
    """The statement with one more line "On DATE the state is: LINE.", the oldest such line dropped while there would
    be more than three."""
    lines = statement.split("\n")
    states = [i for i, x in enumerate(lines) if _STATE_RE.match(x)]
    while len(states) >= MAX_STATE_SENTENCES:
        del lines[states[0]]
        states = [i for i, x in enumerate(lines) if _STATE_RE.match(x)]
    lines.append("On %s the state is: %s." % (day.isoformat(), line.strip().rstrip(".")))
    return "\n".join(lines)


def state_line(day: datetime.date, tier: str, outcomes: list[Outcome], owner: int, code: int, inv: str) -> str:
    n = {v: sum(1 for o in outcomes if o.verdict == v) for v in VERDICTS}
    return "\t".join([day.isoformat(), tier, str(n["confirmed"]), str(n["refuted"]), str(n["undecided"]), str(owner),
                      str(code), inv]) + "\n"


class Recheck:
    """One recheck run. `send(req) -> answer` is the key service (a stand-in in the tests); `clock`, `sleep` and
    `now` are the time of the lab runs."""

    def __init__(self, tier: str, project: str, tenant: str, folder: Path, handles, *, send=None,
                 clock=time.monotonic, sleep=time.sleep, now: datetime.datetime | None = None, where=None,
                 out=print, err=None, cap_minutes: int | None = None):
        from awb.tcp import lab

        self.tier = tier
        self.cap_minutes = cap_minutes
        self.project = project
        self.tenant = tenant
        self.folder = Path(folder)
        self.handles = handles
        self.send = send or lab._send_default
        self.clock, self.sleep = clock, sleep
        self.now = now or datetime.datetime.now(datetime.timezone.utc)
        self.today = self.now.date()
        self.where = where
        self.out = out
        self.err = err or (lambda line: print(line, file=sys.stderr))
        self.steps: list[str] = []
        self.calls_log: list[str] = []
        self.dir: Path | None = None

    def rel(self, path: Path) -> str:
        return path.relative_to(self.folder).as_posix()

    def step(self, line: str) -> None:
        self.steps.append(line)
        self.out("recheck: %s" % line)

    # ----------------------------------------------------------------- step 3, one entry

    def check_read(self, e: kb.Entry) -> Outcome:
        o = Outcome(e)
        lines = ["# Recheck %s" % e.id, "", "- tier read, run of %s" % self.today.isoformat(), ""]
        try:
            calls = read_calls(e.block["calls"])
        except RecheckError as exc:
            o.why = str(exc)
            calls = []
        answers: list[dict] = []
        from awb.tcp import lab

        for i, (method, service, path, query) in enumerate(calls, start=1):
            try:
                a = self.send({"op": "call", "tenant": self.tenant, "role": "read", "method": method,
                               "service": service, "path": path, "region": e.block.get("region"),
                               "query": query, "body": None,
                               "project": self.project})
            except Exception as exc:            # no answer: a timeout, a socket gone; undecided, never confirmed
                a = {"ok": True, "status": 0, "data": None, "text": "no answer (%s)" % type(exc).__name__}
            answers.append(a)
            st = int(a.get("status") or 0) if a.get("ok") else 0
            said = "status %s" % (st if a.get("ok") else "refused (%s)" % _clean_text(str(a.get("error", "")),
                                                                                       self.handles)[:ERROR_CHARS])
            code, msg = lab.error_of(a) if a.get("ok") and not 200 <= st < 300 else ("", "")
            if code:
                said += ", error_code %s" % _clean_text(code, self.handles)[:40]
            if msg:
                said += ", message %s" % _clean_text(msg[:ERROR_CHARS], self.handles)
            lines.append("- call %d: %s %s %s: %s" % (i, method, service, path, said))
            body = a.get("data") if a.get("data") is not None else a.get("text", "")
            text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, sort_keys=True)
            self.calls_log.append("%s call %d: %s %s %s -> %s" % (e.id, i, method, service, path, said))
            self.calls_log.append("  " + _clean_text(text[:ANSWER_CHARS], self.handles).replace("\n", " "))
        o.answers = answers
        if calls:
            o.verdict, o.why = read_verdict(e.block, answers)
        lines += ["", "- verdict: %s (%s)" % (o.verdict, o.why)]
        path = self.dir / ("%s.md" % e.id)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        o.file = self.rel(path)
        return o

    def check_write(self, e: kb.Entry) -> tuple[Outcome, int]:
        """(outcome, exit of the lab run) of a write tier: the recipe as a lab run in the project."""
        from awb.tcp import lab

        o = Outcome(e)
        path = self.dir / ("%s.md" % e.id)
        try:
            name, given = recipe_call(e.block["calls"])
            r = lab.load(lab.find(name))
            if self.cap_minutes is not None:
                r = lab.capped(r, self.cap_minutes)
            params = lab.params_of(r, given)
            job = lab.Run(r, params, self.project, self.tenant, self.folder, self.handles, send=self.send,
                          clock=self.clock, sleep=self.sleep, out=lambda line: None, err=lambda line: None)
        except (RecheckError, lab.LabError) as exc:
            o.why = "refused before the first call: %s" % exc
            path.write_text("# Recheck %s\n\n- verdict: undecided (%s)\n" % (e.id, o.why), encoding="utf-8")
            o.file = self.rel(path)
            return o, lab.EXIT_STOPPED
        refusal = job.probe() or job.missing_secret() or job.disk_check()
        if refusal is not None:
            o.why = "refused before the first call: %s" % _clean_text(refusal, self.handles)
            path.write_text("# Recheck %s\n\n- verdict: undecided (%s)\n" % (e.id, o.why), encoding="utf-8")
            o.file = self.rel(path)
            return o, lab.EXIT_STOPPED
        code = job.execute()
        o.resources = len([x for x in job.made if x.state != "not created"])
        o.minutes = max(0, round((job.t_end - job.t0) / 60)) if job.t_end else 0
        path.write_text(job.evidence(path), encoding="utf-8")
        o.file = self.rel(path)
        self.calls_log.append("%s: recipe %s, %d call(s), every call in %s" % (e.id, name, len(job.calls), o.file))
        failed = [c for c, _, result in job.checks if result == "failed"]
        if code == lab.EXIT_LEFT:
            o.why = "a resource is left live"
        elif job.outcome == "passed":
            o.verdict, o.why = "confirmed", "every check of the recipe passed"
        elif job.outcome == "check failed" and any(c["id"] == "control" for c in failed):
            o.why = "the control check failed: the answer cannot tell a confirm from a refute"
        elif job.outcome == "check failed":
            o.verdict, o.why = "refuted", "the check %s failed" % ", ".join(c["id"] for c in failed)
        else:
            o.why = "the run stopped (%s)" % job.outcome
        return o, code

    # ----------------------------------------------------------------- step 6

    def write_back(self, o: Outcome, run_dir: str) -> None:
        """Step 6. A confirmed entry keeps its own grade: the run never raises one (a planted statement of the grade
        said must not come out of a Sunday run as live) and `pick` lists an entry whose grade is not live for the
        owner before any call."""
        e, b = o.entry, o.entry.block
        try:
            if b.get("event") and o.verdict in ("confirmed", "refuted"):
                line = test_words(b, b["confirms"] if o.verdict == "confirmed" else b["refutes"])
                kb.amend(e.id, state_sentence(e.statement, self.today, line), checked=self.today, where=self.where,
                         today=self.today)
                o.written = "amended with the state of %s" % self.today.isoformat()
            elif o.verdict == "confirmed":
                tried = ()
                if kb.is_negative(e.statement):
                    tried = ("check calls %s" % b["calls"].replace(";", ","),
                             "check control %s" % b["control"].replace(";", ","))
                # a statement that names an older date gets a sentence on what this run read: the new check date
                # must not stand over a dated reading the run did not make again (pattern P2 of the facts audit)
                proved = None
                if kb.stale_date(e.statement, self.today.isoformat()):
                    proved = test_words(b, b["confirms"])
                    if b.get("tier") == "write":
                        proved = "the lab recipe of this fact passed every check (%s)" % proved.rstrip(".")
                kb.recheck(e.id, grade=e.grade, source="recheck run, %s/%s.md" % (run_dir, e.id), tried=tried,
                           checked=self.today, proved=proved, where=self.where, today=self.today)
                o.written = "rechecked, grade %s kept" % e.grade
                if proved:
                    o.written += ", the statement says what the run read"
            else:
                o.written = "stays expired"
            if o.verdict == "refuted":
                record_refuted(e.id, self.today)
        except SharedModeError as exc:
            self.err("awb kb recheck-run: %s" % exc)
        except kb.Refused as ref:
            o.written = "stays expired: the knowledge base refused the write-back (%s)" % "; ".join(ref.reasons)
        except kb.KBError as exc:
            o.written = "stays expired: the knowledge base refused the write-back (%s)" % exc

    # ----------------------------------------------------------------- the whole run

    def execute(self, p: Pick) -> int:
        from awb.tcp import lab, sweep

        self.dir = evidence_dir(self.folder, self.today)
        run_dir = self.rel(self.dir)
        self.step("1 pick: %d entry(ies) of the tier %s; %d without a block, %d of another tier, %d for the owner"
                  % (len(p.run), self.tier, len(p.no_block), len(p.other_tier), len(p.owner)))
        code, inv_state, before = EXIT_OK, "none", None
        outcomes: list[Outcome] = []
        skipped: list[tuple[kb.Entry, str]] = []
        sources = _sources()
        lister = _lister(self.send, self.tenant, self.project)
        todo = list(p.run)
        if self.tier == "write" and todo:
            before = sweep.inventory(lister, sources)
            (self.dir / "inventory-before.txt").write_text("\n".join(sweep.inventory_lines(before)) + "\n",
                                                           encoding="utf-8")
            unknown = sorted(k for k, v in before.items() if v is None)
            if unknown:
                self.step("2 inventory before: cannot read %s; the run stops before any create" % ", ".join(unknown))
                skipped = [(e, "the inventory before cannot be read") for e in todo]
                todo, code, inv_state = [], EXIT_STOPPED, "unknown"
            else:
                self.step("2 inventory before: %d type(s) read" % len(before))
        else:
            self.step("2 inventory before: not taken (a read run creates nothing)" if self.tier == "read"
                      else "2 inventory before: not taken (nothing to check)")
        for i, e in enumerate(todo):
            if self.tier == "read":
                o = self.check_read(e)
            else:
                o, lab_code = self.check_write(e)
                if lab_code == lab.EXIT_LEFT:
                    outcomes.append(o)
                    code = EXIT_LEFT
                    skipped += [(x, "a resource of an earlier entry is left live") for x in todo[i + 1:]]
                    self.step("3 check %s: %s (%s)" % (e.id, o.verdict, o.why))
                    self.step("4 delete: a resource is LEFT LIVE; its row in RESOURCES.md says what to do; the "
                              "further entries are skipped")
                    break
            outcomes.append(o)
            self.step("3 check %s: %s (%s)" % (e.id, o.verdict, o.why))
        if self.tier == "write" and outcomes and code != EXIT_LEFT:
            self.step("4 delete: every resource of the recipes deleted and proven gone")
        write_back = True
        if before is not None and inv_state != "unknown":
            after = sweep.inventory(lister, sources)
            (self.dir / "inventory-after.txt").write_text("\n".join(sweep.inventory_lines(after)) + "\n",
                                                          encoding="utf-8")
            diff = sweep.inventory_diff(before, after)
            if diff:
                inv_state, code, write_back = ("unknown" if all(d.endswith(" unknown") for d in diff) else
                                               "differs"), EXIT_LEFT, False
                self.step("5 inventory after: inventory differs: %s; no write-back" % ", ".join(diff))
            else:
                inv_state = "equal"
                self.step("5 inventory after: inventory equal")
        else:
            self.step("5 inventory after: not taken")
        for o in outcomes:
            if write_back:
                self.write_back(o, run_dir)
            else:
                o.written = "not written: the inventory differs"
            self.step("6 write back %s: %s" % (o.entry.id, o.written))
        if code == EXIT_OK and outcomes and all(refused_whole(o) for o in outcomes):
            code = EXIT_STOPPED                       # not one call was let through: a fault of the run, no weak facts
            said = _clean_text(str(outcomes[0].answers[0].get("error", "")), self.handles)[:ERROR_CHARS]
            self.err("awb kb recheck-run: the key service refused every call, nothing was checked: %s" % said)
        self.result(p, outcomes, skipped, code, inv_state)
        self.history(p, outcomes, skipped, write_back)
        try:
            self.handles.save()
        except Exception:
            self.err("awb kb recheck-run: the handles could not be saved")
        return code

    def history(self, p: Pick, outcomes: list[Outcome], skipped, written: bool) -> None:
        """One line per entry of the run in the check history (awb/factstats.py): the verdict of each check
        (undecided is not run, with the kind of its reason), not run for a skipped entry and for one the owner must
        check (what its block needs). A failed write is one line on standard error."""
        from awb import factstats

        day = self.today.isoformat()
        rows = []
        for o in outcomes:
            e = o.entry
            if o.verdict == "undecided" or not written:
                why = o.why if o.verdict == "undecided" else "the inventory differs, nothing written"
                rows.append(factstats.Check(e.id, day, "not run", e.grade, factstats.not_run_why(why),
                                            o.resources, o.minutes))
            else:
                rows.append(factstats.Check(e.id, day, o.verdict, e.grade, "recheck run %s" % self.tier,
                                            o.resources, o.minutes))
        rows += [factstats.Check(e.id, day, "not run", e.grade, factstats.not_run_why(why)) for e, why in skipped]
        rows += [factstats.Check(e.id, day, "not run", e.grade, factstats.not_run_why(owner_reason(e)))
                 for e in p.owner]
        factstats.record_quietly(rows, err=self.err)

    def result(self, p: Pick, outcomes: list[Outcome], skipped, code: int, inv_state: str) -> None:
        from awb import config

        lines = ["# Recheck run %s, tier %s" % (self.today.isoformat(), self.tier), "",
                 "- project %s, tenant %s, exit %d, inventory %s" % (self.project, self.tenant, code, inv_state), "",
                 "## Steps", ""] + ["- %s" % s for s in self.steps] + ["", "## Entries", ""]
        for o in outcomes:
            lines.append("- %s: %s (%s); %s; %s" % (o.entry.id, o.verdict, o.why, o.written or "-", o.file))
        for e, why in skipped:
            lines.append("- %s: skipped (%s)" % (e.id, why))
        lines += ["", "## Not checked", ""] + ["- %s" % x for x in list_lines(p)]
        (self.dir / "RESULT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (self.dir / "calls.log").write_text("".join(x + "\n" for x in self.calls_log), encoding="utf-8")
        try:
            append_shared(config.paths().shared.joinpath(*STATE_TSV),
                          state_line(self.today, self.tier, outcomes, len(p.owner), code, inv_state))
        except SharedModeError as exc:
            self.err("awb kb recheck-run: %s" % exc)
        n = {v: sum(1 for o in outcomes if o.verdict == v) for v in VERDICTS}
        self.out("recheck: %d confirmed, %d refuted, %d undecided, %d for the owner; evidence %s"
                 % (n["confirmed"], n["refuted"], n["undecided"], len(p.owner), self.rel(self.dir)))


def refused_whole(o: Outcome) -> bool:
    """The key service refused every call of the entry (no answer of the cloud and no timeout: `ok` is false)."""
    return bool(o.answers) and not any(a.get("ok") for a in o.answers)


def record_refuted(entry_id: str, day: datetime.date) -> None:
    """One line `ID<TAB>DATE` for a refuted entry; the dataset build reads it (task KS)."""
    append_shared(refuted_path(), "%s\t%s\n" % (entry_id, day.isoformat()))


def requested_dates(path=None) -> dict[str, list[str]]:
    """The request dates by id, the form `kb.due` and `kb.is_due` take."""
    out: dict[str, list[str]] = {}
    for i, day, _ in requests(path):
        out.setdefault(i, []).append(day)
    return out


def request(rows, path=None) -> int:
    """Lines `ID<TAB>DATE<TAB>REASON` for (id, date, reason) rows: a recheck the refresh asks for (a release note, a
    new revision of the service description, a changed page of the docs mirror). A row whose id and reason are in
    the file already is not written again, so a second refresh of the same news keeps the first date. The reason is
    printable text on one line. The number of lines written."""
    path = path or requested_path()
    seen = {(i, r) for i, _, r in requests(path)}
    new = []
    for i, day, reason in rows:
        reason = "".join(c if " " <= c <= "~" else "?" for c in reason)[:_REASON_CHARS].strip()
        if (i, reason) in seen or not re.fullmatch(codes.KB, i):
            continue
        seen.add((i, reason))
        new.append("%s\t%s\t%s\n" % (i, day.isoformat() if hasattr(day, "isoformat") else day, reason))
    if new:
        append_shared(path, "".join(new))
    return len(new)


def dispute(kb_id: str, source: str, day: datetime.date | None = None, *, where=None,
            register_path=None) -> bool:
    """`awb kb dispute ID --source TEXT`: a project saw the fact contradicted. A request "dispute SOURCE" in
    requested.tsv (the next weekly run takes the entry, before every other reason) and the line disputed in the check
    history. The source names the project and the tenant by code ("live read on CUST-XXXX tenant, tcp-XXXX, DATE")
    and goes through the text checks of `kb add`. True when the request is new. Raises KBError or Refused."""
    from awb import factstats

    day = day or datetime.date.today()
    e = kb.get(kb_id, where)
    if e.is_retired:
        raise kb.KBError("%s is retired (retired %s); a retired entry is not checked again" % (e.id, e.retired))
    source = kb._one_line_field(source, "the source")
    problems = kb.text_problems("the source", source, kb.register_of(register_path), language=False)
    if problems:
        raise kb.Refused(problems)
    n = request([(e.id, day, "dispute %s" % source)])
    factstats.record_quietly([factstats.Check(e.id, day.isoformat(), "disputed", e.grade, "dispute")])
    return bool(n)


def dispute_main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb kb dispute", description="Report that a project saw a fact contradicted: the next weekly "
                                                       "recheck takes it first.")
    ap.add_argument("--source", required=True,
                    help='where it was seen, by code: "live read on CUST-XXXX tenant, tcp-XXXX, DATE"')
    ap.add_argument("id")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_STOPPED
    if not re.fullmatch(codes.KB, args.id):
        print("awb kb dispute: an id reads like KB-Q7M4", file=sys.stderr)
        return EXIT_STOPPED
    try:
        new = dispute(args.id, args.source)
    except kb.Refused as ref:
        print("awb kb dispute: refused: %s" % "; ".join(ref.reasons), file=sys.stderr)
        return 1
    except (kb.KBError, SharedModeError) as exc:
        print("awb kb dispute: %s" % exc, file=sys.stderr)
        return EXIT_STOPPED
    print("disputed %s: %s" % (args.id, "the next weekly recheck takes it first" if new else
                                "the same dispute is open already"))
    return EXIT_OK


def run(tier: str, ids, project: str | None, tenant: str | None, *, dry_run: bool = False, send=None,
        clock=time.monotonic, sleep=time.sleep, now=None, where=None, out=print, err=None,
        cap_minutes: int | None = None) -> int:
    from awb import config
    from awb.tcp import lab, sweep

    err = err or (lambda line: print(line, file=sys.stderr))
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        if tier not in TIERS:
            raise RecheckError("the tier is read or write; a decision tier stays the owner's")
        if cap_minutes is not None and (isinstance(cap_minutes, bool) or not isinstance(cap_minutes, int)
                                        or not 1 <= cap_minutes <= lab.MAX_LIFETIME):
            raise RecheckError("--cap-minutes takes 1 to %d minutes" % lab.MAX_LIFETIME)
        for i in ids:
            if not re.fullmatch(codes.KB, i):
                raise RecheckError("an id reads like KB-Q7M4")
        p = pick(tier, ids, where=where, today=now.date())
        if dry_run:
            paths = read_only_paths([e for e in p.run if tier == "write"] + p.owner + p.no_block)
            for line in dry_run_lines(p, tier, paths):
                out(line)
            counts = reason_counts(p)
            if counts:
                out("queue by reason: %s" % ", ".join("%s %d" % kv for kv in sorted(counts.items())))
            if not ids:
                try:
                    append_shared(config.paths().shared.joinpath(*QUEUE_TSV),
                                  "%s\t%s\t%d\n" % (now.date().isoformat(), tier, len(p.owner)))
                except (RecheckError, OSError):
                    pass                      # the board then keeps the count of the newest run
            return EXIT_OK
        project = service_project(project)
        tenant = tenant or tenantname.stored(config.host_conf().get("recheck_tenant"))
        if not re.match(r"^[a-z][a-z0-9-]{1,30}$", tenant or ""):
            raise RecheckError("a run needs --tenant or recheck_tenant in the host file: a tenant alias reads like "
                               "test-1")
        folder = lab.project_folder(project)
        handles = sweep.Handles(sweep.handles_path(config.paths()))
    except (RecheckError, kb.KBError, lab.LabError, sweep.SweepError) as e:
        err("awb kb recheck-run: %s" % e)
        return EXIT_STOPPED
    job = Recheck(tier, project, tenant, folder, handles, send=send, clock=clock, sleep=sleep, now=now, where=where,
                  out=out, err=err, cap_minutes=cap_minutes)
    # The key service takes a call of the work user only from the folder of the project it names (its key token is read
    # from the working folder), and the timer starts in the home folder: the run goes into the project folder itself.
    try:
        with contextlib.chdir(folder):
            return job.execute(p)
    except (FileNotFoundError, NotADirectoryError, PermissionError) as e:
        if e.filename is None or Path(e.filename) != folder:
            raise
        err("awb kb recheck-run: the folder of %s cannot be entered" % project)
        return EXIT_STOPPED


TRY_DIR = "recheck-try"
"""The folder of a try run's evidence inside the session scratch folder (awb/labclient.py SCRATCH) without --out."""


def try_block(text: str) -> tuple[tuple[str, str], ...]:
    """The check block a try run takes instead of the entry's own (--block): the lines `kb how` reads, through the
    same form and field checks. RecheckError names what is wrong, never a value."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[0].strip() == kb.CHECK_SEPARATOR:
        lines = lines[1:]
    try:
        check = kb.parse_block(lines, "the check block")
    except kb.KBError as exc:
        raise RecheckError(str(exc))
    problems = kb.block_problems(check)
    if problems:
        raise RecheckError("; ".join(problems))
    return check


def try_run(ids, project: str | None, tenant: str | None, *, out_dir: Path | None = None,
            block_text: str | None = None, send=None, now=None, where=None, out=print, err=None) -> int:
    """`awb kb recheck-run --try --id ID...`: the read tier of the named entries now, due or not, by `check_read` and
    `read_verdict`, the code and the rules of the weekly run. It prints the verdict and the three test lines of each
    entry and writes nothing back: no kb change, no line in state.tsv or refuted.tsv, no handle saved. The evidence
    (RESULT.md, calls.log, one file per entry) goes to --out, else the session scratch folder. With --block FILE (one
    id) the block of the file is tried instead of the entry's own, so a session proves a block before `kb how`
    attaches it. An entry without a read block is listed and not called. Exit 0 the run went through, 2 refused."""
    from awb import config
    from awb.labclient import SCRATCH
    from awb.tcp import sweep

    err = err or (lambda line: print(line, file=sys.stderr))
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        if not ids:
            raise RecheckError("a try run names its entries with --id")
        for i in ids:
            if not re.fullmatch(codes.KB, i):
                raise RecheckError("an id reads like KB-Q7M4")
        if block_text is not None and len(set(ids)) != 1:
            raise RecheckError("--block goes with exactly one --id")
        entries = [kb.get(i, where) for i in dict.fromkeys(ids)]
        if block_text is not None:
            import dataclasses

            entries = [dataclasses.replace(entries[0], check=try_block(block_text))]
        project = service_project(project)
        tenant = tenant or tenantname.stored(config.host_conf().get("recheck_tenant"))
        if not re.match(r"^[a-z][a-z0-9-]{1,30}$", tenant or ""):
            raise RecheckError("a run needs --tenant or recheck_tenant in the host file: a tenant alias reads like "
                               "test-1")
        base = Path(out_dir) if out_dir else Path(SCRATCH % os.getuid()) / TRY_DIR
        base.mkdir(parents=True, exist_ok=True)
        handles = sweep.Handles(sweep.handles_path(config.paths()))
    except (RecheckError, kb.KBError, sweep.SweepError, OSError) as e:
        err("awb kb recheck-run --try: %s" % (e if not isinstance(e, OSError) else "the evidence folder cannot be "
                                                                                   "written"))
        return EXIT_STOPPED
    job = Recheck("read", project, tenant, base, handles, send=send, now=now, where=where, out=out, err=err)
    job.dir = evidence_dir(base, job.today)
    lines = ["# Try run %s, tier read" % job.today.isoformat(), "",
             "- project %s, tenant %s; nothing written back" % (project, tenant), ""]
    for e in entries:
        b = e.block
        if b.get("tier") != "read" or b.get("needs", "none") != "none":
            said = "no read block (tier %s)" % (b.get("tier") or "none, no block")
            out("%s: not tried, %s" % (e.id, said))
            lines.append("- %s: not tried, %s" % (e.id, said))
            continue
        o = job.check_read(e)
        out("%s: %s (%s)" % (e.id, o.verdict, o.why))
        tests = test_lines(b, o.answers)
        for t in tests:
            out("  " + t)
        lines += ["- %s: %s (%s); %s" % (e.id, o.verdict, o.why, o.file)] + ["  - " + t for t in tests]
    (job.dir / "RESULT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (job.dir / "calls.log").write_text("".join(x + "\n" for x in job.calls_log), encoding="utf-8")
    out("recheck try: evidence %s" % job.dir)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb kb recheck-run",
                    description="Check expired entries again by their check block and write the result back.")
    ap.add_argument("--tier", choices=TIERS, default="read")
    ap.add_argument("--id", action="append", default=[], dest="ids", metavar="KB-XXXX")
    ap.add_argument("--project", default=None)
    ap.add_argument("--tenant")
    ap.add_argument("--cap-minutes", type=int, default=None, metavar="N",
                    help="cut every recipe of a write run to N minutes (1 to 120); default: each recipe's own guard")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--try", action="store_true", dest="trial",
                    help="run the read tier of the --id entries now, due or not, and write nothing back")
    ap.add_argument("--out", type=Path, default=None, help="--try: the folder of the evidence")
    ap.add_argument("--block", default=None, metavar="FILE",
                    help="--try: try this check block (a file, - for standard input) instead of the entry's own")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_STOPPED
    try:
        args.tenant = tenantname.canonical(args.tenant)
    except tenantname.OldNameRefused as err:
        print("awb kb recheck-run: %s" % err, file=sys.stderr)
        return EXIT_STOPPED
    if args.trial:
        if args.tier != "read" or args.dry_run:
            print("awb kb recheck-run --try: a try run is the read tier and makes its calls", file=sys.stderr)
            return EXIT_STOPPED
        block = None
        if args.block is not None:
            try:
                block = sys.stdin.read() if args.block == "-" else Path(args.block).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                print("awb kb recheck-run --try: the block file cannot be read", file=sys.stderr)
                return EXIT_STOPPED
        return try_run(args.ids, args.project, args.tenant, out_dir=args.out, block_text=block)
    if args.out is not None or args.block is not None:
        print("awb kb recheck-run: --out and --block go with --try", file=sys.stderr)
        return EXIT_STOPPED
    return run(args.tier, args.ids, args.project, args.tenant, dry_run=args.dry_run, cap_minutes=args.cap_minutes)


if __name__ == "__main__":
    sys.exit(main())
