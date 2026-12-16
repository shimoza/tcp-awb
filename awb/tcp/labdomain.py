"""Writes with the domain token of the admin login inside an open lab run (dev ask 2026-12-10-tcp-bqxi-12, the
owner's word of 2026-12-10: "давай гони тесты IAM на 503", with the domain-scoped login and not the key).

Exactly these, on a lab tenant only (never a customer tenant), each recorded with its end action:

    POST eps /v1.0/enterprise-projects                       an enterprise project whose name carries the project
                                                             code; the end disables it and keeps it by the owner's
                                                             word (an enterprise project cannot be deleted)
    POST eps /v1.0/enterprise-projects/{id}/action           {"action": "disable"} only, of a project of the run
    POST eps /v1.0/enterprise-projects/{id}/resources-migrate
                                                             moves resources this run made (live creates, by their
                                                             ids) into a project of the run or back into the default
                                                             project 0; nothing is deleted, the end deletes the
                                                             resources as before (ask 2026-12-14-tcp-bqxi-16, the
                                                             owner's word of 2026-12-16: "5 да")
    PUT, DELETE iam /v3.0/OS-PERMISSION/subjects/agency/scopes/enterprise-project/role-assignments
                                                             a role of an agency of the run on a project of the run;
                                                             the end sends the DELETE with the same assignment
    PUT, DELETE iam /v3.0/OS-PERMISSION/enterprise-projects/{ep}/groups/{group}/roles/{role}
                                                             the probe: a role of a group of the run on a project of
                                                             the run; the end sends the DELETE of the same path

A grant never names an administrator role (read by its id before the call). The end proves a grant gone when the
role assignments of the account (GET /v3.0/OS-PERMISSION/role-assignments) list it no more.
"""
from __future__ import annotations

import re

OWNER_WORD = "the owner's word of 2026-12-10"
EP_KEPT = "disabled, kept by %s (an enterprise project cannot be deleted)" % OWNER_WORD
EP_LABEL = "eps enterprise-projects"
AGENCY_LABEL = "iam agency-enterprise-project-roles"
GROUP_LABEL = "iam group-enterprise-project-roles"
ASSIGNMENTS = "/v3.0/OS-PERMISSION/role-assignments"
AGENCY_EP = "/v3.0/OS-PERMISSION/subjects/agency/scopes/enterprise-project/role-assignments"
EP_CREATE_RE = re.compile(r"^/v1\.0/enterprise-projects/?$")
EP_ACTION_RE = re.compile(r"^/v1\.0/enterprise-projects/([A-Za-z0-9-]{1,64})/action$")
EP_MIGRATE_RE = re.compile(r"^/v1\.0/enterprise-projects/([A-Za-z0-9-]{1,64})/resources-migrate$")
DEFAULT_EP = "0"
MAX_MIGRATE = 20
GROUP_EP_RE = re.compile(r"^/v3\.0/OS-PERMISSION/enterprise-projects/([A-Za-z0-9-]{1,64})/groups/([A-Za-z0-9-]{1,64})"
                         r"/roles/([A-Za-z0-9-]{1,64})$")
ID_RE = re.compile(r"^[A-Za-z0-9-]{1,64}$")
MAX_ASSIGNMENTS = 10
ADMIN_ROLES = frozenset(("te_admin", "secu_admin", "te_agency", "admin", "tenant administrator",
                         "security administrator", "agent operator", "full access", "fullaccess"))
"""Roles a grant of a run never names, compared without case; a role whose name starts with "IAM " counts too."""
CUSTOMER_LINE = "refused: the enterprise project and IAM writes of a lab run are for a lab tenant only"


def kind(method: str, service: str, path: str) -> str | None:
    """Which of the writes of this module a call is, None for any other call."""
    path = path.split("?", 1)[0]
    if service == "eps" and method == "POST":
        if EP_CREATE_RE.match(path):
            return "ep_create"
        if EP_ACTION_RE.match(path):
            return "ep_action"
        if EP_MIGRATE_RE.match(path):
            return "ep_migrate"
    if service == "iam" and method in ("PUT", "DELETE"):
        if path == AGENCY_EP:
            return "agency_grant" if method == "PUT" else "agency_revoke"
        if GROUP_EP_RE.match(path):
            return "group_grant" if method == "PUT" else "group_revoke"
    return None


def admin(names) -> bool:
    return any(isinstance(n, str) and (n.strip().lower() in ADMIN_ROLES or n.strip().lower().startswith("iam "))
               for n in names)


def _live(run: dict):
    return [c for c in run.get("created", []) if c.get("state") not in ("removed",)]


def run_projects(run: dict) -> set:
    """The enterprise projects the run made (a call of this module or Terraform)."""
    out = set()
    for c in _live(run):
        if c.get("label") == EP_LABEL or c.get("tf_type") == "opentelekomcloud_enterprise_project_v1":
            out.add(str(c.get("tf_id") or (c.get("delete") or {}).get("rid") or ""))
    return out - {""}


def _run_ids(run: dict, tf_type: str, label: str) -> set:
    out = set()
    for c in _live(run):
        if c.get("tf_type") == tf_type and c.get("tf_id"):
            out.add(str(c["tf_id"]))
        elif c.get("label") == label:
            out.add(str((c.get("delete") or {}).get("path") or "").rstrip("/").rsplit("/", 1)[-1])
    return out - {""}


def run_resource_ids(run: dict) -> set:
    """The ids of every live create of the run: a Terraform id, a recorded id or the last part of its delete path."""
    out = set()
    for c in _live(run):
        d = c.get("delete") or {}
        for v in (c.get("tf_id"), d.get("rid"), str(d.get("path") or "").split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]):
            if isinstance(v, str) and ID_RE.match(v):
                out.add(v)
    return out


def migrate_ids(body) -> list[str] | None:
    """The resource ids of a resources-migrate body: 1 to MAX_MIGRATE rows that each carry a resource_id, else None."""
    rows = body.get("resources") if isinstance(body, dict) else None
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_MIGRATE:
        return None
    out = []
    for r in rows:
        rid = r.get("resource_id") if isinstance(r, dict) else None
        if not isinstance(rid, str) or not ID_RE.match(rid):
            return None
        out.append(rid)
    return out


def run_groups(run: dict) -> set:
    return _run_ids(run, "opentelekomcloud_identity_group_v3", "iam groups")


def run_agencies(run: dict) -> set:
    return _run_ids(run, "opentelekomcloud_identity_agency_v3", "iam agencies")


def assignments(body) -> list[dict] | None:
    """The role_assignments of an agency grant or revoke: 1 to MAX_ASSIGNMENTS rows of three ids, else None."""
    rows = body.get("role_assignments") if isinstance(body, dict) else None
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ASSIGNMENTS:
        return None
    out = []
    for r in rows:
        if not isinstance(r, dict) or set(r) != {"agency_id", "enterprise_project_id", "role_id"} \
                or not all(isinstance(v, str) and ID_RE.match(v) for v in r.values()):
            return None
        out.append(dict(r))
    return out


def refusal(k: str, run: dict, project: str, path: str, body, role_names) -> str | None:
    """Why the write `k` may not go out in `run`, None when it may. `role_names(role_id)` reads the names of a role
    (None when the read fails)."""
    projects = run_projects(run)
    if k == "ep_create":
        name = body.get("name") if isinstance(body, dict) else None
        if not isinstance(name, str) or project not in name:
            return "refused: the name of an enterprise project of a lab run carries %s" % project
        return None
    if k == "ep_action":
        ep = EP_ACTION_RE.match(path.split("?", 1)[0]).group(1)
        if body != {"action": "disable"}:
            return "refused: the action of an enterprise project in a lab run is {\"action\": \"disable\"} only"
        if ep not in projects:
            return "refused: %s is not an enterprise project this run made" % ep
        return None
    if k == "ep_migrate":
        ep = EP_MIGRATE_RE.match(path.split("?", 1)[0]).group(1)
        if ep != DEFAULT_EP and ep not in projects:
            return "refused: %s is not an enterprise project this run made, nor the default project 0" % ep
        ids = migrate_ids(body)
        if ids is None:
            return "refused: resources is a list of 1 to %d rows, each with a resource_id" % MAX_MIGRATE
        mine = run_resource_ids(run)
        for rid in ids:
            if rid not in mine:
                return "refused: %s is not a resource this run made" % rid
        return None
    if k in ("agency_grant", "agency_revoke"):
        rows = assignments(body)
        if rows is None:
            return ("refused: role_assignments is a list of 1 to %d rows of agency_id, enterprise_project_id and "
                    "role_id" % MAX_ASSIGNMENTS)
        agencies = run_agencies(run)
        for r in rows:
            if r["enterprise_project_id"] not in projects:
                return "refused: %s is not an enterprise project this run made" % r["enterprise_project_id"]
            if r["agency_id"] not in agencies:
                return "refused: %s is not an agency this run made" % r["agency_id"]
        roles = [r["role_id"] for r in rows] if k == "agency_grant" else []
    else:
        ep, group, role = GROUP_EP_RE.match(path.split("?", 1)[0]).groups()
        if ep not in projects:
            return "refused: %s is not an enterprise project this run made" % ep
        if group not in run_groups(run):
            return "refused: %s is not a group this run made" % group
        roles = [role] if k == "group_grant" else []
    for role in sorted(set(roles)):
        names = role_names(role)
        if names is None:
            return "refused: the role %s cannot be read, so it is not granted" % role
        if admin(names):
            return "refused: a lab run never grants the administrator role %s" % [n for n in names if n][0]
    return None


def _proof(query: dict) -> dict:
    return {"path": ASSIGNMENTS, "query": dict({"domain_id": "{domain_id}"}, **query)}


def entries(k: str, path: str, data, body, region: str) -> list[dict]:
    """The records of a successful write `k` with their end actions ([] for a revoke or an action)."""
    if k == "ep_create":
        ep = (data or {}).get("enterprise_project") if isinstance(data, dict) else None
        ep = ep if isinstance(ep, dict) else (data if isinstance(data, dict) else {})
        rid, name = ep.get("id"), str(ep.get("name") or (body or {}).get("name") or "")[:128]
        if not isinstance(rid, str) or not ID_RE.match(rid):
            return [{"label": EP_LABEL, "name": name or "enterprise project", "state": "unrecorded",
                     "delete": {"method": "POST", "service": "eps", "path": "/v1.0/enterprise-projects",
                                "region": region}}]
        action = "/v1.0/enterprise-projects/%s/action" % rid
        return [{"label": EP_LABEL, "name": name, "kept_if": "done", "kept_word": EP_KEPT,
                 "delete": {"method": "POST", "service": "eps", "path": action, "body": {"action": "disable"},
                            "scope": "domain", "check": "eps", "rid": rid, "region": region,
                            "read": {"path": "/v1.0/enterprise-projects/%s" % rid}}}]
    if k == "agency_grant":
        out = []
        for r in assignments(body) or []:
            out.append({"label": AGENCY_LABEL,
                        "name": ("agency %s on %s, role %s" % (r["agency_id"], r["enterprise_project_id"],
                                                                r["role_id"]))[:128],
                        "delete": {"method": "DELETE", "service": "iam", "path": AGENCY_EP,
                                   "body": {"role_assignments": [r]}, "region": region, "check": "ep_roles",
                                   "rid": "%s:%s:%s" % (r["agency_id"], r["enterprise_project_id"], r["role_id"]),
                                   "read": _proof({"subject.agency_id": r["agency_id"],
                                                   "scope.enterprise_projects_id": r["enterprise_project_id"],
                                                   "role_id": r["role_id"]})}})
        return out
    if k == "group_grant":
        ep, group, role = GROUP_EP_RE.match(path.split("?", 1)[0]).groups()
        return [{"label": GROUP_LABEL, "name": ("group %s on %s, role %s" % (group, ep, role))[:128],
                 "delete": {"method": "DELETE", "service": "iam", "path": path.split("?", 1)[0], "region": region,
                            "check": "ep_roles", "rid": "%s:%s:%s" % (group, ep, role),
                            "read": _proof({"subject.group_id": group, "scope.enterprise_projects_id": ep,
                                            "role_id": role})}}]
    return []


def revokes(d: dict, method: str, service: str, path: str, body) -> bool | None:
    """For a recorded grant of this module: True when the call takes it back, False when not; None for any other
    record (the caller decides)."""
    if d.get("check") != "ep_roles":
        return None
    if method != "DELETE" or service != "iam" or path.split("?", 1)[0] != d.get("path"):
        return False
    if d.get("path") != AGENCY_EP:
        return True
    want = (d.get("body") or {}).get("role_assignments") or []
    return bool(want) and all(w in (assignments(body) or []) for w in want)


def gone(raw_data) -> bool:
    """True when the role assignments answer lists nothing (the grant is taken back)."""
    if not isinstance(raw_data, dict):
        return False
    rows = raw_data.get("role_assignments")
    return isinstance(rows, list) and not rows
