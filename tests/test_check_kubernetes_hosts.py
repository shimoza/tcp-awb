"""tcp-bqxi, 2026-12-14: the API groups and the public registry of Kubernetes in a manifest are no customer hosts."""
from __future__ import annotations

from awb import patterns


def test_the_api_groups_and_the_registry_of_kubernetes_are_public():
    for host in ("networking.k8s.io", "admissionregistration.k8s.io", "registry.k8s.io", "pod-security.kubernetes.io"):
        assert not patterns._host_ok(host)


def test_a_host_that_only_ends_like_it_is_still_found():
    for host in ("vendor-q7m4k8s.io", "k8s.io.vendor-q7m4.com", "k8s.vendor-q7m4.io"):
        assert patterns._host_ok(host)


def test_the_prefix_of_a_cce_pod_annotation_is_public():
    assert not patterns._host_ok("yangtse.io") and patterns._host_ok("yangtse.io.vendor-q7m4.com")
