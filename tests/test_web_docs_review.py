"""The review of the drafts of `awb docs report` behind the owner console (awb/tcp/web/docs_review.py, mounted in
the materials service): the list, one draft, the actions, the two steps of a post. The GitHub helper is a stand-in;
nothing is posted and no command runs. Every name is an invented fixture name.
"""
from __future__ import annotations

import json
import os
import socket
import threading

import pytest

from awb.tcp import docsgithub, docsreport, docsreview
from awb.tcp.web import contract, docs_review, gateway, materials_api
from tests import fixtures
from tests.test_docs_report import REPO, SPEC, docs, fact, make, store  # noqa: F401
from tests.test_web_owner_api import site  # noqa: F401

URL = "https://github.com/opentelekomcloud-docs/%s/issues/41" % REPO


class Helper:
    """The GitHub helper as the service sees it: recorded calls, a set answer per verb."""

    def __init__(self, post=True, there=True):
        self.calls, self.there = [], there
        self.answers = {"status": {"ok": True, "post": post, "account": "shimoza"},
                        "check": {"ok": True, "result": {"at": "2026-12-05T09:30:00Z", "page": "same",
                                                         "terms": ["Kafka 2.3.0"], "duplicates": []}},
                        "find": {"ok": True, "issues": [{"number": 41, "title": "t", "url": URL, "same_title": True}]},
                        "post": {"ok": True, "url": URL}}

    def __call__(self, verb, timeout=None, **args):
        if not self.there:
            raise docsgithub.Unavailable("the GitHub helper does not listen")
        self.calls.append((verb, args))
        return self.answers[verb]


@pytest.fixture
def review(home, docs, store):
    make(fact(), dict(SPEC, dup_terms="Kafka 2.3.0"))
    r = docs_review.Review(folder=store, docs=docs, helper=Helper())
    return r


def act(review, action, **more):
    return review.act(dict(id="DR-0001", action=action, **more))


def base(item):
    return {"version": item["version"], "sha256": item["sha256"]}


def refused(call, status, words=""):
    with pytest.raises(docs_review.Refused) as err:
        call()
    assert err.value.status == status and words in str(err.value), (err.value.status, str(err.value))


def test_the_list_counts_the_states_and_says_what_github_can_do(review, store):
    out = review.rows()
    assert out["readable"] is True and out["counts"]["draft"] == 1 and sum(out["counts"].values()) == 1
    assert out["github"] == {"helper": True, "post": True, "account": "shimoza"}
    row, = out["rows"]
    assert row == {"id": "DR-0001", "state": "draft", "category": "documentation bug", "doc_type": "User guide",
                   "section": "FAQs", "flags": ["faq"], "repo": "opentelekomcloud-docs/" + REPO, "kb": row["kb"],
                   "checked": row["checked"], "title": "[BUG]: The FAQ names Kafka 2.3.0, which cannot be ordered",
                   "drafted": row["drafted"], "version": 1, "issue": "", "waits": "owner"}
    review.helper.there = False
    assert review.rows()["github"] == {"helper": False, "post": False, "account": ""}
    assert not (store / "DR-0001.d").exists(), "the list writes nothing"


def test_one_draft_comes_with_its_text_its_history_and_a_difference(review):
    item = review.item("id=DR-0001")
    assert item["id"] == "DR-0001" and item["version"] == 1 and [e["action"] for e in item["events"]] == ["drafted"]
    assert item["categories"] == list(docsreport.docsclass.CATEGORIES) and item["form_name"] == "Bug Report"
    assert item["addresses"]["search"] == ("https://github.com/opentelekomcloud-docs/%s/issues?q=is%%3Aissue%%20Kafka"
                                           "%%202.3.0" % REPO)
    fields = {f["label"]: f["text"] for f in item["fields"]}
    out = act(review, "edit", base=base(item), fields=dict(fields, title=item["title"], Impact="A shorter impact."))
    assert out["version"] == 2 and out["fields"][0]["text"] == "A shorter impact."
    lines = review.item("id=DR-0001&from=1&to=2")["diff"]
    assert (lines["from"], lines["to"]) == (1, 2) and {"kind": "add", "text": "A shorter impact."} in lines["lines"]
    refused(lambda: review.item("id=DR-0001&from=1&to=9"), 404, "No such version.")
    refused(lambda: review.item("id=DR-0001&from=x&to=2"), 400)
    refused(lambda: review.item("id=DR-0009"), 404, "no draft DR-0009")
    for bad in ("id=../x", "", "id=DR-0001&other=1", "id=DR-0001&id2=x&y=1&z=2"):
        refused(lambda: review.item(bad), 400)


def test_the_actions_move_the_draft_on_the_version_read_and_refusals_name_fields_only(review, store):
    """Edit, category, comment and approve name the version the owner read (P3-6 of the review of 2026-12-05): each
    is refused with 400 without base and with 409 on a version the drafter overtook."""
    item = review.item("id=DR-0001")
    fields = dict({f["label"]: f["text"] for f in item["fields"]}, title=item["title"])
    name = fixtures.CUSTOMER_FORMS[1]
    with pytest.raises(docs_review.Refused) as err:
        act(review, "edit", base=base(item), fields=dict(fields, Impact="Seen while working for %s." % name))
    assert err.value.status == 422 and str(err.value) == "Impact: name" and name not in str(err.value)
    refused(lambda: act(review, "edit", fields=fields), 400, "base")
    stale = base(item)
    item = act(review, "edit", base=stale, fields=dict(fields, Impact="An impact of the second version."))
    refused(lambda: act(review, "approve", base=stale), 409, "changed since you read it")
    refused(lambda: act(review, "category", category="outdated page", why="It was right once."), 400, "base")
    refused(lambda: act(review, "category", base=stale, category="outdated page"), 409, "changed since you read it")
    item = act(review, "category", base=base(item), category="outdated page", why="It was right once.")
    assert item["category"] == "outdated page"
    refused(lambda: act(review, "category", base=base(item), category="typo"), 422, "category: one of")
    item = act(review, "approve", base=base(item))
    assert item["state"] == "approved" and "publish" in item["can"]
    refused(lambda: act(review, "comment", comment="Name the region."), 400, "base")
    assert docsreport.get("DR-0001", store)[0]["state"] == "approved", "a comment without base changes nothing"
    item = act(review, "comment", base=base(item), comment="Name the region.")
    assert item["state"] == "rework" and item["comment"] == "Name the region." and item["waits"] == "drafter"
    assert act(review, "take-back")["state"] == "draft"
    refused(lambda: act(review, "drop", why=""), 422, "why: ")
    assert act(review, "drop", why="not worth it")["state"] == "dropped"
    assert act(review, "restore")["state"] == "draft"
    for bad in ({"id": "DR-0001", "action": "delete"}, {"id": "x", "action": "approve"}, [], "x",
                {"id": "DR-0001", "action": "comment"}, {"id": "DR-0001", "action": "approve", "base": {"version": "1"}}):
        refused(lambda: review.act(bad), 400)
    for action in ("edit", "category", "comment", "approve"):
        refused(lambda: review.act({"id": "DR-0009", "action": action}), 404)
    assert [e["action"] for e in docsreview.events_of(store, "DR-0001")] == [
        "drafted", "edited", "category", "approved", "comment", "taken back", "dropped", "restored"]
    assert all(e["actor"] in ("owner", "drafter") for e in docsreview.events_of(store, "DR-0001"))


def test_the_look_at_github_is_kept_and_needs_the_helper(review):
    item = act(review, "check")
    assert item["checks"]["page"] == "same" and review.helper.calls[-1] == ("check", {"id": "DR-0001"})
    assert act(review, "find")["found"][0]["url"] == URL
    review.helper.answers["check"] = {"ok": False, "error": "x"}
    refused(lambda: act(review, "check"), 502, "GitHub could not be read")
    review.helper.there = False
    refused(lambda: act(review, "check"), 503, "The GitHub helper does not run on this host")
    assert review.item("id=DR-0001")["checks"]["page"] == "same", "the last look stays"


def approved(review):
    item = review.item("id=DR-0001")
    return act(review, "approve", base=base(item))


def test_a_post_takes_two_steps_and_the_second_needs_the_word_of_the_first(review, store):
    refused(lambda: act(review, "prepare"), 422, "DR-0001 is not approved")
    item = approved(review)
    sha = item["sha256"]
    refused(lambda: review.publish({"id": "DR-0001", "sha256": sha}), 409, "The confirmation is missing")
    refused(lambda: review.publish({"id": "DR-0001", "sha256": sha, "confirm": "0" * 16}), 409)
    shown = act(review, "prepare")["prepare"]
    assert shown["sha256"] == sha and shown["repo"] == "opentelekomcloud-docs/" + REPO and shown["seconds"] == 600
    assert shown["title"].startswith("[BUG]: ") and shown["body"].startswith("### Impact\n\n")
    assert shown["github"] == {"helper": True, "post": True, "account": "shimoza"}
    assert not [c for c in review.helper.calls if c[0] == "post"], "prepare posts nothing"
    out = review.publish({"id": "DR-0001", "sha256": sha, "confirm": shown["confirm"]})
    assert out["state"] == "published" and out["issue"] == URL and out["note"] == ""
    posts = [c for c in review.helper.calls if c[0] == "post"]
    assert len(posts) == 1 and posts[0][1]["id"] == "DR-0001" and posts[0][1]["sha256"] == sha
    assert posts[0][1]["ticket"] == [e for e in docsreview.events_of(store, "DR-0001")
                                     if e["action"] == "publish started"][0]["note"]
    refused(lambda: review.publish({"id": "DR-0001", "sha256": sha, "confirm": shown["confirm"]}), 409)
    assert len([c for c in review.helper.calls if c[0] == "post"]) == 1, "the word is good once"
    for bad in ({}, [], {"id": "DR-0001", "sha256": "short", "confirm": "x"}, {"id": "x", "sha256": sha}):
        refused(lambda: review.publish(bad), 400)


def test_the_word_is_for_one_text_and_ten_minutes(review):
    item = approved(review)
    now = [1000.0]
    review.clock = lambda: now[0]
    word = act(review, "prepare")["prepare"]["confirm"]
    refused(lambda: review.publish({"id": "DR-0001", "sha256": "0" * 64, "confirm": word}), 409)
    word = act(review, "prepare")["prepare"]["confirm"]
    now[0] += 601
    refused(lambda: review.publish({"id": "DR-0001", "sha256": item["sha256"], "confirm": word}), 409, "ten minutes")
    first = act(review, "prepare")["prepare"]["confirm"]
    second = act(review, "prepare")["prepare"]["confirm"]
    refused(lambda: review.publish({"id": "DR-0001", "sha256": item["sha256"], "confirm": first}), 409)
    assert second != first and not [c for c in review.helper.calls if c[0] == "post"]
    assert review.item("id=DR-0001")["state"] == "approved"


def test_without_the_helper_a_publish_changes_nothing(review, store):
    item = approved(review)
    for helper, words in ((Helper(there=False), "The GitHub helper does not run on this host"),
                          (Helper(post=False), "Posting is switched off")):
        review.helper = Helper()
        word = act(review, "prepare")["prepare"]["confirm"]
        review.helper = helper
        refused(lambda: review.publish({"id": "DR-0001", "sha256": item["sha256"], "confirm": word}), 503, words)
        assert not [c for c in helper.calls if c[0] == "post"]
    assert docsreport.get("DR-0001", store)[0]["state"] == "approved"
    assert "publish started" not in [e["action"] for e in docsreview.events_of(store, "DR-0001")]
    out = act(review, "record", url=URL)
    assert out["state"] == "published" and out["issue"] == URL, "the owner opened the filled form himself"


def test_a_refused_post_is_approved_again_and_an_unknown_outcome_waits(review, store):
    item = approved(review)

    def publish():
        word = act(review, "prepare")["prepare"]["confirm"]
        return review.publish({"id": "DR-0001", "sha256": item["sha256"], "confirm": word})

    review.helper.answers["post"] = {"ok": False, "sure": True, "error": "GitHub refused the issue (HTTP 403)"}
    out = publish()
    assert out["state"] == "approved" and out["note"] == (
        "Nothing was posted: GitHub refused the issue (HTTP 403). The draft is approved again.")
    review.helper.answers["post"] = {"ok": False, "sure": False, "error": "gh did not come back"}
    out = publish()
    assert out["state"] == "publishing" and out["note"].startswith("The outcome of the post is not known: gh did not")
    assert out["can"] == ["find", "record", "release"]
    refused(lambda: act(review, "prepare"), 422, "DR-0001 is not approved")
    assert act(review, "release")["state"] == "approved"

    def broken(verb, timeout=None, **args):
        if verb == "post":
            raise docsreport.ReportError("the GitHub helper gave no answer")
        return {"ok": True, "post": True, "account": "shimoza"}

    review.helper = broken
    out = publish()
    assert out["state"] == "publishing" and "the helper gave no answer" in out["note"]
    assert act(review, "record", url=URL)["state"] == "published"
    assert [e["action"] for e in docsreview.events_of(store, "DR-0001")][-8:] == [
        "publish started", "not posted", "publish started", "outcome not known", "released", "publish started",
        "outcome not known", "recorded"]


# ------------------------------------------------------------------------------- the mount in the materials service

class Service:
    """The materials service's handler on a socket of its own, the peer check passing for this uid."""

    def __init__(self, review, root):
        self.path = str(root / "materials.sock")
        self.srv = materials_api.Server("", materials_api.Handler, bind_and_activate=False)
        self.srv.socket.close()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(self.path)
        sock.listen(8)
        self.srv.socket = sock
        self.srv.web_uid, self.srv.read_uids = os.getuid(), set()
        self.srv.docs_review = review
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def call(self, path, method="GET", body=None, level="owner", media="application/json"):
        c = gateway.UnixConnection(self.path, timeout=20)
        headers = {"X-AWB-Level": level}
        if body is not None:
            headers["Content-Type"] = media
            body = json.dumps(body).encode()
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        out = (r.status, dict(r.getheaders()), json.loads(r.read()))
        c.close()
        return out

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def test_the_materials_service_answers_the_review_for_the_owner_level_alone(review, tmp_path):
    service = Service(review, tmp_path)
    try:
        status, headers, data = service.call(docs_review.ROWS)
        assert status == 200 and data["rows"][0]["id"] == "DR-0001" and headers["Cache-Control"] == "no-store, private"
        status, _, data = service.call(docs_review.ITEM + "?id=DR-0001")
        assert status == 200 and data["state"] == "draft"
        seen = {"version": data["version"], "sha256": data["sha256"]}
        status, _, data = service.call(docs_review.ACT, "POST", {"id": "DR-0001", "action": "approve", "base": seen})
        assert status == 200 and data["state"] == "approved"
        status, _, data = service.call(docs_review.PUBLISH, "POST", {"id": "DR-0001", "sha256": data["sha256"]})
        assert status == 409 and data["error"].startswith("The confirmation is missing")
        assert service.call(docs_review.ITEM + "?id=DR-0009")[0] == 404
        assert service.call(docs_review.ACT, "POST", {"id": "DR-0001", "action": "x"})[0] == 400
        assert service.call(docs_review.ACT, "POST", {"id": "DR-0001", "action": "approve"}, media="text/plain")[0] == 400
        assert service.call(docs_review.ACT)[0] == 405 and service.call(docs_review.ROWS, "POST", {})[0] == 405
        for path in docs_review.PATHS:
            status, _, data = service.call(path, level="reader")
            assert (status, data) == (403, {"error": "Not allowed."}), path
    finally:
        service.close()


def test_the_gateway_routes_the_review_to_the_materials_service_and_the_contract_names_it():
    rows = {(m, p): (sock, query) for m, p, sock, query in gateway.OWNER_ROUTES}
    assert rows[("GET", docs_review.ROWS)] == ("materials_socket", False)
    assert rows[("GET", docs_review.ITEM)] == ("materials_socket", True)
    assert rows[("POST", docs_review.ACT)] == ("materials_socket", False)
    assert rows[("POST", docs_review.PUBLISH)] == ("materials_socket", False)
    assert gateway.OWNER_LONG_BODIES[docs_review.ACT] <= docs_review.BODY_MAX
    doc = contract.build()
    ops = {(m.upper(), p): op for m, p, op in contract.operations(doc)}
    for key in rows:
        if key[1].startswith(docs_review.ROWS):
            assert ops[key]["security"] == [{"owner": []}], key
    assert contract.check(doc) == []


def test_the_answers_fit_the_contract(review):
    doc = contract.build()
    schemas = doc["components"]["schemas"]
    item = review.item("id=DR-0001")
    assert contract.validate(doc, review.rows(), schemas["DocsReview"]) == []
    assert contract.validate(doc, item, schemas["DocsReviewItem"]) == []
    out = act(review, "approve", base=base(item))
    assert contract.validate(doc, out, schemas["DocsReviewItem"]) == []
    shown = act(review, "prepare")
    assert contract.validate(doc, shown, schemas["DocsReviewItem"]) == []
    out = review.publish({"id": "DR-0001", "sha256": out["sha256"], "confirm": shown["prepare"]["confirm"]})
    assert contract.validate(doc, out, schemas["DocsReviewItem"]) == []
    assert contract.validate(doc, act(review, "check"), schemas["DocsReviewItem"]) == []
    assert contract.validate(doc, act(review, "find"), schemas["DocsReviewItem"]) == []


def test_the_review_page_is_its_own_fixed_file_on_the_owner_host_with_the_rules_of_the_owner_page(site):
    """The review lives on /docs beside the owner page (owner-docs.html), so both pages stay small; it keeps the
    rules of the owner page: script hashes, no innerHTML, no address literal, no word of the owner's secrets."""
    from pathlib import Path

    from tests.test_web_owner_api import OWNER, owner_headers
    status, _, _ = site.request("/docs", host=OWNER)
    assert status == 303
    token = site.owner_session()
    status, h, page = site.request("/docs", host=OWNER, headers=owner_headers(site, token))
    assert status == 200 and page == Path(gateway.__file__).with_name("owner-docs.html").read_bytes()
    assert h["Cross-Origin-Opener-Policy"] == "same-origin" and "'sha256-" in h["Content-Security-Policy"]
    text = page.decode()
    for word in ("awb vault", "awb keys", "sudo", "awb intake", "awb register", "passphrase"):
        assert word not in text, word
    assert "innerHTML" not in text and "http://" not in text and "https://" not in text
    for path in docs_review.PATHS:
        assert path in text or path == docs_review.ROWS + "/item" and "/item?id=" in text
    owner = Path(gateway.__file__).with_name("owner.html").read_text(encoding="utf-8")
    assert 'href="/docs"' in owner
