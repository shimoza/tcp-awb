"""tcp-bqxi, 2026-12-14: the address of a Terraform resource in a deliverable is no host; a host beside one is."""
from __future__ import annotations

import pytest

from awb import patterns


@pytest.mark.parametrize("text", [
    "module.identity_federation.opentelekomcloud_identity_provider_v3.one",
    "module.a.module.spoke.opentelekomcloud_vpc_v1.app",
    "data.opentelekomcloud_identity_group_v3.team",
    "opentelekomcloud_obs_bucket.cloud",
])
def test_the_address_of_a_terraform_resource_is_no_host(text):
    assert not patterns._host_ok(text)


@pytest.mark.parametrize("text", [
    "opentelekomcloud_vpc_v1.app.vendor-q7m4.com",       # a name more than an address has
    "portal.opentelekomcloud_vpc_v1.app",                # no module and no data in front
    "module.vendor-q7m4.app",
    "othercloud_vpc_v1.app",
    "vendor-q7m4.app",
])
def test_a_host_that_only_looks_like_an_address_is_still_found(text):
    assert patterns._host_ok(text)
