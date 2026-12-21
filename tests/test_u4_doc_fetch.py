"""U4 (the owner's word 2026-12-21, D1 of the UX review 2026-12-18): the fetch limits of `awb doc fetch` are doubled,
the official documentation hosts that project sessions were refused are on rules/allow-domains.txt, and a host that is
no documentation (a forum, a mirror, an API endpoint, a calculator, a download host) is still refused. The rule that
development adds such a host without asking the owner stands at the head of the list.

Every host here is a public vendor or project host; no customer and no person.
"""
from __future__ import annotations

import pytest

from awb.tcp import doc
from tests.test_doc import Getter, html_page

PROJECT = "tcp-ab2c"

ADDED = [
    "www.rfc-editor.org", "docs.otc-service.com", "httpd.apache.org", "docs.gitlab.com", "www.bsi.bund.de",
    "docs.github.com", "developers.cloudflare.com", "nginx.org", "kafka.apache.org", "docs.ansible.com",
    "docs.openstack.org", "developer.mozilla.org", "kyverno.io", "go.dev", "docs.fortinet.com",
]

NOT_DOCS = [
    "forums.veeam.com", "community.veeam.com", "calculator.otc-service.com", "api.github.com",
    "archive.apache.org", "mirror.openshift.com", "us.download.nvidia.com", "auth.otc.t-systems.com",
    "www.google.com",
]


def test_the_limits_of_a_minute_and_a_day_are_doubled(tmp_path):
    assert doc.PER_MINUTE == 60 and doc.PER_DAY == 1000
    lim = doc.Limiter(lambda: tmp_path)
    for n in range(60):
        assert lim.take(PROJECT, now=100.0 + n * 0.5) is None
    assert "60 fetches a minute" in lim.take(PROJECT, now=131.0)
    day = doc.Limiter(lambda: tmp_path, per_minute=10 ** 6)
    for n in range(1000):
        assert day.take(PROJECT, now=float(n)) is None
    assert "1000 fetches a day" in day.take(PROJECT, now=2000.0)


def test_the_size_caps_that_protect_memory_stay():
    assert doc.MAX_BYTES == 5 * 1024 * 1024 and doc.MAX_PDF_BYTES == 32 * 1024 * 1024
    assert doc.MAX_REDIRECTS == 3 and doc.PER_DAY_MAX == 5000


@pytest.mark.parametrize("host", ADDED)
def test_a_documentation_host_a_session_was_refused_now_fetches(host):
    url = "https://%s/docs/page" % host
    g = Getter({(host, "/docs/page"): html_page()})
    page = doc.fetch(url, getter=g, hosts=doc.allowed_hosts())
    assert page["status"] == 200 and page["host"] == host and "Credential guard" in page["text"]


@pytest.mark.parametrize("host", NOT_DOCS)
def test_a_host_that_is_no_documentation_is_still_refused(host):
    assert host not in doc.allowed_hosts()
    g = Getter({(host, "/x"): html_page()})
    with pytest.raises(doc.DocError, match="not on rules/allow-domains.txt"):
        doc.fetch("https://%s/x" % host, getter=g, hosts=doc.allowed_hosts())
    assert g.asked == []


def test_every_line_of_the_list_passes_the_checks_of_a_new_host():
    hosts = doc.allowed_hosts()
    assert len(hosts) == len(set(hosts))
    for host in hosts:
        if host.endswith(".otc.t-systems.com") and not host.startswith("docs"):
            continue
        assert doc.check_new_host(host, []) == host


def test_the_list_names_the_rule_that_development_adds_a_documentation_host():
    head = " ".join(doc.HOSTS_FILE.read_text(encoding="utf-8").splitlines()[:6]).lower()
    assert "development adds" in head and "without asking the owner" in head and "u4" in head
    for kind in ("forum", "blog", "mirror", "search"):
        assert kind in head
