"""`awb tenant sqlserver ALIAS [--yes]`: the user, the key and the bucket of the SQL Server tests on a lab tenant
(dev ask 2026-11-28-tcp-j5sy-1, S1 of REVIEW-SQLBACKUP-F5, the owner's word of 2026-11-28).

The recipe `sql-backup-obs` puts a SQL Server backup into OBS with BACKUP TO URL, so a key has to sit in a server the
session made. That key is never the lab key of the tenant: it is the key of one IAM user made for that alone.

    user    awb-sqlserver, programmatic access only (no console login), in no group, no IAM policy
    key     one permanent AK/SK of it, written to awb/tenant/ALIAS/sqlserver/ak|sk through `pass insert -m`
            (standard input), then `awb keys unlock` so the key service holds it (role sqlserver)
    bucket  awb-sqlserver-lab in the region (default eu-de), private, tags awb-project=shared and
            awb-expiry=2099-12-31, a lifecycle rule that expires every object after 14 days and a bucket policy
            that lets awb-sqlserver put, get, list and delete objects of this bucket and nothing else

Owner side only: it reads the admin login of the tenant from the password store (`awb/admin/ALIAS/...`, as
`awb tenant setup`) and writes the key into the store; refused for the work user. Without `--yes` it is a dry run:
it logs in, reads what is there and prints what it would make, changing nothing. With `--yes` it makes what is
missing and sets what differs; a second run says nothing to do. OBS is called with a temporary key of the admin
token (15 minutes, never kept). It prints names and states, never a key, a secret or an id in full. It deletes
nothing: a user of that name in a group, a key in the store the user does not own or a bucket of another owner stop
it with one line to fix by hand.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from typing import Callable

from awb import obs
from awb.tcp import sqlbackup
from awb.tcp.tenants import (ADMIN_PREFIX, TENANT_PREFIX, Iam, Store, TenantError, _key, _one, _token_domain)

USER = "awb-sqlserver"
BUCKET = sqlbackup.BUCKET
ROLE = sqlbackup.FILL_ROLE
EXPIRE_DAYS = 14
TAGS = {"awb-project": "shared", "awb-expiry": "2099-12-31"}
ACTIONS = ("PutObject", "GetObject", "DeleteObject", "ListBucket", "AbortMultipartUpload",
           "ListMultipartUploadParts", "ListBucketMultipartUploads")
"""What the bucket policy gives awb-sqlserver: the objects of the bucket (a backup goes up in parts) and its list."""
_TAG_RE = re.compile(r"<Tag>\s*<Key>([^<]*)</Key>\s*<Value>([^<]*)</Value>\s*</Tag>")


def policy(domain_id: str, user_id: str) -> dict:
    """The bucket policy: awb-sqlserver may use the objects of BUCKET and list it, nobody else gets anything."""
    return {"Statement": [{"Sid": "awb-sqlserver-objects", "Effect": "Allow",
                           "Principal": {"ID": ["domain/%s:user/%s" % (domain_id, user_id)]},
                           "Action": list(ACTIONS), "Resource": [BUCKET, BUCKET + "/*"]}]}


def tagging_xml() -> bytes:
    tags = "".join("<Tag><Key>%s</Key><Value>%s</Value></Tag>" % kv for kv in sorted(TAGS.items()))
    return ("<Tagging><TagSet>%s</TagSet></Tagging>" % tags).encode()


def lifecycle_xml() -> bytes:
    return ("<LifecycleConfiguration><Rule><ID>awb-expire-%dd</ID><Prefix></Prefix><Status>Enabled</Status>"
            "<Expiration><Days>%d</Days></Expiration></Rule></LifecycleConfiguration>"
            % (EXPIRE_DAYS, EXPIRE_DAYS)).encode()


def _md5(data: bytes) -> str:
    return base64.b64encode(hashlib.md5(data).digest()).decode()


class Bucket:
    """The calls on BUCKET with a temporary key of the admin token. `client` is an obs.Client (a stand-in in the
    tests). Every answer of a read is (status, body); a write raises TenantError with the status and the code."""

    def __init__(self, client, token: str):
        self.client = client
        self.headers = {"x-obs-security-token": token} if token else {}

    def _call(self, method: str, sub: str = "", data: bytes | None = None, extra: dict | None = None,
              ok=(200, 204)) -> tuple[int, bytes]:
        headers = dict(self.headers, **(extra or {}))
        try:
            status, _h, body = self.client._send(method, "", sub=sub, data=data, headers=headers)
        except obs.OBSError as err:
            if err.status in ok:
                return err.status, b""
            raise TenantError("%s %s%s answered %s" % (method, BUCKET, "?" + sub if sub else "", err)) from None
        return status, body

    def exists(self) -> bool:
        return self._call("HEAD", ok=(200, 404))[0] == 200

    def read(self, sub: str) -> bytes | None:
        status, body = self._call("GET", sub, ok=(200, 404))
        return body if status == 200 else None

    def put(self, sub: str, data: bytes, content_type: str) -> None:
        self._call("PUT", sub, data, {"Content-Type": content_type, "Content-MD5": _md5(data)})

    def create(self, region: str) -> None:
        body = ("<CreateBucketConfiguration><Location>%s</Location></CreateBucketConfiguration>" % region).encode()
        self._call("PUT", "", body, {"Content-Type": "application/xml", "x-obs-acl": "private"})


def _tags_of(xml: bytes | None) -> dict:
    return dict(_TAG_RE.findall(xml.decode("utf-8", "replace"))) if xml else {}


def _expiry_of(xml: bytes | None) -> int | None:
    m = re.search(r"<Status>Enabled</Status>.*?<Days>(\d+)</Days>", xml.decode("utf-8", "replace"), re.S) \
        if xml else None
    return int(m.group(1)) if m else None


def _temporary(iam: Iam, token: str) -> tuple[str, str, str]:
    """A temporary AK/SK and security token of the admin token, 15 minutes, for the OBS calls of this run."""
    body = {"auth": {"identity": {"methods": ["token"], "token": {"id": token, "duration_seconds": 900}}}}
    _, data = iam.call("POST", "iam", "/v3.0/OS-CREDENTIAL/securitytokens", body, ok=(201,))
    cred = data.get("credential") or {}
    if not all(isinstance(cred.get(k), str) and cred.get(k) for k in ("access", "secret", "securitytoken")):
        raise TenantError("IAM gave no temporary key for the admin login")
    return cred["access"], cred["secret"], cred["securitytoken"]


def run(alias: str, *, yes: bool = False, region: str = "eu-de", store: Store | None = None,
        iam: Iam | None = None, bucket_client: Callable[[obs.Keys, str], object] | None = None,
        unlock: Callable[[], dict] | None = None) -> tuple[list[str], bool]:
    """Make or check the user, its key and the bucket. Returns the lines to print (never a value) and whether
    anything changed. Without `yes` nothing changes and every missing part is said as 'would ...'."""
    from awb import config

    if config.is_work_user():
        raise TenantError("the SQL Server key of a tenant is made on the owner side, in his own terminal")
    store = store or Store()
    iam = iam or Iam(region)
    admin = "%s/%s" % (ADMIN_PREFIX, alias)
    for part in ("domain", "user", "password"):
        if not store.has("%s/%s" % (admin, part)):
            raise TenantError("%s/%s is missing: awb tenant setup %s first" % (admin, part, alias))
    domain, user = store.show(admin + "/domain"), store.show(admin + "/user")
    password = store.show(admin + "/password")
    try:
        tok = iam.login(domain, user, password, None)
    finally:
        del password
    domain_id, _name = _token_domain(iam, tok, domain)
    done: list[str] = ["%s: %s" % (alias, "making what is missing" if yes else "a dry run, nothing is changed "
                                   "(the same command with --yes makes it)")]
    changed = False
    entry = "%s/%s/%s" % (TENANT_PREFIX, alias, ROLE)

    _, data = iam.call("GET", "iam", "/v3/users", query={"name": USER, "domain_id": domain_id})
    found = _one(data.get("users") or [], USER)
    if found:
        _, groups = iam.call("GET", "iam", "/v3/users/%s/groups" % found["id"])
        if groups.get("groups"):
            raise TenantError("%s is in a group, so it gets more than the bucket: take it out by hand" % USER)
        done.append("user %s: present, in no group" % USER)
    elif yes:
        _, data = iam.call("POST", "iam", "/v3/users", {"user": {
            "name": USER, "domain_id": domain_id, "enabled": True,
            "description": "Workbench SQL Server tests: objects of %s only, through its bucket policy" % BUCKET}})
        found, changed = data["user"], True
        iam.call("PUT", "iam", "/v3.0/OS-USER/users/%s" % found["id"], {"user": {"access_mode": "programmatic"}})
        done.append("user %s: created, programmatic access, no group" % USER)
    else:
        done.append("user %s: would be created, programmatic access, no group" % USER)

    if found and yes:
        changed |= _key(iam, store, found["id"], entry, "sqlserver key", done)
    elif found:
        has = store.has(entry + "/ak") and store.has(entry + "/sk")
        done.append("sqlserver key: %s" % ("in the store under %s" % entry if has else
                                           "would be created and written to %s" % entry))
    else:
        done.append("sqlserver key: would be created and written to %s" % entry)

    ak, sk, st = _temporary(iam, iam.token)
    make = bucket_client or (lambda keys, where: obs.Client(BUCKET, keys, where, endpoint=iam.endpoint))
    b = Bucket(make(obs.Keys(ak, sk, st), region), st)
    if b.exists():
        done.append("bucket %s: present" % BUCKET)
    elif yes:
        b.create(region)
        changed = True
        done.append("bucket %s: created in %s, private" % (BUCKET, region))
    else:
        done.append("bucket %s: would be created in %s, private" % (BUCKET, region))
    there = b.exists()
    wanted = [("tags", "tagging", tagging_xml(), lambda x: _tags_of(x) == TAGS),
              ("lifecycle", "lifecycle", lifecycle_xml(), lambda x: _expiry_of(x) == EXPIRE_DAYS)]
    if found:
        rule = json.dumps(policy(domain_id, found["id"]), sort_keys=True).encode()
        wanted.append(("policy", "policy", rule, lambda x: _same_policy(x, rule)))
    else:
        done.append("bucket policy: would give %s put, get, list and delete of objects" % USER)
    for what, sub, data, good in wanted:
        have = b.read(sub) if there else None
        if have is not None and good(have):
            done.append("bucket %s: as wanted" % what)
        elif yes:
            b.put(sub, data, "application/json" if sub == "policy" else "application/xml")
            changed = True
            done.append("bucket %s: set" % what)
        else:
            done.append("bucket %s: would be set" % what)
    if yes and changed:
        if unlock is None:
            raise TenantError("the key service needs the new key: awb keys unlock")
        unlock()
        done.append("key service: unlocked, %s carries the role %s" % (alias, ROLE))
    if not changed and yes:
        done.append("nothing to do: %s holds the SQL Server user, key and bucket" % alias)
    return done, changed


def _same_policy(have: bytes, want: bytes) -> bool:
    try:
        return json.loads(have) == json.loads(want)
    except ValueError:
        return False
