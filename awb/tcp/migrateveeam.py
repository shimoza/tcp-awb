"""The recipe migrate-veeam: one VM from a Veeam backup into a customer tenant in write mode (tcp-bytg 2026-11-30-9).

    awb lab migrate-veeam plan --vm LABEL --backup PREFIX --password SECRET --flavor FLAVOR [--boot bios|uefi]
                                                    the steps of one VM with its parameters; no call is made
    awb lab migrate-veeam check [--tenant ALIAS] [--project CODE] [--vpc NAME] [--subnet NAME]
                                                    step 1: the isolated network of the tenant, reads only

The procedure as it ran on 2026-11-30 has three steps once per tenant (the isolated network, the kit bucket, the
helper key) and eleven steps per VM inside one lab run (the helper with its key in user data restores the backup and
writes the disk of the target). This module holds what needs no new decision of the owner: the parameters of a VM
and their checks, the read-only check of the isolated network before any create, a timing line per step and one
refusal line with its reason per step. What would widen what a session may do on a customer tenant (a kit bucket
without a run, egress to 0.0.0.0/0 during the run, a target VM kept past the run) waits on the owner and stays
marked in the plan as such.

Step 1 reads, with the read key of the tenant through the key service: the VPC and the subnet by name, the peerings of
the VPC, the NAT gateways of the VPC, the EIPs (none may point into the subnet), the route tables of the VPC (only the
local route), the VPC routes and the two security groups. migr-target-sg holds no rule at all. migr-helper-sg holds
exactly the standing egress rules (HELPER_RULES) and no ingress rule. A list answer that says it has more pages is
refused rather than read as complete: the check never reports clean on a part of the tenant.

Every line the module writes carries rule forms, counts and handles of the step, never an id in full or a name of
the customer: the backup bucket is written as its token `<bucket:CUST-XXXX:NAME>`.
"""
from __future__ import annotations

import ipaddress
import re
import sys
import time
from dataclasses import dataclass
from typing import Callable

from awb import handles

NAME = "migrate-veeam"
VPC = "migr-vpc"
SUBNET = "migr-subnet"
TARGET_SG = "migr-target-sg"
HELPER_SG = "migr-helper-sg"
SERVICE_NET = "100.125.0.0/16"
METADATA_NET = "169.254.169.254/32"
HELPER_RULES = frozenset({("tcp", 80, 80, SERVICE_NET), ("tcp", 443, 443, SERVICE_NET), ("tcp", 53, 53, SERVICE_NET),
                          ("udp", 53, 53, SERVICE_NET), ("tcp", 80, 80, METADATA_NET)})
"""The standing egress rules of migr-helper-sg: OBS, DNS and NTP of the platform and the metadata service. Nothing
else: the helper holds a key of the customer tenant."""
BOOTS = ("bios", "uefi")

STEPS = (
    ("tenant", "isolation", "the isolated network: VPC, subnet, no peering, NAT, EIP or route, two groups", "built"),
    ("tenant", "kit", "the kit bucket: extract binary, VirtIO msi, inject scripts", "waits D1"),
    ("tenant", "helper key", "IAM user and group of the helper, the owner in the IAM console", "owner"),
    ("vm", "run start", "awb lab run start --tenant ALIAS", "session"),
    ("vm", "helper egress", "TCP 80, 443 and UDP 123 to 0.0.0.0/0 for the boot commands of the image", "waits D2"),
    ("vm", "helper", "keyed helper migr-helper, user data with obs-ak, obs-sk and the password secret", "session"),
    ("vm", "data volume", "300 GB data volume, attached after the create", "session"),
    ("vm", "phase 1", ".vbm first, download, extract -restore, analysis of the disk", "session"),
    ("vm", "target", "target VM from a public Windows image of the boot mode, stopped, kept past the run",
     "waits D3"),
    ("vm", "system volume", "the system volume of the target attached to the helper", "session"),
    ("vm", "phase 2", "trigger go/phase2.txt: convert, VirtIO, password step, data disks", "session"),
    ("vm", "volume back", "the volume back to the target as /dev/vda, start", "session"),
    ("vm", "console", "the owner's console login", "owner"),
    ("vm", "run end", "awb lab run end: the helper, its volume and its rules go", "session"),
)
"""(scope, name, what, who): built = this module runs it, session = the session runs it with existing commands, owner =
his step, waits Dn = an open decision of the owner in presentations/migrate-veeam/DESIGN.md."""

_VM_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
_SECRET_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,40}$")
_FLAVOR_RE = re.compile(r"^[a-z][a-z0-9]*\.[a-z0-9]+\.[0-9]+$")
_PREFIX_RE = re.compile(r"^[A-Za-z0-9_.=+-]+(?:/[A-Za-z0-9_.=+ -]+)*/?$")
_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")


class Refused(Exception):
    """One refusal of a step: its reason, one line."""


@dataclass(frozen=True)
class VmParams:
    vm: str
    bucket: str         # a bucket token <bucket:CUST-XXXX:NAME> or a plain bucket name
    prefix: str         # the object prefix of the backup in that bucket
    password: str       # the name of the tenant secret with the encryption password of the backup
    flavor: str
    boot: str | None    # bios or uefi; None: the analysis of phase 1 decides


def vm_params(vm: str, backup: str, password: str, flavor: str, boot: str | None = None,
              deny: Callable[[str], int | None] | None = None) -> VmParams:
    """The parameters of one VM, checked before any call. A refusal names the parameter and never its value."""
    if not _VM_RE.match(vm or ""):
        raise Refused("--vm is a short label like app-01 (lower case letters, digits and dashes)")
    bucket, _, prefix = (backup or "").partition("/")
    if bucket.startswith("<bucket:"):
        token, _, prefix = (backup or "").partition(">/")
        bucket = token + ">"
        if not handles.TOKEN_RE.fullmatch(bucket):
            raise Refused("--backup starts with a bucket token like <bucket:CUST-XXXX:backup>/PREFIX")
    elif not _BUCKET_RE.match(bucket):
        raise Refused("--backup is BUCKET/PREFIX or <bucket:CUST-XXXX:NAME>/PREFIX")
    if not prefix or ".." in prefix or not _PREFIX_RE.match(prefix):
        raise Refused("--backup needs the object prefix of the backup after the bucket, without .. or odd signs")
    if not _SECRET_RE.match(password or ""):
        raise Refused("--password is the name of a secret of the tenant (awb/tenant/ALIAS/secret/NAME), never the "
                      "password itself")
    if not _FLAVOR_RE.match(flavor or ""):
        raise Refused("--flavor reads like s3.xlarge.2")
    if deny is None:
        from awb.tcp import lab

        deny = lab.denied
    line = deny(flavor)
    if line is not None:
        raise Refused("cost guard: the value of --flavor matches line %d of recipes/DENY.txt (a denied flavor)" % line)
    if boot is not None and boot not in BOOTS:
        raise Refused("--boot is bios or uefi, or left out so the analysis of phase 1 decides")
    return VmParams(vm, bucket, prefix, password, flavor, boot)


# --------------------------------------------------------------------------- timing and refusal lines


def duration(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return "%d s" % seconds
    if seconds < 3600:
        return "%d min %02d s" % divmod(seconds, 60)
    h, rest = divmod(seconds, 3600)
    return "%d h %02d min" % (h, rest // 60)


class Steps:
    """A timing line per step and one refusal line with its reason: `step 1 isolation: ok in 3 s` or
    `refused: step 1 isolation after 2 s: REASON`."""

    def __init__(self, out=print, err=None, clock=time.monotonic):
        self.out = out
        self.err = err or (lambda line: print(line, file=sys.stderr))
        self.clock = clock
        self.lines: list[str] = []

    def run(self, number: int, name: str, fn: Callable[[], str | None]) -> bool:
        start = self.clock()
        try:
            note = fn()
        except Refused as exc:
            line = "refused: step %d %s after %s: %s" % (number, name, duration(self.clock() - start),
                                                          " ".join(str(exc).split()))
            self.lines.append(line)
            self.err(line)
            return False
        line = "step %d %s: ok in %s%s" % (number, name, duration(self.clock() - start), "; " + note if note else "")
        self.lines.append(line)
        self.out(line)
        return True


# --------------------------------------------------------------------------- step 1: the isolated network

Read = Callable[[str, str, dict], dict]
"""read(service, path, query) -> the JSON answer of a GET with the read key; raises Refused on a refusal or a status
outside 2xx."""


def _more_pages(answer: dict) -> bool:
    for key, value in answer.items():
        if key.endswith("_links") and isinstance(value, list):
            if any(isinstance(x, dict) and x.get("rel") == "next" for x in value):
                return True
        if key == "page_info" and isinstance(value, dict) and value.get("next_marker"):
            return True
    return False


def _list(read: Read, service: str, path: str, key: str, query: dict | None = None) -> list[dict]:
    answer = read(service, path, query or {})
    rows = answer.get(key) if isinstance(answer, dict) else None
    if not isinstance(rows, list):
        raise Refused("the answer of GET %s %s holds no list %s" % (service, path, key))
    if _more_pages(answer):
        raise Refused("GET %s %s has more pages than one read: the check refuses rather than read a part" %
                      (service, path))
    return [r for r in rows if isinstance(r, dict)]


def _one(rows: list[dict], name: str, what: str) -> dict:
    hits = [r for r in rows if r.get("name") == name]
    if not hits:
        raise Refused("no %s named %s: create it first (step 1 of the design)" % (what, name))
    if len(hits) > 1:
        raise Refused("%d %ss named %s: the check needs one" % (len(hits), what, name))
    return hits[0]


def _rule_form(rule: dict) -> tuple:
    proto = (rule.get("protocol") or "any").lower()
    lo, hi = rule.get("port_range_min"), rule.get("port_range_max")
    return (proto, lo, hi, rule.get("remote_ip_prefix") or ("group" if rule.get("remote_group_id") else "any"))


def _say(form: tuple) -> str:
    proto, lo, hi, remote = form
    ports = "all ports" if lo is None else (str(lo) if lo == hi else "%s-%s" % (lo, hi))
    return "%s %s to %s" % (proto, ports, remote)


def isolation(read: Read, vpc_name: str = VPC, subnet_name: str = SUBNET) -> str:
    """Step 1: refuses with the first thing that breaks the isolation; returns the note of the ok line."""
    vpc = _one(_list(read, "vpc", "/v1/{project_id}/vpcs", "vpcs"), vpc_name, "VPC")
    vid = vpc.get("id")
    subnet = _one(_list(read, "vpc", "/v1/{project_id}/subnets", "subnets", {"vpc_id": [vid]}), subnet_name,
                  "subnet")
    if subnet.get("vpc_id") not in (None, vid):
        raise Refused("the subnet %s is not in the VPC %s" % (subnet_name, vpc_name))
    try:
        net = ipaddress.ip_network(subnet.get("cidr") or "", strict=False)
    except ValueError:
        raise Refused("the subnet %s carries no readable cidr" % subnet_name) from None
    peer = [p for p in _list(read, "vpc", "/v2.0/vpc/peerings", "peerings", {"vpc_id": [vid]})
            if vid in ((p.get("request_vpc_info") or {}).get("vpc_id"), (p.get("accept_vpc_info") or {}).get("vpc_id"))]
    if peer:
        raise Refused("the VPC %s has %d peering(s): an isolated VPC has none" % (vpc_name, len(peer)))
    nat = [g for g in _list(read, "nat", "/v2.0/nat_gateways", "nat_gateways", {"router_id": [vid]})
           if g.get("router_id") in (None, vid)]
    if nat:
        raise Refused("the VPC %s has %d NAT gateway(s): an isolated VPC has none" % (vpc_name, len(nat)))
    eips = []
    for e in _list(read, "vpc", "/v1/{project_id}/publicips", "publicips"):
        try:
            if ipaddress.ip_address(e.get("private_ip_address") or "") in net:
                eips.append(e)
        except ValueError:
            continue
    if eips:
        raise Refused("%d EIP(s) point into the subnet %s: an isolated subnet has none" % (len(eips), subnet_name))
    for table in _list(read, "vpc", "/v1/{project_id}/routetables", "routetables", {"vpc_id": [vid]}):
        detail = read("vpc", "/v1/{project_id}/routetables/%s" % table.get("id"), {})
        routes = (detail.get("routetable") or {}).get("routes") if isinstance(detail, dict) else None
        if not isinstance(routes, list):
            raise Refused("a route table of the VPC %s answered no route list" % vpc_name)
        odd = [r for r in routes if isinstance(r, dict) and (r.get("type") or "local") != "local"]
        if odd:
            raise Refused("a route table of the VPC %s has %d route(s) beside the local one (%s): an isolated VPC "
                          "routes nowhere" % (vpc_name, len(odd), ", ".join(sorted({str(r.get("type")) for r in odd}))))
    vroutes = _list(read, "vpc", "/v2.0/vpc/routes", "routes", {"vpc_id": [vid]})
    if [r for r in vroutes if r.get("vpc_id") in (None, vid)]:
        raise Refused("the VPC %s has %d VPC route(s): an isolated VPC routes nowhere" % (vpc_name, len(vroutes)))
    groups = _list(read, "vpc", "/v1/{project_id}/security-groups", "security_groups")
    target = _one(groups, TARGET_SG, "security group")
    rules = target.get("security_group_rules")
    if not isinstance(rules, list):
        raise Refused("the answer of %s holds no rule list" % TARGET_SG)
    if rules:
        raise Refused("%s holds %d rule(s): the target group holds none (%s)"
                      % (TARGET_SG, len(rules), "; ".join(sorted({"%s %s" % (r.get("direction"), _say(_rule_form(r)))
                                                                 for r in rules if isinstance(r, dict)}))[:160]))
    helper = _one(groups, HELPER_SG, "security group")
    rules = [r for r in helper.get("security_group_rules") or [] if isinstance(r, dict)]
    ingress = [r for r in rules if r.get("direction") != "egress"]
    if ingress:
        raise Refused("%s holds %d ingress rule(s): the helper takes no connection in" % (HELPER_SG, len(ingress)))
    have = {_rule_form(r) for r in rules if (r.get("ethertype") or "IPv4") == "IPv4"}
    six = [r for r in rules if (r.get("ethertype") or "IPv4") != "IPv4"]
    extra = sorted(have - HELPER_RULES, key=str)
    if six or extra:
        said = [_say(f) for f in extra] + (["%d IPv6 rule(s)" % len(six)] if six else [])
        raise Refused("%s holds egress beyond the standing rules: %s" % (HELPER_SG, "; ".join(said)[:200]))
    missing = sorted(HELPER_RULES - have, key=str)
    if missing:
        raise Refused("%s lacks the standing egress rule(s): %s" % (HELPER_SG, "; ".join(_say(f) for f in missing)))
    return "VPC %s, subnet %s, no peering, NAT, EIP or route; %s empty, %s %d standing rule(s)" % (
        vpc_name, subnet_name, TARGET_SG, HELPER_SG, len(HELPER_RULES))


def service_read(tenant: str, project: str | None) -> Read:
    """A read with the read key of the tenant through the key service (the key never reaches this process)."""
    from awb.tcp import keys

    def read(service: str, path: str, query: dict) -> dict:
        req = {"op": "call", "tenant": tenant, "role": "read", "method": "GET", "service": service, "path": path,
               "region": None, "query": {k: v if isinstance(v, list) else [str(v)] for k, v in query.items()},
               "body": None, "project": project}
        try:
            answer = keys.request(keys.call_socket(), req)
        except keys.KeysError as exc:
            raise Refused("the key service did not answer GET %s %s (%s)" % (service, path, exc)) from None
        if not answer.get("ok"):
            raise Refused("the key service refused GET %s %s: %s" % (service, path, answer.get("error")))
        status = int(answer.get("status") or 0)
        if not 200 <= status < 300:
            raise Refused("GET %s %s answered HTTP %d" % (service, path, status))
        data = answer.get("data")
        if not isinstance(data, dict):
            raise Refused("GET %s %s answered no JSON object" % (service, path))
        return data

    return read


# --------------------------------------------------------------------------- the plan and the command line


def plan_lines(p: VmParams) -> list[str]:
    out = ["%s for VM %s: backup %s/%s, password secret %s, flavor %s, boot %s"
           % (NAME, p.vm, p.bucket, p.prefix, p.password, p.flavor, p.boot or "from the analysis of phase 1")]
    for n, (scope, name, what, who) in enumerate(STEPS, start=1):
        out.append("%2d. %-4s %-14s %-9s %s" % (n, "once" if scope == "tenant" else "vm", name, who, what))
    out.append("built: the step marked built runs with awb lab %s check; a step that waits on Dn waits on an open "
               "decision of the owner" % NAME)
    return out


def main(argv: list[str]) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb lab %s" % NAME, description="Veeam backup to a customer tenant in write mode.")
    sub = ap.add_subparsers(dest="command", parser_class=SafeParser)
    pl = sub.add_parser("plan", help="the steps of one VM with its parameters; no call is made")
    pl.add_argument("--vm", required=True)
    pl.add_argument("--backup", required=True, metavar="BUCKET/PREFIX")
    pl.add_argument("--password", required=True, metavar="SECRET")
    pl.add_argument("--flavor", required=True)
    pl.add_argument("--boot", default=None, choices=BOOTS)
    ck = sub.add_parser("check", help="step 1: the isolated network of the tenant, reads only")
    ck.add_argument("--tenant", default=None, help="default: the tenant: line of this folder's SCOPE.md")
    ck.add_argument("--project", default=None, help="default: the code of this folder's project")
    ck.add_argument("--vpc", default=VPC)
    ck.add_argument("--subnet", default=SUBNET)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    if args.command == "plan":
        try:
            p = vm_params(args.vm, args.backup, args.password, args.flavor, args.boot)
        except Refused as exc:
            print("refused: %s" % exc, file=sys.stderr)
            return 2
        print("\n".join(plan_lines(p)))
        return 0
    if args.command == "check":
        from awb import tenantname
        from awb.tcp import lab

        code, alias = lab.scope_defaults()
        try:
            tenant = tenantname.canonical(args.tenant or tenantname.stored(alias))
        except tenantname.OldNameRefused as exc:
            print("refused: %s" % exc, file=sys.stderr)
            return 2
        if not tenant:
            print("refused: this folder names no tenant; give --tenant", file=sys.stderr)
            return 2
        steps = Steps()
        ok = steps.run(1, "isolation", lambda: isolation(service_read(tenant, args.project or code), args.vpc,
                                                         args.subnet))
        return 0 if ok else 2
    ap.print_usage(sys.stderr)
    return 2
