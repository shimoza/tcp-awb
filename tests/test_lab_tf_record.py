"""No resource that Terraform made is left out of the run (dev ask 2026-12-10-tcp-bqxi-10): a state row is never refused, a
nested type with a composite id (an ER static route below its route table) gets its delete by the parent path, a
type the end has no delete for is kept and listed for the owner, and `awb lab run terraform record DIR` reports a
state that an earlier report missed. Every name and id here is invented.
"""
from __future__ import annotations

import json

from awb import labclient
from awb.tcp import labadmin, labtf
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import _state, project  # noqa: F401
from tests.test_lr_lab_runs import LAB, fake, svc  # noqa: F401

RT = "%08x-4444-4444-8444-%012x" % (0x801, 0x801)
ROUTE_A = "%08x-9999-4999-8999-%012x" % (0x802, 0x802)
ROUTE_B = "%08x-9999-4999-8999-%012x" % (0x803, 0x803)
STATIC = "opentelekomcloud_er_static_route_v3"
ADDR_A = 'module.hub.%s.isolation["10.10.0.0/16"]' % STATIC
ADDR_B = 'module.hub.%s.isolation["10.20.0.0/16 spoke"]' % STATIC


def test_record_a_row_is_never_refused_and_an_odd_one_is_kept_for_the_owner():
    rows = labtf._rows({"resources": [
        {"type": STATIC, "id": ROUTE_A, "address": ADDR_A, "attrs": {"route_table_id": RT}},
        {"type": STATIC, "id": ROUTE_B, "address": 'module.hub.x["zone-ü"]', "attrs": {}},
        {"type": "opentelekomcloud_x_v1", "id": "", "address": "opentelekomcloud_x_v1.a"},
        {"type": "bad type", "id": "a b", "address": "c.d"},
        "not a row"]})
    assert len(rows) == 5
    assert rows[0]["address"] == ADDR_A and "odd" not in rows[0]
    assert rows[1]["address"] == 'module.hub.x["zone-?"]' and "odd" not in rows[1]
    assert rows[2]["odd"] == "no id" and rows[2]["id"] == "address:opentelekomcloud_x_v1.a"
    assert rows[3]["odd"] == "a type out of form and an id out of form" and rows[3]["type"] == "unknown_type"
    assert rows[4]["odd"] == "a type out of form and no address and no id"
    kept = [labtf.entry(r, "eu-de", "terraform/net") for r in rows[2:]]
    assert all(e["state"] == "kept" and e["tf_kept"] and "listed for the owner" in e["reason"] for e in kept)


def test_record_a_static_route_is_deleted_by_its_route_table_also_from_a_composite_id():
    path = "/v3/{project_id}/enterprise-router/route-tables/%s/static-routes/%s" % (RT, ROUTE_A)
    plain = labtf.entry({"type": STATIC, "id": ROUTE_A, "address": ADDR_A, "attrs": {"route_table_id": RT}},
                        "eu-de", "terraform/net")
    composite = labtf.entry({"type": STATIC, "id": "%s/%s" % (RT, ROUTE_A), "address": ADDR_A, "attrs": {}},
                            "eu-de", "terraform/net")
    for e in (plain, composite):
        assert e["state"] == "live" and (e["delete"]["method"], e["delete"]["service"], e["delete"]["path"]) == (
            "DELETE", "er", path)
    assert composite["tf_id"] == "%s/%s" % (RT, ROUTE_A)            # the record keeps the id of the state


def test_record_an_unknown_type_is_kept_with_its_reason():
    e = labtf.entry({"type": "opentelekomcloud_rds_instance_v3", "id": "a" * 32, "address": "r.x", "attrs": {}},
                    "eu-de", "terraform/net")
    assert e["state"] == "kept" and e["reason"] == labtf.UNKNOWN_TYPE % "opentelekomcloud_rds_instance_v3"
    assert labtf.recorded_ids({"created": [e]}) == ["a" * 32]       # the run's own: a plan may destroy it


def _record(svc):  # noqa: F811
    runs = labadmin.load_runs(svc.paths_fn())
    return [r for r in runs if r.get("tenant") == LAB][-1]


def test_record_the_command_records_what_an_apply_left_out(project, fake, svc, capsys):  # noqa: F811
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    capsys.readouterr()
    state = _state((ADDR_A, STATIC, ROUTE_A, {"route_table_id": RT}),
                   (ADDR_B, STATIC, "%s/%s" % (RT, ROUTE_B), None),
                   ("opentelekomcloud_rds_instance_v3.db", "opentelekomcloud_rds_instance_v3", "b" * 32, None))
    (tf / "terraform.tfstate.json").write_text(json.dumps(state), encoding="utf-8")
    before = len(fake.creds)
    assert labclient.run_main(["terraform", "record", "terraform/landing-zone"]) == 0
    out = capsys.readouterr().out
    assert len(fake.creds) == before                                 # no credential: the state is read as it is
    assert "state: 3 resources" in out and out.count("terraform er static-routes") == 2
    assert "kept and listed for the owner: unknown type" in out
    created = _record(svc)["created"]
    routes = [c for c in created if c.get("tf_type") == STATIC]
    assert [c["state"] for c in routes] == ["live", "live"]
    assert {c["delete"]["path"].rsplit("/", 1)[1] for c in routes} == {ROUTE_A, ROUTE_B}
    assert [c["state"] for c in created if c.get("tf_type") == "opentelekomcloud_rds_instance_v3"] == ["kept"]
    run = (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).read_text().strip()
    assert (folder / "notes" / "lab-runs" / (run + ".terraform")).read_text() == "terraform/landing-zone\n"
    assert labclient.run_main(["terraform", "record", "terraform/landing-zone"]) == 0
    assert "state: 3 resources" in capsys.readouterr().out
    assert len(_record(svc)["created"]) == len(created)              # a second record adds nothing


def test_record_a_kept_row_that_left_the_state_is_removed(project, fake, svc, capsys):  # noqa: F811
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    (tf / "terraform.tfstate.json").write_text(json.dumps(_state(
        ("opentelekomcloud_rds_instance_v3.db", "opentelekomcloud_rds_instance_v3", "b" * 32, None))),
        encoding="utf-8")
    assert labclient.run_main(["terraform", "record", "terraform/landing-zone"]) == 0
    (tf / "terraform.tfstate.json").write_text(json.dumps({"values": {}}), encoding="utf-8")
    assert labclient.run_main(["terraform", "record", "terraform/landing-zone"]) == 0
    assert "removed #" in capsys.readouterr().out
    row = [c for c in _record(svc)["created"] if c.get("tf_type") == "opentelekomcloud_rds_instance_v3"][0]
    assert row["state"] == "removed" and row["note"] == "left the state; no read is known for its type"
