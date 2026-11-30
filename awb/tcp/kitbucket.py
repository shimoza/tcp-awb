"""The kit bucket of a customer tenant (D1 of presentations/migrate-veeam/DESIGN.md, the owner's word of 2026-11-30).

    awb tenant kit ALIAS BUCKET        owner side: BUCKET is the kit bucket of the customer tenant ALIAS
    awb tenant kit ALIAS --remove      owner side: ALIAS has no kit bucket any more
    awb tenant kit                     owner side: every kit bucket

A migration to a customer tenant needs tooling in a bucket of that tenant (the extract binary, the VirtIO msi, the
inject scripts) and a place where a helper writes its reports. A lab run deletes at its end what it put, so the owner
registers one bucket per customer tenant as its kit bucket, in `<vault>/kit-buckets.json` (mode 600). The bucket may
be written as its token `<bucket:CUST-XXXX:NAME>` when its name is registered (awb/handles.py).

What the key service does with it (awb/tcp/labobs.py, awb/tcp/labadmin.py), on that tenant in write mode only, for a
project the owner granted the tenant:

- `awb lab obs put|get --kit` moves an object under `kit/` or `reports/` of the kit bucket without a lab run. The job
  belongs to no run (`kit-<alias>`, its log `notes/lab-runs/kit-<alias>.log`), no run end stops it and nothing deletes
  the object: it outlives every run. The switch back to read-only stops a running job like any other.
- Any other key, and fetch or link, is refused. A lab obs job of a run on the kit bucket is refused (use --kit).
- A lab call of a run reaches the kit bucket with GET and HEAD only: no object delete, no bucket call, no policy or
  ACL call. The objects change only through `--kit`.

A test tenant takes no kit bucket: its runs make their own buckets. A missing file, one that does not parse or one
entry that is not well formed registers nothing (fail closed).
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import tempfile
from datetime import date
from pathlib import Path

from awb import codes, config, handles

NAME = "kit-buckets.json"
MAX_KITS = 100
PREFIXES = ("kit/", "reports/")
FIELDS = ("tenant", "bucket", "day")
_ALIAS_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}\Z")
_TEST_RE = re.compile(r"^(?:%s|%s)\Z" % (codes.TENANT, codes.TENANT_OLD))
_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]\Z")
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")
OWNER_LINE = "the kit bucket is the owner's: he runs awb tenant kit in his own terminal"


class KitError(Exception):
    """The kit bucket cannot be written; the text names the reason, never a value of the vault."""


def path(p: config.Paths) -> Path:
    return p.vault / NAME


def _bucket_ok(value) -> bool:
    return isinstance(value, str) and bool(_BUCKET_RE.match(value) or handles.TOKEN_RE.fullmatch(value))


def _well_formed(e) -> bool:
    return (isinstance(e, dict) and set(e) == set(FIELDS) and all(isinstance(e[k], str) for k in FIELDS)
            and bool(_ALIAS_RE.match(e["tenant"])) and not _TEST_RE.match(e["tenant"]) and _bucket_ok(e["bucket"])
            and bool(_DAY_RE.match(e["day"])))


def load(p: config.Paths) -> list[dict]:
    try:
        data = json.loads(path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list) or len(data) > MAX_KITS or not all(_well_formed(e) for e in data):
        return []
    if len({e["tenant"] for e in data}) != len(data):
        return []
    return [dict(e) for e in data]


def kit_of(p: config.Paths, alias) -> str | None:
    """The kit bucket of the tenant as the owner wrote it (a name or a token), or None."""
    return next((e["bucket"] for e in load(p) if e["tenant"] == alias), None)


def is_kit(p: config.Paths, alias, bucket, mask=handles.mask) -> bool:
    """True when the real bucket name `bucket` is the kit bucket of the tenant: the same name, or the name whose
    token (`mask`, the registered names of the vault) the owner wrote."""
    kit = kit_of(p, alias)
    if kit is None or not isinstance(bucket, str) or not _BUCKET_RE.match(bucket):
        return False
    if kit == bucket:
        return True
    return handles.TOKEN_RE.fullmatch(kit) is not None and mask(bucket) == kit


def key_ok(key) -> bool:
    return isinstance(key, str) and key.startswith(PREFIXES) and len(key) > max(len(x) for x in PREFIXES)


def _save(p: config.Paths, data: list[dict]) -> None:
    if config.is_work_user():
        raise KitError(OWNER_LINE)
    p.vault.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".kit-buckets.", dir=p.vault)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(sorted(data, key=lambda e: e["tenant"]), fh, sort_keys=True, indent=1)
            fh.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path(p))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


@contextlib.contextmanager
def _locked(p: config.Paths):
    if config.is_work_user():
        raise KitError(OWNER_LINE)
    p.vault.mkdir(parents=True, exist_ok=True)
    fd = os.open(p.vault / ".kit-buckets.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _load_for_write(p: config.Paths) -> list[dict]:
    data = load(p)
    if not data and path(p).exists():
        try:
            empty = json.loads(path(p).read_text(encoding="utf-8")) == []
        except (OSError, ValueError):
            empty = False
        if not empty:
            raise KitError("%s is broken and registers nothing: fix or remove it first" % NAME)
    return data


def _alias(alias) -> str:
    if not isinstance(alias, str) or not _ALIAS_RE.match(alias):
        raise KitError("a tenant alias reads like cust-1")
    if _TEST_RE.match(alias):
        raise KitError("a test tenant takes no kit bucket: its runs make their own buckets")
    return alias


def register(p: config.Paths, alias, bucket, day: str | None = None) -> bool:
    """Set the kit bucket of the tenant; False when it was that bucket already."""
    alias = _alias(alias)
    if not _bucket_ok(bucket):
        raise KitError("a bucket is 3 to 63 lowercase letters, digits, dots and dashes, or its token "
                       "<bucket:CUST-XXXX:NAME>")
    with _locked(p):
        data = _load_for_write(p)
        had = next((e for e in data if e["tenant"] == alias), None)
        if had is not None and had["bucket"] == bucket:
            return False
        data = [e for e in data if e["tenant"] != alias]
        if len(data) >= MAX_KITS:
            raise KitError("%d kit buckets is the most: remove one first" % MAX_KITS)
        data.append({"tenant": alias, "bucket": bucket, "day": day or date.today().isoformat()})
        _save(p, data)
    return True


def remove(p: config.Paths, alias) -> bool:
    alias = _alias(alias)
    with _locked(p):
        data = _load_for_write(p)
        kept = [e for e in data if e["tenant"] != alias]
        if len(kept) == len(data):
            return False
        _save(p, kept)
    return True


def list_lines(p: config.Paths) -> list[str]:
    try:
        data = _load_for_write(p)
    except KitError as err:
        return [str(err)]
    if not data:
        return ["no kit bucket"]
    return ["%s %s (since %s)" % (e["tenant"], handles.mask(e["bucket"]), e["day"]) for e in data]
