"""Record sweep of 2026-12-22 (build/OPEN.md item of 2026-12-05: a DLI queue create was not recorded, a subnet
rename counted as created and kept). Both were fixed on 2026-12-05; this file holds the same class in the other
create and rename paths, found by running every POST, PUT and PATCH of the public API reference of T Cloud Public
(TCP) through `labadmin.creates`:

- a create that answers its id under a key of its own (Auto Scaling, DMS, FunctionGraph, DLI, DeH) was a 200 without
  `id`: nothing was recorded and the run end left the resource;
- a PUT or PATCH below a platform id (PUT rds /v3/{project_id}/instances/{id}/name) sets a part of a resource that
  is there. The read before it answers 404 (the path is no read route), so it was recorded as a create of the
  resource's kind and the end sent a DELETE to the setting.

The platform is a stand-in function in place of labadmin._http: no socket is used. Every id here is invented."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from awb import labruns
from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_end_lts_iam import Api
from tests.test_lr_lab_runs import P_DE, fake, lab_call, run_op, session, svc  # noqa: F401

DOC = Path(__file__).resolve().parents[1] / "docs" / "lab-creates.md"


def _u(n: int) -> str:
    return "%08x-0000-4000-8000-%012x" % (n, n)


U1, U2 = _u(0x51), _u(0x62)
RDS = "%032x" % 0x7d5 + "in01"
URN = "urn:fss:eu-de:%s:function:default:lr-fn:latest" % P_DE
AS = "/autoscaling-api/v1/%s" % P_DE

# (name, service, path, body, answer, id field, label, delete path)
NAMED = [
    ("AS group", "as", AS + "/scaling_group", None, {"scaling_group_id": U1}, "scaling_group_id",
     "as scaling_group", AS + "/scaling_group/" + U1),
    ("AS configuration", "as", AS + "/scaling_configuration", None, {"scaling_configuration_id": U1},
     "scaling_configuration_id", "as scaling_configuration", AS + "/scaling_configuration/" + U1),
    ("AS policy", "as", AS + "/scaling_policy", None, {"scaling_policy_id": U1}, "scaling_policy_id",
     "as scaling_policy", AS + "/scaling_policy/" + U1),
    ("AS policy (v2)", "as", "/autoscaling-api/v2/%s/scaling_policy" % P_DE, None, {"scaling_policy_id": U1},
     "scaling_policy_id", "as scaling_policy", AS + "/scaling_policy/" + U1),
    ("DMS instance", "dms", "/v2/%s/instances" % P_DE, None, {"instance_id": U1}, "instance_id",
     "dms instances", "/v2/%s/instances/%s" % (P_DE, U1)),
    ("DMS instance (engine path)", "dms", "/v2/kafka/%s/instances" % P_DE, None, {"instance_id": U1}, "instance_id",
     "dms instances", "/v2/%s/instances/%s" % (P_DE, U1)),
    ("FunctionGraph function", "functiongraph", "/v2/%s/fgs/functions" % P_DE, None,
     {"func_urn": URN, "func_name": "lr-fn"}, "func_urn", "functiongraph functions",
     "/v2/%s/fgs/functions/%s" % (P_DE, URN)),
    ("DLI enhanced connection", "dli", "/v2.0/%s/datasource/enhanced-connections" % P_DE, None,
     {"is_success": True, "connection_id": U1}, "connection_id", "dli enhanced-connections",
     "/v2.0/%s/datasource/enhanced-connections/%s" % (P_DE, U1)),
    ("DLI elastic resource pool", "dli", "/v3/%s/elastic-resource-pools" % P_DE, None,
     {"is_success": True, "elastic_resource_pool_name": "lr_pool"}, "elastic_resource_pool_name",
     "dli elastic-resource-pools", "/v3/%s/elastic-resource-pools/lr_pool" % P_DE),
    ("DLI database", "dli", "/v1.0/%s/databases" % P_DE, {"database_name": "lr_db"}, {"is_success": True},
     "database_name of the request", "dli databases", "/v1.0/%s/databases/lr_db" % P_DE),
    ("DLI Flink job", "dli", "/v1.0/%s/streaming/flink-jobs" % P_DE, None,
     {"is_success": True, "job": {"job_id": 138, "status_name": "job_init"}}, "job.job_id", "dli flink-jobs",
     "/v1.0/%s/streaming/jobs/138" % P_DE),
    ("DeH host", "deh", "/v1.0/%s/dedicated-hosts" % P_DE, None, {"dedicated_host_ids": [U1]},
     "dedicated_host_ids", "deh dedicated-hosts", "/v1.0/%s/dedicated-hosts/%s" % (P_DE, U1)),
]


@pytest.mark.parametrize("case", NAMED, ids=[c[0] for c in NAMED])
def test_a_create_that_answers_its_own_id_key_is_recorded_with_its_delete(case):
    _name, service, path, body, answer, _field, label, dpath = case
    made = labadmin.creates("POST", service, path, {}, 200, answer, "eu-de", body=body)
    assert [(m["label"], m.get("state", "live"), m["delete"]["method"], m["delete"]["path"]) for m in made] == [
        (label, "live", "DELETE", dpath)], made
    assert made[0]["delete"]["service"] == service and made[0]["delete"]["region"] == "eu-de"


def _doc_path(path: str) -> str:
    for value, word in ((URN, "{func_urn}"), (P_DE, "{project_id}"), (U1, "{id}"), ("lr_pool", "{name}"), ("lr_db", "{name}"),
                        ("/jobs/138", "/jobs/{id}")):
        path = path.replace(value, word)
    return path


def test_the_table_in_docs_holds_every_row_of_this_file():
    text = DOC.read_text(encoding="utf-8")
    rows = ["| %s | `POST %s %s` | `%s` | yes | `DELETE %s`" % (c[0], c[1], _doc_path(c[2]), c[5], _doc_path(c[7]))
            for c in NAMED]
    missing = [row for row in rows if row not in text]
    assert not missing, "docs/lab-creates.md lacks:\n" + "\n".join(missing)


@pytest.mark.parametrize("service, path, body, answer", [
    ("as", AS + "/scaling_group", None, {"request_id": "r1"}),                # the key of the rule is missing
    ("dli", "/v1.0/%s/databases" % P_DE, {"description": "no name"}, {"is_success": True}),
    ("dli", "/v1.0/%s/streaming/sql-jobs" % P_DE, None, {"is_success": True}),
    ("deh", "/v1.0/%s/dedicated-hosts" % P_DE, None, {"dedicated_host_ids": [U1, {"id": U2}]}),
    # no rule reads these keys, but each is named after its collection: the call made something
    ("ces", "/V1.0/%s/resource-groups" % P_DE, None, {"group_id": "rg" + "1" * 20}),
    ("ces", "/v2/%s/alarm-templates" % P_DE, None, {"template_id": "at" + "1" * 20}),
    ("smn", "/v2/%s/notifications/message_template" % P_DE, None, {"request_id": "r1", "message_template_id": U1}),
    ("lts", "/v3/%s/lts/host-group" % P_DE, None, {"host_group_id": U1, "host_group_name": "lr"}),
])
def test_a_create_named_after_its_collection_is_never_silent(service, path, body, answer):
    made = labadmin.creates("POST", service, path, {}, 200, answer, "eu-de", body=body)
    assert [m["state"] for m in made] == ["unrecorded"], made
    assert made[0]["name"] == path and made[0]["delete"]["method"] == "POST"


def test_a_key_of_another_collection_or_a_failed_dli_create_is_no_record():
    """A record makes the end delete or name a leftover: a query, an action or a key that belongs to something else
    must not become one."""
    assert labadmin.creates("POST", "ecs", "/v1/%s/widgets" % P_DE, {}, 200, {"instance_id": U1}, "eu-de") == []
    assert labadmin.creates("POST", "ecs", "/v1/%s/widgets" % P_DE, {}, 200, {"scaling_group_id": U1}, "eu-de") == []
    assert labadmin.creates("POST", "ces", "/V1.0/%s/batch-query-metric-data" % P_DE, {}, 200,
                            {"metrics": [{"metric_name": "cpu_util"}]}, "eu-de") == []
    # a POST below one DMS instance that answers the instance it acted on made no instance
    assert labadmin.creates("POST", "dms", "/v2/%s/instances/%s/extend" % (P_DE, U1), {}, 200,
                            {"instance_id": U1}, "eu-de") == []
    for path, body in (("/v1.0/%s/databases" % P_DE, {"database_name": "lr_db"}),
                       ("/v3/%s/elastic-resource-pools" % P_DE, None)):
        assert labadmin.creates("POST", "dli", path, {}, 200,
                                {"is_success": False, "elastic_resource_pool_name": "lr_pool"}, "eu-de",
                                body=body) == []


SETTINGS = [
    ("rds", "PUT", "/v3/%s/instances/%s/name" % (P_DE, RDS), "rds instances", RDS),
    ("rds", "PUT", "/v3/%s/instances/%s/failover/strategy" % (P_DE, RDS), "rds instances", RDS),
    ("ecs", "PUT", "/v2.1/%s/servers/%s/metadata" % (P_DE, U1), "ecs servers", U1),
    ("dcs", "PUT", "/v2/%s/instances/%s/password" % (P_DE, U1), "dcs instances", U1),
    ("cce", "PUT", "/api/v3/projects/%s/clusters/%s/mastereip" % (P_DE, U1), "cce clusters", U1),
    ("dms", "PUT", "/v2/kafka/%s/instances/%s/configs" % (P_DE, U1), "dms instances", U1),
    ("evs", "PUT", "/v2/%s/volumes/%s/metadata" % (P_DE, U1), "evs volumes", U1),
    ("apig", "PUT", "/v2/%s/apigw/instances/%s/apps/%s/app-acl" % (P_DE, U1, U2), "apig apps", U2),
    ("ecs", "PATCH", "/v2.1/%s/servers/%s/os-interface/config" % (P_DE, U1), "ecs servers", U1),
]


@pytest.mark.parametrize("case", SETTINGS, ids=["%s %s" % (c[0], c[2].rsplit("/", 1)[1]) for c in SETTINGS])
def test_a_put_below_a_platform_id_is_a_change_of_that_resource_and_no_create(case):
    service, method, path, label, rid = case
    assert labadmin.creates(method, service, path, {}, 200, {}, "eu-de", absent=True) == []
    changed = labadmin.change(method, service, path, 200, absent=True)
    assert changed is not None and (changed["label"], changed["name"]) == (label, rid), changed
    assert changed["path"] == path[:path.index(rid) + len(rid)]


def test_a_put_to_a_free_name_stays_a_create_and_the_project_id_is_no_resource():
    # the project id of the path is no platform resource: a name below it is made by the call
    assert [m["label"] for m in labadmin.creates("PUT", "cts", "/v1.0/%s/tracker/system" % P_DE, {}, 200, {},
                                                 "eu-de", absent=True)] == ["cts tracker"]
    assert [m["label"] for m in labadmin.creates("PUT", "dms", "/v2/kafka/%s/widgets/lr-one" % P_DE, {}, 200, {},
                                                 "eu-de", absent=True)] == ["dms widgets"]
    assert labadmin.change("PUT", "cts", "/v1.0/%s/tracker/system" % P_DE, 200, absent=True) is None
    # OBS and the grants of IAM keep their rules
    assert [m["label"] for m in labadmin.creates("PUT", "obs", "/tcp-ab2c-lr/%s/a.txt" % U1, {}, 200, None, "eu-de",
                                                 absent=True)] == ["obs object"]
    grant = "/v3/domains/%s/groups/%s/roles/%s" % ("d" * 32, U1, U2)
    assert [m["delete"]["path"] for m in labadmin.creates("PUT", "iam", grant, {}, 204, None, "eu-de",
                                                          absent=True)] == [grant]
    # a PUT that ends in an action word makes nothing
    assert labadmin.creates("PUT", "dli", "/v1.0/%s/queues/lr_queue/action" % P_DE, {}, 200, {}, "eu-de",
                            absent=True) == []


class SettingApi(Api):
    """The stand-in platform: a PUT answers 200, the read of a setting path answers 404 (it is no read route)."""

    def __call__(self, method, url, headers, data, timeout=0):
        path = "/" + url.split("?")[0].partition("//")[2].partition("/")[2]
        if method in ("PUT", "PATCH"):
            self.sent.append((method, path))
            return 200, {}, json.dumps({"resp": "successful"}).encode()
        return super().__call__(method, url, headers, data, timeout)


@pytest.fixture
def api(monkeypatch):
    a = SettingApi()
    monkeypatch.setattr(labadmin, "_http", a)
    return a


def test_a_rename_of_an_rds_instance_ends_as_changed_1_created_0_and_no_delete(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    path = "/v3/{project_id}/instances/%s/name" % RDS
    one = lab_call(svc, uid, "PUT", "rds", path, run, body={"name": "lr-db-renamed"})
    assert one["ok"] and one["created"] == [] and one["changed"] == ["rds instances"], one
    record = next(r for r in labruns.load_runs(svc.paths_fn()) if r["id"] == run)
    assert record.get("created", []) == []
    assert [(c["label"], c["name"]) for c in record["changed"]] == [("rds instances", RDS)]
    api.sent.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["created"] == 0 and ended["kept"] == [] and ended["failed"] == [], ended
    assert ended["changed"] == [{"label": "rds instances", "name": RDS}], ended
    assert [m for m, _p in api.sent if m == "DELETE"] == [], "the end sends no DELETE to a setting"


def test_an_as_group_of_the_run_is_deleted_by_the_end(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["scaling_group"] = (200, {"scaling_group_id": U1})
    api.answers["action"] = (204, {})           # the awb-project tag the key service sets after the create
    made = lab_call(svc, uid, "POST", "as", "/autoscaling-api/v1/{project_id}/scaling_group", run,
                    body={"scaling_group_name": "lr-group"})
    assert made["created"] == ["as scaling_group"], made
    api.live.add(AS + "/scaling_group/" + U1)
    ended = run_op(svc, uid, "end")
    assert ended["created"] == 1 and len(ended["removed"]) == 1 and ended["failed"] == [], ended
    assert api.live == set()
