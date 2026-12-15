"""Read calls on the admin API of the vendor VDI platform oneclick, signed by the key service, for project tcp-6edq
only.

    awb cloud call GET oneclick /users --tenant oneclick-6edq --project tcp-6edq
    awb cloud call GET oneclick /destination-pools/12 --tenant oneclick-6edq --project tcp-6edq

The owner's word of 2026-12-15: "Делай для них исключение. у меня есть письменное уведомление, они знают, что я
делаю, и это они сделали мне туда доступ." The customer of tcp-6edq gave the owner an admin access to its oneclick
instance and a written notice that he reads it. So tcp-6edq, and no other project, may read the admin data there
(users, groups, destination pools, app configurations, policies, event profiles) through the key service.

The API (public reference https://developers.oneclick.services, the OpenAPI document "one2 API" in its specs.js,
read 2026-12-15): REST on https://api.oneclick.services/api (the OTC Core region: https://de-api.oneclick.services/api),
JSON in the envelope `{status, data}`, every route behind a Laravel Passport bearer token (`Authorization: Bearer
<token>`). Passport answers its token route at <host>/oauth/token. The admin documentation names API clients as an
object of the admin (help.oneclick-cloud.com, functions overview and changelog 2611.03.011).

The password store layout, one directory per alias:

    awb/oneclick/<alias>/base_url        https://de-api.oneclick.services/api (or the address the customer names)
    awb/oneclick/<alias>/token           a bearer token of a read-only admin or API client, or instead of it
    awb/oneclick/<alias>/client_id       the id and the secret of an API client; the service then takes a token by
    awb/oneclick/<alias>/client_secret   the client credentials grant at <host>/oauth/token itself

`awb keys unlock` loads them for every alias of the oneclick_read line of keys.conf (`oneclick_read = oneclick-6edq`);
without the line nothing is read and no call is made. An alias reads oneclick-<name>, so it never meets a TCP tenant.

Checks before anything is sent: the alias is on the oneclick_read line and its credential is loaded; the method is
GET or HEAD whatever the role (the service never writes on the platform, the token route aside); the project of the
call is one of PROJECTS and active, and a session calls from that project's folder; the console makes no call; the
path is plain, its first segment one of READ_PREFIXES and no segment one of REFUSED_SEGMENTS (login, session,
password, token, a gateway or start link of an app, the events and actions of an object). The token, the client
secret and the held access token never reach the session: every answer passes the secret mask of the service, and
every field named like a password, secret or token is masked too. Every call is a line of
`<vault>/log/cloud-YYYY-MM.tsv`: time, uid, alias, role, method, oneclick, -, status, project.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse

from awb.tcp import graph

SERVICE = "oneclick"
STORE_PREFIX = "awb/oneclick"
SETTING = "oneclick_read"
PROJECTS = ("tcp-6edq",)
"""The projects the owner named (his word of 2026-12-15). The service refuses every other one."""
METHODS = ("GET", "HEAD")
RENEW_MARGIN = 300.0
TIMEOUT = 60.0
MAX_ANSWER = graph.MAX_ANSWER
MAX_SEGMENTS = 6
MAX_QUERY_VALUE = 500
READ_PREFIXES = frozenset((
    "users", "groups", "divisions", "roles", "permissions", "policies", "activities", "app-profiles",
    "app-instances", "destination-pools", "destination-assignments", "destinations", "system-images", "tags",
    "license-types", "licenses", "versions"))
"""The first path segments of the one2 API a call may read: users, groups, divisions and roles, policies, event
profiles (the API calls them activities), app configurations (app-profiles) and app instances, destination pools and
their destinations, images, tags, licenses and the version."""
REFUSED_SEGMENTS = frozenset((
    "login", "logout", "session", "password", "token", "credentials", "totp", "shortcut", "gateway", "azure", "start",
    "events", "action", "pdf", "mqtt", "drive", "resetcredentials", "settings"))
"""Segments refused anywhere in a path: sign-in and session routes, app start links and gateways, the events and
actions of an object and the settings of an app instance or division, which may carry a stored credential."""
SECRET_FIELD_RE = re.compile(r"(password|passwd|secret|token|apikey|api_key|privatekey|private_key|credential)",
                             re.I)
"""A field of an answer whose name matches is masked whatever its value."""
_ALIAS_RE = re.compile(r"^oneclick-[a-z0-9][a-z0-9-]{0,30}\Z")
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}\Z")
_QUERY_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\[\]]{0,40}\Z")
_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+\Z")

CLOSED_LINE = ("refused: %s is no oneclick instance of the oneclick_read line of keys.conf (no line: no oneclick "
               "call); the owner adds it and runs awb keys unlock")
UNLOADED_LINE = ("refused: the key service holds no oneclick credential of %s: the owner puts awb/oneclick/%s/base_url "
                 "and awb/oneclick/%s/token (or client_id and client_secret) into pass and runs awb keys unlock")
ONLY_LINE = "refused: %s is a oneclick instance: it takes the service oneclick only"
NOT_ONECLICK_LINE = "refused: the service oneclick runs on a oneclick instance (oneclick-...) only, not on %s"
METHOD_LINE = "refused: the service oneclick reads only: GET and HEAD, whatever the role"
PROJECT_LINE = ("refused: oneclick is read for %s only (the owner's word of 2026-12-15); a call names that project "
                "with --project and runs from its folder" % ", ".join(PROJECTS))
PATH_LINE = ("refused: a oneclick path reads /<area>/..., the area one of %s, at most %d plain segments (letters, "
             "digits and _ . -), no . or .. segment" % (", ".join(sorted(READ_PREFIXES)), MAX_SEGMENTS))
SEGMENT_LINE = ("refused: sign-in, session, password and token routes, app start links and gateways, events, actions "
                "and settings are not read through the key service")
CONSOLE_LINE = "refused: the console makes no oneclick call"


class OneclickError(Exception):
    """A credential, a token or an answer that failed. The message names no value."""


# --------------------------------------------------------------------------- keys.conf and the password store


def parse(value: str) -> list[str] | None:
    """The aliases of the oneclick_read line (blanks or commas between them), or None when one does not read
    oneclick-<name> or is named twice."""
    found = [a for a in re.split(r"[\s,]+", str(value).strip()) if a]
    if not found or len(set(found)) != len(found) or not all(_ALIAS_RE.match(a) for a in found):
        return None
    return found


def of_settings(settings) -> list[str]:
    value = settings.get(SETTING) if isinstance(settings, dict) else None
    return (parse(str(value)) or []) if value is not None else []


def base_ok(url) -> bool:
    """True for an https address with a plain host, no user, port, query or fragment."""
    if not isinstance(url, str):
        return False
    parts = urllib.parse.urlsplit(url)
    return (parts.scheme == "https" and bool(parts.hostname) and _HOST_RE.match(parts.hostname or "") is not None
            and parts.port is None and "@" not in parts.netloc and not parts.query and not parts.fragment
            and parts.netloc == parts.hostname and ".." not in parts.path)


def load_creds(aliases: list[str], reader) -> dict[str, dict]:
    """{alias: {base_url, token} or {base_url, client_id, client_secret}} from awb/oneclick/<alias>/<part>; `reader`
    takes the entry below awb/oneclick. A missing or malformed part refuses by its entry name, never by its value."""
    out = {}

    def part(alias, name):
        try:
            value = reader("%s/%s" % (alias, name))
        except Exception:
            return None
        value = str(value).strip() if value is not None else ""
        return value or None

    for alias in aliases:
        base = part(alias, "base_url")
        if base is None:
            raise OneclickError("the oneclick credential of %s lacks %s/%s/base_url in pass" % (alias, STORE_PREFIX,
                                                                                               alias))
        base = base.rstrip("/")
        if not base_ok(base):
            raise OneclickError("%s/%s/base_url is no https address such as https://de-api.oneclick.services/api"
                                % (STORE_PREFIX, alias))
        token = part(alias, "token")
        if token is not None:
            out[alias] = {"base_url": base, "token": token}
            continue
        client_id, secret = part(alias, "client_id"), part(alias, "client_secret")
        if client_id is None or secret is None:
            raise OneclickError("the oneclick credential of %s lacks %s/%s/token (or client_id and client_secret) in "
                                "pass" % (alias, STORE_PREFIX, alias))
        out[alias] = {"base_url": base, "client_id": client_id, "client_secret": secret}
    return out


def store_files(alias: str, cred: dict | None = None) -> dict[str, str]:
    """The field handles of a oneclick credential and their store entries (the freshness lines of awb keys
    status)."""
    parts = ("base_url",) + (("client_id", "client_secret") if isinstance(cred, dict) and "client_secret" in cred
                             else ("token",))
    return {"oneclick/%s" % p: "%s/%s/%s" % (STORE_PREFIX, alias, p) for p in parts}


def secret_values(cred) -> list[str]:
    return [v for k, v in (cred or {}).items() if k in ("token", "client_secret") and v]


# --------------------------------------------------------------------------- the token


def token_url(base_url: str) -> str:
    parts = urllib.parse.urlsplit(base_url)
    return "https://%s/oauth/token" % parts.hostname


def fetch_token(cred: dict, http) -> tuple[str, float]:
    """(access token, seconds it lives) by the client credentials grant of Laravel Passport. The secret goes into the
    body of this one request only."""
    form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": cred["client_id"],
                                   "client_secret": cred["client_secret"], "scope": ""}).encode()
    status, raw = http("POST", token_url(cred["base_url"]), {"Content-Type": "application/x-www-form-urlencoded",
                                                              "Accept": "application/json"}, form)
    form = None
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
    token = data.get("access_token") if isinstance(data, dict) else None
    if status != 200 or not isinstance(token, str) or not token:
        code = str(data.get("error") or "")[:80] if isinstance(data, dict) else ""
        raise OneclickError("the oneclick token route refused the API client: HTTP %d %s" % (status, code))
    try:
        life = float(data.get("expires_in") or 0)
    except (TypeError, ValueError):
        life = 0.0
    return token, life if life > 0 else 3600.0


class Tokens:
    """The access tokens taken by the client credentials grant, in memory only, by alias."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._held: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def get(self, alias: str, cred: dict, http) -> str:
        if cred.get("token"):
            return cred["token"]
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
    if not isinstance(path, str) or "//" in path or "?" in path or "#" in path or "%" in path:
        return False
    segs = path.split("/")
    if segs[0] != "" or len(segs) < 2 or len(segs) - 1 > MAX_SEGMENTS or segs[1] not in READ_PREFIXES:
        return False
    return all(_SEGMENT_RE.match(s) and s not in (".", "..") and ".." not in s for s in segs[1:])


def segment_refused(path: str) -> bool:
    return any(s.lower() in REFUSED_SEGMENTS for s in path.split("/")[1:])


def query_string(query) -> str:
    if not query:
        return ""
    if not isinstance(query, dict):
        raise ValueError("a query is an object of strings")
    pairs = []
    for k, v in query.items():
        if not (isinstance(k, str) and _QUERY_KEY_RE.match(k)):
            raise ValueError("a oneclick query name reads like page, perPage or filter[name]")
        for one in (v if isinstance(v, list) else [v]):
            if not isinstance(one, str) or len(one) > MAX_QUERY_VALUE:
                raise ValueError("a query value is a string of at most %d characters" % MAX_QUERY_VALUE)
            pairs.append("%s=%s" % (urllib.parse.quote(k, safe="[]"), urllib.parse.quote(one, safe="")))
    return "?" + "&".join(pairs)


# --------------------------------------------------------------------------- the call of the key service


def send(tokens: Tokens, alias: str, cred: dict, http, method: str, path_query: str,
         extra: dict[str, str] | None = None) -> tuple[int, bytes]:
    """One signed read; a 401 on a token of the client credentials grant takes a new one once."""
    for attempt in (1, 2):
        headers = dict(extra or {})
        headers["Authorization"] = "Bearer " + tokens.get(alias, cred, http)
        headers["Accept"] = "application/json"
        status, raw = http(method, cred["base_url"] + path_query, headers, None)
        headers = None
        if status == 401 and attempt == 1 and not cred.get("token"):
            tokens.drop(alias)
            continue
        return status, raw
    return status, raw     # pragma: no cover - the loop returns


def _masked_fields(obj):
    if isinstance(obj, dict):
        return {k: ("<secret>" if isinstance(k, str) and SECRET_FIELD_RE.search(k) and v not in (None, "", [], {})
                    and not isinstance(v, bool) else _masked_fields(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_masked_fields(v) for v in obj]
    return obj


def answer_of(status: int, raw: bytes) -> dict:
    """The answer of the call socket before the value mask: the status and the parsed body with every field named
    like a secret masked, or its text."""
    if len(raw) > MAX_ANSWER:
        return {"ok": True, "status": status, "data": None, "text": "the answer is too large", "cut": True,
                "size": len(raw)}
    try:
        return {"ok": True, "status": status, "data": _masked_fields(json.loads(raw)) if raw else None}
    except ValueError:
        return {"ok": True, "status": status, "data": None, "text": raw.decode("utf-8", "replace")}
