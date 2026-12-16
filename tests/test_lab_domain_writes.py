"""Enterprise project and IAM writes with the domain token in a lab run (dev ask 2026-12-10-tcp-bqxi-12, the
owner's word of 2026-12-10): an enterprise project of the run, a role of an agency or a group of the run on it, each
recorded with its end action, nothing broader and never on a customer tenant. The IAM and EPS answers are a stand-in;
every name and id here is invented.
"""
from __future__ import annotations

import json
import urllib.parse

import pytest

from awb.tcp import labadmin, labdomain
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

EP = "%08x-aaaa-4aaa-8aaa-%012x" % (0x901, 0x901)
OTHER_EP = "%08x-bbbb-4bbb-8bbb-%012x" % (0x902, 0x902)
ROLE_OK = "%032x" % 0x903
ROLE_ADMIN = "%032x" % 0x904
ROLES = {ROLE_OK: ("kms_adm_ep", "KMS Administrator"), ROLE_ADMIN: ("te_admin", "Tenant Administrator")}


class Iam:
    """EPS and the IAM permission paths of the ask, as the stand-in answers them."""

    def __init__(self):
        self.projects: dict[str, str] = {}
        self.grants: list[tuple] = []

    def __call__(self, method, path, query, body):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
        if method == "POST" and path == "/v1.0/enterprise-projects":
            self.projects[EP] = "1"
            return 201, {"enterprise_project": {"id": EP, "name": body["name"]}}
        if path.startswith("/v1.0/enterprise-projects/"):
            ep = path.split("/")[3]
            if ep not in self.projects:
                return 404, {"error_msg": "not found"}
            if method == "POST" and path.endswith("/action"):
                self.projects[ep] = "2" if body == {"action": "disable"} else "1"
                return 204, None
            return 200, {"enterprise_project": {"id": ep, "status": int(self.projects[ep])}}
        if method == "GET" and path.startswith("/v3/roles/"):
            names = ROLES.get(path.rsplit("/", 1)[1])
            return (200, {"role": {"name": names[0], "display_name": names[1]}}) if names else (404, {})
        if path == labdomain.AGENCY_EP:
            if method == "GET":
                return 404, {"error_msg": "not found"}
            rows = [("agency", r["agency_id"], r["enterprise_project_id"], r["role_id"])
                    for r in body["role_assignments"]]
            if method == "PUT":
                self.grants += [r for r in rows if r not in self.grants]
            else:
                self.grants = [g for g in self.grants if g not in rows]
            return 204, None
        if labdomain.GROUP_EP_RE.match(path):
            ep, group, role = labdomain.GROUP_EP_RE.match(path).groups()
            row = ("group", group, ep, role)
            if method == "GET":
                return 404, {"error_msg": "not found"}
            if method == "PUT" and row not in self.grants:
                self.grants.append(row)
            elif method == "DELETE":
                self.grants = [g for g in self.grants if g != row]
            return 204, None
        if method == "GET" and path == labdomain.ASSIGNMENTS:
            assert q.get("domain_id") and "{" not in q["domain_id"]
            who = ("agency", q.get("subject.agency_id")) if "subject.agency_id" in q else ("group",
                                                                                           q.get("subject.group_id"))
            rows = [g for g in self.grants if g[:2] == who and g[2] == q.get("scope.enterprise_projects_id")
                    and g[3] == q.get("role_id")]
            return 200, {"role_assignments": [{"role": {"id": g[3]}} for g in rows], "total_num": len(rows)}
        return None


@pytest.fixture
def lab(session, fake):  # noqa: F811
    svc, uid = session
    iam = Iam()
    fake.extra = iam
    run = run_op(svc, uid, "start")["run"]
    group = lab_call(svc, uid, "POST", "iam", "/v3/groups", run, body={"group": {"name": "%s-ops" % PROJECT}})
    agency = lab_call(svc, uid, "POST", "iam", "/v3.0/OS-AGENCY/agencies", run,
                      body={"agency": {"name": "%s-agency" % PROJECT}})
    gid = group["data"]["group"]["id"]
    aid = next(iter(agency["data"].values()))["id"]
    return svc, uid, run, iam, gid, aid


def _ep(svc, uid, run, name="%s-lzr2" % PROJECT):  # noqa: F811
    return lab_call(svc, uid, "POST", "eps", "/v1.0/enterprise-projects", run, scope="domain", body={"name": name})


def _grant(aid, ep=EP, role=ROLE_OK):
    return {"role_assignments": [{"agency_id": aid, "enterprise_project_id": ep, "role_id": role}]}


def _record(svc, run):  # noqa: F811
    return next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)


def test_domain_the_project_and_its_grants_are_recorded_and_the_end_takes_them_back(lab):
    svc, uid, run, iam, gid, aid = lab
    made = _ep(svc, uid, run)
    assert made["ok"] and made["created"] == [labdomain.EP_LABEL]
    put = lab_call(svc, uid, "PUT", "iam", labdomain.AGENCY_EP, run, body=_grant(aid))
    probe = lab_call(svc, uid, "PUT", "iam", "/v3.0/OS-PERMISSION/enterprise-projects/%s/groups/%s/roles/%s"
                     % (EP, gid, ROLE_OK), run, scope="domain")
    assert put["ok"] and put["created"] == [labdomain.AGENCY_LABEL]
    assert probe["ok"] and probe["created"] == [labdomain.GROUP_LABEL]
    assert len(iam.grants) == 2
    ended = run_op(svc, uid, "end")
    assert ended["ok"], ended
    assert iam.grants == [] and iam.projects[EP] == "2"            # the grants taken back, the project disabled
    rows = {c["label"]: c for c in _record(svc, run)["created"]}
    assert rows[labdomain.AGENCY_LABEL]["state"] == "removed" and rows[labdomain.GROUP_LABEL]["state"] == "removed"
    ep = rows[labdomain.EP_LABEL]
    assert ep["state"] == "kept" and "the owner's word of 2026-12-10" in ep["reason"]


def test_domain_a_revoke_of_the_session_closes_only_its_own_grant(lab):
    svc, uid, run, iam, gid, aid = lab
    _ep(svc, uid, run)
    lab_call(svc, uid, "PUT", "iam", labdomain.AGENCY_EP, run, body=_grant(aid))
    rows = lambda: [c for c in _record(svc, run)["created"] if c["label"] == labdomain.AGENCY_LABEL]  # noqa: E731
    gone = lab_call(svc, uid, "DELETE", "iam", labdomain.AGENCY_EP, run, body=_grant(aid))
    assert gone["ok"] and [c["state"] for c in rows()] == ["removed"]
    assert iam.grants == []


@pytest.mark.parametrize("call,word", [
    (("POST", "eps", "/v1.0/enterprise-projects", {"name": "plain-lzr2"}), "carries %s" % PROJECT),
    (("POST", "eps", "/v1.0/enterprise-projects/%s/action" % EP, {"action": "enable"}), "disable\"} only"),
    (("POST", "eps", "/v1.0/enterprise-projects/%s/action" % OTHER_EP, {"action": "disable"}),
     "not an enterprise project this run made"),
    (("PUT", "iam", labdomain.AGENCY_EP, "OTHER_EP"), "not an enterprise project this run made"),
    (("PUT", "iam", labdomain.AGENCY_EP, "OTHER_AGENCY"), "not an agency this run made"),
    (("PUT", "iam", labdomain.AGENCY_EP, "ADMIN"), "administrator role te_admin"),
    (("PUT", "iam", labdomain.AGENCY_EP, {"role_assignments": []}), "a list of 1 to"),
    (("PUT", "iam", "GROUP_PROBE_OTHER", None), "not a group this run made"),
    # the owner's word of 2026-12-16 ("5 да", ask 2026-12-14-tcp-bqxi-16) lets resources-migrate of the run's own
    # resources pass; an empty body still goes nowhere (tests/test_lab_ep_migrate_1216.py has the rest)
    (("POST", "eps", "/v1.0/enterprise-projects/%s/resources-migrate" % EP, {}), "resources is a list"),
])
def test_domain_nothing_broader_goes_out(lab, call, word):
    svc, uid, run, iam, gid, aid = lab
    _ep(svc, uid, run)
    method, service, path, body = call
    body = {"OTHER_EP": _grant(aid, ep=OTHER_EP), "OTHER_AGENCY": _grant("c" * 32),
            "ADMIN": _grant(aid, role=ROLE_ADMIN)}.get(body, body) if isinstance(body, str) else body
    if path == "GROUP_PROBE_OTHER":
        path = "/v3.0/OS-PERMISSION/enterprise-projects/%s/groups/%s/roles/%s" % (EP, "d" * 32, ROLE_OK)
    before = list(iam.grants)
    answer = lab_call(svc, uid, method, service, path, run, scope="domain", body=body)
    assert not answer["ok"] and word in answer["error"], answer
    assert iam.grants == before and set(iam.projects.values()) == {"1"}


def test_domain_never_on_a_customer_tenant(lab, monkeypatch):
    svc, uid, run, iam, gid, aid = lab
    real_is, real_tenant = labadmin._is_customer, labadmin._tenant

    def tenant(*a):
        # the tenant's own checks see the lab tenant; the rest of the call takes it for a customer tenant
        labadmin._is_customer = real_is
        try:
            return real_tenant(*a)
        finally:
            labadmin._is_customer = lambda svc, alias: True
    monkeypatch.setattr(labadmin, "_tenant", tenant)
    monkeypatch.setattr(labadmin, "_is_customer", lambda svc, alias: True)
    answer = _ep(svc, uid, run)
    assert not answer["ok"] and answer["error"] == labdomain.CUSTOMER_LINE and iam.projects == {}


def test_domain_the_records_name_their_end_action():
    ep = labdomain.entries("ep_create", "/v1.0/enterprise-projects", {"enterprise_project": {"id": EP, "name": "x"}},
                           {"name": "x"}, "eu-de")[0]
    assert ep["delete"] == {"method": "POST", "service": "eps", "path": "/v1.0/enterprise-projects/%s/action" % EP,
                            "body": {"action": "disable"}, "scope": "domain", "check": "eps", "rid": EP,
                            "region": "eu-de", "read": {"path": "/v1.0/enterprise-projects/%s" % EP}}
    assert ep["kept_if"] == "done" and ep["kept_word"] == labdomain.EP_KEPT
    grant = labdomain.entries("agency_grant", labdomain.AGENCY_EP, None, _grant("a" * 32), "eu-de")[0]
    assert grant["delete"]["method"] == "DELETE" and grant["delete"]["body"] == _grant("a" * 32)
    assert grant["delete"]["read"]["query"]["domain_id"] == "{domain_id}"
    assert labdomain.entries("agency_revoke", labdomain.AGENCY_EP, None, _grant("a" * 32), "eu-de") == []
    assert json.dumps(grant)                                          # a record is plain JSON
