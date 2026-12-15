"""A small client for the object storage (OBS) of T Cloud Public: list, head, get, put, copy and delete, signed with
the native V2 scheme (`Authorization: OBS <access key>:<signature>`). Standard library only.

The key pair comes from the password store at call time (T-70: the store stays the only place for secrets). A
setting names an entry of the store as `pass:<entry>`, whose `<entry>/ak` and `<entry>/sk` hold the pair; a key
itself is never written into a setting. Nothing here prints or keeps a secret: errors carry the HTTP status and
the OBS error code, never a key, a secret, a signature or an object name.
"""
from __future__ import annotations

import base64
import email.utils
import hashlib
import hmac
import html
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

DOMAIN = "otc.t-systems.com"
TIMEOUT = 60
CHUNK = 1 << 20
PAGE = 1000
MAX_PAGES = 100000  # a listing of more pages than this is an error, not a loop
SUBRESOURCES = frozenset((
    "acl", "append", "attname", "cors", "customdomain", "delete", "deletebucket", "encryption", "inventory",
    "lifecycle", "location", "logging", "metadata", "modify", "notification", "object-lock", "partNumber", "policy",
    "position", "quota", "rename", "replication", "response-cache-control", "response-content-disposition",
    "response-content-encoding", "response-content-language", "response-content-type", "response-expires",
    "restore", "retention", "storageClass", "storagePolicy", "storageinfo", "tagging", "torrent", "truncate",
    "uploadId", "uploads", "versionId", "versioning", "versions", "website"))
"""The query keys that belong to the signed resource of the V2 scheme; every other key stays out of it. object-lock
(the default WORM policy of a bucket) and retention (the WORM retention of an object) since ask 2026-12-15-tcp-bqxi-9:
without them OBS answers 403 SignatureDoesNotMatch."""


class OBSError(Exception):
    """A call failed. `status` is the HTTP status (0 when the service could not be reached), `code` the OBS error
    code when the answer carried one."""

    def __init__(self, message: str, status: int = 0, code: str = ""):
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class Keys:
    ak: str = field(repr=False)
    sk: str = field(repr=False)
    token: str = field(default="", repr=False)
    """The security token of a temporary AK/SK (assume_role, an agency): sent as X-Security-Token and signed."""


def keys_from_pass(entry: str) -> Keys:
    """The key pair of a password store entry: `<entry>/ak` and `<entry>/sk`."""
    def one(name: str) -> str:
        try:
            r = subprocess.run(["pass", "show", name], capture_output=True, text=True, timeout=30,
                               stdin=subprocess.DEVNULL, check=False)
        except (OSError, subprocess.SubprocessError) as err:
            raise OBSError("the password store cannot be read (%s)" % type(err).__name__) from None
        lines = r.stdout.strip().splitlines() if r.returncode == 0 else []
        if not lines:
            raise OBSError("the password store gives nothing for the entry of the setting")
        return lines[0].strip()

    return Keys(one(entry + "/ak"), one(entry + "/sk"))


def keys_from_reference(ref: str | None) -> Keys:
    """`pass:<entry>` to the key pair of that entry. Nothing else is accepted."""
    if not ref or not ref.startswith("pass:") or not ref[5:].strip():
        raise OBSError("the key setting must read pass:<entry of the password store>")
    return keys_from_pass(ref[5:].strip())


@dataclass
class Listing:
    objects: list[tuple[str, int, str]]   # key, size, etag
    prefixes: list[str]
    modified: dict[str, str] = field(default_factory=dict)    # key -> LastModified as the service wrote it


def xml_local(tag: str) -> str:
    """An element's tag without its namespace."""
    return tag.rsplit("}", 1)[-1]


def xml_child(el: ET.Element, name: str) -> ET.Element | None:
    """The first child of that name, whatever its namespace."""
    for c in el:
        if xml_local(c.tag) == name:
            return c
    return None


def xml_text(el: ET.Element | None) -> str:
    """The text of an element, empty for none."""
    return (el.text or "") if el is not None else ""


def _doctype(body: bytes | str) -> bool:
    """True when `body` declares a DOCTYPE or an entity. No OBS answer does, and an object body read through the
    same call may: such a body is never parsed, so entities never grow a few bytes into a large tree."""
    text = (body.encode("utf-8", "replace") if isinstance(body, str) else body).upper()
    return b"<!DOCTYPE" in text or b"<!ENTITY" in text


def xml_error(body: bytes | str | None) -> tuple[str, str]:
    """(code, message) of an OBS error answer, `<Error><Code>..</Code><Message>..</Message></Error>`; empty strings
    when the body is no such answer. A body cut short still gives what it holds of both."""
    if isinstance(body, bytes):
        body = body.decode("utf-8", "replace")
    if not body or not body.lstrip().startswith("<") or _doctype(body):
        return "", ""
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        if not re.search(r"<Error[\s>]", body):
            return "", ""
        found = [re.search(r"<%s>([^<]*)" % name, body) for name in ("Code", "Message")]
        code, msg = (html.unescape(m.group(1)).strip() if m else "" for m in found)
        return code, msg
    if xml_local(root.tag) != "Error":
        return "", ""
    return xml_text(xml_child(root, "Code")).strip(), xml_text(xml_child(root, "Message")).strip()


def xml_result(body: bytes | str | None) -> dict | None:
    """The data of an OBS answer in XML that lists something, None for any other body:
    ListAllMyBucketsResult gives `buckets` (name, created and location when given), ListBucketResult the `keys` of
    one page (key, size, etag, modified) with its `prefixes`, `truncated` and `next_marker`, Tagging the `tags` as
    {key, value}."""
    if isinstance(body, bytes):
        body = body.decode("utf-8", "replace")
    if not body or not body.lstrip().startswith("<") or _doctype(body):
        return None
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return None
    kind = xml_local(root.tag)

    def field_(el: ET.Element, name: str) -> str:
        return xml_text(xml_child(el, name)).strip()

    if kind == "ListAllMyBucketsResult":
        found = xml_child(root, "Buckets")
        buckets = []
        for el in found if found is not None else ():
            if xml_local(el.tag) != "Bucket":
                continue
            row = {"name": field_(el, "Name"), "created": field_(el, "CreationDate")}
            if field_(el, "Location"):
                row["location"] = field_(el, "Location")
            buckets.append(row)
        return {"buckets": buckets}
    if kind == "ListBucketResult":
        keys, prefixes = [], []
        for el in root:
            if xml_local(el.tag) == "Contents":
                size = field_(el, "Size")
                keys.append({"key": xml_text(xml_child(el, "Key")), "size": int(size) if size.isdigit() else 0,
                             "etag": field_(el, "ETag").strip('"'), "modified": field_(el, "LastModified")})
            elif xml_local(el.tag) == "CommonPrefixes":
                prefixes.append(xml_text(xml_child(el, "Prefix")))
        return {"name": field_(root, "Name"), "prefix": xml_text(xml_child(root, "Prefix")), "keys": keys,
                "prefixes": prefixes, "truncated": field_(root, "IsTruncated").lower() == "true",
                "next_marker": xml_text(xml_child(root, "NextMarker"))}
    if kind == "Tagging":
        found = xml_child(root, "TagSet")
        return {"tags": [{"key": field_(el, "Key"), "value": field_(el, "Value")}
                         for el in (found if found is not None else ()) if xml_local(el.tag) == "Tag"]}
    return None


# The private names stay for the web adapters still deployed outside the repository until they are switched.
_local, _child, _text = xml_local, xml_child, xml_text


class Client:
    """One bucket. `endpoint` (for tests) addresses the bucket by path on another host; without it the bucket is
    reached as `https://<bucket>.obs.<region>.otc.t-systems.com`. The bucket "" is the service itself (the list of
    buckets): `https://obs.<region>.otc.t-systems.com/`, signed with the resource `/`."""

    def __init__(self, bucket: str, keys: Keys, region: str = "eu-de", endpoint: str | None = None,
                 timeout: float = TIMEOUT):
        self.bucket = bucket
        self.keys = keys
        self.region = region
        self.endpoint = endpoint.rstrip("/") if endpoint else None
        self.timeout = timeout

    # -- signing and sending

    def _path(self, key: str) -> str:
        return "/" + urllib.parse.quote(key, safe="/~")

    def url(self, key: str, query: str) -> str:
        """The address of a key with its query."""
        if not self.bucket:
            return "%s/%s" % (self.endpoint or "https://obs.%s.%s" % (self.region, DOMAIN), "?" + query if query else "")
        if self.endpoint:
            base = "%s/%s" % (self.endpoint, self.bucket)
        else:
            base = "https://%s.obs.%s.%s" % (self.bucket, self.region, DOMAIN)
        return base + self._path(key) + ("?" + query if query else "")

    def sign(self, method: str, key: str, headers: dict[str, str], sub: str = "") -> None:
        """Add Date and the V2 Authorization header for this request to `headers`."""
        date = email.utils.formatdate(usegmt=True)
        headers["Date"] = date
        obs = sorted((k.lower(), v.strip()) for k, v in headers.items() if k.lower().startswith("x-obs-"))
        resource = "/%s%s%s" % (self.bucket, self._path(key) if self.bucket else "", "?" + sub if sub else "")
        text = "\n".join([method, headers.get("Content-MD5", ""), headers.get("Content-Type", ""), date]) + "\n"
        text += "".join("%s:%s\n" % kv for kv in obs) + resource
        mac = hmac.new(self.keys.sk.encode("utf-8"), text.encode("utf-8"), hashlib.sha1).digest()
        headers["Authorization"] = "OBS %s:%s" % (self.keys.ak, base64.b64encode(mac).decode("ascii"))

    _url, _sign = url, sign       # kept for the web adapters still deployed outside the repository

    def _send(self, method: str, key: str = "", *, query: str = "", sub: str = "", data=None,
              headers: dict[str, str] | None = None, to: Path | None = None) -> tuple[int, dict, bytes]:
        headers = dict(headers or {})
        if data is not None and "Content-Type" not in headers:
            headers["Content-Type"] = "application/octet-stream"   # else urllib adds one outside the signature
        self.sign(method, key, headers, sub)
        q = "&".join(x for x in (sub, query) if x)
        req = urllib.request.Request(self.url(key, q), data=data, method=method, headers=headers)
        try:
            resp = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            body = b""
            try:
                body = exc.read()
            except OSError:
                pass
            code = xml_error(body)[0]
            raise OBSError("HTTP %d%s" % (exc.code, " " + code if code else ""), exc.code, code) from None
        except (urllib.error.URLError, OSError) as exc:
            raise OBSError("the object storage cannot be reached (%s)" % type(exc).__name__) from None
        with resp:
            if to is not None:
                with open(to, "wb") as f:
                    shutil.copyfileobj(resp, f, CHUNK)
                return resp.status, dict(resp.headers), b""
            return resp.status, dict(resp.headers), resp.read()

    # -- operations

    def list(self, prefix: str = "", delimiter: str = "", page: int = PAGE) -> Listing:
        """Every object under `prefix` (all pages); with `delimiter` the common prefixes one level down."""
        objects: list[tuple[str, int, str]] = []
        prefixes: list[str] = []
        modified: dict[str, str] = {}
        marker = ""
        seen = {""}
        for _ in range(MAX_PAGES):
            params = [("max-keys", str(page))]
            if prefix:
                params.append(("prefix", prefix))
            if delimiter:
                params.append(("delimiter", delimiter))
            if marker:
                params.append(("marker", marker))
            _, _, body = self._send("GET", "", query=urllib.parse.urlencode(params, quote_via=urllib.parse.quote))
            if _doctype(body):
                raise OBSError("the listing carries a DOCTYPE")
            try:
                root = ET.fromstring(body)
            except ET.ParseError:
                raise OBSError("the listing is not XML") from None
            last = ""
            for el in root:
                name = xml_local(el.tag)
                if name == "Contents":
                    k = xml_text(xml_child(el, "Key"))
                    objects.append((k, int(xml_text(xml_child(el, "Size")) or 0), xml_text(xml_child(el, "ETag")).strip('"')))
                    modified[k] = xml_text(xml_child(el, "LastModified"))
                    last = k
                elif name == "CommonPrefixes":
                    p = xml_text(xml_child(el, "Prefix"))
                    prefixes.append(p)
                    last = max(last, p)
            if xml_text(xml_child(root, "IsTruncated")).lower() != "true":
                break
            marker = xml_text(xml_child(root, "NextMarker")) or last
            if not marker:
                break
            if marker in seen:
                raise OBSError("the listing repeats its marker")
            seen.add(marker)
        else:
            raise OBSError("the listing runs past %d pages" % MAX_PAGES)
        return Listing(objects, prefixes, modified)

    def head(self, key: str) -> dict | None:
        """The headers of an object, None when it is not there."""
        try:
            _, headers, _ = self._send("HEAD", key)
        except OBSError as err:
            if err.status == 404:
                return None
            raise
        return headers

    def get(self, key: str, to: Path, if_match: str | None = None) -> Path:
        """The object into `to`. With `if_match` only that version (its ETag): another one fails with status 412."""
        headers = {"If-Match": '"%s"' % if_match.strip('"')} if if_match else None
        self._send("GET", key, headers=headers, to=Path(to))
        return Path(to)

    def read_range(self, key: str, start: int, length: int) -> bytes:
        """`length` bytes of an object from `start` (a ranged GET); fewer bytes than asked raise OBSError."""
        if start < 0 or length <= 0:
            raise ValueError("a range needs a start of 0 or more and a length of 1 or more")
        _, _, body = self._send("GET", key, headers={"Range": "bytes=%d-%d" % (start, start + length - 1)})
        if len(body) != length:
            raise OBSError("the ranged read gave %d bytes, not %d" % (len(body), length))
        return body

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self._send("PUT", key, data=data, headers={"Content-Type": content_type,
                                                   "Content-Length": str(len(data))})

    def put_file(self, key: str, path: Path, content_type: str = "application/octet-stream") -> None:
        path = Path(path)
        with open(path, "rb") as f:
            self._send("PUT", key, data=f, headers={"Content-Type": content_type,
                                                    "Content-Length": str(path.stat().st_size)})

    def copy(self, source: str, target: str) -> None:
        """Copy inside the bucket: the data does not leave the object storage."""
        self._send("PUT", target, data=b"", headers={
            "Content-Type": "application/octet-stream", "Content-Length": "0",
            "x-obs-copy-source": "/%s%s" % (self.bucket, self._path(source))})

    def delete(self, key: str) -> None:
        self._send("DELETE", key)

    # -- the bucket itself

    def _bucket_put(self, sub: str, body: bytes, headers: dict[str, str] | None = None) -> int:
        """PUT on the bucket (with a sub-resource such as tagging) whose body carries Content-MD5: OBS answers 400
        InvalidRequest to a tagging, policy or lifecycle PUT without it (tcp-ozho, 2026-12-05). A refusal raises
        OBSError; the return is the 2xx status."""
        if not self.bucket:
            raise OBSError("a bucket call needs a bucket name")
        hdrs = {"Content-Type": "application/xml", "Content-Length": str(len(body)), "Content-MD5": content_md5(body)}
        hdrs.update(headers or {})
        status, _h, _b = self._send("PUT", "", sub=sub, data=body, headers=hdrs)
        return status

    def create_bucket(self, region: str | None = None, acl: str = "private") -> int:
        """Create this bucket in `region` (default: the client's region), private unless `acl` says otherwise.
        Raises OBSError on any answer that is not 2xx (a 409 BucketAlreadyOwnedByYou included), so a refused
        create never looks made."""
        where = region or self.region
        if not re.fullmatch(r"[a-z]{2}-[a-z0-9]{2,12}", where or ""):
            raise OBSError("a region reads like eu-de")
        body = ("<CreateBucketConfiguration><Location>%s</Location></CreateBucketConfiguration>" % where).encode()
        return self._bucket_put("", body, {"x-obs-acl": acl})

    def set_tags(self, tags: dict[str, str]) -> int:
        """Replace the tags of this bucket (PUT ?tagging with Content-MD5). At most 10 tags, each key 1 to 36
        characters, each value at most 43. Raises OBSError on a refusal."""
        body = tagging_xml(tags)
        return self._bucket_put("tagging", body)

    def tags(self) -> dict[str, str]:
        """The tags of this bucket, {} when it has none (404 NoSuchTagSet)."""
        try:
            _s, _h, body = self._send("GET", "", sub="tagging")
        except OBSError as err:
            if err.status == 404:
                return {}
            raise
        return tags_of(body)


MAX_TAGS = 10


def content_md5(data: bytes) -> str:
    """The Content-MD5 header of a body: base64 of its binary MD5."""
    return base64.b64encode(hashlib.md5(data).digest()).decode("ascii")


def tagging_xml(tags: dict[str, str]) -> bytes:
    """The body of PUT ?tagging, keys sorted. Refuses what OBS refuses before a call is sent."""
    if not isinstance(tags, dict) or not tags:
        raise OBSError("tags are a non-empty dict of strings")
    if len(tags) > MAX_TAGS:
        raise OBSError("a bucket takes at most %d tags" % MAX_TAGS)
    parts = []
    for k, v in sorted(tags.items()):
        if not (isinstance(k, str) and isinstance(v, str) and 1 <= len(k) <= 36 and len(v) <= 43):
            raise OBSError("a tag key is 1 to 36 characters and its value at most 43")
        parts.append("<Tag><Key>%s</Key><Value>%s</Value></Tag>" % (html.escape(k, quote=False),
                                                                    html.escape(v, quote=False)))
    return ("<Tagging><TagSet>%s</TagSet></Tagging>" % "".join(parts)).encode("utf-8")


XML_ROOTS = frozenset(("Tagging", "LifecycleConfiguration", "CreateBucketConfiguration", "CORSConfiguration",
                       "VersioningConfiguration", "WebsiteConfiguration", "BucketLoggingStatus",
                       "NotificationConfiguration", "ServerSideEncryptionConfiguration", "AccessControlPolicy",
                       "Quota", "StorageClass", "Delete", "ObjectLockConfiguration"))
"""The roots of the OBS bodies that go as XML. A JSON body of the key service with one of them as its only key is
sent as that XML (a bucket policy stays JSON); a list value repeats its element."""
CALL_ROOTS = {
    ("PUT", "tagging"): "Tagging", ("PUT", "lifecycle"): "LifecycleConfiguration",
    ("PUT", ""): "CreateBucketConfiguration", ("PUT", "cors"): "CORSConfiguration",
    ("PUT", "versioning"): "VersioningConfiguration", ("PUT", "website"): "WebsiteConfiguration",
    ("PUT", "logging"): "BucketLoggingStatus", ("PUT", "notification"): "NotificationConfiguration",
    ("PUT", "encryption"): "ServerSideEncryptionConfiguration", ("PUT", "acl"): "AccessControlPolicy",
    ("PUT", "quota"): "Quota", ("PUT", "storageClass"): "StorageClass", ("PUT", "storagePolicy"): "StorageClass",
    ("POST", "delete"): "Delete", ("PUT", "object-lock"): "ObjectLockConfiguration"}
"""The second lock on XML_ROOTS (review of 2026-12-06, G6): the one root each call (method, subresource of its
query; "" for none) takes. A caller that names its call gets an XML body only for the root of that call, so an ACL
is built for PUT ?acl alone and a multi delete for POST ?delete alone."""


def call_roots(method: str, query) -> frozenset:
    """The XML roots the call `method` with `query` (a dict or pairs) takes: CALL_ROOTS of its subresources."""
    keys = [k for k, _ in query] if isinstance(query, (list, tuple)) else list(query or {})
    subs = [k for k in keys if k in SUBRESOURCES] or [""]
    m = str(method or "").upper()
    return frozenset(CALL_ROOTS[(m, sub)] for sub in subs if (m, sub) in CALL_ROOTS)


_XML_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")


def _xml_of(name: str, value) -> str:
    if not _XML_NAME_RE.match(name):
        raise OBSError("an XML element name reads like TagSet")
    if isinstance(value, list):
        return "".join(_xml_of(name, v) for v in value)
    if isinstance(value, dict):
        inner = "".join(_xml_of(k, v) for k, v in value.items())
    elif value is None:
        inner = ""
    elif isinstance(value, bool):
        inner = "true" if value else "false"
    elif isinstance(value, (str, int, float)):
        inner = html.escape(str(value), quote=False)
    else:
        raise OBSError("an XML value is a text, a number, an object or a list")
    return "<%s>%s</%s>" % (name, inner, name)


def request_body(body, method: str | None = None, query=None) -> tuple[bytes, str] | None:
    """The bytes and Content-Type of an OBS request body: an object whose only key is one of XML_ROOTS as XML,
    any other object or list as JSON, a text as it is, bytes as they are. None for no body. The caller adds
    Content-MD5 (content_md5) to an XML body: OBS refuses a tagging or lifecycle PUT without it. With `method` (and
    `query`) the root must be the one of that call (call_roots), else the body is refused (G6)."""
    if body is None:
        return None
    if isinstance(body, (bytes, bytearray)):
        return bytes(body), "application/octet-stream"
    if isinstance(body, str):
        return body.encode("utf-8"), "application/octet-stream"
    if isinstance(body, dict) and len(body) == 1 and next(iter(body)) in XML_ROOTS:
        root = next(iter(body))
        if method is not None and root not in call_roots(method, query):
            raise OBSError("an XML body %s does not belong to a %s call with these subresources" % (
                root, str(method).upper()))
        return _xml_of(root, body[root]).encode("utf-8"), "application/xml"
    import json

    return json.dumps(body).encode("utf-8"), "application/json"


def tags_of(body: bytes | str | None) -> dict[str, str]:
    """The tags of a GET ?tagging answer."""
    if not body or _doctype(body):
        return {}
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise OBSError("the tags are not XML") from None
    out = {}
    for el in root.iter():
        if xml_local(el.tag) == "Tag":
            out[xml_text(xml_child(el, "Key"))] = xml_text(xml_child(el, "Value"))
    return out
