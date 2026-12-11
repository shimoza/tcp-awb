"""The public sign-in host of Entra ID is a vendor host, never a customer's (dev ask 2026-12-11-tcp-bqxi-14)."""
from awb import patterns


def test_the_entra_sign_in_host_with_a_placeholder_path_is_no_finding():
    for text in ("issuer https://login.microsoftonline.com/<tenant id>/v2.0\n",
                 "keys https://login.microsoftonline.com/<tenant id>/discovery/v2.0/keys\n",
                 "authorize https://login.microsoftonline.com/<tenant id>/oauth2/v2.0/authorize\n"):
        assert patterns.find_structured(text) == [], text


def test_a_host_that_only_contains_the_entra_domain_is_still_a_finding():
    text = "see https://login.microsoftonline.com.lab-example.net/x and https://microsoftonline-lab.net/x\n"
    assert [s.cls for s in patterns.find_structured(text)] == ["url", "url"]
