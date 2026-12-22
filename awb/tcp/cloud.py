"""Read-only calls to the T Cloud Public (TCP) API with the owner's key.

    awb cloud projects [--region R]
    awb cloud get SERVICE PATH [--region R] [--query K=V]... [--list KEY] [--paging marker|offset|none]
    awb cloud sweep [--region R] [--today YYYY-MM-DD] [--buckets]
                                                            untagged, expired, unlisted or idle (awb/tcp/sweep.py)
    awb cloud usage [--month YYYY-MM]                       calls to the TCP API per day and every 429 (awb/tcp/throttle.py)
    awb cloud tenants                                       the tenants of the key service (awb/tcp/keys.py)
    awb cloud call METHOD SERVICE PATH --tenant ALIAS [--role read|lab] [--region R] [--query K=V]... [--body FILE]
                   [--project CODE] [--scope NAME|ID]       one call through the key service, for every user
    awb cloud lease-check ALIAS [--region R] [--yes] [--no-terraform]
                                                            the live check of a leased key (awb/tcp/leasecheck.py, owner)

PATH may carry `{project_id}`: the id of the project named like the region, or on a read-only tenant the id of the
project `--scope` names (a region project or a sub-project like eu-de_<suffix>, by name or id; `awb tenant projects
ALIAS` lists them), whose region then decides the endpoints. PATH and the values of the query may carry
`{domain_id}`: the account of the tenant (the registered domain of a read-only tenant, the account IAM names for a
test tenant's key). `--list KEY` reads a paged list under
KEY and answers one of three states (awb/jobs.py): list, empty or unknown. The command line sends GET only: a
session checks facts here and changes nothing. The library can send other methods for later jobs.

The key comes from `AWB_CLOUD_KEYS=pass:<entry>`, the entry holding `ak` and `sk` like the key of the bucket. The work
user never holds a key: `call` and `tenants` go through the key service (T-100), which signs for it. Every service
is signed the way of the API gateway (SDK-HMAC-SHA256, awb/sign.py) but obs, which is signed the OBS way (awb/obs.py):
PATH is `/BUCKET[/KEY]`, the bucket reached by its own host, `/` lists the buckets. `AWB_CLOUD_ENDPOINT` (tests)
sends every service to one base address, a bucket by path. Errors carry a status and a short text with the key
taken out, never the key; the code and message of an OBS error in XML come as `code` and `message` of the data.
An OBS list in XML comes whole as data (awb/obs.py `xml_result`): the buckets, the keys of a bucket, the tags of a
bucket. Any other answer that is not JSON keeps the first CUT bytes as text and says that it was cut and how long the
whole was (`cut`, `size`). `call --whole` (a GET of an OBS object) gives a text object whole, up to WHOLE bytes, with
the key and the secrets taken out like any answer; a larger one is cut as before.

`call` with the service `graph` and `--tenant entra-<name>` goes to Microsoft Graph on an Entra ID test directory of
the owner (PATH /v1.0/... or /beta/..., `--query '$filter=...'`; GET with the read role, writes with `--role lab`
and a project code): the key service signs it with an app token of the directory (awb/tcp/graph.py).
`call` with the service `oneclick` and `--tenant oneclick-<name>` reads the admin API of the vendor VDI platform
oneclick (GET or HEAD, PATH /users, /destination-pools, /app-profiles, /policies, /activities and the like, `--project
tcp-6edq`, the only project the owner named): the key service signs it with the instance's token (awb/tcp/oneclick.py).
"""
from __future__ import annotations

import datetime
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from awb import config, jobs, obs, sign, tenantname

DOMAIN = "otc.t-systems.com"
KEYS_ENV = "AWB_CLOUD_KEYS"
ENDPOINT_ENV = "AWB_CLOUD_ENDPOINT"
PAGINGS = ("marker", "offset", "none")
_SERVICE_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
_REGION_RE = re.compile(r"^[a-z]{2}-[a-z0-9]{2,10}$")
_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
_TRANSIENT = (429, 502, 503, 504)
DOMAIN_HEADER_SERVICES = ("tms",)
"""Global services whose gateway takes a key-signed call only with the account named in X-Domain-Id: without it TMS
answers 401 TMS.0003 to a key that holds Tenant Guest (tcp-ui5o, 2026-11-20). The client reads the account from IAM
once when it does not know it."""
PLACEHOLDERS = ("{project_id}", "{domain_id}")
"""What a path or a query value may carry for the client to fill: the project of the region and the account."""
DOMAIN_KNOWN_SERVICES = ("iam", "eps")
"""Global services whose key-signed management calls need the account in X-Domain-Id too: without it IAM answers 403
to GET /v3/groups and /v3/users even for a key of an admin group member, while the caller's own user and groups read
fine (KB-N66Y, live 2026-12-10), and EPS answers 401 EPS.0003. The header goes whenever the client knows the account
(the domain the owner registered for a read-only key tenant, the one the key service read once for a test tenant, or
one a TMS call read); a call of these services never makes the client ask IAM for it, so the lookup itself
(/v3/auth/domains) goes without the header."""
CUT = 300
WHOLE = 1024 * 1024             # `--whole`: an OBS object of text up to this size comes whole (dev ask 2026-12-15-tcp-bytg-3)
MAX_READ = 16 * 1024 * 1024     # an answer is read up to this bound, the rest is left unread and the answer is cut


class CloudError(Exception):
    """A call could not be made or answered. The message carries a status and a cleaned text, never a key."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class _Transient(Exception):
    pass


@dataclass
class Response:
    status: int
    data: Any                 # the parsed JSON body, the data of an OBS list in XML (awb/obs.py) or None
    text: str                 # at most CUT bytes of the body, the key taken out
    size: int = 0             # the bytes of the whole body (MAX_READ + 1 for one larger than the bound)
    cut: bool = False         # True when there is no data and `text` holds only the start of the body

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


def check_region(region: str) -> str:
    if not _REGION_RE.match(region or ""):
        raise CloudError("a region reads like eu-de")
    return region


class Client:
    """Signed calls for one region. `endpoint` (tests) replaces https://<service>.<region>.<domain> for every
    service."""

    def __init__(self, keys: obs.Keys, region: str = "eu-de", *, endpoint: str | None = None,
                 timeout: float = 30.0, job: jobs.Job | None = None, label: str = "owner",
                 token: str | None = None, project_id: str | None = None, domain_id: str | None = None):
        self.label = label          # the tenant alias in the call log, never an id
        self.whole = False          # True: a 2xx answer that is not JSON comes whole up to WHOLE bytes, not cut
        self.keys = keys
        self.region = check_region(region)
        self.endpoint = endpoint.rstrip("/") if endpoint else None
        self.timeout = timeout
        self.job = job
        self.token = token or None  # a login token of a read-only tenant (awb/tcp/readonly.py): X-Auth-Token
        self._project_id: str | None = project_id
        self._domain_id: str | None = domain_id or None   # the account of the key, when the caller knows it

    def clean(self, text: str) -> str:
        for secret, mark in ((self.token, "<token>"), (self.keys.token, "<security-token>"), (self.keys.sk, "<sk>"),
                             (self.keys.ak, "<ak>")):
            if secret:
                text = text.replace(secret, mark)
        return text

    def base(self, service: str) -> str:
        if not _SERVICE_RE.match(service or ""):
            raise CloudError("a service name reads like ecs or vpc")
        return self.endpoint or "https://%s.%s.%s" % (service, self.region, DOMAIN)

    def url(self, service: str, path: str, query: dict | list | None = None) -> str:
        if not path.startswith("/"):
            raise CloudError("a path starts with a slash")
        q = urllib.parse.urlencode(query or {}, doseq=True)
        return self.base(service) + path + ("?" + q if q else "")

    def obs_call(self, path: str, query=None) -> tuple[obs.Client, str, str, str]:
        """(client, key, sub, url) of an OBS call: the first segment of `path` is the bucket (none for `/`, the list
        of buckets), the rest the object key. The bucket is reached the way awb/obs.py reaches it: by its own host,
        or by path on `endpoint`. `sub` holds the sub-resources of the query (policy, acl and the like) as the V2
        signature reads them."""
        if not path.startswith("/"):
            raise CloudError("a path starts with a slash")
        bucket, _, key = path[1:].partition("/")
        if bucket and not _BUCKET_RE.match(bucket):
            raise CloudError("a bucket name reads like tcp-ab2c-lab-1")
        pairs = [(k, v) for k, vs in (query.items() if isinstance(query, dict) else query or [])
                 for v in (vs if isinstance(vs, list) else [vs])]
        sub = sorted((k, v) for k, v in pairs if k in obs.SUBRESOURCES)
        rest = [(k, v) for k, v in pairs if k not in obs.SUBRESOURCES]
        signed = "&".join(k + ("=" + v if v else "") for k, v in sub)
        q = "&".join(x for x in ("&".join(urllib.parse.quote(k) + ("=" + urllib.parse.quote(v, safe="") if v else "")
                                          for k, v in sub),
                                 urllib.parse.urlencode(rest, quote_via=urllib.parse.quote)) if x)
        client = obs.Client(bucket, self.keys, self.region, endpoint=self.endpoint, timeout=self.timeout)
        return client, key, signed, client.url(key, q)

    def request(self, method: str, service: str, path: str, *, query=None, body: Any = None,
                headers: dict[str, str] | None = None) -> Response:
        """One signed call; transient failures (no answer, 429, 502, 503, 504) are tried again within the job's
        budget. Returns the answer of any status; raises CloudError only when there is no answer at all. A call to
        obs is signed the OBS way (awb/obs.py, `Authorization: OBS AK:SIGNATURE`), every other service the way of
        the API gateway (awb/sign.py)."""
        path = self.expand(path) if any(p in path for p in PLACEHOLDERS) else path
        query = self.expand_query(query)
        to_obs = service == "obs"
        if to_obs and self.token:
            raise CloudError("OBS takes a key, not a login token")
        if to_obs:
            obs_client, key, sub, url = self.obs_call(path, query)
        else:
            url = self.url(service, path, query)
        if to_obs and body is not None:
            # an OBS body goes as OBS reads it: a Tagging or LifecycleConfiguration object as XML with its
            # Content-MD5 (without it OBS answers 400 InvalidRequest to a tagging PUT, tcp-ozho 2026-12-05); a
            # policy stays JSON as before
            try:
                # the root of an XML body must belong to this call (G6): an ACL only for PUT ?acl, a multi delete
                # only for POST ?delete
                data, kind = obs.request_body(body, method, query or {})
            except obs.OBSError as err:
                raise CloudError(str(err)) from None
            hdrs = {"Content-Type": kind}
            if kind == "application/xml":
                hdrs["Content-MD5"] = obs.content_md5(data)
        else:
            data = json.dumps(body).encode("utf-8") if body is not None else b""
            hdrs = {"Content-Type": "application/json"} if body is not None or not to_obs else {}
        hdrs.update(headers or {})
        if not to_obs and not self.token and not any(k.lower() == "x-domain-id" for k in hdrs):
            if service in DOMAIN_HEADER_SERVICES:
                hdrs["X-Domain-Id"] = self.domain_id()
            elif service in DOMAIN_KNOWN_SERVICES and self._domain_id:
                hdrs["X-Domain-Id"] = self._domain_id

        from awb.tcp import throttle

        host = urllib.parse.urlsplit(url).netloc
        tries = {"n": 0}

        def once() -> Response:
            tries["n"] += 1
            waited = throttle.wait_turn(host)
            if to_obs:
                signed = dict(hdrs)
                if self.keys.token:
                    signed["x-obs-security-token"] = self.keys.token
                obs_client.sign(method.upper(), key, signed, sub)
            elif self.token:
                signed = dict(hdrs, **{"X-Auth-Token": self.token})
            else:
                signed = sign.sign(method, url, dict(hdrs, **{"X-Security-Token": self.keys.token})
                                   if self.keys.token else hdrs, data, self.keys.ak, self.keys.sk)
            req = urllib.request.Request(url, data=data if body is not None else None, method=method.upper())
            for k, v in signed.items():
                req.add_header(k, v)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    throttle.log_call(self.label, service, self.region, method.upper(), resp.status, waited)
                    return self._response(resp.status, resp.read(MAX_READ + 1))
            except urllib.error.HTTPError as exc:
                throttle.log_call(self.label, service, self.region, method.upper(), exc.code, waited)
                r = self._response(exc.code, exc.read(MAX_READ + 1))
                if exc.code in _TRANSIENT:
                    # the gateway may name its own wait: take it before the next try, within the job's budget
                    hint = throttle.retry_after(exc.headers.get("Retry-After") if exc.headers else None)
                    if hint and tries["n"] < 3 and (self.job is None or self.job.remaining() > hint):
                        jobs.pause(hint)
                    raise _Transient(r)
                return r
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
                throttle.log_call(self.label, service, self.region, method.upper(), 0, waited)
                raise _Transient(CloudError("no answer from the %s endpoint (%s)" % (service, type(exc).__name__)))

        try:
            return jobs.retry(once, attempts=3, delay=2.0, job=self.job, retry_on=(_Transient,))
        except _Transient as exc:
            last = exc.args[0]
            if isinstance(last, Response):
                return last
            raise last from None

    def _response(self, status: int, raw: bytes) -> Response:
        if self.whole and 200 <= status < 300 and len(raw) <= WHOLE:
            return Response(status, None, self.clean(raw.decode("utf-8", "replace")), len(raw), False)
        text = self.clean(raw[:CUT].decode("utf-8", "replace"))
        if len(raw) > MAX_READ:
            return Response(status, None, text, len(raw), True)
        try:
            data = json.loads(raw) if raw else None
        except ValueError:
            data = None
        if data is None and status < 300:
            # OBS lists in XML: the buckets, the keys of a bucket or its tags come whole as data, not as cut text
            found = obs.xml_result(raw)
            if found is not None:
                data = json.loads(self.clean(json.dumps(found, ensure_ascii=False)))
        if data is None and status >= 300:
            # OBS answers its errors in XML: their code and message go where a JSON error of the gateway has them
            code, msg = obs.xml_error(raw[:4096])
            if code or msg:
                data = {"code": self.clean(code), "message": self.clean(msg)}
        return Response(status, data, text, len(raw), data is None and len(raw) > CUT)

    def get(self, service: str, path: str, query=None, headers: dict[str, str] | None = None) -> Response:
        return self.request("GET", service, path, query=query, headers=headers)

    def buckets(self) -> jobs.Listing:
        """The buckets of this region as sweep items (GET /, then GET /BUCKET?tagging for each): list, empty or
        unknown. The id and the name of an item are the bucket's name, its tags come as {key, value}; a bucket
        without tags (404 NoSuchTagSet) has none, a bucket gone in between (404 NoSuchBucket) is left out, a bucket
        of another region too. Any other answer makes the listing unknown, never empty."""
        try:
            r = self.get("obs", "/")
        except CloudError as err:
            return jobs.Listing.unknown(str(err))
        found = jobs.dig(r.data, "buckets") if r.ok else None
        if not isinstance(found, list):
            return jobs.Listing.unknown("HTTP %d" % r.status if not r.ok else "the answer holds no list of buckets")
        items = []
        for b in found:
            name = b.get("name") if isinstance(b, dict) else None
            if not isinstance(name, str) or b.get("location", self.region) != self.region:
                continue
            if not _BUCKET_RE.match(name):
                return jobs.Listing.unknown("a bucket name that cannot be called")
            try:
                t = self.get("obs", "/" + name, {"tagging": ""})
            except CloudError as err:
                return jobs.Listing.unknown(str(err))
            code = jobs.dig(t.data, "code")
            if t.status == 404 and code == "NoSuchBucket":
                continue
            if t.status == 404 and code == "NoSuchTagSet":
                tags = []
            elif t.ok and isinstance(jobs.dig(t.data, "tags"), list):
                tags = t.data["tags"]
            else:
                return jobs.Listing.unknown("the tags of a bucket: HTTP %d" % t.status)
            items.append({"id": name, "name": name, "created": b.get("created") or "", "tags": tags})
        return jobs.Listing.of(items)

    def project_id(self) -> str:
        """The id of the project named like the region (IAM, /v3/projects?name=<region>)."""
        if self._project_id is None:
            r = self.get("iam", "/v3/projects", {"name": self.region})
            if not r.ok:
                raise CloudError("the project of %s cannot be read: HTTP %d" % (self.region, r.status), r.status)
            found = [p for p in jobs.dig(r.data, "projects", default=[]) or [] if isinstance(p, dict)
                     and p.get("name") == self.region and isinstance(p.get("id"), str)]
            if len(found) != 1:
                raise CloudError("the key reaches %d projects named %s, not one" % (len(found), self.region))
            self._project_id = found[0]["id"]
        return self._project_id

    def domain_id(self) -> str:
        """The id of the account the key belongs to (IAM, /v3/auth/domains), read once."""
        if self._domain_id is None:
            r = self.get("iam", "/v3/auth/domains")
            if not r.ok:
                raise CloudError("the account of the key cannot be read: HTTP %d" % r.status, r.status)
            found = [d.get("id") for d in jobs.dig(r.data, "domains", default=[]) or [] if isinstance(d, dict)
                     and isinstance(d.get("id"), str) and d.get("id")]
            if len(found) != 1:
                raise CloudError("the key reaches %d accounts, not one" % len(found))
            self._domain_id = found[0]
        return self._domain_id

    def expand(self, path: str) -> str:
        """`path` with {project_id} and {domain_id} filled in (ask 2026-12-15-tcp-bqxi-12)."""
        if "{project_id}" in path:
            path = path.replace("{project_id}", self.project_id())
        if "{domain_id}" in path:
            path = path.replace("{domain_id}", self.domain_id())
        return path

    def expand_query(self, query):
        """`query` (a dict or a list of pairs) with {project_id} and {domain_id} filled in its values; a query
        without them comes back as it was."""
        if not query:
            return query
        pairs = query.items() if isinstance(query, dict) else query
        values = [x for _, v in pairs for x in (v if isinstance(v, list) else [v])]
        if not any(isinstance(x, str) and p in x for x in values for p in PLACEHOLDERS):
            return query

        def one(v):
            if isinstance(v, list):
                return [one(x) for x in v]
            return self.expand(v) if isinstance(v, str) else v

        if isinstance(query, dict):
            return {k: one(v) for k, v in query.items()}
        return [(k, one(v)) for k, v in query]

    def list(self, service: str, path: str, key: str, *, query: dict | None = None, paging: str = "marker",
             limit: int = 100, marker_field: str = "id", max_pages: int = 200,
             headers: dict[str, str] | None = None) -> jobs.Listing:
        """Every item under `key`, page by page: list, empty or unknown. A page that is not an answer with a list
        under `key` makes the whole listing unknown, never empty. `headers` go with every page (X-Project-Id for a
        path without the project, as ELB and NAT v2.0)."""
        if paging not in PAGINGS:
            raise CloudError("paging is marker, offset or none")
        items: list = []
        q = dict(query or {})
        if paging != "none":
            given = q.get("limit")
            given = given[0] if isinstance(given, list) and given else given
            if given is not None:                  # the caller's page size wins over the default of the pager
                try:
                    limit = int(given)
                except (TypeError, ValueError):
                    raise CloudError("limit in the query is a number") from None
            q["limit"] = str(limit)
        for _ in range(max_pages):
            try:
                r = self.get(service, path, q, headers)
            except CloudError as err:
                return jobs.Listing.unknown(str(err))
            if not r.ok:
                return jobs.Listing.unknown("HTTP %d" % r.status)
            page = jobs.dig(r.data, key)
            if not isinstance(page, list):
                return jobs.Listing.unknown("the answer holds no list under %s" % key)
            items.extend(page)
            if paging == "none" or len(page) < limit:
                return jobs.Listing.of(items)
            if paging == "marker":
                last = jobs.dig(page, -1, marker_field)
                if not isinstance(last, str) or not last:
                    return jobs.Listing.unknown("the last item of a page has no %s to go on from" % marker_field)
                q["marker"] = last
            else:
                q["offset"] = str(int(q.get("offset", "0")) + len(page))
        return jobs.Listing.unknown("more than %d pages" % max_pages)


def settings() -> tuple[obs.Keys, str | None]:
    """(keys, endpoint) from the environment of the owner side. Refused as the work user."""
    if config.is_work_user():
        raise CloudError("the work user has no cloud key yet; it gets its own with T-100")
    try:
        keys = obs.keys_from_reference(os.environ.get(KEYS_ENV))
    except obs.OBSError as err:
        raise CloudError("%s: %s" % (KEYS_ENV, err)) from None
    return keys, os.environ.get(ENDPOINT_ENV) or None


def mask(value: str) -> str:
    """The first four characters of an id and an ellipsis."""
    return value[:4] + "..." if len(value) > 4 else value


def cut_line(size: int) -> str:
    """The line that says an answer that is not JSON was cut and how long the whole was."""
    if size > MAX_READ:
        return "awb cloud: the answer was cut to its first %d of more than %d bytes" % (CUT, MAX_READ)
    return "awb cloud: the answer is not JSON and was cut to its first %d of %d bytes" % (CUT, size)


def _pairs(values: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for item in values:
        if "=" not in item:
            raise CloudError("a query reads K=V")
        k, v = item.split("=", 1)
        out.setdefault(k, []).append(v)
    return out


def _header_pairs(values: list[str]) -> dict[str, str]:
    """--header K=V (or K:V) into one object; the key service checks the names and values."""
    out: dict[str, str] = {}
    for item in values:
        cut = min((i for i in (item.find("="), item.find(":")) if i > 0), default=-1)
        if cut < 0:
            raise CloudError("a header reads K=V, for example Client-Request-Id=ID")
        out[item[:cut].strip()] = item[cut + 1:].strip()
    return out


def _keys_error():
    from awb.tcp import keys

    return keys.KeysError


def main(argv: list[str] | None = None) -> int:
    """`awb cloud projects|get|sweep`. Exit 0 answered, 1 the API said no (4xx or 5xx), 2 no answer, unknown or usage."""
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb cloud", description="Read-only calls to the TCP API with the owner's key.")
    sub = ap.add_subparsers(dest="command", parser_class=SafeParser)
    p = sub.add_parser("projects", help="the projects the key reaches")
    p.add_argument("--region", default="eu-de")
    g = sub.add_parser("get", help="one GET, or a paged list with --list KEY")
    g.add_argument("service")
    g.add_argument("path")
    g.add_argument("--region", default="eu-de")
    g.add_argument("--query", action="append", default=[], metavar="K=V")
    g.add_argument("--list", dest="list_key", default=None, metavar="KEY")
    g.add_argument("--paging", default="marker", choices=PAGINGS)
    g.add_argument("--limit", type=int, default=100)
    w = sub.add_parser("sweep", help="servers, disks, addresses and network resources that are untagged, expired, "
                                     "not in RESOURCES.md or idle (T-61)")
    w.add_argument("--region", default="eu-de")
    w.add_argument("--today", default=None, metavar="YYYY-MM-DD")
    w.add_argument("--buckets", action="store_true", help="the OBS buckets too, one call per bucket for its tags")
    u = sub.add_parser("usage", help="calls to the TCP API per day and every 429, from the call log")
    u.add_argument("--month", default=None, metavar="YYYY-MM")
    sub.add_parser("tenants", help="the tenants of the key service, their keys and the names of their secrets")
    k = sub.add_parser("call", help="one call through the key service: the key never reaches this process (the "
                                    "service graph with --tenant entra-<name>: Microsoft Graph on an Entra test "
                                    "directory; the service oneclick with --tenant oneclick-<name>: reads of the "
                                    "oneclick admin API for tcp-6edq)")
    k.add_argument("method")
    k.add_argument("service")
    k.add_argument("path")
    k.add_argument("--tenant", required=True)
    k.add_argument("--role", default="read", choices=("read", "lab"))
    k.add_argument("--region", default=None)
    k.add_argument("--query", action="append", default=[], metavar="K=V")
    k.add_argument("--body", default=None, metavar="FILE", help="a JSON file; a password field may hold {{secret:NAME}}")
    k.add_argument("--header", action="append", default=[], metavar="K=V",
                   help="an extra request header such as Client-Request-Id=ID (not a header of the signature)")
    k.add_argument("--project", default=None, help="the project code (default: the project of the working folder)")
    k.add_argument("--scope", default=None, metavar="NAME|ID",
                   help="a read-only tenant only: the TCP project to read (eu-de, eu-nl, eu-de_<suffix> or its id); "
                        "its region decides the endpoints")
    k.add_argument("--whole", action="store_true",
                   help="a GET of an OBS object: the whole text up to 1 MiB, not its first %d bytes" % CUT)
    k.add_argument("--json", dest="plain_json", action="store_true",
                   help="stdout carries the JSON answer alone, nothing after it, and no note goes to stderr on a "
                        "2xx answer (F6): a parser reads stdout as one JSON document; an answer that is not JSON "
                        "is printed as a JSON string")
    wt = sub.add_parser("wait", help="wait for one state of a resource instead of a sleep loop: one GET through the "
                                     "key service every --every seconds until --until FIELD=VALUE holds, --gone "
                                     "(404) or --ready N of a Kubernetes answer are ready (--cluster ID: inside a "
                                     "cluster of the open lab run); exit 0 reached, 1 a --fail value, 3 timeout "
                                     "(awb/tcp/cloudwait.py)")
    wt.add_argument("service")
    wt.add_argument("path")
    wt.add_argument("--tenant", required=True)
    wt.add_argument("--until", default=None, metavar="FIELD=VALUE[,VALUE]",
                    help="a dotted field of the answer, for example server.status=ACTIVE or status.phase=Available")
    wt.add_argument("--gone", action="store_true", help="wait until the GET answers 404")
    wt.add_argument("--ready", default=None, metavar="N|all",
                    help="a Kubernetes answer: wait until N are ready (the pods or nodes of a list by their "
                         "condition Ready, the ready replicas of a Deployment, StatefulSet or DaemonSet, the Active "
                         "nodes of a CCE cluster), or with all until everything wanted is ready")
    wt.add_argument("--cluster", default=None, metavar="ID",
                    help="the CCE cluster whose Kubernetes API the path names (header X-Cluster-ID); the read goes "
                         "through the open lab run of this folder, for example: awb cloud wait cce "
                         "/api/v1/namespaces/default/pods --tenant T --cluster ID --ready 3")
    wt.add_argument("--fail", default=None, metavar="FIELD=VALUE[,VALUE]", help="stop with exit 1 when this shows")
    wt.add_argument("--timeout", type=float, default=900.0, help="seconds, at most 3600 (default 900)")
    wt.add_argument("--every", type=float, default=20.0, help="seconds between reads, at least 5 (default 20)")
    wt.add_argument("--region", default=None)
    wt.add_argument("--query", action="append", default=[], metavar="K=V")
    wt.add_argument("--header", action="append", default=[], metavar="K=V")
    wt.add_argument("--project", default=None)
    wt.add_argument("--scope", default=None, metavar="NAME|ID")
    lc = sub.add_parser("lease-check", help="the live check of a leased key: P2 and P3 of T12 part 3 (owner side)")
    lc.add_argument("alias")
    lc.add_argument("--region", default=None)
    lc.add_argument("--yes", action="store_true", help="make and delete the throw-away resources (else a dry run)")
    lc.add_argument("--no-terraform", action="store_true")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    if not args.command:
        ap.print_usage(sys.stderr)
        return 2
    if args.command == "usage":
        from awb.tcp import throttle

        month = args.month or datetime.date.today().strftime("%Y-%m")
        if not re.match(r"^\d{4}-\d{2}$", month):
            print("awb cloud: the month reads like 2026-09", file=sys.stderr)
            return 2
        print("\n".join(throttle.usage_lines(config.paths().shared, month)))
        return 0
    if args.command == "wait":
        from awb.tcp import cloudwait

        return cloudwait.main(args)
    if args.command in ("tenants", "call"):
        return _through_service(args)
    if args.command == "lease-check":
        from awb.tcp import leasecheck

        if config.is_work_user():
            print("awb cloud: the lease check is the owner's", file=sys.stderr)
            return 2
        try:
            return leasecheck.main(args.alias, args.region, args.yes, not args.no_terraform)
        except (CloudError, _keys_error()) as err:
            print("awb cloud: %s" % err, file=sys.stderr)
            return 1
    try:
        keys, endpoint = settings()
        job = jobs.Job("cloud", None)
        c = Client(keys, args.region, endpoint=endpoint, job=job)
        if args.command == "sweep":
            from awb.tcp import sweep as _sweep
            try:
                today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
            except ValueError:
                raise CloudError("the date reads like 2026-09-25") from None
            try:
                handles, where = _sweep.open_handles(config.paths())
            except _sweep.SweepError as err:
                print("awb cloud: %s" % err, file=sys.stderr)
                return 2
            if where:
                print("awb cloud: %s" % where, file=sys.stderr)

            def lister(service, path, key, paging, query=None, project_header=False):
                if service == "obs":
                    return c.buckets()
                headers = {"X-Project-Id": c.project_id()} if project_header else None
                return c.list(service, path, key, query=query, paging=paging, headers=headers)
            rep = _sweep.sweep(lister, today, handles, _sweep.known_ids(config.paths().projects_root),
                               _sweep.ALL_SOURCES + (_sweep.OBS_SOURCES if args.buckets else ()))
            try:
                handles.save()
            except _sweep.SweepError as err:
                print("awb cloud: %s" % err, file=sys.stderr)
                return 2
            for line in _sweep.report_lines(rep):
                print(handles.mask(line))
            return 2 if rep.unknown else 0
        if args.command == "projects":
            r = c.get("iam", "/v3/projects")
            if not r.ok:
                print("awb cloud: HTTP %d %s" % (r.status, r.text), file=sys.stderr)
                return 1
            rows = [p for p in jobs.dig(r.data, "projects", default=[]) or [] if isinstance(p, dict)]
            for p in sorted(rows, key=lambda x: str(x.get("name"))):
                print("%-24s %s" % (p.get("name"), mask(str(p.get("id", "")))))
            print("awb cloud: %d project(s)" % len(rows))
            return 0
        query = _pairs(args.query)
        if args.list_key:
            listing = c.list(args.service, args.path, args.list_key, query=query, paging=args.paging,
                             limit=args.limit)
            print("awb cloud: %s" % listing.describe())
            for item in listing.items:
                print(json.dumps(item, ensure_ascii=False, sort_keys=True))
            return 2 if listing.state == jobs.UNKNOWN else 0
        r = c.get(args.service, args.path, query)
        if r.data is not None:
            print(json.dumps(r.data, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(r.text)
        if r.cut:
            print(cut_line(r.size), file=sys.stderr)
        if not r.ok:
            print("awb cloud: HTTP %d" % r.status, file=sys.stderr)
            return 1
        return 0
    except CloudError as err:
        print("awb cloud: %s" % err, file=sys.stderr)
        return 2


def _project_code(arg: str | None) -> str | None:
    if arg:
        return arg
    from awb import review

    scope = review.find_project() / "SCOPE.md"
    try:
        for line in scope.read_text(encoding="utf-8").splitlines():
            if line.startswith("- code:"):
                return line.split(":", 1)[1].strip()
    except OSError:
        return None
    return None


def _through_service(args) -> int:
    from awb.tcp import keys as _keys

    if args.command == "tenants":
        return _keys.main(["status"])
    try:
        body = None
        if args.body:
            try:
                body = json.loads(open(args.body, encoding="utf-8").read())
            except (OSError, ValueError):
                print("awb cloud: the body file is not readable JSON", file=sys.stderr)
                return 2
        try:
            tenant = tenantname.canonical(args.tenant)
        except tenantname.OldNameRefused as err:
            print("awb cloud: %s" % err, file=sys.stderr)
            return 2
        req = {"op": "call", "tenant": tenant, "role": args.role, "method": args.method.upper(),
               "service": args.service, "path": args.path, "region": args.region, "query": _pairs(args.query),
               "body": body, "project": _project_code(args.project)}
        if args.scope:
            req["scope"] = args.scope
        if args.header:
            req["headers"] = _header_pairs(args.header)
        if getattr(args, "whole", False):
            if req["method"] != "GET" or args.service != "obs":
                print("awb cloud: --whole reads an OBS object: GET obs /BUCKET/KEY", file=sys.stderr)
                return 2
            req["whole"] = True
        answer = _keys.request(_keys.call_socket(), req)
    except (_keys.KeysError, CloudError) as err:
        print("awb cloud: %s" % err, file=sys.stderr)
        return 2
    if not answer.get("ok"):
        # a one-word answer of the key service (rate, refused) is printed as its reason line
        error = answer.get("error")
        line = (_keys.BARE_REASONS.get(error, error) if isinstance(error, str) and error
                else answer.get("refusal") or error)
        print("awb cloud: %s" % line, file=sys.stderr)
        _not_made(args, tenant, "refused", str(line))
        return 2
    status = int(answer.get("status") or 0)
    if 200 <= status < 300:
        # the names of resources this call shows join the list the facts are checked against (awb/labnames.py),
        # for every tenant and role, as the lab client does for its own calls
        from awb import labnames

        labnames.note_call(tenant, req.get("project") or "", req["method"], args.service, args.path, body,
                           answer.get("data") if answer.get("data") is not None else answer.get("text"))
    if not 200 <= status < 300:
        data = answer.get("data") if isinstance(answer.get("data"), dict) else {}
        said = " ".join(str(data.get(k) or "") for k in ("code", "error_code", "message", "error_msg")).strip()
        if owned_already(args, status, answer):
            print(OWNED_LINE % create_label(args.method, args.service, args.path, _pairs(args.query))[1],
                  file=sys.stderr)
        else:
            _not_made(args, tenant, "HTTP %d" % status, said or str(answer.get("text") or "")[:200])
    if getattr(args, "plain_json", False):
        # F6 (tcp-bytg 2026-11-30): one JSON document on stdout and no note on a 2xx answer, so `2>&1 | json` holds
        data = answer.get("data")
        print(json.dumps(data if data is not None else answer.get("text") or None, ensure_ascii=False, sort_keys=True))
        if not 200 <= status < 300:
            print("awb cloud: HTTP %d" % status, file=sys.stderr)
            return 1 if status else 2
        return 0
    if answer.get("data") is not None:
        print(json.dumps(answer["data"], ensure_ascii=False, indent=2, sort_keys=True))
    elif answer.get("text"):
        print(answer["text"])
    if answer.get("cut"):
        print(cut_line(int(answer.get("size") or 0)), file=sys.stderr)
    if answer.get("tagged"):
        # PT: what holds for the awb-project tag of a create (awb/tcp/projecttags.py)
        print("awb cloud: project tag %s" % answer["tagged"], file=sys.stderr)
    if not 200 <= status < 300:
        print("awb cloud: HTTP %d" % status, file=sys.stderr)
        return 1 if status else 2
    return 0


NOT_MADE_LINE = ("awb cloud: nothing was made: this %s create was %s. Do not list it as live in RESOURCES.md and do not "
                 "go on as if it existed; %s")


OWNED_LINE = ("awb cloud: the bucket %s exists already and is ours (409 BucketAlreadyOwnedByYou): this call made "
              "nothing new, so it is no create of this run; RESOURCES.md keeps the row it has")
"""A bucket PUT that met a bucket of the same account (review of 2026-12-06, G7): no "not created" row, since the
bucket is there, and no create either. A 409 BucketAlreadyExists (the name is someone else's) stays a failure."""
OWNED_CODE = "BucketAlreadyOwnedByYou"


def owned_already(args, status: int, answer: dict) -> bool:
    """True for a bucket create of `awb cloud call` that answered 409 BucketAlreadyOwnedByYou."""
    made = create_label(args.method, args.service, args.path, _pairs(args.query))
    if status != 409 or made is None or made[0] != "obs bucket":
        return False
    data = answer.get("data") if isinstance(answer.get("data"), dict) else {}
    code = str(data.get("code") or data.get("Code") or "")
    if not code:
        code = obs.xml_error(str(answer.get("text") or ""))[0]
    return code == OWNED_CODE


def create_label(method: str, service: str, path: str, query) -> tuple[str, str] | None:
    """(label, name) of a write that makes a resource: a bucket PUT of OBS (its name) or a POST create of another
    service (projecttags.is_create, no name). None for any other write."""
    from awb.tcp import projecttags

    method = method.upper()
    if service == "obs":
        bucket, _, key = path.lstrip("/").partition("/")
        if method == "PUT" and bucket and not key and not query:
            return "obs bucket", bucket
        return None
    if service == "graph":
        return None             # an Entra object is no resource of a TCP tenant: no RESOURCES.md row
    if projecttags.is_create(method, service, path):
        segs = [s for s in path.strip("/").split("/") if s and "{" not in s]
        return "%s %s" % (service, segs[-1] if segs else "resource"), ""
    return None


def _not_made(args, tenant: str, said: str, reason: str) -> None:
    """A refused or failed create of awb cloud call: one line that nothing was made and, inside a project folder,
    a RESOURCES.md row in the state "not created" (tcp-ozho 2026-11-28: the bucket create was refused and the
    project went on for a week as if the bucket existed). Never changes the exit code."""
    from awb import config, labclient

    made = create_label(args.method, args.service, args.path, _pairs(args.query))
    if made is None:
        return
    label, name = made
    where = "no project folder here, nothing recorded"
    try:
        root = config.scope_root(Path(os.path.abspath(Path.cwd())))
        if root is not None and (root / "SCOPE.md").is_file():
            handle = labclient.not_created_row(root, tenant, label, name, args.region, said, reason)
            where = "RESOURCES.md row %s records it as not created" % handle
    except (labclient.LabClientError, OSError, ValueError) as err:
        where = "the RESOURCES.md row could not be written (%s)" % err
    print(NOT_MADE_LINE % (label, said if said == "refused" else "answered " + said, where), file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
