"""Why `awb doc fetch` refuses a public page, and what then (the class of the asks 2026-11-20-tcp-6ntg-1,
2026-11-23-tcp-bytg-1, 2026-11-24-tcp-bytg-2, 2026-11-25-tcp-s2z5-2 and 2026-12-02-tcp-6edq-1 and -2).

Five causes, each met on a real vendor site: a redirect to the site's own www name, a redirect to another host, a
page whose text only scripts draw, a host that refuses a reader that is no browser, and invisible or private-use
characters in the text. The first and the last are fixed, the others are named, and every refusal says its cause
and, where a browser can read the page, that Claude in Chrome is the way on. Invented hosts only.
"""
from __future__ import annotations

import pytest

from awb import cli
from awb.tcp import doc, keys
from tests.test_doc import Getter, html_page, project_folder  # noqa: F401

HOSTS = ["example.com", "www.example.org", "docs.example.org"]
APP = ("<html><head><title>Help</title><script src='/app.js'></script></head><body><div id='root'></div>"
       + "<script>window.boot({%s})</script></body></html>" % ", ".join("'k%d': %d" % (n, n) for n in range(400)))


# --------------------------------------------------------------------------- redirects


@pytest.mark.parametrize("start, target", [("example.com", "www.example.com"), ("www.example.org", "example.org")])
def test_a_redirect_to_the_www_name_of_the_same_site_or_back_is_followed(start, target):
    g = Getter({(start, "/req"): (301, {"location": "https://%s/en/req?v=1" % target}, b""),
                (target, "/en/req?v=1"): html_page("<p>the system requirements</p>")})
    page = doc.fetch("https://%s/req" % start, getter=g, hosts=HOSTS)
    assert page["host"] == target and page["text"].strip() == "the system requirements"
    # only as the target of a redirect of its twin: the name itself is still no address to fetch
    with pytest.raises(doc.DocError, match="not on rules/allow-domains.txt"):
        doc.fetch("https://%s/en/req" % target, getter=g, hosts=HOSTS)


@pytest.mark.parametrize("target", ["cdn.example.com", "example.com.attacker.test", "wwwexample.com",
                                    "www.www.example.com", "www.docs.example.org"])
def test_a_redirect_to_any_other_host_is_refused_and_names_that_host(target):
    start = "docs.example.org" if "docs" in target else "example.com"
    g = Getter({(start, "/a"): (302, {"location": "https://%s/b" % target}, b"")})
    with pytest.raises(doc.DocError) as err:
        doc.fetch("https://%s/a" % start, getter=g, hosts=HOSTS)
    if target == "www.docs.example.org":            # the twin of the host that redirects is followed: here a 404
        assert "answered 404" in str(err.value)
        return
    assert str(err.value) == ("refused: a redirect to a URL the rules refuse (the host is not on "
                              "rules/allow-domains.txt (awb doc hosts)); the redirect goes to the host " + target)
    assert all(host != target for host, _ in g.asked)
    line = doc._refusal(str(err.value), "https://%s/a" % start)
    assert line.endswith("Steering: allow documentation host %s (vendor, why)" % target) and doc.CHROME in line


def test_a_redirect_refused_for_another_rule_names_no_host():
    g = Getter({("example.com", "/a"): (302, {"location": "http://www.example.com/b"}, b""),
                ("example.com", "/c"): (302, {"location": "https://cdn.example.com:8443/b"}, b"")})
    for path, rule in (("/a", "https only"), ("/c", "no port")):
        with pytest.raises(doc.DocError) as err:
            doc.fetch("https://example.com" + path, getter=g, hosts=HOSTS)
        assert rule in str(err.value) and doc.MOVED not in str(err.value)


def test_the_client_takes_the_www_twin_as_the_source_of_a_page(project_folder, monkeypatch, capsys):  # noqa: F811
    def answer(sock, req, timeout=None, download=None):
        download.write_text("the text\n", encoding="utf-8")
        return {"ok": True, "url": "https://www.example.com/en/req?v=1", "kind": "html", "size": 9,
                "fetched": "2026-12-02 14:00 UTC", "pages": None}
    monkeypatch.setattr(keys, "request", answer)
    monkeypatch.setattr(keys, "call_socket", lambda: "unused")
    assert cli.main(["doc", "fetch", "https://example.com/req"]) == 0
    assert capsys.readouterr().out.startswith("source: https://www.example.com/en/req?v=1, fetched 2026-12-02")


# --------------------------------------------------------------------------- scripts and bot checks


def test_a_page_whose_text_only_scripts_draw_is_refused_as_such():
    g = Getter({("example.com", "/view/"): html_page(APP),
                ("example.com", "/short"): html_page("<html><script>x()</script><p>ok</p></html>"),
                ("example.com", "/real"): html_page(APP.replace("<div id='root'></div>", "<p>%s</p>" % ("word " * 80)))})
    with pytest.raises(doc.DocError) as err:
        doc.fetch("https://example.com/view/", getter=g, hosts=HOSTS)
    assert str(err.value) == doc.NO_TEXT % (len("# Help"), len(APP.encode()))
    line = doc._refusal(str(err.value), "https://example.com/view/")
    assert "cause: the page draws its text with scripts" in line and line.endswith(doc.CHROME)
    assert doc.fetch("https://example.com/short", getter=g, hosts=HOSTS)["text"].strip() == "ok"
    assert "word word" in doc.fetch("https://example.com/real", getter=g, hosts=HOSTS)["text"]
    # --links still lists what the shell links to
    assert "## Links" in doc.fetch("https://example.com/view/", getter=g, hosts=HOSTS, links=True)["text"]


@pytest.mark.parametrize("status", doc.NO_READER)
def test_a_host_that_refuses_the_reader_is_named_as_a_sign_in_or_a_bot_check(status):
    g = Getter({("example.com", "/kb"): (status, {"content-type": "text/html", "server": "edge"}, b"denied")})
    with pytest.raises(doc.DocError) as err:
        doc.fetch("https://example.com/kb", getter=g, hosts=HOSTS)
    assert str(err.value) == "failed: the host answered %d%s" % (status, doc.NO_READER_NOTE)
    line = doc._refusal(str(err.value), "https://example.com/kb")
    assert "cause: a sign-in or a bot check of the host, no rule of the Workbench" in line and doc.CHROME in line


@pytest.mark.parametrize("line, cause, chrome", [
    ("failed: the host answered 404", "no page at this address", False),
    ("failed: the host answered 503", "an error of the host", True),
    ("failed: no answer from the host", "the host did not answer", True),
    ("refused: not a text type (HTML, Markdown, plain text, JSON or PDF)", "a file that is no text", True),
    ("refused: the page is larger than 5 MB", "the size limit of the reader", True),
    ("refused: an encrypted PDF", "the PDF itself", False),
    ("refused: no fragment", "never sends a fragment", False),
])
def test_every_refusal_a_session_meets_says_its_cause(line, cause, chrome):
    said = doc._refusal(line, "https://example.com/x")
    assert said.startswith(line + "; cause: ") and cause in said and (doc.CHROME in said) is chrome
    assert "\n" not in said


def test_each_refusal_of_the_reader_has_a_cause():
    """A new refusal text of fetch or check_url needs a line of CAUSES: the test reads the module for them."""
    import re
    from pathlib import Path

    src = Path(doc.__file__).read_text(encoding="utf-8")
    fetch_part = src[src.index("def _check_url"):src.index("def find(")]
    texts = re.findall(r'DocError\(\s*"((?:refused|failed): [^"%]*)', fetch_part)
    assert len(texts) > 25
    for text in texts:
        if any(skip in text for skip in ("the URL", "the host is not a plain", "the path", "the query", "user info",
                                         "no port", "ledger", "gave no status", "response cannot be read",
                                         "the PDF reader", "the body is not")):
            continue                                # a fault of the address as typed or of the service itself
        assert any(mark in text for mark, _ in doc.CAUSES), text


# --------------------------------------------------------------------------- characters


@pytest.mark.parametrize("mark", ["\u200e", "\u200f", "\u202e", "\u2066", "\x91", "\ue900", "\uf0c9",
                                  "\U000f0001", "\u061c", "\ufffa", "\U000e0041", "\u0378"])
def test_invisible_and_private_use_characters_are_dropped_not_a_reason_to_refuse(mark, tmp_path):
    body = "<html><body><h1>Backup%s guide</h1><p>Step 1%s: open the console.</p></body></html>" % (mark, mark)
    g = Getter({("example.com", "/guide"): html_page(body)})
    page = doc.fetch("https://example.com/guide", getter=g, hosts=HOSTS)
    assert page["text"] == "# Backup guide\n\nStep 1: open the console.\n"
    assert doc.private_reason(page["text"]) is None
    answer, stream = doc.serve({"url": "https://example.com/guide"}, "tcp-ab2c", doc.Limiter(lambda: tmp_path), tmp_path,
                               getter=g, hosts=HOSTS, tmp_dir=tmp_path)
    assert answer["ok"] is True and stream.read_text(encoding="utf-8") == page["text"]


def test_the_cad_vendor_hosts_of_the_poc_are_on_the_list():
    hosts = doc.allowed_hosts()
    for host in ("help.autodesk.com", "knowledge.autodesk.com", "www.autodesk.com", "graphisoft.com",
                 "www.graphisoft.com", "trimble.com", "www.trimble.com", "mep.trimble.com", "dds-cad.net",
                 "www.dds-cad.net", "mh-software.de", "www.mh-software.de", "equa.se", "www.equa.se"):
        assert host in hosts, host
