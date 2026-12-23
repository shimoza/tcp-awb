"""The key service: keys, logins and passwords of the test tenants, used for the sessions and never shown to them
(T-100).

The service (`awb keys serve`, a systemd service of the owner like the vault daemon) holds the secrets in memory
only. The owner loads them from his password store after every start (`awb keys unlock`); a restart forgets them.
A reload (`awb keys reload`, what `awb deploy` runs after a code update) keeps them: the service starts
`awb keys serve --takeover FD` itself and hands the tenants and settings to it as one line on an anonymous socket
pair, with a sha256 over both that the new process must give back before it serves (awb/handover.py, hand_over).
A working session never reads a key: it sends its call to the service, which checks it, fills in what it may,
signs it, sends it to the TCP API and answers with every secret taken out. A call to obs is signed the OBS way
(awb/obs.py, path `/BUCKET[/KEY]`, `/` lists the buckets), every other service the way of the API gateway
(SDK-HMAC-SHA256, awb/sign.py). An OBS call never reaches the two exchange buckets (awb xchg has them) and an OBS
write reaches only a bucket named after the project of the call (<code>-...), as the lease policy allows. A
session's OBS read reaches those buckets too and one the owner granted its project (awb/tcp/bucketgrant.py); a
granted bucket is refused for every other project.

The password store layout, one tenant per alias (the alias of `awb tenant add`):

    awb/tenant/<alias>/ak, awb/tenant/<alias>/sk            the read key: GET and HEAD only
    awb/tenant/<alias>/lab/ak, awb/tenant/<alias>/lab/sk    the lab key: every method, writes need a project code
    awb/tenant/<alias>/secret/<name>                        a login, a password or another secret by name
    awb/tenant/<alias>/login/domain, login/user, login/password
                                                            the console login of a read-only tenant (RT)
    awb/tenant/<alias>/write/ak, write/sk, or write/login/domain, user, password
                                                            the write credential of a customer tenant (TW)

A read-only tenant (task RT, awb/tcp/readonly.py: the readonly line of keys.conf) allows GET and HEAD only for
every role and caller, with its read key or with a token of its login that the service takes from IAM, holds in
memory and renews; a session reaches it only from a project the owner granted it (awb tenant grant). A call may
name a project of the tenant (`scope`: eu-de, eu-de_<suffix> or an id), checked against GET /v3/auth/projects (its
domain, its region one of the tenant's) and read with a token of that project; the op `projects` lists them.
In write mode (task TW, the tenant_write line of keys.conf, awb/tenantmode.py) such a customer tenant takes every
method for the projects granted it, signed with its write credential, which the service holds only while the
tenant is in write mode; a lab run and `lab_obs` work there too. The admin op `tenant_readonly` switches it back at
once: the write credential is forgotten and the open lab obs jobs of the tenant are aborted.

Two sockets, one JSON object per line and one answer per connection:

    admin  <vault>/keys-admin.sock, mode 600, the owner only     ping, status, load, lock, reload, notify,
                                                                bucket_list, bucket_get, bucket_put,
                                                                bucket_archive, lab_list, lab_input_put
    call   /run/awb-keys/cloud.sock, mode 660, group awb         ping, tenants, call, projects, doc_get,
                                                                lab_run, lab_call, lab_obs

`lab_run` and `lab_call` (task LR, awb/tcp/labadmin.py) reach the lab tenants of the lab_admin line of keys.conf
with their admin login (awb/admin/<alias>/domain, user, password in pass, loaded at `awb keys unlock`): any method on
any service, IAM, STS and OBS included, only inside an open run of the calling project, every create recorded and
deleted at the end of the run. The session never gets the password or a whole token. `lab_obs` (task LO,
awb/tcp/labobs.py) moves a large file to or from OBS in such a run as a background job of the service; the file comes
as an open descriptor over the socket (SCM_RIGHTS, at most MAX_FDS with the request line), never as a path.

A call of the service `graph` (dev ask 2026-12-11-tcp-bqxi-10, awb/tcp/graph.py) goes to Microsoft Graph on one of
the owner's Entra ID test directories (the entra_test line of keys.conf, its client credential in
awb/entra/<alias>/tenant_id, client_id and client_secret in pass, loaded at `awb keys unlock`), signed with an app
token the service takes by the client credentials flow and holds in memory; graph.py says what it refuses.

A call of the service `oneclick` (awb/tcp/oneclick.py, the owner's word of 2026-12-15 for tcp-6edq) reads the admin
API of the vendor VDI platform oneclick on an instance of the oneclick_read line of keys.conf (its base_url and a
bearer token, or an API client's client_id and client_secret, in awb/oneclick/<alias>/ in pass, loaded at `awb keys
unlock`): GET and HEAD only, for the projects of oneclick.PROJECTS only; oneclick.py says what it refuses.

`doc_get` (task DF) fetches one page of public documentation for a session (awb/tcp/doc.py says what it checks):
the service runs as the owner and has internet, the work user does not. It needs no unlock and reads no key.

A call names the tenant, the role (read or lab), the method, the service, the path (with {project_id} or {domain_id}
when needed, {domain_id} also in a query value), the region, the query and a JSON body. Checks before anything is sent: the tenant is registered (awb
tenant add) and loaded, the role has a key and allows the method, the region is one of the tenant's, a write names
an active project (tcp-xxxx) of the project register, the path and service are plain, a write never reaches an
identity service such as iam. A body may carry a secret
only as a whole value `{{secret:NAME}}` in a password field (admin_pass, password, user_password and the like):
nowhere else, so that no secret is put into a field the session can read back. A password field may also carry
`{{random:password}}` for a resource that needs a password nobody logs in with later (fact-check design D3): the
service draws a throw-away value at call time that meets the platform's password rules (16 characters, upper and
lower case, a digit and one of !@%^-_=+), sends it, takes it out of the answer like a secret and forgets it; it is
never returned, never logged. Two names are reserved per tenant and role, `{{secret:obs-ak}}` and `{{secret:obs-sk}}`:
the service fills them from the key the call itself uses (the lab key of a test tenant) and only into a script it
renders itself (findings F1 and F2 of the attacker review of 2026-11-26): a POST on ECS cloudservers (v1 and v1.1)
names the script and its parameters in `server.user_data_script` ({"name": "diskreader", "params": {...}}, the
reader of awb/tcp/diskreader.py, each parameter checked by its pattern, the bucket one of the project and the region
the one of the call); the service renders the text, fills the two names, base64-encodes it into `server.user_data`,
sends it and logs the call as "user data with the tenant key". A text the caller wrote (`server.user_data_text`, sent
as base64 user_data) or a `user_data` that carries a reserved name is refused, and so are the two names anywhere
else. Every answer leaves out the user data of a server (`user_data`, `OS-EXT-SRV-ATTR:user_data`), so a session
never reads the script back; a lease of a tenant that still holds such a server is refused, because a leased key reads
servers past this service. The answer carries the status and
the parsed body with every key and secret of the tenant replaced by <secret>, also in base64 and JSON-escaped
form. Every call is logged to `<vault>/log/cloud-YYYY-MM.tsv` with time, peer uid, tenant, role, method, service,
region, status and project; never a path, a body or a value.

Known limits: a secret that the platform returns in a changed form (hashed, split or otherwise encoded) is not
recognised in the answer; that is why a secret may only fill a password field. A read key can list everything the
tenant's IAM rights allow; give it list rights only.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets as _secrets
import socket
import string
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from awb import codes, config, labsecrets, obs
from awb import refusal_lines as _refusal_lines
from awb.tcp import bucketgrant, projecttags, readonly

CALL_SOCKET_ENV = "AWB_KEYS_SOCKET"
ADMIN_SOCKET_ENV = "AWB_KEYS_ADMIN"
DEFAULT_CALL_SOCKET = Path("/run/awb-keys/cloud.sock")
STORE_PREFIX = "awb/tenant"
ROLES = {"read": ("GET", "HEAD"), "lab": ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")}
FILL_ROLES = ("sqlserver", "helper")
"""Roles of the key store no call is signed with: their key is only filled into a script of the service (the
`sqlserver` key of awb/tcp/sqlbackup.py, made by `awb tenant sqlserver`; the `helper` key of a customer tenant, a
narrow IAM user of the customer with OBS read and write on named buckets, or any pair the owner registers under
that role, put into pass by the owner, the owner's word of 2026-11-30)."""
HELPER_ROLE = "helper"
HANDLE_OPS = ("call", "lab_call", "lab_run", "lab_obs")
"""The ops whose request may carry a bucket token (awb/handles.py) that the service fills with the real name."""
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
NO_WRITE_SERVICES = frozenset({"iam"})
NO_WRITE_PREFIXES = ("iam", "sts")
"""A service name that starts so is an identity service whatever follows (a second host name of it): no key of the
service signs a write there."""
IDENTITY_PATHS = ("/v3/users", "/v3/groups", "/v3/auth/", "/v3/roles", "/v3/domains", "/v3/os-", "/v3.0/os-",
                  "/v3-ext/", "/v5/users", "/v5/groups", "/v5/policies", "/v5/agencies")
"""The paths of users, groups, credentials, agencies and federation of the identity API: no write on them under
any service name. Compared in lower case."""
TENANT_WRITE_SERVICES = ("as", "bms", "cbr", "cce", "ces", "css", "dcs", "dds", "deh", "dms", "dns", "ecs", "eip",
                         "elb", "evs", "ims", "lts", "nat", "obs", "rds", "sdrs", "sfs", "sfs-turbo", "smn", "swr",
                         "vpc", "vpcep", "vpn")
"""The services a customer tenant in write mode takes a write on when keys.conf has no `tenant_write_services` line:
compute, network, storage and databases, what a migration builds. The line replaces the list; an identity service is
never in it."""
TENANT_WRITE_SERVICE_LINE = ("refused: write mode signs no write to the service %s; the owner names it in "
                             "tenant_write_services of keys.conf and runs awb keys unlock")


def identity_write(service, path) -> bool:
    """True when a write would go to the identity service: by the name of the service or by the path."""
    name = service if isinstance(service, str) else ""
    low = urllib.parse.unquote(path).lower() if isinstance(path, str) else ""
    return name in NO_WRITE_SERVICES or name.startswith(NO_WRITE_PREFIXES) or low.startswith(IDENTITY_PATHS)


def tenant_write_services(settings: dict) -> frozenset[str]:
    """The services of the `tenant_write_services` line, or the default list; never an identity service."""
    value = settings.get("tenant_write_services")
    names = TENANT_WRITE_SERVICES if value is None else [s.strip() for s in str(value).split(",") if s.strip()]
    return frozenset(s for s in names if _SERVICE_NAME_RE.match(s) and not identity_write(s, ""))
_NOT_ASKED = object()
"""The caller's project was not looked up: the owner, the console or a direct call of a test (K4)."""
LAB_WRITE_LINE = "refused: lab write outside the lab_writes list of keys.conf, service %s"
"""The one line of a lab write the lab_writes list does not name: the class and the service, never the path."""
LAB_WRITES_MISSING_LINE = ("refused: keys.conf has no lab_writes line, so the lab key signs no write; the owner "
                           "adds the line of awb keys lab-writes --from-recipes and runs awb keys unlock")
"""The one line of a lab write when keys.conf has no lab_writes line (K9 of the review of 2026-10-20)."""
LAB_WRITES_OLD_LINE = ("lab_writes has the old form: no lab write is signed until `awb keys lab-writes "
                       "--from-recipes` writes the new line")
"""The one line of an old service:path-prefix lab_writes line: the unlock goes on, reads work, no lab write."""
# the lease (T12 part 3, Variant B): a temporary AK/SK of the lab key for the services a project's Terraform set may
# use (keys.conf tf_services), IAM denied, 15 to 60 minutes
TF_SERVICES = ("ecs", "evs", "vpc", "elb", "nat", "dns", "obs", "ims")
LEASE_MINUTES = (15, 60)
"""Services the lab key never writes to: a new access key, user or agency would come back in a form the answer
mask does not know. Identities and credentials are made on the owner's side, never from a session."""
MAX_REQUEST = 512 * 1024
MAX_BODY = 256 * 1024
MAX_ANSWER = 8 * 1024 * 1024
READ_TIMEOUT = 10.0
CALL_TIMEOUT = 180.0
MAX_CONNECTIONS = 16
"""Connections open at once on each socket: the call socket has its own count, so sessions that hold it full never
lock the owner out of the admin socket (lock, status, unlock)."""
BUSY = "refused: the key service is busy (every connection is in use): send the call again in a few seconds"
"""The answer to a connection over MAX_CONNECTIONS, with `busy: true`; the request was not read."""
MAX_FDS = 2
"""Descriptors a request may pass (lab_obs: the file and the run log); those of any other op are closed unread."""
RATE_LIMIT = 240
"""Calls a minute of one caller project, the project of the folder token (F8 of the review of 2026-11-26): every
session runs as the work user, so a count per uid let one looping session starve all others. A call without the
token of a granted project counts per uid with the same limit (a recipe run signs more than 120 writes a minute)."""
RATE_WINDOW = 60.0
# every pattern ends with \Z, never $: `$` also matches before a trailing newline, and "iam\n" would pass as a
# service name that is not iam
_ALIAS_RE = re.compile("^" + codes.NOT_A_PROJECT + r"[a-z][a-z0-9-]{1,30}\Z")
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,40}\Z")
_SERVICE_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}\Z")
_PATH_RE = re.compile(r"^/[A-Za-z0-9_{}.:/-]{0,500}\Z")


DOMAIN_UNKNOWN_LINE = ("refused: the account of %s is not known (IAM names no domain for its key), so {domain_id} "
                       "of the path or the query cannot be filled; nothing was sent")


def wants_domain(path, query) -> bool:
    """True when a path or a query value of a call carries {domain_id} for the service to fill."""
    values = [path] + [x for v in (query or {}).values() for x in (v if isinstance(v, list) else [v])]
    return any(isinstance(x, str) and "{domain_id}" in x for x in values)


def path_refusal(path) -> str:
    """The refusal of a path that is not plain; a path with a query string is told where the query goes."""
    if isinstance(path, str) and "?" in path:
        return ("a path is plain: /v2/cloudimages; a query goes beside it (awb cloud call --query K=V, a lab call "
                "\"query\": {...}, labclient params=)")
    return "a path is plain: /v1/{project_id}/cloudservers"


_PROJECT_RE = re.compile("^%s$" % codes.TCP_PROJECT_WIDE)
"""Used with fullmatch only: `$` alone also matches before a trailing newline."""
_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]\Z")
_HEADER_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,63}\Z")
_HEADER_VALUE_RE = re.compile(r"^[\x20-\x7e]{1,256}\Z")
MAX_HEADERS = 8
SIGNING_HEADERS = frozenset(("authorization", "host", "content-length", "content-type", "x-sdk-date",
                             "x-sdk-content-sha256", "x-auth-token", "x-security-token", "x-project-id",
                             "x-domain-id"))
"""Headers a caller never sets: the key service signs and scopes the call with them itself (tcp-ui5o ask 1 of
2026-11-23 asked for a header such as Client-Request-Id of RFS)."""
_REF_RE = re.compile(r"^\{\{secret:([a-z0-9][a-z0-9_.-]{0,40})\}\}\Z")
_SECRET_FIELD_RE = re.compile(r"(?i)^(?:admin_?pass(?:word)?|password|passwd|user_?password|root_?password"
                              r"|db_?password|login_?password)\Z")
MASK = "<secret>"
TENANT_KEY_NAMES = ("obs-ak", "obs-sk")
"""Reserved secret names per tenant and role: the service fills them from the key the call itself uses and only into a
script it renders for the `user_data_script` of a server create (a helper ECS that uploads to OBS with the real key of
the tenant)."""
USER_DATA_TEXT = "user_data_text"
USER_DATA_SCRIPT = "user_data_script"
USER_DATA_SCRIPTS = ("diskreader", "sqlbackup")
"""The scripts the service renders for `user_data_script` (awb/tcp/diskreader.py, awb/tcp/sqlbackup.py)."""
SQL_BUCKET_LINE = ("user_data_script sqlbackup puts only into the bucket %s, under the object key %s/...")
SQLSERVER_MISSING_LINE = ("refused: %s holds no sqlserver key: the owner runs awb tenant sqlserver %s in his own "
                          "terminal first")
USER_DATA_LOG = "user data with the tenant key"
KEYED_LEASE_LINE = ("refused: %s still holds %d server(s) whose user data carries the key of the tenant (a disk "
                    "reader or a SQL backup test); a leased key could read it, so no lease until they are deleted")
LEASE_DENIED_READS = ("ecs:cloudServers:get", "ecs:cloudServers:list", "ecs:servers:get", "ecs:servers:list")
"""G1 of the review of 2026-11-28: the reads of a server that answer its user data. A leased key calls ECS past the
key service, where nothing strips the answer, so every lease denies them, whenever it was taken."""
KEYED_SERVER_FIELDS = frozenset(("name", "imageRef", "flavorRef", "vpcid", "nics", "security_groups", "root_volume",
                                 "availability_zone", "adminPass", "server_tags", "tags", "count", USER_DATA_SCRIPT))
"""G2 of the review of 2026-11-28: the fields a server create with a user_data_script may carry. The server gets the
key of the tenant in its user data, so what runs on it and who logs in to it is not the caller's to choose."""
KEYED_SERVER_PARTS = {"root_volume": frozenset(("volumetype", "size")), "nics": frozenset(("subnet_id", "ip_address")),
                      "security_groups": frozenset(("id",))}
KEYED_SERVER_LINE = ("refused: the server %s of %s carries the tenant key in its user data: only its GET, its delete, "
                     "its console output (customer tenant) and the attach or detach of another volume are served while it lives")
KEYED_VOLUME_LINE = ("refused: the volume %s is the system disk of a server of %s that carries the tenant key in its "
                     "user data: no snapshot, backup, image or attach of it while the server lives")
KEYED_UNKNOWN_LINE = ("refused: a server of %s that carries the tenant key in its user data is not identified yet "
                      "(its id or its system disk): reads only, ask again in a minute")
KEYED_UNKNOWN_MORE = ("; it may be another project's and a record whose server the platform no longer shows is "
                      "dropped %d minutes after its create")
KEYED_UNKNOWN_SECONDS = 300.0
"""Ask 2026-11-30-tcp-xjg4-2: a noted server that was deleted by the end of its run (or whose create made nothing)
before its system disk was read held back every write to ECS of the whole tenant, for every project, until a lease
dropped it. A record this old whose ids all answer 404 or that has no id and no server of its name, is gone."""
KEYED_BUCKET_TENANT_LINE = ("refused: %s holds the exchange buckets (bucket_tenant): no server gets its key in user "
                            "data (a disk reader or a SQL backup test runs on another test tenant)")
KEYED_CUSTOMER_LINE = ("refused: a keyed server runs on a test tenant only, not on %s, unless it holds a helper key: "
                       "the owner puts it into pass as awb/tenant/%s/helper/ak and helper/sk and runs awb keys unlock "
                       "(docs/tenants.md); the server gets that key, never the write key")
"""The owner's word of 2026-11-30: a keyed server on a customer tenant gets the helper key or nothing."""
PLAIN_USER_DATA_LINE = ("refused: user_data_text and user_data_script are served only in the server create of a lab "
                        "run (awb lab run start --tenant %s, then lab_call POST ecs /v1/{project_id}/cloudservers "
                        "with server.user_data_script), never on awb cloud call")
KEYED_GUARDED_SERVICES = frozenset(("ecs", "evs", "ims", "cbr", "csbs", "vbs", "sfs", "sfsturbo"))
"""The services a call of which could reach the disk of a server: held back while a keyed server is not known."""
KEYED_IMAGE_LINE = ("a server with a user_data_script boots a public image of the platform only (imageRef is the id "
                    "of an image GET ims /v2/cloudimages lists with __imagetype gold)")
TOKEN_LINE = ("refused: an exchange call of a session carries the key token of its project folder; run it inside "
              "the folder of the project")
"""G5 of the review of 2026-11-28: the one line of an exchange op of a session whose token names no project."""
EXCHANGE_SESSION_OPS = ("obs", "take_owner", "take_lab", "inbox_find")
_JOB_ID_RE = re.compile(r"^[0-9a-f]{32}\Z")
_SERVER_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
_SERVER_CREATE_RE = re.compile(r"^/v1(?:\.1)?/[^/]+/cloudservers\Z")
_TENANT_KEY_REF_RE = re.compile(r"\{\{secret:(obs-ak|obs-sk)\}\}")
_TEXT_SECRET_RE = re.compile(r"\{\{secret:([a-z0-9][a-z0-9_.-]{0,40})\}\}")
"""A secret of a customer tenant in the user_data_text of its keyed helper (the owner's word of 2026-11-30)."""
_USER_DATA_KEY_RE = re.compile(r"[^a-z0-9]")
_USER_DATA_PAIR_RE = re.compile(r'(?i)("[A-Za-z0-9_.:-]*user[_-]?data"\s*:\s*)("(?:[^"\\]|\\.)*"?|null)')
RANDOM_PASSWORD = "{{random:password}}"
_RANDOM_SPECIAL = "!@%^-_=+"
"""The special characters a drawn password takes: those both the ECS and the RDS password rules allow."""
LEAVE_WAIT = 200.0
"""Seconds a handed-over service waits for its calls in flight before it forgets the keys and exits: longer than one
cloud call (CALL_TIMEOUT, 180) and than the deletes of a lab run end (awb/tcp/labadmin.py END_BUDGET, 150). Until
2026-12-06 it was 70 ("a cloud call takes at most 60"), so a deploy during `awb lab run end` cleared the keys under its
deletes (docs/limits.md L-KEYS-2). The successor serves from the hand-over on; only the old process waits."""
ADMIN_OPS = ("bucket_archive", "bucket_drop_in", "bucket_get", "bucket_list", "bucket_put", "lab_input_put", "lab_list",
             "load", "lock",
             "notify", "notify_check", "ping", "reload", "status", "tenant_readonly", "load_alias", "test_login")
EXCHANGE_METHODS = ("GET", "HEAD", "PUT", "DELETE", "LIST", "COPY", "MONTHS", "OBS", "OWNER_HAS", "TAKE_OWNER", "INBOX_FIND",
                    "WEB_READ", "TAKE_LAB", "OWNER_FOLDER", "WEB_PUT_IN", "BUCKET_GET", "BUCKET_LIST", "BUCKET_PUT",
                    "BUCKET_DROP_IN", "LAB_LIST", "FETCHED", "ARCHIVE", "PUTS")
NOTIFY_MAX = 4000      # characters of an owner mail through the admin socket (awb ui watch --mail)
CONSOLE_USER = "awb-console"
"""The system user of the console's tenant inventory (F2, his decision of 2026-10-04): it alone reads a test tenant
without a project, with the read key only. Sessions run as the work user and keep the query/project rule."""


class KeysError(Exception):
    """A step of the key service that cannot run. The message never carries a key, a secret or a path of the
    password store."""


def whole_read(req: dict, method: str, service: str) -> bool:
    """`awb cloud call --whole`: a GET of an OBS object comes whole up to cloud.WHOLE bytes (dev ask
    2026-12-15-tcp-bytg-3); any other call keeps the cut of a text answer."""
    return req.get("whole") is True and method == "GET" and service == "obs"


def call_headers(req: dict) -> dict | None:
    """The extra request headers of a call (`awb cloud call --header K=V`): plain names, printable values, at most
    MAX_HEADERS, never a header of the signature or the scope and never on an OBS call. None when none were sent."""
    raw = req.get("headers")
    if raw is None or raw == {}:
        return None
    if not isinstance(raw, dict) or len(raw) > MAX_HEADERS:
        raise Refused("headers are an object of at most %d names and values" % MAX_HEADERS)
    if req.get("service") == "obs":
        raise Refused("a header is for a call through the API gateway, not for OBS")
    out: dict[str, str] = {}
    for k, v in raw.items():
        if not (isinstance(k, str) and _HEADER_NAME_RE.match(k)):
            raise Refused("a header name reads like Client-Request-Id")
        if not (isinstance(v, str) and _HEADER_VALUE_RE.match(v)):
            raise Refused("the value of header %s is 1 to 256 printable characters" % k)
        if k.lower() in SIGNING_HEADERS or k.lower() in (x.lower() for x in out):
            raise Refused("the key service sets header %s itself or it is named twice" % k)
        out[k] = v
    return out


class Refused(KeysError):
    """A call the service will not make."""


# --------------------------------------------------------------------------- the password store (owner side)


def store_root() -> Path:
    return Path(os.environ.get("PASSWORD_STORE_DIR", "~/.password-store")).expanduser()


def store_entries(root: Path | None = None) -> list[str]:
    """The entry names under awb/tenant of the password store, from the file names only."""
    base = (root or store_root()) / STORE_PREFIX
    if not base.is_dir():
        return []
    return sorted(str(f.relative_to(base))[:-4] for f in base.rglob("*.gpg") if f.is_file())


def pass_reader(entry: str, prefix: str = STORE_PREFIX) -> str:
    """The first line of a password store entry under awb/tenant (or under `prefix`: awb/admin for the admin
    logins of the lab tenants, task LR)."""
    try:
        r = subprocess.run(["pass", "show", "%s/%s" % (prefix, entry)], capture_output=True, text=True,
                           timeout=60, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.SubprocessError) as err:
        raise KeysError("the password store cannot be read (%s)" % type(err).__name__) from None
    lines = r.stdout.splitlines() if r.returncode == 0 else []
    if not lines or not lines[0].strip():
        raise KeysError("an entry of the password store gives nothing")
    return lines[0].strip()


def collect(entries: list[str], reader=pass_reader) -> dict:
    """{alias: {"roles": {role: {"ak", "sk"}}, "secrets": {name: value}}} from the entry names. An entry outside
    the layout is refused by its position in the list, never by its name."""
    tenants: dict = {}
    for n, entry in enumerate(entries, start=1):
        parts = entry.split("/")
        if not parts or not _ALIAS_RE.match(parts[0]):
            raise KeysError("entry %d of awb/tenant is not under a tenant alias" % n)
        t = tenants.setdefault(parts[0], {"roles": {}, "secrets": {}})
        if len(parts) == 2 and parts[1] in ("ak", "sk"):
            t["roles"].setdefault("read", {})[parts[1]] = reader(entry)
        elif len(parts) == 3 and (parts[1] in ROLES or parts[1] in FILL_ROLES) and parts[2] in ("ak", "sk"):
            t["roles"].setdefault(parts[1], {})[parts[2]] = reader(entry)
        elif len(parts) == 3 and parts[1] == "secret" and _NAME_RE.match(parts[2]):
            t["secrets"][parts[2]] = reader(entry)
        elif len(parts) == 3 and parts[1] == "login" and parts[2] in readonly.LOGIN_PARTS:
            t.setdefault("login", {})[parts[2]] = reader(entry)
        elif len(parts) == 3 and parts[1] == "write" and parts[2] in readonly.WRITE_KEY_PARTS:
            t["roles"].setdefault("write", {})[parts[2]] = reader(entry)
        elif len(parts) == 4 and parts[1:3] == ["write", "login"] and parts[3] in readonly.LOGIN_PARTS:
            t.setdefault("write_login", {})[parts[3]] = reader(entry)
        else:
            raise KeysError("entry %d of awb/tenant does not follow the layout (ak, sk, lab/ak, lab/sk, sqlserver/ak, sqlserver/sk, helper/ak, helper/sk, secret/NAME, "
                            "login/domain|user|password, write/ak|sk, write/login/domain|user|password)" % n)
    for alias, t in tenants.items():
        for role, pair in t["roles"].items():
            if set(pair) != {"ak", "sk"}:
                raise KeysError("the %s key of %s lacks its ak or sk" % (role, alias))
        if "login" in t and set(t["login"]) != set(readonly.LOGIN_PARTS):
            raise KeysError("the login of %s lacks its domain, user or password" % alias)
        if "write_login" in t and set(t["write_login"]) != set(readonly.LOGIN_PARTS):
            raise KeysError("the write login of %s lacks its domain, user or password" % alias)
    return tenants


# --------------------------------------------------------------------------- the service


def _digest(tenants, settings) -> str:
    """sha256 over the canonical JSON of what a service holds: the hand-over compares it, so a successor that got
    masked, empty or summary-shaped values is refused before it serves. It travels on the socket pair only."""
    return hashlib.sha256(json.dumps([tenants, settings], sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _takeover_command(fd: int) -> list[str]:
    """The new key service of a reload, like vault._takeover_command; the tests replace it with a stand-in."""
    return [sys.executable, "-I", "-m", "awb", "keys", "serve", "--takeover", str(fd)]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _b64_inner(raw: bytes) -> set[str]:
    """S2 of REVIEW-SQLBACKUP-F5: the base64 of `raw` inside a longer text, for each of the three alignments (0, 1
    or 2 bytes before it): the characters that depend on `raw` alone, standard and URL-safe."""
    out = set()
    for pad in (0, 1, 2):
        total = pad + len(raw)
        for enc in (base64.b64encode, base64.urlsafe_b64encode):
            text = enc(b"\0" * pad + raw + b"\0\0").decode()
            start, end = (0 if pad == 0 else 4), (total // 3) * 4
            if end - start >= 8:
                out.add(text[start:end])
    return out


def _variants(value: str) -> list[str]:
    raw = value.encode("utf-8")
    out = {value, json.dumps(value)[1:-1], base64.b64encode(raw).decode(), base64.urlsafe_b64encode(raw).decode()}
    out |= _b64_inner(raw)
    return sorted((v for v in out if len(v) >= 4), key=len, reverse=True)


secret_forms = _variants
"""Every form a secret value is masked in: plain, JSON-escaped, base64 whole and inside a longer text."""


def login_names(tenant: dict) -> list[str]:
    """The IAM user and domain names of every login the service holds for a tenant (the console login of a read-only
    tenant, the write login of a customer tenant, the admin login of a lab tenant): an answer or a lab log carries
    them as plain values (the user of an MRS job, the Owner of a Spark DESCRIBE line, a YARN user), which
    labsecrets.mask_names replaces by [login]. They stay in this process; a session never gets the list."""
    out = []
    for part in ("login", "write_login", "admin"):
        held = tenant.get(part) if isinstance(tenant, dict) else None
        if isinstance(held, dict):
            out += [v for k, v in held.items() if k in ("user", "domain") and isinstance(v, str) and v.strip()]
    return out


def random_password(length: int = 16) -> str:
    """A throw-away password: upper and lower case letters, digits and one special character at least, drawn with
    the secrets module."""
    alphabet = string.ascii_letters + string.digits + _RANDOM_SPECIAL
    while True:
        value = "".join(_secrets.choice(alphabet) for _ in range(length))
        if (any(c.islower() for c in value) and any(c.isupper() for c in value) and any(c.isdigit() for c in value)
                and any(c in _RANDOM_SPECIAL for c in value) and value[0].isalnum()):
            return value


def fill(obj, secrets: dict[str, str], key: str | None = None, drawn: list[str] | None = None):
    """The body with every `{{secret:NAME}}` replaced, allowed only as the whole value of a password field. A
    `{{random:password}}` there gets a drawn throw-away value, appended to `drawn` so the answer can be masked."""
    if isinstance(obj, dict):
        return {k: fill(v, secrets, str(k), drawn) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, secrets, key, drawn) for v in obj]
    if isinstance(obj, str) and "{{random" in obj:
        if obj != RANDOM_PASSWORD:
            raise Refused("a random value must be the whole value: {{random:password}}")
        if key is None or not _SECRET_FIELD_RE.match(key):
            raise Refused("a random password may only fill a password field (admin_pass, password ...)")
        value = random_password()
        if drawn is not None:
            drawn.append(value)
        return value
    if isinstance(obj, str) and "{{secret" in obj:
        m = _REF_RE.match(obj)
        if not m:
            raise Refused("a secret reference must be the whole value: {{secret:NAME}}")
        if m.group(1) in TENANT_KEY_NAMES:
            raise Refused("%s is filled only into a script the key service renders (the user_data_script of a "
                          "server create)" % m.group(1))
        if key is None or not _SECRET_FIELD_RE.match(key):
            raise Refused("a secret may only fill a password field (admin_pass, password, user_password ...)")
        if m.group(1) not in secrets:
            raise Refused("the tenant has no secret of that name")
        return secrets[m.group(1)]
    return obj


def _holds_key(obj, name: str) -> int:
    """How often `name` is a key anywhere in a parsed body."""
    if isinstance(obj, dict):
        return sum((k == name) + _holds_key(v, name) for k, v in obj.items())
    if isinstance(obj, list):
        return sum(_holds_key(v, name) for v in obj)
    return 0


def _user_data_refs(obj) -> bool:
    """True when a user data field anywhere in a parsed body (`user_data`, `OS-EXT-SRV-ATTR:user_data`) names a
    reserved secret, as text or as the base64 of a text."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if _USER_DATA_KEY_RE.sub("", str(k).rsplit(":", 1)[-1].lower()) == "userdata" and isinstance(v, str):
                try:
                    plain = base64.b64decode(v, validate=True).decode("utf-8", "replace")
                except ValueError:
                    plain = ""
                if "{{secret:obs-" in v or "{{secret:obs-" in plain:
                    return True
            elif _user_data_refs(v):
                return True
        return False
    if isinstance(obj, list):
        return any(_user_data_refs(v) for v in obj)
    return False


def script_text(spec, project: str | None = None, region: str | None = None) -> str:
    """The plain text of the script a `user_data_script` names ({"name": NAME, "params": {...}}), the two key
    references unfilled. The name is one of USER_DATA_SCRIPTS and every parameter is checked by its pattern
    (diskreader.from_params, sqlbackup.from_params); with `project` the bucket is one of the project (<code>-...),
    with `region` the region is the one of the call. The SQL backup test (dev ask 2026-11-28-tcp-j5sy-1) puts only
    into the shared bucket sqlbackup.BUCKET, under the prefix of the project code."""
    from awb.tcp import diskreader, sqlbackup

    if not isinstance(spec, dict) or set(spec) != {"name", "params"}:
        raise Refused('user_data_script is {"name": NAME, "params": {...}}')
    if spec["name"] not in USER_DATA_SCRIPTS:
        raise Refused("user_data_script names a script of the key service: %s" % ", ".join(USER_DATA_SCRIPTS))
    params = spec["params"]
    module = sqlbackup if spec["name"] == "sqlbackup" else diskreader
    try:
        text = module.from_params(params)
    except (diskreader.ReaderError, sqlbackup.BackupError) as exc:
        raise Refused("user_data_script %s: %s" % (spec["name"], exc)) from None
    if spec["name"] == "sqlbackup":
        if params["bucket"] != sqlbackup.BUCKET or project is None or not params["key"].startswith(project + "/"):
            raise Refused(SQL_BUCKET_LINE % (sqlbackup.BUCKET, project or "<code>"))
    elif project is not None and not params["bucket"].startswith(project + "-"):
        raise Refused("user_data_script %s puts only into a bucket named after the project (%s-...)"
                      % (spec["name"], project))
    if region is not None and params["region"] != region:
        raise Refused("user_data_script %s puts only into the region of the call" % spec["name"])
    return text


def public_image(pair: dict, region: str | None, image, endpoint: str | None = None) -> bool:
    """True when the platform lists `image` as a public image (__imagetype gold), asked with the key of the call. No
    answer, no region and any other image is no: a private or shared image is one somebody built."""
    from awb.tcp import cloud

    if not (isinstance(image, str) and _SERVER_ID_RE.match(image) and isinstance(region, str) and region):
        return False
    client = cloud.Client(obs.Keys(pair["ak"], pair["sk"]), region, endpoint=endpoint, timeout=30.0)
    try:
        r = client.request("GET", "ims", "/v2/cloudimages", query={"id": image, "__imagetype": "gold"})
    except cloud.CloudError:
        return False
    rows = r.data.get("images") if r.ok and isinstance(r.data, dict) else None
    return isinstance(rows, list) and any(isinstance(row, dict) and row.get("id") == image
                                          and row.get("__imagetype") == "gold" for row in rows)


def refusal_line(text: str) -> str:
    """A refusal of a lab call as the session sees it: `refused: ` first and one line of at most 300 characters, the
    form awb/labclient.py relays (tcp-bytg 2026-11-30-4: a keyed create came back as "the key service refused the
    request" because its line lacked the prefix)."""
    line = " ".join(text.split())
    if not line.startswith("refused: "):
        line = "refused: " + line
    return line if len(line) <= 300 else line[:297].rsplit(" ", 1)[0] + " ..."


BARE_REASONS = _refusal_lines.BARE_REASONS
"""The one-word answers of the call socket (rate, refused, busy, failed, unknown operation) and the line a session
reads in their place. The answer keeps the word alone, because clients and tests compare it; the lab client and
`awb cloud call` print the line (awb/labclient.py holds the table, it is core code)."""
LAB_OPS = ("lab_call", "lab_run", "lab_obs", "lab_winpass")
_HTTP_ERROR_RE = re.compile(r"HTTP [1-5][0-9]{2}(?=[;:,) ]|\Z)")


def reason(answer, op=None):
    """`answer` with the reason a session reads (class A of the sweep of 2026-12-02: no refusal without a reason).
    A refusal of a lab op gets its relay form (refusal_line: `refused: `, one line, at most 300 characters) unless
    it is an HTTP status the lab client relays as status and code alone; an answer with no error text gets a line
    that says so. A one-word error (BARE_REASONS) stays as it is: the clients print its line. The field `error`
    is never changed."""
    if not isinstance(answer, dict) or answer.get("ok") is not False or isinstance(answer.get("refusal"), str):
        return answer
    error = answer.get("error")
    if not isinstance(error, str) or not error.strip():
        return dict(answer, refusal="refused: the key service gave no reason for this refusal: tell development "
                                    "(awb dev ask) and name the call")
    if error in BARE_REASONS:
        return answer
    if op in LAB_OPS and not _HTTP_ERROR_RE.match(error):
        line = refusal_line(error)
        if line != error:
            return dict(answer, refusal=line)
    return answer


def keyed_server_check(server: dict, field: str = USER_DATA_SCRIPT) -> None:
    """G2: the server of a create with a user_data_script carries only the fields of KEYED_SERVER_FIELDS, so no key
    pair, no injected file, no metadata, no public IP and no data volume; its password is the drawn one nobody
    knows ({{random:password}}), it is one server and its system volume is a plain one."""
    fields = (KEYED_SERVER_FIELDS - {USER_DATA_SCRIPT}) | {field}
    odd = sorted(str(k) for k in server if k not in fields)
    if odd:
        raise Refused("a server with a key in its user data gets the key of the tenant, so it takes no %s: only %s"
                      % (", ".join(odd)[:120], ", ".join(sorted(fields - {field}))))
    if "adminPass" in server and server["adminPass"] != RANDOM_PASSWORD:
        raise Refused("a server with a user_data_script takes only the drawn password nobody knows: "
                      "adminPass %s" % RANDOM_PASSWORD)
    count = server.get("count", 1)
    if isinstance(count, bool) or count != 1:
        raise Refused("a server with a user_data_script is one server: count 1")
    if not isinstance(server.get("name", ""), str):
        raise Refused("the name of a server is a text")
    for field, allowed in KEYED_SERVER_PARTS.items():
        value = server.get(field)
        rows = [value] if field == "root_volume" else value
        if value is None:
            continue
        if not isinstance(rows, list) or not all(isinstance(row, dict) and set(row) <= allowed for row in rows):
            raise Refused("a server with a user_data_script takes in %s only %s" % (field, ", ".join(sorted(allowed))))


def keyed_script(body) -> str | None:
    """The name of the script a server create names in `user_data_script`, None without one."""
    server = body.get("server") if isinstance(body, dict) else None
    spec = server.get(USER_DATA_SCRIPT) if isinstance(server, dict) else None
    name = spec.get("name") if isinstance(spec, dict) else None
    return name if isinstance(name, str) else None


def keyed_name_check(body) -> None:
    """C-07: a server create whose user data carries the tenant key needs a name before it is sent. A server with no
    name and no id in a lost answer could never be found gone, so it held back every lease of the tenant."""
    server = body.get("server") if isinstance(body, dict) else None
    name = server.get("name") if isinstance(server, dict) else None
    if not isinstance(name, str) or not name.strip():
        raise Refused("a server with a user_data_script needs a name: the key service follows it by that name")


def with_user_data(body, method: str, service: str, path: str, pair: dict | None, *, project: str | None = None,
                   region: str | None = None, endpoint: str | None = None, fill_pairs: dict | None = None,
                   alias: str | None = None, fill_role: str | None = None, text_secrets: dict | None = None):
    """(body, filled): a server create body whose `server.user_data_script` names a script of the service and its
    parameters gets that script, rendered here (script_text) with `{{secret:obs-ak}}` and `{{secret:obs-sk}}` filled
    with the two keys of the call, base64-encoded as `server.user_data`; `filled` is true then. A
    `server.user_data_text` is the caller's own text: it takes no reference and goes out as base64 user_data,
    unfilled. Either field is allowed once, in the server of a POST on ECS cloudservers (v1 and v1.1) only and without
    user_data; a user data field that names a reserved secret is refused. The body is left alone when it holds neither
    field. G2 of the review of 2026-11-28: the server of a script is the service's too (keyed_server_check) and its
    image is a public one of the platform, asked with the key of the call (public_image, `endpoint` for the tests).
    With `fill_role` (the helper role of a customer tenant, the owner's word of 2026-11-30) the two names are filled
    from that pair of `fill_pairs` and never from the key of the call; without that pair the create is refused with
    KEYED_CUSTOMER_LINE."""
    if _user_data_refs(body):
        raise Refused("user data takes no {{secret:obs-ak}} or {{secret:obs-sk}}: the key service fills them only "
                      "into a script it renders (user_data_script)")
    texts, scripts = _holds_key(body, USER_DATA_TEXT), _holds_key(body, USER_DATA_SCRIPT)
    if not texts and not scripts:
        return body, False
    field = USER_DATA_SCRIPT if scripts else USER_DATA_TEXT
    server = body.get("server") if isinstance(body, dict) else None
    if not (method == "POST" and service == "ecs" and isinstance(path, str) and _SERVER_CREATE_RE.match(path)
            and isinstance(server, dict) and texts + scripts == 1 and field in server and "user_data" not in server):
        raise Refused("user_data_text or user_data_script belongs once in the server of a server create (POST ecs "
                      "cloudservers) only and comes without user_data")
    if field == USER_DATA_TEXT:
        text = server[USER_DATA_TEXT]
        if not isinstance(text, str):
            raise Refused("user_data_text is a text")
        rest = _TENANT_KEY_REF_RE.sub("", text)
        named = _TEXT_SECRET_RE.findall(rest) if fill_role is not None else []
        if any(n not in (text_secrets or {}) for n in named):
            # the owner's word of 2026-11-30 (tcp-bytg ask 6): a secret of the customer tenant by its name only
            raise Refused("refused: user_data_text takes no reference to a secret the tenant does not hold: the "
                          "owner puts it into pass as awb/tenant/%s/secret/NAME and runs awb keys unlock"
                          % (alias or "ALIAS"))
        rest = _TEXT_SECRET_RE.sub("", rest) if named else rest
        keyed_text = rest != text
        if "{{secret" in rest or "{{random" in text or (keyed_text and fill_role is None):
            # a test tenant keeps the rule of findings F1 and F2: the key goes only into a script of the service
            raise Refused("user_data_text takes no reference: {{secret:obs-ak}} and {{secret:obs-sk}} are filled "
                          "only into a script the key service renders (user_data_script), or on a customer tenant "
                          "in write mode with a helper key into user_data_text (the helper key alone)")
        if not keyed_text:
            filled = text
    else:
        text = script_text(server[USER_DATA_SCRIPT], project, region)
    keyed = field == USER_DATA_SCRIPT or keyed_text
    if keyed:
        # G2 for a script and, the owner's word of 2026-11-30, for a text a customer tenant fills with its helper key
        keyed_server_check(server, field)
        fill = pair
        if fill_role is not None:
            fill = (fill_pairs or {}).get(fill_role)
            if not (isinstance(fill, dict) and fill.get("ak") and fill.get("sk")):
                raise Refused(KEYED_CUSTOMER_LINE % (alias or "the tenant", alias or "ALIAS"))
        if not pair:
            raise Refused("the key of the call is not there to fill the user data")
        if "imageRef" in server and not public_image(pair, region, server["imageRef"], endpoint):
            raise Refused(KEYED_IMAGE_LINE)
        if fill_role is None and server[USER_DATA_SCRIPT].get("name") == "sqlbackup":
            # the owner's word of 2026-11-28: the SQL Server test gets the key of awb-sqlserver, never the lab key
            fill = (fill_pairs or {}).get("sqlserver")
            if not (isinstance(fill, dict) and fill.get("ak") and fill.get("sk")):
                raise Refused(SQLSERVER_MISSING_LINE % (alias or "the tenant", alias or "ALIAS"))
        given = {"obs-ak": fill["ak"], "obs-sk": fill["sk"]}
        if not all(isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9+/=_-]{8,128}", v) for v in given.values()):
            # S7: the value goes into a quoted literal of the script; a quote, a backslash or a line break would
            # break it and print the line with the key
            raise Refused("the key of the call is not of the plain form a script takes")
        filled = _TENANT_KEY_REF_RE.sub(lambda m: given[m.group(1)], text)
        if field == USER_DATA_TEXT and fill_role is not None:
            values = {n: (text_secrets or {}).get(n) for n in set(_TEXT_SECRET_RE.findall(filled))}
            if not all(isinstance(v, str) and v and not set(v) & set("\r\n\0") for v in values.values()):
                # a line break would split the line of the script that takes it
                raise Refused("a secret of the tenant goes into user_data_text only as one line of text")
            filled = _TEXT_SECRET_RE.sub(lambda m: values[m.group(1)], filled)
    out = {k: v for k, v in server.items() if k != field}
    out["user_data"] = base64.b64encode(filled.encode("utf-8")).decode("ascii")
    return dict(body, server=out), keyed


def _job_servers(data) -> list[str]:
    """The server ids a create job of ECS names (entities.server_id and entities.sub_jobs[].entities.server_id)."""
    found: list[str] = []
    entities = data.get("entities") if isinstance(data, dict) else None
    if isinstance(entities, dict):
        subs = entities.get("sub_jobs")
        for part in [entities] + [j.get("entities") for j in (subs if isinstance(subs, list) else ())
                                  if isinstance(j, dict)]:
            sid = part.get("server_id") if isinstance(part, dict) else None
            if isinstance(sid, str) and _SERVER_ID_RE.match(sid) and sid not in found:
                found.append(sid)
    return found


USER_DATA_NOTE = "[boot script withheld, %d characters]"
"""What a lab run answer shows in place of the user data of a server (the note of awb/labclient.py, which tests/
test_keys_userdata_secret.py holds equal)."""


def user_data_note(value) -> str:
    """The note for a user data value, as long as the value itself when it is long enough, so that the run log of the
    client, which notes the length of a boot script, shows this same note and not a note of the note."""
    n = len(value if isinstance(value, str) else json.dumps(value))
    note = USER_DATA_NOTE % n
    return note.ljust(n) if len(note) <= n else "*" * n


def without_user_data(obj, note=None):
    """The parsed answer with every user data field (`user_data`, `OS-EXT-SRV-ATTR:user_data`) left out or with
    its value replaced by `note(value)` when `note` is given (an empty value stays). S3 of REVIEW-SQLBACKUP-F5: a
    text value that holds JSON (an echoed request) is parsed and stripped too."""
    if isinstance(obj, str):
        inner = obj.strip()
        if inner[:1] in ("{", "[") and len(inner) <= MAX_ANSWER and "user" in inner.lower():
            try:
                parsed = json.loads(inner)
            except ValueError:
                return text_without_user_data(obj, note)
            stripped = without_user_data(parsed, note)
            return obj if stripped == parsed else json.dumps(stripped, ensure_ascii=False)
        return obj
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if _USER_DATA_KEY_RE.sub("", str(k).rsplit(":", 1)[-1].lower()) == "userdata":
                if note is not None:
                    out[k] = note(v) if v not in (None, "") else v
            else:
                out[k] = without_user_data(v, note)
        return out
    if isinstance(obj, list):
        return [without_user_data(v, note) for v in obj]
    return obj


def text_without_user_data(text, note=None):
    """The text of an answer without its user data (or with the note): a JSON text is parsed and written again, a
    cut one has the fields taken out by pattern."""
    if not isinstance(text, str) or not _USER_DATA_PAIR_RE.search(text):
        return text
    try:
        return json.dumps(without_user_data(json.loads(text), note), ensure_ascii=False)
    except ValueError:
        def one(m):
            value = m.group(2)
            if note is None:
                return ""
            if not value.startswith('"') or value == '""':
                return m.group(0)
            return m.group(1) + json.dumps(note(value[1:-1] if value.endswith('"') and len(value) > 1 else value[1:]))
        return _USER_DATA_PAIR_RE.sub(one, text)


KEYED_FILE = "lab-keyed.json"
LEASES_KEY = "leases given"
"""The key of the vault file under which the ends of the leases stand: no alias has a blank in it."""
LEASE_KEYED_LINE = ("refused: a lease of %s is out until %s: no server with the key of the tenant in its user data "
                    "before that (the lease holder could read the disk of such a server)")
"""C-07: the vault file of the servers that may hold the tenant key in their user data (Service.keyed)."""


class Service:
    """The key service. `start()` binds both sockets, `stop()` ends them and forgets every secret."""

    def __init__(self, admin_path: Path, call_path: Path, *, endpoint: str | None = None,
                 paths_fn=config.paths, log_dir: Path | None = None, obs_endpoints: dict | None = None,
                 console_user: str = CONSOLE_USER):
        self.admin_path = Path(admin_path)
        self.call_path = Path(call_path)
        self.endpoint = endpoint
        self.obs_endpoints = dict(obs_endpoints or {})
        self.console_user = console_user
        self.settings: dict = {}
        self.paths_fn = paths_fn
        self.log_dir = log_dir
        self.tenants: dict = {}
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self._servers: list[tuple[socket.socket, Path, tuple[int, int]]] = []
        self._threads: list[threading.Thread] = []
        self._open = 0
        self._open_by = {True: 0, False: 0}   # open connections per socket (True: admin), each up to MAX_CONNECTIONS
        self._rate: dict[tuple, deque] = {}
        self.handing_over = threading.Event()
        self.handed_over = threading.Event()
        self._paused = threading.Event()
        self._idle = {True: threading.Event(), False: threading.Event()}
        self._reload_lock = threading.Lock()
        self.accepts = {"admin": 0, "call": 0}
        from awb.tcp import doc

        self.doc_limiter = doc.Limiter(self._doc_ledger_dir)
        self.doc_getter = doc.https_get
        self.doc_hosts = None   # None: rules/allow-domains.txt at each fetch
        self.tokens = readonly.Tokens()   # the login tokens of read-only tenants, in memory only, never handed over
        from awb.tcp import graph

        self.graph_tokens = graph.Tokens()   # the app tokens of the Entra test directories, memory only
        self.graph_http = graph.https        # the tests put a stand-in here
        from awb.tcp import oneclick

        self.oneclick_tokens = oneclick.Tokens()   # the access tokens of the oneclick API clients, memory only
        self.oneclick_http = graph.https           # the tests put a stand-in here
        self.domains: dict[tuple[str, str], str] = {}   # (alias, ak) -> the account of a test tenant's key, read once
        from awb.tcp import labadmin

        self.lab = labadmin.State()       # LR: the admin tokens and the held values of the lab runs, memory only
        from awb.tcp import labobs

        self.obs_jobs = labobs.Jobs()     # LO: the transfers running in this process; their records are on disk
        self.keyed: dict[str, list[dict]] = {}   # F2: the servers with the tenant key in their user data
        self.leases: dict[str, float] = {}       # the end (epoch seconds) of the last lease given per tenant
        self._keyed_read = False                 # C-07: the list is also in the vault file KEYED_FILE, read once
        from awb import handles

        # the bucket handles of awb/handles.py: read from the vault through its daemon, kept in memory only
        self.handles = handles.Cache(lambda: handles.load(self.paths_fn()))

    # sockets
    def start(self, inherited: dict | None = None, accept: bool = True) -> None:
        """Bind both sockets and serve. `inherited` ({True: admin, False: call} listening sockets of the service
        before) skips the bind; `accept=False` waits for accept_now() (the go of a hand-over)."""
        from awb import handover

        if self._servers:
            return
        with self.lock:
            self._keyed_load()          # S1: the guard of keyed servers holds after a restart too
        for path, mode, folder, admin in ((self.admin_path, 0o600, 0o700, True), (self.call_path, 0o660, None, False)):
            if inherited is None:
                srv, ident = handover._bind(path, mode, folder)
            else:
                srv = inherited[admin]
                ident = handover._adopt(srv, path)
            self._servers.append((srv, path, ident))
            self._threads.append(threading.Thread(target=self._accept, args=(srv, admin), daemon=True,
                                                  name="awb-keys"))
        if accept:
            self.accept_now()

    def accept_now(self) -> None:
        for t in self._threads:
            if t.ident is None:
                t.start()

    def _close_servers(self, unlink: bool) -> None:
        """Close the listening sockets; remove a socket file only while it is still the one this service bound or
        took over (its identity), never after a hand-over."""
        unlink = unlink and not self.handed_over.is_set()
        for srv, path, ident in self._servers:
            srv.close()
            if not unlink:
                continue
            try:
                st = os.lstat(path)
                if (st.st_dev, st.st_ino) == ident:
                    path.unlink()
            except OSError:
                pass

    def stop(self) -> None:
        if self.handed_over.is_set():
            self.leave()
            return
        self.stopping.set()
        self._close_servers(unlink=True)
        for t in self._threads:
            if t.ident is not None:
                t.join(timeout=2)
        self.obs_jobs.stop_all("the key service stopped: put or get the same file again to resume")
        with self.lock:
            self.tenants = {}
        self.tokens.clear()
        self.graph_tokens.clear()
        self.oneclick_tokens.clear()
        self.lab.clear()

    def leave(self) -> None:
        """The hand-over exit: the successor serves on the same socket files, so they stay; the calls in flight
        finish (bounded by LEAVE_WAIT); the keys are forgotten."""
        self.handed_over.set()
        self.stopping.set()
        self._close_servers(unlink=False)
        for t in self._threads:
            if t.ident is not None:
                t.join(timeout=2)
        # LO: a transfer holds the session's descriptor, which the successor does not get: it stops at once, saved
        # as interrupted; the session resumes it with the same put or get
        self.obs_jobs.stop_all("the key service was reloaded: put or get the same file again to resume")
        end = time.monotonic() + LEAVE_WAIT
        while time.monotonic() < end:
            with self.lock:
                if self._open <= 0:
                    break
            time.sleep(0.05)
        with self.lock:
            self.tenants = {}
            self.settings = {}
        self.tokens.clear()
        self.graph_tokens.clear()
        self.oneclick_tokens.clear()
        self.lab.clear()

    def serve_forever(self) -> None:
        import signal

        if threading.current_thread() is threading.main_thread():
            # the finally reads handed_over: after a hand-over a signal leaves the successor's files alone
            signal.signal(signal.SIGTERM, lambda *_: self.stopping.set())
        self.start()
        try:
            while not self.stopping.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            if self.handed_over.is_set():
                self.leave()
            else:
                self.stop()

    def _pause(self, wait: float = 2.0) -> bool:
        for e in self._idle.values():
            e.clear()
        self._paused.set()
        end = time.monotonic() + wait
        return all(e.wait(max(0.0, end - time.monotonic())) for e in self._idle.values())

    def _resume(self) -> None:
        self._paused.clear()

    def _accept(self, srv: socket.socket, admin: bool) -> None:
        from awb import handover

        key = "admin" if admin else "call"
        while not self.stopping.is_set():
            if self._paused.is_set():
                self._idle[admin].set()
                time.sleep(0.02)
                continue
            self.accepts[key] += 1
            try:
                conn, _ = srv.accept()
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                if self.stopping.is_set():
                    return
                time.sleep(0.05)
                continue
            with self.lock:
                if self._open_by[admin] >= MAX_CONNECTIONS:
                    self._busy(conn)
                    continue
                self._open += 1
                self._open_by[admin] += 1
            try:
                uid = handover._peer_uid(conn)
            except OSError:
                self._done(conn, admin)
                continue
            threading.Thread(target=self._serve, args=(conn, admin, uid), daemon=True).start()

    @staticmethod
    def _busy(conn: socket.socket) -> None:
        """Every connection of this socket is in use: the peer gets one line that says so and a clean end
        (handover.end_later), where a plain close broke its send and left it with `no answer (BrokenPipeError)`.
        Nothing of its request is read, so the client may send the same call again."""
        from awb import handover

        try:
            conn.settimeout(0.2)
            conn.sendall(json.dumps({"ok": False, "busy": True, "error": BUSY}).encode("utf-8") + b"\n")
        except OSError:
            pass
        handover.end_later(conn)

    def _done(self, conn: socket.socket, admin: bool | None = None) -> None:
        try:
            conn.close()
        finally:
            with self.lock:
                self._open -= 1
                if admin is not None:
                    self._open_by[admin] -= 1

    def _handles_customer(self, req: dict, caller) -> str | None:
        """The customer of the project of a call: the project of the folder token for a session, the project the
        request names for the owner. None for a call without a live project or without a customer."""
        code = req.get("project") if caller is _NOT_ASKED else caller
        row = self._project_row(code)
        customer = getattr(row, "customer", None)
        return customer if isinstance(customer, str) and re.fullmatch(codes.CUST, customer) else None

    def _handles_fill(self, req: dict, caller) -> dict:
        """A bucket token (<bucket:CUST-XXXX:NAME>, awb/handles.py) in a call, a lab call, a lab run or a lab obs
        request becomes the real bucket name, for the project of that customer only; HandleError else."""
        from awb import handles

        if req.get("op") not in HANDLE_OPS or handles.TOKEN_START not in json.dumps(req):
            return req
        table = self.handles.get()
        customer = self._handles_customer(req, caller)
        return {k: (v if k == "token" else table.fill(v, customer)) for k, v in req.items()}

    def _handles_mask(self, answer):
        """Every registered bucket name in an answer written as its token (awb/handles.py)."""
        table = self.handles.get()
        if not table or not isinstance(answer, dict):
            return answer
        return table.mask_obj(answer)

    def _serve(self, conn: socket.socket, admin: bool, uid: int) -> None:
        fds: list[int] = []
        try:
            # the whole request line within READ_TIMEOUT: a peer that sends a byte now and then holds no slot
            end = time.monotonic() + READ_TIMEOUT
            buf = bytearray()
            while b"\n" not in buf:
                left = end - time.monotonic()
                if left <= 0:
                    return
                conn.settimeout(left)
                chunk, got, _flags, _addr = socket.recv_fds(conn, 1 << 16, MAX_FDS)
                for fd in got:
                    # at most MAX_FDS descriptors per request: one sent with each piece of the line is closed
                    if len(fds) < MAX_FDS:
                        fds.append(fd)
                    else:
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                if not chunk:
                    return
                buf += chunk
                if len(buf) > MAX_REQUEST:
                    self._send(conn, {"ok": False, "error": "the request is too large"})
                    return
            try:
                req = json.loads(bytes(buf[:buf.index(b"\n")]))
                if not isinstance(req, dict):
                    raise ValueError
            except ValueError:
                self._send(conn, {"ok": False, "error": "a request is one JSON object on one line"})
                return
            upload = None
            stream = None
            try:
                self._name_tenant(req)
                if not admin and req.get("op") == "obs" and str(req.get("method") or "").upper() == "PUT":
                    # F8: the call is authorised before a byte of the upload is stored
                    refusal = self._put_refusal(req, uid, self._caller_project(req, uid))
                    if refusal:
                        self._send(conn, {"ok": False, "error": refusal})
                        return
                    upload = self._receive(conn, buf[buf.index(b"\n") + 1:], req)
                elif not admin and req.get("op") == "web_put_in":
                    # the console's upload into a project's in/: the materials service runs as the owner, like
                    # this service; any other peer is refused before a byte of the upload is stored
                    if uid != os.getuid() or not self.tenants:
                        self._send(conn, {"ok": False, "kind": "refused" if self.tenants else "locked",
                                          "error": "refused"})
                        return
                    upload = self._receive(conn, buf[buf.index(b"\n") + 1:], req)
                if admin and req.get("op") == "bucket_put":
                    # the owner's CLI: authorised before a byte of the upload is stored, like any other put
                    refusal = self._bucket_refusal(req, uid, put=True)
                    if refusal:
                        self._send(conn, {"ok": False, "kind": "refused" if self.tenants else "locked",
                                          "error": refusal})
                        return
                    upload = self._receive(conn, buf[buf.index(b"\n") + 1:], req)
                if admin:
                    answer = self._admin(req, uid, upload)
                    if isinstance(answer, tuple):
                        answer, stream = answer
                else:
                    answer = self._call_socket(req, uid, upload, caller=self._caller_project(req, uid),
                                               fds=fds if req.get("op") == "lab_obs" else ())
                    if isinstance(answer, tuple):
                        answer, stream = answer
                conn.settimeout(CALL_TIMEOUT)
                if stream is not None:
                    answer = dict(answer, length=stream.stat().st_size)
                self._send(conn, answer)
                if stream is not None:
                    with open(stream, "rb") as fh:
                        while True:
                            chunk = fh.read(1 << 16)
                            if not chunk:
                                break
                            conn.sendall(chunk)
            except KeysError as err:
                self._send(conn, reason({"ok": False, "error": str(err)}, req.get("op")))
            except (OSError, socket.timeout):
                raise
            except Exception as err:
                # a request of a shape no check foresaw: one refusal with the kind of the fault, never a value
                # of the request, and never a silent close
                self._send(conn, {"ok": False, "error": "refused: the request could not be served (%s): send it "
                                  "again, then tell development (awb dev ask) with the call" % type(err).__name__})
            finally:
                for f in (upload, stream):
                    if f is not None:
                        try:
                            f.unlink()
                        except OSError:
                            pass
        except (OSError, socket.timeout):
            pass
        finally:
            for fd in fds:
                try:
                    os.close(fd)
                except OSError:
                    pass
            self._done(conn, admin)

    def _xchg(self):
        from awb.tcp import keys_exchange

        return keys_exchange.Context(self.settings, self._lab_keys, self._obs_client, self.paths_fn, self._project_row,
                            self._notify)

    def _put_refusal(self, req: dict, uid: int, caller=_NOT_ASKED) -> str | None:
        """Why a put is refused before its bytes are read (F8), or None; a refusal is logged like any exchange
        call."""
        from awb.tcp import keys_exchange

        if not self.tenants:
            return "the key service is locked: the owner runs awb keys unlock"
        if caller is None and self._session_read(uid):
            caller = self._folder_caller(req)   # G5: refused before a byte of the upload is stored
            if caller is None:
                return str(self._unbound(req.get("project"), None, TOKEN_LINE))
        try:
            keys_exchange.caller_fence(req, caller if isinstance(caller, str) else None)
            keys_exchange.authorise_put(self._xchg(), req)
        except keys_exchange.XchgError as err:
            project = req.get("project")
            self._log(uid, self.settings.get("bucket_tenant") or "-", "lab", "PUT", "obs",
                      self.settings.get("region") or "eu-de", "refused",
                      project if isinstance(project, str) and codes.is_project_code(project) else "-")
            return str(err)
        return None

    def _receive(self, conn: socket.socket, head: bytes, req: dict) -> Path:
        """The bytes of a put, streamed into a private file of the owner, at most the limit of keys.conf."""
        length = req.get("length")
        limit = self._xchg().max_bytes()
        if not isinstance(length, int) or length < 0:
            raise KeysError("a put names its length")
        if length > limit:
            raise KeysError("the file is larger than the limit of keys.conf (max_mb)")
        from awb.tcp import keys_exchange

        fd, name = tempfile.mkstemp(prefix="awb-put-", dir=keys_exchange._tmp_dir(self._xchg()))
        got = 0
        with os.fdopen(fd, "wb") as out:
            data = bytes(head[:length])
            out.write(data)
            got = len(data)
            conn.settimeout(CALL_TIMEOUT)
            while got < length:
                chunk = conn.recv(min(1 << 16, length - got))
                if not chunk:
                    raise KeysError("the put ended before its length")
                out.write(chunk)
                got += len(chunk)
        return Path(name)

    def _lab_keys(self, alias):
        if self._readonly(alias) is not None:
            return None         # RT: a read-only tenant never writes, not even the exchange
        with self.lock:
            pair = (self.tenants.get(alias) or {}).get("roles", {}).get("lab")
        return obs.Keys(pair["ak"], pair["sk"]) if pair else None

    def _obs_client(self, bucket: str, keys_):
        return obs.Client(bucket, keys_, self.settings.get("region") or "eu-de",
                          endpoint=self.obs_endpoints.get(bucket), timeout=CALL_TIMEOUT)

    def _console_uid(self) -> int | None:
        import pwd

        try:
            return pwd.getpwnam(self.console_user).pw_uid
        except KeyError:
            return None

    def _project_row(self, code):
        from awb import projects

        if not isinstance(code, str) or not _PROJECT_RE.fullmatch(code):
            return None
        try:
            return next((r for r in projects.load(self.paths_fn()) if r.code == code and r.state in projects.LIVE_STATES),
                        None)
        except Exception:
            return None

    def _notify(self, subject: str, message: str) -> bool:
        """A mail to the owner through the SMN topic of keys.conf; quietly nothing when none is set. True when
        the topic took it."""
        from awb.tcp import cloud

        topic = self.settings.get("notify_topic")
        alias = self.settings.get("bucket_tenant")
        keys_ = self._lab_keys(alias) if alias else None
        if not topic or keys_ is None:
            return False
        try:
            client = cloud.Client(keys_, self.settings.get("region") or "eu-de", endpoint=self.endpoint,
                                  label=alias, timeout=30.0)
            r = client.request("POST", "smn", "/v2/{project_id}/notifications/topics/%s/publish" % topic,
                               body={"subject": subject[:100], "message": message})
        except Exception:
            return False
        return bool(r.ok)            # a refused publish (403) is no mail sent (2026-12-07)

    def _notify_why(self) -> str:
        """A fixed word for a notify that sent nothing (awb/channels.py records it)."""
        if not self.settings.get("notify_topic"):
            return "no notify topic"
        alias = self.settings.get("bucket_tenant")
        if not alias:
            return "no bucket tenant"
        if self._lab_keys(alias) is None:
            return "no lab key of the bucket tenant"
        return "the topic refused or did not answer"

    def _notify_check(self) -> dict:
        """The delivery check of the owner's mail (awb/channels.py): the subscriptions of notify_topic counted by
        status and the CTS alert of a new access key on the bucket tenant, read with its lab key. Counts and fixed
        words only, never an endpoint or the topic."""
        from awb import channels
        from awb.tcp import cloud, tenants

        topic = self.settings.get("notify_topic")
        alias = self.settings.get("bucket_tenant")
        if not topic:
            return {"error": "no notify topic"}
        keys_ = self._lab_keys(alias) if alias else None
        if keys_ is None:
            return {"error": "no lab key of the bucket tenant"}
        out: dict = {}
        try:
            client = cloud.Client(keys_, self.settings.get("region") or "eu-de", endpoint=self.endpoint,
                                  label=alias, timeout=30.0)
            r = client.request("GET", "smn", "/v2/{project_id}/notifications/topics/%s/subscriptions" % topic)
            if not r.ok:
                return {"error": "the topic answered %d" % r.status}
            out.update(channels.subscription_counts(r.data))
            r = client.request("GET", "cts", "/v3/{project_id}/notifications/smn",
                               query={"notification_name": tenants.ALERT_NAME})
            out["cts"] = channels.cts_word(r.data, tenants.ALERT_NAME) if r.ok else "unknown"
        except Exception:
            out = {"error": "no answer from the cloud"}
        return out

    @staticmethod
    def _send(conn: socket.socket, answer: dict) -> None:
        conn.sendall(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")

    # the admin socket
    def _admin(self, req: dict, uid: int, upload: Path | None = None):
        if uid != os.getuid():
            return {"ok": False, "error": "refused"}
        from awb import handover

        op = req.get("op")
        if op in ("bucket_list", "bucket_get", "bucket_put", "bucket_drop_in", "bucket_archive", "lab_list"):
            return self._bucket(op, req, uid, upload)
        if op == "lab_input_put":
            return self._input_copy(req, uid)
        if op == "ping":
            return {"ok": True, "ops": list(ADMIN_OPS), "release": handover.release_path()}
        if op == "status":
            return {"ok": True, "tenants": self._summary(), "ops": list(ADMIN_OPS), "release": handover.release_path(),
                    "pid": os.getpid()}
        if op == "lock":
            with self.lock:
                if self.handing_over.is_set():
                    return {"ok": False, "error": "busy"}
                self.tenants = {}
            self.obs_jobs.stop_all("the key service was locked: after awb keys unlock put or get the same file "
                                   "again to resume")
            self.tokens.clear()
            self.graph_tokens.clear()
            self.oneclick_tokens.clear()
            self.lab.clear()
            return {"ok": True}
        if op in ("load_alias", "test_login"):
            from awb.tcp import labadmin

            alias = req.get("tenant")
            if not isinstance(alias, str) or alias not in labadmin.of_settings(self.settings):
                return {"ok": False, "error": "the alias needs lab_admin in the running service: awb keys unlock"}
            if op == "test_login":
                try:
                    _, login = labadmin._tenant(self, alias)
                    labadmin.fetch_token(login, labadmin._regions(self, alias)[0], "domain", self.endpoint)
                except (labadmin.LabAdminError, Refused) as err:
                    return {"ok": False, "error": str(err)}
                return {"ok": True}
            data = req.get("tenants")
            if not isinstance(data, dict) or set(data) != {alias}:
                return {"ok": False, "error": "load_alias needs exactly one tenant"}
            with self.lock:
                if self.handing_over.is_set():
                    return {"ok": False, "error": "busy"}
                loaded = _without_writes(data, self.settings)
                if not loaded.get(alias, {}).get("admin"):
                    return {"ok": False, "error": "the alias holds no lab admin login"}
                self.tenants = dict(self.tenants, **loaded)
            self.tokens.drop(alias)
            self.tokens.drop(_write_key(alias))
            with self.lab.lock:
                for key in list(self.lab.tokens):
                    if key[0] == alias:
                        self.lab.drop(key)
            return {"ok": True, "tenants": self._summary()}
        if op == "load":
            data = req.get("tenants")
            if not isinstance(data, dict):
                return {"ok": False, "error": "load needs tenants"}
            with self.lock:
                if self.handing_over.is_set():
                    return {"ok": False, "error": "busy"}
                settings = dict(req.get("settings") or {})
                was = set(self._write_aliases())
                self.tenants = _without_writes(data, settings)
                self.settings = settings
                ended = was - set(self._write_aliases())
            self.tokens.clear()
            self.graph_tokens.clear()
            self.oneclick_tokens.clear()
            self.lab.clear()
            for alias in sorted(ended):
                self._write_ended(alias)
            if _old_lab_writes(settings):
                print(LAB_WRITES_OLD_LINE, file=sys.stderr, flush=True)       # the journal of the unit
            return {"ok": True, "tenants": self._summary()}
        if op == "tenant_readonly":
            # TW: the owner switched a customer tenant back to read-only; it takes effect now, no pass is read
            from awb import tenantmode

            alias = req.get("tenant")
            if not isinstance(alias, str) or not _ALIAS_RE.match(alias):
                return {"ok": False, "error": "tenant_readonly names a tenant alias"}
            with self.lock:
                modes = tenantmode.of_settings(self.settings)
                was = modes.pop(alias, None) is not None
                settings = {k: v for k, v in self.settings.items() if k != tenantmode.SETTING}
                if modes:
                    settings[tenantmode.SETTING] = tenantmode.render(modes)
                self.settings = settings
                self.tenants = _without_writes(self.tenants, settings)
            aborted = self._write_ended(alias)
            return {"ok": True, "tenant": alias, "was": "write" if was else "readonly", "aborted": aborted}
        if op == "reload":
            return self._reload()
        if op == "notify":
            from awb import channels

            subject, message = req.get("subject"), req.get("message")
            if not isinstance(subject, str) or not isinstance(message, str) or len(message) > NOTIFY_MAX:
                return {"ok": False, "error": "notify needs a subject and a message of at most %d" % NOTIFY_MAX}
            if channels.kind_of(subject) == "test":
                # the weekly test of the mail channel goes out at most once a week, whoever asks (awb/channels.py)
                why = channels.test_refusal()
                if why:
                    return {"ok": False, "error": why}
            sent = self._notify(subject, message)
            channels.record_send(subject, bool(sent), "" if sent else self._notify_why())
            return {"ok": True, "sent": sent}
        if op == "notify_check":
            from awb import channels

            answer = self._notify_check()
            channels.record_check(answer)
            return {"ok": True, **answer}
        return {"ok": False, "error": "unknown operation"}

    def _bucket_refusal(self, req: dict, uid: int, put: bool = False) -> str | None:
        """Why a call of the owner's CLI to the owner bucket is refused before its upload is read, or None."""
        from awb.tcp import keys_exchange

        if uid != os.getuid():
            return "refused"
        if not self.tenants:
            return "the key service is locked: the owner runs awb keys unlock"
        return keys_exchange.owner_put_refusal(self._xchg(), req) if put else None

    def _bucket(self, op: str, req: dict, uid: int, upload: Path | None):
        """`bucket_list`, `bucket_get`, `bucket_put`: the owner's CLI at the owner bucket, and `lab_list`, its one
        listing of the lab bucket (`awb files inventory --buckets`), logged like an exchange call."""
        from awb.tcp import keys_exchange

        if not self.tenants:
            return {"ok": False, "kind": "locked", "error": "the key service is locked: the owner runs awb keys unlock"}
        try:
            answer, stream = keys_exchange.serve_bucket(self._xchg(), req, upload)
        except Exception as err:
            answer, stream = {"ok": False, "error": "the bucket call failed (%s)" % type(err).__name__}, None
        self._log(uid, self.settings.get("bucket_tenant") or "-", "lab", op.upper(), op,
                  self.settings.get("region") or "eu-de", "ok" if answer.get("ok") else str(answer.get("kind") or "refused"),
                  "-")
        return (answer, stream) if stream is not None else answer

    def _input_copy(self, req: dict, uid: int) -> dict:
        """`lab_input_put`: the sanitised copy of one file of an intake of the owner's processes into input/ of the
        project's folder of the lab bucket (keys_exchange.put_input_copy reads it from the outbox itself)."""
        from awb.tcp import keys_exchange

        if not self.tenants:
            return {"ok": False, "kind": "locked", "error": "the key service is locked: the owner runs awb keys unlock"}
        try:
            answer = keys_exchange.serve_input_copy(self._xchg(), req)
        except Exception as err:
            answer = {"ok": False, "error": "the input copy failed (%s)" % type(err).__name__}
        self._log(uid, self.settings.get("bucket_tenant") or "-", "lab", "PUT", "lab_input_put",
                  self.settings.get("region") or "eu-de", "ok" if answer.get("ok") else str(answer.get("kind") or "refused"),
                  "-")
        return answer

    def _reload(self) -> dict:
        """Hand the service to a new process of the installed code (design 8.4): the same order as the vault
        daemon's, plus the summary and the digest of the child compared before go."""
        from awb import handover

        deadline = time.monotonic() + handover.HANDOVER_DEADLINE
        if not self._reload_lock.acquire(blocking=False):
            return {"ok": False, "error": "busy"}
        try:
            self.handing_over.set()
            with self.lock:
                tenants, settings = self.tenants, self.settings
            summary = self._summary()
            digest = _digest(tenants, settings)
            (admin, admin_path, _), (call, call_path, _) = self._servers
            line = {"tenants": tenants, "settings": settings, "digest": digest, "admin_fd": admin.fileno(),
                    "keyed": dict(self.keyed), "leases": dict(self.leases),
                    "call_fd": call.fileno(), "admin_path": str(admin_path), "call_path": str(call_path)}

            def check(reply: dict) -> str | None:
                if reply.get("tenants") != summary:
                    return "another summary"
                if reply.get("digest") != digest:
                    return "other values"
                return None

            reply, word = handover.hand_over(self, _takeover_command, (admin.fileno(), call.fileno()), line, deadline,
                                          check)
            line = tenants = settings = None
            if reply is None:
                return {"ok": False, "error": "failed", "detail": "the new key service did not come up (%s)" % word}
            self.handed_over.set()
            self.stopping.set()
            return {"ok": True, "pid": reply["pid"], "release": reply["release"], "tenants": summary}
        finally:
            if not self.handed_over.is_set():
                self.handing_over.clear()
            self._reload_lock.release()

    def _summary(self) -> dict:
        with self.lock:
            held = readonly.of_settings(self.settings)
            out = {}
            for a, t in sorted(self.tenants.items()):
                out[a] = {"roles": sorted(t.get("roles", {})), "secrets": sorted(t.get("secrets", {}))}
                if a in held:
                    # RT: the kind and whether a key or a login reads it, never a value
                    out[a].update(kind="readonly", auth=held[a]["auth"])
                elif "login" in t:
                    out[a].update(auth="login")
                if "admin" in t:
                    out[a].update(admin=True)     # LR: an admin login of a lab tenant is held, never its value
                if "entra" in t:
                    out[a].update(entra=True)     # an Entra test directory's client credential is held, never a value
                if "oneclick" in t:
                    # a oneclick instance's credential is held (its form, token or API client), never a value
                    out[a].update(oneclick="client" if "client_secret" in (t["oneclick"] or {}) else "token")
                if t.get("store_times"):
                    files = set(_store_files(a, t).values())
                    out[a]["store_times"] = {entry: stamp for entry, stamp in t["store_times"].items()
                                             if entry in files}
                if a in held and a in self._write_aliases():
                    # TW: the mode and the kind of the write credential held, never a value
                    out[a].update(mode="write", write=self._write_cred_kind(t, held[a]))
            return out

    def _readonly(self, alias) -> dict | None:
        """The entry of a read-only tenant in the settings (awb/tcp/readonly.py), None for any other tenant."""
        with self.lock:
            return readonly.of_settings(self.settings).get(alias) if isinstance(alias, str) else None

    def _write_aliases(self) -> list[str]:
        """The customer tenants in write mode (TW): read-only tenants that the tenant_write line names."""
        from awb import tenantmode

        held = readonly.of_settings(self.settings)
        return sorted(a for a in tenantmode.of_settings(self.settings) if a in held)

    def _write_mode(self, alias) -> bool:
        """True when `alias` is a customer tenant in write mode (TW)."""
        with self.lock:
            return isinstance(alias, str) and alias in self._write_aliases()

    @staticmethod
    def _write_cred_kind(tenant: dict, entry: dict | None = None) -> str | None:
        """key or login for a separate write credential; without one (TW2, B-032) registered key or registered
        login: the read key or login the readonly line names; None when the tenant holds neither."""
        if (tenant.get("roles") or {}).get("write"):
            return "key"
        if tenant.get("write_login"):
            return "login"
        auth = (entry or {}).get("auth")
        if auth == "key" and (tenant.get("roles") or {}).get("read"):
            return "registered key"
        return "registered login" if auth == "login" and tenant.get("login") else None

    def _write_cred(self, alias: str) -> dict:
        """The credential of a customer tenant in write mode: {ak, sk} or {domain, user, password}, the separate write
        one when the tenant holds it, else the registered one (TW2). Refused with one line that names what is
        missing."""
        with self.lock:
            tenant = self.tenants.get(alias) or {}
            entry = readonly.of_settings(self.settings).get(alias)
        kind = self._write_cred_kind(tenant, entry)
        if kind is None:
            raise Refused(readonly.WRITE_CRED_LINE % (alias, alias) + ", and so is its registered %s: the owner "
                          "puts them into pass and runs awb keys unlock" % ((entry or {}).get("auth") or "key"))
        return dict({"key": tenant.get("roles", {}).get("write"), "login": tenant.get("write_login"),
                     "registered key": tenant.get("roles", {}).get("read"),
                     "registered login": tenant.get("login")}[kind])

    def _write_ended(self, alias: str) -> list[str]:
        """The end of the write mode of `alias` (TW): its admin tokens are forgotten and its open lab obs jobs are
        aborted. Returns the ids of the jobs aborted."""
        from awb.tcp import labobs

        with self.lab.lock:
            for key in [k for k in self.lab.tokens if k[0] == alias]:
                self.lab.drop(key)
        self.tokens.drop(_write_key(alias))
        return labobs.end_tenant_jobs(self, alias, labobs.READONLY_LINE % (alias, alias))

    def _bucket_holder(self, alias, bucket) -> str | None:
        """The project the owner granted `bucket` of the tenant `alias` (awb/tcp/bucketgrant.py); None without a
        grant and when the grants cannot be read (fail closed: the bucket-named rule alone)."""
        try:
            return bucketgrant.holder(self.paths_fn(), alias, bucket)
        except Exception:
            return None

    def _readonly_granted(self, alias: str, code: str) -> bool:
        """The owner's grant of the read-only tenant `alias` to the project `code` (RT)."""
        try:
            return readonly.granted(self.paths_fn(), alias, code)
        except Exception:
            return False

    # the call socket
    def _call_socket(self, req: dict, uid: int, upload: Path | None = None, caller=_NOT_ASKED, fds=()):
        """One request of the call socket. A bucket token in it is filled first and every registered bucket name in
        the answer goes back as its token (awb/handles.py)."""
        from awb import handles

        op = req.get("op")
        try:
            req = self._handles_fill(req, caller)
        except handles.HandleError as err:
            return reason({"ok": False, "error": str(err)}, op)
        answer = self._call_socket_op(req, uid, upload, caller, fds)
        if isinstance(answer, tuple):
            return (self._handles_mask(reason(answer[0], op)),) + tuple(answer[1:])
        return self._handles_mask(reason(answer, op))

    def _call_socket_op(self, req: dict, uid: int, upload: Path | None = None, caller=_NOT_ASKED, fds=()):
        if req.get("op") == "kind":
            # the hooks of a session ask before every check (awb/askkind.py): a read of the grants, never rated
            return self._kind(req)
        # F8: a caller project (the folder token) has its own count; a call without one counts for its uid
        bucket, limit = (("project", caller), RATE_LIMIT) if isinstance(caller, str) else (("uid", uid), RATE_LIMIT)
        now = time.monotonic()
        with self.lock:
            q = self._rate.setdefault(bucket, deque())
            while q and now - q[0] > RATE_WINDOW:
                q.popleft()
            if len(q) >= limit:
                return {"ok": False, "error": "rate"}
            q.append(now)
        op = req.get("op")
        if op == "ping":
            return {"ok": True, "state": "unlocked" if self.tenants else "locked"}
        if op == "tenants":
            from awb.tcp import labadmin

            regions = self._registered()
            with self.lock:
                for a, e in readonly.of_settings(self.settings).items():
                    regions.setdefault(a, e["regions"])
            # a session sees no tenant that is out of the project grants (labadmin.NO_GRANT)
            hide = self._session_uid(uid)
            return {"ok": True, "tenants": {a: dict(s, regions=list(regions.get(a, ())))
                                            for a, s in self._summary().items()
                                            if not (hide and labadmin.no_grant(a))}}
        if op == "call":
            try:
                return self._call(req, uid, caller)
            except Refused as err:
                return {"ok": False, "error": str(err)}
            except KeysError as err:
                return {"ok": False, "error": str(err)}
        if op == "projects":
            try:
                return self._readonly_projects(req, uid, caller)
            except Refused as err:
                return {"ok": False, "error": str(err)}
        if op == "lease":
            try:
                return self._lease(req, uid, caller)
            except Refused as err:
                return {"ok": False, "error": str(err)}
        if op == "doc_get":
            return self._doc_get(req, caller)
        if op in ("lab_call", "lab_run"):
            # LR: a call with the admin login of a lab tenant inside an open run of the project (awb/tcp/labadmin.py)
            from awb.tcp import labadmin

            try:
                return (labadmin.serve_call if op == "lab_call" else labadmin.serve_run)(self, req, uid, caller)
            except Refused as err:
                line = refusal_line(str(err))
                out = {"ok": False, "error": str(err)} if line == str(err) else \
                    {"ok": False, "error": str(err), "refusal": line}
                reasons = getattr(err, "reasons", None)
                if isinstance(reasons, list) and reasons and all(isinstance(r, str) for r in reasons):
                    out["reasons"] = reasons      # each reason of a refused credential whole (labtf.credential)
                return out
            except KeysError as err:
                return {"ok": False, "error": str(err)}
            except labadmin.LabAdminError as err:
                return {"ok": False, "error": str(err)}
        if op == "lab_winpass":
            # the Administrator password of a Windows server of the project's run into the owner's password store,
            # never into an answer (ask 2026-12-04-tcp-qg4v-2, awb/tcp/labwinpass.py)
            from awb.tcp import labadmin, labwinpass

            try:
                return labwinpass.serve(self, req, uid, caller)
            except (Refused, KeysError, labadmin.LabAdminError) as err:
                return {"ok": False, "error": str(err)}
        if op == "lab_obs":
            # LO: a large object to or from OBS in an open lab run, a job of this service (awb/tcp/labobs.py)
            from awb.tcp import labadmin, labobs

            try:
                return labobs.serve(self, req, uid, caller, list(fds))
            except (KeysError, labadmin.LabAdminError) as err:
                return {"ok": False, "error": str(err)}
            except OSError as err:
                return {"ok": False, "error": "refused: the descriptor cannot be read (%s)" % type(err).__name__}
        if (op == "owner_has" or (op == "take_owner" and req.get("id") is None)) and uid != os.getuid():
            # a name of the owner inbox is asked by the owner alone: for a session an answer to a name it guessed
            # would tell whether the name is there (finding 2 of the review of 2026-10-10); a session takes by id
            return {"ok": False, "error": "a session takes a file of the owner inbox by its id (awb inbox list)"}
        if op == "obs" and str(req.get("method") or "").upper() == "FETCHED" and uid != os.getuid():
            # the fetched mark of INDEX.md is awb fetch's, on the owner side (task BK1): no new call for a session
            return {"ok": False, "error": "awb fetch marks what it fetched, in the owner's own terminal"}
        if op == "obs" and str(req.get("method") or "").upper() == "ARCHIVE" and uid != os.getuid():
            # the archive of the puts fetched long ago is awb fetch's too (task BK4): it moves and deletes
            return {"ok": False, "error": "awb fetch archives what was fetched long ago, in the owner's own terminal"}
        if op in EXCHANGE_SESSION_OPS and caller is None and self._session_read(uid):
            # G5 of the review of 2026-11-28: a session without a granted token is the project of its folder token
            caller = self._folder_caller(req)
        if op in ("obs", "take_owner", "take_lab", "inbox_find") and not (
                op == "obs" and str(req.get("method") or "").upper() == "PUT"):
            # no material enters an ask project (awb/askkind.py); its own result goes out with awb xchg put (the
            # owner's request 2026-11-24, ask 2026-11-24-tcp-s2z5-1 and -3). F3 of the review of 2026-11-26: the
            # caller of the folder token decides first, so an ask session that names another code is refused too
            from awb import askkind

            for code in (caller, req.get("project")):
                if isinstance(code, str) and self._ask_project(code):
                    return {"ok": False, "error": askkind.MATERIAL_LINE % code}
        if op in EXCHANGE_SESSION_OPS and caller is None and self._session_read(uid):
            # G5: no token, or one that names no active project: nothing moves for the code the request wrote
            return {"ok": False, "error": str(self._unbound(req.get("project"), None, TOKEN_LINE))}
        if op in ("obs", "owner_has", "take_owner", "take_lab", "inbox_find", "owner_folder"):
            # owner_folder: spawn (the work user, the console's creation) asks for the project's folder in the
            # owner bucket; the service makes it with the bucket key, which the caller never holds
            return self._exchange(op, req, uid, upload, caller)
        if op in ("web_read", "web_put_in"):
            # the materials service of the web console runs as the owner, like this service; nobody else reads
            # the owner bucket through it
            if uid != os.getuid():
                return {"ok": False, "kind": "refused", "error": "refused"}
            return self._exchange(op, req, uid, upload)
        return {"ok": False, "error": "unknown operation"}

    def _exchange(self, op: str, req: dict, uid: int, upload: Path | None, caller=_NOT_ASKED):
        from awb.tcp import keys_exchange

        if not self.tenants:
            return {"ok": False, "kind": "locked", "error": "the key service is locked: the owner runs awb keys unlock"}
        ctx = self._xchg()
        status, stream = "ok", None
        # F3: the project of the folder token; None for the owner, the console and a call without a token
        caller = caller if isinstance(caller, str) else None
        try:
            if op == "obs":
                answer, stream = keys_exchange.serve_obs(ctx, req, upload, caller=caller)
            elif op == "owner_has":
                answer = keys_exchange.serve_owner_has(ctx, req)
            elif op == "take_lab":
                answer, stream = keys_exchange.serve_take_lab(ctx, req, caller=caller)
                status = answer.get("state", "ok")
            elif op == "inbox_find":
                answer = keys_exchange.serve_inbox_find(ctx, req, caller=caller)
            elif op == "owner_folder":
                answer = keys_exchange.serve_owner_folder(ctx, req)
            elif op == "web_put_in":
                answer = keys_exchange.serve_web_put_in(ctx, req, upload)
            elif op == "web_read":
                answer, stream = keys_exchange.serve_web_read(ctx, req)
                status = "ok" if answer.get("ok") else answer.get("kind", "refused")
            else:
                answer = keys_exchange.serve_take_owner(ctx, req, caller=caller)
                status = answer.get("state", "ok")
        except (keys_exchange.XchgError, obs.OBSError) as err:
            answer, status = {"ok": False, "error": str(err)}, "refused"
        except Exception as err:
            answer, status = {"ok": False, "error": "the exchange failed (%s)" % type(err).__name__}, "failed"
        # the log carries no string of the request as written: the method from a fixed set, the project only as a
        # project code, for every uid
        method = str(req.get("method") or req.get("what") or op).upper()
        method = method if method in EXCHANGE_METHODS else "-"
        project = req.get("project") or answer.get("project")
        project = project if isinstance(project, str) and codes.is_project_code(project) else "-"
        size = answer.get("size", "")
        self._log(uid, self.settings.get("bucket_tenant") or "-", "lab", method, "obs" if op == "obs" else op,
                  self.settings.get("region") or "eu-de", status if not answer.get("ok") else
                  "%s %s" % (status, size if isinstance(size, int) else ""), project)
        return (answer, stream) if stream is not None else answer

    def _doc_ledger_dir(self) -> Path | None:
        try:
            return self.log_dir or (self.paths_fn().vault / "log")
        except Exception:
            return None

    def _doc_get(self, req: dict, caller=_NOT_ASKED):
        """One page of public documentation (task DF). The project is the one the session's key token names; a
        session of a project without a grant (or the owner) names an active project of the register."""
        from awb.tcp import doc

        project = caller if isinstance(caller, str) else None
        named = req.get("project")
        if project is None and isinstance(named, str) and _PROJECT_RE.fullmatch(named) and self._active_project(named):
            project = named
        tmp = None
        try:
            tmp = self.paths_fn().vault / "tmp"
            tmp.mkdir(parents=True, exist_ok=True)
            os.chmod(tmp, 0o700)
        except Exception:
            tmp = None
        try:
            return doc.serve(req, project, self.doc_limiter, self._doc_ledger_dir(), getter=self.doc_getter,
                             hosts=self.doc_hosts, tmp_dir=str(tmp) if tmp else None)
        except Exception as err:
            return {"ok": False, "error": "failed: the reader stopped (%s)" % type(err).__name__}

    def _registered(self) -> dict[str, tuple[str, ...]]:
        from awb.tcp import tenants as _tenants

        try:
            return {t.alias: t.regions for t in _tenants.load(self.paths_fn())}
        except Exception:
            return {}

    def _granted(self, code: str) -> bool:
        """The owner's grant of tenant access for `code` (P0): never the kind of the work user's projects.tsv."""
        from awb import grants

        try:
            return grants.reaches(self.paths_fn(), code)
        except Exception:
            return False

    def _session_uid(self, uid: int) -> bool:
        """True for a caller that is neither the owner nor the console: a session of the work user."""
        return uid != os.getuid() and uid != self._console_uid()

    def _no_grant(self, alias, uid: int) -> None:
        """A tenant out of the project grants (labadmin.NO_GRANT, the owner's word of 2026-11-30) answers no
        session, whatever its project and its grant; the owner and the console's inventory keep it."""
        from awb.tcp import labadmin

        if self._session_uid(uid) and labadmin.no_grant(alias):
            raise Refused(labadmin.NO_GRANT_LINE % alias)

    def _customer_differs(self, row) -> bool:
        """True when the row of a granted project names another customer than the owner's grant recorded."""
        from awb import grants, projects

        own = getattr(row, "customer", None)
        if own is None:
            return False
        try:
            granted = grants.customer(self.paths_fn(), row.code)
        except Exception:
            return False   # an unreadable grant refused the call already (_granted)
        return granted is not None and granted != (own or projects.NO_CUSTOMER)

    def _active_project(self, code: str) -> bool:
        from awb import projects

        try:
            return any(r.code == code and r.state in projects.LIVE_STATES for r in projects.load(self.paths_fn()))
        except Exception:
            return False

    def _grant_tokens(self) -> dict[str, str]:
        from awb import grants

        try:
            return grants.tokens(self.paths_fn())
        except Exception:
            return {}

    def _ask_tokens(self) -> dict[str, str]:
        from awb import grants

        try:
            return grants.ask_tokens(self.paths_fn())
        except Exception:
            return {}

    def _ask_project(self, code) -> bool:
        """True when the owner granted the project `code` the kind ask."""
        from awb import grants

        try:
            return isinstance(code, str) and grants.kind(self.paths_fn(), code) == "ask"
        except Exception:
            return False

    def _ask_caller(self, req: dict) -> str | None:
        """The active project the owner granted the kind ask whose key token the request presents; None for none."""
        token = req.get("token")
        if not (isinstance(token, str) and len(token) == 64):
            return None
        found = None
        for code, recorded in self._ask_tokens().items():
            if hmac.compare_digest(recorded.encode("ascii"), token.encode("ascii", "replace")):
                found = code
        return found if found is not None and self._active_project(found) else None

    def _kind(self, req: dict) -> dict:
        """The op `kind` (awb/askkind.py): ask and the code for the key token of an active project the owner granted
        the kind ask, else no kind. The hooks of that folder then check secrets only."""
        code = self._ask_caller(req)
        return {"ok": True, "kind": "ask", "code": code} if code else {"ok": True, "kind": None}

    def _name_tenant(self, req: dict) -> None:
        """tcp-10491 and test-10491 name one tenant: the alias of a request becomes the one keys.conf holds. The old
        name is refused after its window (tenants.canonical); an alias of another shape passes as it is."""
        alias = req.get("tenant")
        if not (isinstance(alias, str) and codes.TENANT_RE.fullmatch(alias)):
            return
        from awb.tcp import tenants as _tenants

        with self.lock:
            known = list(self.tenants)
        try:
            req["tenant"] = _tenants.resolve(alias, known, say=lambda line: None)   # never on the service's stderr
        except _tenants.TenantError as err:
            raise KeysError(str(err)) from None

    def _caller_project(self, req: dict, uid: int):
        """K4: the project of a session (the work user) is the granted project whose key token the request
        presents, never the code it names: `_NOT_ASKED` for the owner and the console, None for no such token. It
        reads only the request and the owner's grants: the service runs as the owner and may not read the process of
        another user (PR 69, reverted)."""
        if not self._session_read(uid):
            return _NOT_ASKED
        token = req.get("token")
        if not (isinstance(token, str) and len(token) == 64):
            return None
        found = None
        # the kind ask reaches the test tenants too (owner's word of 2026-11-24), so its folder token names its
        # project as well; the ask checks of each op still keep it to test tenants and away from material
        # (tcp-s2z5 2026-11-25: without it every lab run start of the Playground was refused)
        for code, recorded in list(self._grant_tokens().items()) + list(self._ask_tokens().items()):
            if hmac.compare_digest(recorded.encode("ascii"), token.encode("ascii", "replace")):
                found = code
        return found

    def _folder_caller(self, req: dict) -> str | None:
        """G5 of the review of 2026-11-28: the active project without a grant (a query project) whose folder holds
        the key token the request presents. The service knows the tokens of the grants only (_caller_project), so
        for the exchange ops it reads the token of each such folder (written at spawn, projects.write_key_token).
        None for no token, an unknown one and one that two folders hold; a granted project is named by the token
        of its grant alone, so an ask project never passes as another one here."""
        from awb import projects

        token = req.get("token")
        if not (isinstance(token, str) and len(token) == 64):
            return None
        try:
            rows = [r for r in projects.load(self.paths_fn()) if r.state in projects.LIVE_STATES]
        except Exception:
            return None
        found = []
        for row in rows:
            if self._granted(row.code) or self._ask_project(row.code):
                continue
            try:
                recorded = projects.read_key_token(Path(row.path))
            except (OSError, ValueError):
                recorded = None
            if recorded and hmac.compare_digest(recorded.encode("ascii"), token.encode("ascii", "replace")):
                found.append(row.code)
        return found[0] if len(found) == 1 else None

    def _unbound(self, project, caller, what: str) -> Refused:
        if caller is None and isinstance(project, str) and _PROJECT_RE.fullmatch(project):
            if self._granted(project) and project not in self._grant_tokens():
                return Refused("the grant of %s holds no key token: the owner runs awb projects kind %s project once "
                               "more" % (project, project))
        return Refused(what)

    def _call(self, req: dict, uid: int, caller=_NOT_ASKED) -> dict:
        from awb.tcp import cloud

        alias = req.get("tenant")
        role = req.get("role") or "read"
        method = str(req.get("method") or "GET").upper()
        service, path = req.get("service"), req.get("path")
        self._no_grant(alias, uid)
        with self.lock:
            if not self.tenants:
                raise Refused("the key service is locked: the owner runs awb keys unlock")
            tenant = self.tenants.get(alias) if isinstance(alias, str) else None
        if tenant is None and service == "graph" and isinstance(alias, str):
            from awb.tcp import graph

            raise Refused(graph.UNLOADED_LINE % (alias, alias) if alias in graph.of_settings(self.settings)
                          else graph.CLOSED_LINE % alias)
        if tenant is None and service == "oneclick" and isinstance(alias, str):
            from awb.tcp import oneclick

            raise Refused(oneclick.UNLOADED_LINE % (alias, alias, alias) if alias in oneclick.of_settings(self.settings)
                          else oneclick.CLOSED_LINE % alias)
        if tenant is None:
            raise Refused("the key service holds no tenant of that alias")
        # F4 of the review of 2026-11-26: the folder token of an ask project names it as the caller, so the ask
        # refusals run for it; a request without a known token keeps the old look-up
        if isinstance(caller, str):
            ask_code = caller if self._ask_project(caller) and self._active_project(caller) else None
        else:
            ask_code = self._ask_caller(req) if caller is None and self._session_read(uid) else None
        if ask_code is not None:
            # an ask project (awb/askkind.py): the test tenants with the read or the lab role (owner's word of
            # 2026-11-24), never a customer or read-only tenant, its own code only
            from awb import askkind

            if self._readonly(alias) is not None or "login" in tenant:
                raise Refused(askkind.TENANT_LINE % ask_code)
            if req.get("project") not in (None, "", ask_code):
                raise Refused(askkind.TENANT_LINE % ask_code)
        if service == "graph" or "entra" in tenant:
            return self._call_graph(req, uid, caller, alias, tenant, ask_code)
        if service == "oneclick" or "oneclick" in tenant:
            return self._call_oneclick(req, uid, caller, alias, tenant, ask_code)
        entry = self._readonly(alias)
        if entry is not None:
            return self._call_readonly(req, uid, caller, alias, tenant, entry)
        if "login" in tenant:
            raise Refused(readonly.UNREGISTERED_LINE % alias)
        if not isinstance(role, str) or role not in ROLES:
            raise Refused("the role is read or lab")
        pair = tenant.get("roles", {}).get(role)
        if not pair:
            raise Refused("the tenant has no %s key" % role)
        if method not in ROLES[role]:
            raise Refused("the %s key allows %s only" % (role, ", ".join(ROLES[role])))
        regions = self._registered().get(alias)
        if not regions:
            raise Refused("the tenant is not registered (awb tenant add)")
        region = req.get("region") or regions[0]
        if region not in regions:
            raise Refused("the region is not one of the tenant's")
        project = req.get("project") or ask_code or ""
        if ask_code is not None:
            pass                    # checked above: the read role on a test tenant, from its own folder
        elif uid != os.getuid() and uid == self._console_uid():
            # the console's tenant inventory: the read key and no project, nothing else (F2)
            if role != "read":
                raise Refused("the console reads with the read key only")
        elif uid != os.getuid():
            # a session reaches a tenant only from a project of the kind project, never from a query
            self._session_reach(project, caller)
        if method in WRITE_METHODS:
            if not (isinstance(project, str) and _PROJECT_RE.fullmatch(project) and self._active_project(project)):
                raise Refused("a write needs the code of an active project")
        if not isinstance(service, str) or not _SERVICE_NAME_RE.match(service):
            raise Refused("a service name reads like ecs or vpc")
        if method in WRITE_METHODS and identity_write(service, path):
            raise Refused("the key service does not write to %s; credentials and identities are an owner task"
                          % ("iam" if service not in NO_WRITE_SERVICES else service))
        if not _plain_path(path):
            raise Refused(path_refusal(path))
        if method in WRITE_METHODS:
            # K9: the write is one METHOD service path triple of the lab_writes line, matched whole with its query
            # keys; without the line no write is signed
            if self.settings.get("lab_writes") is None:
                raise Refused(LAB_WRITES_MISSING_LINE)
            if _old_lab_writes(self.settings):
                raise Refused(LAB_WRITES_OLD_LINE)
            if not self._lab_write_allowed(method, service, path, req.get("query")):
                raise Refused(LAB_WRITE_LINE % service)
        if service == "obs":
            # OBS is signed its own way and works: the exchange buckets stay with awb xchg, a write stays on the
            # buckets of the project (<code>-...), the rule of the lease policy
            bucket = path[1:].partition("/")[0]
            if bucket in self.exchange_buckets():
                raise Refused("the exchange buckets are reached through awb xchg only")
            if method in WRITE_METHODS and not bucket.startswith(project + "-"):
                raise Refused("an OBS write reaches only a bucket named after the project (%s-...)" % project)
            holder = self._bucket_holder(alias, bucket) if bucket else None
            if method not in WRITE_METHODS and self._session_read(uid):
                # the owner's bucket grant (awb/tcp/bucketgrant.py): his bucket is the granted project's own for a
                # read and refused for every other project, its tags included
                if holder is not None and holder != project:
                    raise Refused(bucketgrant.REFUSED_LINE % bucket)
                if holder is None and not self._obs_read_ok(bucket, path[1:].partition("/")[2], req.get("query"),
                                                            project):
                    # K1: a session reads its own project's buckets, the bucket list (the sweep) and the tags of a
                    # bucket
                    raise Refused("an OBS read reaches only a bucket named after the project (%s-...)" % project)
        query = req.get("query") or {}
        if not isinstance(query, dict) or not all(isinstance(k, str) and isinstance(v, (str, list))
                                                  for k, v in query.items()):
            raise Refused("a query is an object of strings")
        body = req.get("body")
        drawn: list[str] = []
        with_key = False
        if body is not None:
            if not isinstance(body, (dict, list)) or len(json.dumps(body)) > MAX_BODY:
                raise Refused("a body is a JSON object of at most %d bytes" % MAX_BODY)
            script = keyed_script(body)
            body, with_key = with_user_data(body, method, service, path, pair, project=project, region=region,
                                            endpoint=self.endpoint, fill_pairs=tenant.get("roles"), alias=alias)
            if with_key:
                keyed_name_check(body)
                until = self.lease_until(alias)
                if until:
                    raise Refused(LEASE_KEYED_LINE % (alias, datetime.fromtimestamp(until, timezone.utc).strftime(
                        "%H:%M UTC")))
                if script != "sqlbackup" and self._bucket_tenant_named(alias):
                    # the lab key reaches both exchange buckets there; the sqlserver key reaches its bucket only
                    raise Refused(KEYED_BUCKET_TENANT_LINE % alias)
            body = fill(body, tenant.get("secrets", {}), drawn=drawn)
        extra = call_headers(req)
        keys = obs.Keys(pair["ak"], pair["sk"])
        named = wants_domain(path, query)
        domain = (self._domain_of(alias, keys, region) if service in cloud.DOMAIN_KNOWN_SERVICES or named
                  else None)
        if named and not domain:
            raise Refused(DOMAIN_UNKNOWN_LINE % alias)
        client = cloud.Client(keys, region, endpoint=self.endpoint, label=alias, timeout=60.0, domain_id=domain)
        client.whole = whole_read(req, method, service)

        def read(where, rpath, rquery):
            r = cloud.Client(keys, where, endpoint=self.endpoint, label=alias, timeout=30.0).request(
                "GET", "ecs", rpath, query=rquery or None)
            return r.status, r.data

        refusal = self.keyed_refusal(alias, method, service, path, req.get("query"), body, read)
        if refusal:
            raise Refused(refusal)
        # PT: every create of a project carries its awb-project tag (awb/tcp/projecttags.py)
        tagged = None
        if method in WRITE_METHODS and isinstance(project, str) and _PROJECT_RE.fullmatch(project):
            body, tagged = projecttags.inject(method, service, path, body, project)
        try:
            r = client.request(method, service, path, query=query or None, body=body, headers=extra)
            answer = {"ok": True, "status": r.status, "data": r.data, "text": r.text, "size": r.size,
                      "cut": r.cut}
        except cloud.CloudError as err:
            answer = {"ok": True, "status": err.status or 0, "data": None, "text": str(err)}
        if with_key:
            self.note_keyed(alias, region, body, answer.get("data"), int(answer.get("status") or 0))
        self._log(uid, alias, role, method, service, region,
                  "%s %s" % (answer["status"], USER_DATA_LOG) if with_key else answer["status"], project)
        if tagged and 200 <= int(answer["status"] or 0) < 300:
            answer["tagged"] = self._tag_after(client, alias, project, service, path, answer.get("data"), tagged)
        return self._mask(answer, tenant, drawn)

    def _session_reach(self, project, caller) -> None:
        """A session reaches a test tenant (or an Entra test directory) only from the folder of a granted project of
        the kind project, never from a query."""
        from awb import projects as _projects

        if caller is not _NOT_ASKED and caller != project:
            # K4: the project is the one whose key token the session presents, never the one the request names
            raise self._unbound(project, caller, "a call to a test tenant runs from the folder of an active "
                                                 "project")
        row = self._project_row(project)
        if row is None:
            raise Refused("a call to a test tenant runs from the folder of an active project")
        if not _projects.tenant_reach(row.kind):
            raise Refused("%s is a query: it has no test tenant; the owner switches it with awb projects kind "
                          "%s project" % (project, project))
        if not self._granted(project):
            raise Refused("%s has no grant of the owner: he runs awb projects kind %s project in his own "
                          "terminal" % (project, project))

    def _call_graph(self, req: dict, uid: int, caller, alias: str, tenant: dict, ask_code) -> dict:
        """One Microsoft Graph call on an Entra test directory (awb/tcp/graph.py): the checks, the app token, the
        lookups a write needs, the call, the log line and the masked answer."""
        from awb.tcp import graph

        role = req.get("role") or "read"
        method = str(req.get("method") or "GET").upper()
        service, path = req.get("service"), req.get("path")
        cred = tenant.get("entra")
        if not cred:
            raise Refused(graph.NOT_GRAPH_LINE % alias)
        if service != graph.SERVICE:
            raise Refused(graph.ONLY_GRAPH_LINE % alias)
        with self.lock:
            listed = alias in graph.of_settings(self.settings)
        if not listed:
            raise Refused(graph.CLOSED_LINE % alias)
        if not isinstance(role, str) or role not in graph.METHODS:
            raise Refused("the role is read or lab")
        if method not in graph.METHODS[role]:
            raise Refused("the %s role allows %s only on graph" % (role, ", ".join(graph.METHODS[role])))
        project = req.get("project") or ask_code or ""
        if ask_code is None and uid != os.getuid():
            if uid == self._console_uid():
                raise Refused(graph.CONSOLE_LINE)
            self._session_reach(project, caller)
        if method in WRITE_METHODS:
            if not (isinstance(project, str) and _PROJECT_RE.fullmatch(project) and self._active_project(project)):
                raise Refused("a write needs the code of an active project")
        if not graph.path_ok(path):
            raise Refused(graph.PATH_LINE)
        try:
            query = graph.query_string(req.get("query"))
        except ValueError as err:
            raise Refused(str(err)) from None
        body = req.get("body")
        if body is not None:
            if method == "GET":
                raise Refused("a GET carries no body")
            if not isinstance(body, (dict, list)) or len(json.dumps(body)) > MAX_BODY:
                raise Refused("a body is a JSON object of at most %d bytes" % MAX_BODY)
        line = graph.refusal(method, path, body, cred["client_id"])
        if line:
            raise Refused(line)
        drawn: list[str] = []
        if body is not None:
            body = fill(body, {}, drawn=drawn)
        extra = call_headers(dict(req, service=graph.SERVICE))
        sender = graph.Caller(self.graph_tokens, alias, cred, self.graph_http)
        try:
            line = graph.lookup_refusal(sender, method, path, body)
            if line:
                raise Refused(line)
            status, raw = sender.send(method, path + query,
                                      json.dumps(body).encode("utf-8") if body is not None else None, extra)
        except graph.GraphError as err:
            self._log(uid, alias, role, method, graph.SERVICE, "-", 0, project)
            raise KeysError(str(err)) from None
        finally:
            body = None
        self._log(uid, alias, role, method, graph.SERVICE, "-", status, project)
        return self._mask(graph.answer_of(status, raw), tenant, drawn)

    def _call_oneclick(self, req: dict, uid: int, caller, alias: str, tenant: dict, ask_code) -> dict:
        """One read of the oneclick admin API (awb/tcp/oneclick.py): GET or HEAD only, for the projects the owner
        named only (his word of 2026-12-15), the token, the call, the log line and the masked answer."""
        from awb.tcp import graph, oneclick

        role = req.get("role") or "read"
        method = str(req.get("method") or "GET").upper()
        service, path = req.get("service"), req.get("path")
        cred = tenant.get("oneclick")
        if not cred:
            raise Refused(oneclick.NOT_ONECLICK_LINE % alias)
        if service != oneclick.SERVICE:
            raise Refused(oneclick.ONLY_LINE % alias)
        with self.lock:
            listed = alias in oneclick.of_settings(self.settings)
        if not listed:
            raise Refused(oneclick.CLOSED_LINE % alias)
        if not isinstance(role, str) or role not in ROLES:
            raise Refused("the role is read or lab")
        if method not in oneclick.METHODS:
            raise Refused(oneclick.METHOD_LINE)
        project = req.get("project") or ask_code or ""
        if uid == self._console_uid() and uid != os.getuid():
            raise Refused(oneclick.CONSOLE_LINE)
        if project not in oneclick.PROJECTS or not self._active_project(project):
            raise Refused(oneclick.PROJECT_LINE)
        if ask_code is None and uid != os.getuid():
            self._session_reach(project, caller)
        if not oneclick.path_ok(path):
            raise Refused(oneclick.PATH_LINE)
        if oneclick.segment_refused(path):
            raise Refused(oneclick.SEGMENT_LINE)
        try:
            query = oneclick.query_string(req.get("query"))
        except ValueError as err:
            raise Refused(str(err)) from None
        if req.get("body") is not None:
            raise Refused("a %s carries no body" % method)
        extra = call_headers(dict(req, service=oneclick.SERVICE))
        try:
            status, raw = oneclick.send(self.oneclick_tokens, alias, cred, self.oneclick_http, method, path + query,
                                        extra)
        except (oneclick.OneclickError, graph.GraphError) as err:
            self._log(uid, alias, role, method, oneclick.SERVICE, "-", 0, project)
            raise KeysError(str(err)) from None
        self._log(uid, alias, role, method, oneclick.SERVICE, "-", status, project)
        return self._mask(oneclick.answer_of(status, raw), tenant)

    def _tag_after(self, client, alias: str, project: str, service: str, path: str, data, how: str) -> str:
        """The tag of a create that answered 2xx: "inline" as sent, the tag call of an "after" service, or one
        untagged line. Returns what holds: inline, after, untagged."""
        from awb.tcp import cloud

        if how == "after":
            call = projecttags.after_call(service, path, data, project)
            if call is not None:
                try:
                    r = client.request(call[0], call[1], call[2], body=call[3])
                    if 200 <= int(r.status or 0) < 300:
                        return "after"
                    how = "untagged (tag call %s)" % r.status
                except cloud.CloudError as err:
                    how = "untagged (tag call %s)" % (err.status or "failed")
            else:
                how = "untagged (no id in the answer)"
        if how == "inline":
            return how
        projecttags.note_untagged(alias, project, service, path, how)
        return "untagged"

    def _domain_of(self, alias: str, keys, region: str) -> str | None:
        """The account of a test tenant's key for X-Domain-Id on IAM and EPS (KB-N66Y): read from IAM once per
        alias and key and kept in memory. None when IAM does not answer it: the call then goes as before."""
        from awb.tcp import cloud

        held = (alias, keys.ak)
        if held not in self.domains:
            try:
                self.domains[held] = cloud.Client(keys, region, endpoint=self.endpoint, label=alias,
                                                  timeout=30.0).domain_id()
            except cloud.CloudError:
                return None
        return self.domains[held]

    def _readonly_caller(self, uid: int, caller, alias: str, project: str) -> None:
        """Who may reach the read-only tenant `alias` (RT): the owner, never the console, a session only from a
        project the owner granted the kind project and this tenant."""
        if uid != os.getuid() and uid == self._console_uid():
            raise Refused(readonly.CONSOLE_LINE % alias)
        if uid != os.getuid():
            from awb import projects as _projects

            if caller is not _NOT_ASKED and caller != project:
                raise self._unbound(project, caller, "a call to a test tenant runs from the folder of an active "
                                                     "project")
            row = self._project_row(project)
            if row is None:
                raise Refused("a call to a test tenant runs from the folder of an active project")
            if not _projects.tenant_reach(row.kind) or not self._granted(project):
                raise Refused("%s has no grant of the owner: he runs awb projects kind %s project in his own "
                              "terminal" % (project, project))
            if not self._readonly_granted(alias, project):
                raise Refused(readonly.GRANT_LINE % (project, alias, alias, project))

    def _readonly_makers(self, uid: int, alias: str, tenant: dict, entry: dict, region: str, project: str,
                         used: list[str], project_id: str | None = None, write: bool = False) -> list:
        """The ways to a client of a read-only tenant in `region`, scoped to the region's project or to
        `project_id`: the read key, or a token of the login and once more a new one after a 401. With `write` (TW)
        the same with the write credential of the tenant in write mode."""
        from awb.tcp import cloud

        cred = self._write_cred(alias) if write else None
        if (cred is not None and "ak" in cred) or (cred is None and entry["auth"] == "key"):
            pair = cred or tenant.get("roles", {}).get("read")
            if not pair:
                raise Refused("the read-only tenant %s holds no read key: the owner puts awb/tenant/%s/ak and sk "
                              "into pass and runs awb keys unlock" % (alias, alias))
            # the registered account goes in X-Domain-Id on IAM and EPS (cloud.DOMAIN_KNOWN_SERVICES, KB-N66Y)
            return [lambda: cloud.Client(obs.Keys(pair["ak"], pair["sk"]), region, endpoint=self.endpoint,
                                         label=alias, timeout=60.0, project_id=project_id,
                                         domain_id=entry["domain_id"])]
        login = cred or tenant.get("login")
        if not login:
            raise Refused("the read-only tenant %s holds no login: the owner puts awb/tenant/%s/login/domain, "
                          "user and password into pass and runs awb keys unlock" % (alias, alias))
        held = _write_key(alias) if write else alias

        def by_login():
            try:
                token, got = self.tokens.get(held, region, login, entry["domain_id"], self.endpoint,
                                             project_id=project_id)
            except readonly.ReadonlyError as err:
                self._log(uid, alias, "write" if write else "read", "LOGIN", "iam", region, "refused", project)
                raise Refused(str(err)) from None
            used.append(token)
            # the registered account fills {domain_id} of a path or a query (ask 2026-12-15-tcp-bqxi-12)
            return cloud.Client(obs.Keys("", ""), region, endpoint=self.endpoint, label=alias, timeout=60.0,
                                token=token, project_id=got, domain_id=entry["domain_id"])

        def again():
            self.tokens.drop(held, project_id or region)
            return by_login()

        return [by_login, again]

    def _readonly_send(self, makers: list, method: str, service: str, path: str, query: dict,
                       headers: dict | None = None, body=None, whole: bool = False) -> dict:
        from awb.tcp import cloud

        answer: dict = {}
        for n, make in enumerate(makers):
            client = make()
            client.whole = whole
            try:
                r = client.request(method, service, path, query=query or None, headers=headers, body=body)
                answer = {"ok": True, "status": r.status, "data": r.data, "text": r.text, "size": r.size,
                          "cut": r.cut}
            except cloud.CloudError as err:
                answer = {"ok": True, "status": err.status or 0, "data": None, "text": client.clean(str(err))}
            if answer["status"] != 401 or n == len(makers) - 1:
                break        # a 401 of a token: IAM took it back (a change of the user), one new login
        return answer

    def _readonly_listing(self, uid: int, alias: str, tenant: dict, entry: dict, project: str,
                          used: list[str]) -> list[dict]:
        """Every project the login or key of `alias` can see (GET /v3/auth/projects in its first region), kept
        readonly.LIST_LIFE seconds."""
        held = self.tokens.listing(alias)
        if held is not None:
            return held
        region = entry["regions"][0]
        makers = self._readonly_makers(uid, alias, tenant, entry, region, project, used)
        answer = self._readonly_send(makers, "GET", "iam", readonly.PROJECTS_PATH, {})
        self._log(uid, alias, "read", "GET", "iam", region, answer["status"], project)
        if answer["status"] != 200:
            raise Refused("the projects of %s cannot be read: HTTP %d" % (alias, answer["status"]))
        found = readonly.projects_of(answer.get("data"))
        self.tokens.keep_listing(alias, found)
        return found

    def _readonly_projects(self, req: dict, uid: int, caller=_NOT_ASKED) -> dict:
        """The op projects: the projects a read-only tenant can be read in (its domain, its regions), GET only."""
        alias = req.get("tenant")
        with self.lock:
            if not self.tenants:
                raise Refused("the key service is locked: the owner runs awb keys unlock")
            tenant = self.tenants.get(alias) if isinstance(alias, str) else None
        if tenant is None:
            raise Refused("the key service holds no tenant of that alias")
        entry = self._readonly(alias)
        if entry is None:
            raise Refused("%s is not a read-only tenant: the projects are listed for read-only tenants only" % alias)
        project = req.get("project") or ""
        self._readonly_caller(uid, caller, alias, project)
        used: list[str] = []
        found = self._readonly_listing(uid, alias, tenant, entry, project, used)
        rows = [{"name": p["name"], "id": p["id"], "region": p["region"]} for p in readonly.readable(found, entry)]
        answer = {"ok": True, "status": 200, "tenant": alias, "regions": list(entry["regions"]), "projects": rows,
                  "other": len(found) - len(rows)}
        return self._mask(answer, tenant, used)

    def _call_readonly(self, req: dict, uid: int, caller, alias: str, tenant: dict, entry: dict) -> dict:
        """A call to a read-only tenant (RT): GET and HEAD only for every role and caller, no body, the read key or
        a token of the login; a session only from a project the owner granted this tenant. A `scope` names the
        project of the tenant to read (T2): its region decides the endpoints. In write mode (TW) every method of a
        lab call, with a body, signed with the write credential; a write names an active project, an OBS write
        reaches a bucket of the project and IAM takes no write here (a lab run takes them, shortened)."""
        from awb.tcp import labadmin

        method = str(req.get("method") or "GET").upper()
        role = req.get("role") or "read"
        service, path = req.get("service"), req.get("path")
        write = self._write_mode(alias)
        if not write:
            if method not in readonly.METHODS:
                raise Refused(readonly.METHOD_LINE % alias)
            if role != "read":
                raise Refused(readonly.ROLE_LINE % alias)
            if req.get("body") is not None:
                raise Refused(readonly.BODY_LINE % alias)
        else:
            if method not in labadmin.METHODS:
                raise Refused("a method is one of %s" % ", ".join(labadmin.METHODS))
            if not isinstance(role, str) or role not in ROLES:
                raise Refused("the role is read or lab")
        scope = req.get("scope")
        if scope is not None:
            try:
                readonly.check_scope(scope)
            except readonly.ReadonlyError as err:
                raise Refused(str(err)) from None
        regions = entry["regions"]
        region = req.get("region") or regions[0]
        if region not in regions:
            raise Refused("the region is not one of the tenant's")
        project = req.get("project") or ""
        self._readonly_caller(uid, caller, alias, project)
        if not isinstance(service, str) or not _SERVICE_NAME_RE.match(service):
            raise Refused("a service name reads like ecs or vpc")
        if not _plain_path(path):
            raise Refused(path_refusal(path))
        query = req.get("query") or {}
        if not isinstance(query, dict) or not all(isinstance(k, str) and isinstance(v, (str, list))
                                                  for k, v in query.items()):
            raise Refused("a query is an object of strings")
        auth = ("key" if "ak" in self._write_cred(alias) else "login") if write else entry["auth"]
        if method in WRITE_METHODS:
            # TW: only in write mode (the checks above), like a write of the lab key: an active project, never IAM
            if not (isinstance(project, str) and _PROJECT_RE.fullmatch(project) and self._active_project(project)):
                raise Refused("a write needs the code of an active project")
            if identity_write(service, path):
                raise Refused("the key service does not write to %s here; a lab run on the tenant does (awb lab run "
                              "start --tenant %s)" % ("iam", alias))
            if service not in tenant_write_services(self.settings):
                raise Refused(TENANT_WRITE_SERVICE_LINE % service)
        if service == "obs":
            if auth == "login":
                raise Refused(readonly.OBS_LINE % alias if not write else "refused: the write credential of %s is a "
                              "login: OBS takes a key, a lab run on the tenant reaches it (awb lab obs)" % alias)
            if scope is not None:
                raise Refused("refused: an OBS call names no project: the buckets are read by region")
            bucket = path[1:].partition("/")[0]
            if bucket in self.exchange_buckets():
                raise Refused("the exchange buckets are reached through awb xchg only")
            # TW3: a customer tenant holds the customer's buckets under their own names, so no project prefix here;
            # the grant of the tenant to this project and the write mode above are the fence
        body, drawn = req.get("body"), []
        if body is not None:
            if not isinstance(body, (dict, list)) or len(json.dumps(body)) > MAX_BODY:
                raise Refused("a body is a JSON object of at most %d bytes" % MAX_BODY)
            if _holds_key(body, USER_DATA_TEXT) or _holds_key(body, USER_DATA_SCRIPT) or _user_data_refs(body):
                raise Refused(PLAIN_USER_DATA_LINE % alias)
        tagged = neutral = None
        if write and method in WRITE_METHODS:
            # the owner's word of 2026-11-30: a create on a customer tenant carries purpose=migration and expiry,
            # never the tool name or a project code (awb/tcp/projecttags.py)
            neutral = projecttags.neutral_expiry(method, service, path, body)
            body, tagged = projecttags.inject(method, service, path, body, project, neutral)
            line = projecttags.neutral_refusal(alias, method, service, path, body, query)
            if line:
                raise Refused(line)
        if body is not None:
            body = fill(body, {}, drawn=drawn)
        used: list[str] = list(drawn)
        extra = call_headers(req)
        project_id, headers = None, (dict(extra) if extra else None)
        if scope is not None:
            listing = self._readonly_listing(uid, alias, tenant, entry, project, used)
            try:
                target = readonly.choose(listing, scope, alias, entry)
            except readonly.ReadonlyError as err:
                raise Refused(str(err)) from None
            if req.get("region") and req["region"] != target["region"]:
                raise Refused("refused: the project %s is in %s, not in %s" % (scope, target["region"], req["region"]))
            region, project_id = target["region"], target["id"]
            if auth == "key":
                headers = dict(headers or {}, **{"X-Project-Id": project_id})
        makers = self._readonly_makers(uid, alias, tenant, entry, region, project, used, project_id, write)
        answer = self._readonly_send(makers, method, service, path, query, headers, body,
                                     whole_read(req, method, service))
        if tagged == "after" and 200 <= int(answer.get("status") or 0) < 300:
            call = projecttags.after_call(service, path, answer.get("data"), project, neutral)
            tag_answer = self._readonly_send(makers, *call[:3], {}, headers, call[3]) if call else {"status": 0}
            answer["tagged"] = "after" if 200 <= int(tag_answer.get("status") or 0) < 300 else "untagged"
        elif tagged:
            answer["tagged"] = tagged
        self._log(uid, alias, "write" if write else "read", method, service, region, answer["status"], project)
        return self._mask(answer, tenant, used)

    def _session_read(self, uid: int) -> bool:
        """True for a call of a session (the work user), false for the owner's own and the console's."""
        return uid != os.getuid() and uid != self._console_uid()

    @staticmethod
    def _obs_read_ok(bucket: str, key: str, query, project) -> bool:
        """The OBS reads of a session: the list of the buckets, the tags of any bucket (what the sweep asks) and
        anything in a bucket named after its project. The exchange buckets are refused before this."""
        if bucket == "":
            return True
        if isinstance(query, dict) and list(query) == ["tagging"] and not key:
            return True
        if not (isinstance(project, str) and _PROJECT_RE.fullmatch(project)):
            return False
        from awb.tcp import sqlbackup

        if bucket == sqlbackup.BUCKET:
            # the shared bucket of the SQL Server tests: a session reads only the objects under its project code
            return key.startswith(project + "/")
        return bucket.startswith(project + "-")

    def _lab_write_allowed(self, method: str, service: str, path: str, query=None) -> bool:
        """True when one METHOD service path triple of the lab_writes line of keys.conf is this write, matched
        whole (xchg.lab_write_matches); False without the line or with a line that does not parse."""
        from awb.tcp import xchg

        value = self.settings.get("lab_writes")
        if value is None:
            return False
        triples = xchg.lab_writes_parse(str(value)) or []
        return any(xchg.lab_write_matches(t, method, service, path, query) for t in triples)

    def exchange_buckets(self) -> list[str]:
        """The lab bucket and the owner bucket of keys.conf (or their defaults): a leased key never reaches them."""
        from awb.tcp import xchg

        names = {str(self.settings.get(k) or xchg.DEFAULTS[k]) for k in ("lab_bucket", "owner_bucket")}
        return sorted(n for n in names if _BUCKET_RE.match(n))

    def lease_policy(self, project: str = "") -> dict:
        """The policy of a leased key: the tf_services of keys.conf (all their actions); OBS only on the buckets of
        the project, named <code>-..., and only with a project code; every IAM action denied and every action on
        the two exchange buckets denied. G1 of the review of 2026-11-28: the reads of a server that answer its
        user data (LEASE_DENIED_READS) are denied in every lease, so a lease taken before a server with the key of
        the tenant in its user data is made reads nothing back either."""
        # a tf_services line of keys.conf is the list, an empty one included (no service); no line is the default
        value = self.settings.get("tf_services")
        listed = [s.strip() for s in (str(value) if value is not None else ",".join(TF_SERVICES)).split(",")]
        services = [s for s in listed if re.match(r"^[a-z][a-z0-9]{1,20}\Z", s) and s != "iam"]
        statements = []
        plain = [s for s in services if s != "obs"]
        if plain:
            statements.append({"Effect": "Allow", "Action": ["%s:*:*" % s for s in plain]})
        if "obs" in services and isinstance(project, str) and _PROJECT_RE.fullmatch(project):
            statements.append({"Effect": "Allow", "Action": ["obs:*:*"],
                               "Resource": ["obs:*:*:bucket:%s-*" % project, "obs:*:*:object:%s-*/*" % project]})
        statements.append({"Effect": "Deny", "Action": ["iam:*:*"]})
        statements.append({"Effect": "Deny", "Action": list(LEASE_DENIED_READS)})
        statements.append({"Effect": "Deny", "Action": ["obs:*:*"],
                           "Resource": [r for b in self.exchange_buckets()
                                        for r in ("obs:*:*:bucket:%s" % b, "obs:*:*:object:%s/*" % b)]})
        return {"Version": "1.1", "Statement": statements}

    def _bucket_pair(self, alias: str, pair: dict) -> bool:
        """True when `pair` is the lab key of the bucket tenant: that key reaches both exchange buckets, so no lease
        is ever minted from it (finding 1 of the review of 2026-10-10)."""
        tenant = self.settings.get("bucket_tenant")
        if not tenant:
            return False
        if alias == tenant:
            return True
        with self.lock:
            bucket = (self.tenants.get(tenant) or {}).get("roles", {}).get("lab") or {}
        return bool(bucket.get("ak")) and bucket.get("ak") == pair.get("ak")

    def _lease(self, req: dict, uid: int, caller=_NOT_ASKED) -> dict:
        """A temporary AK/SK and security token of the tenant's lab key (Variant B of DESIGN-terraform.md): for a
        session only from the folder of an active project of the kind project that the owner granted (P0), for the
        owner for any project; never from the lab key of the bucket tenant; 15 to 60 minutes; the policy of
        lease_policy for the project. The answer carries the key: the session reads it, by design, for at most an
        hour."""
        from awb.tcp import cloud

        alias, project = req.get("tenant"), req.get("project") or ""
        minutes = req.get("minutes")
        if not (isinstance(minutes, int) and not isinstance(minutes, bool) and
                LEASE_MINUTES[0] <= minutes <= LEASE_MINUTES[1]):
            raise Refused("a lease lasts 15 to 60 minutes")
        self._no_grant(alias, uid)
        with self.lock:
            if not self.tenants:
                raise Refused("the key service is locked: the owner runs awb keys unlock")
            tenant = self.tenants.get(alias) if isinstance(alias, str) else None
        if tenant is None:
            raise Refused("the key service holds no tenant of that alias")
        if self._readonly(alias) is not None:
            raise Refused(readonly.LEASE_LINE % alias)
        pair = tenant.get("roles", {}).get("lab")
        if not pair:
            raise Refused("the tenant has no lab key")
        if self._bucket_pair(alias, pair):
            raise Refused("%s holds the exchange buckets: its lab key gives no lease" % alias)
        if uid != os.getuid():
            from awb import projects as _projects

            if uid == self._console_uid():
                raise Refused("the console takes no lease")
            if caller is not _NOT_ASKED and caller != project:
                # K4: a lease reaches the OBS buckets of its project, so it is bound like a call
                raise self._unbound(project, caller, "a lease is for the folder of an active project")
            row = self._project_row(project)
            if row is None:
                raise Refused("a lease is for the folder of an active project")
            if not _projects.tenant_reach(row.kind) or not self._granted(project):
                raise Refused("%s has no grant of the owner: he runs awb projects kind %s project in his own "
                              "terminal" % (project, project))
            if self._customer_differs(row):
                from awb.tcp import xchg

                raise Refused(xchg.DIFFERS_LINE % project)
        regions = self._registered().get(alias)
        if not regions:
            raise Refused("the tenant is not registered (awb tenant add)")
        region = req.get("region") or regions[0]
        if region not in regions:
            raise Refused("the region is not one of the tenant's")
        left = self.keyed_left(alias, pair)
        if left:
            raise Refused(KEYED_LEASE_LINE % (alias, left))
        body = {"auth": {"identity": {"methods": ["token"], "token": {"duration_seconds": minutes * 60},
                                      "policy": self.lease_policy(project)}}}
        client = cloud.Client(obs.Keys(pair["ak"], pair["sk"]), region, endpoint=self.endpoint, label=alias,
                              timeout=60.0)
        try:
            r = client.request("POST", "iam", "/v3.0/OS-CREDENTIAL/securitytokens", body=body)
        except cloud.CloudError as err:
            self._log(uid, alias, "lab", "LEASE", "iam", region, err.status or 0, project)
            raise Refused("the lease failed: no answer from IAM") from None
        cred = (r.data or {}).get("credential") if isinstance(r.data, dict) else None
        if not r.ok or not isinstance(cred, dict) or not all(isinstance(cred.get(k), str) and cred.get(k)
                                                             for k in ("access", "secret", "securitytoken")):
            self._log(uid, alias, "lab", "LEASE", "iam", region, r.status, project)
            code = (r.data or {}).get("error", {}).get("code") if isinstance(r.data, dict) and isinstance(
                (r.data or {}).get("error"), dict) else None
            raise Refused("the lease failed: IAM answered HTTP %d%s" % (
                r.status, " %s" % code if isinstance(code, str) and re.match(r"^[A-Za-z0-9._]{1,30}\Z", code) else ""))
        with self.lock:
            self._keyed_load()
            self.leases[alias] = max(self.leases.get(alias, 0.0), time.time() + minutes * 60)
            self._keyed_save()
        self._log(uid, alias, "lab", "LEASE", "iam", region, "%d %s %dmin" % (r.status, cred["access"][:4], minutes),
                  project)
        return {"ok": True, "tenant": alias, "region": region, "minutes": minutes, "ak": cred["access"],
                "sk": cred["secret"], "token": cred["securitytoken"], "expires_at": cred.get("expires_at")}

    def lease_until(self, alias: str) -> float | None:
        """The end of a lease of the tenant that is still out, or None. The service notes every lease it gives, in
        memory and in the vault file beside the keyed servers, so a restart does not forget one."""
        with self.lock:
            self._keyed_load()
            until = self.leases.get(alias, 0.0)
        return until if until > time.time() else None

    def _keyed_file(self) -> Path | None:
        try:
            return Path(self.paths_fn().vault) / KEYED_FILE
        except Exception:
            return None

    def _keyed_load(self) -> None:
        """C-07: the noted servers from the vault file, once per process, so a restart does not forget a server
        that may still hold the key. Called under self.lock."""
        if self._keyed_read:
            return
        self._keyed_read = True
        path = self._keyed_file()
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path is not None else {}
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        given = data.get(LEASES_KEY)
        for alias, until in (given.items() if isinstance(given, dict) else ()):
            if isinstance(alias, str) and isinstance(until, (int, float)) and not isinstance(until, bool):
                self.leases[alias] = max(self.leases.get(alias, 0.0), float(until))
        for alias, rows in data.items():
            if not isinstance(alias, str) or not isinstance(rows, list):
                continue
            have = self.keyed.setdefault(alias, [])
            for rec in rows:
                if (isinstance(rec, dict) and isinstance(rec.get("region"), str) and isinstance(rec.get("name"), str)
                        and isinstance(rec.get("ids"), list) and rec not in have):
                    have.append({"region": rec["region"], "name": rec["name"],
                                 "ids": [i for i in rec["ids"] if isinstance(i, str) and _SERVER_ID_RE.match(i)],
                                 "job": rec.get("job") if isinstance(rec.get("job"), str) else "",
                                 "volumes": [v for v in rec.get("volumes") or () if isinstance(v, str)
                                             and _SERVER_ID_RE.match(v)]})

    def _keyed_save(self) -> None:
        """The noted servers into the vault file (tmp plus rename). Called under self.lock; a failure keeps the
        list in memory."""
        path = self._keyed_file()
        if path is None or not path.parent.is_dir():
            return
        tmp = path.with_name(".%s.%d.tmp" % (path.name, os.getpid()))
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                rows: dict = {a: r for a, r in self.keyed.items() if r}
                live = {a: t for a, t in self.leases.items() if t > time.time()}
                if live:
                    rows[LEASES_KEY] = live
                json.dump(rows, fh)
            os.replace(tmp, path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def note_keyed(self, alias: str, region: str, body, data, status: int | None = None) -> None:
        """F2: a server create whose user data carries the key of the tenant is noted by its name and the ids of its
        answer (none when the answer was lost), so that no lease of the tenant reads the key back while it lives.
        C-07: only a create that may have happened is noted: 2xx, a 5xx or no answer (`status` None or 0); a refused
        one (1xx, 3xx, 4xx) made nothing. The list is kept in the vault file too."""
        if status and not (200 <= status < 300 or status >= 500):
            return
        server = body.get("server") if isinstance(body, dict) else None
        name = server.get("name") if isinstance(server, dict) else None
        ids = data.get("serverIds") if isinstance(data, dict) else None
        ids = [i for i in ids if isinstance(i, str) and _SERVER_ID_RE.match(i)] if isinstance(ids, list) else []
        # G1: a v1 create answers a job and no ids; the job names the server later (_keyed_gone)
        job = data.get("job_id") if isinstance(data, dict) else None
        with self.lock:
            self._keyed_load()
            rec = {"region": region, "name": name if isinstance(name, str) else "", "ids": ids,
                   "job": job if isinstance(job, str) and _JOB_ID_RE.match(job) else ""}
            self.keyed.setdefault(alias, []).append(rec)
            # the age of the record counts from this create (KEYED_UNKNOWN_SECONDS), never from an older record
            self.__dict__.setdefault("_keyed_first", {})[(region, rec["name"], rec["job"], id(rec))] = time.time()
            self._keyed_save()

    def _bucket_tenant_named(self, alias) -> bool:
        """S1: the tenant of `bucket_tenant` (both exchange buckets) never gets a server with its key in user data."""
        from awb import tenantname

        held = self.settings.get("bucket_tenant")
        return isinstance(held, str) and bool(held) and alias in {held, tenantname.twin(held)}

    def keyed_refusal(self, alias: str, method: str, service: str, path: str, query, body, read) -> str | None:
        """S1 of the review REVIEW-SQLBACKUP-F5 (the interim guard): while a server with the tenant key in its user
        data lives, no call of a session may reach that key through the server. A call that names the server (in
        its path, query or body) is refused unless it is the GET of the server, its delete (the batch delete or a
        DELETE of the server) or the attach or detach of another volume (the disk reader takes the volume of a
        stopped server); a call other than a GET that names its system volume is refused (a snapshot, a backup, an
        image, an attach elsewhere). A server whose id or system volume is not known yet holds back every call
        other than a read to ECS, EVS, IMS and the backup services of the tenant, the batch delete and a server
        create excepted.
        `read(region, path, query) -> (status, data)` reads with the key of the call. None when the call may go."""
        with self.lock:
            # the vault file is read at start (Service.start) and by a lease; a call reads what is in memory
            held = list(self.keyed.get(alias, ()))
        if not held:
            return None
        self._keyed_mark_delete(held, method, service, path, body)
        ids, vols, unknown, gone = set(), set(), False, []
        for rec in held:
            self._keyed_resolve(rec, read)
            if rec.get("gone"):
                # tcp-bytg 2026-11-30-8: a keyed server deleted in the run no longer holds back the writes
                gone.append(rec)
                continue
            ids |= set(rec.get("ids") or ())
            vols |= set(rec.get("volumes") or ())
            unknown = unknown or not rec.get("ids") or not rec.get("volumes")
        if gone:
            with self.lock:
                self.keyed[alias] = [r for r in self.keyed.get(alias, []) if not any(r is g for g in gone)]
                first = self.__dict__.get("_keyed_first") or {}
                for key in [k for k in first if any(k[3] == id(g) for g in gone)]:
                    first.pop(key, None)
                self._keyed_save()
        text = "%s %s %s" % (path, json.dumps(query or {}, sort_keys=True), json.dumps(body, sort_keys=True))
        named = sorted(i for i in ids if i in text)
        named_vols = sorted(v for v in vols if v in text)
        batch = (method == "POST" and service == "ecs" and re.fullmatch(r"/v1(?:\.1)?/[^/]+/cloudservers/delete",
                                                                         path or "") is not None)
        if batch:
            return None
        reads = method in ("GET", "HEAD")
        if named:
            sid = named[0]
            own = re.fullmatch(r"/v[0-9.]+/[^/]+/(?:cloudservers|servers)/%s" % re.escape(sid), path or "")
            attach = re.fullmatch(r"/v1(?:\.1)?/[^/]+/cloudservers/%s/attachvolume" % re.escape(sid), path or "")
            detach = re.fullmatch(r"/v1(?:\.1)?/[^/]+/cloudservers/%s/detachvolume/([0-9a-f-]{36})" % re.escape(sid),
                                  path or "")
            if own and method in ("GET", "DELETE") and not named_vols:
                return None
            console = re.fullmatch(r"/v2(?:\.1)?/[^/]+/servers/%s/action" % re.escape(sid), path or "")
            if (console and method == "POST" and isinstance(body, dict) and set(body) == {"os-getConsoleOutput"}
                    and not named_vols and self._customer_tenant(alias)):
                # the owner's word of 2026-11-30 (tcp-bytg 2026-11-30-5): the console output of a keyed server is
                # read while it lives on a customer tenant (its key is the narrow helper key); it holds no disk content and
                # every answer masks that key. A test tenant keeps the refusal of S1
                return None
            if attach and method == "POST" and not named_vols:
                return None
            if detach and method == "DELETE" and detach.group(1) not in vols:
                return None
            return KEYED_SERVER_LINE % (sid, alias)
        if named_vols and not reads:
            return KEYED_VOLUME_LINE % (named_vols[0], alias)
        create = method == "POST" and service == "ecs" and _SERVER_CREATE_RE.match(path or "") is not None
        if unknown and not reads and not create and service in KEYED_GUARDED_SERVICES:
            if self._console_of_another(held, method, service, path, body, read):
                return None
            return KEYED_UNKNOWN_LINE % alias + KEYED_UNKNOWN_MORE % (KEYED_UNKNOWN_SECONDS // 60)
        return None

    @staticmethod
    def _console_of_another(held, method, service, path, body, read) -> bool:
        """Ask 2026-11-30-tcp-xjg4-2: the console output of a server is a read sent as a POST. While a keyed server
        is not identified it is served for a server that a read proves to be another one: it answers and its name
        is not the name (or the name with the suffix the platform adds) of any record still without an id."""
        m = re.fullmatch(r"/v2(?:\.1)?/[^/]+/servers/([0-9a-f-]{36})/action", path or "")
        if not (m and method == "POST" and service == "ecs" and isinstance(body, dict)
                and set(body) == {"os-getConsoleOutput"}):
            return False
        waiting = [rec for rec in held if not rec.get("gone") and not rec.get("ids")]
        if any(not rec.get("name") for rec in waiting):
            return False
        try:
            regions = {rec["region"] for rec in held} or {None}
            for region in regions:
                st, data = read(region, "/v1/{project_id}/cloudservers/%s" % m.group(1), None)
                server = data.get("server") if 200 <= st < 300 and isinstance(data, dict) else None
                name = server.get("name") if isinstance(server, dict) else None
                if isinstance(name, str) and name:
                    return not any(name.startswith(rec["name"]) for rec in waiting)
        except Exception:
            return False
        return False

    def keyed_deleted(self, alias: str, method: str, service: str, path: str, body) -> None:
        """The end of a lab run deleted a server (awb/tcp/labadmin.py `_end`): a noted server among them is marked
        like a delete of the session, so its 404 drops the record at the next call (ask 2026-11-30-tcp-xjg4-2)."""
        with self.lock:
            self._keyed_mark_delete(self.keyed.get(alias, []), method, service, path, body)

    @staticmethod
    def _keyed_mark_delete(held, method, service, path, body) -> None:
        """A delete of a noted server (the batch delete or a DELETE of the server) marks its record: after it, a
        404 of that server means it is gone (_keyed_resolve). Before a delete a 404 may be a server not listed yet."""
        if service != "ecs":
            return
        named = set()
        if method == "POST" and re.fullmatch(r"/v1(?:\.1)?/[^/]+/cloudservers/delete", path or ""):
            rows = body.get("servers") if isinstance(body, dict) else None
            named = {r.get("id") for r in rows if isinstance(r, dict)} if isinstance(rows, list) else set()
        elif method == "DELETE":
            m = re.fullmatch(r"/v[0-9.]+/[^/]+/(?:cloudservers|servers)/([0-9a-f-]{36})", path or "")
            named = {m.group(1)} if m else set()
        for rec in held:
            if named & set(rec.get("ids") or ()):
                rec["deleting"] = True

    def _customer_tenant(self, alias: str) -> bool:
        """A customer tenant: a read-only tenant of keys.conf that is no lab tenant (labadmin._is_customer)."""
        from awb.tcp import labadmin

        return labadmin._is_customer(self, alias)

    def _keyed_resolve(self, rec: dict, read) -> None:
        """The ids of a noted server (from its create job, else by its name) and its system volume (bootIndex 0),
        read once and kept in the record; a read that fails leaves them for the next call."""
        # the first time this process saw the record, kept beside it (the record and its file keep their form)
        first = self.__dict__.setdefault("_keyed_first", {})
        at = first.setdefault((rec.get("region"), rec.get("name"), rec.get("job") or "", id(rec)), time.time())
        old = time.time() - at > KEYED_UNKNOWN_SECONDS
        listed_none = False
        try:
            if not rec.get("ids") and rec.get("job"):
                st, data = read(rec["region"], "/v1/{project_id}/jobs/%s" % rec["job"], None)
                if 200 <= st < 300:
                    rec["ids"] = _job_servers(data)
            if not rec.get("ids") and rec.get("name"):
                st, data = read(rec["region"], "/v1/{project_id}/cloudservers/detail", {"name": rec["name"]})
                rows = data.get("servers") if 200 <= st < 300 and isinstance(data, dict) else None
                if isinstance(rows, list):
                    rec["ids"] = [r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)
                                  and _SERVER_ID_RE.match(r["id"]) and str(r.get("name") or "").startswith(rec["name"])]
                    listed_none = not rec["ids"]
            if rec.get("ids") and not rec.get("volumes"):
                found = []
                dead = missing = 0
                for sid in rec["ids"]:
                    st, data = read(rec["region"], "/v1/{project_id}/cloudservers/%s" % sid, None)
                    server = data.get("server") if 200 <= st < 300 and isinstance(data, dict) else None
                    missing += st == 404
                    if (st == 404 and rec.get("deleting")) or (isinstance(server, dict)
                                                                and server.get("status") == "DELETED"):
                        dead += 1
                        continue
                    rows = server.get("os-extended-volumes:volumes_attached") if isinstance(server, dict) else None
                    for row in rows if isinstance(rows, list) else ():
                        if (isinstance(row, dict) and str(row.get("bootIndex")) == "0"
                                and isinstance(row.get("id"), str) and _SERVER_ID_RE.match(row["id"])):
                            found.append(row["id"])
                if found:
                    rec["volumes"] = found
                elif dead == len(rec["ids"]):
                    rec["gone"] = True
                elif old and missing == len(rec["ids"]):
                    rec["gone"] = True          # every id answers 404 for KEYED_UNKNOWN_SECONDS: deleted elsewhere
            elif old and listed_none and not rec.get("ids"):
                rec["gone"] = True              # no id, no job result and no server of the name: nothing was made
        except Exception:
            return

    def keyed_left(self, alias: str, pair: dict) -> int:
        """How many noted servers of the tenant may still hold the key in their user data; a read of the platform
        drops those that are gone (404 or DELETED)."""
        with self.lock:
            self._keyed_load()
            held = list(self.keyed.get(alias, ()))
        if not held:
            return 0
        gone = [rec for rec in held if self._keyed_gone(alias, pair, rec)]
        with self.lock:
            self.keyed[alias] = [r for r in self.keyed.get(alias, []) if not any(r is g for g in gone)]
            first = self.__dict__.get("_keyed_first") or {}
            for key in [k for k in first if any(k[3] == id(g) for g in gone)]:
                first.pop(key, None)
            if gone:
                self._keyed_save()
            return len(self.keyed[alias])

    def _keyed_gone(self, alias: str, pair: dict, rec: dict) -> bool:
        """True when the platform says the noted server is gone: by its ids, else by the ids its create job names
        (kept in the record), else by its name; no answer is no. G1 of the review of 2026-11-28: by name a server
        lives while any row starts with the noted name, because the platform adds a suffix (NAME-0001) to it."""
        from awb.tcp import cloud

        client = cloud.Client(obs.Keys(pair["ak"], pair["sk"]), rec["region"], endpoint=self.endpoint, label=alias,
                              timeout=30.0)
        try:
            if not rec["ids"] and rec.get("job"):
                r = client.request("GET", "ecs", "/v1/{project_id}/jobs/%s" % rec["job"])
                rec["ids"] = _job_servers(r.data) if r.ok else []
            for sid in rec["ids"]:
                r = client.request("GET", "ecs", "/v1/{project_id}/cloudservers/%s" % sid)
                row = r.data.get("server") if isinstance(r.data, dict) else None
                if not (r.status == 404 or (r.ok and isinstance(row, dict) and row.get("status") == "DELETED")):
                    return False
            if rec["ids"]:
                return True
            if not rec["name"]:
                return False
            r = client.request("GET", "ecs", "/v1/{project_id}/cloudservers/detail", query={"name": rec["name"]})
        except cloud.CloudError:
            return False
        rows = r.data.get("servers") if isinstance(r.data, dict) else None
        return r.ok and isinstance(rows, list) and not [s for s in rows if not isinstance(s, dict) or (
            str(s.get("name") or "").startswith(rec["name"]) and s.get("status") != "DELETED")]

    def _mask(self, answer: dict, tenant: dict, drawn: list[str] = ()) -> dict:
        # a server's user data never goes back: a script may hold the key of the tenant (with_user_data)
        if "text" in answer:
            answer = dict(answer, text=text_without_user_data(answer["text"]))
        answer = without_user_data(answer)
        text = json.dumps(answer, ensure_ascii=False)
        values = [v for pair in tenant.get("roles", {}).values() for v in pair.values()]
        values += list(tenant.get("secrets", {}).values()) + list(drawn)
        values += [v for k, v in (tenant.get("login") or {}).items() if k == "password"]
        values += [v for k, v in (tenant.get("write_login") or {}).items() if k == "password"]
        values += [v for k, v in (tenant.get("admin") or {}).items() if k == "password"]
        values += [v for k, v in (tenant.get("entra") or {}).items() if k == "client_secret"]
        values += [v for k, v in (tenant.get("oneclick") or {}).items() if k in ("token", "client_secret")]
        values += self.tokens.values() + self.lab.values() + self.graph_tokens.values()
        values += self.oneclick_tokens.values()
        for value in values:
            for form in _variants(value):
                text = text.replace(form, MASK)
        # the login names the service signs with, as plain values in any letter case (dev ask of 2026-12-10)
        text, _ = labsecrets.mask_names(text, login_names(tenant))
        if len(text) > MAX_ANSWER:
            return {"ok": True, "status": answer["status"], "data": None, "text": "the answer is too large"}
        return json.loads(text)

    def _log(self, uid, alias, role, method, service, region, status, project) -> None:
        try:
            folder = self.log_dir or (self.paths_fn().vault / "log")
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / ("cloud-%s.tsv" % datetime.now(timezone.utc).strftime("%Y-%m"))
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
            # the project only as a project code: a value the caller wrote never reaches the log
            project = project if isinstance(project, str) and _PROJECT_RE.fullmatch(project) else "-"
            fields = (_now(), uid, alias, role, method, service, region, status, project)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write("\t".join(re.sub(r"[\t\r\n]+", " ", str(x)) for x in fields) + "\n")
        except OSError:
            pass


def _plain_path(path) -> bool:
    """True for a plain path: the allowed characters, no `..`, no empty segment and no `.` segment. A server
    removes a `.` segment before it routes, so `/v1/{project_id}/cloudservers/.` would pass the {id} of a lab_writes
    triple and reach the collection."""
    if not isinstance(path, str) or not _PATH_RE.match(path) or ".." in path or "//" in path:
        return False
    return "." not in path.split("/")


def _old_lab_writes(settings: dict) -> bool:
    """True when the lab_writes line of the settings is the old service:path-prefix form (K9)."""
    from awb.tcp import xchg

    value = settings.get("lab_writes")
    return value is not None and xchg.lab_writes_parse(str(value)) is None and xchg.lab_writes_old_form(str(value))


def _write_key(alias: str) -> str:
    """The alias under which readonly.Tokens holds the tokens of a write login (TW), apart from the read login's."""
    return alias + "/write"


def _without_writes(tenants: dict, settings: dict) -> dict:
    """The tenants with the lab key and the secrets of every read-only tenant left out (RT): what the store holds
    beside its read key or login is never used. Its write credential stays only while the tenant is in write mode
    (TW) and no other tenant keeps one. An admin login stays only for a tenant of the lab_admin line (LR)."""
    from awb import tenantmode
    from awb.tcp import labadmin

    held = readonly.of_settings(settings)
    writing = set(tenantmode.of_settings(settings)) & set(held)
    out = {}
    for alias, t in tenants.items():
        if isinstance(t, dict) and (alias in held or "write_login" in t or "write" in (t.get("roles") or {})):
            # the helper key of a customer tenant stays only in write mode, like its write credential (2026-11-30)
            keep = (("read", "write", HELPER_ROLE) if alias in writing else ("read",) if alias in held
                    else tuple(ROLES))
            t = {k: v for k, v in t.items() if k != "write_login" or alias in writing}
            t["roles"] = {r: v for r, v in (t.get("roles") or {}).items() if r in keep}
            if alias in held and alias not in writing:
                # a customer tenant in write mode keeps its secrets: they fill only the user_data_text of a keyed
                # helper of a lab run (the owner's word of 2026-11-30, tcp-bytg ask 6)
                t["secrets"] = {}
        out[alias] = t
    from awb.tcp import graph

    entra = set(graph.of_settings(settings))
    out = {a: t for a, t in out.items() if not (isinstance(t, dict) and "entra" in t and a not in entra)}
    from awb.tcp import oneclick

    reads = set(oneclick.of_settings(settings))
    out = {a: t for a, t in out.items() if not (isinstance(t, dict) and "oneclick" in t and a not in reads)}
    return labadmin.only_allowed(out, settings, held)


def _hold(svc: Service, line: dict) -> None:
    """Put what the line carries into the new service (a stand-in child of the tests replaces it)."""
    with svc.lock:
        svc.tenants = line["tenants"]
        svc.settings = dict(line["settings"])
        svc.keyed = dict(line.get("keyed") or {})
        svc.leases = {a: float(t) for a, t in (line.get("leases") or {}).items()
                      if isinstance(a, str) and isinstance(t, (int, float)) and not isinstance(t, bool)}
        svc._keyed_read = False                  # the vault file adds what the line does not carry


def _take_over(fd: int, endpoint: str | None) -> Service | None:
    """The child's side of a reload (design 8.4): takes the two listening sockets and what the service before
    held, answers the summary and the digest over what it holds, starts accepting on go. None on a failure."""
    from awb import handover

    deadline = time.monotonic() + handover.HANDOVER_DEADLINE
    try:
        pair = handover._Pair(socket.socket(fileno=fd))
    except (OSError, ValueError):
        return None
    line = pair.read(deadline)
    svc: Service | None = None
    servers: dict = {}
    done = False
    try:
        if not line or not isinstance(line.get("tenants"), dict) or not isinstance(line.get("settings"), dict):
            pair.send({"ok": False, "error": "failed"})
            return None
        try:
            servers = {True: handover._inherited(line.get("admin_fd")), False: handover._inherited(line.get("call_fd"))}
            svc = Service(Path(line["admin_path"]), Path(line["call_path"]), endpoint=endpoint)
        except (OSError, ValueError, TypeError, KeyError):
            pair.send({"ok": False, "error": "failed"})
            return None
        svc.start(inherited=servers, accept=False)
        _hold(svc, line)
        with svc.lock:
            digest = _digest(svc.tenants, svc.settings)
        if not pair.send({"ok": True, "pid": os.getpid(), "release": handover.release_path(),
                          "tenants": svc._summary(), "digest": digest}):
            return None
        digest = None
        if pair.read(deadline) != {"go": True}:
            return None
        svc.accept_now()
        if not pair.send({"serving": True}):
            return None
        done = True
    finally:
        line = None
        if not done:
            if svc is not None:
                svc.stopping.set()
                svc._close_servers(unlink=False)
            else:
                for srv in servers.values():
                    srv.close()
            pair.close()
    pair.wait_end(deadline)
    pair.close()
    handover.sd_notify("READY=1")
    return svc


# --------------------------------------------------------------------------- clients


def call_socket() -> Path:
    return Path(os.environ.get(CALL_SOCKET_ENV) or DEFAULT_CALL_SOCKET)


def admin_socket() -> Path:
    env = os.environ.get(ADMIN_SOCKET_ENV)
    return Path(env) if env else config.paths().vault / "keys-admin.sock"


def own_token(start: Path | None = None) -> str | None:
    """K4: the key token of the project folder this process works in (at or above `start`, default the working
    folder); None outside a project folder. The work user writes one into a project folder that has none yet (a
    project spawned before the token); the owner's next grant of the project records it."""
    from awb import projects

    try:
        folder = config.scope_root(Path(os.path.abspath(start or Path.cwd())))
        if folder is None:
            return None
        token = projects.read_key_token(folder)
        if token is None and config.is_work_user() and not os.path.lexists(folder / projects.BIND_FILE):
            token = projects.write_key_token(folder)
        return token
    except (OSError, ValueError):
        return None


def request(sock: Path, obj: dict, timeout: float = CALL_TIMEOUT + 10, *, upload: Path | None = None,
            download: Path | None = None) -> dict:
    """One request. `upload` sends a file's bytes after the request line (a put); `download` receives the bytes
    that follow an answer carrying a length (a get). A call, a lease, a doc_get, a projects and an exchange op carry
    the key token of the project folder this process works in (K4, F3 and F8 of the review of 2026-11-26)."""
    if isinstance(obj, dict) and obj.get("op") in ("call", "lease", "doc_get", "projects", "lab_call", "lab_run",
                                                   "obs", "take_owner", "take_lab", "inbox_find") \
            and "token" not in obj:
        token = own_token()
        if token is not None:
            obj = dict(obj, token=token)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(str(sock))
        if upload is not None:
            obj = dict(obj, length=Path(upload).stat().st_size)
        try:
            s.sendall(json.dumps(obj).encode("utf-8") + b"\n")
        except (BrokenPipeError, ConnectionResetError):
            upload = None   # the service answered before it read the request (busy): its answer is waiting
        if upload is not None:
            try:
                with open(upload, "rb") as fh:
                    while True:
                        chunk = fh.read(1 << 16)
                        if not chunk:
                            break
                        s.sendall(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass        # the service refused before the bytes were all sent: its answer is waiting
        buf = bytearray()
        while b"\n" not in buf:
            chunk = s.recv(1 << 16)
            if not chunk:
                break
            buf += chunk
            if len(buf) > MAX_ANSWER + 4096 and b"\n" not in buf:
                raise KeysError("the answer of the key service is too large")
        head, _, rest = bytes(buf).partition(b"\n")
        try:
            answer = json.loads(head)
        except ValueError:
            raise KeysError("the key service gave no readable answer") from None
        length = answer.get("length") if isinstance(answer, dict) else None
        if download is not None and isinstance(length, int):
            with open(download, "wb") as out:
                out.write(rest[:length])
                got = min(len(rest), length)
                while got < length:
                    chunk = s.recv(min(1 << 16, length - got))
                    if not chunk:
                        raise KeysError("the file from the key service ended early")
                    out.write(chunk)
                    got += len(chunk)
        return answer
    except (FileNotFoundError, ConnectionRefusedError):
        raise KeysError("the key service is not running") from None
    except PermissionError:
        raise KeysError("the key service refused this user") from None
    except (OSError, socket.timeout) as err:
        raise KeysError("no answer from the key service (%s)" % type(err).__name__) from None
    finally:
        s.close()


def send_mail(subject: str, message: str) -> str:
    """A mail through the SMN topic of keys.conf, sent by the key service's notify (the admin socket admits the
    owner's uid). Returns a word for the log: "sent", or "not sent" and why. The one mail client of the owner's
    processes: awb ui watch and the build runner (F1 step 7)."""
    try:
        answer = request(admin_socket(), {"op": "notify", "subject": subject, "message": message}, timeout=60)
    except KeysError as err:
        # `request` names the cause itself (not running, this user refused, no answer); it never carries a secret
        return "not sent: %s" % err
    except OSError:
        return "not sent: the key service is not reachable"
    if not answer.get("ok"):
        return "not sent: the key service refused (%s)" % ("deploy the notify operation" if answer.get("error")
                                                          == "unknown operation" else "refused")
    return "sent" if answer.get("sent") else "not sent: no notify_topic or no lab key of bucket_tenant"


def _store_files(alias: str, tenant: dict) -> dict[str, str]:
    """Stable field handles and their store entries; secret labels stay out of new status lines."""
    files = {}
    for role, pair in sorted(tenant.get("roles", {}).items()):
        for part in sorted(pair):
            suffix = part if role == "read" else "%s/%s" % (role, part)
            files["%s/%s" % (role, part)] = "%s/%s/%s" % (STORE_PREFIX, alias, suffix)
    for n, name in enumerate(sorted(tenant.get("secrets", {})), 1):
        files["secret-%d" % n] = "%s/%s/secret/%s" % (STORE_PREFIX, alias, name)
    for kind, prefix, suffix in (("admin", "awb/admin", ""), ("login", STORE_PREFIX, "login/"),
                                 ("write_login", STORE_PREFIX, "write/login/")):
        for part in sorted(tenant.get(kind, {})):
            files["%s/%s" % (kind, part)] = "%s/%s/%s%s" % (prefix, alias, suffix, part)
    if tenant.get("entra"):
        from awb.tcp import graph

        files.update(graph.store_files(alias))
    if tenant.get("oneclick"):
        from awb.tcp import oneclick

        files.update(oneclick.store_files(alias, tenant["oneclick"]))
    return files


def unlock(sock: Path | None = None, entries: list[str] | None = None, reader=pass_reader,
           settings: dict | None = None, admin_reader=None, alias: str | None = None, entra_reader=None,
           oneclick_reader=None) -> dict:
    """Load every tenant of the password store into the service. Returns the summary (aliases, roles, secret
    names). The admin login of each tenant of the lab_admin line (LR) comes from awb/admin/<alias>/domain, user and
    password; `admin_reader` takes the entry below awb/admin. The client credential of each Entra test directory of
    the entra_test line comes from awb/entra/<alias>/tenant_id, client_id and client_secret; `entra_reader` takes the
    entry below awb/entra. The credential of each oneclick instance of the oneclick_read line comes from
    awb/oneclick/<alias>/base_url and token (or client_id and client_secret); `oneclick_reader` takes the entry below
    awb/oneclick. With `alias`, replace only that tenant."""
    from awb.tcp import labadmin, xchg

    settings = xchg.read_settings() if settings is None else settings
    aliases = labadmin.of_settings(settings)
    if alias is not None and alias not in aliases:
        raise KeysError("the alias needs lab_admin in keys.conf: awb keys unlock")
    entries = store_entries() if entries is None else entries
    if alias is not None:
        entries = [e for e in entries if e.split("/", 1)[0] == alias]
        aliases = [alias]
    times = {}

    def tracked(entry, prefix, read):
        # Capture before reading: a concurrent edit must never look loaded when it was not read.
        full = "%s/%s" % (prefix, entry)
        try:
            times[full] = (store_root() / (full + ".gpg")).stat().st_mtime_ns
        except OSError:
            pass
        return read(entry)

    tenants = collect(entries, lambda e: tracked(e, STORE_PREFIX, reader))
    if aliases:
        try:
            read_admin = admin_reader or (lambda e: pass_reader(e, labadmin.ADMIN_PREFIX))
            logins = labadmin.load_logins(aliases, lambda e: tracked(e, labadmin.ADMIN_PREFIX, read_admin))
        except labadmin.LabAdminError as err:
            raise KeysError(str(err)) from None
        for name, login in logins.items():
            tenants.setdefault(name, {"roles": {}, "secrets": {}})["admin"] = login
    from awb.tcp import graph

    entra = graph.of_settings(settings) if alias is None else []
    if entra:
        read_entra = entra_reader or (lambda e: pass_reader(e, graph.STORE_PREFIX))
        try:
            creds = graph.load_creds(entra, lambda e: tracked(e, graph.STORE_PREFIX, read_entra))
        except graph.GraphError as err:
            raise KeysError(str(err)) from None
        for name, cred in creds.items():
            if name in tenants:
                raise KeysError("%s is an Entra test directory and a tenant at once" % name)
            tenants[name] = {"roles": {}, "secrets": {}, "entra": cred}
    from awb.tcp import oneclick

    reads = oneclick.of_settings(settings) if alias is None else []
    if reads:
        read_oneclick = oneclick_reader or (lambda e: pass_reader(e, oneclick.STORE_PREFIX))
        try:
            creds = oneclick.load_creds(reads, lambda e: tracked(e, oneclick.STORE_PREFIX, read_oneclick))
        except oneclick.OneclickError as err:
            raise KeysError(str(err)) from None
        for name, cred in creds.items():
            if name in tenants:
                raise KeysError("%s is a oneclick instance and a tenant at once" % name)
            tenants[name] = {"roles": {}, "secrets": {}, "oneclick": cred}
    if not tenants:
        raise KeysError("the password store holds nothing under awb/tenant")
    for name, tenant in tenants.items():
        stamps = {e: times[e] for e in _store_files(name, tenant).values() if e in times}
        if stamps:
            tenant["store_times"] = stamps
    answer = request(sock or admin_socket(), {"op": "load_alias" if alias is not None else "load",
                     "tenant": alias, "tenants": tenants, "settings": settings},
                     timeout=30)
    if not answer.get("ok"):
        raise KeysError("the key service refused the load: %s" % answer.get("error"))
    return answer["tenants"]


# --------------------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb keys", description="The key service: keys and secrets of the test tenants.")
    import argparse

    sub = ap.add_subparsers(dest="command")
    s = sub.add_parser("serve", help="run the service (systemd, as the owner)")
    s.add_argument("--takeover", type=int, default=None, metavar="FD", help=argparse.SUPPRESS)
    sub.add_parser("unlock", help="load the keys and secrets from the password store (owner)")
    sub.add_parser("lock", help="forget every key and secret (owner)")
    sub.add_parser("reload", help="hand the service to a new process of the installed code, keys kept (owner)")
    s = sub.add_parser("lab-writes", help="print the lab_writes line of keys.conf for the recipes (owner)")
    s.add_argument("--from-recipes", action="store_true", required=True,
                   help="the union of the write calls of every recipe and of the recheck watch")
    sub.add_parser("status", help="the tenants, roles and secrets; store files newer than loaded, without a login")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    if not args.command:
        ap.print_help()
        return 2
    try:
        if args.command == "serve":
            if config.is_work_user():
                print("awb keys: the service runs as the owner", file=sys.stderr)
                return 2
            from awb import handover

            handover.no_dump()
            endpoint = os.environ.get("AWB_CLOUD_ENDPOINT") or None
            if args.takeover is not None:
                svc = _take_over(args.takeover, endpoint)
                if svc is None:
                    return 1
            else:
                svc = Service(admin_socket(), call_socket(), endpoint=endpoint)
                svc.start()
                handover.sd_notify("READY=1")
            svc.serve_forever()
            return 0
        if args.command in ("unlock", "lock", "reload") and config.is_work_user():
            print("awb keys: %s is for the owner" % args.command, file=sys.stderr)
            return 2
        if args.command == "unlock":
            summary = unlock()
            _print_summary(summary)
            from awb.tcp import xchg

            value = xchg.read_settings().get("lab_writes")
            if value is not None and _old_lab_writes({"lab_writes": value}):
                print(LAB_WRITES_OLD_LINE)
            elif value is not None:
                print("lab_writes: %d triples" % len(xchg.lab_writes_parse(value) or []))
            else:
                print("lab_writes: no line, the lab key signs no write (awb keys lab-writes --from-recipes)")
            from awb.tcp import labadmin

            admins = sorted(a for a, t in summary.items() if t.get("admin"))
            none = "no line, no lab run (lab_admin = %s)" % " ".join(labadmin.ALLOWED)
            print("lab_admin: %s" % ("admin logins of %s, lab runs on them (awb lab run)" % ", ".join(admins)
                                     if admins else none))
            entra = sorted(a for a, t in summary.items() if t.get("entra"))
            print("entra_test: %s" % ("client credentials of %s, Graph calls on them (awb cloud call GET graph ...)"
                                      % ", ".join(entra) if entra else "no line, no Graph call"))
            reads = sorted(a for a, t in summary.items() if t.get("oneclick"))
            print("oneclick_read: %s" % ("credentials of %s, reads for tcp-6edq (awb cloud call GET oneclick ...)"
                                         % ", ".join(reads) if reads else "no line, no oneclick call"))
            return 0
        if args.command == "lab-writes":
            # a child process and no import: lab.py and recheckwatch.py belong to no unit, so a change of them must
            # not restart this service and with it forget the keys
            import subprocess

            done = subprocess.run([sys.executable, "-m", "awb.tcp.labwrites"], capture_output=True, text=True)
            sys.stdout.write(done.stdout)
            sys.stderr.write(done.stderr)
            return done.returncode
        if args.command == "reload":
            from awb import handover

            answer = request(admin_socket(), {"op": "reload"}, timeout=handover.RELOAD_CLIENT_TIMEOUT)
            if not answer.get("ok"):
                detail = answer.get("detail")
                print("awb keys: %s%s" % (answer.get("error"), ": %s" % detail if isinstance(detail, str) else ""),
                      file=sys.stderr)
                return 2
            release = answer.get("release")
            print("keys %s, pid %s, release %s" % (", ".join(sorted(answer.get("tenants") or {})) or "locked",
                                                    answer.get("pid"), os.path.basename(release)
                                                    if isinstance(release, str) else "unknown"))
            return 0
        if args.command == "lock":
            answer = request(admin_socket(), {"op": "lock"}, timeout=10)
            print("locked" if answer.get("ok") else "awb keys: %s" % answer.get("error"))
            return 0 if answer.get("ok") else 1
        answer = request(call_socket(), {"op": "tenants"}, timeout=10)
        if not answer.get("ok"):
            print("awb keys: %s" % answer.get("error"), file=sys.stderr)
            return 1
        if not answer["tenants"]:
            print("locked: the owner runs awb keys unlock")
            return 1
        _print_summary(answer["tenants"])
        if not config.is_work_user():
            _print_freshness(answer["tenants"])
        return 0
    except KeysError as err:
        print("awb keys: %s" % err, file=sys.stderr)
        return 2


def _print_freshness(tenants: dict) -> None:
    for alias, tenant in sorted(tenants.items()):
        # Summary fields contain no credential values. Rebuild only the field handles.
        shape = {"roles": {r: {"ak": None, "sk": None} for r in tenant["roles"]},
                 "secrets": dict.fromkeys(tenant["secrets"])}
        if tenant.get("entra"):
            shape["entra"] = True
        if tenant.get("oneclick"):
            shape["oneclick"] = {"client_secret": None} if tenant["oneclick"] == "client" else {"token": None}
        for kind, present in (("admin", tenant.get("admin")), ("login", tenant.get("auth") == "login"),
                              ("write_login", tenant.get("write") == "login")):
            if present:
                shape[kind] = dict.fromkeys(("domain", "user", "password"))
        for handle, entry in _store_files(alias, shape).items():
            loaded = tenant.get("store_times", {}).get(entry)
            try:
                current = (store_root() / (entry + ".gpg")).stat().st_mtime_ns
            except OSError:
                state = "store file unavailable"
            else:
                state = "load time unknown" if loaded is None else (
                    "store newer than loaded" if current > loaded else "loaded")
            print("%s  %s: %s" % (alias, handle, state))


def _no_grant_alias(alias) -> bool:
    from awb.tcp import labadmin

    return labadmin.no_grant(alias)


def _print_summary(tenants: dict) -> None:
    for alias, t in sorted(tenants.items()):
        regions = ", ".join(t.get("regions", [])) if t.get("regions") is not None else ""
        kind = "  kind: readonly (%s)" % t.get("auth") if t.get("kind") == "readonly" else ""
        kind += "  mode: write (%s)" % (t.get("write") or "no write credential") if t.get("mode") == "write" else ""
        kind += "  admin login: lab runs" if t.get("admin") else ""
        kind += "  Entra test directory: graph calls" if t.get("entra") else ""
        kind += "  oneclick instance: oneclick reads" if t.get("oneclick") else ""
        kind += "  out of the project grants" if _no_grant_alias(alias) else ""
        print("%-12s keys: %-10s secrets: %s%s%s" % (alias, ", ".join(t["roles"]) or "-",
                                                     ", ".join(t["secrets"]) or "-",
                                                     "  regions: %s" % regions if regions else "", kind))


if __name__ == "__main__":
    sys.exit(main())
