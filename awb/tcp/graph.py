"""Microsoft Graph calls on the owner's Entra ID test directories, signed by the key service (dev ask
2026-12-11-tcp-bqxi-10).

    awb cloud call GET graph /v1.0/applications --tenant entra-test
    awb cloud call PATCH graph /v1.0/applications/{id} --tenant entra-test --role lab --body app.json

A project session does the Entra side of an OIDC test by API itself: app registrations (redirect URIs, ID token
issuance, homePageUrl, groupMembershipClaims), test users and groups, service principals with
appRoleAssignmentRequired and app role assignments. The key service (awb/tcp/keys.py) holds one client credential
per test directory, takes an app token by the client credentials flow
(login.microsoftonline.com/<tenant>/oauth2/v2.0/token, scope https://graph.microsoft.com/.default), keeps it in
memory until RENEW_MARGIN seconds before it ends and signs the call to graph.microsoft.com with it. The secret and
the token never reach the session: every answer passes the secret mask of the service.

The password store layout, one directory per alias:

    awb/entra/<alias>/tenant_id, awb/entra/<alias>/client_id, awb/entra/<alias>/client_secret

`awb keys unlock` loads them for every alias of the entra_test line of keys.conf (`entra_test = entra-test`); without
the line no alias is open and no Graph call is made. An alias reads entra-<name>, so it never meets a TCP tenant.

Checks before anything is sent: the alias is on the entra_test line and its credential is loaded; the role is read
(GET only) or lab (every method); a session calls from the folder of a granted project like a call to a test tenant;
a write names an active project code; the path starts with /v1.0/ or /beta/ and is plain. A call never makes or
reads back a credential (addPassword, addKey, federatedIdentityCredentials, passwordCredentials and keyCredentials in
a body), never grants a delegated permission or a directory role (oauth2PermissionGrants, directoryRoles,
roleManagement), never sends a $batch (it would hide its parts from these checks), never touches the authentication
methods of a user, never changes or deletes the key service's own app registration or a service principal of an app
of another organisation (Microsoft Graph among them), and assigns app roles only of an app of the test directory
itself: with AppRoleAssignment.ReadWrite.All the credential could otherwise grant itself any permission. Every call
goes to `<vault>/log/cloud-YYYY-MM.tsv` like a lab call: time, uid, alias, role, method, graph, -, status, project.

Known limits: a test user's password in a body is the caller's own value or `{{random:password}}`; Graph answers a
user's password in no form, so it is not looked for.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

SERVICE = "graph"
STORE_PREFIX = "awb/entra"
SETTING = "entra_test"
PARTS = ("tenant_id", "client_id", "client_secret")
LOGIN_HOST = "https://login.microsoftonline.com"
GRAPH_HOST = "https://graph.microsoft.com"
SCOPE = "https://graph.microsoft.com/.default"
RENEW_MARGIN = 300.0
"""Seconds before its end at which a held app token is taken again."""
TIMEOUT = 60.0
MAX_ANSWER = 8 * 1024 * 1024
METHODS = {"read": ("GET",), "lab": ("GET", "POST", "PATCH", "PUT", "DELETE")}
_ALIAS_RE = re.compile(r"^entra-[a-z0-9][a-z0-9-]{0,30}\Z")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.:@$'(),=-]{1,200}\Z")
_QUERY_KEY_RE = re.compile(r"^\$?[A-Za-z][A-Za-z0-9]{0,30}\Z")
MAX_SEGMENTS = 12
MAX_QUERY_VALUE = 2000

CREDENTIAL_SEGMENTS = frozenset(s.lower() for s in (
    "addPassword", "removePassword", "addKey", "removeKey", "addTokenSigningCertificate",
    "federatedIdentityCredentials", "passwordCredentials", "keyCredentials", "authentication", "synchronization"))
"""Path segments that make, remove or read a credential: refused for every method."""
GRANT_SEGMENTS = frozenset(s.lower() for s in (
    "oauth2PermissionGrants", "directoryRoles", "roleManagement", "directoryRoleTemplates", "$batch",
    "appRoleAssignedResources"))
"""Path segments of delegated grants, directory roles and the batch: refused for every method."""
CREDENTIAL_FIELDS = frozenset(s.lower() for s in ("passwordCredentials", "keyCredentials"))
_ASSIGN_RE = re.compile(r"^/(?:v1\.0|beta)/(servicePrincipals|users|groups)/([^/]+)/(appRoleAssignments|"
                        r"appRoleAssignedTo)\Z", re.I)
_OBJECT_RE = re.compile(r"^/(?:v1\.0|beta)/(applications|servicePrincipals)/([^/]+)", re.I)

CLOSED_LINE = ("refused: %s is no Entra test directory of the entra_test line of keys.conf (no line: no Graph call); "
               "the owner adds it and runs awb keys unlock")
UNLOADED_LINE = ("refused: the key service holds no Entra credential of %s: the owner puts awb/entra/%s/tenant_id, "
                 "client_id and client_secret into pass and runs awb keys unlock")
ONLY_GRAPH_LINE = "refused: %s is an Entra test directory: it takes the service graph only"
NOT_GRAPH_LINE = "refused: the service graph runs on an Entra test directory (entra-...) only, not on %s"
PATH_LINE = ("refused: a Graph path reads /v1.0/... or /beta/..., at most %d plain segments (letters, digits and "
             "_ . : @ $ ' ( ) , = -), no . or .. segment" % MAX_SEGMENTS)
CREDENTIAL_LINE = ("refused: the key service makes, removes and reads back no credential on the Entra side "
                   "(secrets, keys, federated credentials, authentication methods); that is an owner task")
GRANT_LINE = ("refused: delegated grants, directory roles and $batch are not served: the key service checks each "
              "call on its own")
WRITE_FORM_LINE = ("refused: a Graph write names its object by id (/v1.0/applications/<object id>), never in the "
                   "(appId='...') or (uniqueName='...') form")
OWN_APP_LINE = "refused: the app registration of the key service itself is changed on the owner's side only"
FOREIGN_SP_LINE = ("refused: a service principal of an app of another organisation (Microsoft Graph among them) is "
                   "not changed from a session")
ASSIGN_LINE = ("refused: an app role assignment names a resourceId (the service principal of an app of the test "
               "directory itself) in its body")
ASSIGN_FOREIGN_LINE = ("refused: app roles are assigned only of an app of the test directory itself, never of "
                       "Microsoft Graph or another organisation's app")
UNSEEN_LINE = ("refused: Graph does not show %s yet (a new object can take a minute to appear in every replica): "
               "call again in a minute")
SETTLE = (2.0, 4.0, 8.0)
"""Seconds between the reads of an object a check needs that Graph answers 404: a new object reaches every replica
late (dev ask 2026-12-11-tcp-bqxi-11)."""
CONSOLE_LINE = "refused: the console makes no Graph call"


class GraphError(Exception):
    """A credential, a token or an answer that failed. The message names no value."""


# --------------------------------------------------------------------------- keys.conf and the password store


def parse(value: str) -> list[str] | None:
    """The aliases of the entra_test line (blanks or commas between them), or None when one does not read
    entra-<name> or is named twice."""
    found = [a for a in re.split(r"[\s,]+", str(value).strip()) if a]
    if not found or len(set(found)) != len(found) or not all(_ALIAS_RE.match(a) for a in found):
        return None
    return found


def of_settings(settings) -> list[str]:
    value = settings.get(SETTING) if isinstance(settings, dict) else None
    return (parse(str(value)) or []) if value is not None else []


def load_creds(aliases: list[str], reader) -> dict[str, dict]:
    """{alias: {tenant_id, client_id, client_secret}} from awb/entra/<alias>/<part>; `reader` takes the entry below
    awb/entra. A missing or malformed part refuses by its entry name, never by its value."""
    out = {}
    for alias in aliases:
        cred = {}
        for part in PARTS:
            try:
                cred[part] = reader("%s/%s" % (alias, part))
            except Exception:
                raise GraphError("the Entra credential of %s lacks %s/%s/%s in pass" % (alias, STORE_PREFIX, alias,
                                                                                       part)) from None
        for part in ("tenant_id", "client_id"):
            cred[part] = cred[part].strip().lower()
            if not _UUID_RE.match(cred[part]):
                raise GraphError("%s/%s/%s is no id of the form 0000aaaa-..." % (STORE_PREFIX, alias, part))
        out[alias] = cred
    return out


def store_files(alias: str) -> dict[str, str]:
    """The field handles of an Entra credential and their store entries (the freshness lines of awb keys status)."""
    return {"entra/%s" % part: "%s/%s/%s" % (STORE_PREFIX, alias, part) for part in PARTS}


# --------------------------------------------------------------------------- the HTTP layer and the token


def https(method: str, url: str, headers: dict[str, str], body: bytes | None,
          timeout: float = TIMEOUT) -> tuple[int, bytes]:
    """(status, body) of one HTTPS request; the tests replace it with a stand-in. Raises GraphError for no answer."""
    req = urllib.request.Request(url, data=body, method=method)
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(MAX_ANSWER + 1)
    except urllib.error.HTTPError as err:
        return err.code, err.read(MAX_ANSWER + 1)
    except (urllib.error.URLError, OSError) as err:
        raise GraphError("no answer from %s (%s)" % (urllib.parse.urlsplit(url).hostname, type(err).__name__)) \
            from None
    finally:
        req = None


def _error_code(raw: bytes) -> str:
    """The error code of an answer of the token endpoint or of Graph (AADSTS7000215, Authorization_RequestDenied),
    never its message text: it may quote what was sent."""
    try:
        data = json.loads(raw)
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    if isinstance(data.get("error"), dict):
        return str(data["error"].get("code") or "")[:80]
    codes = data.get("error_codes")
    if isinstance(codes, list) and codes:
        return "AADSTS%s" % codes[0]
    return str(data.get("error") or "")[:80]


def fetch_token(cred: dict, http=None) -> tuple[str, float]:
    """(app token, seconds it lives) by the client credentials flow. The secret goes into the body of this one
    request only."""
    http = http or https
    url = "%s/%s/oauth2/v2.0/token" % (LOGIN_HOST, cred["tenant_id"])
    form = urllib.parse.urlencode({"client_id": cred["client_id"], "client_secret": cred["client_secret"],
                                   "scope": SCOPE, "grant_type": "client_credentials"}).encode()
    status, raw = http("POST", url, {"Content-Type": "application/x-www-form-urlencoded"}, form)
    form = None
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
    token = data.get("access_token") if isinstance(data, dict) else None
    if status != 200 or not isinstance(token, str) or not token:
        raise GraphError("the token endpoint refused the client credential: HTTP %d %s" % (status, _error_code(raw)))
    try:
        life = float(data.get("expires_in") or 0)
    except (TypeError, ValueError):
        life = 0.0
    return token, life if life > 0 else 3600.0


class Tokens:
    """The app tokens, in memory only, by alias; taken again RENEW_MARGIN seconds before their end. Never handed
    over at a reload: the new process takes its own."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._held: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def get(self, alias: str, cred: dict, http) -> str:
        with self._lock:
            held = self._held.get(alias)
            if held and held[1] - self.clock() > RENEW_MARGIN:
                return held[0]
            token, life = fetch_token(cred, http)
            self._held[alias] = (token, self.clock() + life)
            return token

    def drop(self, alias: str) -> None:
        with self._lock:
            self._held.pop(alias, None)

    def clear(self) -> None:
        with self._lock:
            self._held = {}

    def values(self) -> list[str]:
        with self._lock:
            return [t for t, _ in self._held.values()]


# --------------------------------------------------------------------------- the checks


def path_ok(path) -> bool:
    if not isinstance(path, str) or "//" in path or "?" in path or "#" in path:
        return False
    segs = path.split("/")
    if segs[0] != "" or len(segs) < 3 or segs[1] not in ("v1.0", "beta") or len(segs) - 2 > MAX_SEGMENTS:
        return False
    return all(_SEGMENT_RE.match(s) and s not in (".", "..") and ".." not in s for s in segs[2:])


def _segments(path: str) -> list[str]:
    """The lower-case names of the path, a segment's function call form cut at its parenthesis; a qualified name
    (microsoft.graph.addPassword) counts with its last part too."""
    out = []
    for seg in path.split("/")[2:]:
        name = seg.split("(", 1)[0].lower()
        out += [name, name.rsplit(".", 1)[-1]]
    return out


def _fields(obj) -> list[str]:
    if isinstance(obj, dict):
        return [str(k).lower() for k in obj] + [f for v in obj.values() for f in _fields(v)]
    if isinstance(obj, list):
        return [f for v in obj for f in _fields(v)]
    return []


def refusal(method: str, path: str, body, client_id: str) -> str | None:
    """The refusal of a call by its path and body alone, None when the checks that need no lookup pass."""
    segs = _segments(path)
    if any(s in CREDENTIAL_SEGMENTS for s in segs) or any(f in CREDENTIAL_FIELDS for f in _fields(body)):
        return CREDENTIAL_LINE
    if any(s in GRANT_SEGMENTS for s in segs):
        return GRANT_LINE
    if method != "GET" and "(" in path:
        return WRITE_FORM_LINE
    if method != "GET" and isinstance(body, dict) and str(body.get("appId") or "").lower() == client_id:
        return OWN_APP_LINE
    return None


def query_string(query) -> str:
    """The query of a call, `$` kept in the names: Graph reads $filter, $select, $top, $count, $search, $expand."""
    if not query:
        return ""
    if not isinstance(query, dict):
        raise ValueError("a query is an object of strings")
    pairs = []
    for k, v in query.items():
        if not (isinstance(k, str) and _QUERY_KEY_RE.match(k)):
            raise ValueError("a Graph query name reads like $filter or $select")
        for one in (v if isinstance(v, list) else [v]):
            if not isinstance(one, str) or len(one) > MAX_QUERY_VALUE:
                raise ValueError("a query value is a string of at most %d characters" % MAX_QUERY_VALUE)
            pairs.append("%s=%s" % (urllib.parse.quote(k, safe="$"), urllib.parse.quote(one, safe="")))
    return "?" + "&".join(pairs)


# --------------------------------------------------------------------------- the call of the key service


class Caller:
    """One signed Graph call of the key service: the token of the alias, one renewal on a 401."""

    def __init__(self, tokens: Tokens, alias: str, cred: dict, http):
        self.tokens, self.alias, self.cred, self.http = tokens, alias, cred, http

    def send(self, method: str, path_query: str, body: bytes | None = None,
             extra: dict[str, str] | None = None) -> tuple[int, bytes]:
        for attempt in (1, 2):
            headers = dict(extra or {})
            headers["Authorization"] = "Bearer " + self.tokens.get(self.alias, self.cred, self.http)
            headers["Accept"] = "application/json"
            if body is not None:
                headers["Content-Type"] = "application/json"
            status, raw = self.http(method, GRAPH_HOST + path_query, headers, body)
            headers = None
            if status == 401 and attempt == 1:
                self.tokens.drop(self.alias)
                continue
            return status, raw
        return status, raw     # pragma: no cover - the loop returns

    def read(self, path_query: str, settle: bool = False) -> dict | None:
        """The JSON object of a GET, None when it is not there or not readable. With `settle` a 404 is read again
        after each wait of SETTLE: an object made a moment ago is not in every replica yet."""
        status, raw = self.send("GET", path_query)
        for wait in SETTLE if settle else ():
            if status != 404:
                break
            time.sleep(wait)
            status, raw = self.send("GET", path_query)
        if status != 200:
            return None
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        return data if isinstance(data, dict) else None


def lookup_refusal(caller: Caller, method: str, path: str, body) -> str | None:
    """The checks that read the directory first: a write on an application or a service principal (never the key
    service's own app, never another organisation's service principal) and an app role assignment (its resource an
    app of the test directory)."""
    if method == "GET":
        return None
    tenant_id, client_id = caller.cred["tenant_id"], caller.cred["client_id"]
    m = _ASSIGN_RE.match(path)
    if m and method == "POST":
        resource = body.get("resourceId") if isinstance(body, dict) else None
        if not (isinstance(resource, str) and _UUID_RE.match(resource.lower())):
            return ASSIGN_LINE
        sp = caller.read("/v1.0/servicePrincipals/%s?$select=appId,appOwnerOrganizationId" % resource.lower(),
                         settle=True)
        if sp is None:
            return UNSEEN_LINE % ("the service principal " + resource.lower())
        if str(sp.get("appOwnerOrganizationId") or "").lower() != tenant_id:
            return ASSIGN_FOREIGN_LINE
        if str(sp.get("appId") or "").lower() == client_id:
            return OWN_APP_LINE
    m = _OBJECT_RE.match(path)
    if m:
        kind, oid = m.group(1).lower(), m.group(2)
        if not _UUID_RE.match(oid.lower()):
            return WRITE_FORM_LINE
        if kind == "applications":
            got = caller.read("/v1.0/applications/%s?$select=appId" % oid.lower())
            if got is not None and str(got.get("appId") or "").lower() == client_id:
                return OWN_APP_LINE
        else:
            got = caller.read("/v1.0/servicePrincipals/%s?$select=appId,appOwnerOrganizationId" % oid.lower(),
                              settle=True)
            if got is None:
                return UNSEEN_LINE % ("the service principal " + oid.lower())
            if str(got.get("appId") or "").lower() == client_id:
                return OWN_APP_LINE
            if got is None or str(got.get("appOwnerOrganizationId") or "").lower() != tenant_id:
                return FOREIGN_SP_LINE
    return None


def answer_of(status: int, raw: bytes) -> dict:
    """The answer of the call socket before the mask: the status and the parsed body, or its text."""
    if len(raw) > MAX_ANSWER:
        return {"ok": True, "status": status, "data": None, "text": "the answer is too large", "cut": True,
                "size": len(raw)}
    try:
        return {"ok": True, "status": status, "data": json.loads(raw) if raw else None}
    except ValueError:
        return {"ok": True, "status": status, "data": None, "text": raw.decode("utf-8", "replace")}
