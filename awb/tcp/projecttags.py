"""The project tag on every resource a project creates on a test tenant (PT, 2026-11-09).

The owner runs into quotas on the test tenants and has to see which project made what. Every create call that the key
service signs for a project (`awb cloud call --role lab`, the op call, and the calls of a lab run, the op lab_call)
gets the tag `awb-project` with the project code:

- `inline`: the create body of a service that takes tags gets the tag in its own field and form (INLINE). A tag
  `awb-project` the body already carries is set to the project of the call, so no project can tag for another one;
  every other tag of the body stays (the recipes add `awb-expiry`).
- `after`: a service whose create body takes no tags gets one tag call right after a create that answered 2xx, with
  the id of the new resource (AFTER). An ECS of the native API (/v2.1/{project_id}/servers) is one of them.
- `untagged`: any other create that made a resource. The call passes and one line goes to
  `<shared>/tenants/untagged-YYYY-MM.tsv` (time, tenant, project, service, path, result), so the report names it.

Each field, form and tag call comes from the API reference of the docs mirror (`/srv/tcp-mirrors/docs`), read on
2026-11-09; ECS server_tags (kv) is the form the recipes and the reaper use live, the docs name it without its form.
An RDS create takes no tags in its body (the docs), so it gets the tag call.

A customer tenant (a tenant the owner granted a project, in write mode) shows neither the tool nor a project code
(the owner's word of 2026-11-30): a create there gets the neutral pair `purpose=migration` and `expiry=<ISO date>`
instead (`neutral`), every `awb-*` tag the body carries in its tag field is taken out (an `awb-expiry` date becomes the
`expiry`), and a create whose body still names the tool or a project code anywhere else (a name, a description, a
metadata or tag value, an OBS bucket or object name) is refused (`neutral_refusal`). The user data of a server is the
caller's script and is not read. The project of such a resource is the one project the tenant is granted to and the
records of the lab run, never a tag.

A lab run is stricter (tcp-bytg ask 4, awb/tcp/labadmin.py): a create whose body carries `awb-project` of another
project (`carried`) is refused, and an ECS create that cannot carry the tag is refused before it is sent. A security group of VPC v1, an SNAT rule
and an OBS bucket have no tag call a create can follow and stay untagged.
"""
from __future__ import annotations

import datetime
import re

from awb import codes
from pathlib import Path

KEY = "awb-project"
NEUTRAL_PURPOSE = ("purpose", "migration")
NEUTRAL_EXPIRY = "expiry"
NEUTRAL_DAYS = 14
"""The expiry a create on a customer tenant gets when it names none (or a past or unreadable one)."""
OURS_RE = re.compile(r"awb|(?<![a-z0-9])%s(?![a-z0-9])" % codes.PROJECT, re.I)
"""What may not land in a customer tenant: the name of the tool and a project code."""
NEUTRAL_LINE = ("refused: nothing created on the customer tenant %s may carry the tool name or a project code: %s "
                "holds one; use a neutral name like migr-helper (the key service sets the tags purpose=migration "
                "and expiry)")
_USER_DATA_KEYS = frozenset({"user_data", "user_data_text", "user_data_script", "userdata", "userData"})
UNTAGGED = "untagged-%s.tsv"

_SEG = r"[^/]+"

# (service, path pattern, the field as a dotted path in the body, the form: kv | dict | list)
INLINE: list[tuple[str, re.Pattern, str, str]] = [
    ("ecs", re.compile(r"^/v1(\.1)?/%s/cloudservers$" % _SEG), "server.server_tags", "kv"),     # live in the recipes
    ("evs", re.compile(r"^/v2(\.1)?/%s/cloudvolumes$" % _SEG), "volume.tags", "dict"),
    ("elb", re.compile(r"^/v3/%s/elb/loadbalancers$" % _SEG), "loadbalancer.tags", "kv"),
    ("vpc", re.compile(r"^/v3/%s/vpc/security-groups$" % _SEG), "security_group.tags", "kv"),
    ("nat", re.compile(r"^/v3/%s/private-nat/gateways$" % _SEG), "gateway.tags", "kv"),
    ("cce", re.compile(r"^/api/v3/projects/%s/clusters/%s/nodes$" % (_SEG, _SEG)), "spec.userTags", "kv"),
    ("cce", re.compile(r"^/api/v3/projects/%s/clusters/%s/nodepools$" % (_SEG, _SEG)), "spec.nodeTemplate.userTags",
     "kv"),
    ("dcs", re.compile(r"^/v2/%s/instances$" % _SEG), "tags", "kv"),
    ("dms", re.compile(r"^/v2/kafka/%s/instances$" % _SEG), "tags", "kv"),
    ("dds", re.compile(r"^/v3/%s/instances$" % _SEG), "tags", "kv"),
    ("sfs-turbo", re.compile(r"^/v1/%s/sfs-turbo/shares$" % _SEG), "share.tags", "kv"),
    ("cbr", re.compile(r"^/v3/%s/vaults$" % _SEG), "vault.tags", "kv"),
    ("dns", re.compile(r"^/v2/zones$"), "tags", "kv"),
    ("css", re.compile(r"^/v2\.0/%s/clusters$" % _SEG), "cluster.tags", "kv"),
    ("vpcep", re.compile(r"^/v1/%s/vpc-endpoints$" % _SEG), "tags", "kv"),
    ("vpn", re.compile(r"^/v5/%s/vpn-gateways$" % _SEG), "vpn_gateway.tags", "kv"),
    ("er", re.compile(r"^/v3/%s/enterprise-router/instances$" % _SEG), "instance.tags", "kv"),
]

# (service, path pattern (group 1 is the project id when the path has one), where the id is in the answer, the tag
# call path with {project} and {id}, the body: "action" = {"action": "create", "tags": [kv]}, "plain" = {"tags": [kv]})
AFTER: list[tuple[str, re.Pattern, str, str, str]] = [
    # tcp-bytg ask 4 (2026-11-21): an ECS of the native API (POST /v2.1/{project_id}/servers) went through without
    # the tag; its body takes metadata only (the docs), so it gets the ECS tag call of the docs
    ("ecs", re.compile(r"^/v2(?:\.1)?/(%s)/servers$" % _SEG), "server.id",
     "/v1/{project}/cloudservers/{id}/tags/action", "action"),
    ("vpc", re.compile(r"^/v1/(%s)/vpcs$" % _SEG), "vpc.id", "/v2.0/{project}/vpcs/{id}/tags/action", "action"),
    ("vpc", re.compile(r"^/v1/(%s)/subnets$" % _SEG), "subnet.id", "/v2.0/{project}/subnets/{id}/tags/action",
     "action"),
    ("vpc", re.compile(r"^/v1/(%s)/publicips$" % _SEG), "publicip.id", "/v2.0/{project}/publicips/{id}/tags/action",
     "action"),
    ("eip", re.compile(r"^/v3/(%s)/eip/publicips$" % _SEG), "publicip.id",
     "/v2.0/{project}/publicips/{id}/tags/action", "action"),
    ("evs", re.compile(r"^/v2/(%s)/volumes$" % _SEG), "volume.id", "/v2/{project}/os-vendor-volumes/{id}/tags/action",
     "action"),
    ("elb", re.compile(r"^/v2\.0/lbaas/loadbalancers$"), "loadbalancer.id",
     "/v2.0/{project}/loadbalancers/{id}/tags/action", "action"),
    ("nat", re.compile(r"^/v2\.0/nat_gateways$"), "nat_gateway.id", "/v2.0/{project}/nat_gateways/{id}/tags/action",
     "action"),
    ("rds", re.compile(r"^/v3/(%s)/instances$" % _SEG), "instance.id", "/v3/{project}/instances/{id}/tags/action",
     "action"),
    ("cce", re.compile(r"^/api/v3/projects/(%s)/clusters$" % _SEG), "metadata.uid",
     "/api/v3/projects/{project}/clusters/{id}/tags/create", "plain"),
    ("kms", re.compile(r"^/v1\.0/(%s)/kms/create-key$" % _SEG), "key_info.key_id", "/v1.0/{project}/kms/{id}/tags/action",
     "action"),
    ("as", re.compile(r"^/autoscaling-api/v1/(%s)/scaling_group$" % _SEG), "scaling_group_id",
     "/autoscaling-api/v1/{project}/scaling_group_tag/{id}/tags/action", "action"),
]

_NOT_CREATE = frozenset({"tokens", "securitytokens", "action", "actions", "delete", "publish", "query", "search",
                         "detail", "batch", "count", "validate", "check", "logout", "tags"})
_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def tag(project: str) -> dict:
    return {"key": KEY, "value": project}


def is_create(method: str, service: str, path: str) -> bool:
    """A POST that makes a resource of its own (the rule of the lab run's record, labadmin.creates)."""
    if method.upper() != "POST" or service in ("obs", "iam"):
        return False
    segs = [s for s in path.strip("/").split("/") if s]
    if not segs:
        return False
    last = segs[-1].lower()
    return last not in _NOT_CREATE and not last.endswith("action") and "auth" not in [s.lower() for s in segs]


def _pairs(project: str, neutral: str | None) -> list[tuple[str, str]]:
    """The tags of a create: awb-project, or on a customer tenant (`neutral` is the expiry date) the neutral pair."""
    return [NEUTRAL_PURPOSE, (NEUTRAL_EXPIRY, neutral)] if neutral else [(KEY, project)]


def _dropped(key, neutral: str | None) -> bool:
    if not isinstance(key, str):
        return False
    if neutral:
        return key.lower().startswith("awb") or key in (NEUTRAL_PURPOSE[0], NEUTRAL_EXPIRY)
    return key == KEY


def _form(fields, project: str, form: str, neutral: str | None = None):
    """`fields` (the tags the body already carries, or None) with awb-project set to `project`; with `neutral` (a
    customer tenant) every awb-* tag out and purpose=migration and expiry=`neutral` in."""
    pairs = _pairs(project, neutral)
    if form == "dict":
        out = {k: v for k, v in fields.items() if not _dropped(k, neutral)} if isinstance(fields, dict) else {}
        out.update(pairs)
        return out
    if form == "list":
        out = [x for x in fields if isinstance(x, str) and not _dropped(x.partition("=")[0], neutral)] \
            if isinstance(fields, list) else []
        return out + ["%s=%s" % kv for kv in pairs]
    out = [x for x in fields if not (isinstance(x, dict) and _dropped(x.get("key"), neutral))] \
        if isinstance(fields, list) else []
    return out + [{"key": k, "value": v} for k, v in pairs]


def _place(body: dict, dotted: str, project: str, form: str, neutral: str | None = None) -> bool:
    parts = dotted.split(".")
    node = body
    for p in parts[:-1]:
        if not isinstance(node.get(p), dict):
            return False
        node = node[p]
    node[parts[-1]] = _form(node.get(parts[-1]), project, form, neutral)
    return True


def neutral_expiry(method: str, service: str, path: str, body, today: datetime.date | None = None) -> str:
    """The expiry of a create on a customer tenant: the `expiry` (or `awb-expiry`) date the body carries in its tag
    field when it is today or later, else today + NEUTRAL_DAYS."""
    today = today or datetime.date.today()
    for svc, pattern, dotted, _form_ in INLINE:
        if svc != service or not pattern.match(path):
            continue
        fields = _dig(body, dotted) if isinstance(body, dict) else None
        found = []
        if isinstance(fields, dict):
            found = [(k, v) for k, v in fields.items()]
        elif isinstance(fields, list):
            for x in fields:
                if isinstance(x, dict):
                    found.append((x.get("key"), x.get("value")))
                elif isinstance(x, str):
                    found.append(tuple(x.partition("=")[::2]))
        for k, v in found:
            if k in (NEUTRAL_EXPIRY, "awb-expiry") and isinstance(v, str):
                try:
                    if datetime.date.fromisoformat(v) >= today:
                        return v
                except ValueError:
                    pass
        break
    return (today + datetime.timedelta(days=NEUTRAL_DAYS)).isoformat()


def neutral_refusal(alias: str, method: str, service: str, path: str, body, query=None) -> str | None:
    """The refusal of a write on a customer tenant that would leave the tool name or a project code there: anywhere
    in the body (keys and values, the user data of a server aside, a {{secret:...}} reference aside), and for OBS
    in the name of a bucket it creates or of an object it writes. None when the write is neutral. Run it after
    inject, so the tags the key service corrects are no reason."""
    if method.upper() not in ("POST", "PUT", "PATCH"):
        return None
    if service == "obs" and isinstance(path, str):
        bucket, _s, key = path.lstrip("/").partition("/")
        if not key and method.upper() == "PUT" and not query and OURS_RE.search(bucket):
            return NEUTRAL_LINE % (alias, "the bucket name")
        if key and OURS_RE.search(key):
            return NEUTRAL_LINE % (alias, "the object name")
    where = _ours(body, "the body")
    return NEUTRAL_LINE % (alias, where) if where else None


def _ours(data, where: str) -> str | None:
    if isinstance(data, dict):
        for k, v in data.items():
            if k in _USER_DATA_KEYS:
                continue
            if isinstance(k, str) and OURS_RE.search(k):
                return "a key of %s" % where
            found = _ours(v, "%s.%s" % (where, k) if where != "the body" else str(k))
            if found:
                return found
    elif isinstance(data, list):
        for i, v in enumerate(data):
            found = _ours(v, "%s.%d" % (where, i))
            if found:
                return found
    elif isinstance(data, str) and not data.startswith("{{") and OURS_RE.search(data):
        return where
    return None


def inject(method: str, service: str, path: str, body, project: str,
           neutral: str | None = None) -> tuple[object, str | None]:
    """(body, how) for one call: how is "inline" when the tag went into the body, "after" when a tag call follows a
    2xx answer, "untagged" for any other create, None for a call that creates nothing. The body given is never
    changed in place. With `neutral` (the expiry date of a create on a customer tenant) the tags are the neutral
    pair and every awb-* tag of the field is taken out."""
    if not is_create(method, service, path) or not project:
        return body, None
    for svc, pattern, dotted, form in INLINE:
        if svc == service and pattern.match(path):
            if isinstance(body, dict):
                import copy

                new = copy.deepcopy(body)
                if neutral and service == "ecs" and isinstance(_dig(new, "server.tags"), list):
                    # the older ECS field takes "key.value" or "key=value": the awb-* entries go out
                    new["server"]["tags"] = [x for x in new["server"]["tags"] if not (
                        isinstance(x, str) and x.lower().startswith("awb"))]
                if _place(new, dotted, project, form, neutral):
                    return new, "inline"
            return body, "untagged"
    for svc, pattern, _where, _tpath, _form_ in AFTER:
        if svc == service and pattern.match(path):
            return body, "after"
    return body, "untagged"


def server_create(method: str, service: str, path: str) -> bool:
    """True for the POST that makes an ECS (/v1 and /v1.1 cloudservers, /v2 and /v2.1 servers), not an action on one."""
    return method.upper() == "POST" and service == "ecs" and any(
        svc == "ecs" and pattern.match(path) for svc, pattern, *_rest in INLINE + AFTER)


def carried(method: str, service: str, path: str, body) -> list[str]:
    """The values of `awb-project` a create body already carries in the tag field of its service (INLINE), and for
    an ECS in its older field server.tags ("key.value" or "key=value"). [] for a call that creates nothing."""
    if not is_create(method, service, path) or not isinstance(body, dict):
        return []
    out: list[str] = []
    for svc, pattern, dotted, form in INLINE:
        if svc != service or not pattern.match(path):
            continue
        fields = [_dig(body, dotted)]
        if service == "ecs":
            fields.append(_dig(body, "server.tags"))
        for value in fields:
            if isinstance(value, dict):
                if KEY in value:
                    out.append(str(value[KEY]))
            elif isinstance(value, list):
                for x in value:
                    if isinstance(x, dict) and x.get("key") == KEY:
                        out.append(str(x.get("value")))
                    elif isinstance(x, str):
                        for sep in ("=", "."):
                            k, found, v = x.partition(sep)
                            if found and k == KEY:
                                out.append(v)
                                break
        break
    return out


def _dig(data, dotted: str):
    for p in dotted.split("."):
        if not isinstance(data, dict):
            return None
        data = data.get(p)
    return data


def after_call(service: str, path: str, data, project: str,
               neutral: str | None = None) -> tuple[str, str, str, dict] | None:
    """(method, service, path, body) of the tag call that follows a create of AFTER, or None when the answer names
    no id. With `neutral` (a customer tenant) the call sets the neutral pair."""
    for svc, pattern, where, tpath, style in AFTER:
        m = pattern.match(path) if svc == service else None
        if m:
            rid = _dig(data, where)
            if not isinstance(rid, str) or not _ID_RE.match(rid):
                return None
            pid = m.group(1) if pattern.groups else "{project_id}"
            tags = _form(None, project, "kv", neutral)
            return "POST", service, tpath.format(project=pid, id=rid), \
                ({"action": "create", "tags": tags} if style == "action" else {"tags": tags})
    return None


def note_untagged(tenant: str, project: str, service: str, path: str, result: str, shared: Path | None = None,
                  now: datetime.datetime | None = None) -> None:
    """One line for a create that carries no project tag; a line that cannot be written never fails the call."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        if shared is None:
            from awb import config

            shared = config.paths().shared
        f = Path(shared) / "tenants" / (UNTAGGED % now.strftime("%Y-%m"))
        if not f.parent.is_dir():
            from awb import config

            config.make_dir(f.parent, 0o770, shared=True)
        clean = [re.sub(r"[\t\r\n]+", " ", str(x))[:200] for x in
                 (now.strftime("%Y-%m-%dT%H:%M:%SZ"), tenant, project, service, path, result)]
        with open(f, "a", encoding="utf-8") as fh:
            fh.write("\t".join(clean) + "\n")
    except OSError:
        pass


def untagged(shared: Path, month: str) -> list[dict]:
    f = Path(shared) / "tenants" / (UNTAGGED % month)
    out = []
    try:
        lines = f.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        parts = line.split("\t")
        if len(parts) == 6:
            out.append(dict(zip(("at", "tenant", "project", "service", "path", "result"), parts)))
    return out
