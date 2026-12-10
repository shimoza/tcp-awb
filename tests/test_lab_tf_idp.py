"""Terraform types of the IDP test (dev ask 2026-12-10-tcp-bqxi-7) and the image lookup (dev ask
2026-12-10-tcp-bqxi-9): federation, custom roles and FunctionGraph get their end delete, the archive provider may
zip files of the folder, and the hosts of the Terraform uid are exactly the services of the types and data sources
a plan may use. Every name and id here is invented.
"""
from __future__ import annotations

import zipfile

import pytest

from awb import egress, labterraform
from awb.tcp import labtf
from tests.test_egress import EGRESS
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import TAGS, _plan, _resource, project  # noqa: F401
from tests.test_lr_lab_runs import PROJECT, fake, svc  # noqa: F401

IDP = "%s-idp" % PROJECT
MAPPING = "%s-mapping" % PROJECT
ROLE = "%032x" % 0x7fa
TRIGGER = "%08x-8888-4888-8888-%012x" % (0x7fb, 0x7fb)
URN = "urn:fss:eu-de:%s:function:default:%s-rotate" % ("0" * 32, PROJECT)

IDP_TYPES = [
    ("opentelekomcloud_identity_provider_v3", IDP, {}, "iam", "/v3/OS-FEDERATION/identity_providers/%s" % IDP),
    ("opentelekomcloud_identity_mapping_v3", MAPPING, {}, "iam", "/v3/OS-FEDERATION/mappings/%s" % MAPPING),
    ("opentelekomcloud_identity_protocol_v3", "saml", {"provider_id": IDP, "protocol": "saml"}, "iam",
     "/v3/OS-FEDERATION/identity_providers/%s/protocols/saml" % IDP),
    ("opentelekomcloud_identity_role_v3", ROLE, {}, "iam", "/v3.0/OS-ROLE/roles/%s" % ROLE),
    ("opentelekomcloud_fgs_function_v2", URN + ":latest", {}, "functiongraph",
     "/v2/{project_id}/fgs/functions/%s" % URN),
    ("opentelekomcloud_fgs_trigger_v2", TRIGGER, {"function_urn": URN + ":latest", "type": "TIMER"}, "functiongraph",
     "/v2/{project_id}/fgs/triggers/%s:latest/TIMER/%s" % (URN, TRIGGER)),
]


@pytest.mark.parametrize("rtype,rid,attrs,service,path", IDP_TYPES)
def test_idp_the_types_get_their_delete_at_the_end(rtype, rid, attrs, service, path):
    row = {"type": rtype, "id": rid, "address": "%s.x" % rtype, "attrs": attrs}
    labtf._rows({"resources": [row]})                                     # the service takes the row as it is
    e = labtf.entry(row, "eu-de", "terraform/idp-key-rotation")
    assert e["state"] == "live" and rtype in labtf.TF_DELETES
    assert (e["delete"]["method"], e["delete"]["service"], e["delete"]["path"]) == ("DELETE", service, path)


def test_idp_the_function_is_read_at_its_config_and_a_trigger_needs_its_kind():
    fn = labtf.entry({"type": "opentelekomcloud_fgs_function_v2", "id": URN + ":latest", "address": "a.b",
                      "attrs": {}}, "eu-de", "x")
    assert fn["delete"]["read"]["path"] == "/v2/{project_id}/fgs/functions/%s/config" % URN
    for attrs in ({"function_urn": URN}, {"function_urn": URN, "type": "../x"}, {"type": "TIMER"}):
        e = labtf.entry({"type": "opentelekomcloud_fgs_trigger_v2", "id": TRIGGER, "address": "a.b",
                         "attrs": attrs}, "eu-de", "x")
        assert e["state"] == "unrecorded"
    e = labtf.entry({"type": "opentelekomcloud_identity_protocol_v3", "id": "saml", "address": "a.b",
                     "attrs": {"protocol": "saml"}}, "eu-de", "x")
    assert e["state"] == "unrecorded"                       # without the provider id there is no path to delete


def test_idp_the_state_keeps_the_attributes_the_deletes_need():
    state = {"values": {"root_module": {"resources": [
        {"address": "opentelekomcloud_identity_protocol_v3.p", "mode": "managed",
         "type": "opentelekomcloud_identity_protocol_v3",
         "values": {"id": "saml", "provider_id": IDP, "protocol": "saml", "mapping_id": MAPPING}},
        {"address": "opentelekomcloud_fgs_trigger_v2.t", "mode": "managed", "type": "opentelekomcloud_fgs_trigger_v2",
         "values": {"id": TRIGGER, "function_urn": URN, "type": "TIMER", "event_data": {"name": "x"}}}]}}}
    rows = {r["type"]: r["attrs"] for r in labterraform.state_rows(state)}
    assert rows["opentelekomcloud_identity_protocol_v3"] == {"provider_id": IDP, "protocol": "saml"}
    assert rows["opentelekomcloud_fgs_trigger_v2"] == {"function_urn": URN, "type": "TIMER"}


@pytest.mark.parametrize("rtype,after,word", [
    ("opentelekomcloud_identity_role_v3", {"display_name": "rotate-keys"}, "display_name does not carry"),
    ("opentelekomcloud_identity_role_v3", {}, "display_name does not carry"),
    ("opentelekomcloud_identity_mapping_v3", {"mapping_id": "plain"}, "mapping_id does not carry"),
    ("opentelekomcloud_identity_provider_v3", {"name": "plain-idp"}, "name does not carry"),
    ("opentelekomcloud_fgs_function_v2", {"name": "%s-rotate" % PROJECT}, "tags awb-project"),
])
def test_idp_the_plan_check_wants_the_code_in_the_name_and_the_tags_on_the_function(rtype, after, word):
    change = _resource(rtype, "x", tags=None)
    change["change"]["after"] = dict(after, **({"tags": {}} if rtype.startswith("opentelekomcloud_fgs_f") else {}))
    out = labterraform.plan_check(_plan(change), PROJECT, [], sorted(labtf.TF_DELETES))
    assert word in " ".join(out)


def test_idp_a_plan_of_the_idp_test_passes():
    changes = [
        _resource("opentelekomcloud_identity_provider_v3", IDP, tags=None),
        dict(_resource("opentelekomcloud_identity_mapping_v3", "m", tags=None)),
        _resource("opentelekomcloud_identity_protocol_v3", "p", tags=None),
        _resource("opentelekomcloud_identity_role_v3", "r", tags=None),
        _resource("opentelekomcloud_fgs_function_v2", "%s-rotate" % PROJECT),
        _resource("opentelekomcloud_fgs_trigger_v2", "t", tags=None),
    ]
    changes[1]["change"]["after"] = {"mapping_id": MAPPING}
    changes[2]["change"]["after"] = {"protocol": "saml", "provider_id": IDP, "mapping_id": MAPPING}
    changes[3]["change"]["after"] = {"display_name": "%s-rotate-keys" % PROJECT}
    changes[5]["change"]["after"] = {"type": "TIMER"}
    plan = _plan(*changes)
    plan["configuration"]["provider_config"]["archive"] = {"name": "archive", "full_name": labterraform.ARCHIVE}
    plan["configuration"]["root_module"]["resources"].append(
        {"address": "data.archive_file.code", "mode": "data", "type": "archive_file"})
    plan["resource_changes"].append({"address": "data.archive_file.code", "mode": "data", "type": "archive_file",
                                     "change": {"actions": ["read"]}})
    assert labterraform.plan_check(plan, PROJECT, [], sorted(labtf.TF_DELETES)) == []


@pytest.mark.parametrize("what,word", [
    ("managed archive", "type archive_file is not of the OpenTelekomCloud provider"),
    ("http data", "type http is not of the OpenTelekomCloud provider"),
    ("archive settings", "the archive provider takes nothing"),
])
def test_idp_the_archive_provider_reads_files_and_nothing_else(what, word):
    plan = _plan(_resource("opentelekomcloud_fgs_function_v2", "%s-rotate" % PROJECT))
    res = plan["configuration"]["root_module"]["resources"]
    if what == "managed archive":
        res.append({"address": "archive_file.code", "mode": "managed", "type": "archive_file"})
    elif what == "http data":
        res.append({"address": "data.http.x", "mode": "data", "type": "http"})
    else:
        plan["configuration"]["provider_config"]["archive"] = {"name": "archive", "full_name": labterraform.ARCHIVE,
                                                               "expressions": {"proxy": {}}}
    assert word in " ".join(labterraform.plan_check(plan, PROJECT, [], sorted(labtf.TF_DELETES)))


def test_idp_the_folder_check_takes_the_archive_provider_of_the_mirror(project):  # noqa: F811
    folder, tf = project
    version, binary = "2.8.1", b"invented archive provider\n"
    (labterraform.MIRROR / labterraform.ARCHIVE).mkdir(parents=True)
    with zipfile.ZipFile(labterraform.MIRROR / labterraform.ARCHIVE /
                         ("terraform-provider-archive_%s_linux_amd64.zip" % version), "w") as z:
        z.writestr("terraform-provider-archive_v%s_x5" % version, binary)
        z.writestr("LICENSE.txt", b"invented license\n")
    prov = tf / ".terraform" / "providers" / labterraform.ARCHIVE / version / "linux_amd64"
    prov.mkdir(parents=True)
    (prov / ("terraform-provider-archive_v%s_x5" % version)).write_bytes(binary)
    lock = tf / ".terraform.lock.hcl"
    lock.write_text(lock.read_text(encoding="utf-8") + 'provider "%s" {\n  version = "%s"\n}\n'
                    % (labterraform.ARCHIVE, version), encoding="utf-8")
    assert labterraform.check_dir(tf, folder) == []
    (prov / ("terraform-provider-archive_v%s_x5" % version)).write_bytes(b"another binary\n")
    assert "is not the one of the mirror" in " ".join(labterraform.check_dir(tf, folder))
    (prov / ("terraform-provider-archive_v%s_x5" % version)).write_bytes(binary)
    other = tf / ".terraform" / "providers" / "registry.terraform.io/hashicorp/http/3.6.3/linux_amd64"
    other.mkdir(parents=True)
    (other / "terraform-provider-http_v3.6.3_x5").write_bytes(b"x")
    assert "an installed provider other than opentelekomcloud and archive" in " ".join(
        labterraform.check_dir(tf, folder))
    (other / "terraform-provider-http_v3.6.3_x5").unlink()
    lock.write_text(lock.read_text(encoding="utf-8") + 'provider "registry.terraform.io/hashicorp/http" {\n}\n',
                    encoding="utf-8")
    assert "the lock file names the provider registry.terraform.io/hashicorp/http" in " ".join(
        labterraform.check_dir(tf, folder))


def test_idp_the_hosts_of_the_terraform_uid_are_the_services_of_its_types_and_nothing_more():
    hosts = {e.dest for e in egress.read_tf((EGRESS / "ALLOW.md").read_text(encoding="utf-8"))}
    services = {"iam"} | {v[1] for v in labtf.TF_DELETES.values()} | set(labtf.TF_DATA_SERVICES.values())
    assert hosts == {"%s.eu-de.otc.t-systems.com" % s for s in services}
    assert {"functiongraph.eu-de.otc.t-systems.com", "ims.eu-de.otc.t-systems.com"} <= hosts
    for other in ("rms", "aom", "apm", "rds"):                                # no type of a plan writes there
        assert "%s.eu-de.otc.t-systems.com" % other not in hosts
