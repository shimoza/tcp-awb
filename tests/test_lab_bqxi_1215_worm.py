"""Asks of tcp-bqxi of 2026-12-15 (-6, -7, -9): a role assignment of a plan may go to a group the same plan imports
from the run's own creates or that the run made by a call; the notification_name of a CTS key event notification
may carry the project code with underscores (CTS takes no hyphen there); OBS object lock and retention are signed
sub-resources, a lab run sets the WORM policy only on a bucket it made, and its end leaves an object under retention
and its bucket with the retain-until date instead of looping on them. The IAM and the API are the stand-in of
tests/test_lr_lab_runs.py. Every name and id is invented.
"""
from __future__ import annotations

import base64
import hashlib
import hmac

from awb import labterraform, obs
from awb.tcp import cloud, labadmin, labobs, labtf
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import _plan, _resource
from tests.test_lab_tf_rights import ROLE_ADMIN, ROLE_OK, _assignment, _with_roles
from tests.test_lr_lab_runs import OTHER, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

GROUP_T = "opentelekomcloud_identity_group_v3"
CTS_T = "opentelekomcloud_cts_event_notification_v3"
TYPES = sorted(labtf.TF_DELETES)


def _import(rid):
    change = _resource(GROUP_T, "%s-ops-%s" % (PROJECT, rid[-2:]), rid, tags=None, actions=("no-op",))
    change["change"]["importing"] = {"id": rid}
    return change


def _readonly(group):
    rc = _assignment(group, ROLE_OK)
    rc["address"] = "%s.ro_%s" % (rc["type"], group[-2:])
    rc["change"]["after"]["all_projects"] = True
    return rc


# ---------------------------------------------------------------- ask -6: a grant to a group the run made by a call


def test_a_grant_to_a_group_the_plan_imports_from_the_run_passes():
    groups = ["%032x" % n for n in (0x9a1, 0x9a2, 0x9a3)]
    plan = _with_roles(_plan(*[_import(g) for g in groups], *[_readonly(g) for g in groups]))
    assert labterraform.plan_check(plan, PROJECT, [], TYPES, importable={GROUP_T: groups}) == []
    # a group the run made by a call and this plan does not import passes the same way
    plan = _with_roles(_plan(_readonly(groups[0])))
    assert labterraform.plan_check(plan, PROJECT, [], TYPES, importable={GROUP_T: groups}) == []


def test_a_grant_to_a_group_not_of_the_run_and_an_admin_role_stay_refused():
    mine, foreign = "%032x" % 0x9b1, "%032x" % 0x9b2
    imp = {GROUP_T: [mine]}

    def text(*changes, importable=imp):
        return " ".join(labterraform.plan_check(_with_roles(_plan(*changes)), PROJECT, [], TYPES,
                                                importable=importable))
    assert "a group this run did not make" in text(_readonly(foreign))
    # an id listed for another type is no group of the run
    assert "a group this run did not make" in text(_readonly(foreign),
                                                   importable={"opentelekomcloud_identity_provider": [foreign]})
    assert "a group this run did not make" in text(_readonly(mine), importable=None)
    assert "administrator role te_admin" in text(_import(mine), _assignment(mine, ROLE_ADMIN))
    assert "a role assignment to a user" in text(_assignment(mine, ROLE_OK, user="%032x" % 0x9b3))


# ---------------------------------------------------------------- ask -7: the project code with underscores


def _cts(name):
    return _resource(CTS_T, "n", tags=None, extra={"notification_name": name})


def test_a_cts_notification_name_takes_the_project_code_with_underscores():
    under = PROJECT.replace("-", "_")
    for name in ("%s_lz2_identity_alerts" % under, "%s-alerts" % PROJECT):
        assert labterraform.plan_check(_plan(_cts(name)), PROJECT, [], TYPES) == []


def test_the_underscore_form_holds_only_for_the_own_code_and_only_where_the_platform_wants_it():
    other = OTHER.replace("-", "_")
    out = " ".join(labterraform.plan_check(_plan(_cts("%s_lz2_identity_alerts" % other)), PROJECT, [], TYPES))
    assert "notification_name does not carry %s" % PROJECT in out
    out = " ".join(labterraform.plan_check(_plan(_cts("lz2_identity_alerts")), PROJECT, [], TYPES))
    assert "does not carry" in out
    # an SMN topic takes a hyphen: there the underscore form is still refused
    topic = _resource("opentelekomcloud_smn_topic_v2", "%s_topic" % PROJECT.replace("-", "_"))
    assert "its name does not carry %s" % PROJECT in " ".join(
        labterraform.plan_check(_plan(topic), PROJECT, [], TYPES))


# ---------------------------------------------------------------- ask -9: OBS object lock and retention


def test_object_lock_and_retention_are_signed_sub_resources():
    client = cloud.Client(obs.Keys("AKFAKE", "sk-fake"), "eu-de", endpoint="http://127.0.0.1:9")
    o, key, sub, url = client.obs_call("/%s-lock" % PROJECT, {"object-lock": ""})
    assert sub == "object-lock" and url.endswith("/%s-lock/?object-lock" % PROJECT)
    headers: dict[str, str] = {}
    o.sign("GET", key, headers, sub)
    text = "GET\n\n\n%s\n/%s-lock/?object-lock" % (headers["Date"], PROJECT)
    mac = base64.b64encode(hmac.new(b"sk-fake", text.encode(), hashlib.sha1).digest()).decode()
    assert headers["Authorization"] == "OBS AKFAKE:%s" % mac
    _o, key, sub, url = client.obs_call("/%s-lock/a/b.txt" % PROJECT, {"retention": "", "versionId": "v1"})
    assert key == "a/b.txt" and sub == "retention&versionId=v1"


def test_the_object_lock_body_goes_as_xml_only_with_its_call():
    body = {"ObjectLockConfiguration": {"ObjectLockEnabled": "Enabled",
                                        "Rule": {"DefaultRetention": {"Mode": "COMPLIANCE", "Days": 1}}}}
    data, kind = obs.request_body(body, "PUT", {"object-lock": ""})
    assert kind == "application/xml" and data == (
        b"<ObjectLockConfiguration><ObjectLockEnabled>Enabled</ObjectLockEnabled><Rule><DefaultRetention>"
        b"<Mode>COMPLIANCE</Mode><Days>1</Days></DefaultRetention></Rule></ObjectLockConfiguration>")
    for method, query in (("PUT", {"tagging": ""}), ("POST", {"object-lock": ""})):
        try:
            obs.request_body(body, method, query)
        except obs.OBSError as err:
            assert "does not belong" in str(err)
        else:
            raise AssertionError("an object lock body outside PUT ?object-lock")


LOCK = {"ObjectLockConfiguration": {"ObjectLockEnabled": "Enabled",
                                    "Rule": {"DefaultRetention": {"Mode": "COMPLIANCE", "Days": 1}}}}


def test_a_run_sets_object_lock_only_on_a_bucket_it_made(session, fake, monkeypatch):  # noqa: F811
    svc, uid = session
    sent = []
    real = labadmin._http

    def spy(method, url, headers, data, timeout=labadmin.CALL_TIMEOUT):
        sent.append((method, url, dict(headers), data))
        return real(method, url, headers, data, timeout)
    monkeypatch.setattr(labadmin, "_http", spy)
    run = run_op(svc, uid, "start")["run"]
    bucket = "%s-worm-1" % PROJECT
    made = lab_call(svc, uid, "PUT", "obs", "/" + bucket, run, headers={labadmin.LOCK_HEADER: "true"})
    assert made["status"] == 201 and made["created"] == ["obs bucket"]
    put = lab_call(svc, uid, "PUT", "obs", "/" + bucket, run, query={"object-lock": ""}, body=LOCK)
    assert put["ok"] and put["status"] == 201
    method, url, headers, data = sent[-1]
    assert method == "PUT" and url.endswith("/%s/?object-lock" % bucket)
    assert headers["Content-Type"] == "application/xml" and data.startswith(b"<ObjectLockConfiguration>")
    assert _signature_holds(fake, method, headers, "/%s/?object-lock" % bucket)
    got = lab_call(svc, uid, "GET", "obs", "/" + bucket, run, query={"object-lock": ""})
    assert got["ok"]
    read = lab_call(svc, uid, "GET", "obs", "/%s/a.txt" % bucket, run, query={"retention": ""})
    assert read["ok"] and sent[-1][1].endswith("/%s/a.txt?retention" % bucket)
    record = next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)
    assert [c.get("worm") for c in record["created"] if c["label"] == "obs bucket"] == [True]
    # refusals that stay: a bucket of the project the run did not make, a bucket of another project, a write of
    # ?retention, the object lock below an object
    n = len(sent)
    for path, method, query, word in (
            ("/%s-kept-1" % PROJECT, "PUT", {"object-lock": ""}, "a bucket this run made"),
            ("/%s-other-1" % OTHER, "PUT", {"object-lock": ""}, "neither"),
            ("/%s/a.txt" % bucket, "PUT", {"retention": ""}, "read only"),
            ("/%s/a.txt" % bucket, "PUT", {"object-lock": ""}, "a bucket this run made")):
        answer = lab_call(svc, uid, method, "obs", path, run, query=query, body=LOCK)
        assert not answer["ok"] and word in answer["error"], (path, answer)
    assert len(sent) == n                       # nothing of them went out


def _signature_holds(fake, method, headers, resource):  # noqa: F811
    """True when the Authorization of `headers` signs `resource` with the secret of the temporary key it names."""
    ak, _, sig = headers["Authorization"][4:].partition(":")
    lower = {k.lower(): v for k, v in headers.items()}
    text = "\n".join([method, lower.get("content-md5", ""), lower.get("content-type", ""), lower["date"]]) + "\n"
    text += "".join("%s:%s\n" % (k, str(v).strip()) for k, v in sorted(lower.items()) if k.startswith("x-obs-"))
    mac = hmac.new(fake.creds[ak][0].encode(), (text + resource).encode(), hashlib.sha1).digest()
    return base64.b64encode(mac).decode() == sig


def _worm_store(monkeypatch, bucket, versions, held):
    """OBS of a WORM bucket for labobs._Obs.small: GET ?versions lists `versions` (key, id, marker), a DELETE by
    version id answers 403 for an id in `held` (id: retain-until) and 204 else; a HEAD by version id answers the
    retain-until header. Every other call goes to the stand-in."""
    real = labobs._Obs.small
    seen = []

    def small(self, method, path, query=None, headers=None, data=None):
        q = dict(query or {})
        seen.append((method, path, q))
        if path == "/" + bucket and "versions" in q:
            rows = "".join("<%s><Key>%s</Key><VersionId>%s</VersionId></%s>" % (
                "DeleteMarker" if m else "Version", k, v, "DeleteMarker" if m else "Version") for k, v, m in versions)
            return 200, {}, ("<ListVersionsResult><IsTruncated>false</IsTruncated>%s</ListVersionsResult>"
                             % rows).encode()
        if "versionId" in q and method == "DELETE":
            return (403, {}, b"<Error><Code>AccessDenied</Code></Error>") if q["versionId"] in held \
                else (204, {}, b"")
        if "versionId" in q and method == "HEAD":
            until = held.get(q["versionId"])
            return 200, ({labobs.RETAIN_HEADER: until} if until else {}), b""
        return real(self, method, path, query, headers, data)
    monkeypatch.setattr(labobs._Obs, "small", small)
    return seen


def _worm_run(svc, uid, bucket):  # noqa: F811
    run = run_op(svc, uid, "start")["run"]
    assert lab_call(svc, uid, "PUT", "obs", "/" + bucket, run)["created"] == ["obs bucket"]
    for key in ("keep.txt", "free.txt"):
        assert lab_call(svc, uid, "PUT", "obs", "/%s/%s" % (bucket, key), run, body="x")["created"] == ["obs object"]
    assert lab_call(svc, uid, "PUT", "obs", "/" + bucket, run, query={"object-lock": ""}, body=LOCK)["ok"]
    return run


def test_the_end_leaves_an_object_under_retention_and_its_bucket_with_the_date(session, fake, monkeypatch):  # noqa: F811
    svc, uid = session
    bucket = "%s-worm-2" % PROJECT
    _worm_run(svc, uid, bucket)
    seen = _worm_store(monkeypatch, bucket, [("keep.txt", "v1", False), ("free.txt", "v2", False),
                                             ("free.txt", "v3", True)], {"v1": "2099-01-01T00:00:00.000Z"})
    ended = run_op(svc, uid, "end")
    assert ended["ok"]
    left = {f["name"]: f["error"] for f in ended["failed"]}
    assert set(left) == {bucket, "keep.txt"}
    assert left["keep.txt"] == labobs.WORM_OBJECT_LINE % "2099-01-01T00:00:00Z"
    assert left[bucket] == labobs.WORM_BUCKET_LINE % "2099-01-01T00:00:00Z"
    assert "the owner deletes" in left["keep.txt"] and "the owner deletes" in left[bucket]
    assert [r["name"] for r in ended["removed"]] == ["free.txt"]
    # no plain delete of the bucket or of an object went out, and no second pass: one delete per version
    assert fake.deleted == []
    assert sorted(q["versionId"] for m, _p, q in seen if m == "DELETE") == ["v1", "v2", "v3"]
    record = next(r for r in labadmin.load_runs(svc.paths_fn()) if r["state"] == "ended")
    rows = {c["name"]: c for c in record["created"]}
    assert rows[bucket]["state"] == rows["keep.txt"]["state"] == "left"
    assert rows[bucket]["retain_until"] == "2099-01-01T00:00:00Z"


def test_the_end_of_a_worm_bucket_without_retention_deletes_it(session, fake, monkeypatch):  # noqa: F811
    svc, uid = session
    bucket = "%s-worm-3" % PROJECT
    _worm_run(svc, uid, bucket)
    _worm_store(monkeypatch, bucket, [("keep.txt", "v1", False), ("free.txt", "v2", False)],
                {"v1": "2001-01-01T00:00:00.000Z"})
    ended = run_op(svc, uid, "end")
    # a refused version whose date is past is no retention: the plain delete of the end takes the object up
    assert [f["name"] for f in ended["failed"]] == []
    assert fake.deleted[-1] == "/" + bucket
