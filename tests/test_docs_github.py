"""The helper of the review of `awb docs report` (awb/tcp/docsgithub.py): the look at GitHub and the one post.

No test reaches GitHub and no test runs gh: the reads and the runner are stand-ins, and the first test proves that
without the switch of the helper's unit no command runs at all. Every name is an invented fixture name.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from awb.tcp import docsgithub, docsreport, docsreview
from tests.test_docs_report import REPO, RST, SPEC, docs, fact, make, served, store  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 5, 9, 30, tzinfo=timezone.utc)
URL = "https://github.com/opentelekomcloud-docs/%s/issues/41" % REPO


def publishing(store):
    """A draft whose Publish click was taken: (hash of the text, ticket)."""
    make(fact(), dict(SPEC, dup_terms="Kafka 2.3.0; supported versions"))
    sha = docsreview.approve("DR-0001", folder=store)["text_sha256"]
    return sha, docsreview.start_post("DR-0001", sha, folder=store)["ticket"]


class Runner:
    def __init__(self, returncode=0, stdout=None, stderr="", raises=None):
        self.calls, self.raises = [], raises
        self.done = SimpleNamespace(returncode=returncode, stderr=stderr,
                                    stdout=json.dumps({"html_url": URL, "number": 41}) if stdout is None else stdout)

    def __call__(self, args, body):
        self.calls.append((args, body))
        if self.raises:
            raise self.raises
        return self.done


@pytest.fixture
def no_gh(monkeypatch):
    """Any real command of the helper fails the test."""
    def never(*a, **kw):
        raise AssertionError("a test started a command")
    monkeypatch.setattr(subprocess, "run", never)


def test_without_the_switch_of_the_unit_nothing_is_posted_and_no_command_runs(home, docs, store, tmp_path, no_gh,
                                                                               monkeypatch):
    sha, ticket = publishing(store)
    monkeypatch.delenv("AWB_DOCS_POST", raising=False)
    runner = Runner()
    out = docsgithub.post("DR-0001", sha, ticket, folder=store, state=tmp_path / "tickets", runner=runner)
    assert out == {"ok": False, "sure": True, "error": "posting is switched off on this helper"}
    assert runner.calls == [] and not (tmp_path / "tickets").exists()
    with pytest.raises(RuntimeError):
        docsgithub._gh(["api"], "{}")
    monkeypatch.setenv("AWB_DOCS_POST", "yes")
    assert docsgithub.post("DR-0001", sha, ticket, folder=store, state=tmp_path / "tickets", runner=runner)["ok"] is False
    assert runner.calls == []
    assert docsgithub.answer({"verb": "status"}) == {"ok": True, "post": False, "account": "shimoza"}


def test_the_post_sends_the_approved_text_once_and_answers_with_the_address(home, docs, store, tmp_path, no_gh,
                                                                            monkeypatch):
    sha, ticket = publishing(store)
    monkeypatch.setenv("AWB_DOCS_POST", "1")
    runner = Runner()
    out = docsgithub.post("DR-0001", sha, ticket, folder=store, state=tmp_path / "tickets", runner=runner)
    assert out == {"ok": True, "url": URL}
    (args, body), = runner.calls
    assert args == ["api", "--method", "POST", "repos/opentelekomcloud-docs/%s/issues" % REPO, "--input", "-"]
    sent = json.loads(body)
    assert set(sent) == {"title", "body"}, "no label and nothing else is sent"
    assert sent["title"] == "[BUG]: The FAQ names Kafka 2.3.0, which cannot be ordered"
    assert sent["body"].startswith("### Impact\n\n") and "### More context\n\n" in sent["body"]
    assert (sent["title"], sent["body"]) == docsreview.payload(docsreport.get("DR-0001", store)[1])
    again = docsgithub.post("DR-0001", sha, ticket, folder=store, state=tmp_path / "tickets", runner=runner)
    assert again["ok"] is False and again["sure"] is False and "used before" in again["error"]
    assert len(runner.calls) == 1, "a ticket posts once"
    assert docsreport.get("DR-0001", store)[0]["state"] == "publishing", "the helper writes nothing in the store"


def test_the_post_checks_the_state_the_ticket_and_the_text_itself(home, docs, store, tmp_path, no_gh, monkeypatch):
    monkeypatch.setenv("AWB_DOCS_POST", "1")
    make(fact())
    sha = docsreview.approve("DR-0001", folder=store)["text_sha256"]
    runner, state = Runner(), tmp_path / "tickets"

    def post(s=sha, t="0123456789abcdef"):
        return docsgithub.post("DR-0001", s, t, folder=store, state=state, runner=runner)

    assert post()["error"] == "the draft does not wait for this post", "approved is not publishing"
    ticket = docsreview.start_post("DR-0001", sha, folder=store)["ticket"]
    assert post()["error"] == "the draft does not wait for this post", "another ticket"
    assert post("0" * 64, ticket)["error"] == "the text is not the one that was approved"
    assert post("short", ticket)["error"] == "the request names no ticket and no hash"
    assert docsgithub.post("DR-0009", sha, ticket, folder=store, state=state, runner=runner)["error"] == (
        "the draft or its history cannot be read")
    path = store / "DR-0001.md"
    path.write_text(path.read_text(encoding="utf-8").replace("A reader plans", "Somebody plans"), encoding="utf-8")
    assert post(sha, ticket)["error"] == "the text is not the one that was approved"
    assert docsgithub.post("DR-0001", sha, ticket, folder=store, state=None, runner=runner)["sure"] is True
    assert runner.calls == [] and not state.exists()


@pytest.mark.parametrize("runner, sure, words", [
    (Runner(1, '{"message":"Not Found","status":"404"}', "gh: Not Found (HTTP 404)\n"), True,
     "GitHub refused the issue (HTTP 404)"),
    (Runner(1, "", "gh: Validation Failed (HTTP 422)\n"), True, "GitHub refused the issue (HTTP 422)"),
    (Runner(1, "", "gh: Server Error (HTTP 502)\n"), False, "gh failed (HTTP 502): the outcome is not known"),
    (Runner(1, "", "To get started with GitHub CLI, please run:  gh auth login\n"), True,
     "gh is not logged in for the helper"),
    (Runner(0, "{}"), False, "gh answered without the address of an issue: the outcome is not known"),
    (Runner(0, json.dumps({"html_url": "https://github.com/opentelekomcloud-docs/other/issues/3"})), False,
     "gh answered without the address of an issue: the outcome is not known"),
    (Runner(raises=subprocess.TimeoutExpired("gh", 60)), False, "gh did not come back: the outcome is not known"),
    (Runner(raises=FileNotFoundError()), True, "gh is not installed for the helper"),
])
def test_the_answer_says_whether_nothing_was_created_or_the_outcome_is_not_known(home, docs, store, tmp_path, no_gh,
                                                                                 monkeypatch, runner, sure, words):
    sha, ticket = publishing(store)
    monkeypatch.setenv("AWB_DOCS_POST", "1")
    out = docsgithub.post("DR-0001", sha, ticket, folder=store, state=tmp_path / "tickets", runner=runner)
    assert out == {"ok": False, "sure": sure, "error": words}


def test_the_look_reads_the_page_again_and_searches_the_terms(home, docs, store):
    make(fact(), dict(SPEC, dup_terms="Kafka 2.3.0; supported versions"))
    asked = []

    def read(url):
        asked.append(url)
        hit = {"html_url": URL, "title": "Kafka 2.3.0 is listed", "state": "open", "created_at": "2026-11-30T08:00:00Z"}
        pull = dict(hit, html_url=URL.replace("/41", "/42"), pull_request={})
        return {"items": [hit, pull, {"html_url": "https://example.test/x", "title": "odd"}]}

    out = docsgithub.check("DR-0001", folder=store, fetch=served(), read=read, now=NOW)
    assert out == {"at": "2026-12-05T09:30:00Z", "page": "same", "terms": ["Kafka 2.3.0", "supported versions"],
                   "duplicates": [{"number": 41, "title": "Kafka 2.3.0 is listed", "url": URL, "state": "open",
                                   "created": "2026-11-30", "term": "Kafka 2.3.0"}]}
    assert len(asked) == 2 and all(u.startswith("https://api.github.com/search/issues?per_page=10&q=") for u in asked)
    assert "repo%3Aopentelekomcloud-docs/" + REPO in asked[0] and "%22Kafka%202.3.0%22" in asked[0]
    fetch = served(RST.replace("2.3.0, ", ""))
    assert docsgithub.check("DR-0001", folder=store, fetch=fetch, read=read)["page"] == "changed"
    assert fetch.calls == ["https://raw.githubusercontent.com/opentelekomcloud-docs/%s/HEAD/umn/source/faqs/"
                           "which_versions_are_supported.rst" % REPO]

    def down(url):
        raise docsreport.ReportError("GitHub could not be read")

    out = docsgithub.check("DR-0001", folder=store, fetch=down, read=down)
    assert out["page"] == "unreadable" and out["duplicates"] is None


def test_find_lists_the_issues_of_the_account_with_the_title_of_the_draft_first(home, docs, store):
    make(fact())
    asked = []

    def read(url):
        asked.append(url)
        return [{"html_url": URL.replace("/41", "/40"), "title": "Something else", "state": "open",
                 "created_at": "2026-12-04T10:00:00Z"},
                {"html_url": URL, "title": "[BUG]: The FAQ names Kafka 2.3.0, which cannot be ordered", "state": "open",
                 "created_at": "2026-12-05T09:29:00Z"}]

    out = docsgithub.find("DR-0001", folder=store, read=read, now=NOW)
    assert [(r["number"], r["same_title"]) for r in out] == [(41, True), (40, False)]
    assert asked == ["https://api.github.com/repos/opentelekomcloud-docs/%s/issues?state=all&per_page=30"
                     "&creator=shimoza&since=2026-12-03T09%%3A30%%3A00Z" % REPO]


def test_the_helper_answers_its_own_uid_one_line_each(home, docs, store, tmp_path, monkeypatch):
    make(fact())
    monkeypatch.delenv("AWB_DOCS_POST", raising=False)
    monkeypatch.setattr(docsgithub, "check", lambda draft_id, folder=None: {"page": "same", "id": draft_id})
    path = str(tmp_path / "gh.sock")
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(path)
    listener.listen(4)

    def loop():
        for _ in range(5):
            conn, _addr = listener.accept()
            docsgithub.serve_one(conn, folder=store)

    threading.Thread(target=loop, daemon=True).start()
    assert docsgithub.call("status", socket_path=path) == {"ok": True, "post": False, "account": "shimoza"}
    assert docsgithub.call("check", socket_path=path, id="DR-0001") == {
        "ok": True, "result": {"page": "same", "id": "DR-0001"}}
    assert docsgithub.call("post", socket_path=path, id="DR-0001", sha256="0" * 64, ticket="0" * 16) == {
        "ok": False, "sure": True, "error": "posting is switched off on this helper"}
    assert docsgithub.call("check", socket_path=path, id="../x")["error"] == "no draft id"
    assert docsgithub.call("delete", socket_path=path, id="DR-0001")["error"] == "unknown verb"
    listener.close()
    with pytest.raises(docsgithub.Unavailable):
        docsgithub.call("status", socket_path=str(tmp_path / "none.sock"))
    monkeypatch.setattr(os, "getuid", lambda: 4242)
    a, b = socket.socketpair()
    docsgithub.serve_one(a)
    assert b.recv(100) == b"", "another uid gets no answer"
    b.close()
    assert docsgithub.main() == 2, "the helper starts on its socket only"


def test_only_the_helper_module_knows_how_to_post():
    """Planted failure: a GitHub write outside awb/tcp/docsgithub.py."""
    helper = (ROOT / "awb/tcp/docsgithub.py").read_text(encoding="utf-8")
    assert helper.count('"--method", "POST"') == 1 and helper.count("subprocess.run(") == 1
    for name in ("awb/tcp/docsreport.py", "awb/tcp/docsreview.py", "awb/tcp/docsclass.py",
                 "awb/tcp/web/docs_review.py"):
        text = (ROOT / name).read_text(encoding="utf-8")
        for word in ("subprocess", "api.github.com", "Authorization", "GH_TOKEN", "GITHUB_TOKEN", '"gh"'):
            assert word not in text, (name, word)
    for name in ("awb/tcp/docsreview.py", "awb/tcp/docsclass.py", "awb/tcp/web/docs_review.py"):
        assert "urlopen" not in (ROOT / name).read_text(encoding="utf-8"), name
    for unit in sorted((ROOT / "seal").rglob("*.service")):
        if "AWB_DOCS_POST" in unit.read_text(encoding="utf-8"):
            assert unit.name == "awb-docs-github.service"
