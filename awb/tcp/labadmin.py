"""Lab runs with the admin logins of our lab tenants (task LR, his decisions of 2026-10-28 and 2026-11-20).

    keys.conf:  lab_admin = test-10491 test-10497 test-10503  the owner's line; then `awb keys unlock`
    pass:       awb/admin/<alias>/domain, user, password      the admin login of each, entered by him once

At `awb keys unlock` the key service loads the admin login of every tenant the lab_admin line names, and only of
the closed list ALLOWED (test-10491, test-10497 and test-10503): any other alias in the line refuses the unlock
(test-10498, a customer tenant, a read-only tenant). A session (the work user) then reaches these tenants with any
method on any service, IAM, STS and OBS included, through the ops `lab_run` and `lab_call` of the call socket, and
only inside an open run of its project:

    awb lab run start --tenant T [--note TEXT]     opens a run for the project (one open run per project and tenant)
    awb lab run end [--tenant T]                   deletes what the run made, newest first, and closes it
    awb lab run status                             the open runs and their leftovers

Every `lab_call` names the open run, or it is refused. The service takes the token itself (a password login at IAM:
domain scoped for iam, scoped to the region's project or to the project `scope` names for every other service, a
temporary AK/SK of the admin token for obs), keeps it in memory per tenant and scope, renews it before its expiry,
makes the call and answers it whole: status, headers and body. In the answer the password, the user and the domain
name of the login never appear ([secret], [login]); a token, a temporary AK/SK and a security token are shortened to
8 characters, "..." and the length (awb/labsecrets.py). A token or a temporary credential that an answer of the run
carried is held for the run: a later call may present its shortened form (header X-Auth-Token, or `credential` with
the shortened access key) and the service uses the whole value (the newest one when two share their shortened
form), so a script can test what a federated or assumed identity may do without ever holding it.

A create is recorded with the call that deletes it: a POST whose answer carries the id (or the name) of a new
resource (DELETE PATH/ID; ECS servers by their delete action, a VPC subnet under its VPC, a permanent access key by
its access id), and a PUT or PATCH whose path a read before it did not find (404): DELETE of the same path. A POST of
an action, a token or a search records nothing. A delete of the session that matches a recorded one marks it removed.
A create can be kept on purpose (task LK, 2026-11-09): `lab_call` with `keep` (a reason) or the action `keep` of
an open run with the recorded number or id. Only on a lab tenant and only for a project whose RESOURCES.md lists a
live row naming the tenant, or when the create names a resource listed live there (a rule of a listed security
group). A kept create keeps its record in the state kept with its reason; `end` skips it and reports it as kept,
and `awb owner status` shows it for labruns.KEPT_DAYS days. A delete of a resource listed live in RESOURCES.md (DELETE of
its id, or its id in a batch delete) is refused unless the call says `delete_listed`; when it answers 2xx or 404 the
run records it in `listed_removed`, the end reports it as removed and a kept create with that id is set to removed.
A PUT, PATCH or tag action on an existing resource is no create: the run records it in `changed` (one row per
resource, none for a resource the run made), the end never undoes it and reports it as changed, not removed by the
end, existed before (dev ask 2026-12-05-tcp-qg4v-1).
`end` runs the deletes that are left in reverse order (at most END_PASSES passes with a pause while some fail and
the time allows), reports created, removed and failed and closes the run; a second `end` tries the failed ones
again. After the delete of an RDS instance it reads the recycle bin of the project once (B-119): an instance there is
recorded and reported as recycled with the day of its retained_until, never as removed and never as live; a recycle
bin that cannot be read leaves removed with that note. The end never purges the recycle bin. A run open for more than OLD_AFTER seconds or ended with failed deletes shows in `awb owner status` (and the
08:00 mail). The records are kept by awb/labruns.py.

An old resource the project lists without its code (dev ask 2026-12-09-tcp-j5sy-1): a start with `listed` (names
that are ids of live rows of the project's RESOURCES.md) and `owner_word` records them in `listed_old` of the run; an
OBS call on such a bucket may then list, read, empty and delete it (listed_old_refusal), the delete is read again
(404) and the result kept in the record. Terraform in a run (dev ask 2026-12-09-tcp-bqxi-4) is awb/tcp/labtf.py, the
actions `credential` and `terraform` of the op `lab_run`; `end` with `check_only` answers whether the end is held.

A large file goes to or from OBS in a run through the op `lab_obs` (task LO, awb/tcp/labobs.py), a job of the key
service under the same rules: a lab call keeps MAX_BODY. `end` first stops those jobs and in each pass aborts the open
multipart uploads of the run's buckets, which a bucket delete would otherwise meet as 409 BucketNotEmpty.
A call that would open a bucket or an object to everyone (a canned ACL public-*, a grant header or an ACL body that
names everyone) is refused with PUBLIC_ACL_LINE (the owner's decision of 2026-11-24); a reader without a key gets a
time-limited link of `awb lab obs link` instead (labobs, a temporary credential of its own: link_credential).

The runs are kept owner side in <vault>/lab-runs/<run>.json (mode 600). The call log of the run is the session's:
awb/labclient.py appends every request and answer to notes/lab-runs/<run>.log of the project, shortened the same way.

A customer tenant in write mode (task TW, B-031: a read-only tenant of awb/tcp/readonly.py that the tenant_write line
of keys.conf names) takes lab runs too, for the projects granted it (awb tenant grant), with its write credential in
place of an admin login: a write login works like the admin login, a write key signs every call itself (the API
gateway's way, OBS the OBS way) and reads the project id from IAM. The end of such a run deletes only what the run
made: a PUT or PATCH outside OBS records nothing there (a read that answers 404 does not prove the path was free) and
the delete of a server keeps its elastic IP and its data disks (delete_publicip and delete_volume false). A switch
back to read-only refuses the next call of the run, its end included, until the owner switches the tenant to write
again.
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from awb import codes, labruns, labsecrets, tenantname
from awb.tcp import labdomain, projecttags
from awb import jsonlimit

SETTING = "lab_admin"
ALLOWED = ("test-10491", "test-10497", "test-10503")
"""The lab tenants, a closed list: test-10491 and test-10497 by his decision of 2026-10-28, test-10503 by his
decision of 2026-11-20 (used the same way as test-10491). test-10498 and every other tenant stay out."""
NO_GRANT = ("test-10498",)
"""Tenants that take no part in the project grants (the owner's word of 2026-11-30, ask 2026-11-30-tcp-s2z5-1): the
key store still holds their keys for the owner and the console's inventory, a session of a granted project or of
the question session gets no call, no lease and no line of the tenant list for them. A closed list."""
NO_GRANT_LINE = ("refused: %s takes no part in the project grants (the owner's word of 2026-11-30): the test tenants "
                 "of a project are " + ", ".join("tcp-" + a.split("-", 1)[1] for a in ALLOWED[:-1])
                 + " and tcp-" + ALLOWED[-1].split("-", 1)[1])
ADMIN_PREFIX = "awb/admin"
LOGIN_PARTS = ("domain", "user", "password")
METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")
OLD_AFTER = labruns.OLD_AFTER
DEFAULT_REGIONS = ("eu-de", "eu-nl")
RENEW_MARGIN = 600.0
FALLBACK_LIFE = 3600.0
CRED_SECONDS = 3600
LINK_SLACK = 300
"""The seconds a link's own temporary credential lives beyond the link (awb lab obs link)."""
END_PAUSE = 15.0
END_BUDGET = 150.0
END_PASSES = 6
CALL_TIMEOUT = 60.0
MAX_BODY = 256 * 1024
MAX_TEXT = 1024 * 1024
NOTE_MAX = 200
RUN_RE = labruns.RUN_RE
_PROJECT_RE = re.compile("^%s$" % codes.TCP_PROJECT_WIDE)
_SERVICE_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
_PATH_RE = re.compile(r"^/[A-Za-z0-9_{}.:/=~%@+-]{0,800}$")
_REGION_RE = re.compile(r"^[a-z]{2}-[a-z0-9]{2,10}$")
_SCOPE_RE = re.compile(r"^(?:[0-9a-f]{32}|[a-z]{2}-[a-z0-9]{2,10}(?:_[A-Za-z0-9_-]{1,64})?)$")
_HEADER_RE = re.compile(r"^[A-Za-z0-9-]{1,60}$")
_ID_SEG_RE = re.compile(r"^(?:[0-9a-f]{32}|[0-9a-f-]{36}|\{[a-z_]+\})$")
BLOCKED_HEADERS = frozenset({"authorization", "host", "x-security-token", "x-obs-security-token", "x-sdk-date",
                             "date", "content-length", "cookie", "x-subject-token"})
NOT_CREATE = frozenset({"tokens", "securitytokens", "action", "actions", "delete", "publish", "query", "search",
                        "detail", "batch", "count", "validate", "check", "logout", "batch-delete",
                        # the Kubernetes review calls answer a question and make nothing (ask 2026-12-18-tcp-7zmx-2)
                        "subjectaccessreviews", "selfsubjectaccessreviews", "localsubjectaccessreviews",
                        "selfsubjectrulesreviews", "tokenreviews"})
"""Last path segments of a POST that never makes a resource of its own."""

FOREIGN_TAG_LINE = ("refused: the create carries the tag awb-project of another project: a create of %s carries "
                    "awb-project=%s, leave the tag out and the key service sets it")
ECS_UNTAGGED_LINE = ("refused: this ECS create cannot carry the tag %s=%s: send the server in the body as "
                     "{\"server\": {...}} (POST /v1/{project_id}/cloudservers or /v2.1/{project_id}/servers); "
                     "nothing was sent")
NO_RUN_LINE = ("refused: no open lab run of %s on %s: start one with `awb lab run start --tenant %s` (only on his "
               "word)")
TENANT_LINE = "refused: %s is no lab tenant: lab runs reach %s only"
SETTING_LINE = ("refused: keys.conf has no lab_admin line for %s: the owner adds `lab_admin = %s` and runs awb keys "
                "unlock")
LOGIN_LINE = "refused: the admin login of %s is not loaded: the owner runs awb keys unlock"
OPEN_LINE = "refused: run %s of %s on %s is open already: awb lab run end --tenant %s first"
KEEP_TENANT_LINE = "refused: keep works on the lab tenants %s only"
KEEP_ANCHOR_LINE = ("refused: keep needs a live row in RESOURCES.md of %s on %s, or the create names a resource listed "
                    "live there")
KEEP_REASON_LINE = "refused: keep takes a reason of 3 to %d plain characters"
KEEP_ITEM_LINE = "refused: run %s records no live create %s: awb lab run status lists them"
KEEP_ENDED_LINE = "refused: %s is no ended lab run of %s on %s: awb lab run status lists the runs with leftovers"
LISTED_DELETE_LINE = ("refused: the delete names %s, listed live in RESOURCES.md of %s: give delete_listed=True "
                      "(labclient.call) and mark its row deleted after")
REASON_MAX = 200
PUBLIC_ACL_LINE = ("refused: a public ACL opens the object or bucket to everyone and the key service never sends one "
                   "(the owner's decision of 2026-11-24): give a reader a time-limited link with `awb lab obs link "
                   "BUCKET KEY [--minutes N]` (labclient.obs_link)")
_PUBLIC_WORDS = ("allusers", "everyone", "authenticatedusers")


STALE_LOGIN_LINE = "HTTP 401; the stored login may be stale: awb keys status"
DOMAIN_SERVICES = ("iam", "tms")
"""Global services: a login token for them is scoped to the domain, a key-signed call to tms names the account in
X-Domain-Id (a project token or a call without it answers 401 TMS.0003, tcp-ui5o 2026-11-20)."""
DOMAIN_READ_SERVICES = ("eps",)
"""Global services a GET may read with a domain scoped token (scope "domain"): EPS answers 401 EPS.0003 to a project
token (tcp-bj3o 2026-11-25). The token is made for the call and never kept."""
DOMAIN_SCOPE_LINE = ("refused: scope domain takes a GET to %s and the enterprise project writes of a lab run "
                     "(docs/lab-creates.md) only; the domain token is made for that call and never kept")
REGION_CLOSED_LINE = "refused: eu-nl is closed on the test tenants by the owner's rule"
_ERROR_CODE_RE = re.compile(r"^[A-Z][A-Za-z]{1,11}\.[0-9]{1,8}$")


def error_code(raw: bytes) -> str | None:
    """The error code of a JSON error answer ({"error": {"error_code": ...}}, {"error_code": ...}, {"code": ...}),
    only when it reads like TMS.0003; never its message."""
    try:
        data = jsonlimit.loads(raw[:65536]) if raw else None
    except (ValueError, RecursionError):
        return None
    for d in (data.get("error") if isinstance(data, dict) else None, data):
        if isinstance(d, dict):
            for key in ("error_code", "code"):
                v = d.get(key)
                if isinstance(v, str) and _ERROR_CODE_RE.match(v):
                    return v
    return None


def error_message(raw: bytes, limit: int = 200) -> str:
    """The short message of a JSON error answer ({"error": {"message"}}, {"error_msg"}), at most `limit` characters,
    printable, through the secret mask: IAM's generic text, so a project sees why (ask 2026-12-10-tcp-bqxi-14)."""
    try:
        data = jsonlimit.loads(raw[:65536]) if raw else None
    except (ValueError, RecursionError):
        return ""
    for d in (data.get("error") if isinstance(data, dict) else None, data):
        if isinstance(d, dict):
            for key in ("error_msg", "message"):
                v = d.get(key)
                if isinstance(v, str) and v.strip():
                    text = re.sub(r"[^\x20-\x7e]", "?", " ".join(v.split()))[:limit]
                    return labsecrets.shorten(text)[0][:limit]
    return ""


def stale_line(raw: bytes = b"") -> str:
    """The line of a 401 of a call: the HTTP status and the service's error code (HTTP 401 TMS.0003; ...)."""
    code = error_code(raw)
    return STALE_LOGIN_LINE.replace("HTTP 401", "HTTP 401 " + code, 1) if code else STALE_LOGIN_LINE


class LabAdminError(Exception):
    """A step of a lab run that cannot run. The message names aliases, codes, run ids and HTTP codes, never a
    value."""


class TokenRefused(LabAdminError):
    """IAM refused a temporary key: `status` and `code` of its answer (dev ask 2026-12-10-tcp-bqxi-14)."""

    def __init__(self, line: str, status: int, code: str | None):
        super().__init__(line)
        self.status, self.code = status, code


# --------------------------------------------------------------------------- the line of keys.conf


def allowed(alias) -> bool:
    """True for a lab tenant of ALLOWED by either name: tcp-10491 is test-10491 (tenants.twin)."""
    from awb.tcp import tenants

    return isinstance(alias, str) and (alias in ALLOWED or tenants.twin(alias) in ALLOWED)


def no_grant(alias) -> bool:
    """True for a tenant of NO_GRANT by either name (tcp-NNNNN or test-NNNNN)."""
    from awb.tcp import tenants

    return isinstance(alias, str) and (alias in NO_GRANT or tenants.twin(alias) in NO_GRANT)


def parse(value: str) -> list[str] | None:
    """The aliases of the lab_admin line (separated by blanks or commas), or None when one is not allowed."""
    found = [a for a in re.split(r"[\s,]+", value.strip()) if a]
    if len(set(found)) != len(found) or not all(allowed(a) for a in found):
        return None
    return found


def of_settings(settings: dict) -> list[str]:
    value = settings.get(SETTING) if isinstance(settings, dict) else None
    return (parse(str(value)) or []) if value is not None else []


def load_logins(aliases: list[str], reader) -> dict[str, dict]:
    """{alias: {domain, user, password}} from the entries awb/admin/<alias>/<part>; `reader` takes the entry below
    awb/admin. A missing part refuses by its entry name, never its value."""
    out = {}
    for alias in aliases:
        login = {}
        for part in LOGIN_PARTS:
            try:
                login[part] = reader("%s/%s" % (alias, part))
            except Exception:
                raise LabAdminError("the admin login of %s lacks %s/%s/%s in pass" % (alias, ADMIN_PREFIX, alias, part)) \
                    from None
        out[alias] = login
    return out


def only_allowed(tenants: dict, settings: dict, readonly_aliases=()) -> dict:
    """The tenants with an admin login kept only for an alias of the lab_admin line that is no read-only tenant."""
    keep = set(of_settings(settings)) - set(readonly_aliases)
    out = {}
    for alias, t in tenants.items():
        if isinstance(t, dict) and "admin" in t and alias not in keep:
            t = {k: v for k, v in t.items() if k != "admin"}
        out[alias] = t
    return out


# --------------------------------------------------------------------------- tokens and held values (memory)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _expiry(text) -> float:
    if isinstance(text, str):
        try:
            when = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if when.tzinfo is not None:
                return when.timestamp() - time.time()
        except ValueError:
            pass
    return FALLBACK_LIFE


class State:
    """The admin tokens and temporary credentials by (alias, scope), and the values each run's answers carried, in
    memory only; never handed over in a reload, forgotten at lock, load and stop."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.RLock()
        self.tokens: dict[tuple[str, str], tuple[object, dict, float]] = {}
        self.held: dict[str, dict[str, tuple[str, object]]] = {}

    def get(self, key: tuple[str, str], make):
        with self.lock:
            got = self.tokens.get(key)
            if got and got[2] - self.clock() > RENEW_MARGIN:
                return got[0], got[1]
            value, info, life = make()
            self.tokens[key] = (value, info, self.clock() + max(0.0, life))
            return value, info

    def drop(self, key: tuple[str, str]) -> None:
        with self.lock:
            self.tokens.pop(key, None)

    def left(self, key: tuple[str, str]) -> float:
        """The seconds a held token or credential has left, 0 when none is held."""
        with self.lock:
            got = self.tokens.get(key)
            return max(0.0, got[2] - self.clock()) if got else 0.0

    def hold(self, run: str, kind: str, full, shown: str) -> None:
        with self.lock:
            self.held.setdefault(run, {})[shown] = (kind, full)

    def find(self, run: str, kind: str, shown) -> object | None:
        with self.lock:
            got = self.held.get(run, {}).get(shown) if isinstance(shown, str) else None
            return got[1] if got and got[0] == kind else None

    def forget(self, run: str) -> None:
        with self.lock:
            self.held.pop(run, None)

    def clear(self) -> None:
        with self.lock:
            self.tokens = {}
            self.held = {}

    def values(self) -> list[str]:
        """Every token, key and security token held, for the masks of every answer of the service."""
        out: list[str] = []
        with self.lock:
            items = [v for v, _, _ in self.tokens.values()] + [v for h in self.held.values() for _, v in h.values()]
        for v in items:
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, (tuple, list)):
                out.extend(x for x in v if isinstance(x, str))
        return [v for v in out if v]


def iam_base(region: str, endpoint: str | None) -> str:
    return endpoint.rstrip("/") if endpoint else "https://iam.%s.otc.t-systems.com" % region


def _http(method: str, url: str, headers: dict, data: bytes | None, timeout: float = CALL_TIMEOUT
          ) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read(16 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as err:
        try:
            raw = err.read(16 * 1024 * 1024 + 1)
        except OSError:
            raw = b""
        return err.code, dict(err.headers or {}), raw
    except (urllib.error.URLError, OSError) as err:
        raise LabAdminError("no answer from %s (%s)" % (urllib.parse.urlsplit(url).netloc.split(".")[0] or "the API",
                                                        type(err).__name__)) from None


def fetch_token(login: dict, region: str, scope: str, endpoint: str | None = None) -> tuple[str, dict, float]:
    """(token, {project_id, domain_id}, seconds) of a password login: `scope` "domain", a project name or a project
    id. The password goes into the body of this one request only; an error names the status and the IAM code."""
    from awb.tcp import readonly

    if scope == "domain":
        sc = {"domain": {"name": login["domain"]}}
    elif re.match(r"^[0-9a-f]{32}$", scope):
        sc = {"project": {"id": scope}}
    else:
        sc = {"project": {"name": scope, "domain": {"name": login["domain"]}}}
    body = {"auth": {"identity": {"methods": ["password"], "password": {"user": {
        "name": login["user"], "password": login["password"], "domain": {"name": login["domain"]}}}}, "scope": sc}}
    data = json.dumps(body).encode("utf-8")
    body = None
    status, headers, raw = _http("POST", iam_base(region, endpoint) + "/v3/auth/tokens?nocatalog=true",
                                 {"Content-Type": "application/json;charset=utf8"}, data, timeout=30.0)
    data = None
    try:
        parsed = jsonlimit.loads(raw) if raw else {}
    except ValueError:
        parsed = {}
    parsed = parsed if isinstance(parsed, dict) else {}
    token = {k.lower(): v for k, v in headers.items()}.get("x-subject-token", "")
    tok = parsed.get("token") if isinstance(parsed.get("token"), dict) else None
    if status == 401:
        raise LabAdminError(STALE_LOGIN_LINE)
    if status != 201 or not token or tok is None:
        raise LabAdminError(readonly.refusal(status, parsed, raw or b""))
    project = tok.get("project") if isinstance(tok.get("project"), dict) else {}
    domain = tok.get("domain") if isinstance(tok.get("domain"), dict) else (project.get("domain") or {})
    info = {"project_id": project.get("id") if isinstance(project.get("id"), str) else None,
            "domain_id": domain.get("id") if isinstance(domain.get("id"), str) else None}
    return token, info, _expiry(tok.get("expires_at"))


# --------------------------------------------------------------------------- the runs (owner side, on disk)

# the records live in the core module awb/labruns.py, which the owner status reads too
runs_dir, save, load_runs, open_run = labruns.runs_dir, labruns.save, labruns.load_runs, labruns.open_run
load_kept, save_kept = labruns.load_kept, labruns.save_kept
leftovers, new_id, attention = labruns.leftovers, labruns.new_id, labruns.attention
unproven = labruns.unproven


# --------------------------------------------------------------------------- what a call creates


def _label(service: str, segs: list[str], put: bool) -> str:
    if service == "obs":
        return "obs bucket" if len(segs) == 1 else "obs object"
    words = [s for s in (segs[:-1] if put and len(segs) > 1 else segs) if not _ID_SEG_RE.match(s)]
    return "%s %s" % (service, words[-1] if words else "resource")


ID_KEYS = ("id", "log_group_id", "log_stream_id")
"""The keys of an answer that hold the id of a new resource, for every service (LTS answers log_group_id and
log_stream_id)."""
SERVICE_ID_KEYS = {"ces": ("alarm_id",), "smn": ("topic_urn", "subscription_urn"), "dcs": ("instance_id",)}
"""The id keys only their own service answers: CES alarm_id, SMN topic_urn and subscription_urn, DCS instance_id
(docs/lab-creates.md lists every create). A key counts for its service alone, so no answer of another service that
happens to name an instance is taken for a create."""
LIST_CREATES = {("waf", "instance"), ("dcs", "instances")}
"""(service family, last path segment) of the creates that answer a list of what they made ({"instances": [{"id":
...}]}: the dedicated WAF and DCS v2). A list answer of any other POST is no record: it may be a query sent as a
POST, and a record would have the end delete what the run never made."""
SERVICE_FAMILY = {"premium-waf": "waf"}
"""Endpoints that serve the API of another service name: the dedicated WAF answers on premium-waf as well as on waf
(ask 2026-12-04-tcp-s2z5-2: two engines made through premium-waf were "not recorded" and stayed after the end). The
rules of the family hold for both; the record keeps the endpoint the create used, so the end deletes through it."""


def family(service: str) -> str:
    return SERVICE_FAMILY.get(service, service)
JOB_SERVICES = {"ecs": ("ecs cloudservers", "server_id"), "evs": ("evs cloudvolumes", "volume_id"),
                "ims": ("ims images", "image_id")}
"""The services whose create may answer a job and no id: the label of what the job makes and the key of its id in
the job answer (GET /v1/{project_id}/jobs/{job_id}: entities or the entities of its sub_jobs). The end of the run
reads the job and deletes what it names; a job it cannot read stays a "not recorded" leftover."""
IMS_JOB_PATHS = ("/v2/cloudimages/action", "/v2/cloudimages/quickimport/action", "/v1/cloudimages/wholeimages/action",
                 "/v1/cloudimages/dataimages/action")
"""The image creates that end in `action` and answer a job."""
CLUSTER_DELETE_QUERY = {k: "true" for k in ("delete_evs", "delete_eni", "delete_net", "delete_obs", "delete_sfs",
                                            "delete_efs")}
"""The delete of a CCE cluster the run made takes what the cluster made with it (the disks of its volumes, the
network interfaces, the load balancers of its services, buckets and file systems): each flag defaults to false."""
CLUSTER_HEADER = "x-cluster-id"
"""A Kubernetes call through the CCE endpoint names its cluster in this header (ask 2026-11-30-tcp-xjg4-3)."""
_JOB_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_PLAIN_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def _id_value(obj: dict, service: str | None = None):
    return next((obj[k] for k in ID_KEYS + SERVICE_ID_KEYS.get(family(service or ""), ())
                 if isinstance(obj.get(k), (str, int))), None)


def _plain(value) -> str | None:
    return str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) and _PLAIN_ID_RE.match(
        str(value)) else None


def _new_id(data, service: str | None = None) -> tuple[str | None, str | None]:
    """(id, name) of the new resource in an answer: top level or under its one key ({"user": {"id": ...}})."""
    if not isinstance(data, dict):
        return None, None
    inner = data
    if _id_value(data, service) is None:
        dicts = [v for v in data.values() if isinstance(v, dict)]
        inner = dicts[0] if len(dicts) == 1 else {}
    rid, name = _id_value(inner, service), inner.get("name")
    rid = str(rid) if isinstance(rid, (str, int)) and str(rid) and re.match(r"^[A-Za-z0-9_.:-]{1,128}$", str(rid)) \
        else None
    name = name if isinstance(name, str) and re.match(r"^[A-Za-z0-9_.-]{1,128}$", name) else None
    return rid, name


def _new_ids(data, service: str | None = None) -> list[tuple[str, str | None]]:
    """(id, name) of each new resource of an answer that lists them under its one list ({"instances": [{"id": ...,
    "name": ...}]}, the dedicated WAF and DCS v2); [] for any other shape or when one row has no id."""
    if not isinstance(data, dict):
        return []
    lists = [v for v in data.values() if isinstance(v, list) and v]
    if len(lists) != 1 or not all(isinstance(row, dict) for row in lists[0]):
        return []
    out = []
    for row in lists[0]:
        rid = _plain(_id_value(row, service))
        if rid is None:
            return []
        name = next((row[k] for k in ("name", "instance_name") if isinstance(row.get(k), str)
                     and re.match(r"^[A-Za-z0-9_.-]{1,128}$", row[k])), None)
        out.append((rid, name))
    return out


def _header(headers, name: str) -> str | None:
    return next((v for k, v in (headers or {}).items() if isinstance(k, str) and k.lower() == name
                 and isinstance(v, str)), None)


def _job(data) -> str | None:
    job = data.get("job_id") if isinstance(data, dict) else None
    return job if isinstance(job, str) and _JOB_RE.match(job) else None


def _async(data) -> bool:
    """True when an answer names a job (`job_id`, any form): what it asked for runs in the background."""
    return isinstance(data, dict) and data.get("job_id") not in (None, "")


def _below_a_resource(segs: list[str]) -> bool:
    """True for a POST below one resource (/v1/PID/cloudservers/ID/attachvolume): the segment before the last is an
    id and not the project id of the path (its second segment)."""
    return len(segs) >= 4 and bool(_RID_RE.match(segs[-2]))


def _job_entry(service: str, base: str, job: str, region: str, customer: bool) -> dict:
    """A create that answered a job and no id: recorded as not recorded yet with its job; the end of the run reads
    the job (`_resolve_jobs`) and deletes what it made."""
    label = JOB_SERVICES[service][0]
    segs = _segs(base)
    return {"label": label, "name": base[:128], "state": "unrecorded",
            "job": {"service": service, "id": job, "path": "/v1/%s/jobs/%s" % (segs[1] if len(segs) > 1 and
                                                                                 _PROJECT_ID_RE.match(segs[1])
                                                                                 else "{project_id}", job),
                    "customer": bool(customer)},
            "delete": {"method": "POST", "service": service, "path": base, "region": region}}


def job_deletes(service: str, project_id: str, rid: str, customer: bool) -> dict:
    """The delete of what a job of `service` made, by its id."""
    if service == "ecs":
        return {"method": "POST", "service": "ecs", "path": "/v1/%s/cloudservers/delete" % project_id,
                "body": {"servers": [{"id": rid}], "delete_publicip": not customer, "delete_volume": not customer}}
    if service == "evs":
        return {"method": "DELETE", "service": "evs", "path": "/v2/%s/cloudvolumes/%s" % (project_id, rid)}
    return {"method": "DELETE", "service": "ims", "path": "/v2/images/%s" % rid}


def job_ids(service: str, data) -> list[str]:
    """The ids a job answer names for `service`: in its entities or in the entities of its sub_jobs."""
    key = JOB_SERVICES[service][1]
    ent = data.get("entities") if isinstance(data, dict) else None
    rows = [ent] + [j.get("entities") for k in ("sub_jobs", "sub_jobs_result") for j in (ent.get(k) or [])
                    if isinstance(j, dict)] if isinstance(ent, dict) else []
    out = []
    for row in rows:
        rid = row.get(key) if isinstance(row, dict) else None
        if isinstance(rid, str) and _RID_RE.match(rid) and rid not in out:
            out.append(rid)
    return out


def _route_adds(body) -> list[str]:
    """The destinations a PUT of a route table adds ({"routetable": {"routes": {"add": [{"destination": ...}]}}})."""
    table = body.get("routetable") if isinstance(body, dict) else None
    routes = table.get("routes") if isinstance(table, dict) else None
    add = routes.get("add") if isinstance(routes, dict) else None
    out = [r.get("destination") for r in add if isinstance(r, dict)] if isinstance(add, list) else []
    return [d for d in out if isinstance(d, str) and re.match(r"^[0-9A-Fa-f.:/]{3,64}$", d)]


KMS_PENDING_DAYS = "7"
"""The days a key of the run waits in pending deletion: the shortest KMS allows."""
KMS_PENDING_STATE = "4"
"""key_state of a key in pending deletion (describe-key): the end counts it as gone."""


def kms_delete(project_id: str, key_id: str, service: str = "kms") -> dict:
    """The end's delete of a KMS key: schedule its deletion; the read after it is describe-key (a POST)."""
    return {"method": "POST", "service": service, "path": "/v1.0/%s/kms/schedule-key-deletion" % project_id,
            "body": {"key_id": key_id, "pending_days": KMS_PENDING_DAYS}, "check": "kms",
            "read": {"path": "/v1.0/%s/kms/describe-key" % project_id}}


def _kms_gone(raw: bytes) -> bool:
    try:
        info = jsonlimit.loads(raw or b"{}").get("key_info")
    except (ValueError, AttributeError):
        return False
    return isinstance(info, dict) and str(info.get("key_state")) == KMS_PENDING_STATE


NAMED_IDS = {("as", "scaling_group"): "scaling_group_id", ("as", "scaling_policy"): "scaling_policy_id",
             ("as", "scaling_configuration"): "scaling_configuration_id", ("dms", "instances"): "instance_id",
             ("functiongraph", "functions"): "func_urn", ("dli", "enhanced-connections"): "connection_id",
             ("dli", "elastic-resource-pools"): "elastic_resource_pool_name"}
"""(service family, last path segment) of the creates that answer their id under a key of their own (record sweep of
2026-12-22 over the public API reference: each was a 200 without `id`, so the run recorded nothing and the end left
the resource, as it did with the DLI queue on 2026-12-05). The key counts for its collection alone. Each is deleted
with `DELETE {create path}/{id}`; DMS and the v2 policy of Auto Scaling delete at another path (see `creates`)."""
_PROJECT_AFTER = frozenset({"projects", "kafka", "rabbitmq", "rocketmq", "reliability"})
"""Path words that stand between the version and the project id (/api/v3/projects/{project_id}, DMS
/v2/{engine}/{project_id})."""
_NAMED_KEY_ENDS = ("_id", "_urn", "_name")
_VERSION_RE = re.compile(r"^v\d", re.I)


def _project_at(segs: list[str]) -> int | None:
    """The index of the project id of a path: its second segment, or the one after `projects` or a DMS engine."""
    for i in (1, 2, 3):
        if i < len(segs) and _PROJECT_ID_RE.match(segs[i]) and (
                i == 1 or segs[i - 1].lower() in _PROJECT_AFTER
                or (i == 2 and _VERSION_RE.match(segs[1]) and not _VERSION_RE.match(segs[0]))):
            return i            # the last form is /autoscaling-api/v1/{project_id}
    return None


def _ids_above(segs: list[str]) -> list[int]:
    """The indexes of the platform ids of a path before its last segment, the project id left out."""
    project = _project_at(segs)
    return [i for i, s in enumerate(segs[:-1]) if i != project and i > 0
            and (_RID_RE.match(s) or _RDS_ID_RE.match(s))]


def setting_of(segs: list[str]) -> int | None:
    """The index of the platform id a path lies below, when its last segment is no id: a path like
    /v3/{project_id}/instances/{id}/name sets a part of the resource {id} and names no resource of its own. None
    when the path holds no platform id besides its project id."""
    if not segs or _RID_RE.match(segs[-1]) or _RDS_ID_RE.match(segs[-1]):
        return None
    found = _ids_above(segs)
    return found[-1] if found else None


def named_after(last: str, data) -> str | None:
    """The key of an answer that is named after the collection of the create: `scaling_group_id` of POST
    .../scaling_group, `group_id` of .../resource-groups, `template_id` of .../alarm-templates. Top level or under
    the one object of the answer. Such a key says that the call made something, whatever the service."""
    stem = re.sub(r"[^a-z0-9]+", "_", last.lower()).strip("_")
    stems = {stem, stem[:-1] if stem.endswith("s") else stem}
    if not isinstance(data, dict) or not stem:
        return None
    inner = [v for v in data.values() if isinstance(v, dict)]
    for obj in [data] + (inner if len(inner) == 1 else []):
        for key, value in obj.items():
            if not isinstance(key, str) or isinstance(value, bool) or not isinstance(value, (str, int)):
                continue
            for end in _NAMED_KEY_ENDS:
                word = key[:-len(end)].lower() if key.lower().endswith(end) else ""
                if word and any(s == word or s.endswith("_" + word) for s in stems):
                    return key
    return None


def _sent(body, depth: int = 0) -> set[str]:
    """Every string and number a request body holds, as text: what the caller knew before the call."""
    if isinstance(body, bool) or body is None or depth > 6:
        return set()
    if isinstance(body, (str, int)):
        return {str(body)}
    if isinstance(body, dict):
        body = list(body.values())
    if isinstance(body, (list, tuple)):
        return set().union(*(_sent(v, depth + 1) for v in body[:200])) if body else set()
    return set()


def made_by_the_call(last: str, data, body) -> bool:
    """True when the answer holds a key named after the collection (named_after) whose value the request did not
    send. A value the caller sent names a resource that was there: `POST kms .../kms/describe-key {"key_id": X}`
    answers `{"key_info": {"key_id": X}}` and reads a key, as enable-key and disable-key switch one (bug hunt of
    2026-12-23: the read was recorded as a create that nothing can delete and the run ended red)."""
    key = named_after(last, data)
    if key is None:
        return False
    holders = [data] + [v for v in data.values() if isinstance(v, dict)]
    value = next((h[key] for h in holders if key in h), None)
    return str(value) not in _sent(body)


def creates(method: str, service: str, path: str, query: dict, status: int, data, region: str,
            absent: bool = False, customer: bool = False, headers: dict | None = None, body=None) -> list[dict]:
    """The resources a call of the run made, each with the call that deletes it ([] for none). `path` is the
    expanded path; `absent` says that a read of the path before a PUT or PATCH answered 404. On a `customer` tenant
    (TW) a PUT or PATCH outside OBS makes no record and a server's delete keeps its elastic IP and data disks: the
    end of the run deletes nothing the run did not make. `headers` are the extra headers of the call (the cluster of
    a Kubernetes call), `body` its body (the routes a PUT adds). docs/lab-creates.md is the table of what is
    recorded; a create whose id is not found is recorded as "unrecorded" and the end names it, never silent."""
    if not 200 <= status < 300:
        return []
    domain_write = labdomain.kind(method, service, path) if not customer else None
    if domain_write is not None:
        return labdomain.entries(domain_write, path, data, body, region)
    segs = [s for s in path.strip("/").split("/") if s]
    if method == "PUT" and service == "vpc" and not customer and len(segs) == 4 and segs[0] == "v1" \
            and segs[2] == "routetables" and _route_adds(body):
        # a route added to a table that is there (the default table of a VPC; the known gap next to ask
        # 2026-11-28-tcp-j5sy-3): the end takes the same destinations out again
        adds = _route_adds(body)
        return [{"label": "vpc routes", "name": ("%s:%s" % (segs[3], ",".join(adds)))[:128],
                 "delete": {"method": "PUT", "service": "vpc", "path": path, "region": region, "check": "routes",
                            "body": {"routetable": {"routes": {"del": [{"destination": d} for d in adds]}}}}}]
    if method in ("PUT", "PATCH"):
        if not absent or not segs or (customer and service != "obs") or (service, segs[-1].lower()) in UPLOADS:
            return []
        if service not in ("obs", "iam") and (_RID_RE.match(segs[-1]) or setting_of(segs) is not None
                                              or segs[-1].lower() in NOT_CREATE or segs[-1].lower() in ACTION_SEGS):
            # a PUT below a platform id sets a part of the resource that is there (PUT rds
            # /v3/{project_id}/instances/{id}/name, PUT ecs .../servers/{id}/metadata): the read before it answers
            # 404 because the path is no read route, and the end must not count it as created or send a DELETE to
            # it (record sweep of 2026-12-22, the class of the subnet rename). So does a PUT that ends in `action`.
            # a PUT to a platform id changes what is there: the platform gives the id, a call never chooses it. The
            # read before a rename of a subnet (PUT /v1/{project_id}/vpcs/{vpc_id}/subnets/{id}) answers 404 because
            # VPC reads a subnet at /v1/{project_id}/subnets/{id} (tcp-qg4v ask 2026-12-05-1: "created 1, kept").
            # Not IAM: a grant or a membership is made by a PUT that ends in the id of a role or a user that is
            # there (PUT /v3/domains/{id}/groups/{id}/roles/{id}, PUT /v3/groups/{id}/users/{id}); the read before
            # it answers 404 while it is not granted, and the end takes it back with the DELETE of the same path
            # (review of 2026-12-06, L2)
            return []
        return [{"label": _label(service, segs, True), "name": segs[-1][:128],
                 "delete": {"method": "DELETE", "service": service, "path": path, "query": dict(query or {}),
                            "region": region}}]
    if method != "POST" or service == "obs" or not segs:
        return []
    last = segs[-1]
    base = "/" + "/".join(segs)
    if service == "ims" and base in IMS_JOB_PATHS and _job(data):
        # an image made from a server or from a file in OBS answers a job; the path ends in `action`
        return [_job_entry("ims", base, _job(data), region, customer)]
    if last.lower() in NOT_CREATE or last.endswith("action") or "auth" in [s.lower() for s in segs] \
            or "OS-AUTH" in segs or is_action(method, service, path):
        return []
    data = data if isinstance(data, dict) else {}
    if family(service) == "dli" and str(data.get("is_success")).lower() == "false":
        # DLI answers a failed create with status 200 and {"is_success": false, ...}, the queue_name of the request
        # still in it: nothing was made, so nothing is recorded and the end never deletes a queue of that name that
        # somebody else owns (review of 2026-12-06, L8). The same for every DLI create (queue, database,
        # connection): the field is DLI's own verdict
        return []

    def item(label, name, delete):
        return {"label": label, "name": name, "delete": dict(delete, region=region)}

    if service == "ecs" and len(segs) == 3 and segs[0] in ("v1", "v1.1") and last == "cloudservers":
        ids = data.get("serverIds")
        if not isinstance(ids, list):
            ids = [s.get("id") for s in data.get("servers") or [] if isinstance(s, dict)] \
                if isinstance(data.get("servers"), list) else []
        if not ids and isinstance(data.get("server"), dict):
            ids = [data["server"].get("id")]            # a sync answer: the server object itself
        ids = [i for i in ids if isinstance(i, str) and re.match(r"^[A-Za-z0-9-]{1,64}$", i)]
        if not ids and _job(data):
            # a create that answers its job alone: the end reads the job for the server (was silent before)
            return [_job_entry("ecs", base, _job(data), region, customer)]
        if not ids:
            # a 2xx create that names neither a server nor a job (an order alone): the end lists it, never silent
            return [{"label": "ecs cloudservers", "name": base[:128], "state": "unrecorded",
                     "delete": {"method": "POST", "service": "ecs", "path": base, "region": region}}]
        return [item("ecs cloudservers", i, {"method": "POST", "service": "ecs",
                                             "path": "/v1/%s/cloudservers/delete" % segs[1],
                                             "body": {"servers": [{"id": i}], "delete_publicip": not customer,
                                                      "delete_volume": not customer}}) for i in ids]
    if service == "evs" and len(segs) == 3 and last == "cloudvolumes":
        ids = [i for i in data.get("volume_ids") or [] if isinstance(i, str) and _RID_RE.match(i)] \
            if isinstance(data.get("volume_ids"), list) else []
        if ids:
            return [item("evs cloudvolumes", i, job_deletes("evs", segs[1], i, customer)) for i in ids]
        if _job(data):
            return [_job_entry("evs", base, _job(data), region, customer)]
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else None
    cluster = _header(headers, CLUSTER_HEADER) if service == "cce" else None
    if cluster is not None and _RID_RE.match(cluster) and not (meta is not None and isinstance(meta.get("name"), str)
                                                              and re.match(r"^[A-Za-z0-9_.:-]{1,128}$", meta["name"])):
        # dev ask 2026-12-09: a Kubernetes object whose answer names no usable name is "not recorded" and keeps the
        # cluster it was sent to, so the end settles it once that cluster is gone (`_settle_cluster_objects`)
        return [{"label": "cce %s" % last[:40], "name": base[:128], "state": "unrecorded",
                 "delete": {"method": "POST", "service": "cce", "path": base, "region": region,
                            "headers": {"X-Cluster-ID": cluster}}}]
    if service == "cce" and meta is not None:
        # ask 2026-11-30-tcp-xjg4-3: CCE answers the Kubernetes shape, the id under metadata. A cluster, a node or a
        # node pool is deleted by metadata.uid; an object sent with X-Cluster-ID by its name, with the same header
        cluster = _header(headers, CLUSTER_HEADER)
        if cluster is not None:
            name = meta.get("name")
            if isinstance(name, str) and re.match(r"^[A-Za-z0-9_.:-]{1,128}$", name) and _RID_RE.match(cluster):
                return [item("cce %s" % last[:40], name, {"method": "DELETE", "service": "cce",
                                                          "path": "%s/%s" % (base, name),
                                                          "headers": {"X-Cluster-ID": cluster}})]
        elif _plain(meta.get("uid")):
            name = meta.get("name")
            extra = {"query": dict(CLUSTER_DELETE_QUERY), "read": {"path": "%s/%s" % (base, meta["uid"])}} \
                if last == "clusters" else \
                {"query": {"cluster_id": query["cluster_id"]}} if "cluster_id" in (query or {}) else {}
            return [item(_label(service, segs, False),
                         name if isinstance(name, str) and re.match(r"^[A-Za-z0-9_.-]{1,128}$", name)
                         else meta["uid"],
                         dict({"method": "DELETE", "service": "cce", "path": "%s/%s" % (base, meta["uid"])},
                              **extra))]
    if service == "ces" and last == "alarms" and segs[0].lower() == "v2" and _plain(data.get("alarm_id")):
        # Cloud Eye v2 deletes by a batch call and reads one alarm from the list
        aid = _plain(data.get("alarm_id"))
        return [item("ces alarms", aid, {"method": "POST", "service": "ces", "path": base + "/batch-delete",
                                         "body": {"alarm_ids": [aid]}, "check": "alarms",
                                         "read": {"path": base, "query": {"alarm_id": aid}}})]
    if service == "iam" and base.endswith("/OS-CREDENTIAL/credentials"):
        access = (data.get("credential") or {}).get("access") if isinstance(data.get("credential"), dict) else None
        if isinstance(access, str) and re.match(r"^[A-Za-z0-9]{8,64}$", access):
            return [item("iam credentials", labsecrets.short(access),
                         {"method": "DELETE", "service": "iam",
                          "path": "/v3.0/OS-CREDENTIAL/credentials/%s" % access})]
        return []
    if family(service) == "kms" and len(segs) == 4 and segs[2] == "kms" and last == "create-key":
        # KMS answers {"key_info": {"key_id": ID}}; a key is never deleted at once, the end schedules its deletion
        # (7 days, the shortest) and a key in pending deletion (key_state 4) counts as gone (the gap of 2026-12-05)
        info = data.get("key_info") if isinstance(data.get("key_info"), dict) else {}
        kid = _plain(info.get("key_id"))
        if kid:
            return [item("kms keys", kid, kms_delete(segs[1], kid, service))]
        return [{"label": "kms keys", "name": base[:128], "state": "unrecorded",
                 "delete": {"method": "POST", "service": service, "path": base, "region": region}}]
    if family(service) == "mrs" and len(segs) == 3 and (segs[0], last) in (("v2", "clusters"),
                                                                             ("v1.1", "run-job-flow")):
        # MRS answers {"cluster_id": ID} (200) and deletes a cluster with the v1.1 API (the gap of 2026-12-05: a
        # cluster create was not recorded and the end left the cluster running)
        cid = _plain(data.get("cluster_id"))
        if cid:
            return [item("mrs clusters", cid, {"method": "DELETE", "service": service,
                                               "path": "/v1.1/%s/clusters/%s" % (segs[1], cid)})]
        return [{"label": "mrs clusters", "name": base[:128], "state": "unrecorded",
                 "delete": {"method": "POST", "service": service, "path": base, "region": region}}]
    if family(service) == "dli" and last == "queues" and len(segs) == 3:
        # DLI answers {"is_success": true, "queue_name": NAME} and deletes the queue by its name (the gap of
        # 2026-12-05: a queue create was not recorded and the end left it)
        qname = data.get("queue_name")
        if isinstance(qname, str) and re.match(r"^[A-Za-z0-9_]{1,128}$", qname):
            return [item("dli queues", qname, {"method": "DELETE", "service": service, "path": "%s/%s" % (base, qname)})]
        return [{"label": "dli queues", "name": base[:128], "state": "unrecorded",
                 "delete": {"method": "POST", "service": service, "path": base, "region": region}}]
    if family(service) == "dli" and last == "databases" and len(segs) == 3:
        # DLI answers {"is_success": true} and no name: the database is named by the body of the create alone
        dname = body.get("database_name") if isinstance(body, dict) else None
        if isinstance(dname, str) and re.match(r"^[A-Za-z0-9_]{1,128}$", dname):
            return [item("dli databases", dname, {"method": "DELETE", "service": service,
                                                  "path": "%s/%s" % (base, dname)})]
        return [{"label": "dli databases", "name": base[:128], "state": "unrecorded",
                 "delete": {"method": "POST", "service": service, "path": base, "region": region}}]
    if family(service) == "dli" and len(segs) == 4 and segs[2] == "streaming" and last in ("flink-jobs", "sql-jobs"):
        # a Flink job answers {"job": {"job_id": N}} and is deleted beside the creates, at streaming/jobs/{id}
        job = data.get("job") if isinstance(data.get("job"), dict) else {}
        jid = _plain(job.get("job_id"))
        if jid:
            return [item("dli %s" % last, jid, {"method": "DELETE", "service": service,
                                                "path": "/%s/jobs/%s" % ("/".join(segs[:3]), jid)})]
        return [{"label": "dli %s" % last, "name": base[:128], "state": "unrecorded",
                 "delete": {"method": "POST", "service": service, "path": base, "region": region}}]
    if family(service) == "deh" and last == "dedicated-hosts" and len(segs) == 3:
        # DeH answers the list of the hosts it allocated; a host is released by its id
        hosts = data.get("dedicated_host_ids")
        ids = [h for h in hosts if isinstance(h, str) and _PLAIN_ID_RE.match(h)] if isinstance(hosts, list) else []
        if ids and len(ids) == len(hosts):
            return [item("deh dedicated-hosts", h, {"method": "DELETE", "service": service,
                                                    "path": "%s/%s" % (base, h)}) for h in ids]
        return [{"label": "deh dedicated-hosts", "name": base[:128], "state": "unrecorded",
                 "delete": {"method": "POST", "service": service, "path": base, "region": region}}]
    named_key = NAMED_IDS.get((family(service), last))
    if named_key is not None and not _ids_above(segs):
        nid = _plain(data.get(named_key))
        project = _project_at(segs)
        if nid and family(service) == "dms" and project is not None:
            # DMS creates at /v2/{engine}/{project_id}/instances or /v2/{project_id}/rocketmq/instances and deletes
            # every instance at /{version}/{project_id}/instances/{id}
            return [item("dms instances", nid, {"method": "DELETE", "service": service, "path": "/%s/%s/instances/%s"
                                                % (segs[0], segs[project], nid)})]
        if nid and (family(service), last) == ("as", "scaling_policy"):
            # a policy made with /autoscaling-api/v2 is deleted with v1, the only delete there is
            return [item("as scaling_policy", nid, {"method": "DELETE", "service": service,
                                                    "path": "/autoscaling-api/v1/%s/scaling_policy/%s"
                                                    % (segs[project] if project is not None else segs[2], nid)})]
        if nid:
            return [item(_label(service, segs, False), nid, {"method": "DELETE", "service": service,
                                                             "path": "%s/%s" % (base, nid)})]
        return [{"label": _label(service, segs, False), "name": base[:128], "state": "unrecorded",
                 "delete": {"method": "POST", "service": service, "path": base, "region": region}}]
    rid, name = _new_id(data, service)
    if service == "iam" and base == "/v3.0/OS-USER/users" and rid:
        return [item("iam users", name or rid, {"method": "DELETE", "service": "iam", "path": "/v3/users/%s" % rid})]
    if service == "vpc" and len(segs) == 3 and segs[0] == "v1" and last == "subnets" and rid:
        vpc = (data.get("subnet") or {}).get("vpc_id") if isinstance(data.get("subnet"), dict) else None
        if isinstance(vpc, str) and re.match(r"^[A-Za-z0-9-]{1,64}$", vpc):
            return [item("vpc subnets", name or rid, {"method": "DELETE", "service": "vpc",
                                                      "path": "/v1/%s/vpcs/%s/subnets/%s" % (segs[1], vpc, rid)})]
    if service == "smn" and last == "subscriptions" and rid and len(segs) >= 4:
        # a subscription is deleted beside the topics, not below its topic
        return [item("smn subscriptions", rid, {"method": "DELETE", "service": "smn", "path": "/%s/subscriptions/%s"
                                                % ("/".join(segs[:segs.index("topics")] if "topics" in segs
                                                            else segs[:-1]), rid)})]
    if rid or name:
        return [item(_label(service, segs, False), name or rid,
                     {"method": "DELETE", "service": service, "path": "%s/%s" % (base, rid or name)})]
    many = _new_ids(data, service) if (family(service), last) in LIST_CREATES else []
    if many:
        # one answer lists what it made ({"instances": [{"id": ...}]}: the dedicated WAF, DCS)
        return [item(_label(service, segs, False), n or i,
                     {"method": "DELETE", "service": service, "path": "%s/%s" % (base, i)}) for i, n in many]
    if status == 201 or ((_job(data) or isinstance(data.get("order_id"), str)) and not _below_a_resource(segs)):
        # a create answered without a known id key (a 201 or a job or an order of a collection): nothing can
        # delete it, the end lists it as left behind
        return [{"label": _label(service, segs, False), "name": base[:128], "state": "unrecorded",
                 "delete": {"method": "POST", "service": service, "path": base, "region": region}}]
    if made_by_the_call(last, data, body):
        # the answer holds a key named after the collection (`group_id` of POST .../resource-groups) and no rule
        # reads it: the call made something, so the end names it as left behind instead of saying nothing (record
        # sweep of 2026-12-22). No delete is guessed: a wrong path would answer 404 and read as removed
        return [{"label": _label(service, segs, False), "name": base[:128], "state": "unrecorded",
                 "delete": {"method": "POST", "service": service, "path": base, "region": region}}]
    return []


ACTION_SEGS = frozenset({"action", "actions", "operation"})
"""Path segments that make a POST an action on a resource that is there: `.../instances/{id}/action/startup` of
RDS, `.../clusters/{id}/operation/hibernate` of CCE, `.../cloudservers/action` of ECS."""
ACTION_VERBS = frozenset({"startup", "shutdown", "start", "stop", "restart", "reboot", "resize", "extend",
                          "hibernate", "awake", "failover", "switchover"})
"""The last segment of a POST below a resource id that acts on that resource (`.../instances/{id}/restart`)."""
_RDS_ID_RE = re.compile(r"^[0-9a-fA-F]{32}in[0-9]{2}$")


def is_action(method: str, service: str, path: str) -> bool:
    """True for a POST that acts on a resource that is there and makes none (dev ask 2026-12-09: an RDS
    `.../action/startup` answered a job and stayed a "not recorded" leftover of tcp-j5sy for good): a segment
    `action`, `actions` or `operation` after the version, or an ACTION_VERBS segment right below a resource id. The
    image creates of IMS_JOB_PATHS end in `action` and are creates."""
    segs = _segs(path)
    if method != "POST" or service == "obs" or len(segs) < 2 or "/" + "/".join(segs) in IMS_JOB_PATHS:
        return False
    low = [s.lower() for s in segs]
    if any(s in ACTION_SEGS for s in low[1:]):
        return True
    return len(segs) >= 3 and low[-1] in ACTION_VERBS and bool(_RID_RE.match(segs[-2]) or _RDS_ID_RE.match(segs[-2]))


def action_row(method: str, service: str, path: str, status: int) -> dict | None:
    """The row of an action of the run (is_action) that answered 2xx: what it acted on and the verb. The run keeps
    it under "actions", the end lists it and never deletes anything for it."""
    if not 200 <= status < 300 or not is_action(method, service, path):
        return None
    segs = _segs(path)
    low = [s.lower() for s in segs]
    cut = next((i for i, s in enumerate(low[1:], start=1) if s in ACTION_SEGS), len(segs) - 1)
    own = segs[:cut] or segs[:1]
    return {"label": "%s %s" % (service, segs[-1][:40]), "name": own[-1][:128], "service": service,
            "path": "/" + "/".join(segs), "method": method}


def add_action(run: dict, row: dict) -> None:
    rows = run.setdefault("actions", [])
    same = next((a for a in rows if a.get("service") == row["service"] and a.get("path") == row["path"]), None)
    if same is None:
        rows.append(dict(row, calls=1, at=_now()))
    else:
        same["calls"] = int(same.get("calls") or 0) + 1


def change(method: str, service: str, path: str, status: int, absent: bool = False) -> dict | None:
    """The resource that a call of the run changed and did not make (dev ask 2026-12-05-tcp-qg4v-1: a rename of a
    subnet was counted as created and kept), or None. A 2xx PUT or PATCH that `creates` did not record changes the
    resource at its path when the read before it found it, or when the path ends in a platform id (which only the
    platform gives); a 2xx POST to the tags of one resource (POST .../cloudservers/{id}/tags/action) changes that
    resource. A PUT to a free path whose read answered 404 is no change: on a customer tenant it may be a create.
    Only a POST that answers a new id, or the create step of a recipe, makes a resource. The end never undoes a
    change and lists it as changed, not removed by the end, existed before."""
    if not 200 <= status < 300:
        return None
    segs = _segs(path)
    if method in ("PUT", "PATCH") and segs:
        below = setting_of(segs) if service not in ("obs", "iam") and (service, segs[-1].lower()) not in UPLOADS \
            else None
        if absent and below is not None:
            own = segs[:below + 1]          # PUT .../instances/{id}/name changes the instance {id}
        elif absent and not _RID_RE.match(segs[-1]):
            return None
        else:
            own = segs[:-1] if (service, segs[-1].lower()) in UPLOADS else segs
    elif method == "POST" and "tags" in [s.lower() for s in segs]:
        own = segs[:[s.lower() for s in segs].index("tags")]
        if len(own) < 3 or not _RID_RE.match(own[-1]):
            return None
    else:
        return None
    return {"label": _label(service, own, True) if service != "obs" else _label(service, own, False),
            "name": own[-1][:128], "service": service, "path": "/" + "/".join(own), "method": method}


def made_by_run(run: dict, service: str, path: str) -> bool:
    """True when the resource at `path` (or the one above it) is one the run made: it did not exist before the run."""
    segs = _kinds(path)
    for c in run.get("created", []):
        d = c.get("delete") or {}
        if d.get("service") != service:
            continue
        rid = entry_id(c)
        if _RID_RE.match(rid) and rid in _segs(path):
            return True
        if d.get("path") and (segs == _kinds(d["path"]) or under(path, d["path"]) or same_resource(path, d["path"])):
            return True
    return False


_RID_RE = re.compile(r"^(?:[0-9a-fA-F]{32}|[0-9a-fA-F-]{36})$")


def in_own_cluster(run: dict, service: str, headers) -> bool:
    """True when a Kubernetes call names (X-Cluster-ID) a CCE cluster the run made: what it changes inside that
    cluster existed only in the run and goes with the cluster, so it is no change of something that existed before
    (ask 2026-12-18-tcp-7zmx-3: a DaemonSet of a test cluster was reported changed, existed before)."""
    if family(service) != "cce":
        return False
    cluster = _header(headers, CLUSTER_HEADER)
    if cluster is None or not _RID_RE.match(cluster):
        return False
    return any(_row_cluster(c) == (cluster, "cluster") for c in run.get("created", []))
"""A platform id in a path (a UUID or 32 hex digits): the same id under the same kind is the same resource."""
UPLOADS = {("ims", "file"), ("ims", "upload")}
"""(service, last segment) of a PUT that fills a resource that is already there and makes none: the data of an image
(PUT /v2/images/{id}/file, PUT /v1/cloudimages/{id}/upload; tcp-bytg ask 5)."""


def _segs(path) -> list[str]:
    return [s for s in str(path or "").strip("/").split("/") if s]


KIND_SAME = {"cloudimages": "images", "identity-providers": "identity_providers"}
"""Kinds that name one resource under two APIs: /v1/cloudimages/ID is the image /v2/images/ID (tcp-bytg 2026-11-22-7:
two entries of run 6bq3 recorded as ims cloudimages stayed live after a DELETE /v2/images/ID answered 204); the
identity provider of IAM is identity-providers under /v3.0 and identity_providers under /v3 (ask 2026-12-21-tcp-bqxi-2)."""
NAME_ID_KINDS = frozenset(("identity_providers",))
"""Kinds whose id is a name, not a platform id: a path below one is below it by any API version too."""


def _kinds(path) -> list[str]:
    return [KIND_SAME.get(s, s) for s in _segs(path)]


def same_resource(a: str, b: str) -> bool:
    """True when two paths end in the same kind and id: /v2/images/ID and /v1.1/images/ID (tcp-bytg ask 5: an image
    deleted with 204 by another API version stayed live in the run), also /v1/cloudimages/ID (KIND_SAME)."""
    x, y = _kinds(a), _kinds(b)
    return len(x) >= 2 and len(y) >= 2 and x[-2:] == y[-2:] and bool(_RID_RE.match(x[-1]))


def under(child: str, parent: str) -> bool:
    """True when `child` is a path below the resource `parent` names, also by another API version of it."""
    c, p = _kinds(child), _kinds(parent)
    if len(c) > len(p) and c[:len(p)] == p and p:
        return True
    if len(p) < 2 or not (_RID_RE.match(p[-1]) or p[-2] in NAME_ID_KINDS):
        return False
    return any(c[i:i + 2] == p[-2:] for i in range(len(c) - 2))


def matches_delete(entry: dict, method: str, service: str, path: str, query: dict, body,
                   headers: dict | None = None) -> bool:
    """True when a call of the session is the recorded delete of `entry` (it removed the resource itself), the
    delete of the same resource by another API version, or the delete of the resource `entry` lives in (the data of
    an image goes with the image)."""
    d = entry.get("delete") or {}
    if d.get("service") != service:
        return False
    cluster = _header(d.get("headers"), CLUSTER_HEADER)
    if cluster is not None:
        # an object of a cluster: gone with the delete of its cluster, else only by a call to the same cluster
        if method == "DELETE" and _header(headers, CLUSTER_HEADER) is None:
            segs = _segs(path)
            return len(segs) >= 2 and segs[-2] == "clusters" and segs[-1] == cluster
        if _header(headers, CLUSTER_HEADER) != cluster:
            return False
    elif _header(headers, CLUSTER_HEADER) is not None:
        return False
    servers = (d.get("body") or {}).get("servers") if isinstance(d.get("body"), dict) else None
    if isinstance(servers, list):
        # a batch delete (POST /v1/PID/cloudservers/delete) has one path for every server: only the ids of its body
        # say which ones it deletes (ask 2026-12-02-tcp-j5sy-4: the delete of two listed servers set a third server
        # the run made to removed, and the end left it running)
        want = {s.get("id") for s in servers if isinstance(s, dict)}
        segs = _segs(path)
        if method == "DELETE" and len(segs) >= 2 and segs[-2] in ("servers", "cloudservers"):
            # the delete of one server by its id (nova DELETE /v2.1/PID/servers/ID or /v1/PID/cloudservers/ID)
            return want == {segs[-1]}
        if method != "POST" or path != d.get("path") or not isinstance(body, dict):
            return False
        got = {s.get("id") for s in body.get("servers") or [] if isinstance(s, dict)}
        return bool(want) and want <= got
    taken = labdomain.revokes(d, method, service, path, body)
    if taken is not None:
        return taken
    if method == "DELETE" and service != "obs" and (same_resource(d.get("path"), path) or under(d.get("path"), path)):
        return True
    if d.get("method") != method:
        return False
    if d.get("check") == "kms":
        # one path schedules the deletion of every key: only the key_id of the body says which one
        return path == d.get("path") and isinstance(body, dict) and body.get("key_id") == d["body"]["key_id"]
    if d.get("check") == "alarms":
        ids = body.get("alarm_ids") if isinstance(body, dict) else None
        return path == d.get("path") and isinstance(ids, list) and set(d["body"]["alarm_ids"]) <= set(ids)
    return d.get("path") == path and (d.get("query") or {}) == (query or {})


# --------------------------------------------------------------------------- shortening the answer


def _walk(obj, temporary: bool):
    if isinstance(obj, dict):
        return {k: _one(k, v, temporary) if isinstance(v, str) else _walk(v, temporary) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_one("value", v, temporary) if isinstance(v, str) else _walk(v, temporary) for v in obj]
    return obj


def _one(key, value: str, temporary: bool) -> str:
    snippet = {str(key): value}
    if temporary:
        snippet["security_token"] = ""
    text, counts = labsecrets.shorten(json.dumps(snippet, ensure_ascii=False))
    if not counts:
        return value
    try:
        got = jsonlimit.loads(text)
        return got[str(key)] if isinstance(got.get(str(key)), str) else labsecrets.SECRET
    except (ValueError, AttributeError, KeyError):
        return labsecrets.SECRET


def shorten_answer(answer: dict, login: dict, held: list[str], drawn: list[str] = (), names=()) -> dict:
    """The answer with the login masked ([secret], [login]), every held token or key shortened and the rest as
    awb/labsecrets.py shortens a log, field by field so that the answer stays JSON. `names` are more login names
    the service holds for the tenant (keys.login_names), masked as [login] like the user of the login."""
    text = json.dumps(answer, ensure_ascii=False)
    for value in sorted({v for v in held if isinstance(v, str) and len(v) >= 8}, key=len, reverse=True):
        for form in (value, json.dumps(value)[1:-1]):
            text = text.replace(form, labsecrets.short(value))
    from awb.tcp import keys

    for value in drawn:
        if not isinstance(value, str) or not value:
            continue
        forms = keys.secret_forms(value) if len(value) >= 8 else [json.dumps(value)[1:-1]]
        for form in forms:
            text = text.replace(json.dumps(form)[1:-1], labsecrets.SECRET)
    value = login.get("password")
    if isinstance(value, str) and len(value) >= 3:
        text = re.sub(r"(?<![A-Za-z0-9_-])%s(?![A-Za-z0-9_-])" % re.escape(json.dumps(value)[1:-1]), labsecrets.SECRET,
                      text)
    # the user and domain name of the login, and every login name the tenant holds (`names`), in any letter case:
    # the platform writes a login back in its own case (an MRS job user, a DESCRIBE Owner, dev ask of 2026-12-10)
    text, _ = labsecrets.mask_names(text, [login.get("user"), login.get("domain")] + list(names))
    answer = jsonlimit.loads(text)
    temporary = bool(labsecrets._TEMP_HINT_RE.search(text))
    if labsecrets.shorten(text)[1]:
        answer = _walk(answer, temporary)
    return answer


def _login_names(tenant: dict) -> list[str]:
    from awb.tcp import keys

    return keys.login_names(tenant)


def _temporaries(headers: dict, data) -> tuple[list[str], list[tuple[str, str, str]]]:
    """The tokens (X-Subject-Token) and temporary credentials (access, secret, securitytoken) of an answer."""
    tokens = [v for k, v in headers.items() if k.lower() == "x-subject-token" and isinstance(v, str) and v]
    creds = []
    cred = data.get("credential") if isinstance(data, dict) else None
    if isinstance(cred, dict) and all(isinstance(cred.get(k), str) and cred.get(k)
                                      for k in ("access", "secret", "securitytoken")):
        creds.append((cred["access"], cred["secret"], cred["securitytoken"]))
    return tokens, creds


# --------------------------------------------------------------------------- the key service's side


def _refused(msg: str):
    from awb.tcp import keys

    return keys.Refused(msg)


def _project(svc, req: dict, uid: int, caller) -> str:
    """The project of the call: a session only from the folder of an active project of the kind project that the
    owner granted (P0, K4), never the console; the owner names an active project."""
    from awb import projects as _projects
    from awb.tcp import keys

    project = req.get("project") or ""
    if uid != os.getuid() and uid == svc._console_uid():
        raise _refused("refused: the console runs no lab run")
    if uid != os.getuid():
        if caller is not keys._NOT_ASKED and caller != project:
            raise svc._unbound(project, caller, "a lab run runs from the folder of an active project")
        row = svc._project_row(project)
        if row is None:
            raise _refused("a lab run runs from the folder of an active project")
        if not _projects.tenant_reach(row.kind) or not svc._granted(project):
            raise _refused("%s has no grant of the owner: he runs awb projects kind %s project in his own terminal"
                           % (project, project))
        if svc._customer_differs(row):
            from awb.tcp import xchg

            raise _refused(xchg.DIFFERS_LINE % project)
    if not (isinstance(project, str) and _PROJECT_RE.match(project) and svc._active_project(project)):
        raise _refused("a lab run needs the code of an active project")
    return project


def _tenant(svc, alias, project=None) -> tuple[dict, dict]:
    """(tenant, credential) of a lab run: the admin login of a lab tenant, or the write credential of a customer
    tenant in write mode that the owner granted `project` (TW). A lab tenant is never a customer tenant."""
    if _is_customer(svc, alias):
        return _customer(svc, alias, project)
    if not allowed(alias):
        raise _refused(TENANT_LINE % (alias if isinstance(alias, str) and re.match(r"^[a-z0-9-]{1,32}$", alias)
                                      else "that tenant", " and ".join(ALLOWED)))
    if svc._readonly(alias) is not None:
        raise _refused(TENANT_LINE % (alias, " and ".join(ALLOWED)))
    with svc.lock:
        if not svc.tenants:
            raise _refused("the key service is locked: the owner runs awb keys unlock")
        listed = any(tenantname.same(a, alias) for a in of_settings(svc.settings))
        tenant = svc.tenants.get(alias) or {}
    if not listed:
        raise _refused(SETTING_LINE % (alias, " ".join(ALLOWED)))
    login = tenant.get("admin")
    if not isinstance(login, dict) or set(login) != set(LOGIN_PARTS):
        raise _refused(LOGIN_LINE % alias)
    return tenant, login


def _is_customer(svc, alias) -> bool:
    """True for a customer tenant (a read-only tenant of keys.conf that is no lab tenant), TW."""
    return isinstance(alias, str) and not allowed(alias) and svc._readonly(alias) is not None


def _customer(svc, alias: str, project) -> tuple[dict, dict]:
    """A customer tenant in a lab run (TW): only in write mode, only for a project the owner granted it, with its
    write credential."""
    from awb.tcp import readonly

    if not svc._write_mode(alias):
        raise _refused(readonly.WRITE_ONLY_LINE % (alias, alias))
    if not (isinstance(project, str) and svc._readonly_granted(alias, project)):
        shown = project if isinstance(project, str) and _PROJECT_RE.match(project) else "the project"
        raise _refused(readonly.GRANT_LINE % (shown, alias, alias, shown))
    with svc.lock:
        if not svc.tenants:
            raise _refused("the key service is locked: the owner runs awb keys unlock")
        tenant = svc.tenants.get(alias) or {}
    return tenant, svc._write_cred(alias)


def _regions(svc, alias: str) -> tuple[str, ...]:
    if _is_customer(svc, alias):
        return tuple(svc._readonly(alias)["regions"])
    return tuple(svc._registered().get(alias) or DEFAULT_REGIONS)


def auth(svc, alias: str, cred: dict, region: str):
    """The signer of a lab call: _KeyAuth for the write key of a customer tenant, _Auth for a login."""
    return _KeyAuth(svc, alias, cred, region) if "ak" in cred else _Auth(svc, alias, cred, region)


def run_hidden(tenant: dict, customer: bool) -> list[str]:
    """The values masked in every answer of a run beside its login: the keys of the fill roles (the sqlserver key,
    the helper key of a customer tenant) and, on a customer tenant, its secrets, which its keyed helper may carry in
    user data (the owner's word of 2026-11-30)."""
    from awb.tcp import keys

    out: list[str] = []
    for role in keys.FILL_ROLES:
        held = (tenant.get("roles") or {}).get(role) or {}
        out += [v for v in (held.get("ak"), held.get("sk")) if isinstance(v, str)]
    if customer:
        out += [v for v in (tenant.get("secrets") or {}).values() if isinstance(v, str) and v]
    return out


def masks(cred: dict) -> tuple[dict, list[str]]:
    """(login, values) that shorten_answer takes out of an answer: the login of a run, or the AK and SK of a write
    key as [secret]."""
    if "ak" in cred:
        return {}, [cred["ak"], cred["sk"]]
    return cred, []


class _Auth:
    """The tokens of one tenant's admin login (or the write login of a customer tenant) through the service's
    State."""

    pair = None

    def __init__(self, svc, alias: str, login: dict, region: str):
        self.svc, self.alias, self.login, self.region = svc, alias, login, region

    def token(self, scope: str) -> tuple[str, dict]:
        return self.svc.lab.get((self.alias, "%s@%s" % (scope, self.region) if scope == "domain" else scope),
                                lambda: fetch_token(self.login, self.region, scope, self.svc.endpoint))

    def drop(self, scope: str) -> None:
        self.svc.lab.drop((self.alias, "%s@%s" % (scope, self.region) if scope == "domain" else scope))

    def _security_token(self, seconds: int, policy: dict | None = None) -> tuple[tuple[str, str, str], float]:
        """A new temporary AK/SK and security token of the domain token, valid `seconds`, and its life. With
        `policy` (auth.identity.policy of IAM) the credential holds only what both the login and the policy allow."""
        token, _ = self.token("domain")
        body = {"auth": {"identity": {"methods": ["token"], "token": {"id": token, "duration_seconds": seconds}}}}
        if policy is not None:
            body["auth"]["identity"]["policy"] = policy
        status, _h, raw = _http("POST", self._iam() + "/v3.0/OS-CREDENTIAL/securitytokens",
                                {"Content-Type": "application/json;charset=utf8", "X-Auth-Token": token},
                                json.dumps(body, separators=(",", ":")).encode("utf-8"), timeout=30.0)
        if status == 401:
            raise LabAdminError(STALE_LOGIN_LINE)
        try:
            cred = (jsonlimit.loads(raw) or {}).get("credential")
        except (ValueError, AttributeError):
            cred = None
        if status != 201 or not isinstance(cred, dict) or not all(isinstance(cred.get(k), str) and cred.get(k)
                                                                  for k in ("access", "secret", "securitytoken")):
            code, msg = error_code(raw), error_message(raw)
            why = ", ".join(x for x in (code, msg) if x)
            raise TokenRefused("the temporary key for OBS failed: IAM answered HTTP %d%s"
                               % (status, " (%s)" % why if why else ""), status, code)
        return (cred["access"], cred["secret"], cred["securitytoken"]), _expiry(cred.get("expires_at"))

    def credential(self) -> tuple[str, str, str]:
        def make():
            value, life = self._security_token(CRED_SECONDS)
            return value, {}, life

        value, _ = self.svc.lab.get((self.alias, "obs@%s" % self.region), make)
        return value

    def link_credential(self, seconds: int) -> tuple[str, str, str]:
        """A temporary credential of its own for a signed link (awb lab obs link): never held, valid at least
        `seconds` (IAM takes 15 minutes to 24 hours), from a domain token that outlives it."""
        key = (self.alias, "domain@%s" % self.region)
        if self.svc.lab.left(key) < seconds + RENEW_MARGIN:
            self.svc.lab.drop(key)
        value, life = self._security_token(min(86400, max(900, seconds + LINK_SLACK)))
        if life < seconds:
            raise LabAdminError("the temporary key for the link lives %d seconds, shorter than the link" % life)
        return value

    def _iam(self) -> str:
        return iam_base(self.region, self.svc.endpoint)


class _KeyAuth:
    """The write key of a customer tenant in write mode (TW): every call signed with it, OBS without a security
    token. `token` gives no token, only the project id (from IAM by its name) and the domain id of the tenant."""

    login: dict = {}

    def __init__(self, svc, alias: str, pair: dict, region: str):
        self.svc, self.alias, self.pair, self.region = svc, alias, pair, region

    def token(self, scope: str) -> tuple[None, dict]:
        from awb import sign

        domain = (self.svc._readonly(self.alias) or {}).get("domain_id")

        def make():
            if scope == "domain" or re.match(r"^[0-9a-f]{32}$", scope):
                return None, {"project_id": None if scope == "domain" else scope, "domain_id": domain}, FALLBACK_LIFE
            url = iam_base(self.region, self.svc.endpoint) + "/v3/projects?" + urllib.parse.urlencode({"name": scope})
            hdrs = sign.sign("GET", url, {"Content-Type": "application/json"}, b"", self.pair["ak"], self.pair["sk"])
            status, _h, raw = _http("GET", url, hdrs, None, timeout=30.0)
            try:
                rows = (jsonlimit.loads(raw) or {}).get("projects") if raw else None
            except (ValueError, AttributeError):
                rows = None
            found = [p.get("id") for p in rows or [] if isinstance(p, dict) and p.get("name") == scope
                     and isinstance(p.get("id"), str)]
            if status != 200 or len(found) != 1:
                raise LabAdminError("the project %s cannot be read with the write key: HTTP %d" % (scope, status))
            return None, {"project_id": found[0], "domain_id": domain}, FALLBACK_LIFE

        return self.svc.lab.get((self.alias, "key:%s@%s" % (scope, self.region)), make)

    def drop(self, scope: str) -> None:
        self.svc.lab.drop((self.alias, "key:%s@%s" % (scope, self.region)))

    def credential(self) -> tuple[str, str, None]:
        return self.pair["ak"], self.pair["sk"], None


def _base(svc, service: str, region: str) -> str:
    return svc.endpoint.rstrip("/") if svc.endpoint else "https://%s.%s.otc.t-systems.com" % (service, region)


_PROJECT_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _path_project(path: str) -> str | None:
    """The project id of a path /vN/<project_id>/...: its second segment when that is 32 hex digits."""
    segs = [s for s in path.split("/") if s]
    return segs[1] if len(segs) >= 2 and _PROJECT_ID_RE.match(segs[1]) else None


def _held_project(svc, region: str, held_cred, scope: str) -> str:
    """The project id of a held temporary key for `scope` (a project id, or a project name such as eu-de): the
    key's own projects from IAM (GET /v3/auth/projects signed with it), so the temporary key of an agency reaches
    the projects of the delegating account."""
    from awb import sign

    if _PROJECT_ID_RE.match(scope):
        return scope
    url = iam_base(region, svc.endpoint) + "/v3/auth/projects"
    hdrs = sign.sign("GET", url, {"Content-Type": "application/json", "X-Security-Token": held_cred[2]}, b"",
                     held_cred[0], held_cred[1])
    status, _h, raw = _http("GET", url, hdrs, None, timeout=30.0)
    try:
        rows = (jsonlimit.loads(raw) or {}).get("projects") if raw else None
    except (ValueError, AttributeError):
        rows = None
    found = [p.get("id") for p in rows or [] if isinstance(p, dict) and p.get("name") == scope
             and isinstance(p.get("id"), str)]
    if status != 200 or len(found) != 1:
        raise LabAdminError("the project %s of the temporary key cannot be read from IAM: HTTP %d; name the project "
                            "id in the path" % (scope, status))
    return found[0]


def _send(svc, auth: _Auth, run: str, method: str, service: str, path: str, query: dict, body, headers: dict,
          scope: str | None, held_token: str | None, held_cred, foreign: bool = False, renewed: bool = False
          ) -> tuple[int, dict, bytes, str]:
    """One call with the admin login, the write credential of a customer tenant (TW) or a held token or credential
    of the run. Returns (status, headers, raw, the expanded path); a 401 stops without another login, except a
    401 APIGW.0307 of a cached admin token: its tokens are dropped and the call is repeated once. `foreign`:
    the held key came from an assume_role (the key of an agency), so `{project_id}` is its own project from IAM."""
    from awb import obs, sign
    from awb.tcp import cloud

    tscope = "domain" if service in DOMAIN_SERVICES or scope == "domain" else (scope or auth.region)
    project = None if scope == "domain" else scope
    expanded = path
    if "{project_id}" in expanded:
        if held_cred and foreign and service != "obs":
            # the temporary key of an agency belongs to the delegating account: its own project, never the one of
            # the admin login (ask 2026-11-27-tcp-bj3o-1)
            pid = _held_project(svc, auth.region, held_cred, project or auth.region)
        else:
            pid = auth.token(project or auth.region)[1].get("project_id")
        expanded = expanded.replace("{project_id}", pid or "")
    if "{domain_id}" in expanded or "{domain_id}" in (query or {}).values():
        _, info = auth.token("domain")
        expanded = expanded.replace("{domain_id}", info.get("domain_id") or "")
        # the proof read of an enterprise project grant names the account in its query (labdomain)
        query = {k: (info.get("domain_id") or "") if v == "{domain_id}" else v for k, v in (query or {}).items()}
    hdrs = dict(headers)
    if service == "obs" and body is not None:
        # as cloud.Client.request: an OBS configuration object as XML with its Content-MD5
        try:
            data, kind = obs.request_body(body)
        except obs.OBSError as err:
            raise LabAdminError("refused: %s" % err) from None
        hdrs.setdefault("Content-Type", kind)
        if kind == "application/xml":
            hdrs["Content-MD5"] = obs.content_md5(data)
    elif isinstance(body, (dict, list)):
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    elif isinstance(body, str):
        data = body.encode("utf-8")
        hdrs.setdefault("Content-Type", "application/octet-stream" if service == "obs" else "application/json")
    else:
        data = None
        if service != "obs":
            hdrs.setdefault("Content-Type", "application/json")
    if service == "obs":
        ak, sk, st = held_cred or auth.credential()
        client, key, sub, url = cloud.Client(obs.Keys(ak, sk), auth.region, endpoint=svc.endpoint).obs_call(
            expanded, query)
        if st:
            hdrs["x-obs-security-token"] = st
        client.sign(method, key, hdrs, sub)
    else:
        url = _base(svc, service, auth.region) + expanded
        q = urllib.parse.urlencode(query or {}, doseq=True)
        url += "?" + q if q else ""
        if service in DOMAIN_SERVICES and service != "iam" and (held_cred or auth.pair) and not any(
                k.lower() == "x-domain-id" for k in hdrs):
            domain = auth.token("domain")[1].get("domain_id")
            if domain:
                hdrs["X-Domain-Id"] = domain
        if held_cred:
            hdrs["X-Security-Token"] = held_cred[2]
            # an AK/SK call of a project names it in X-Project-Id, signed with the rest (ask 2026-11-27-tcp-bj3o-1)
            pid = _path_project(expanded) or (scope if scope and _PROJECT_ID_RE.match(scope) else None)
            if pid and service not in DOMAIN_SERVICES and not any(k.lower() == "x-project-id" for k in hdrs):
                hdrs["X-Project-Id"] = pid
            hdrs = sign.sign(method, url, hdrs, data or b"", held_cred[0], held_cred[1])
        elif held_token:
            hdrs["X-Auth-Token"] = held_token
        elif auth.pair:
            hdrs = sign.sign(method, url, hdrs, data or b"", auth.pair["ak"], auth.pair["sk"])
        elif scope == "domain" and service not in DOMAIN_SERVICES:
            hdrs["X-Auth-Token"] = fetch_token(auth.login, auth.region, "domain", svc.endpoint)[0]
        else:
            hdrs["X-Auth-Token"] = auth.token(tscope)[0]
    status, rh, raw = _http(method, url, hdrs, data)
    if status == 401 and not renewed and not held_token and not held_cred and b"APIGW.0307" in (raw or b""):
        # the gateway's "the token must be updated": a cached admin token it no longer takes, not a stale login.
        # Drop the cached tokens of this call, log in once more and repeat the call once; only a second 401 is
        # the stale login (ask 2026-12-11-tcp-bqxi-5)
        for name in {tscope, "domain", project or auth.region}:
            auth.drop(name)
        return _send(svc, auth, run, method, service, path, query, body, headers, scope, held_token, held_cred,
                     foreign, renewed=True)
    if status == 401:
        raise LabAdminError(stale_line(raw))
    return status, rh, raw, expanded


def _parse(service: str, status: int, raw: bytes) -> tuple[object, str, bool]:
    from awb import obs

    if not raw:
        return None, "", False
    try:
        return jsonlimit.loads(raw), "", False
    except ValueError:
        pass
    if service == "obs":
        if status < 300:
            found = obs.xml_result(raw)
            if found is not None:
                return found, "", False
        else:
            code, msg = obs.xml_error(raw[:4096])
            if code or msg:
                return {"code": code, "message": msg}, raw[:MAX_TEXT].decode("utf-8", "replace"), len(raw) > MAX_TEXT
    return None, raw[:MAX_TEXT].decode("utf-8", "replace"), len(raw) > MAX_TEXT


def public_acl(method: str, service: str, query: dict, body, headers: dict) -> bool:
    """True for an OBS call that would open a bucket or an object to everyone: a canned ACL public-* (x-obs-acl or
    x-amz-acl) on a PUT or POST, a grant header that names everyone, or an ACL body (?acl) with a grant to everyone
    (Everyone or the AllUsers group)."""
    if service != "obs" or method not in ("PUT", "POST"):
        return False
    for k, v in headers.items():
        low, value = k.lower(), str(v).lower()
        if low in ("x-obs-acl", "x-amz-acl") and value.strip().startswith("public"):
            return True
        if low.startswith(("x-obs-grant-", "x-amz-grant-")) and any(w in value for w in _PUBLIC_WORDS):
            return True
    if "acl" in (query or {}) and body is not None:
        text = (body if isinstance(body, str) else json.dumps(body)).lower()
        return any(w in text for w in _PUBLIC_WORDS)
    return False


def _check_call(req: dict) -> tuple[str, str, str, dict, object, dict]:
    method = str(req.get("method") or "GET").upper()
    service, path = req.get("service"), req.get("path")
    if method not in METHODS:
        raise _refused("a method is one of %s" % ", ".join(METHODS))
    if not isinstance(service, str) or not _SERVICE_RE.match(service):
        raise _refused("a service name reads like ecs or vpc")
    if not isinstance(path, str) or not _PATH_RE.match(path) or ".." in path or "//" in path:
        raise _refused("a path is plain: /v3/users or /v1/{project_id}/vpcs")
    query = req.get("query") or {}
    if not isinstance(query, dict) or not all(isinstance(k, str) and isinstance(v, (str, list)) for k, v in query.items()):
        raise _refused("a query is an object of strings")
    body = req.get("body")
    if body is not None and (not isinstance(body, (dict, list, str)) or len(json.dumps(body)) > MAX_BODY):
        raise _refused("a body is JSON or a text of at most %d bytes" % MAX_BODY)
    headers = req.get("headers") or {}
    if not isinstance(headers, dict) or not all(isinstance(k, str) and _HEADER_RE.match(k) and isinstance(v, str)
                                                and len(v) < 8192 and "\n" not in v for k, v in headers.items()):
        raise _refused("headers are an object of plain names and one-line values")
    return method, service, path, query, body, headers


# --------------------------------------------------------------------------- keep: a create that stays (LK)


def listed_rows(svc, project: str) -> list[dict]:
    """The live rows of the project's RESOURCES.md (projects._live_rows: cells lower case), [] when the project row
    names no folder or the file cannot be read."""
    from awb import projects

    row = svc._project_row(project)
    folder = getattr(row, "path", None)
    if not isinstance(folder, str) or not folder:
        return []
    try:
        return projects._live_rows(Path(folder))
    except Exception:                                   # noqa: BLE001 - an unreadable file lists nothing
        return []


def _row_id(row: dict) -> str:
    rid = (row.get("id") or "").strip("`").strip()
    return rid if len(rid) >= 8 and re.match(r"^[a-z0-9_.:-]+$", rid) else ""


def anchor(rows: list[dict], path: str, body) -> str | None:
    """The handle (or the first 8 characters of the id) of a live listed resource the call names in its path or
    body: the parent of a create (a security group of a rule), or None."""
    text = (path + " " + (json.dumps(body) if body is not None else "")).lower()
    for r in rows:
        rid = _row_id(r)
        if rid and rid in text:
            return r.get("handle") or rid[:8]
    return None


def tenant_listed(rows: list[dict], alias: str) -> bool:
    """True when a live row of RESOURCES.md names the tenant by either name (its note says `on test-10491` or
    `on tcp-10491`, tenantname.mentioned)."""
    return any(tenantname.mentioned(" ".join(str(v) for v in r.values()), alias) for r in rows)


DELETE_POSTS = frozenset({"delete", "batch-delete", "schedule-key-deletion"})
"""The last path segment of a delete that is sent as a POST with the ids in its body: the guard of the listed
resources reads them like a DELETE (review of 2026-12-06, L4: a KMS key listed live in RESOURCES.md was scheduled
for deletion without delete_listed)."""


def listed_targets(rows: list[dict], method: str, path: str, body) -> list[dict]:
    """The listed live resources a delete call removes, each as {handle, id, label}: DELETE PATH/ID by its last
    segment, a delete sent as a POST (DELETE_POSTS: the batch delete of servers and of alarms, the scheduled
    deletion of a KMS key) by the ids in its body. [] for any other call."""
    segs = [s for s in path.strip("/").split("/") if s]
    if method == "DELETE" and segs:
        targets = {segs[-1].lower()}
    elif method == "POST" and segs and segs[-1].lower() in DELETE_POSTS:
        targets = set(re.findall(r"[0-9a-z][0-9a-z-]{7,63}", json.dumps(body).lower())) if body is not None else set()
    else:
        return []
    out = []
    for r in rows:
        rid = _row_id(r)
        if rid and rid in targets:
            out.append({"handle": r.get("handle") or rid[:8], "id": rid,
                        "label": re.sub(r"[^a-z0-9 ._-]+", " ", r.get("type") or "").strip() or "listed resource"})
    return out


def listed_target(rows: list[dict], method: str, path: str, body) -> str | None:
    """The handle of the first listed live resource a delete call removes, None for any other call."""
    found = listed_targets(rows, method, path, body)
    return found[0]["handle"] if found else None


def mark_listed_removed(p, run: dict, gone: list[dict]) -> None:
    """A delete of listed resources answered 2xx or 404 (task LK, tcp-6edq 2026-11-19): each goes into the run as
    removed (`listed_removed`, so the end counts it), and a kept create of an earlier run of the project on the
    tenant with the same id is set to removed, so `awb owner status` stops showing it as kept."""
    ids = {g["id"] for g in gone}
    own = set()
    for c in run.get("created", []):
        if c.get("state") == "kept" and entry_id(c).lower() in ids:
            c.update(state="removed", removed_in=run.get("id"))         # the end counts it among the creates
            own.add(entry_id(c).lower())
    have = {str(g.get("id")) for g in run.get("listed_removed", [])} | own
    for g in gone:
        if g["id"] not in have:
            run.setdefault("listed_removed", []).append(dict(g, state="removed", at=_now()))
    for other in load_runs(p):
        if other.get("id") == run.get("id") or other.get("project") != run.get("project") or \
                not tenantname.same(other.get("tenant"), run.get("tenant")):
            continue
        hit = False
        for c in other.get("created", []):
            if c.get("state") == "kept" and entry_id(c).lower() in ids:
                c.update(state="removed", removed_in=run.get("id"))
                hit = True
        if hit:
            save(p, other)


def rule_parent(method: str, service: str, path: str, body) -> str | None:
    """The security group of a security group rule create, None for any other call."""
    rule = _rule_create(method, service, path, body)
    gid = rule.get("security_group_id") if rule else None
    return gid if isinstance(gid, str) and _RID_RE.match(gid) else None


def group_deleted(method: str, service: str, path: str, status: int) -> str | None:
    """The id of the security group a DELETE removed (2xx or 404, v1, v3 or neutron form), None otherwise."""
    segs = _segs(path)
    if method != "DELETE" or service != "vpc" or len(segs) < 2 or segs[-2] != "security-groups" or not (
            200 <= int(status or 0) < 300 or status == 404):
        return None
    return segs[-1] if _RID_RE.match(segs[-1]) else None


def _is_rule(c: dict) -> bool:
    segs = _segs((c.get("delete") or {}).get("path"))
    return (c.get("delete") or {}).get("service") == "vpc" and len(segs) >= 2 and segs[-2] == "security-group-rules"


def rules_of_group(p, run: dict, group: str) -> list[tuple]:
    """A security group delete that answered 2xx or 404 took its rules with it (run-20261103-134717-6bq3 of tcp-bytg:
    two rules stayed live in the record after their group was gone). Every live rule of this run and of the earlier
    runs of the project on the tenant recorded with that group as its parent is set to removed. A rule recorded
    before the parent was kept has no parent: it comes back as (run, n, delete) for one read, which proves it gone
    or leaves it live. The caller holds the lock and saves `run`."""
    reads = []
    for r in [run] + [o for o in load_runs(p) if o.get("id") != run.get("id") and o.get("project") == run.get("project")
                      and tenantname.same(o.get("tenant"), run.get("tenant"))]:
        hit = False
        for c in r.get("created", []):
            if c.get("state") not in ("live", "failed") or not _is_rule(c):
                continue
            if c.get("parent") == group:
                c.update(state="removed", removed_in=run.get("id"), removed_with=group)
                hit = True
            elif not c.get("parent"):
                reads.append((r["id"], c.get("n"), dict(c.get("delete") or {})))
        if hit and r is not run:
            save(p, r)
    return reads


READ_ROUTES = frozenset({("vpc", "security-groups"), ("vpc", "security-group-rules")})
"""(service, kind) whose delete path is known to be a read route as well (GET /v1/{project_id}/security-groups/{id},
.../security-group-rules/{id}; run 6bq3 of tcp-bytg): a 404 of that read proves the resource gone. For any other
kind a 404 of the status re-read counts only after the same read answered 200 once (`read_ok`)."""


def _read_route_known(d: dict) -> bool:
    segs = _segs(d.get("path"))
    return len(segs) >= 2 and (d.get("service"), segs[-2]) in READ_ROUTES


def _mark_gone(svc, p, alias: str, login: dict, items: list[tuple], by: str) -> list[tuple]:
    """One read of each (run, n, delete) outside the lock; a create the read proves gone (404, or what _gone counts)
    is set from live or failed to removed with `removed_in` = `by` and the time of the read. Returns the (run, n)
    marked. A read that fails proves nothing and leaves the record as it is.

    An item of the status re-read carries a fourth value, `read_ok` of its record (review of 2026-12-06, L3): for
    it a 404 is proof only when the read path is a known read route (READ_ROUTES) or answered 200 at an earlier
    read. GET of a delete path that is no read route answers 404 while the resource is there (a subnet read at its
    delete path), and the status would take a live create off the list the end deletes. A read that answers 200
    and does not prove gone sets `read_ok` on the record."""
    gone: dict[str, set] = {}
    seen: dict[str, set] = {}
    for item in items:
        rid, n, d = item[:3]
        strict = len(item) > 3
        if not d.get("service") or not d.get("path"):
            continue
        try:
            signer = auth(svc, alias, login, d.get("region") or _regions(svc, alias)[0])
            is_gone, status = _read_gone(svc, signer, rid, d)
        except (LabAdminError, OSError, ValueError, KeyError, TypeError):
            continue
        if is_gone and (not strict or status != 404 or item[3] or _read_route_known(d)):
            gone.setdefault(rid, set()).add(n)
        elif strict and not is_gone and status == 200 and not item[3]:
            seen.setdefault(rid, set()).add(n)
    if not gone and not seen:
        return []
    marked = []
    with svc.lab.lock:
        for r in load_runs(p):
            if r.get("id") not in gone and r.get("id") not in seen:
                continue
            for c in r.get("created", []):
                if c.get("n") in gone.get(r["id"], ()) and c.get("state") in ("live", "failed"):
                    c.update(state="removed", removed_in=by, gone_read=_now())
                    marked.append((r["id"], c.get("n")))
                elif c.get("n") in seen.get(r["id"], ()):
                    c["read_ok"] = True
            save(p, r)
    return marked


STALE_SECONDS = 24 * 3600
"""A live create older than this is read again by `awb lab run status` (at most once in this time)."""
STALE_READS = 20
"""At most this many reads in one status."""


def _age(text) -> float | None:
    try:
        return time.time() - datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def reread_stale(svc, p, project: str | None) -> list[tuple]:
    """`awb lab run status`: a create listed live for more than a day is read once (GET through the key service with
    the run's own login); one the read proves gone is set to removed (`removed_in` "status read"), so the record
    stops saying live for what the cloud says is gone (a rule deleted with its group, a resource deleted in the
    console). A 404 is proof only for a known read route or after the read answered 200 once (`_mark_gone`), so a
    create whose delete path cannot be read stays live and the end still deletes it. Each create is read at most
    once a day, at most STALE_READS per status; a kept create, a tenant that cannot be signed for and a record of
    unknown age are left alone. Returns the (run, n) marked."""
    picked: dict[tuple, list[tuple]] = {}
    count = 0
    with svc.lab.lock:
        for r in load_runs(p):
            if project is not None and r.get("project") != project:
                continue
            touched = False
            for c in r.get("created", []):
                if count >= STALE_READS:
                    break
                d = c.get("delete") or {}
                age, last = _age(c.get("at")), _age(c.get("read_at")) if c.get("read_at") else None
                if c.get("state") not in ("live", "failed") or not d.get("path") or age is None \
                        or age < STALE_SECONDS or (last is not None and last < STALE_SECONDS):
                    continue
                c["read_at"] = _now()
                touched = True
                picked.setdefault((r["tenant"], r["project"]), []).append((r["id"], c.get("n"), dict(d),
                                                                           bool(c.get("read_ok"))))
                count += 1
            if touched:
                save(p, r)
    marked = []
    for (alias, code), items in picked.items():
        try:
            _t, login = _tenant(svc, alias, code)
        except Exception:                               # noqa: BLE001 - a tenant that cannot sign reads nothing
            continue
        marked += _mark_gone(svc, p, alias, login, items, "status read")
    return marked


def settle_ended(svc, p, project: str | None) -> list[tuple]:
    """`awb lab run status`: the "not recorded" rows of an ended run are settled as its end settles them, with reads
    alone (`_settle_unrecorded`, `_settle_cluster_objects`, `_settle_children`). The end learnt these rules after many
    runs had ended, so a node of a gone cluster or the config of a gone identity provider stayed in `awb owner status`
    for weeks (2026-12-24: 17 rows of three projects). The reads work on a copy: only a row they prove gone is taken
    over; an item found as the run's own stays "not recorded", because only an end may delete it. Each run once a day,
    never on a customer tenant. Returns the (run, n) closed."""
    marked: list[tuple] = []
    for run in load_runs(p):
        last = _age(run.get("settle_read_at")) if run.get("settle_read_at") else None
        if run.get("state") != "ended" or (project is not None and run.get("project") != project) \
                or (last is not None and last < STALE_SECONDS) \
                or not any(c.get("state") == "unrecorded" for c in run.get("created", [])) \
                or _is_customer(svc, run.get("tenant")):
            continue
        work = copy.deepcopy(run)
        try:
            _t, login = _tenant(svc, run["tenant"], run["project"])
            _settle_unrecorded(svc, work, run["tenant"], login, p)
            _settle_cluster_objects(svc, work, run["tenant"], login)
            _settle_children(work)
        except Exception:                               # noqa: BLE001 - a tenant that cannot sign settles nothing
            continue
        gone = {c.get("n"): c for c in work.get("created", []) if c.get("state") == "removed" and c.get("n")}
        with svc.lab.lock:
            now = next((r for r in load_runs(p) if r.get("id") == run["id"] and r.get("state") == "ended"), None)
            if now is None:
                continue
            for c in now.get("created", []):
                if c.get("state") == "unrecorded" and c.get("n") in gone:
                    proof = gone[c["n"]]
                    c.update(state="removed", removed_in="status read", note=proof.get("note"),
                             settled=proof.get("settled") or {"read": proof.get("note"), "at": _now()})
                    c.pop("doubt", None)
                    c.pop("error", None)
                    marked.append((run["id"], c["n"]))
            now["settle_read_at"] = _now()
            save(p, now)
    return marked


def _removed_elsewhere(p, run: dict, method: str, service: str, path: str, query: dict, body,
                       proven: bool = True) -> list[tuple]:
    """A delete of this run that answered 2xx or 404 also ends a leftover of an earlier run of the project on the
    tenant (tcp-bytg ask 5): it is set to removed with the run that removed it, so `awb lab run status` stops listing
    it as live. A delete that is not `proven` (it answered a job) marks the leftover "unproven": the (run, n,
    delete) of each such one comes back for `_prove_now`."""
    doubted = []
    for other in load_runs(p):
        if other.get("id") == run.get("id") or other.get("project") != run.get("project") or \
                not tenantname.same(other.get("tenant"), run.get("tenant")):
            continue
        hit = False
        for c in other.get("created", []):
            if c.get("state") in ("live", "failed") and matches_delete(c, method, service, path, query, body):
                c.update(state="removed", removed_in=run.get("id"))
                if not proven:
                    c["unproven"] = True
                    doubted.append((other["id"], c.get("n"), dict(c.get("delete") or {})))
                hit = True
        if hit:
            save(p, other)
    return doubted


def keep_reason(value) -> str:
    if not isinstance(value, str):
        raise _refused(KEEP_REASON_LINE % REASON_MAX)
    text = re.sub(r"[\x00-\x1f\x7f|]+", " ", value).strip()
    if not 3 <= len(text) <= REASON_MAX:
        raise _refused(KEEP_REASON_LINE % REASON_MAX)
    return text


def entry_id(c: dict) -> str:
    """The platform id of a recorded create: the server of a batch delete or the last segment of its delete path."""
    d = c.get("delete") or {}
    servers = (d.get("body") or {}).get("servers") if isinstance(d.get("body"), dict) else None
    if isinstance(servers, list) and servers and isinstance(servers[0], dict) and servers[0].get("id"):
        return str(servers[0]["id"])
    if d.get("check") == "kms":
        return str(d["body"].get("key_id") or c.get("name") or "")
    if d.get("rid"):
        # a Terraform create whose end is an action (labtf.entry): the id it names, not the last segment
        return str(d["rid"])
    return str(d.get("path") or "").rstrip("/").rsplit("/", 1)[-1] or str(c.get("name") or "")


TARGET_PREFIX = "migr-vm-"
TARGET_GROUP = "migr-target-sg"
TARGET_LINE = ("refused: keep on a customer tenant takes only the target of a migration (the owner's word of "
               "2026-11-30): %s")
TARGET_LATER_LINE = ("refused: keep on a customer tenant takes only the target of a migration (migr-vm-*) or its own "
                     "volumes, recorded as such at their create: give keep with the create")
TARGET_USER_DATA = ("user_data", "user_data_text", "user_data_script", "key_name",
                    "personality", "metadata", "publicip")


def _volume_create(method: str, service: str, path: str) -> bool:
    return method == "POST" and service == "evs" and re.fullmatch(
        r"/v[0-9.]+/[^/]+/(?:cloud)?volumes", (path or "").split("?")[0]) is not None


def target_refusal(method: str, service: str, path: str, body, run: dict, read) -> str | None:
    """D3 of presentations/migrate-veeam/DESIGN.md (the owner's word of 2026-11-30): what a run on a customer tenant
    may keep. None for (a) a server create named migr-vm-* from a public image, with no user data, key pair, injected
    file, metadata or public IP, in the group migr-target-sg alone, and (b) a volume create named after a server of
    (a) this run recorded (`<server name>-...`); else the reason. `read(service, path)` is a GET of the run
    answering (status, data). A keyed server is refused before this (KEYED_KEEP_LINE)."""
    if projecttags.server_create(method, service, path):
        server = body.get("server") if isinstance(body, dict) else None
        if not isinstance(server, dict):
            return "the create carries no server"
        name = server.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"migr-vm-[a-z0-9][a-z0-9-]{0,40}", name):
            return "a target server is named migr-vm-<label>"
        odd = [k for k in TARGET_USER_DATA if k in server]
        if odd:
            return "a target server takes no %s" % ", ".join(odd)
        if server.get("count", 1) != 1:
            return "a target server is one server: count 1"
        groups = server.get("security_groups")
        if not (isinstance(groups, list) and len(groups) == 1 and isinstance(groups[0], dict)
                and isinstance(groups[0].get("id"), str) and re.fullmatch(r"[A-Za-z0-9-]{1,64}", groups[0]["id"])):
            return "a target server is in one security group, %s, given by its id" % TARGET_GROUP
        st, data = read("vpc", "/v1/{project_id}/security-groups/%s" % groups[0]["id"])
        group = (data or {}).get("security_group") if isinstance(data, dict) else None
        if st != 200 or not isinstance(group, dict) or group.get("name") != TARGET_GROUP:
            return "the security group of a target server is %s" % TARGET_GROUP
        image = server.get("imageRef")
        if not isinstance(image, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,64}", image):
            return "a target server names its public image by id (imageRef)"
        st, data = read("ims", "/v2/images/%s" % image)
        if st != 200 or not isinstance(data, dict) or not (
                data.get("visibility") == "public" or data.get("__imagetype") == "gold"):
            return "a target server boots a public image"
        return None
    if _volume_create(method, service, path):
        volume = body.get("volume") if isinstance(body, dict) else None
        name = volume.get("name") if isinstance(volume, dict) else None
        targets = [str(c.get("target_name") or "") for c in (run or {}).get("created", [])
                   if c.get("target") and str(c.get("target_name") or "").startswith(TARGET_PREFIX)
                   and c.get("state") in ("live", "kept")]
        if not isinstance(name, str) or not any(name.startswith(t + "-") for t in targets):
            return "a kept volume is named after the target server of this run (migr-vm-<label>-...)"
        if any(k in volume for k in ("imageRef", "snapshot_id", "backup_id", "source_volid")):
            return "a kept volume is a new empty volume"
        return None
    return "only a target server (migr-vm-*) and its own volumes"


def _keep_check(svc, project: str, alias: str, rows: list[dict], anchored: str | None,
                target: bool | None = None) -> None:
    if _is_customer(svc, alias):
        if target:
            return                  # D3: checked by target_refusal; no RESOURCES.md anchor on a customer tenant
        raise _refused(TARGET_LATER_LINE if target is False else KEEP_TENANT_LINE % " and ".join(ALLOWED))
    if not anchored and not tenant_listed(rows, alias):
        raise _refused(KEEP_ANCHOR_LINE % (project, alias))


def mark_kept(c: dict, reason: str) -> dict:
    c.update(state="kept", reason=reason, kept_at=_now(), kept_ts=time.time())
    d = c.get("delete") or {}
    return {"n": c.get("n"), "label": c["label"], "id": entry_id(c), "region": d.get("region"), "reason": reason}


def _tag_after(svc, signer, run_id: str, alias: str, project: str, service: str, path: str, data, how: str,
               scope, neutral: str | None = None) -> str:
    """What holds for the tag of a create of the run that answered 2xx (as keys.Service._tag_after); `neutral` is
    the expiry of a customer tenant's neutral pair."""
    if how == "after":
        call = projecttags.after_call(service, path, data, project, neutral)
        if call is None:
            how = "untagged (no id in the answer)"
        else:
            try:
                st = _send(svc, signer, run_id, call[0], call[1], call[2], {}, call[3], {}, scope, None, None)[0]
                if 200 <= st < 300:
                    return "after"
                how = "untagged (tag call %s)" % st
            except LabAdminError:
                how = "untagged (tag call failed)"
    if how == "inline":
        return how
    projecttags.note_untagged(alias, project, service, path, how)
    return "untagged"


LISTED_MAX = 5
LISTED_WORD_LINE = ("refused: --listed opens an old resource that does not carry the project code only with the owner's "
                    "words that order it: give them with --owner-word, quoted exactly")
LISTED_ROW_LINE = ("refused: %s is no live row of RESOURCES.md of %s%s: --listed takes only a resource the project "
                   "lists by its id (or name) in the id column")
LISTED_NAME_LINE = "refused: --listed takes 1 to %d names of 3 to 63 letters, digits, dots, dashes or underscores" \
    % LISTED_MAX
LISTED_OLD_LINE = ("refused: %s is an old resource listed for this run (--listed): a call may list it, read it, empty "
                   "it and delete it, nothing else")
_TENANT_WORD_RE = re.compile(r"(?<![a-z0-9-])(?:tcp|test)-[0-9]{5}(?![a-z0-9-])")


def old_listed(svc, project: str, alias: str, req: dict) -> list[dict]:
    """The old resources a run may list, empty and delete although their names do not carry the project code (dev
    ask 2026-12-09-tcp-j5sy-1): each name of `listed` must be the id of a live row of the project's RESOURCES.md (on
    this tenant when the row names a tenant) and the start must carry the owner's words (`owner_word`) that order
    it. Refused with one line otherwise. Records {name, handle, owner_word, at} for the run."""
    from awb import ownerword

    names = req.get("listed")
    if not isinstance(names, list) or not 1 <= len(names) <= LISTED_MAX or not all(
            isinstance(n, str) and NAME_RE.match(n) and len(n) >= 3 for n in names):
        raise _refused(LISTED_NAME_LINE)
    try:
        word = ownerword.clean(req.get("owner_word"))
    except ownerword.WordError:
        raise _refused(LISTED_WORD_LINE) from None
    rows = listed_rows(svc, project)
    out = []
    for name in dict.fromkeys(n.lower() for n in names):
        row = next((r for r in rows if (r.get("id") or "").strip("`").strip() == name), None)
        text = " ".join(str(v) for v in row.values()) if row else ""
        if row is None or (_TENANT_WORD_RE.search(text) and not tenantname.mentioned(text, alias)):
            raise _refused(LISTED_ROW_LINE % (name, project, " on %s" % alias if row is not None else ""))
        out.append({"name": name, "handle": row.get("handle") or name, "owner_word": word, "at": _now()})
    return out


def _listed_old(run: dict | None, bucket: str) -> bool:
    return any(o.get("name") == bucket for o in (run or {}).get("listed_old") or [] if isinstance(o, dict))


def _prove_old_gone(svc, p, project: str, alias: str, signer, run_id: str, bucket: str) -> dict:
    """The read after the delete of an old listed bucket: HEAD of the bucket must answer 404. The result goes into
    the run's listed_old record (gone, the status of the read, the time) and into the answer."""
    try:
        status = _send(svc, signer, run_id, "HEAD", "obs", "/" + bucket, {}, None, {}, None, None, None)[0]
    except LabAdminError:
        status = 0
    with svc.lab.lock:
        run = open_run(p, project, alias)
        for o in (run or {}).get("listed_old") or []:
            if o.get("name") == bucket:
                o.update(gone=status == 404, read=status, read_at=_now())
        if run is not None:
            save(p, run)
    return {"name": bucket, "gone": status == 404, "read": status}


def listed_old_refusal(method: str, path: str, query: dict, copy_source: bool) -> str | None:
    """None when an OBS call on an old listed bucket only lists, reads, empties or deletes it: GET and HEAD, DELETE of
    an object or of the bucket, the multi-object delete (POST /BUCKET?delete) and the abort of a multipart upload
    (DELETE with uploadId). A copy from it, a PUT or any other POST is refused."""
    if copy_source:
        return "copy"
    if method in ("GET", "HEAD", "DELETE"):
        return None
    if method == "POST" and path.strip("/").count("/") == 0 and "delete" in query:
        return None
    return "write"


OBS_FENCE_LINE = ("refused: a lab call reaches only a bucket named after the project (%s-...) or one this run made: "
                  "%s is neither")
OBS_EXISTS_LINE = "refused: the bucket %s is there already and no bucket of %s: a lab run makes only a new bucket"
COPY_SOURCE_HEADERS = ("x-obs-copy-source", "x-amz-copy-source")
_OBS_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]\Z")
_OTHER_PROJECT_RE = re.compile(r"^%s-" % codes.TCP_PROJECT_WIDE)


def obs_bucket_refusal(svc, p, alias, project: str, bucket: str, run: dict | None, customer: bool) -> str | None:
    """The one bucket rule of an OBS call a lab run sends with the admin credential (G3 of the attacker review of
    2026-11-28), None when the project may reach `bucket`, "new" when only as a bucket it makes now, else the line
    of the refusal. The exchange buckets never; a bucket the owner granted (awb/tcp/bucketgrant.py) only for its
    holder; on a lab tenant else only a bucket named after the project (<code>-...), one the open run made and
    still records or one the project kept. A customer tenant in write mode holds the customer's buckets under their
    own names (TW3) and keeps them."""
    from awb.tcp import bucketgrant, labobs

    if not isinstance(bucket, str) or not _OBS_BUCKET_RE.match(bucket):
        return "refused: a bucket name is 3 to 63 lowercase letters, digits, dots and dashes"
    if bucket in svc.exchange_buckets():
        return "the exchange buckets are reached through awb xchg only"
    holder = svc._bucket_holder(alias, bucket)
    if holder is not None:
        return None if holder == project else bucketgrant.REFUSED_LINE % bucket
    if customer or bucket.startswith(project + "-"):
        return None
    if bucket.startswith(labobs.LINK_PREFIX) or _OTHER_PROJECT_RE.match(bucket):
        return OBS_FENCE_LINE % (project, bucket)
    path = "/" + bucket
    made = any(call_bucket(c) and c.get("state") in ("live", "kept", "failed", "left")
               and (c.get("delete") or {}).get("service") == "obs" and (c.get("delete") or {}).get("path") == path
               for c in (run or {}).get("created", []))
    if made or any(r.get("name") == bucket and tenantname.same(r.get("tenant"), alias)
                   for r in load_kept(p, project)):
        return None
    return "new"


def _obs_fence(svc, p, alias, project: str, run: dict, customer: bool, region: str, method: str, path: str,
               query: dict, headers: dict) -> None:
    """Refuse an OBS lab call on a bucket that is not the project's (obs_bucket_refusal): the bucket of the path
    and the bucket a copy source header names. A bucket of another name is made only when it is not there yet: the
    create of a bucket that exists answers 200 and would turn the owner's bucket into one the run made."""
    from awb.tcp import labobs

    targets = []
    bucket = urllib.parse.unquote(path[1:].partition("/")[0])
    if bucket:
        targets.append((bucket, method == "PUT" and path.rstrip("/") == "/" + bucket and not query, False))
    if bucket and customer and method not in ("GET", "HEAD") and labobs._is_kit_bucket(svc, alias, bucket):
        # D1: the objects of the kit bucket change only through awb lab obs put --kit; no delete, bucket, policy or
        # ACL call of a run reaches it
        raise _refused(KIT_CALL_LINE % (bucket, alias))
    for k, v in headers.items():
        if k.lower() in COPY_SOURCE_HEADERS:
            targets.append((urllib.parse.unquote(v).lstrip("/").partition("/")[0].partition("?")[0], False, True))
    for bucket, create, copy in targets:
        if not customer and _listed_old(run, bucket) and svc._bucket_holder(alias, bucket) is None \
                and bucket not in svc.exchange_buckets():
            # dev ask 2026-12-09-tcp-j5sy-1: an old bucket the project lists and the owner's word of the start names
            if listed_old_refusal(method, path, query, copy) is not None:
                raise _refused(LISTED_OLD_LINE % bucket)
            continue
        line = obs_bucket_refusal(svc, p, alias, project, bucket, run, customer)
        if line is None:
            continue
        if line != "new" or not create:
            raise _refused(OBS_FENCE_LINE % (project, bucket) if line == "new" else line)
        try:
            status = labobs._Obs(svc, {"tenant": alias, "project": project, "region": region}).small(
                "HEAD", "/" + bucket)[0]
        except LabAdminError as err:
            raise _refused(str(err)) from None
        if status != 404:
            raise _refused(OBS_EXISTS_LINE % (bucket, project))


OBJECT_LOCK_LINE = ("refused: PUT ?object-lock sets the WORM policy of a bucket this run made, and %s is not one "
                    "(the end could not delete what it locks)")
RETENTION_LINE = "refused: ?retention is read only (GET) in a lab run: the end cannot delete an object it locks longer"
LOCK_HEADER = "x-obs-bucket-object-lock-enabled"
"""The header of a bucket create that turns WORM on (OBS API reference, Creating a Bucket)."""


def call_bucket(c: dict) -> bool:
    """True for the record of an OBS bucket a call of the run made: its own create, or that create after a Terraform
    import adopted it (origin "call", labtf._adopt; a record adopted before the marker names it by "adopted"). A
    bucket Terraform made from the start is none (ask 2026-12-15-tcp-bqxi-23)."""
    return c.get("label") == "obs bucket" or (c.get("label") == "terraform obs bucket" and (
        c.get("origin") == "call" or bool(c.get("adopted"))))


def _run_bucket(run: dict, bucket: str) -> dict | None:
    """The live record of the OBS bucket `bucket` the run made by a call (also after its import into Terraform),
    None when it made none of that name."""
    return next((c for c in (run or {}).get("created", []) if call_bucket(c)
                 and c.get("state") in ("live", "failed") and (c.get("delete") or {}).get("service") == "obs"
                 and (c.get("delete") or {}).get("path") == "/" + bucket), None)


def object_lock_refusal(run: dict, method: str, path: str, query: dict) -> str | None:
    """The WORM rule of an OBS lab call (ask 2026-12-15-tcp-bqxi-9): GET ?object-lock and GET ?retention pass the
    bucket fence as any read; PUT ?object-lock only on a bucket this run made; ?retention never with another method."""
    keys_ = set(query or {})
    segs = _segs(path)
    if "retention" in keys_ and method not in ("GET", "HEAD"):
        return RETENTION_LINE
    if "object-lock" in keys_ and method not in ("GET", "HEAD"):
        bucket = urllib.parse.unquote(segs[0]) if segs else ""
        if method != "PUT" or len(segs) != 1 or _run_bucket(run, bucket) is None:
            return OBJECT_LOCK_LINE % (bucket if _OBS_BUCKET_RE.match(bucket) else "that bucket")
    return None


def mark_worm(run: dict, made: list[dict], method: str, path: str, query: dict, headers: dict, status: int) -> None:
    """Note on the record of a bucket the run made that WORM is on: its create carried x-obs-bucket-object-lock-enabled
    or a PUT ?object-lock of the run took. The end then deletes its versions and leaves what is under retention
    (labobs.worm_left)."""
    if not 200 <= status < 300 or method != "PUT":
        return
    segs = _segs(path)
    if len(segs) != 1:
        return
    lock = any(k.lower() == LOCK_HEADER and str(v).strip().lower() == "true" for k, v in (headers or {}).items())
    if lock and not query:
        for m in made:
            if m.get("label") == "obs bucket":
                m["worm"] = True
    if "object-lock" in (query or {}):
        c = _run_bucket(run, urllib.parse.unquote(segs[0]))
        if c is not None:
            c["worm"] = True
            # an imported bucket of a call: the end empties it by version (labobs.worm_left), not the Terraform rule
            # of a WORM bucket that stays (labtf.TF_KEPT)
            c.pop("kept_if", None)
            c.pop("kept_word", None)


HELPER_GROUP = "migr-helper-sg"
STANDING_EGRESS = ("100.125.0.0/16", "169.254.169.254/32")
EGRESS_MAX_MINUTES = 60
EGRESS_WORD_LINE = ("refused: an egress rule of %s beyond the platform services (100.125.0.0/16, the metadata address) "
                    "opens the helper to the internet: the owner decides it per case; give his words with owner_word "
                    "(labclient.call) or --egress-owner-word of awb lab migrate-veeam run")
EGRESS_MINUTES_LINE = "refused: an egress window takes 1 to %d minutes (egress_minutes)" % EGRESS_MAX_MINUTES


def _rule_create(method: str, service: str, path: str, body) -> dict | None:
    """The rule of a security group rule create (v1, v3 or neutron form), None for any other call."""
    if method != "POST" or service != "vpc" or not (path or "").split("?")[0].rstrip("/").endswith(
            "security-group-rules") or not isinstance(body, dict):
        return None
    rule = body.get("security_group_rule")
    return rule if isinstance(rule, dict) else None


def egress_needs_word(rule: dict) -> bool:
    """True for an egress rule whose remote is not one of the platform addresses a helper always reaches."""
    if rule.get("direction") != "egress":
        return False
    if rule.get("remote_group_id") or rule.get("remote_address_group_id"):
        return True
    return rule.get("remote_ip_prefix") not in STANDING_EGRESS


def close_expired_egress(svc, now: float | None = None) -> list[str]:
    """D2: delete every egress rule a run opened with the owner's word once its window is over, whatever the session
    does; the run end and the end of a keyed run (keyed_run_seconds) delete it as well. Returns the ids deleted; a
    failure is left for the next request."""
    now = time.time() if now is None else now
    p = svc.paths_fn()
    with svc.lab.lock:
        due = [(r, c) for r in load_runs(p) if r.get("state") == "open" for c in r.get("created", [])
               if c.get("egress") and c.get("state") == "live" and now > float(c.get("egress_until") or 0)]
    gone = []
    for run, c in due:
        try:
            _tenant_, login = _tenant(svc, run["tenant"], run["project"])
            d = c["delete"]
            signer = auth(svc, run["tenant"], login, d.get("region") or _regions(svc, run["tenant"])[0])
            status, _h, _raw, _e = _send(svc, signer, run["id"], d["method"], d["service"], d["path"],
                                         d.get("query") or {}, d.get("body"), {}, None, None, None)
        except Exception:
            continue
        if 200 <= status < 300 or status == 404:
            with svc.lab.lock:
                current = next((r for r in load_runs(p) if r.get("id") == run["id"]), None)
                for x in (current or {}).get("created", []):
                    if x.get("n") == c.get("n") and x.get("state") == "live":
                        x.update(state="removed", removed_by="egress window closed")
                if current is not None:
                    save(p, current)
            svc._log("-", run["tenant"], "admin", "DELETE", "vpc", d.get("region") or "-",
                     "%s egress window closed" % status, run["project"])
            gone.append(entry_id(c))
    return gone


KIT_CALL_LINE = ("refused: %s is the kit bucket of %s: a lab call reads it (GET, HEAD) and nothing else; its objects "
                 "change only through awb lab obs put --kit")
KEYED_KEEP_LINE = "refused: a server with the tenant key in its user data is never kept past the run"
KEYED_RUN_SECONDS = (95 + 20) * 60
"""S5 of REVIEW-SQLBACKUP-F5: a lab run that holds a live server with the tenant key in its user data is ended by
the key service once it is this old (the budget and the teardown of sql-backup-obs). The default of every tenant;
KEYED_RUN_SECONDS_BY_TENANT raises it for a named tenant."""
KEYED_RUN_SECONDS_BY_TENANT = {
    # The owner's word of 2026-12-15 for tcp-bytg: "да, 720 минут для RDSMA01 И для подобных машин там будут машины с
    # дисками по терабайту, поэтому открывай на более длительное время." A Veeam restore of 647 GiB to 1 TB takes
    # about 61 min of download and 116 min of restore, more for bigger disks.
    "bytg-key": 720 * 60,
}
"""The keyed run budget of a tenant that differs from KEYED_RUN_SECONDS, by tenant alias. A fixed table of the code:
no command and no file a project can change raises it."""


def keyed_run_seconds(tenant) -> int:
    """The keyed run budget of `tenant` (S5): its row of KEYED_RUN_SECONDS_BY_TENANT, under its own name or its
    other name (tenantname.names), else KEYED_RUN_SECONDS."""
    for name in sorted(tenantname.names(tenant)):
        if name in KEYED_RUN_SECONDS_BY_TENANT:
            return KEYED_RUN_SECONDS_BY_TENANT[name]
    return KEYED_RUN_SECONDS


def holds_keyed(run: dict) -> bool:
    """True while the run holds a live server with a key in its user data (S5)."""
    return any(c.get("keyed") and c.get("state") == "live" for c in run.get("created", []))


def end_stale_keyed(svc, now: float | None = None) -> list[str]:
    """End every open lab run that holds a live keyed server and is older than the keyed run budget of its tenant
    (keyed_run_seconds): its deletes run as in `awb lab run end`. Called at each lab_run and lab_call request, so a
    run nobody ends does not keep the key alive for good. Returns the ids of the runs it ended; a failure is left for
    the next request."""
    now = time.time() if now is None else now
    p = svc.paths_fn()
    with svc.lab.lock:
        stale = [r for r in load_runs(p) if r.get("state") == "open"
                 and now - float(r.get("started_ts") or now) > keyed_run_seconds(r.get("tenant"))
                 and holds_keyed(r)]
    ended = []
    for run in stale:
        try:
            _tenant_, login = _tenant(svc, run["tenant"], run["project"])
            _end(svc, run, run["tenant"], login, p)
        except Exception:
            continue
        with svc.lab.lock:
            run["state"], run["ended"] = "ended", _now()
            run["ended_by"] = "the key service: a server with the tenant key outlived the budget"
            save(p, run)
            svc.lab.forget(run["id"])
        ended.append(run["id"])
    return ended


def serve_call(svc, req: dict, uid: int, caller) -> dict:
    """The op lab_call: one call of a session inside its open run."""
    from awb.tcp import keys

    end_stale_keyed(svc)
    close_expired_egress(svc)
    project = _project(svc, req, uid, caller)
    alias = req.get("tenant")
    tenant, login = _tenant(svc, alias, project)
    customer = _is_customer(svc, alias)
    method, service, path, query, body, headers = _check_call(req)
    domain_write = labdomain.kind(method, service, path)
    if domain_write is not None and customer:
        raise _refused(labdomain.CUSTOMER_LINE)
    if public_acl(method, service, query, body, headers):
        raise _refused(PUBLIC_ACL_LINE)
    p = svc.paths_fn()
    with svc.lab.lock:
        run = open_run(p, project, alias)
    if run is None or req.get("run") != run["id"]:
        raise _refused(NO_RUN_LINE % (project, alias, alias))
    regions = _regions(svc, alias)
    region = req.get("region") or regions[0]
    if region == "eu-nl" and not customer:
        raise _refused(REGION_CLOSED_LINE)
    if region not in regions:
        raise _refused("the region is not one of the tenant's: leave it out or name one of %s" % ", ".join(regions))
    if service == "obs":
        _obs_fence(svc, p, alias, project, run, customer, region, method, path, query, headers)
        line = object_lock_refusal(run, method, path, query)
        if line:
            raise _refused(line)
    scope = req.get("scope")
    if scope == "domain":
        if customer or not (method == "GET" and service in DOMAIN_READ_SERVICES or domain_write is not None):
            raise _refused(DOMAIN_SCOPE_LINE % " and ".join(DOMAIN_READ_SERVICES))
    elif scope is not None and (not isinstance(scope, str) or not _SCOPE_RE.match(scope)):
        raise _refused("a scope is a project name (eu-de, eu-de_<suffix>) or its id")
    held_token = held_cred = None
    extra = {}
    for k, v in headers.items():
        low = k.lower()
        if low == "x-auth-token":
            held_token = svc.lab.find(run["id"], "token", v)
            if held_token is None:
                raise _refused("refused: X-Auth-Token takes only a token an answer of this run carried, in its "
                               "shortened form")
        elif low in BLOCKED_HEADERS or low.startswith("x-obs-security"):
            raise _refused("refused: the header %s is set by the key service" % k)
        else:
            extra[k] = v
    if req.get("credential") is not None:
        held_cred = svc.lab.find(run["id"], "cred", req.get("credential"))
        if held_cred is None:
            raise _refused("refused: credential takes only the shortened access key of a temporary key this run got")
    # a token or key from an assume_role, or got with one, belongs to the delegating account (an agency)
    foreign = any(svc.lab.find(run["id"], "foreign", "foreign:" + v) is not None
                  for v in (req.get("credential"), headers.get("X-Auth-Token"), headers.get("x-auth-token"))
                  if isinstance(v, str))
    if service == "iam" and isinstance(body, (dict, list)) and "assume_role" in json.dumps(body):
        foreign = True
    rows = listed_rows(svc, project) if method not in ("GET", "HEAD") else []
    listed = listed_targets(rows, method, path, body)
    if listed and req.get("delete_listed") is not True:
        raise _refused(LISTED_DELETE_LINE % (listed[0]["handle"], project))
    anchored = anchor(rows, path, body) if method in ("POST", "PUT", "PATCH") else None
    reason = None
    if req.get("keep") is not None and keys._holds_key(body, keys.USER_DATA_SCRIPT):
        raise _refused(KEYED_KEEP_LINE)
    target = False
    if customer and isinstance(body, dict) and (
            req.get("keep") is not None or projecttags.server_create(method, service, path) and isinstance(
                body.get("server"), dict) and str(body["server"].get("name") or "").startswith(TARGET_PREFIX)
            or _volume_create(method, service, path)):
        # D3: a target of a migration (or its own volume) may stay past the run; it is recorded as such at create
        def target_read(rservice, rpath):
            st, _h, raw, _e = _send(svc, auth(svc, alias, login, region),
                                    run["id"], "GET", rservice, rpath, {}, None, {}, None, None, None)
            return st, _parse(rservice, st, raw)[0]

        why = target_refusal(method, service, path, body, run, target_read)
        target = why is None
        if req.get("keep") is not None and why is not None:
            raise _refused(TARGET_LINE % why)
    egress_word = egress_until = None
    rule = _rule_create(method, service, path, body) if customer else None
    if rule is not None and egress_needs_word(rule):
        # D2 (the owner's word of 2026-11-30): internet egress of the migration helper is his decision per case
        gid = rule.get("security_group_id")
        st, _h, raw, _e = _send(svc, auth(svc, alias, login, region), run["id"], "GET", "vpc",
                                "/v1/{project_id}/security-groups/%s" % gid, {}, None, {}, None, None, None) \
            if isinstance(gid, str) and re.fullmatch(r"[A-Za-z0-9-]{1,64}", gid) else (0, {}, b"", "")
        group = (_parse("vpc", st, raw)[0] or {}).get("security_group") if st == 200 else None
        if not isinstance(group, dict) or group.get("name") == HELPER_GROUP:
            from awb import ownerword

            try:
                egress_word = ownerword.clean(req.get("owner_word"))
            except ownerword.WordError:
                raise _refused(EGRESS_WORD_LINE % HELPER_GROUP) from None
            minutes = req.get("egress_minutes", 30)
            if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= EGRESS_MAX_MINUTES:
                raise _refused(EGRESS_MINUTES_LINE)
            egress_until = time.time() + 60 * minutes
            if req.get("keep") is not None:
                raise _refused("refused: an egress rule of the helper is never kept past the run")
    if req.get("keep") is not None:
        reason = keep_reason(req.get("keep"))
        _keep_check(svc, project, alias, rows, anchored, target if customer else None)
    drawn: list[str] = []
    with_key = False
    # obs-ak and obs-sk of the script of a user_data_script, rendered by the key service: the lab key of a test
    # tenant; on a customer tenant only its narrow helper key, never the write key (the owner's word of 2026-11-30).
    # `pair` signs the image check of the create.
    pair = login if "ak" in login else (tenant.get("roles") or {}).get("lab")
    if isinstance(body, (dict, list)):
        script = keys.keyed_script(body)
        body, with_key = keys.with_user_data(body, method, service, path, pair, project=project, region=region,
                                             fill_pairs=tenant.get("roles"), alias=alias,
                                             fill_role=keys.HELPER_ROLE if customer else None,
                                             text_secrets=tenant.get("secrets") if customer else None)
        if with_key:
            keys.keyed_name_check(body)
            if customer and not (tenant.get("roles") or {}).get(keys.HELPER_ROLE):
                raise _refused(keys.KEYED_CUSTOMER_LINE % (alias, alias))
            if script != "sqlbackup" and svc._bucket_tenant_named(alias):
                raise _refused(keys.KEYED_BUCKET_TENANT_LINE % alias)
            if req.get("keep") is not None:
                # S5: a server with the tenant key never stays past the end of its run
                raise _refused(KEYED_KEEP_LINE)
        # a secret of a customer tenant fills only the user_data_text of its keyed helper (above), no other field
        body = keys.fill(body, {} if customer else tenant.get("secrets", {}), drawn=drawn)
    signer = auth(svc, alias, login, region)
    if domain_write is not None:
        # dev ask 2026-12-10-tcp-bqxi-12: the enterprise project and its grants, each with its end action
        def role_names(role_id):
            try:
                st, _h, raw, _e = _send(svc, signer, run["id"], "GET", "iam", "/v3/roles/%s" % role_id, {}, None, {},
                                        None, None, None)
            except LabAdminError:
                return None
            role = (_parse("iam", st, raw)[0] or {}).get("role") if st == 200 else None
            return [str(role.get("name") or ""), str(role.get("display_name") or "")] if isinstance(role, dict) \
                else None

        with svc.lab.lock:
            now = open_run(p, project, alias) or run
        why = labdomain.refusal(domain_write, now, project, path, body, role_names)
        if why:
            raise _refused(why)

    def read(where, rpath, rquery):
        st, _h, raw, _e = _send(svc, auth(svc, alias, login, where), run["id"], "GET", "ecs", rpath, rquery or {},
                                None, {}, None, None, None)
        data, _t, _c = _parse("ecs", st, raw)
        return st, data

    refusal = svc.keyed_refusal(alias, method, service, path, query, body, read)
    if refusal:
        raise _refused(refusal)
    tagged = neutral = None
    if method in ("POST", "PUT", "PATCH"):
        # PT: every create of the run carries the awb-project tag of its project (awb/tcp/projecttags.py)
        other = [v for v in projecttags.carried(method, service, path, body) if v != project]
        if other:
            raise _refused(FOREIGN_TAG_LINE % (project, project))
        # the owner's word of 2026-11-30: a customer tenant gets purpose=migration and expiry, never the tool name or
        # a project code; the project of the resource is the grant of the tenant and this run's record
        neutral = projecttags.neutral_expiry(method, service, path, body) if customer else None
        body, tagged = projecttags.inject(method, service, path, body, project, neutral)
        if tagged == "untagged" and projecttags.server_create(method, service, path):
            raise _refused(ECS_UNTAGGED_LINE % (projecttags.NEUTRAL_PURPOSE[0] if customer else projecttags.KEY,
                                                project))
        if customer:
            line = projecttags.neutral_refusal(alias, method, service, path, body, query)
            if line:
                raise _refused(line)
    absent = False
    try:
        if method in ("PUT", "PATCH") and not held_token and not held_cred:
            st, _h, _r, _e = _send(svc, signer, run["id"], "HEAD" if service == "obs" else "GET", service, path,
                                   query, None, {}, scope, None, None)
            absent = st == 404
        status, rh, raw, expanded = _send(svc, signer, run["id"], method, service, path, query, body, extra, scope,
                                          held_token, held_cred, **({"foreign": True} if foreign else {}))
    except LabAdminError as err:
        if with_key:
            svc.note_keyed(alias, region, body, None)
        svc._log(uid, alias, "admin", method, service, region, "failed", project)
        raise _refused(str(err)) from None
    data, text, cut = _parse(service, status, raw)
    if with_key:
        # F2: no lease of the tenant while the server that holds the key in its user data lives
        svc.note_keyed(alias, region, body, data, status)
    if tagged and 200 <= status < 300:
        tagged = _tag_after(svc, signer, run["id"], alias, project, service, path, data, tagged, scope,
                            neutral if customer else None)
    tokens, creds = _temporaries(rh, data)
    with svc.lab.lock:
        for t in tokens:
            svc.lab.hold(run["id"], "token", t, labsecrets.short(t))
            if foreign:
                svc.lab.hold(run["id"], "foreign", True, "foreign:" + labsecrets.short(t))
        for c in creds:
            svc.lab.hold(run["id"], "cred", c, labsecrets.short(c[0]))
            if foreign:
                svc.lab.hold(run["id"], "foreign", True, "foreign:" + labsecrets.short(c[0]))
        run = open_run(p, project, alias) or run
        made = creates(method, service, expanded, query, status, data, region, absent, customer, extra, body)
        if method in ("PUT", "PATCH") and service != "obs":
            # a PUT below a resource the run made fills it and makes nothing of its own (tcp-bytg ask 5); an object
            # of a bucket stays a create of its own, the end deletes it before the bucket
            made = [m for m in made if m["delete"].get("check") in ("routes", "ep_roles") or not any(
                c.get("state") in ("live", "failed", "kept") and (c.get("delete") or {}).get("service") == service
                and under(m["delete"]["path"], (c.get("delete") or {}).get("path")) for c in run.get("created", []))]
        changed = change(method, service, expanded, status, absent) if not made else None
        if changed is not None and made_by_run(run, service, changed["path"]):
            changed = None          # a change of what the run made: the end removes the resource itself
        if changed is not None and in_own_cluster(run, service, extra):
            changed = None          # an object inside a cluster the run made goes with that cluster (2026-12-18-tcp-7zmx-3)
        acted = action_row(method, service, expanded, status) if not made and changed is None else None
        if acted is not None:
            add_action(run, acted)      # an action makes no resource: never a leftover, listed as an action
        if changed is not None:
            rows = run.setdefault("changed", [])
            same = next((c for c in rows if c.get("service") == service and c.get("path") == changed["path"]), None)
            if same is None:
                rows.append(dict(changed, calls=1, at=_now()))
            else:
                same["calls"] = int(same.get("calls") or 0) + 1
        n = len(run.get("created", []))
        kept = []
        if service == "obs":
            mark_worm(run, made, method, expanded, query, extra, status)
        parent = rule_parent(method, service, path, body)
        for i, m in enumerate(made, start=1):
            entry = dict({"state": "live"}, **m, n=n + i, at=_now())
            if parent:
                entry["parent"] = parent    # the platform deletes a rule with its security group
            if with_key:
                entry["keyed"] = True               # S5: the run ends by itself after keyed_run_seconds
            if anchored:
                entry["anchor"] = anchored
            if egress_word:
                entry.update(egress=True, egress_until=egress_until, owner_word=egress_word)
            if target and not with_key:
                entry["target"] = True      # D3: a target of a migration or its own volume; it may be kept
                if projecttags.server_create(method, service, path):
                    entry["target_name"] = body["server"]["name"]
            if reason and entry["state"] == "live":
                kept.append(mark_kept(entry, reason))
            elif reason and entry.get("job"):
                entry["keep_reason"] = reason       # a job answer sent with keep: the end deletes nothing of it
            run.setdefault("created", []).append(entry)
        doubted: list[tuple] = []
        if method in ("DELETE", "POST") and (200 <= status < 300 or status == 404):
            matched = False
            for c in run.get("created", []):
                if c.get("state") in ("live", "failed") and matches_delete(c, method, service, expanded, query, body,
                                                                           extra):
                    c["state"] = "removed"
                    if status == 404 or _async(data):
                        # a delete of the session that answered a job (the ECS batch delete) runs in the background
                        # and proves nothing yet: read now, else the status lists it and the end reads it again.
                        # So does a 404 (review of 2026-12-06, L5): the call may have gone to another region or
                        # another project scope than the record, where the id never was
                        c["unproven"] = True
                        doubted.append((run["id"], c.get("n"), dict(c.get("delete") or {})))
                    matched = True
            if method == "DELETE" and 200 <= status < 300 and not matched:
                # C-04: a create answered without a known id key is recorded by its base path only; a delete the
                # script sends below that path removed it, one record per delete. R-5: only a 2xx (a 404 proves
                # nothing), only a delete no recorded entry matched and only in the region of the record
                gone = next((c for c in run.get("created", []) if c.get("state") == "unrecorded"
                             and (c.get("delete") or {}).get("service") == service
                             and (c.get("delete") or {}).get("region") == region
                             and _header((c.get("delete") or {}).get("headers"), CLUSTER_HEADER)
                             == _header(extra, CLUSTER_HEADER)
                             and _segs(expanded)[:-1] == _segs((c.get("delete") or {}).get("path"))), None)
                if gone is not None:
                    gone["state"] = "removed"
            doubted += _removed_elsewhere(p, run, method, service, expanded, query, body,
                                          status != 404 and not _async(data))
        removed_listed = listed if listed and (200 <= status < 300 or status == 404) else []
        old_gone = None
        if service == "obs" and method == "DELETE" and (200 <= status < 300 or status == 404) \
                and _listed_old(run, _segs(path)[0] if len(_segs(path)) == 1 else ""):
            old_gone = _segs(path)[0]
        if removed_listed:
            mark_listed_removed(p, run, removed_listed)
        group = group_deleted(method, service, expanded, status)
        rule_reads = rules_of_group(p, run, group) if group else []
        run["calls"] = int(run.get("calls") or 0) + 1
        save(p, run)
    _prove_now(svc, p, alias, login, run["id"], doubted)
    old_proof = _prove_old_gone(svc, p, project, alias, signer, run["id"], old_gone) if old_gone else None
    if rule_reads:
        _mark_gone(svc, p, alias, login, rule_reads, run["id"])
    svc._log(uid, alias, "admin", method, service, region,
             "%s %s" % (status, keys.USER_DATA_LOG) if with_key else
             "%s egress with the owner's word" % status if egress_word else status, project)
    # the user data of a server never comes back, the key of the tenant may be in it: a note of its length instead
    answer = {"ok": True, "run": run["id"], "status": status, "headers": rh,
              "data": keys.without_user_data(data, keys.user_data_note),
              "text": keys.text_without_user_data(text, keys.user_data_note), "cut": cut,
              "path": expanded, "created": [m["label"] for m in made]}
    if changed is not None:
        answer["changed"] = [changed["label"]]
    if acted is not None:
        answer["action"] = [acted["label"]]
    if tagged:
        answer["tagged"] = tagged
    if egress_word:
        answer["egress"] = {"until": datetime.fromtimestamp(egress_until, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                            "owner_word": egress_word}
    if kept:
        answer["kept"] = kept
    if removed_listed:
        answer["listed_removed"] = [{"handle": g["handle"], "id": g["id"], "label": g["label"]}
                                    for g in removed_listed]
    if old_proof is not None:
        answer["listed_old_gone"] = old_proof
    shown, hidden = masks(login)
    # S2: the lab pair (and the sqlserver key) of the tenant are masked in every answer of the run, not only in that
    # of the keyed create
    hidden = hidden + ([pair["ak"], pair["sk"]] if pair and "ak" in pair and "sk" in pair else [])
    hidden = hidden + run_hidden(tenant, customer)
    return shorten_answer(answer, shown, svc.lab.values() + [v for c in creds for v in c] + tokens, drawn + hidden,
                          _login_names(tenant))


def _read_path(d: dict) -> str:
    """The path that reads what a recorded delete removes (the server of a batch delete by its id)."""
    servers = (d.get("body") or {}).get("servers") if isinstance(d.get("body"), dict) else None
    path = str(d.get("path") or "")
    if d.get("method") == "POST" and isinstance(servers, list) and servers and isinstance(servers[0], dict):
        return path.rsplit("/", 1)[0] + "/" + str(servers[0].get("id"))
    segs = _segs(path)
    if d.get("service") == "vpc" and len(segs) == 6 and segs[0] == "v1" and segs[2] == "vpcs" and segs[4] == "subnets":
        # VPC deletes a subnet below its VPC and reads it beside the VPCs: GET of the delete path answers 404 for a
        # subnet that is there (tcp-qg4v ask 2026-12-05-1; review of 2026-12-06, L3)
        return "/v1/%s/subnets/%s" % (segs[1], segs[5])
    return path


def _gone(svc, signer, run_id: str, d: dict) -> bool:
    """True when a read of the resource after its delete answers 404, or answers an ECS server in status DELETED
    (the platform still shows a deleted server for a while, tcp-s2z5 2026-11-25); False for any other answer or
    none."""
    return _read_gone(svc, signer, run_id, d)[0]


def _read_gone(svc, signer, run_id: str, d: dict) -> tuple[bool, int]:
    """(`_gone`, the HTTP status of the read; 0 when the read could not be sent)."""
    read = d.get("read") if isinstance(d.get("read"), dict) else None
    if d.get("check") == "kms":
        # describe-key is a POST with the key in its body; a key in pending deletion counts as gone
        try:
            status, _headers, raw, _path = _send(svc, signer, run_id, "POST", d["service"], read["path"], {},
                                                 {"key_id": d["body"]["key_id"]}, {}, None, None, None)
        except (LabAdminError, KeyError, TypeError):
            return False, 0
        return status == 404 or (status == 200 and _kms_gone(raw)), status
    try:
        # OBS reads with HEAD; a subresource that HEAD does not answer (the policy of a bucket) names GET
        obs_head = d["service"] == "obs" and not (read and read.get("method") == "GET")
        status, _headers, raw, _path = _send(svc, signer, run_id, "HEAD" if obs_head else "GET",
                                             d["service"], read["path"] if read else _read_path(d),
                                             (read.get("query") if read else d.get("query")) or {}, None,
                                             dict(d.get("headers") or {}), d.get("scope"), None, None)
    except LabAdminError:
        return False, 0
    if status == 404:
        return True, status
    if status == 200 and d.get("check") == "absent":
        # a list read (the associations of an ER route table, the trackers of CTS): gone when no value names it
        return _absent(raw, str(d.get("absent") or "")), status
    if status == 200 and d.get("check") == "eps":
        return _eps_disabled(raw), status
    if status == 200 and d.get("check") == "restored":
        # a domain setting of a Terraform run: back when the read answers the value read before the apply
        try:
            return jsonlimit.loads(raw or b"{}") == d.get("body"), status
        except (ValueError, RecursionError):
            return False, status
    if status == 200 and d.get("check") == "ep_roles":
        try:
            return labdomain.gone(jsonlimit.loads(raw or b"{}")), status
        except (ValueError, RecursionError):
            return False, status
    if status == 200 and d.get("check") == "alarms":
        try:
            return jsonlimit.loads(raw or b"{}").get("alarms") == [], status
        except (ValueError, AttributeError):
            return False, status
    if status == 200 and d.get("check") == "routes":
        return _routes_gone(raw, d), status
    return status == 200 and d.get("service") == "ecs" and _server_deleted(raw), status


def _absent(raw: bytes, token: str) -> bool:
    """True when no string value of the JSON answer equals `token` (an empty token is never absent)."""
    try:
        data = jsonlimit.loads(raw or b"{}")
    except (ValueError, RecursionError):
        return False
    todo = [data]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            todo.extend(x.values())
        elif isinstance(x, list):
            todo.extend(x)
        elif isinstance(x, str) and x == token:
            return False
    return bool(token)


EPS_DISABLED = "2"
"""status of a disabled enterprise project (GET /v1.0/enterprise-projects/{id})."""


def _eps_disabled(raw: bytes) -> bool:
    try:
        ep = jsonlimit.loads(raw or b"{}").get("enterprise_project")
    except (ValueError, AttributeError):
        return False
    return isinstance(ep, dict) and str(ep.get("status")) == EPS_DISABLED


def _routes_gone(raw: bytes, d: dict) -> bool:
    """True when the route table of the answer holds none of the destinations the recorded PUT takes out."""
    try:
        routes = jsonlimit.loads(raw or b"{}")["routetable"]["routes"]
        want = {r["destination"] for r in d["body"]["routetable"]["routes"]["del"]}
    except (ValueError, KeyError, TypeError):
        return False
    return isinstance(routes, list) and not any(isinstance(r, dict) and r.get("destination") in want for r in routes)


def _free_route_table(svc, signer, run_id: str, d: dict) -> None:
    """Before the delete of a route table the run made: its subnets go back to the default table, because the
    platform deletes no table that still has a subnet. Any failure is left to the delete, which then says it."""
    segs = _segs(d.get("path"))
    if len(segs) != 4 or segs[0] != "v1" or segs[2] != "routetables":
        return
    try:
        status, _h, raw, _e = _send(svc, signer, run_id, "GET", "vpc", d["path"], {}, None, {}, None, None, None)
        rows = jsonlimit.loads(raw or b"{}")["routetable"].get("subnets") if status == 200 else None
        ids = [r.get("id") for r in rows or [] if isinstance(r, dict) and isinstance(r.get("id"), str)
               and _RID_RE.match(r["id"])]
        if ids:
            _send(svc, signer, run_id, "POST", "vpc", d["path"] + "/action", {},
                  {"routetable": {"subnets": {"disassociate": ids}}}, {}, None, None, None)
    except (LabAdminError, ValueError, KeyError, TypeError, AttributeError):
        return


def _resolve_jobs(svc, run: dict, alias: str, login: dict) -> None:
    """A create that answered a job alone (JOB_SERVICES) becomes a live record of each resource the job names, with
    its delete; one whose job cannot be read or names nothing stays "unrecorded" and the end says so. So does one
    of a customer tenant and one sent with keep: what such a job made is never deleted by the end."""
    made = []
    for c in run.get("created", []):
        job = c.get("job")
        if c.get("state") != "unrecorded" or not isinstance(job, dict) or job.get("service") not in JOB_SERVICES:
            continue
        if job.get("customer") or c.get("keep_reason"):
            # a customer tenant (the end deletes there only what a create named by its id) and a create sent with
            # keep: nothing is deleted from a job, the leftover stays listed as not recorded
            continue
        region = (c.get("delete") or {}).get("region") or _regions(svc, alias)[0]
        signer = auth(svc, alias, login, region)
        try:
            status, _h, raw, expanded = _send(svc, signer, run["id"], "GET", job["service"], job["path"], {}, None,
                                              {}, None, None, None)
        except LabAdminError:
            continue
        data = _parse(job["service"], status, raw)[0]
        ids = job_ids(job["service"], data) if status == 200 else []
        if not ids:
            continue
        pid = _path_project(expanded) or ""
        for k, rid in enumerate(ids):
            entry = c if k == 0 else dict(c, n=None)
            entry.update(state="live", name=rid, label=JOB_SERVICES[job["service"]][0],
                         delete=dict(job_deletes(job["service"], pid, rid, bool(job.get("customer"))), region=region))
            if _gone(svc, signer, run["id"], entry["delete"]):
                entry["state"] = "removed"          # the session deleted it itself before the end
            if k:
                made.append(entry)
    for k, entry in enumerate(made, start=1):
        entry["n"] = len(run.get("created", [])) + k
    run.setdefault("created", []).extend(made)


SETTLE_GONE = "gone (no item of the run found)"
"""The end word of a "not recorded" create whose class list holds no item of the run (dev ask 2026-12-09)."""
SETTLE_DOUBT = "not recorded: an item made during the run carries no project tag or name"
"""A "not recorded" create whose class list holds an item made inside the run's window that carries neither the
project tag nor the project code in its name: it is not proven the run's, so nothing is deleted and the row stays."""
SETTLE_MANY = "not recorded: more items of the run than not recorded creates"
SETTLE_CLOCK_SLACK = 300.0
"""Seconds the clock of the platform may differ from this host at either end of the run window (as EIP_CLOCK_SLACK)."""
LIST_SUFFIX = {("ecs", "cloudservers"): "/detail", ("evs", "cloudvolumes"): "/detail"}
"""(service family, last segment of the create) whose class list is not the create path itself."""
IMS_LIST = "/v2/cloudimages"
_TIME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.\d+)?\s*(Z|UTC|[+-]\d{2}:?\d{2})?")


def _class_list(c: dict) -> tuple[str, str, str] | None:
    """(service, list path, region) of the class a "not recorded" create belongs to: a GET of the same service on its
    create path (the dedicated WAF, a CCE cluster, an SMN topic, RDS), `/detail` for the ECS and EVS lists, the image
    list for an IMS job. None for a row no list read can settle (a Kubernetes object, a path with a placeholder)."""
    d = c.get("delete") or {}
    service, path = d.get("service"), str(d.get("path") or "")
    segs = _segs(path)
    if d.get("method") != "POST" or not isinstance(service, str) or not segs or "{" in path or d.get("headers") \
            or _k8s_object(c):
        return None
    if service == "ims" and "/" + "/".join(segs) in IMS_JOB_PATHS:
        return service, IMS_LIST, d.get("region") or ""
    return service, "/" + "/".join(segs) + LIST_SUFFIX.get((family(service), segs[-1]), ""), d.get("region") or ""


def _list_items(data) -> list[dict] | None:
    """The rows of a class list answer: the answer itself or its one list ({"items": [...]}, {"instances": [...]}).
    None when the shape is not that or the answer says it is one page of a longer list (count, total_count, total):
    an item of the run may be on the next page."""
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list)]
        if len(lists) != 1:
            return None
        rows = lists[0]
        total = next((data[k] for k in ("count", "total_count", "total") if isinstance(data.get(k), int)
                      and not isinstance(data.get(k), bool)), None)
        if total is not None and total > len(rows):
            return None
    else:
        return None
    return rows if all(isinstance(r, dict) for r in rows) else None


def _meta(row: dict) -> dict:
    return row.get("metadata") if isinstance(row.get("metadata"), dict) else {}


def _item_id(row: dict) -> str | None:
    for v in (_meta(row).get("uid"), row.get("id"), row.get("instance_id"), row.get("cluster_id"),
              row.get("topic_urn")):
        if _plain(v):
            return _plain(v)
    return None


def _item_name(row: dict) -> str:
    return next((v for v in (_meta(row).get("name"), row.get("name"), row.get("instance_name"),
                             row.get("cluster_name")) if isinstance(v, str)), "")


def _item_tags(row: dict) -> dict:
    """The tags of a list row as {key: value}: a dict, a list of {key, value} or of "key=value" (ECS), and the
    labels of a CCE row."""
    out: dict = {}
    for field in (row.get("tags"), row.get("sys_tags"), _meta(row).get("labels")):
        if isinstance(field, dict):
            out.update({k: v for k, v in field.items() if isinstance(k, str)})
        elif isinstance(field, list):
            for t in field:
                if isinstance(t, dict) and isinstance(t.get("key"), str):
                    out[t["key"]] = t.get("value")
                elif isinstance(t, str) and "=" in t:
                    k, _, v = t.partition("=")
                    out[k] = v
    return out


def _item_time(value) -> float | None:
    """A creation time as an epoch: seconds or milliseconds, or text with a zone (Z, UTC, +0800, +08:00) or none
    (taken as UTC)."""
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value / 1000.0 if value > 1e11 else float(value) if value > 0 else None
    m = _TIME_RE.match(value.strip()) if isinstance(value, str) else None
    if m is None:
        return None
    try:
        ts = datetime.strptime("%s %s" % (m.group(1), m.group(2)), "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    zone = m.group(3) or ""
    if zone[:1] in "+-" and zone:
        digits = zone[1:].replace(":", "")
        ts -= (1 if zone[0] == "+" else -1) * (int(digits[:2]) * 3600 + int(digits[2:4]) * 60)
    return ts


def _item_made(row: dict) -> float | None:
    for v in (_meta(row).get("creationTimestamp"), row.get("created"), row.get("create_time"),
              row.get("created_at"), row.get("creation_time"), row.get("createTime"), row.get("create_at")):
        if v not in (None, ""):
            return _item_time(v)
    return None


def item_of_run(row: dict, project: str, since: float, until: float) -> str:
    """"ours" when a row of a class list is proven to be the run's: it carries the tag awb-project of the project
    or the project code at the start of its name, and its creation time falls inside the run's window. "doubt" when
    it was made inside the window and carries neither (it may be the run's, it may be a colleague's on the shared
    tenant), or carries the mark and has no readable creation time. "no" for anything else: made outside the window,
    or tagged for another project. Only "ours" is ever deleted."""
    tags = _item_tags(row)
    if tags.get(projecttags.KEY) not in (None, project):
        return "no"
    marked = tags.get(projecttags.KEY) == project or bool(
        re.match(r"^%s(?![a-z0-9])" % re.escape(project), _item_name(row), re.I))
    made = _item_made(row)
    inside = made is not None and since - SETTLE_CLOCK_SLACK <= made <= until + SETTLE_CLOCK_SLACK
    if marked:
        return "ours" if inside else "doubt" if made is None else "no"
    return "doubt" if inside else "no"


def _run_until(run: dict) -> float:
    """The end of the run's window: when it ended, or now for an open run."""
    if run.get("state") == "ended":
        age = _age(run.get("ended"))
        if age is not None:
            return time.time() - age
    return time.time()


def _found_delete(c: dict, service: str, path: str, rid: str, row: dict, region: str) -> tuple[str, dict]:
    """(label, delete) of the item `rid` of a class list that a "not recorded" create made: the delete of its job
    service, else the delete the create rules give the row (the CCE cluster flags, the SMN urn), else the create path
    plus the id."""
    segs = _segs(path)
    job = c.get("job") if isinstance(c.get("job"), dict) else None
    if job and job.get("service") in JOB_SERVICES or (family(service) == "ecs" and segs[-1:] == ["cloudservers"]):
        jservice = job["service"] if job else "ecs"
        pid = segs[1] if len(segs) > 1 and _PROJECT_ID_RE.match(segs[1]) else ""
        return JOB_SERVICES[jservice][0], dict(job_deletes(jservice, pid, rid, False), region=region)
    made = creates("POST", service, path, {}, 201, row, region)
    if len(made) == 1 and made[0].get("state", "live") == "live" and entry_id(dict(made[0], state="live")) == rid:
        return made[0]["label"], made[0]["delete"]
    return c["label"], dict(_clear_delete(c, rid), region=region)


def _settle_unrecorded(svc, run: dict, alias: str, login: dict, p) -> None:
    """Dev ask 2026-12-09: a "not recorded" create stayed a leftover for good, in `awb owner status` too, though
    nothing of it was left. Before its deletes the end settles each such row:

    - a row of an action (is_action, recorded before the rule) leaves the creates and is listed as an action;
    - else one GET of the class list of its service (`_class_list`), once per class: no item of the run in it, the
      row is closed as removed with the note SETTLE_GONE and the read it relied on; one item of the run (item_of_run
      "ours", not named by a record of any run on the tenant, by a kept bucket or by a live row of RESOURCES.md), the
      row becomes a live record of that item and the end deletes it as usual; an item it cannot prove (made during
      the run without the project mark) or more items than rows, the rows stay with the reason; a list that cannot
      be read (an error, not 200, a page of a longer list), the rows stay as they are.

    Never on a customer tenant (the end deletes there only what a create named), never for a create sent with keep
    or a row of node EIPs (`_node_eips` has its own read), never without the start of the run."""
    rows = run.get("created", [])
    for c in [c for c in rows if c.get("state") == "unrecorded" and not c.get("job") and not c.get("node_eips")]:
        d = c.get("delete") or {}
        if is_action("POST", d.get("service"), d.get("path")):
            acted = action_row("POST", d["service"], d["path"], 200)
            if acted is not None:
                add_action(run, dict(acted, settled=_now()))
                run["created"] = [x for x in run.get("created", []) if x is not c]
    since = _run_start(run)
    if since is None or _is_customer(svc, alias):
        return
    until = _run_until(run)
    groups: dict[tuple, list[dict]] = {}
    for c in run.get("created", []):
        if c.get("state") != "unrecorded" or c.get("node_eips") or c.get("keep_reason") \
                or (c.get("job") or {}).get("customer"):
            continue
        key = _class_list(c)
        if key is not None:
            groups.setdefault(key, []).append(c)
    if not groups:
        return
    taken = {_row_id(r) for r in listed_rows(svc, run.get("project"))} - {""}
    taken |= {entry_id(c).lower() for c in run.get("created", []) if c.get("state") != "unrecorded"}
    for other in load_runs(p) if p is not None else []:
        if other.get("id") != run.get("id") and tenantname.same(other.get("tenant"), run.get("tenant")):
            taken |= {entry_id(c).lower() for c in other.get("created", []) if c.get("state") != "removed"}
    for k in load_kept(p, run.get("project")) if p is not None else []:
        taken |= {entry_id(c).lower() for c in k.get("deletes") or [] if isinstance(c, dict)}
    workbench = workbench_items(svc)
    for (service, path, region), group in groups.items():
        region = region or _regions(svc, alias)[0]
        signer = auth(svc, alias, login, region)
        try:
            status, _h, raw, _e = _send(svc, signer, run["id"], "GET", service, path, {}, None, {}, None, None, None)
        except LabAdminError:
            continue
        items = _list_items(_parse(service, status, raw)[0]) if status == 200 else None
        if items is None:
            continue
        read = "GET %s %s answered 200 with %d item%s" % (service, path, len(items), "" if len(items) == 1 else "s")
        ours, doubt, own = [], False, []
        for row in items:
            rid = _item_id(row)
            if rid is None or rid.lower() in taken:
                continue
            if rid in workbench:
                own.append(_item_name(row) if NAME_RE.match(_item_name(row)) else rid)
                continue
            verdict = item_of_run(row, run.get("project") or "", since, until)
            if verdict == "ours":
                ours.append((rid, row))
            doubt = doubt or verdict == "doubt"
        if doubt or len(ours) > len(group):
            for c in group:
                c["doubt"] = SETTLE_DOUBT if doubt else SETTLE_MANY
                c["settle_read"] = read
            continue
        for c in group:
            c.pop("doubt", None)
            if ours:
                rid, row = ours.pop(0)
                label, delete = _found_delete(c, service, (c.get("delete") or {}).get("path"), rid, row, region)
                c.update(state="live", label=label, name=_item_name(row) if NAME_RE.match(_item_name(row)) else rid,
                         delete=delete, found={"id": rid, "read": read, "at": _now()})
                taken.add(rid.lower())
            else:
                note = "%s: %s" % (SETTLE_GONE, read)
                if own:
                    note += "; %s: %s" % (WORKBENCH_ITEM, ", ".join(own))
                c.update(state="removed", note=note, settled={"read": read, "at": _now()})
                c.pop("error", None)


WORKBENCH_ITEM = "not the run's (Workbench topic)"
"""What the end says of an item of a class list that is the Workbench's own (dev ask 2026-12-09, tcp-bj3o): the
SMN topic of the owner's mail. It is never the run's and never deleted."""


def workbench_items(svc) -> set[str]:
    """The ids of the resources the key service itself owns on a tenant and knows by its settings: the SMN topic
    `notify_topic` of keys.conf (awb-alerts, the owner's mail). A class list row with such an id is never an item of
    a run."""
    topic = (getattr(svc, "settings", None) or {}).get("notify_topic")
    return {topic} if isinstance(topic, str) and topic else set()


CLUSTER_GONE = "gone (its CCE cluster is gone)"
"""The end word of a Kubernetes object row whose cluster is proven gone: the object went with it."""
CLUSTER_UNKNOWN = "not recorded: the cluster of the object is not known"
"""A Kubernetes object row recorded without its cluster (before 2026-12-02 the row kept no X-Cluster-ID) while a
cluster that may hold it is still there: nothing proves it gone, the row stays."""
CLUSTER_LIST = "/api/v3/projects/{project_id}/clusters"


def _k8s_object(c: dict) -> bool:
    """True for a row of a Kubernetes object sent through the CCE endpoint (/api/v1/..., /apis/...), not the CCE
    API of clusters, nodes and node pools (/api/v3/projects/...)."""
    d = c.get("delete") or {}
    segs = _segs(d.get("path"))
    return family(str(d.get("service") or "")) == "cce" and bool(segs) and segs[0] in ("api", "apis") \
        and segs[:2] != ["api", "v3"]


def _settle_cluster_objects(svc, run: dict, alias: str, login: dict) -> bool:
    """Dev ask 2026-12-09 (tcp-xjg4): a "not recorded" Kubernetes object lives inside its cluster, so it is gone
    once that cluster is gone. After its deletes the end reads the clusters of the project once per region:

    - a row that keeps its cluster (X-Cluster-ID): gone when the full list does not hold that cluster or a GET of the
      cluster answers 404;
    - a row without its cluster (recorded before 2026-12-02): gone only when every cluster the list holds was made
      after the object (none of them can hold it, and the ones that could are gone); else it stays with
      CLUSTER_UNKNOWN.

    A list that cannot be read leaves every row. Nothing is deleted here and no object inside a cluster is read.
    Not on a customer tenant. True when a row changed."""
    rows = [c for c in run.get("created", []) if c.get("state") == "unrecorded" and _k8s_object(c)]
    if not rows or _is_customer(svc, alias):
        return False
    changed = False
    by_region: dict[str, list[dict]] = {}
    for c in rows:
        by_region.setdefault((c.get("delete") or {}).get("region") or _regions(svc, alias)[0], []).append(c)
    for region, group in by_region.items():
        signer = auth(svc, alias, login, region)
        try:
            status, _h, raw, expanded = _send(svc, signer, run["id"], "GET", "cce", CLUSTER_LIST, {}, None, {}, None,
                                              None, None)
        except LabAdminError:
            continue
        items = _list_items(_parse("cce", status, raw)[0]) if status == 200 else None
        if items is None:
            continue
        uids = {_item_id(r) for r in items} - {None}
        made = [_item_made(r) for r in items]
        read = "GET cce %s answered 200 with %d cluster%s" % (expanded, len(items), "" if len(items) == 1 else "s")
        for c in group:
            cluster = _header((c.get("delete") or {}).get("headers"), CLUSTER_HEADER)
            note = None
            if cluster is not None:
                if cluster not in uids:
                    note = "%s: %s, %s not among them" % (CLUSTER_GONE, read, cluster)
                else:
                    try:
                        st = _send(svc, signer, run["id"], "GET", "cce", "%s/%s" % (expanded, cluster), {}, None, {},
                                   None, None, None)[0]
                    except LabAdminError:
                        st = 0
                    if st == 404:
                        note = "%s: GET cce %s/%s answered 404" % (CLUSTER_GONE, expanded, cluster)
            else:
                age = _age(c.get("at"))
                at = time.time() - age if age is not None else None
                if at is not None and all(m is not None and m > at + SETTLE_CLOCK_SLACK for m in made):
                    note = "%s: %s, each made after the object" % (CLUSTER_GONE, read)
            if note is None:
                if cluster is None and c.get("doubt") != CLUSTER_UNKNOWN:
                    c["doubt"] = CLUSTER_UNKNOWN
                    changed = True
                continue
            c.pop("doubt", None)
            c.update(state="removed", note=note, settled={"read": note.split(": ", 1)[1], "at": _now()})
            changed = True
    return changed


PROVE_WAITS = (1.0, 2.0, 4.0)
"""The waits before a proof read is sent again after an answer of a rate limit (429) or a server error (5xx), which
proves neither that the resource is there nor that it is gone (ask 2026-12-15-tcp-bqxi-17: 56 IAM roles stayed
"unproven" after a destroy because IAM answered 429)."""
PROVE_PACE = {"iam": 0.3}
"""Seconds between two proof reads of one service: IAM takes about 4 calls per second from one address."""
PROVE_BUDGET = 90.0
"""Seconds the proof reads of one report may take; a read not done by then stays unproven for now. The end gives
them END_PROVE_BUDGET of its own END_BUDGET."""
END_PROVE_BUDGET = 45.0


def _limited(status: int) -> bool:
    return status == 429 or 500 <= status < 600


def _prove_read(svc, signer, run_id: str, d: dict, deadline: float) -> bool | None:
    """True gone, False still there, None not proven for now: a rate limit or a server error answered every try
    (PROVE_WAITS) or the time of the reads ran out."""
    for wait in (0.0,) + PROVE_WAITS:
        if wait:
            if time.monotonic() + wait > deadline:
                return None
            time.sleep(wait)
        gone, status = _read_gone(svc, signer, run_id, d)
        if gone:
            return True
        if not _limited(status):
            return False
    return None


def _proof_reads(svc, alias: str, login: dict, run_id: str, items: list[tuple], budget: float | None = None) -> dict:
    """{key: True, False or None} of a proof read of each (key, delete), paced per service (PROVE_PACE) and held to
    `budget` seconds (PROVE_BUDGET); a read not sent in time is None."""
    out: dict = {}
    deadline = time.monotonic() + (PROVE_BUDGET if budget is None else budget)
    last: dict[str, float] = {}
    for key, d in items:
        if time.monotonic() >= deadline:
            out[key] = None
            continue
        pace = PROVE_PACE.get(str(d.get("service")), 0.0)
        if pace and d.get("service") in last:
            left = last[d["service"]] + pace - time.monotonic()
            if left > 0:
                time.sleep(left)
        signer = auth(svc, alias, login, d.get("region") or _regions(svc, alias)[0])
        out[key] = _prove_read(svc, signer, run_id, d, deadline)
        last[str(d.get("service"))] = time.monotonic()
    return out


def _prove_now(svc, p, alias: str, login: dict, run_id: str, doubt: list[tuple]) -> None:
    """Right after a delete of the session that answered a job or a 404: one read of each create it set to removed,
    (run, n, delete) each, in the region of the record. Gone, the removal is proven; still there (an ECS server deletes in the background), it stays
    "unproven", `awb lab run status` lists it and the end of its run reads it again. A rate limit or a server error is
    read again after a wait and, still there, leaves the record unproven for now (`_prove_read`): the next report of
    the folder (`awb lab run terraform record DIR`) or the end reads it again. The reads run outside the lock
    of the runs."""
    items = [((rid, n), d) for rid, n, d in doubt if d.get("service") and d.get("path")]
    proven: dict[str, set] = {}
    for (rid, n), gone in _proof_reads(svc, alias, login, run_id, items).items():
        if gone:
            proven.setdefault(rid, set()).add(n)
    if not proven:
        return
    with svc.lab.lock:
        for run in load_runs(p):
            if run.get("id") not in proven:
                continue
            for c in run.get("created", []):
                if c.get("n") in proven[run["id"]] and c.get("state") == "removed":
                    c.pop("unproven", None)
            save(p, run)


def _prove_removed(svc, run: dict, alias: str, login: dict) -> None:
    """A create the session deleted itself during the run (its delete answered 2xx) is read again: gone, it stays
    removed; still there or not readable, it is live again and the end deletes it and proves it gone (ask
    2026-12-02-tcp-j5sy-4: a server set to removed by a delete that did not name it ran on after the end). A read that
    meets a rate limit or a server error on every try leaves it removed and unproven, listed, for a later read (ask
    2026-12-15-tcp-bqxi-17): a 429 is no sign that it is there."""
    items = []
    for c in run.get("created", []):
        if c.get("state") != "removed" or not c.pop("unproven", None):
            continue
        d = c.get("delete") or {}
        if not d.get("service") or not d.get("path"):
            continue
        items.append((id(c), d))
    got = _proof_reads(svc, alias, login, run["id"], items, END_PROVE_BUDGET)
    for c in run.get("created", []):
        if id(c) not in got:
            continue
        if got[id(c)] is None:
            c["unproven"] = True
        elif not got[id(c)]:
            c["state"] = "live"
            c.pop("removed_in", None)


def _server_deleted(raw: bytes) -> bool:
    """True when the answer is one ECS server in status DELETED."""
    try:
        server = jsonlimit.loads(raw or b"{}").get("server")
    except (ValueError, AttributeError):
        return False
    return isinstance(server, dict) and str(server.get("status") or "").upper() == "DELETED"


def _kept_by_platform(d: dict) -> bool:
    return d.get("service") == "iam" and re.match(r"^/v3/projects/[^/]+$", str(d.get("path") or "")) is not None


def _still_there(c: dict) -> str:
    if _kept_by_platform(c.get("delete") or {}):
        return "the platform keeps an IAM project after delete: %s is left behind" % entry_id(c)
    return "still there after delete: %s" % entry_id(c)


RECYCLE_PATH = "/v3/%s/recycle-instances"
RECYCLE_QUERY = {"offset": "0", "limit": "50"}
"""The RDS recycle bin of a project (the second gone read of an RDS teardown in awb/tcp/lab.py, with its first page
of 50). The end reads it once after the delete of an RDS instance and never purges it."""
RECYCLE_UNREAD = "the recycle bin could not be read"
RECYCLE_UNKNOWN = "an unknown date"


def _rds_instance(d: dict) -> tuple[str, str] | None:
    """(project id, instance id) of a recorded DELETE /v3/{project_id}/instances/{id} of RDS, None otherwise."""
    segs = _segs(d.get("path"))
    if d.get("service") != "rds" or d.get("method") != "DELETE" or len(segs) != 4 or segs[0] != "v3" \
            or segs[2] != "instances":
        return None
    return segs[1], segs[3]


def _until(value) -> str:
    """The day of retained_until (YYYY-MM-DD), from its text or from seconds or milliseconds since 1970."""
    if isinstance(value, str) and re.match(r"^\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        try:
            return time.strftime("%Y-%m-%d", time.gmtime(value / 1000.0 if value > 1e11 else float(value)))
        except (OverflowError, OSError, ValueError):
            pass
    return RECYCLE_UNKNOWN


def _recycled(svc, signer, run_id: str, d: dict) -> tuple[bool, str | None]:
    """After the delete of an RDS instance: one read of the recycle bin of its project (B-119: TCP keeps a deleted
    instance there for its retention period, 7 days by default). (True, the day of retained_until) when the list
    holds the instance; (True, None) when it does not; (False, None) when the list could not be read."""
    pid, rid = _rds_instance(d)
    try:
        status, _h, raw, _e = _send(svc, signer, run_id, "GET", "rds", RECYCLE_PATH % pid, dict(RECYCLE_QUERY),
                                    None, {}, None, None, None)
    except LabAdminError:
        return False, None
    if status != 200:
        return False, None
    try:
        rows = jsonlimit.loads(raw or b"{}").get("instances")
    except (ValueError, AttributeError):
        return False, None
    if not isinstance(rows, list):
        return False, None
    row = next((r for r in rows if isinstance(r, dict) and str(r.get("id") or "") == rid), None)
    return True, (_until(row.get("retained_until")) if row is not None else None)


CCE_LABELS = ("cce clusters", "cce nodes", "cce nodepools")
_POOL_KEY = "kubernetes.io/node-pool.id"


def _cce_label(c: dict) -> str | None:
    """The label of CCE_LABELS of a record, also of one Terraform made ("terraform cce clusters"); else None."""
    label = str(c.get("label") or "").removeprefix("terraform ")
    return label if label in CCE_LABELS else None


def _cce_targets(run: dict) -> list[tuple[str, str, str, str]]:
    """(project id, cluster id, kind, uid) of each live CCE cluster, node or node pool record of the run."""
    out = []
    for c in run.get("created", []):
        if _cce_label(c) is None or c.get("state") not in ("live", "failed"):
            continue
        segs = _segs((c.get("delete") or {}).get("path"))
        if len(segs) >= 6 and segs[:2] == ["api", "v3"] and segs[2] == "projects" and segs[4] == "clusters":
            kind = "cluster" if len(segs) == 6 else segs[6] if len(segs) == 8 else ""
            if kind in ("cluster", "nodes", "nodepools"):
                out.append((segs[3], segs[5], kind, segs[-1]))
    return out


def node_addresses(nodes_answer, kind: str, uid: str) -> set[str]:
    """The public IPs of the nodes a record covers: every node of a cluster of the run, the node of a node record,
    the nodes of a node pool (the annotation kubernetes.io/node-pool.id)."""
    items = nodes_answer.get("items") if isinstance(nodes_answer, dict) else None
    out = set()
    for n in items if isinstance(items, list) else []:
        meta = n.get("metadata") if isinstance(n, dict) and isinstance(n.get("metadata"), dict) else {}
        status = n.get("status") if isinstance(n.get("status"), dict) else {}
        notes = meta.get("annotations") if isinstance(meta.get("annotations"), dict) else {}
        if kind == "nodes" and meta.get("uid") != uid or kind == "nodepools" and notes.get(_POOL_KEY) != uid:
            continue
        ip = status.get("publicIP")
        if isinstance(ip, str) and re.match(r"^[0-9.]{7,15}$", ip):
            out.add(ip)
    return out


EIP_CLOCK_SLACK = 300.0
"""Seconds the clock of the platform may run behind this host: an EIP made that long before the start of the run
still counts as made in it."""


def _eip_time(value) -> float | None:
    """The create_time of an EIP (UTC, "2026-12-05 21:10:03", also with T and Z) as an epoch; None when unreadable."""
    try:
        text = str(value or "").strip().replace("T", " ")[:19]
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def node_eip_records(eips_answer, addresses: set[str], project_id: str, region: str, since: float | None = None,
                     taken=()) -> list[dict]:
    """A record for each EIP of the answer (GET /v1/{project_id}/publicips) whose address is one of `addresses` and
    that CCE made for a node of the run: with `since` (the start of the run) only an EIP whose create_time is not
    before it, so an EIP that was there before and was bound to a node (a kept one, one of another project or of a
    person on the shared tenant) is never deleted by the end; one whose create_time cannot be read is left alone.
    An id in `taken` (a record of any run on the tenant, a live row of RESOURCES.md) is left alone too (review of
    2026-12-06, L1)."""
    rows = eips_answer.get("publicips") if isinstance(eips_answer, dict) else None
    out = []
    for e in rows if isinstance(rows, list) else []:
        rid = _plain(e.get("id")) if isinstance(e, dict) else None
        if not rid or e.get("public_ip_address") not in addresses or rid.lower() in taken:
            continue
        if since is not None:
            made = _eip_time(e.get("create_time"))
            if made is None or made < since - EIP_CLOCK_SLACK:
                continue
        out.append({"state": "live", "label": "vpc publicips", "name": rid, "cce_node_eip": True,
                    "delete": {"method": "DELETE", "service": "vpc", "region": region,
                               "path": "/v1/%s/publicips/%s" % (project_id, rid)}})
    return out


def _run_start(run: dict) -> float | None:
    try:
        ts = float(run.get("started_ts") or 0)
    except (TypeError, ValueError):
        ts = 0.0
    if ts > 0:
        return ts
    age = _age(run.get("started"))
    return time.time() - age if age is not None else None


NODE_EIPS_UNREAD = "the elastic IPs CCE made for the nodes of the run could not be read"
NODE_WAIT = "waits for its CCE node to go: the next end deletes it"


CLUSTER_WAIT = "waits for its CCE cluster to go: the next end deletes it"
NODES_WAIT = "waits for the nodes of its CCE cluster to go: the next end deletes it"
NET_FAMILIES = ("vpc", "nat")
"""The network a CCE cluster sits in (ask 2026-12-18-tcp-7zmx-2: the subnet and the VPC answer 409 VPC.0104 and
VPC.0210 while the cluster is still there)."""


def _row_cluster(c: dict) -> tuple[str | None, str | None]:
    """(cluster id, kind) of a CCE record of the API v3 (kind cluster, nodes or nodepools); (None, None) else."""
    if _cce_label(c) is None:
        return None, None
    segs = _segs((c.get("delete") or {}).get("path"))
    if len(segs) >= 6 and segs[:2] == ["api", "v3"] and segs[2] == "projects" and segs[4] == "clusters":
        kind = "cluster" if len(segs) == 6 else segs[6] if len(segs) == 8 else None
        return segs[5], kind
    return None, None


def _cluster_wait(run: dict, c: dict) -> str | None:
    """The reason an end sends no delete for this row now, else None (ask 2026-12-18-tcp-7zmx-2). The delete of a
    CCE node is asynchronous: a cluster waits while a node or node pool of it the run made is not removed (its
    delete answered 400 right after the node deletes). The network of a cluster (VPC, subnet, NAT) waits while a
    cluster of the run is not removed. The EIP of a node has its own wait (NODE_WAIT)."""
    open_rows = [(cid, kind) for cid, kind in (_row_cluster(r) for r in run.get("created", [])
                                                if r.get("state") in ("live", "failed")) if kind]
    cid, kind = _row_cluster(c)
    if kind == "cluster" and any(k in ("nodes", "nodepools") and i == cid for i, k in open_rows):
        return NODES_WAIT
    if kind is None and not c.get("cce_node_eip") and any(k == "cluster" for _i, k in open_rows) \
            and family(str((c.get("delete") or {}).get("service") or "")) in NET_FAMILIES:
        return CLUSTER_WAIT
    return None


def _cce_pending(run: dict) -> bool:
    """True while a CCE cluster, node or node pool of the run is not removed yet."""
    return any(_cce_label(c) and c.get("state") in ("live", "failed") for c in run.get("created", []))


def _end_order(rows: list[dict]) -> list[dict]:
    """The order of the deletes of an end: newest first, the EIP of a CCE node last, after its node (review of
    2026-12-06, L7): its delete is refused while it is bound. Terraform reports a state by address, not by time, so
    with a CCE record of Terraform among them the objects of a cluster go first, then nodes and node pools, then the
    clusters, then the rest (key pair, subnet, VPC; ask 2026-12-14-tcp-bqxi-12)."""
    from_state = any(c.get("tf_type") and _cce_label(c) for c in rows)

    def rank(c: dict) -> int:
        if not from_state:
            return 0
        label = _cce_label(c)
        return 0 if _k8s_object(c) else 3 if label is None else 2 if label == "cce clusters" else 1

    return sorted(rows, key=lambda c: (bool(c.get("cce_node_eip")), rank(c), -int(c.get("n") or 0)))


def _eips_unread(run: dict, project_id: str, region: str, addresses: set[str]) -> None:
    """The row "not recorded" of a lookup that failed (review of 2026-12-06, L7): one per project, with the node
    addresses that are known, so a later end reads the EIPs again. Without it the end went on in silence and
    reported clean while the node EIPs stayed."""
    path = "/v1/%s/publicips" % project_id
    row = next((c for c in run.get("created", []) if c.get("state") == "unrecorded" and c.get("node_eips") is not None
                and (c.get("delete") or {}).get("path") == path), None)
    if row is None:
        row = {"label": "vpc publicips", "name": path, "state": "unrecorded", "node_eips": [],
               "error": NODE_EIPS_UNREAD, "n": max([int(c.get("n") or 0) for c in run.get("created", [])] or [0]) + 1,
               "at": _now(), "delete": {"method": "DELETE", "service": "vpc", "region": region, "path": path}}
        run.setdefault("created", []).append(row)
    row["node_eips"] = sorted(set(row.get("node_eips") or []) | {a for a in addresses if isinstance(a, str)})[:200]


def _node_eips(svc, run: dict, alias: str, login: dict, p=None) -> None:
    """CCE makes the elastic IP of a node by itself, so the run never sees its create (the gap of 2026-12-05). Before
    the deletes, the end reads the nodes of each CCE cluster, node or node pool of the run and the EIPs of the
    project, and records the EIPs bound to those nodes that were made after the run started: the end deletes them
    and proves them gone like any create. An EIP that was there before the run, one a record of any run on the
    tenant names and one a live row of the project's RESOURCES.md names stay (node_eip_records). A node list or an
    EIP list that cannot be read leaves a row "not recorded" (`_eips_unread`), which a later end reads again by the
    addresses it holds. Not on a customer tenant: there the end deletes only what a create of the run named."""
    if _is_customer(svc, alias):
        return
    targets = _cce_targets(run)
    since = _run_start(run)
    waiting = [c for c in run.get("created", []) if c.get("state") == "unrecorded" and c.get("node_eips")]
    if (not targets and not waiting) or since is None:
        return
    region = _regions(svc, alias)[0]
    for c in run.get("created", []):
        if _cce_label(c) or c in waiting:
            region = (c.get("delete") or {}).get("region") or region
            break
    signer = auth(svc, alias, login, region)
    by_project: dict[str, set[str]] = {}
    unread: set[str] = set()
    for c in waiting:                           # an earlier end could not read the EIPs: the addresses it knew
        segs = _segs((c.get("delete") or {}).get("path"))
        if len(segs) == 3:
            by_project.setdefault(segs[1], set()).update(c["node_eips"])
    for pid, cid, kind, uid in targets:
        try:
            status, _h, raw, _e = _send(svc, signer, run["id"], "GET", "cce",
                                        "/api/v3/projects/%s/clusters/%s/nodes" % (pid, cid), {}, None, {}, None,
                                        None, None)
        except LabAdminError:
            status = 0
        if status == 200:
            by_project.setdefault(pid, set()).update(node_addresses(_parse("cce", status, raw)[0], kind, uid))
        elif status != 404:                     # a 404: the cluster is gone and its nodes with it
            unread.add(pid)
    known = {(c.get("delete") or {}).get("path") for c in run.get("created", [])}
    taken = {_row_id(r) for r in listed_rows(svc, run.get("project"))} - {""}
    for other in load_runs(p) if p is not None else []:
        if other.get("id") != run.get("id") and tenantname.same(other.get("tenant"), run.get("tenant")):
            taken |= {entry_id(c).lower() for c in other.get("created", []) if c.get("state") != "removed"}
    # an EIP this run records already, also by Terraform, whose paths keep {project_id}
    taken |= {entry_id(c).lower() for c in run.get("created", []) if "/publicips/" in
              str((c.get("delete") or {}).get("path"))}
    made = []
    for pid, addresses in by_project.items():
        if not addresses:
            continue
        try:
            status, _h, raw, _e = _send(svc, signer, run["id"], "GET", "vpc", "/v1/%s/publicips" % pid, {}, None, {},
                                        None, None, None)
        except LabAdminError:
            status = 0
        if status != 200:
            unread.add(pid)
            continue
        made += [m for m in node_eip_records(_parse("vpc", status, raw)[0], addresses, pid, region, since, taken)
                 if m["delete"]["path"] not in known and m["name"] not in {x["name"] for x in made}]
        if pid not in unread:                   # read in full now: the row of an earlier end has done its work
            run["created"] = [c for c in run.get("created", []) if not (
                c in waiting and (c.get("delete") or {}).get("path") == "/v1/%s/publicips" % pid)]
    top = max([int(c.get("n") or 0) for c in run.get("created", [])] or [0])
    for k, entry in enumerate(made, start=1):
        entry.update(n=top + k, at=_now())
    run.setdefault("created", []).extend(made)
    for pid in sorted(unread):
        _eips_unread(run, pid, region, by_project.get(pid, set()))


def _wait_reason(run: dict, c: dict) -> str | None:
    """Why an end sends no delete for this row now, or None: the rules of the delete order (a CCE cluster after its
    nodes, the network after the cluster, the EIP of a CCE node after its node). A held row stays failed and the
    next pass or the next end takes it again."""
    wait = _cluster_wait(run, c)
    if wait:
        return wait
    if c.get("cce_node_eip") and _cce_pending(run):
        return NODE_WAIT
    return None


def _call_row(c: dict, status: int) -> dict:
    d = c["delete"]
    return {"method": d["method"], "service": d["service"], "path": d["path"], "status": status, "label": c["label"]}


def _error_text(service: str, status: int, raw: bytes) -> str:
    """HTTP STATUS and the error code of the answer when it reads like one."""
    data, _t, _c = _parse(service, status, raw)
    err = data.get("error") if isinstance(data, dict) else None
    code = (err.get("code") if isinstance(err, dict) else None) or (
        data.get("error_code") or data.get("code") if isinstance(data, dict) else None)
    return "HTTP %d%s" % (status, " %s" % code if isinstance(code, str) and re.match(r"^[A-Za-z0-9._]{1,40}$", code)
                          else "")


def _settle_kept_word(svc, signer, run_id: str, c: dict, status: int) -> bool:
    """The owner's word of 2026-12-09 (labtf.TF_KEPT): a key pending deletion, a disabled enterprise project or a WORM
    bucket stays, named kept with its reason; a read that answers 404 is removed. True when the row failed."""
    d = c["delete"]
    gone, rstatus = _read_gone(svc, signer, run_id, d)
    if rstatus == 404:
        c["state"] = "removed"
        c.pop("error", None)
        return False
    if gone == (c.get("kept_if") == "done"):
        mark_kept(c, c["kept_word"])
        c.pop("error", None)
        return False
    c["state"], c["error"] = "failed", ("HTTP %d" % status if not 200 <= status < 300 else _still_there(c))
    return True


def _end_row(svc, run: dict, alias: str, login: dict, p, persist: bool, c: dict, calls: list) -> bool:
    """One delete of an end pass: held by the delete order, sent, then proven by a read. The row's state and error
    are set; a sent delete is added to `calls`. True when the row is failed after it."""
    d = c["delete"]
    wait = _wait_reason(run, c)
    if wait:
        # nothing is sent: the row stays failed and the next pass or the next end takes it again
        c["state"], c["error"] = "failed", wait
        return True
    signer = auth(svc, alias, login, d.get("region") or _regions(svc, alias)[0])
    if d["method"] == "DELETE" and d["service"] == "vpc" and not _is_customer(svc, alias):
        _free_route_table(svc, signer, run["id"], d)
    if d.get("check") == "routes" and _gone(svc, signer, run["id"], d):
        # the session took the routes out itself or their table is gone: nothing to send
        c["state"] = "removed"
        c.pop("error", None)
        return False
    try:
        status, _h, raw, _e = _send(svc, signer, run["id"], d["method"], d["service"], d["path"],
                                    d.get("query") or {}, d.get("body"), dict(d.get("headers") or {}),
                                    d.get("scope"), None, None)
    except LabAdminError as err:
        if str(err).startswith("HTTP 401") and str(err).endswith(STALE_LOGIN_LINE.partition("; ")[2]):
            c["state"], c["error"] = "failed", str(err)
            if persist:
                save(p, run)
            raise
        status, raw = 0, str(err).encode()
    if c.get("kept_word"):
        failed = _settle_kept_word(svc, signer, run["id"], c, status)
        calls.append(_call_row(c, status))
        return failed
    ok = 200 <= status < 300 or status == 404
    if ok and c.get("keyed"):
        # ask 2026-11-30-tcp-xjg4-2: the keyed server this end deleted no longer counts as not identified
        svc.keyed_deleted(alias, d["method"], d["service"], d["path"], d.get("body"))
    if 200 <= status < 300 and not _gone(svc, signer, run["id"], d):
        # a delete that answers 2xx proves nothing: only a 404 of the read after it counts as removed
        c["state"] = "left" if _kept_by_platform(d) else "failed"
        c["error"] = _still_there(c)
        calls.append(_call_row(c, status))
        return c["state"] == "failed"
    c["state"] = "removed" if ok else "failed"
    if ok and _rds_instance(d):
        # B-119: a deleted RDS instance stays in the recycle bin; the end says so and never purges it
        read, until = _recycled(svc, signer, run["id"], d)
        c.pop("note", None)
        if until:
            c["state"], c["recycle_until"] = "recycled", until
        elif not read:
            c["note"] = RECYCLE_UNREAD
    if ok:
        c.pop("error", None)
    else:
        c["error"] = _error_text(d["service"], status, raw)
    calls.append(_call_row(c, status))
    return not ok


def _end(svc, run: dict, alias: str, login: dict, p, persist: bool = True) -> dict:
    """The deletes of what is left, newest first, in passes while some fail and the time allows. The lab obs jobs of
    the run stop first; each pass aborts the open multipart uploads of the run's buckets before the deletes
    (awb/tcp/labobs.py): a bucket delete answers 409 BucketNotEmpty while one is there."""
    from awb.tcp import labobs

    deadline = time.monotonic() + END_BUDGET
    calls = []
    labobs.end_jobs(svc, run)
    _prove_removed(svc, run, alias, login)
    _node_eips(svc, run, alias, login, p)
    _resolve_jobs(svc, run, alias, login)
    _settle_unrecorded(svc, run, alias, login, p)
    labobs.worm_left(svc, run, alias, calls)
    for n in range(END_PASSES):
        failed = 0
        labobs.abort_uploads(svc, run, alias, calls)
        _resolve_jobs(svc, run, alias, login)
        for c in _end_order(leftovers(run)):
            if c.get("state") in ("unrecorded", "left"):
                continue
            failed += _end_row(svc, run, alias, login, p, persist, c, calls)
        if persist:
            save(p, run)
        if not failed or n == END_PASSES - 1 or time.monotonic() + END_PAUSE > deadline:
            break
        time.sleep(END_PAUSE)
    if _settle_cluster_objects(svc, run, alias, login) and persist:
        save(p, run)
    if _settle_children(run) and persist:
        save(p, run)
    return {"calls": calls}


WENT_WITH = "went with the %s the end removed: it has no delete of its own"


def _in_namespace(d: dict, parent: dict) -> bool:
    """True when `d` is an object of CCI inside the namespace `parent` deletes. CCI has one set of namespaces per
    project and region, so the name says which one; the namespaces of CCE clusters repeat and prove nothing here."""
    child, top = _segs(d.get("path")), _segs(parent.get("path"))
    return family(str(d.get("service") or "")) == "cci" and d.get("region") == parent.get("region") \
        and len(top) >= 2 and top[-2] == "namespaces" and "namespaces" in child \
        and child[child.index("namespaces") + 1:][:1] == [top[-1]] and child[-1] != top[-1]


def _settle_children(run: dict) -> int:
    """A "not recorded" row that lies below a resource the end removed went with it (ask 2026-12-21-tcp-bqxi-2: the
    OpenID Connect config of an identity provider has no delete of its own and goes with the provider, and the end
    reported it failed, not recorded). Only rows of the same service; the row is closed as removed with a note.
    Returns how many rows it closed."""
    rows = run.get("created", [])
    gone = [(c.get("delete") or {}, c.get("label") or "resource") for c in rows if c.get("state") == "removed"]
    n = 0
    for c in rows:
        d = c.get("delete") or {}
        if c.get("state") != "unrecorded" or not d.get("path"):
            continue
        parent = next((label for g, label in gone if g.get("service") == d.get("service") and g.get("path")
                       and (under(d["path"], g["path"]) or _in_namespace(d, g))), None)
        if parent is not None:
            c["state"], c["note"] = "removed", WENT_WITH % parent
            c.pop("error", None)
            n += 1
    return n


KEEP_KIND_LINE = ("refused: --keep takes the name of an OBS bucket this run made, and %s is not one: nothing is "
                  "deleted")
KEPT_NAME_LINE = "refused: no kept bucket %s in %s: awb lab run status lists them"
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,63}$")


def _keep_names(req: dict) -> list[str]:
    names = req.get("keep") or []
    if not isinstance(names, list) or any(not isinstance(n, str) for n in names):
        raise _refused("refused: --keep takes bucket names: --keep NAME [NAME ...], the buckets of this run as awb lab "
                       "run status lists them")
    return list(dict.fromkeys(names))


def _split_kept(run: dict, names: list[str]) -> list[dict]:
    """The records of the buckets to keep, checked before anything is deleted: every name is an OBS bucket the run
    made and has not removed. The objects the run made in a bucket stay with it."""
    out = []
    for name in names:
        bucket = next((c for c in run.get("created", []) if c.get("label") == "obs bucket"
                       and c.get("state") in ("live", "failed", "left") and entry_id(c) == name
                       and (c.get("delete") or {}).get("service") == "obs"), None)
        if bucket is None:
            raise _refused(KEEP_KIND_LINE % (name if NAME_RE.match(name) else "that name"))
        path = str((bucket.get("delete") or {}).get("path") or "").rstrip("/")
        parts = [c for c in run.get("created", []) if c is not bucket and c.get("label") == "obs object"
                 and c.get("state") in ("live", "failed", "left")
                 and str((c.get("delete") or {}).get("path") or "").startswith(path + "/")]
        out.append({"bucket": bucket, "objects": parts})
    return out


def _move_to_kept(run: dict, p, split: list[dict], alias: str) -> list[dict]:
    """Move the records of the buckets out of the run into the kept list of the project. A bucket keeps the tags
    of the run: nothing is sent to it."""
    new = []
    for k in split:
        b = k["bucket"]
        new.append({"tenant": alias, "region": (b.get("delete") or {}).get("region"), "kind": "obs bucket",
                    "name": entry_id(b), "run": run["id"], "date": _now(), "deletes": [b] + k["objects"]})
        moved = {id(b)} | {id(c) for c in k["objects"]}
        run["created"] = [c for c in run.get("created", []) if id(c) not in moved]
    save_kept(p, run["project"], load_kept(p, run["project"]) + new)
    return new


def _drop(svc, req: dict, uid: int, caller) -> dict:
    """awb lab kept drop NAME: the delete and the proof of a run end, for a kept bucket of the project."""
    project = _project(svc, req, uid, caller)
    p = svc.paths_fn()
    name = str(req.get("name") or "")
    with svc.lab.lock:
        row = next((r for r in load_kept(p, project) if r.get("name") == name), None)
    if row is None:
        raise _refused(KEPT_NAME_LINE % (name if NAME_RE.match(name) else "of that name", project))
    alias = row["tenant"]
    _tenant_, login = _tenant(svc, alias, project)
    pseudo = {"id": row["run"], "project": project, "tenant": alias, "created": row["deletes"]}
    from awb.tcp import labobs

    emptied: list[dict] = []
    labobs.empty_kept(svc, pseudo, alias, emptied)
    done = _end(svc, pseudo, alias, login, p, persist=False)
    done["calls"] = emptied + done["calls"]
    gone = all(c.get("state") == "removed" for c in row["deletes"])
    with svc.lab.lock:
        rows = [r for r in load_kept(p, project) if r.get("name") != name]
        save_kept(p, project, rows if gone else rows + [row])
    svc._log(uid, alias, "admin", "DROP", "lab-run", "-", "ok" if gone else "failed", project)
    answer = {"ok": True, "project": project, "tenant": alias, "name": name, "dropped": gone, "calls": done["calls"],
              "failed": [{"label": c["label"], "name": c.get("name"), "error": c.get("error")}
                         for c in row["deletes"] if c.get("state") != "removed"]}
    shown, hidden = masks(login)
    return shorten_answer(answer, shown, svc.lab.values(), hidden + run_hidden(_tenant_, _is_customer(svc, alias)),
                          _login_names(_tenant_))


CLEAR_ITEM_LINE = ("refused: run %s has no \"not recorded\" create #%s and no Terraform record of that number that "
                   "is live or removed unproven: awb lab run status lists them with their numbers")
CLEAR_TF_ID_LINE = ("refused: #%s is the Terraform record of %s: give that id, the one its state held")
CLEAR_ID_LINE = "refused: give the platform id the create answered (letters, digits, - _ . :), as the run log shows it"
CLEAR_RUN_LINE = "refused: %s is no lab run of %s on %s: awb lab run status lists the runs with leftovers"
CLEAR_THERE_LINE = ("refused: %s %s is still there (a read of %s did not answer 404): delete it in a lab run first, "
                    "then clear #%s")


def _clear_delete(c: dict, rid: str) -> dict:
    """The delete of the resource `rid` that the "not recorded" create `c` made: by the job service when it has a
    job, else DELETE of its create path plus the id (the dedicated WAF, a create of a list or a 201)."""
    d = c.get("delete") or {}
    job = c.get("job") if isinstance(c.get("job"), dict) else None
    if job and job.get("service") in JOB_SERVICES:
        segs = _segs(job.get("path"))
        pid = segs[1] if len(segs) > 1 and _PROJECT_ID_RE.match(segs[1]) else ""
        return dict(job_deletes(job["service"], pid, rid, bool(job.get("customer"))), region=d.get("region"))
    return {"method": "DELETE", "service": d.get("service"), "path": "%s/%s" % (str(d.get("path") or "").rstrip("/"),
                                                                                rid), "region": d.get("region")}


def _clearable(run: dict, item: str) -> dict | None:
    """The create #`item` of `run` a clear may take: a "not recorded" create or a record of Terraform that is live or
    removed and unproven (ask 2026-12-15-tcp-bqxi-22)."""
    for c in run.get("created", []):
        if str(c.get("n")) != item:
            continue
        if c.get("state") == "unrecorded":
            return c
        if c.get("tf_id") and isinstance(c.get("delete"), dict) and c["delete"].get("path") \
                and (c.get("state") == "live" or c.get("state") == "removed" and c.get("unproven")):
            return c
    return None


def _clear(svc, req: dict, uid: int, caller) -> dict:
    """awb lab run clear N ID: a "not recorded" create of a run (its id was in no answer field the code read) is
    named by the id it made. A read of that resource must answer 404 (gone, deleted by the session or in a later
    run): then the record is removed with the id, so `awb lab run status` and `awb owner status` stop listing it.
    Nothing is deleted here; a resource that is still there is refused (ask 2026-12-04-tcp-s2z5-2). A record of
    Terraform that is live or removed unproven (deleted by its id outside Terraform) is cleared the same way by the id
    its state held, read by its own delete (ask 2026-12-15-tcp-bqxi-22)."""
    project = _project(svc, req, uid, caller)
    alias = req.get("tenant")
    _tenant_, login = _tenant(svc, alias, project)
    p = svc.paths_fn()
    item, rid = str(req.get("item") or ""), req.get("id")
    if not isinstance(rid, str) or not _PLAIN_ID_RE.match(rid) or rid in (".", ".."):
        raise _refused(CLEAR_ID_LINE)
    named = req.get("run")
    with svc.lab.lock:
        run = next((r for r in load_runs(p) if r.get("project") == project
                    and tenantname.same(r.get("tenant"), alias)
                    and (r["id"] == named if named is not None else r.get("state") == "open")), None)
        if run is None:
            shown = named if isinstance(named, str) and RUN_RE.match(named) else "that run"
            raise _refused(CLEAR_RUN_LINE % (shown, project, alias))
        entry = _clearable(run, item)
        if entry is None:
            raise _refused(CLEAR_ITEM_LINE % (run["id"], item if re.match(r"^[0-9]{1,6}$", item) else "of that number"))
        tf = entry.get("state") != "unrecorded"
        if tf and str(entry["tf_id"]) != rid:
            raise _refused(CLEAR_TF_ID_LINE % (item, entry.get("name") or entry["label"]))
        d = dict(entry["delete"]) if tf else _clear_delete(entry, rid)
    signer = auth(svc, alias, login, d.get("region") or _regions(svc, alias)[0])
    if not _gone(svc, signer, run["id"], d):
        svc._log(uid, alias, "admin", "CLEAR", "lab-run", "-", "refused", project)
        raise _refused(CLEAR_THERE_LINE % (entry["label"], rid, _read_path(d), item))
    with svc.lab.lock:
        run = next((r for r in load_runs(p) if r.get("id") == run["id"]), run)
        entry = _clearable(run, item)
        if entry is None or (entry.get("state") != "unrecorded") != tf or tf and str(entry["tf_id"]) != rid:
            raise _refused(CLEAR_ITEM_LINE % (run["id"], item))
        if tf:
            # a record of Terraform whose resource was deleted outside Terraform (ask 2026-12-15-tcp-bqxi-22): removed
            # with the proof, so the end neither deletes nor reads it again
            entry.update(state="removed", removed_in="cleared, a read answered 404", cleared={"id": rid, "at": _now()})
            entry.pop("unproven", None)
        else:
            entry.update(state="removed", name=rid, delete=d, cleared={"id": rid, "at": _now()})
        save(p, run)
    svc._log(uid, alias, "admin", "CLEAR", "lab-run", "-", "ok", project)
    answer = {"ok": True, "run": run["id"], "tenant": alias, "project": project,
              "cleared": [{"n": entry.get("n"), "label": entry["label"], "id": rid}],
              "left": len(leftovers(run) + unproven(run))}
    shown, hidden = masks(login)
    return shorten_answer(answer, shown, svc.lab.values(), hidden + run_hidden(_tenant_, _is_customer(svc, alias)),
                          _login_names(_tenant_))


HOLD_LINE = ("refused: run %s backs an answer the owner has not checked yet (%s), so its resources stay: when he has "
             "checked it and says so, end it with awb lab run end --owner-word \"his words\"")
ANSWER_PATH_RE = re.compile(r"^(?:deliverables|reviews)/[A-Za-z0-9_.@+/ -]{1,200}$")
ANSWER_LINE = "refused: the answer is a file of the project under deliverables/ or reviews/, as a relative path"


def answer_path(value) -> str:
    """A relative path under deliverables/ or reviews/, no '..' part (awb lab run answer PATH)."""
    if not isinstance(value, str):
        raise _refused(ANSWER_LINE)
    value = value.strip().removeprefix("./")
    if not ANSWER_PATH_RE.match(value) or ".." in value.split("/") or "//" in value:
        raise _refused(ANSWER_LINE)
    return value


def _answer_hold(svc, p, run: dict, req: dict, uid: int) -> None:
    """The owner's rule of 2026-12-02: the end of an open run that backs an answer he has not checked is refused
    unless the request carries his word (owner_word). The answers are the ones `awb lab run answer` named and the
    files under deliverables/ and reviews/ of the project that cite the run id; they are recorded in the run, so
    the console shows the hold. The owner himself, the keyed run budget (end_stale_keyed) and a run older than
    labruns.ANSWER_HOLD_DAYS days are not held. Called under svc.lab.lock."""
    if run.get("state") != "open":
        return
    row = svc._project_row(run["project"])
    folder = getattr(row, "path", None)
    cited = labruns.answer_files(folder, run["id"]) if isinstance(folder, str) and folder else []
    answers = list(dict.fromkeys(list(run.get("answers") or []) + cited))[:labruns.ANSWER_MAX]
    if answers != list(run.get("answers") or []):
        run["answers"] = answers
        save(p, run)
    word = req.get("owner_word")
    if word is not None:
        from awb import ownerword

        try:
            words = ownerword.clean(word)
        except ownerword.WordError as err:
            raise _refused("refused: --owner-word holds no usable word of the owner: %s" % err) from None
        if answers:
            run["answer_checked"] = {"word": words, "at": _now()}
            save(p, run)
        return
    if uid == os.getuid() or not labruns.held_for_answer(run):
        return
    raise _refused(HOLD_LINE % (run["id"], ", ".join(answers[:3]) + (" and more" if len(answers) > 3 else "")))


def _kept_rows(rows: list[dict]) -> list[dict]:
    return [{k: r.get(k) for k in ("project", "tenant", "region", "kind", "name", "run", "date")} for r in rows]


def _login_test(svc, uid: int, project: str, alias: str, login: dict) -> dict:
    """The action login of `awb projects preflight CODE --login` (UX review 2026-12-21, fix 3: a stale admin login
    showed only at the first create, 36 minutes into a lab). One login with the loaded admin login, the one the
    first call of a run would make: the token goes into the same cache and stays in the service. It opens no run,
    records nothing and answers a fixed word. The gate is the one of a start (`_project`, `_tenant`), so nobody
    learns or may do more than with `awb lab run start`. A tenant with a write key has no login to test."""
    if "ak" in login:
        return {"ok": True, "tenant": alias, "project": project, "login": "key"}
    try:
        auth(svc, alias, login, _regions(svc, alias)[0]).token("domain")
    except LabAdminError:
        svc._log(uid, alias, "admin", "LOGIN", "lab-run", "-", "refused", project)
        raise
    svc._log(uid, alias, "admin", "LOGIN", "lab-run", "-", "ok", project)
    return {"ok": True, "tenant": alias, "project": project, "login": "ok"}


def _mail_verdict(svc, p, run: dict) -> None:
    """One mail to the owner when a run of a project session ends, with its verdict (UX review 2026-12-21, fix 4: he
    asked "done?" and "all stopped?" nine times in three days). Only the first end of a run that he followed or
    must hear of (labruns.mail_wanted); a later end of the same run that takes down what was left is in `awb owner
    status`. Never fails the end: a mail that was not sent is recorded by the channel watch."""
    try:
        if not labruns.mail_wanted(run):
            return
        from awb import channels

        subject, message = labruns.verdict(run)
        sent = bool(svc._notify(subject, message))
        channels.record_send(subject, sent, "" if sent else svc._notify_why())
        with svc.lab.lock:
            run["verdict_mailed"] = _now() if sent else "not sent"
            save(p, run)
    except Exception:
        return


def _verdict_at_end(svc, p, run: dict, first_end: bool, failed: list) -> None:
    """The verdict mail of an end. While everything that is left only waits on an asynchronous delete of CCE
    (labruns.waits_on_cce, the rule by which the client sends its end again for END_WAIT_MAX) the mail is held: the
    first end of a run with a cluster always leaves the cluster behind its node and the network behind the cluster,
    and "ended red, 3 left" went out although the same command ended clean a minute later. The held mail goes with
    the end that settles the run, with the first end that leaves something else, or with the first end after
    END_WAIT_MAX. A session that dies inside the wait sends no later end: `awb owner status` lists the run."""
    try:
        held = run.get("verdict_held")
        if run.get("verdict_mailed") or not (first_end or held):
            return
        since = held if isinstance(held, (int, float)) else time.time()
        if labruns.waits_on_cce(failed) and time.time() - since < labruns.END_WAIT_MAX:
            if not held:
                with svc.lab.lock:
                    run["verdict_held"] = since
                    save(p, run)
            return
    except Exception:
        return
    _mail_verdict(svc, p, run)


def serve_run(svc, req: dict, uid: int, caller) -> dict:
    """The op lab_run: start, end or status of the runs of a project."""
    action = req.get("action")
    if action not in ("start", "end", "status", "keep", "drop", "answer", "clear", "credential", "terraform",
                      "progress", "login"):
        raise _refused("a lab run action is start, keep, answer, progress, end, status, clear, drop, credential, "
                       "terraform or login")
    p = svc.paths_fn()
    end_stale_keyed(svc)
    close_expired_egress(svc)
    if action in ("credential", "terraform"):
        # Terraform in a lab run (dev ask 2026-12-09-tcp-bqxi-4, awb/tcp/labtf.py)
        from awb.tcp import labtf

        return (labtf.credential if action == "credential" else labtf.report)(svc, req, uid, caller)
    if action == "drop":
        return _drop(svc, req, uid, caller)
    if action == "clear":
        return _clear(svc, req, uid, caller)
    if action == "status":
        if uid == os.getuid() and not req.get("project"):
            project = None
        else:
            project = _project(svc, req, uid, caller)
        reread_stale(svc, p, project)
        settle_ended(svc, p, project)
        rows = []
        for run in load_runs(p):
            if project is not None and run.get("project") != project:
                continue
            left = leftovers(run) + unproven(run)
            if run.get("state") == "open" or left:
                rows.append({"run": run["id"], "project": run["project"], "tenant": run["tenant"],
                             "state": run["state"], "started": run.get("started"), "calls": run.get("calls", 0),
                             "kept": sum(1 for c in run.get("created", []) if c.get("state") == "kept"),
                             "minutes": int((time.time() - float(run.get("started_ts") or time.time())) // 60),
                             "keyed_minutes": keyed_run_seconds(run.get("tenant")) // 60
                             if run.get("state") == "open" and holds_keyed(run) else None,
                             "left": [{"n": c.get("n"), "label": c["label"], "name": c.get("name"), "state": c["state"],
                                       "error": c.get("error") or c.get("doubt")} for c in left]})
                if run.get("state") == "open" and labruns.progress_of(run) is not None:
                    rows[-1]["progress"] = labruns.progress_of(run)
        return {"ok": True, "runs": rows, "kept_list": _kept_rows(load_kept(p, project))}
    project = _project(svc, req, uid, caller)
    alias = req.get("tenant")
    _tenant_, login = _tenant(svc, alias, project)
    if action == "login":
        return _login_test(svc, uid, project, alias, login)
    with svc.lab.lock:
        run = open_run(p, project, alias)
        if action == "start":
            if run is not None:
                raise _refused(OPEN_LINE % (run["id"], project, alias, alias))
            note = req.get("note") or ""
            note = re.sub(r"[\x00-\x1f\x7f]+", " ", note)[:NOTE_MAX] if isinstance(note, str) else ""
            now = time.time()
            listed_old = old_listed(svc, project, alias, req) if req.get("listed") is not None else []
            run = {"id": new_id(), "project": project, "tenant": alias, "note": note, "state": "open",
                   "started": _now(), "started_ts": now, "calls": 0, "created": []}
            if listed_old:
                run["listed_old"] = listed_old
            save(p, run)
            svc._log(uid, alias, "admin", "START", "lab-run", "-", "ok%s" % (
                " listed %s" % ",".join(o["name"] for o in listed_old) if listed_old else ""), project)
            answer = {"ok": True, "run": run["id"], "tenant": alias, "project": project, "started": run["started"]}
            if listed_old:
                answer["listed_old"] = [{"name": o["name"], "handle": o["handle"]} for o in listed_old]
            return answer
        if action == "progress":
            # UX review 2026-12-21, fix 4: step N of M and the next check, kept in the run record on the owner's
            # side. Counts and times only, so nothing a session types reaches the console or the mail
            if run is None:
                raise _refused(NO_RUN_LINE % (project, alias, alias))
            if req.get("run") is not None and req.get("run") != run["id"]:
                raise _refused("refused: %s is not the open lab run of %s on %s (that is %s)"
                               % (str(req.get("run"))[:64], project, alias, run["id"]))
            try:
                run["progress"] = labruns.new_progress(req.get("step"), req.get("of"), req.get("next_minutes"))
            except ValueError as err:
                raise _refused("refused: %s" % err) from None
            save(p, run)
            svc._log(uid, alias, "admin", "PROGRESS", "lab-run", "-", "%d/%d" % (
                run["progress"]["step"], run["progress"]["of"]), project)
            return {"ok": True, "run": run["id"], "tenant": alias, "project": project, "progress": run["progress"]}
        if action == "answer":
            if run is None:
                raise _refused(NO_RUN_LINE % (project, alias, alias))
            if req.get("run") is not None and req.get("run") != run["id"]:
                raise _refused("refused: %s is not the open lab run of %s on %s (that is %s)"
                               % (str(req.get("run"))[:64], project, alias, run["id"]))
            path = answer_path(req.get("answer"))
            run["answers"] = list(dict.fromkeys(list(run.get("answers") or []) + [path]))[:labruns.ANSWER_MAX]
            save(p, run)
            svc._log(uid, alias, "admin", "ANSWER", "lab-run", "-", "ok", project)
            return {"ok": True, "run": run["id"], "tenant": alias, "project": project, "answers": run["answers"]}
        if action == "keep":
            states = ("live",)
            named = req.get("run")
            if named is not None and (run is None or run["id"] != named):
                # dev ask 2026-12-12-tcp-bqxi-1: a failed or left delete of an ended run may stay on purpose (a free
                # resource the next run uses); the run then stops listing it for a retry
                run = next((r for r in load_runs(p) if r.get("id") == named and r.get("project") == project
                            and tenantname.same(r.get("tenant"), alias) and r.get("state") == "ended"), None)
                if run is None:
                    raise _refused(KEEP_ENDED_LINE % (str(named)[:64], project, alias))
                states = ("failed", "left")
            if run is None:
                raise _refused(NO_RUN_LINE % (project, alias, alias))
            reason = keep_reason(req.get("reason"))
            item = str(req.get("item") or "")
            entry = next((c for c in run.get("created", []) if c.get("state") in states and item and
                          item in (str(c.get("n")), entry_id(c), str(c.get("name") or ""))), None)
            if entry is None:
                shown = item if re.match(r"^[A-Za-z0-9_.:-]{1,64}$", item) else "of that number"
                raise _refused(KEEP_ITEM_LINE % (run["id"], shown))
            _keep_check(svc, project, alias, listed_rows(svc, project), entry.get("anchor"),
                        bool(entry.get("target")) and not entry.get("keyed"))
            kept = mark_kept(entry, reason)
            save(p, run)
            svc._log(uid, alias, "admin", "KEEP", "lab-run", "-", "ok", project)
            return {"ok": True, "run": run["id"], "tenant": alias, "project": project, "kept": [kept]}
        if run is None:
            named = req.get("run")
            run = next((r for r in load_runs(p) if r.get("project") == project
                        and tenantname.same(r.get("tenant"), alias)
                        and r.get("state") == "ended" and (any(c.get("state") in ("failed", "unrecorded", "left")
                                                                 for c in leftovers(r)) or unproven(r))
                        and (named in (None, r["id"]))), None)
            if run is None:
                raise _refused("refused: no open lab run of %s on %s and none with leftovers" % (project, alias))
        _answer_hold(svc, p, run, req, uid)
        if req.get("check_only") is True:
            # the client asks before it destroys the Terraform folders of the run (awb/labterraform.py): a held run
            # keeps them
            return {"ok": True, "run": run["id"], "tenant": alias, "project": project, "check_only": True}
    kept_now: list[dict] = []
    created_before = None
    names = _keep_names(req)
    if names:
        with svc.lab.lock:
            split = _split_kept(run, names)
            created_before = len(run.get("created", []))
            kept_now = _move_to_kept(run, p, split, alias)
            save(p, run)
    done = _end(svc, run, alias, login, p)
    with svc.lab.lock:
        first_end = run.get("state") == "open"
        run["state"] = "ended"
        run["ended"] = _now()
        save(p, run)
        svc.lab.forget(run["id"])
    created = run.get("created", [])
    svc._log(uid, alias, "admin", "END", "lab-run", "-", "%d/%d" % (
        sum(1 for c in created if c["state"] == "removed"), len(created)), project)
    answer = {"ok": True, "run": run["id"], "tenant": alias, "project": project,
              "created": len(created) if created_before is None else created_before,
              "removed": [dict({"label": c["label"], "name": c.get("name")},
                               **({"note": c["note"]} if c.get("note") else {}))
                          for c in created if c["state"] == "removed"]
              + [{"label": g["label"], "name": g["handle"]} for g in run.get("listed_removed", [])],
              "recycled": [{"label": c["label"], "name": c.get("name"), "id": entry_id(c),
                            "until": c.get("recycle_until")}
                           for c in created if c["state"] == "recycled"],
              "failed": [{"label": c["label"], "name": c.get("name"),
                          "error": (c.get("doubt") or "not recorded") if c["state"] == "unrecorded"
                          else c.get("error"),
                          "delete": "%s %s %s" % (c["delete"]["method"], c["delete"]["service"], c["delete"]["path"])}
                         for c in created if c["state"] in ("failed", "left", "unrecorded")],
              "changed": [{"label": c["label"], "name": c.get("name")} for c in run.get("changed", [])],
              "actions": [{"label": c["label"], "name": c.get("name")} for c in run.get("actions", [])],
              "kept": [{"label": c["label"], "id": entry_id(c), "reason": c.get("reason")}
                       for c in created if c["state"] == "kept"]
              + [{"label": k["kind"], "id": k["name"], "reason": "in the kept list of %s" % project}
                 for k in kept_now],
              "calls": done["calls"]}
    _verdict_at_end(svc, p, run, first_end, answer["failed"])
    shown, hidden = masks(login)
    return shorten_answer(answer, shown, svc.lab.values(), hidden + run_hidden(_tenant_, _is_customer(svc, alias)),
                          _login_names(_tenant_))
