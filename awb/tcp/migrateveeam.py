"""The recipe migrate-veeam: one VM from a Veeam backup into a customer tenant in write mode (tcp-bytg 2026-11-30-9).

    awb lab migrate-veeam plan --vm LABEL --backup PREFIX --password SECRET --flavor FLAVOR [--boot bios|uefi]
                                                    the steps of one VM with its parameters; no call is made
    awb lab migrate-veeam check [--tenant ALIAS] [--project CODE] [--vpc NAME] [--subnet NAME]
                                                    step 1: the isolated network of the tenant, reads only
    awb lab migrate-veeam run --vm LABEL --backup PREFIX --password SECRET --flavor FLAVOR --kit BUCKET
                              --helper-script FILE --helper-image ID (--target-image ID | --analysis-only) ...
                                                    steps 1 to 14 of one VM in one lab run

The procedure as it ran on 2026-11-30 has three steps once per tenant (the isolated network, the kit bucket, the
helper key) and eleven steps per VM inside one lab run (the helper with its key in user data restores the backup and
writes the disk of the target). The owner decided D1 to D3 of presentations/migrate-veeam/DESIGN.md on 2026-11-30:
the kit bucket outlives every run (awb/tcp/kitbucket.py, `awb lab obs put|get --kit`), the target migr-vm-* and its
own volumes are kept past the run (labadmin.target_refusal) and the helper reaches the internet only for a run he
names with his words (--egress-owner-word: three rules for at most 60 minutes, closed by the run before phase 1 and by
the key service when the window is over).

Step 1 reads, with the read key of the tenant through the key service: the VPC and the subnet by name, the peerings of
the VPC, the NAT gateways of the VPC, the EIPs (none may point into the subnet), the route tables of the VPC (only the
local route), the VPC routes and the two security groups. migr-target-sg holds no rule at all. migr-helper-sg holds
exactly the standing egress rules (HELPER_RULES) and no ingress rule, so an egress rule a run left behind stops the
next run. A list answer that says it has more pages is refused rather than read as complete.

The helper protocol (docs/tenants.md): the run sends the project's helper script as user data with its places
${vm}, ${kit}, ${bucket}, ${prefix}, ${region} and ${password} filled (the password as {{secret:NAME}}, the helper key
as {{secret:obs-ak}} and {{secret:obs-sk}}), after a cloud-config part that switches off the boot steps of the image
that wait on the internet (BOOT_TRIM). The helper writes reports/<vm>/boot.json when booted, waits for
reports/<vm>/go/phase1.txt, writes reports/<vm>/phase1.json (the analysis: REPORT_KEYS and domain) or phase1.failed,
waits for reports/<vm>/go/phase2.txt (the volume ids of the target's system and data disks), writes phase2.json or
phase2.failed. All under the kit bucket.

A run with a keyed helper ends by itself after the keyed run budget of its tenant (S5 of awb/tcp/labadmin.py,
keyed_run_seconds: 115 minutes, 720 on bytg-key by the owner's word of 2026-12-15): the waits are checked against
it before the run starts. Every line the module writes carries rule forms, counts and handles of the step, never an
id in full or a name of the customer: the backup bucket is written as its token `<bucket:CUST-XXXX:NAME>`.
"""
from __future__ import annotations

import ipaddress
import json
import math
import os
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
"""The standing egress rules of migr-helper-sg: OBS and DNS of the platform and the metadata service. Nothing else:
the helper holds a key of the customer tenant. No NTP rule: the clock of the helper comes from the hypervisor."""
BOOTS = ("bios", "uefi")

STEPS = (
    ("tenant", "isolation", "the isolated network: VPC, subnet, no peering, NAT, EIP or route, two groups", "built"),
    ("tenant", "kit", "the kit bucket: the owner registers it (awb tenant kit), the kit goes in with lab obs put --kit",
     "built"),
    ("tenant", "helper key", "IAM user and group of the helper, the owner in the IAM console; the run checks it",
     "built"),
    ("vm", "run start", "awb lab run start --tenant ALIAS", "built"),
    ("vm", "helper egress", "closed; TCP 80, 443 and UDP 123 to 0.0.0.0/0 only with --egress-owner-word", "built"),
    ("vm", "helper", "keyed helper migr-helper-<vm>, user data: boot trim, helper script, obs-ak, obs-sk, password",
     "built"),
    ("vm", "data volume", "300 GB data volume, attached after ACTIVE", "built"),
    ("vm", "phase 1", "go/phase1.txt, then .vbm, download, extract -restore, the analysis report read and printed",
     "built"),
    ("vm", "target", "migr-vm-<vm> from a public Windows image of the boot mode, stopped, kept", "built"),
    ("vm", "system volume", "the system volume of the target (and its data disks) attached to the helper", "built"),
    ("vm", "phase 2", "go/phase2.txt: convert or dd, VirtIO, password step, data disks", "built"),
    ("vm", "volume back", "the volumes back to the target, the system volume as /dev/vda, start", "built"),
    ("vm", "console", "the owner's console login", "owner"),
    ("vm", "run end", "awb lab run end: the helper, its volume and its rules go; the target stays", "built"),
)
"""(scope, name, what, who): built = awb lab migrate-veeam run runs it, owner = his step."""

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


def isolation(read: Read, vpc_name: str = VPC, subnet_name: str = SUBNET, found: dict | None = None) -> str:
    """Step 1: refuses with the first thing that breaks the isolation; returns the note of the ok line. `found` gets
    the ids the later steps use: vpc, subnet, target_sg, helper_sg and the az of the subnet when it names one."""
    vpc = _one(_list(read, "vpc", "/v1/{project_id}/vpcs", "vpcs"), vpc_name, "VPC")
    vid = vpc.get("id")
    if vpc.get("routes"):
        # the VPC v1 answer lists the custom routes of its default route table (seen on a test tenant 2026-12-02)
        raise Refused("the VPC %s has %d route(s): an isolated VPC routes nowhere" % (vpc_name, len(vpc["routes"])))
    subnet = _one(_list(read, "vpc", "/v1/{project_id}/subnets", "subnets", {"vpc_id": [vid]}), subnet_name,
                  "subnet")
    if subnet.get("vpc_id") not in (None, vid):
        raise Refused("the subnet %s is not in the VPC %s" % (subnet_name, vpc_name))
    if subnet.get("dhcp_enable") is False:
        raise Refused("the subnet %s has DHCP off: the helper gets no address (KB-7MAW)" % subnet_name)
    if "primary_dns" in subnet and not subnet.get("primary_dns"):
        # without the platform resolvers the helper never resolves the OBS endpoint and its boot stalls (KB-QHR6)
        raise Refused("the subnet %s names no DNS server: set primary_dns 100.125.4.25 and secondary_dns "
                      "100.125.129.199 (KB-N2BY)" % subnet_name)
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
    if found is not None:
        found.update(vpc=vid, subnet=subnet.get("id"), target_sg=target.get("id"), helper_sg=helper.get("id"),
                     az=subnet.get("availability_zone") or None)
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


# --------------------------------------------------------------------------- steps 2 to 14: the run of one VM

KEYED_RUN_MINUTES = 115
"""A lab run that holds a keyed server ends by itself after this long (KEYED_RUN_SECONDS of awb/tcp/labadmin.py, S5),
the default of every tenant: keyed_run_minutes gives the budget of one tenant. The waits of a run must fit into it
with BUDGET_SPARE to spare."""


def keyed_run_minutes(tenant: str) -> int:
    """The keyed run budget of `tenant` in minutes: labadmin.keyed_run_seconds, the one table of the key service."""
    from awb.tcp import labadmin

    return labadmin.keyed_run_seconds(tenant) // 60
BUDGET_SPARE = 10
EGRESS_RULES = (("tcp", 80), ("tcp", 443), ("udp", 123))
"""D2: the rules a run opens on migr-helper-sg with the owner's word, to 0.0.0.0/0, and closes before phase 1."""
REPORT_KEYS = ("windows", "edition", "language", "boot", "virtio", "format", "system_gb", "data_disks_gb")
"""The fields of the analysis report the run prints; `domain` is said as joined or not, never its name."""
BOOT_TRIM = """#cloud-config
package_update: false
package_upgrade: false
bootcmd:
  - [sh, -c, "systemctl mask --now --no-block snapd.seeded.service snapd.service apt-daily.timer apt-daily-upgrade.timer motd-news.timer ua-timer.timer 2>/dev/null || true"]
"""
"""D2 step 1: the boot steps of the public Ubuntu image that wait on the internet, switched off; sent as the first
part of a multipart user data before the helper script. --no-block: a stop job that waits on the network never holds
the boot step (cloud-init runs bootcmd inside the boot transaction). Not proven live yet: proven on a test tenant
first."""
_BOUNDARY = "==migr-helper-boundary=="
_PLACE_RE = re.compile(r"\$\{(vm|kit|bucket|prefix|region|password|run)\}")
PROTOCOL = ("boot.json", "phase1.json", "phase1.failed", "phase2.json", "phase2.failed", "go/phase1.txt",
            "go/phase2.txt")
"""The objects of the helper protocol under the report folder of a VM (docs/tenants.md)."""
MAX_DATA_DISKS = 7
"""The data disks of a target the run moves: the helper takes them as /dev/vdd to /dev/vdj."""
DISK_TYPES = ("SAS", "SSD", "GPSSD", "ESSD")
"""The EVS types a run may create (SATA is sold out in eu-de, KB-KPZZ; GPSSD2 needs its own IOPS fields)."""


@dataclass
class RunOptions:
    tenant: str
    project: str | None
    kit: str                    # the kit bucket: its token or its name
    script: str                 # the text of the helper script with its ${...} places
    helper_image: str
    target_image: str | None    # None: the run stops after the analysis (--analysis-only)
    helper_flavor: str = "s3.xlarge.2"
    region: str = "eu-de"
    az: str | None = None
    vpc: str = VPC
    subnet: str = SUBNET
    helper_disk_gb: int = 300
    boot_minutes: int = 15
    phase1_minutes: int = 50
    phase2_minutes: int = 30
    every: float = 15.0
    boot_trim: bool = True
    egress_word: str | None = None
    egress_minutes: int = 10           # 15 + 50 + 30 + 10 fit the 105 minutes of budget_refusal on the default budget (L-LAB-7)
    helper_disk_type: str = "SAS"
    target_disk_type: str = "SAS"
    run_label: str | None = None     # the folder of this run under reports/<vm>/ when the script has ${run}
    leftovers: bool = False          # step 2 also looks for servers and volumes of an earlier run of the VM

    def folder(self, vm: str) -> str:
        """The report folder of the VM in the kit bucket: reports/<vm>/<run>/ for a script with ${run}, which keeps
        the reports and triggers of an earlier run apart, else reports/<vm>/."""
        if "${run}" in self.script and self.run_label:
            return "reports/%s/%s/" % (vm, self.run_label)
        return "reports/%s/" % vm


def run_label(now: float | None = None) -> str:
    return time.strftime("run-%Y%m%d-%H%M%S", time.gmtime(time.time() if now is None else now))


def budget_refusal(o: RunOptions) -> str | None:
    waits = o.boot_minutes + o.phase1_minutes + (o.phase2_minutes if o.target_image else 0) + \
        (o.egress_minutes if o.egress_word else 0)
    budget = keyed_run_minutes(o.tenant)
    if waits > budget - BUDGET_SPARE:
        return ("the waits add up to %d min; a run with a keyed helper ends after %d min on %s (S5), so at most %d: "
                "shorten --phase1-minutes or --phase2-minutes" % (waits, budget, o.tenant, budget - BUDGET_SPARE))
    return None


def render_script(p: VmParams, o: RunOptions) -> str:
    """The user data of the helper: the boot trim (D2 step 1) and the helper script with its places filled. The
    password goes in as {{secret:NAME}}, which the key service fills on the customer tenant in write mode only."""
    missing = [n for n in ("vm", "kit", "bucket", "prefix") if "${%s}" % n not in o.script]
    if missing:
        raise Refused("the helper script lacks the place(s) %s (docs/tenants.md, the helper protocol)"
                      % ", ".join("${%s}" % n for n in missing))
    if "{{secret:obs-ak}}" not in o.script or "{{secret:obs-sk}}" not in o.script:
        raise Refused("the helper script reads OBS with {{secret:obs-ak}} and {{secret:obs-sk}} (the helper key)")
    if o.boot_trim and not o.script.startswith("#!"):
        # it goes as the text/x-shellscript part; cloud-init skips a script whose #! is not the first line (KB-ZYW7)
        raise Refused("the helper script starts with its #! line (no blank line or space before it)")
    if "${run}" in o.script and not o.run_label:
        raise Refused("the helper script names ${run} and the run has no label")
    values = {"vm": p.vm, "kit": o.kit, "bucket": p.bucket, "prefix": p.prefix, "region": o.region,
              "password": "{{secret:%s}}" % p.password, "run": o.run_label or ""}
    text = _PLACE_RE.sub(lambda m: values[m.group(1)], o.script)
    if not o.boot_trim:
        return text
    return ("Content-Type: multipart/mixed; boundary=\"%s\"\nMIME-Version: 1.0\n\n"
            "--%s\nContent-Type: text/cloud-config; charset=\"us-ascii\"\n\n%s\n"
            "--%s\nContent-Type: text/x-shellscript; charset=\"us-ascii\"\n\n%s\n--%s--\n"
            % (_BOUNDARY, _BOUNDARY, BOOT_TRIM, _BOUNDARY, text, _BOUNDARY))


def report_lines(report: dict) -> list[str]:
    """The analysis report as the session reads it: the fields of REPORT_KEYS, each value cut to 60 plain
    characters and every registered bucket name as its token; the domain only as joined or not."""
    out = []
    for key in REPORT_KEYS:
        if key in report:
            value = " ".join(str(report[key]).split())[:60]
            out.append("analysis %s: %s" % (key, handles.mask(value)))
    if "domain" in report:
        out.append("analysis domain: %s" % ("joined" if report.get("domain") else "none (workgroup)"))
    return out


class Lab:
    """The calls of a run through awb.labclient (the session's side of the key service). Tests pass a fake."""

    def __init__(self, tenant: str, project: str | None):
        self.tenant, self.project = tenant, project

    def _client(self):
        from awb import labclient

        return labclient

    def start(self, note: str) -> None:
        lc = self._client()
        argv = ["start", "--tenant", self.tenant, "--note", note] + (["--project", self.project] if self.project
                                                                    else [])
        if lc.run_main(argv) != 0:
            raise Refused("the lab run did not open (its line above says why)")

    def end(self) -> int:
        lc = self._client()
        return lc.run_main(["end", "--tenant", self.tenant] + (["--project", self.project] if self.project else []))

    def call(self, method: str, service: str, path: str, body=None, params=None, **extra):
        lc = self._client()
        try:
            status, _headers, data = lc.call(method, service, path, body, params, tenant=self.tenant, **extra)
        except lc.LabClientError as exc:
            raise Refused(str(exc)) from None
        return status, data

    def put_text(self, kit: str, key: str, text: str) -> None:
        """A small object of the kit bucket under reports/ (a trigger), through awb lab obs put --kit."""
        import tempfile

        lc = self._client()
        with tempfile.NamedTemporaryFile("w", suffix=".txt", dir=lc.SCRATCH % os.getuid() if os.path.isdir(
                lc.SCRATCH % os.getuid()) else None, delete=False) as fh:
            fh.write(text)
            name = fh.name
        try:
            job = lc.obs_put(name, "obs://%s/%s" % (kit, key), tenant=self.tenant, kit=True)
            end = lc.obs_wait(job["job"], every=2.0)
        except lc.LabClientError as exc:
            raise Refused(str(exc)) from None
        finally:
            os.unlink(name)
        if end.get("state") != "done":
            raise Refused("the put of %s ended %s" % (key, end.get("state")))


def _gb(value, what: str) -> int:
    """A size in GB of the analysis or the image, rounded up: 59.6 GB of a disk needs a 60 GB volume."""
    if isinstance(value, bool):
        raise Refused("the analysis gives %s as no number" % what)
    if value in (None, ""):
        return 0
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise Refused("the analysis gives %s as no number" % what) from None
    if not 0 <= number <= 65536:
        raise Refused("the analysis gives %s out of range" % what)
    return int(math.ceil(number))


def _data(status: int, data):
    if isinstance(data, (dict, list)):
        return data
    try:
        return json.loads(data) if isinstance(data, str) and data.strip() else None
    except ValueError:
        return None


class Driver:
    def __init__(self, p: VmParams, o: RunOptions, lab, read: Read, steps: Steps, sleep=time.sleep,
                 clock=time.monotonic, out=print):
        self.p, self.o, self.lab, self.read, self.steps = p, o, lab, read, steps
        self.sleep, self.clock, self.out = sleep, clock, out
        self.found: dict = {}
        self.helper = self.target = self.helper_disk = self.sysvol = None
        self.data_vols: list[str] = []
        self.on_helper: list[str] = []          # target volumes attached to the helper now
        self.rules: list[str] = []
        self.report: dict = {}
        self.deadline: float | None = None      # the end of the keyed run budget, set when the run opens
        if "${run}" in o.script and not o.run_label:
            o.run_label = run_label()
        self.folder = o.folder(p.vm)

    # ---- small helpers
    def wait(self, what: str, minutes: float, probe: Callable[[], bool], on_fail: Callable[[], str] | None = None):
        """Probe until true. A wait never runs past the deadline of the keyed run (S5): the run gives the volumes of
        the target back and ends itself before the key service ends it, which would delete the helper with the
        target's disks still on it."""
        end = self.clock() + minutes * 60
        while True:
            if probe():
                return
            now = self.clock()
            if self.deadline is not None and now >= self.deadline:
                tail = on_fail() if on_fail else ""
                budget = keyed_run_minutes(self.o.tenant)
                raise Refused("%s not reached before the keyed run budget ran out (%d min after the run start, the "
                              "key service ends the run at %d)%s" % (what, budget - BUDGET_SPARE, budget,
                                                                     "; " + tail if tail else ""))
            if now >= end:
                tail = on_fail() if on_fail else ""
                raise Refused("%s not reached within %d min%s" % (what, minutes, "; " + tail if tail else ""))
            self.sleep(self.o.every)

    def status_is(self, sid: str, want: str) -> bool:
        status = str(self.server(sid).get("status") or "")
        if status == "ERROR":
            raise Refused("the server went to ERROR (a create or an action the platform could not do)")
        return status == want

    def server(self, sid: str) -> dict:
        st, data = self.lab.call("GET", "ecs", "/v1/{project_id}/cloudservers/%s" % sid)
        server = (_data(st, data) or {}).get("server") if st == 200 else None
        return server if isinstance(server, dict) else {}

    def volume_status(self, vid: str) -> str:
        st, data = self.lab.call("GET", "evs", "/v2/{project_id}/volumes/%s" % vid)
        vol = (_data(st, data) or {}).get("volume") if st == 200 else None
        return str((vol or {}).get("status") or "")

    def console_tail(self, sid: str | None, lines: int = 20) -> str:
        if not sid:
            return ""
        try:
            st, data = self.lab.call("POST", "ecs", "/v2.1/{project_id}/servers/%s/action" % sid,
                                     {"os-getConsoleOutput": {"length": lines}})
        except Refused:
            return "console output not readable"
        text = str((_data(st, data) or {}).get("output") or "") if st == 200 else ""
        for line in text.splitlines()[-lines:]:
            self.out("console: %s" % handles.mask(line)[:200])
        return "the last console lines are above" if text else "no console output"

    def report_of(self, name: str):
        # quiet: the run log gets no body of a report (the analysis names the domain, which is never written)
        st, data = self.lab.call("GET", "obs", "/%s/%s%s" % (self.o.kit, self.folder, name), quiet=True)
        if st != 200:
            return None
        parsed = _data(st, data)
        return parsed if parsed is not None else (data if data is not None else "")

    def attach(self, sid: str, vid: str, device: str) -> None:
        st, _d = self.lab.call("POST", "ecs", "/v1/{project_id}/cloudservers/%s/attachvolume" % sid,
                               {"volumeAttachment": {"volumeId": vid, "device": device}})
        if not 200 <= st < 300:
            raise Refused("the attach of a volume answered HTTP %d" % st)
        self.wait("the volume in use", 10, lambda: self.volume_status(vid) == "in-use")

    def detach(self, sid: str, vid: str) -> None:
        st, _d = self.lab.call("DELETE", "ecs", "/v1/{project_id}/cloudservers/%s/detachvolume/%s" % (sid, vid))
        if not 200 <= st < 300 and st != 404:
            raise Refused("the detach of a volume answered HTTP %d" % st)
        self.wait("the volume available", 10, lambda: self.volume_status(vid) == "available")

    def server_create(self, body: dict, keep: str | None = None) -> str:
        st, data = self.lab.call("POST", "ecs", "/v1/{project_id}/cloudservers", body,
                                 **({"keep": keep} if keep else {}))
        ids = (_data(st, data) or {}).get("serverIds") if 200 <= st < 300 else None
        if not isinstance(ids, list) or len(ids) != 1:
            raise Refused("the server create answered HTTP %d without one server id" % st)
        return str(ids[0])

    def volume_create(self, name: str, size: int, keep: str | None = None, kind: str = "SAS") -> str:
        az = self.o.az or self.found.get("az") or "eu-de-01"
        st, data = self.lab.call("POST", "evs", "/v2/{project_id}/volumes",
                                 {"volume": {"name": name, "size": int(size), "volume_type": kind,
                                             "availability_zone": az}}, **({"keep": keep} if keep else {}))
        vid = ((_data(st, data) or {}).get("volume") or {}).get("id") if 200 <= st < 300 else None
        if not isinstance(vid, str):
            raise Refused("the volume create answered HTTP %d without an id" % st)
        self.wait("the volume available", 10, lambda: self.volume_status(vid) == "available")
        return vid

    # ---- the steps
    def s2_kit(self) -> str:
        try:
            listing = self.read("obs", "/%s" % self.o.kit, {"prefix": "kit/", "max-keys": "5"})
        except Refused as exc:
            raise Refused("the kit bucket is not readable (%s): the owner registers it with awb tenant kit and the "
                          "kit goes in with awb lab obs put --kit" % exc) from None
        if isinstance(listing, dict) and listing.get("keys") == []:
            raise Refused("the kit bucket holds nothing under kit/: put the kit first with awb lab obs put --kit")
        stale = self.stale_reports()
        if stale:
            raise Refused("%s of the kit bucket holds %s of an earlier run: the helper and the run would take them "
                          "for this run's; add ${run} to the helper script (docs/tenants.md, the helper protocol) or "
                          "give another --vm label" % (self.folder, ", ".join(stale)))
        if self.o.leftovers:
            self.leftovers()
        return "kit bucket readable, %s free" % self.folder

    def stale_reports(self) -> list[str]:
        """The protocol objects already in the report folder of this run (an earlier run with the same folder)."""
        listing = self.read("obs", "/%s" % self.o.kit, {"prefix": self.folder, "max-keys": "1000"})
        rows = listing.get("keys") if isinstance(listing, dict) else None
        if not isinstance(rows, list):
            return []
        if listing.get("truncated"):
            raise Refused("%s of the kit bucket holds more than 1000 objects: the check refuses rather than read a "
                          "part" % self.folder)
        have = {str(r.get("key") or "")[len(self.folder):] for r in rows if isinstance(r, dict)}
        return [n for n in PROTOCOL if n in have]

    def leftovers(self) -> None:
        """A server or volume of an earlier run of this VM stops the run: a second target would be kept beside the
        first, and a helper left standing still holds the key. The name filters of ECS and EVS match in part
        (seen on a test tenant 2026-12-02), so the names are compared here."""
        vm = self.p.vm
        mine = ("migr-vm-%s" % vm, "migr-helper-%s" % vm)

        def ours(name: str) -> bool:
            return any(name == m or name.startswith(m + "-") for m in mine)

        found = []
        for service, path, key in (("ecs", "/v1/{project_id}/cloudservers/detail", "servers"),
                                   ("evs", "/v2/{project_id}/cloudvolumes/detail", "volumes")):
            for name in mine:
                answer = self.read(service, path, {"name": name, "limit": "1000"})
                rows = answer.get(key) if isinstance(answer, dict) else None
                if not isinstance(rows, list):
                    raise Refused("the answer of GET %s %s holds no list %s" % (service, path, key))
                if isinstance(answer.get("count"), int) and answer["count"] > len(rows):
                    raise Refused("GET %s %s has more pages than one read" % (service, path))
                found += ["%s %s" % (key[:-1], r.get("name")) for r in rows
                          if isinstance(r, dict) and ours(str(r.get("name") or "")) and r.get("status") != "deleting"]
        if found:
            raise Refused("an earlier run of %s left %s: awb lab run status names a run still open; a kept target is "
                          "deleted by the owner (with its volumes) or the VM gets another --vm label"
                          % (vm, ", ".join(sorted(set(found)))[:200]))

    def s14_end(self) -> str:
        if self.lab.end() != 0:
            raise Refused("awb lab run end did not end cleanly: awb lab run status names what is left")
        return "ended: the helper, its data volume and its rules are gone, the target stays"

    def s3_helper_key(self) -> str:
        from awb.tcp import keys

        try:
            answer = keys.request(keys.call_socket(), {"op": "tenants"})
        except keys.KeysError as exc:
            raise Refused("the key service did not list the tenant (%s)" % exc) from None
        t = (answer.get("tenants") or {}).get(self.o.tenant) if isinstance(answer, dict) else None
        if not isinstance(t, dict) or t.get("mode") != "write":
            raise Refused("%s is not in write mode: the owner runs awb tenant mode %s write" % ((self.o.tenant,) * 2))
        if "helper" not in (t.get("roles") or []):
            raise Refused("%s holds no helper key: the owner puts it into pass (docs/tenants.md)" % self.o.tenant)
        if self.p.password not in (t.get("secrets") or []):
            raise Refused("%s holds no secret %s: the owner stores it with pass insert" % (self.o.tenant,
                                                                                         self.p.password))
        return "write mode, helper key and the secret %s held" % self.p.password

    def s5_egress(self) -> str:
        if not self.o.egress_word:
            return "closed (no owner's word): the helper reaches the platform services only"
        for proto, port in EGRESS_RULES:
            st, data = self.lab.call(
                "POST", "vpc", "/v1/{project_id}/security-group-rules",
                {"security_group_rule": {"security_group_id": self.found["helper_sg"], "direction": "egress",
                                         "ethertype": "IPv4", "protocol": proto, "port_range_min": port,
                                         "port_range_max": port, "remote_ip_prefix": "0.0.0.0/0"}},
                owner_word=self.o.egress_word, egress_minutes=self.o.egress_minutes)
            rid = ((_data(st, data) or {}).get("security_group_rule") or {}).get("id") if 200 <= st < 300 else None
            if not isinstance(rid, str):
                raise Refused("an egress rule create answered HTTP %d" % st)
            self.rules.append(rid)
        return "open for %d min with the owner's word: %s" % (self.o.egress_minutes, ", ".join(
            "%s %d" % r for r in EGRESS_RULES))

    def close_egress(self) -> None:
        while self.rules:
            rid = self.rules[-1]
            st, _d = self.lab.call("DELETE", "vpc", "/v1/{project_id}/security-group-rules/%s" % rid)
            if not (200 <= st < 300 or st == 404):
                raise Refused("the delete of an egress rule answered HTTP %d" % st)
            self.rules.pop()

    def s6_helper(self) -> str:
        az = self.o.az or self.found.get("az") or "eu-de-01"
        body = {"server": {"name": "migr-helper-%s" % self.p.vm, "imageRef": self.o.helper_image,
                           "flavorRef": self.o.helper_flavor, "vpcid": self.found["vpc"],
                           "nics": [{"subnet_id": self.found["subnet"]}],
                           "security_groups": [{"id": self.found["helper_sg"]}],
                           "root_volume": {"volumetype": "SAS", "size": 40}, "availability_zone": az,
                           "adminPass": "{{random:password}}", "user_data_text": render_script(self.p, self.o)}}
        self.helper = self.server_create(body)
        self.wait("the helper ACTIVE", self.o.boot_minutes, lambda: self.status_is(self.helper, "ACTIVE"),
                  lambda: self.console_tail(self.helper))
        return "migr-helper-%s ACTIVE" % self.p.vm

    def s7_data_volume(self) -> str:
        self.helper_disk = self.volume_create("migr-helper-%s-data" % self.p.vm, self.o.helper_disk_gb,
                                              kind=self.o.helper_disk_type)
        self.attach(self.helper, self.helper_disk, "/dev/vdb")
        return "%d GB %s attached to the helper" % (self.o.helper_disk_gb, self.o.helper_disk_type)

    def s8_phase1(self) -> str:
        if self.o.egress_word:
            self.wait("the helper's boot commands (%sboot.json)" % self.folder, self.o.egress_minutes,
                      lambda: self.report_of("boot.json") is not None, lambda: self.console_tail(self.helper))
            self.close_egress()
            self.out("egress: closed before phase 1")
        self.lab.put_text(self.o.kit, "%sgo/phase1.txt" % self.folder, "go\n")
        failed: list = []

        def done() -> bool:
            if self.report_of("phase1.failed") is not None:
                failed.append(True)
                return True
            report = self.report_of("phase1.json")
            if isinstance(report, dict):
                self.report = report
                return True
            return False

        self.wait("phase 1 (%sphase1.json)" % self.folder, self.o.phase1_minutes, done,
                  lambda: self.console_tail(self.helper))
        if failed:
            raise Refused("the helper wrote phase1.failed: %s" % self.console_tail(self.helper))
        for line in report_lines(self.report):
            self.out(line)
        return "analysis written"

    def s9_target(self) -> str:
        boot = self.p.boot or self.report.get("boot")
        st, data = self.lab.call("GET", "ims", "/v2/images/%s" % self.o.target_image)
        image = _data(st, data) if st == 200 else None
        if not isinstance(image, dict):
            raise Refused("the target image answered HTTP %d" % st)
        firmware = str(image.get("hw_firmware_type") or "bios")
        if boot in BOOTS and firmware != boot:
            raise Refused("the backup boots %s and the image %s: give a public Windows image of the boot mode %s"
                          % (boot, firmware, boot))
        system_gb = _gb(self.report.get("system_gb"), "system_gb")
        disks = self.report.get("data_disks_gb") or []
        if not isinstance(disks, list):
            raise Refused("the analysis gives data_disks_gb as no list")
        disks = [_gb(gb, "data_disks_gb") for gb in disks]
        if len(disks) > MAX_DATA_DISKS:
            raise Refused("the analysis names %d data disks: the run moves at most %d" % (len(disks), MAX_DATA_DISKS))
        size = max(system_gb, _gb(image.get("min_disk"), "min_disk"), 40)
        az = self.o.az or self.found.get("az") or "eu-de-01"
        body = {"server": {"name": "migr-vm-%s" % self.p.vm, "imageRef": self.o.target_image,
                           "flavorRef": self.p.flavor, "vpcid": self.found["vpc"],
                           "nics": [{"subnet_id": self.found["subnet"]}],
                           "security_groups": [{"id": self.found["target_sg"]}],
                           "root_volume": {"volumetype": self.o.target_disk_type, "size": size},
                           "availability_zone": az, "adminPass": "{{random:password}}", "count": 1}}
        self.target = self.server_create(body, keep="target of %s" % self.p.vm)
        self.wait("the target ACTIVE", 15, lambda: self.status_is(self.target, "ACTIVE"))
        # HARD: the disk is overwritten anyway, and a Windows image in its first-boot setup may not answer an ACPI
        # stop within the wait (KB-NHZB: a HARD stop of a public UEFI image done within seconds on bytg-key)
        st, _d = self.lab.call("POST", "ecs", "/v1/{project_id}/cloudservers/action",
                               {"os-stop": {"type": "HARD", "servers": [{"id": self.target}]}})
        if not 200 <= st < 300:
            raise Refused("the stop of the target answered HTTP %d" % st)
        self.wait("the target SHUTOFF", 10, lambda: self.status_is(self.target, "SHUTOFF"))
        for n, gb in enumerate(disks, start=1):
            self.data_vols.append(self.volume_create("migr-vm-%s-data-%d" % (self.p.vm, n), gb,
                                                     keep="data disk %d of %s" % (n, self.p.vm),
                                                     kind=self.o.target_disk_type))
        return "migr-vm-%s, %d GB system disk, %d data disk(s), stopped and kept" % (self.p.vm, size,
                                                                                     len(self.data_vols))

    def s10_system_volume(self) -> str:
        vols = self.server(self.target).get("os-extended-volumes:volumes_attached") or []
        boot = [v for v in vols if isinstance(v, dict) and str(v.get("bootIndex")) == "0"]
        if len(boot) != 1:
            raise Refused("the target shows no single system volume")
        self.sysvol = str(boot[0]["id"])
        self.detach(self.target, self.sysvol)
        self.attach(self.helper, self.sysvol, "/dev/vdc")
        self.on_helper.append(self.sysvol)
        for n, vid in enumerate(self.data_vols):
            self.attach(self.helper, vid, "/dev/vd%s" % "defghij"[n])
            self.on_helper.append(vid)
        return "the system volume%s of the target on the helper" % (" and %d data disk(s)" % len(self.data_vols)
                                                                    if self.data_vols else "")

    def s11_phase2(self) -> str:
        self.lab.put_text(self.o.kit, "%sgo/phase2.txt" % self.folder,
                          json.dumps({"system": self.sysvol, "data": self.data_vols}) + "\n")
        failed: list = []

        def done() -> bool:
            if self.report_of("phase2.failed") is not None:
                failed.append(True)
                return True
            return self.report_of("phase2.json") is not None

        self.wait("phase 2 (%sphase2.json)" % self.folder, self.o.phase2_minutes, done,
                  lambda: self.console_tail(self.helper))
        if failed:
            raise Refused("the helper wrote phase2.failed: %s" % self.console_tail(self.helper))
        return "disk written, VirtIO and password step done"

    def attached_to(self, vid: str) -> set:
        st, data = self.lab.call("GET", "evs", "/v2/{project_id}/volumes/%s" % vid)
        vol = (_data(st, data) or {}).get("volume") if st == 200 else None
        rows = (vol or {}).get("attachments") if isinstance(vol, dict) else None
        return {str(a.get("server_id")) for a in rows or [] if isinstance(a, dict) and a.get("server_id")}

    def give_back(self) -> None:
        """The volumes of the target back from the helper: the system volume as /dev/vda, the data disks after.
        Also after a stop between the detach from the target and the attach to the helper: a volume on neither
        server goes back to the target."""
        for vid in list(self.on_helper):
            self.detach(self.helper, vid)
            self.on_helper.remove(vid)
        back = ([(self.sysvol, "/dev/vda")] if self.sysvol else []) + [
            (vid, "/dev/vd%s" % "bcdefghij"[n]) for n, vid in enumerate(self.data_vols)]
        for vid, device in back:
            if self.target not in self.attached_to(vid):
                self.attach(self.target, vid, device)

    def s12_volume_back(self) -> str:
        self.give_back()
        st, _d = self.lab.call("POST", "ecs", "/v1/{project_id}/cloudservers/action",
                               {"os-start": {"servers": [{"id": self.target}]}})
        if not 200 <= st < 300:
            raise Refused("the start of the target answered HTTP %d" % st)
        self.wait("the target ACTIVE", 15, lambda: self.status_is(self.target, "ACTIVE"))
        return "migr-vm-%s started from its own disk" % self.p.vm

    def go(self) -> int:
        """Steps 1 to 14; a refusal stops the steps and the run end always follows. 0 done, 2 refused."""
        o, run = self.o, self.steps.run
        line = budget_refusal(o)
        if line:
            self.steps.err("refused: %s" % line)
            return 2
        if not run(1, "isolation", lambda: isolation(self.read, o.vpc, o.subnet, self.found)):
            return 2
        if not run(2, "kit", self.s2_kit):
            return 2
        if not run(3, "helper key", self.s3_helper_key):
            return 2
        if not run(4, "run start", lambda: self.lab.start("migrate-veeam %s" % self.p.vm) or "open"):
            return 2
        self.deadline = self.clock() + (keyed_run_minutes(o.tenant) - BUDGET_SPARE) * 60
        ok = False
        try:
            ok = (run(5, "helper egress", self.s5_egress)
                  and run(6, "helper", self.s6_helper) and run(7, "data volume", self.s7_data_volume)
                  and run(8, "phase 1", self.s8_phase1))
            if ok and o.target_image is None:
                self.out("analysis only: give --target-image of the boot mode above for the whole run")
            elif ok:
                ok = (run(9, "target", self.s9_target) and run(10, "system volume", self.s10_system_volume)
                      and run(11, "phase 2", self.s11_phase2) and run(12, "volume back", self.s12_volume_back))
                if ok:
                    run(13, "console", lambda: "the owner logs in to migr-vm-%s in the console of %s"
                        % (self.p.vm, o.tenant))
        finally:
            self.deadline = None            # the clean-up waits on its own minutes
            if self.rules:
                run(5, "egress closed", lambda: self.close_egress() or "the rules deleted")
            if self.target and (self.on_helper or (self.sysvol and not ok)):
                run(12, "volume back after a stop", lambda: self.give_back() or "the target holds its volumes again")
            run(14, "run end", self.s14_end)
        return 0 if ok else 2


# --------------------------------------------------------------------------- the plan and the command line


def plan_lines(p: VmParams) -> list[str]:
    out = ["%s for VM %s: backup %s/%s, password secret %s, flavor %s, boot %s"
           % (NAME, p.vm, p.bucket, p.prefix, p.password, p.flavor, p.boot or "from the analysis of phase 1")]
    for n, (scope, name, what, who) in enumerate(STEPS, start=1):
        out.append("%2d. %-4s %-14s %-9s %s" % (n, "once" if scope == "tenant" else "vm", name, who, what))
    out.append("built: awb lab %s run runs every step marked built, in one lab run; owner: his step" % NAME)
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
    rn = sub.add_parser("run", help="steps 1 to 14 of one VM in one lab run on a customer tenant in write mode")
    rn.add_argument("--vm", required=True)
    rn.add_argument("--backup", required=True, metavar="BUCKET/PREFIX")
    rn.add_argument("--password", required=True, metavar="SECRET")
    rn.add_argument("--flavor", required=True)
    rn.add_argument("--boot", default=None, choices=BOOTS)
    rn.add_argument("--kit", required=True, metavar="BUCKET", help="the kit bucket of the tenant (its token or name)")
    rn.add_argument("--helper-script", required=True, metavar="FILE", help="the helper script (docs/tenants.md)")
    rn.add_argument("--helper-image", required=True, metavar="ID", help="a public Ubuntu image")
    tg = rn.add_mutually_exclusive_group(required=True)
    tg.add_argument("--target-image", default=None, metavar="ID", help="a public Windows image of the boot mode")
    tg.add_argument("--analysis-only", action="store_true", help="stop after the analysis report of phase 1")
    rn.add_argument("--helper-flavor", default="s3.xlarge.2")
    rn.add_argument("--az", default=None)
    rn.add_argument("--tenant", default=None, help="default: the tenant: line of this folder's SCOPE.md")
    rn.add_argument("--project", default=None, help="default: the code of this folder's project")
    rn.add_argument("--vpc", default=VPC)
    rn.add_argument("--subnet", default=SUBNET)
    rn.add_argument("--phase1-minutes", type=int, default=50)
    rn.add_argument("--phase2-minutes", type=int, default=30)
    rn.add_argument("--no-boot-trim", action="store_true", help="send the helper script alone, without BOOT_TRIM")
    rn.add_argument("--egress-owner-word", default=None, metavar="TEXT",
                    help="the owner's words that open TCP 80, 443 and UDP 123 to 0.0.0.0/0 for the helper's boot "
                         "commands in this run only (a package the image lacks); quote him exactly")
    rn.add_argument("--egress-minutes", type=int, default=10,
                    help="the egress window, 1 to 60 minutes (default 10: with the other defaults it fits the run)")
    rn.add_argument("--helper-disk-gb", type=int, default=300,
                    help="the data volume of the helper: the backup files and the restored disks must fit (10 to "
                         "32768)")
    rn.add_argument("--helper-disk-type", default="SAS", choices=DISK_TYPES,
                    help="the type of that volume; GPSSD or SSD move a large backup faster than SAS")
    rn.add_argument("--target-disk-type", default="SAS", choices=DISK_TYPES,
                    help="the type of the system and data volumes of the target (they are kept)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    if args.command == "run":
        return _run_command(args)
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


def _run_command(args, lab=None, read=None, out=print, err=None) -> int:
    from awb import tenantname
    from awb.tcp import lab as _lab

    err = err or (lambda line: print(line, file=sys.stderr))
    try:
        p = vm_params(args.vm, args.backup, args.password, args.flavor, args.boot)
        if not (handles.TOKEN_RE.fullmatch(args.kit) or _BUCKET_RE.match(args.kit)):
            raise Refused("--kit is the kit bucket of the tenant, its token or its name")
        if _lab.denied(args.helper_flavor) is not None or not _FLAVOR_RE.match(args.helper_flavor):
            raise Refused("--helper-flavor reads like s3.xlarge.2 and is not on recipes/DENY.txt")
        if args.egress_owner_word is not None and not 1 <= args.egress_minutes <= 60:
            raise Refused("--egress-minutes is 1 to 60")
        if not 10 <= args.helper_disk_gb <= 32768:
            raise Refused("--helper-disk-gb is 10 to 32768")
        try:
            with open(args.helper_script, encoding="utf-8") as fh:
                script = fh.read(64 * 1024 + 1)
        except (OSError, UnicodeDecodeError):
            raise Refused("the helper script is not a readable text file") from None
        if len(script) > 24 * 1024:
            raise Refused("the helper script is over 24 KB: user data takes 32 KB with the boot trim")
        code, alias = _lab.scope_defaults()
        tenant = tenantname.canonical(args.tenant or tenantname.stored(alias))
        if not tenant:
            raise Refused("this folder names no tenant; give --tenant")
    except tenantname.OldNameRefused as exc:
        err("refused: %s" % exc)
        return 2
    except Refused as exc:
        err("refused: %s" % exc)
        return 2
    project = args.project or code
    o = RunOptions(tenant=tenant, project=project, kit=args.kit, script=script, helper_image=args.helper_image,
                   target_image=None if args.analysis_only else args.target_image, helper_flavor=args.helper_flavor,
                   az=args.az, vpc=args.vpc, subnet=args.subnet, phase1_minutes=args.phase1_minutes,
                   phase2_minutes=args.phase2_minutes, boot_trim=not args.no_boot_trim,
                   egress_word=args.egress_owner_word, egress_minutes=args.egress_minutes,
                   helper_disk_gb=args.helper_disk_gb, helper_disk_type=args.helper_disk_type,
                   target_disk_type=args.target_disk_type, leftovers=True)
    driver = Driver(p, o, lab or Lab(tenant, args.project), read or service_read(tenant, project),
                    Steps(out=out, err=err), out=out)
    return driver.go()
