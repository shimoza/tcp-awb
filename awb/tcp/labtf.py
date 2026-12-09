"""Terraform in a lab run, key service side (dev ask 2026-12-09-tcp-bqxi-4; the client is awb/labterraform.py).

Two actions of the op `lab_run`, both only inside the open run of the project on a lab tenant (never a customer
tenant, never tcp-10498):

    credential   a new temporary AK/SK and security token of the run's tenant from IAM
                 (POST /v3.0/OS-CREDENTIAL/securitytokens with the domain token of the admin login), valid
                 CRED_SECONDS (one hour) at most; IAM cannot take it back, so the client kills Terraform when it
                 runs out and asks for a new one per command. The answer carries it whole, once, to the client that
                 hands it to the Terraform process. It is never held, never logged and never written; the call log
                 of the service gets one line CRED with the seconds. With it come the ids the run recorded from
                 Terraform (the client refuses a plan that changes or deletes anything else).
    terraform    the client reports the state after an apply or a destroy (step applied or destroyed, the folder
                 relative to the project, one row per managed resource: type, address, id and the attributes a
                 delete needs). Each resource of a type of TF_DELETES becomes a create of the run with the REST
                 delete of that type, so `awb lab run end` deletes what is left and proves it gone with a read (404)
                 like every other create. A type outside TF_DELETES is refused before an apply by the client; one
                 that reaches the service anyway is recorded "not recorded" and the end names it. After a destroy a
                 recorded resource that left the state is set to removed and read once (`_prove_now`); a read that
                 still answers leaves it unproven, the status lists it and the end deletes it.
"""
from __future__ import annotations

import re
import time

from awb.tcp import labadmin

CRED_SECONDS = 3600
"""The life of the Terraform credential: one hour, the cap of the ask."""
CRED_MIN = 900
"""IAM gives a security token of 15 minutes at least."""
TF_DIR_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}(?:/[A-Za-z0-9_.-]{1,64}){0,7}$")
TF_ADDRESS_RE = re.compile(r"^[A-Za-z0-9_.\[\]\"-]{1,300}$")
TF_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
MAX_RESOURCES = 500

TF_DELETES: dict[str, tuple[str, str, str, str]] = {
    # type: (label, service, method, path; {id} and {attr} from the state)
    "opentelekomcloud_vpc_v1": ("vpc vpcs", "vpc", "DELETE", "/v1/{project_id}/vpcs/{id}"),
    "opentelekomcloud_vpc_subnet_v1": ("vpc subnets", "vpc", "DELETE",
                                       "/v1/{project_id}/vpcs/{vpc_id}/subnets/{id}"),
    "opentelekomcloud_networking_secgroup_v2": ("vpc security-groups", "vpc", "DELETE",
                                                "/v1/{project_id}/security-groups/{id}"),
    "opentelekomcloud_networking_secgroup_rule_v2": ("vpc security-group-rules", "vpc", "DELETE",
                                                     "/v1/{project_id}/security-group-rules/{id}"),
    "opentelekomcloud_vpc_eip_v1": ("vpc publicips", "vpc", "DELETE", "/v1/{project_id}/publicips/{id}"),
    "opentelekomcloud_vpc_route_table_v1": ("vpc routetables", "vpc", "DELETE", "/v1/{project_id}/routetables/{id}"),
    "opentelekomcloud_vpc_peering_connection_v2": ("vpc peerings", "vpc", "DELETE", "/v2.0/vpc/peerings/{id}"),
    "opentelekomcloud_nat_gateway_v2": ("nat nat_gateways", "nat", "DELETE", "/v2/{project_id}/nat_gateways/{id}"),
    "opentelekomcloud_nat_snat_rule_v2": ("nat snat_rules", "nat", "DELETE", "/v2/{project_id}/snat_rules/{id}"),
    "opentelekomcloud_compute_instance_v2": ("ecs servers", "ecs", "DELETE", "/v2.1/{project_id}/servers/{id}"),
    "opentelekomcloud_ecs_instance_v1": ("ecs cloudservers", "ecs", "POST", "/v1/{project_id}/cloudservers/delete"),
    "opentelekomcloud_blockstorage_volume_v2": ("evs volumes", "evs", "DELETE", "/v2/{project_id}/volumes/{id}"),
    "opentelekomcloud_evs_volume_v3": ("evs volumes", "evs", "DELETE", "/v2/{project_id}/volumes/{id}"),
    "opentelekomcloud_lb_loadbalancer_v3": ("elb loadbalancers", "elb", "DELETE",
                                            "/v3/{project_id}/elb/loadbalancers/{id}"),
    "opentelekomcloud_lb_listener_v3": ("elb listeners", "elb", "DELETE", "/v3/{project_id}/elb/listeners/{id}"),
    "opentelekomcloud_lb_pool_v3": ("elb pools", "elb", "DELETE", "/v3/{project_id}/elb/pools/{id}"),
    "opentelekomcloud_obs_bucket": ("obs bucket", "obs", "DELETE", "/{id}"),
    "opentelekomcloud_obs_bucket_object": ("obs object", "obs", "DELETE", "/{bucket}/{id}"),
    "opentelekomcloud_dns_zone_v2": ("dns zones", "dns", "DELETE", "/v2/zones/{id}"),
    "opentelekomcloud_lts_group_v2": ("lts groups", "lts", "DELETE", "/v2/{project_id}/groups/{id}"),
    "opentelekomcloud_smn_topic_v2": ("smn topics", "smn", "DELETE", "/v2/{project_id}/notifications/topics/{id}"),
}
"""The resource types of the OpenTelekomCloud provider a Terraform run of a lab run may make, with the REST delete
the end of the run sends for what Terraform left (docs/lab-creates.md, section Terraform). The client refuses a plan
that makes any other type: development adds it here with its delete first."""


def _refused(msg: str):
    return labadmin._refused(msg)


NO_TF_TENANT_LINE = ("refused: Terraform runs on the lab tenants only (tcp-10491, tcp-10497, tcp-10503), not on a "
                     "customer tenant")


def _open(svc, req: dict, uid: int, caller):
    """(project, alias, login, run, p) of an action of this module: the open run of the project on a lab tenant."""
    project = labadmin._project(svc, req, uid, caller)
    alias = req.get("tenant")
    if labadmin._is_customer(svc, alias):
        raise _refused(NO_TF_TENANT_LINE)
    _tenant, login = labadmin._tenant(svc, alias, project)
    p = svc.paths_fn()
    with svc.lab.lock:
        run = labadmin.open_run(p, project, alias)
    if run is None or req.get("run") != run["id"]:
        raise _refused(labadmin.NO_RUN_LINE % (project, alias, alias))
    return project, alias, login, run, p


def recorded_ids(run: dict) -> list[str]:
    """The ids the run recorded from Terraform and that are not removed yet: what a plan may change or delete."""
    return sorted({str(c.get("tf_id")) for c in run.get("created", []) if c.get("tf_id")
                   and c.get("state") in ("live", "failed", "unrecorded")})


def credential(svc, req: dict, uid: int, caller) -> dict:
    """The action credential: a temporary AK/SK and security token of the run's tenant, valid at most CRED_SECONDS."""
    project, alias, login, run, _p = _open(svc, req, uid, caller)
    region = labadmin._regions(svc, alias)[0]
    signer = labadmin.auth(svc, alias, login, region)
    seconds = CRED_SECONDS
    (ak, sk, token), _life = signer._security_token(max(CRED_MIN, seconds))
    info = signer.token(region)[1]
    svc._log(uid, alias, "admin", "CRED", "lab-run terraform", region, "ok %d s" % seconds, project)
    return {"ok": True, "run": run["id"], "tenant": alias, "project": project, "region": region,
            "seconds": seconds, "expires": time.time() + seconds,
            "access": ak, "secret": sk, "securitytoken": token,
            "auth_url": labadmin.iam_base(region, svc.endpoint) + "/v3",
            "project_name": region, "project_id": info.get("project_id"),
            "recorded": recorded_ids(run), "types": sorted(TF_DELETES)}


def _fill(template: str, row: dict) -> str | None:
    attrs = row.get("attrs") if isinstance(row.get("attrs"), dict) else {}
    out = template
    for key in re.findall(r"\{([a-z_]+)\}", template):
        if key == "project_id":
            continue
        value = row.get("id") if key == "id" else attrs.get(key)
        if not isinstance(value, str) or not TF_ID_RE.match(value):
            return None
        out = out.replace("{%s}" % key, value)
    return out


def entry(row: dict, region: str, folder: str) -> dict:
    """The create record of one resource of the state: its REST delete, or "not recorded" for a type outside
    TF_DELETES or a row without the attributes its delete needs."""
    rtype, rid = row["type"], row["id"]
    known = TF_DELETES.get(rtype)
    base = {"label": "terraform %s" % rtype, "name": row["address"][:128], "tf_id": rid, "tf_dir": folder,
            "tf_type": rtype}
    path = _fill(known[3], row) if known else None
    if not known or path is None:
        return dict(base, state="unrecorded", delete={"method": "POST", "service": "terraform",
                                                      "path": "/" + rtype, "region": region})
    label, service, method, _t = known
    delete = {"method": method, "service": service, "path": path, "region": region}
    if rtype == "opentelekomcloud_ecs_instance_v1":
        delete["body"] = {"servers": [{"id": rid}], "delete_publicip": True, "delete_volume": True}
    return dict(base, label="terraform %s" % label, state="live", delete=delete)


def _rows(req: dict) -> list[dict]:
    rows = req.get("resources")
    if not isinstance(rows, list) or len(rows) > MAX_RESOURCES:
        raise _refused("refused: resources is a list of at most %d rows of the state" % MAX_RESOURCES)
    out = []
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("type"), str) or not re.match(r"^[a-z0-9_]{1,80}$",
                                                                                         r["type"]) \
                or not isinstance(r.get("id"), str) or not TF_ID_RE.match(r["id"]) \
                or not isinstance(r.get("address"), str) or not TF_ADDRESS_RE.match(r["address"]):
            raise _refused("refused: a resource row has type, address and id of the state in their plain form")
        attrs = r.get("attrs") if isinstance(r.get("attrs"), dict) else {}
        out.append({"type": r["type"], "id": r["id"], "address": r["address"],
                    "attrs": {k: v for k, v in attrs.items() if isinstance(k, str) and re.match(r"^[a-z_]{1,40}$", k)
                              and isinstance(v, str) and TF_ID_RE.match(v)}})
    return out


def report(svc, req: dict, uid: int, caller) -> dict:
    """The action terraform: the state after an apply (record what is new) or a destroy (prove what left)."""
    project, alias, login, run, p = _open(svc, req, uid, caller)
    step, folder = req.get("step"), req.get("dir")
    if step not in ("applied", "destroyed"):
        raise _refused("refused: a terraform report is the step applied or destroyed")
    if not isinstance(folder, str) or not TF_DIR_RE.match(folder) or ".." in folder.split("/"):
        raise _refused("refused: the folder of a terraform report is a path inside the project folder")
    rows = _rows(req)
    region = labadmin._regions(svc, alias)[0]
    added, gone = [], []
    doubt: list[tuple] = []
    with svc.lab.lock:
        run = labadmin.open_run(p, project, alias) or run
        now_ids = {r["id"] for r in rows}
        have = {str(c.get("tf_id")) for c in run.get("created", []) if c.get("tf_id")
                and c.get("state") in ("live", "failed", "unrecorded", "kept")}
        n = len(run.get("created", []))
        for r in rows:
            if r["id"] in have:
                continue
            n += 1
            e = dict(entry(r, region, folder), n=n, at=labadmin._now())
            run.setdefault("created", []).append(e)
            have.add(r["id"])
            added.append(e)
        for c in run.get("created", []):
            if c.get("tf_dir") == folder and c.get("tf_id") and c["tf_id"] not in now_ids \
                    and c.get("state") in ("live", "failed", "unrecorded"):
                was = c["state"]
                c["state"] = "removed"
                c["removed_in"] = "terraform destroy"
                if was != "unrecorded":
                    c["unproven"] = True
                    doubt.append((run["id"], c.get("n"), dict(c.get("delete") or {})))
                gone.append(c)
        run.setdefault("terraform", []).append({"step": step, "dir": folder, "at": labadmin._now(),
                                                "resources": len(rows)})
        labadmin.save(p, run)
    labadmin._prove_now(svc, p, alias, login, run["id"], doubt)
    with svc.lab.lock:
        run = labadmin.open_run(p, project, alias) or run
        unproven = [c for c in run.get("created", []) if c.get("tf_dir") == folder and c.get("unproven")]
    svc._log(uid, alias, "admin", "TF %s" % step.upper(), "lab-run terraform", region,
             "%d new, %d gone" % (len(added), len(gone)), project)
    return {"ok": True, "run": run["id"], "step": step,
            "recorded": [{"n": e["n"], "label": e["label"], "name": e["name"], "state": e["state"]} for e in added],
            "removed": [{"n": c.get("n"), "label": c["label"], "name": c.get("name")} for c in gone],
            "unproven": [{"n": c.get("n"), "label": c["label"], "name": c.get("name")} for c in unproven]}
