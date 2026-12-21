"""A "not recorded" row below a resource the end removed went with it (ask 2026-12-21-tcp-bqxi-2): the OpenID
Connect config of an identity provider has no delete of its own and goes with the provider, and the end reported it
failed, not recorded. The provider is identity-providers under /v3.0 and identity_providers under /v3, and its id is
its name, so the path below it is matched by either form. Invented names only."""
from __future__ import annotations

from awb.tcp import labadmin

IDP = "lab-idp-one"
CONFIG = "/v3.0/OS-FEDERATION/identity-providers/%s/openid-connect-config" % IDP


def _run(parent_state: str, parent_service: str = "iam") -> dict:
    return {"created": [
        {"label": "iam identity-providers", "state": parent_state,
         "delete": {"method": "DELETE", "service": parent_service,
                    "path": "/v3/OS-FEDERATION/identity_providers/%s" % IDP}},
        {"label": "iam openid-connect-config", "state": "unrecorded",
         "delete": {"method": "DELETE", "service": "iam", "path": CONFIG}},
    ]}


def test_the_config_of_a_removed_provider_counts_as_removed():
    run = _run("removed")
    assert labadmin._settle_children(run) == 1
    row = run["created"][1]
    assert row["state"] == "removed" and "went with the iam identity-providers" in row["note"]


def test_the_config_stays_not_recorded_while_its_provider_is_not_removed():
    for state in ("failed", "live", "left"):
        run = _run(state)
        assert labadmin._settle_children(run) == 0 and run["created"][1]["state"] == "unrecorded", state
    run = _run("removed", parent_service="ecs")
    assert labadmin._settle_children(run) == 0, "only a parent of the same service"


def test_a_path_below_a_provider_is_below_it_by_either_api_version():
    assert labadmin.under(CONFIG, "/v3/OS-FEDERATION/identity_providers/%s" % IDP)
    assert not labadmin.under(CONFIG, "/v3/OS-FEDERATION/identity_providers/other-idp")
    assert not labadmin.under("/v3/OS-FEDERATION/mappings/x/rules", "/v3/OS-FEDERATION/identity_providers/%s" % IDP)
