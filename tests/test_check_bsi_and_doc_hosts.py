"""awb check on the two false positive classes of ask 2026-12-03-tcp-xjg4-1: the number of a BSI technical
guideline id (TR-02102-1) is no phone number, and a documentation host of rules/allow-domains.txt written bare in
prose is no url. A real phone number and a bare customer host stay findings, in the check and in the patterns that
the intake shares.

Every name comes from tests/fixtures.py; every number is a documentation example.
"""
from __future__ import annotations

import pytest

from awb import check, normalize, patterns
from tests import fixtures


def classes(text: str, register_path) -> list[tuple[str, str]]:
    n = normalize.normalize(text).text
    return [(h["cls"], n[h["start"]:h["start"] + h["length"]])
            for h in check.check_text(text, register_path)]


# --------------------------------------------------------------------------- BSI guideline ids


@pytest.mark.parametrize("text", [
    "The TLS profile follows BSI TR-02102-1 for key lengths.",
    "Certificates as in TR-03116-4 and TR-02102-2.",
    "See (TR-03116-4) for the profile.",
    "BSI TR 03125 for long term archiving.",
    "TR-02102 in its current version.",
    "| TR-02102-1 | TLS |",
])
def test_bsi_guideline_id_is_no_phone(text, register_path):
    assert [c for c in classes(text, register_path) if c[0] == "phone"] == []


@pytest.mark.parametrize("text,number", [
    ("Call +49 30 1234567 for the hotline.", "+49 30 1234567"),
    ("Tel. 02102 123456 in the office.", "02102 123456"),
    ("Reach us at 033203 12345 tomorrow.", "033203 12345"),
    ("Office 02102-123456 tomorrow.", "02102-123456"),
])
def test_real_phone_number_still_found(text, number, register_path):
    assert ("phone", number) in classes(text, register_path)


def test_phone_after_tr_with_subscriber_number_still_found(register_path):
    # a TR in front does not make a full number with a subscriber part a guideline id
    text = "TR-02102 123456 is the number of the desk."
    assert [c for c in classes(text, register_path) if c[0] == "phone"]


def test_lower_case_tr_word_is_no_guideline():
    # only the upper case TR names a guideline; the end of a word (Mitarbeiter-02102 ...) does not
    assert not patterns._bsi_guideline("Ostr-02102-1", 5, 12)
    assert patterns._bsi_guideline("BSI TR-02102-1", 7, 14)


def test_bsi_rule_holds_in_the_shared_patterns():
    # the phone class is shared with the intake: the guideline id passes, a number to call does not
    assert [s for s in patterns.find_structured("BSI TR-02102-1 and TR-03116-4") if s.cls == "phone"] == []
    assert [s.cls for s in patterns.find_structured("Tel. +49 2102 123456")] == ["phone"]


# --------------------------------------------------------------------------- bare documentation hosts


@pytest.mark.parametrize("host", ["haproxy.org", "envoyproxy.io", "istio.io", "kubernetes.io", "python.org"])
def test_bare_allowed_documentation_host_is_no_url(host, register_path):
    text = "The proxy setup follows the guide on %s for the listener." % host
    assert [c for c in classes(text, register_path) if c[0] == "url"] == []


def test_allowed_hosts_are_on_the_list():
    for host in ("haproxy.org", "envoyproxy.io", "istio.io"):
        assert host in patterns.ALLOW_DOMAINS


@pytest.mark.parametrize("host", [fixtures.BARE_CUSTOMER_ORG, fixtures.BARE_CUSTOMER_IO, fixtures.LEDGER_LINK_HOST])
def test_bare_customer_host_still_url(host, register_path):
    text = "The portal runs on %s behind the proxy." % host
    assert ("url", host) in classes(text, register_path)


def test_host_that_only_ends_like_an_allowed_one_is_still_url(register_path):
    # a suffix match needs a dot: notistio.io is no subdomain of istio.io
    text = "Their mesh runs on notistio.io today."
    assert ("url", "notistio.io") in classes(text, register_path)


def test_customer_url_with_scheme_still_url(register_path):
    text = "Open https://%s/docs for the login." % fixtures.BARE_CUSTOMER_IO
    assert [c[0] for c in classes(text, register_path)] == ["url"]
