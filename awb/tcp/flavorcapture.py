"""The capture of the flavor lists of T Cloud Public (TCP) for the flavor table of the dataset (B-121, candidate S3 of
the questions of 2026-12-08: "in which zone can I order flavor X today", "which RDS flavor with 256 GB is where").

    awb dataset flavors [--tenant ALIAS] [--region R]... [--date D]

Per region it reads, through the key service with the read role and GET only (the same calls as `awb cloud call GET
...`, never a key in this process):

- ecs  /v1/{project_id}/cloudservers/flavors    the ECS flavors with `os_extra_specs`: of these only the zone states
                                                 (`cond:operation:az`) and the state of the whole flavor
                                                 (`cond:operation:status`) are kept, with name, vCPU and RAM
- ecs  /v2.1/{project_id}/os-availability-zone  the zones of the region that are available, so that a zone the
                                                 zone field does not name takes the state of the whole flavor
- rds  /v3/{project_id}/datastores/{database_name}                     the versions of MySQL, PostgreSQL, SQL Server
- rds  /v3/{project_id}/flavors/{database_name}?version_name=VERSION   the RDS flavors of each version: spec code,
                                                                       vCPU, RAM, instance mode and `az_status`

and writes `<shared>/flavors/tcp/<region>/<date>.json` and `<shared>/flavors/tcp/rds/<region>/<date>.json` in the
shapes `awb/tcp/factsflavors.py` reads (`load_capture`, `load_rds_capture`); the next `awb dataset build` takes the
newest of each. A call that does not answer 2xx stops the capture of that part of that region and nothing of it is
written, so a half list never replaces a whole one: the build keeps the newest earlier capture. The tenant is
`--tenant` or `recheck_tenant` of the host file (the tenant the weekly read tier of the fact-check uses). `awb
dataset weekly` runs the capture before its build; a capture that fails there is one line and never stops the publish.
Exit 0 all written, 1 a part failed, 2 no tenant or a bad argument.
"""
from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path
from typing import Callable

from awb import config, safefile, tenantname
from awb.tcp import factsflavors

ECS_FLAVORS = "/v1/{project_id}/cloudservers/flavors"
ECS_ZONES = "/v2.1/{project_id}/os-availability-zone"
RDS_VERSIONS = "/v3/{project_id}/datastores/%s"
RDS_FLAVORS = "/v3/{project_id}/flavors/%s"
TIMEOUT = 90
_TENANT_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
_DAY_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
KEPT_SPECS = (factsflavors.ZONE_FIELD, factsflavors.STATUS_FIELD)

Send = Callable[[dict], dict]


class CaptureError(Exception):
    """A call that could not be made or did not answer 2xx. The message names the service, the path pattern and the
    status, never an answer."""


def key_service() -> Send:
    from awb.tcp import keys

    def send(req: dict) -> dict:
        try:
            return keys.request(keys.call_socket(), req, timeout=TIMEOUT)
        except keys.KeysError as err:
            raise CaptureError("the key service did not answer (%s)" % err) from None
    return send


def _get(send: Send, tenant: str, region: str, service: str, path: str, query: dict | None = None) -> dict:
    req = {"op": "call", "tenant": tenant, "role": "read", "method": "GET", "service": service, "path": path,
           "region": region, "query": query or {}, "body": None, "project": None}
    try:
        answer = send(req)
    except OSError as err:
        raise CaptureError("GET %s %s in %s: the key service cannot be reached (%s)"
                           % (service, path, region, type(err).__name__)) from None
    if not isinstance(answer, dict) or not answer.get("ok"):
        said = answer.get("error") if isinstance(answer, dict) else None
        raise CaptureError("GET %s %s in %s was refused (%s)" % (service, path, region,
                                                                 str(said or "no answer")[:120]))
    status = int(answer.get("status") or 0)
    if not 200 <= status < 300 or not isinstance(answer.get("data"), dict):
        raise CaptureError("GET %s %s in %s answered HTTP %d%s" % (service, path, region, status,
                                                                   "" if status else " (no status)"))
    return answer["data"]


def capture_ecs(send: Send, tenant: str, region: str, day: str) -> dict:
    """The ECS flavor list of a region with the zones that are available, as `factsflavors.load_capture` reads it."""
    data = _get(send, tenant, region, "ecs", ECS_FLAVORS)
    flavors = data.get("flavors")
    if not isinstance(flavors, list):
        raise CaptureError("GET ecs %s in %s: the answer holds no flavor list" % (ECS_FLAVORS, region))
    kept = []
    for f in flavors:
        if not isinstance(f, dict) or not f.get("name"):
            continue
        specs = f.get("os_extra_specs") if isinstance(f.get("os_extra_specs"), dict) else {}
        kept.append({"name": str(f["name"]), "vcpus": f.get("vcpus"), "ram": f.get("ram"),
                     "os_extra_specs": {k: specs[k] for k in KEPT_SPECS if k in specs}})
    info = _get(send, tenant, region, "ecs", ECS_ZONES).get("availabilityZoneInfo")
    if not isinstance(info, list):
        raise CaptureError("GET ecs %s in %s: the answer holds no zone list" % (ECS_ZONES, region))
    zones = sorted({str(z.get("zoneName")) for z in info if isinstance(z, dict)
                    and isinstance(z.get("zoneState"), dict) and z["zoneState"].get("available") is True
                    and re.fullmatch(r"%s-[0-9]{2}" % re.escape(region), str(z.get("zoneName") or ""))})
    return {"region": region, "captured": day, "zones": zones, "flavors": kept}


def capture_rds(send: Send, tenant: str, region: str, day: str) -> dict:
    """The RDS flavors of every version of the three engines of a region, as `factsflavors.load_rds_capture` reads
    them. An engine without a version is left out; a call that fails stops the whole RDS capture of the region."""
    engines = []
    for engine in factsflavors.RDS_ENGINES:
        stores = _get(send, tenant, region, "rds", RDS_VERSIONS % engine).get("dataStores")
        if not isinstance(stores, list):
            raise CaptureError("GET rds %s in %s: the answer holds no version list" % (RDS_VERSIONS % engine, region))
        versions = sorted({str(s.get("name") or "").strip() for s in stores if isinstance(s, dict)} - {""})
        for version in versions:
            got = _get(send, tenant, region, "rds", RDS_FLAVORS % engine, {"version_name": [version]}).get("flavors")
            if not isinstance(got, list):
                raise CaptureError("GET rds %s in %s: the answer holds no flavor list" % (RDS_FLAVORS % engine,
                                                                                        region))
            engines.append({"engine": engine, "version": version, "flavors": [
                {k: f.get(k) for k in ("spec_code", "vcpus", "ram", "instance_mode", "az_status")}
                for f in got if isinstance(f, dict)]})
    return {"region": region, "captured": day, "service": factsflavors.RDS, "engines": engines}


def _write(path: Path, data: dict, check) -> Path:
    """The capture as a file, read back through the loader of the build before it counts."""
    path.parent.mkdir(parents=True, exist_ok=True)
    safefile.publish_shared(path, json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + "\n")
    try:
        check(path)
    except factsflavors.TablesError:
        path.unlink()
        raise CaptureError("the capture %s does not read as the build reads it; it was removed" % path.name) from None
    return path


def capture(shared: Path, tenant: str, regions: tuple[str, ...], day: str, send: Send | None = None) -> list[str]:
    """Both captures of every region. One line per part; a part that failed raises after the others ran."""
    send = send or key_service()
    lines, failed = [], []
    for region in regions:
        for what, take, folder, check in (
                ("ECS", capture_ecs, factsflavors.capture_dir(shared), factsflavors.load_capture),
                ("RDS", capture_rds, factsflavors.rds_capture_dir(shared), factsflavors.load_rds_capture)):
            try:
                data = take(send, tenant, region, day)
                path = _write(folder / region / (day + ".json"), data, check)
            except CaptureError as err:
                failed.append("%s %s: %s" % (what, region, err))
                continue
            if what == "ECS":
                zoned = sum(1 for f in data["flavors"] if f["os_extra_specs"])
                lines.append("ECS %s: %d flavors, %d with zone states, %d zones, %s"
                             % (region, len(data["flavors"]), zoned, len(data["zones"]), path.name))
            else:
                lines.append("RDS %s: %d flavor lists (%s), %s" % (
                    region, len(data["engines"]), ", ".join(sorted({e["engine"] for e in data["engines"]})) or "none",
                    path.name))
    if failed:
        raise CaptureError("; ".join(failed) + (" (written: %s)" % "; ".join(lines) if lines else ""))
    return lines


def tenant_of(given: str | None) -> str:
    tenant = given or tenantname.stored(config.host_conf().get("recheck_tenant"))
    if not _TENANT_RE.match(tenant or ""):
        raise CaptureError("a capture needs --tenant or recheck_tenant in the host file: a tenant alias reads like "
                           "test-1")
    return tenant


def command(p: config.Paths, tenant: str | None, regions: tuple[str, ...], day: str | None,
            send: Send | None = None) -> int:
    if day is not None and not _DAY_RE.match(day):
        print("awb dataset flavors: the date reads YYYY-MM-DD", file=sys.stderr)
        return 2
    try:
        alias = tenant_of(tenant)
    except CaptureError as err:
        print("awb dataset flavors: %s" % err, file=sys.stderr)
        return 2
    try:
        lines = capture(p.shared, alias, regions, day or datetime.date.today().isoformat(), send)
    except CaptureError as err:
        print("awb dataset flavors: %s" % err, file=sys.stderr)
        return 1
    for line in lines:
        print("awb dataset flavors: " + line)
    return 0


def weekly_lines(p: config.Paths, today: datetime.date, send: Send | None = None) -> list[str]:
    """The capture of the weekly publish: its lines, a failure as one line. It never raises, so the publish goes on
    with the newest earlier capture."""
    try:
        return capture(p.shared, tenant_of(None), factsflavors.REGIONS, today.isoformat(), send)
    except CaptureError as err:
        return ["not captured, the build takes the newest earlier capture: %s" % err]
    except Exception as err:        # noqa: BLE001 - the capture is an extra of the publish, never its end
        return ["not captured, the build takes the newest earlier capture (%s)" % type(err).__name__]
