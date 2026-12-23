"""The summary of what a project holds, for the project pages (console gaps 6 and 9 of 2026-11-28).

The owner's timer writes `<shared>/owner-waits/holds.json` (awb/tcp/ownerextra.py: `holds`, `write_holds`): per
project code the bucket grants it holds (tenant, bucket), its kept buckets (names) and its open lab run (id, tenant,
started, last call, calls, live creates, kept and, when its session reported it, the progress: step N of M and
the next check). The grants, the kept list and the run records live on the vault
side, which the console data service cannot read; this file is what it reads. Codes, bucket names, counts and times
only. Standard library and awb.codes only."""
from __future__ import annotations

import datetime as dt
import json
import os
import pwd
import re
import stat
from pathlib import Path

from awb import codes

HOLDS_DIR = "owner-waits"            # awb.ownerwaits.SHARED_DIR: seal/setup.sh makes it (the work group reads it)
HOLDS_FILE = "holds.json"
HOLDS_MAX = 256 * 1024
HOLDS_STALE_HOURS = 3
"""A summary older than this is not a measurement: the project answer then carries no `holds`."""
NAMES_MAX = 20
RUN_KEYS = {"id", "tenant", "started", "last_call", "calls", "live_creates", "kept"}
_TENANT_RE = re.compile(codes.NOT_A_PROJECT + r"[a-z][a-z0-9-]{1,30}")
"""Every tenant alias as the tenant register takes it (awb/tcp/tenants.py): the two forms of a test tenant alone left
a run on a customer tenant out of every list (C4 of the security review of 2026-12-22)."""
_TEST_TENANT_RE = re.compile(r"(?:%s|%s)" % (codes.TENANT, codes.TENANT_OLD))
CUSTOMER_TENANT = "customer-tenant"
"""What the project pages say for a tenant that is no test tenant: readers see them, the alias is the owner's."""
_BUCKET_RE = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
_PROJECT_RE = re.compile(codes.TCP_PROJECT_WIDE)
_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_RUN_RE = re.compile(r"run-\d{8}-\d{6}-[a-z0-9]{4}")
_REGION_RE = re.compile(r"[a-z]{2}-[a-z]{2,12}(?:-[0-9a-z]{1,4})?")
_TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
NOTHING = {"bucket_grants": [], "kept_buckets": [], "lab_run": None}


def _full(rx, value) -> bool:
    return isinstance(value, str) and bool(rx.fullmatch(value))


def progress_ok(value) -> bool:
    """The progress of the open lab run as its session reported it (awb/labruns.py): {step, of, at, next} with 1 <=
    step <= of <= 99, `at` a time and `next` a time or null. Counts and times only, no text of the session."""
    return (isinstance(value, dict) and set(value) == {"step", "of", "at", "next"}
            and type(value["step"]) is int and type(value["of"]) is int and 1 <= value["step"] <= value["of"] <= 99
            and _full(_TIME_RE, value["at"]) and (value["next"] is None or _full(_TIME_RE, value["next"])))


def path(p) -> Path:
    return Path(p.shared) / HOLDS_DIR / HOLDS_FILE


def hold_ok(h) -> bool:
    run = h.get("lab_run") if isinstance(h, dict) else None
    return (isinstance(h, dict) and set(h) == set(NOTHING)
            and isinstance(h["bucket_grants"], list) and len(h["bucket_grants"]) <= NAMES_MAX
            and all(isinstance(g, dict) and set(g) == {"tenant", "bucket"} and _full(_TENANT_RE, g["tenant"])
                    and _full(_BUCKET_RE, g["bucket"]) for g in h["bucket_grants"])
            and isinstance(h["kept_buckets"], list) and len(h["kept_buckets"]) <= NAMES_MAX
            and all(_full(_BUCKET_RE, n) for n in h["kept_buckets"])
            and (run is None or (isinstance(run, dict) and set(run) - {"for_answer", "progress"} == RUN_KEYS
                                 and run.get("for_answer", True) is True
                                 and ("progress" not in run or progress_ok(run["progress"]))
                                 and _full(_RUN_RE, run["id"]) and _full(_TENANT_RE, run["tenant"])
                                 and _full(_TIME_RE, run["started"])
                                 and (run["last_call"] is None or _full(_TIME_RE, run["last_call"]))
                                 and all(type(run[k]) is int and run[k] >= 0
                                         for k in ("calls", "live_creates", "kept")))))


def written_by_work(uid: int) -> bool:
    """True for a file of the work user on a sealed host (S13): the folder belongs to that user, so a session could
    put its own summary in the place of the one of the owner's timer. Without a work user nothing is refused."""
    from awb import config

    name = config.work_user()
    if not name:
        return False
    try:
        return uid == pwd.getpwnam(name).pw_uid
    except KeyError:
        return False


def read(p, now: dt.datetime | None = None) -> dict | None:
    """{code: hold} of a summary younger than HOLDS_STALE_HOURS, every entry checked against its form (one that
    fails is left out); None when the summary is missing, a link, a file of the work user, older, of another shape or written without the
    grants (`grants_readable` is not true): not measured."""
    try:
        fd = os.open(path(p), os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or written_by_work(st.st_uid):
            return None
        raw = os.read(fd, HOLDS_MAX + 1)
    except OSError:
        return None
    finally:
        os.close(fd)
    try:
        data = json.loads(raw) if len(raw) <= HOLDS_MAX else None
        written = dt.datetime.strptime(data["written"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        projects = data["projects"]
        if data["version"] != 1 or not isinstance(projects, dict):
            return None
        if data.get("grants_readable") is not True:
            return None             # the writer could not read the grants: the summary is not a measurement
    except (ValueError, TypeError, KeyError):
        return None
    if (now or dt.datetime.now(dt.timezone.utc)) - written > dt.timedelta(hours=HOLDS_STALE_HOURS):
        return None
    return {code: h for code, h in projects.items() if _full(_PROJECT_RE, code) and hold_ok(h)}


def of(code: str, p, now: dt.datetime | None = None) -> dict | None:
    """What the project holds: its entry of the summary, nothing held when the summary does not name it, None when
    the summary is not a measurement."""
    found = read(p, now)
    if found is None:
        return None
    return found.get(code) or json.loads(json.dumps(NOTHING))
