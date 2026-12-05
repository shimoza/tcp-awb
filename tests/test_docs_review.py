"""The review of the drafts of `awb docs report` (awb/tcp/docsclass.py, awb/tcp/docsreview.py): every draft states
its category, the type and the section of its document; the owner edits, comments, approves and drops; the drafter
rewrites; every version and every action is kept and a changed history shows; the books of the post never post.

The knowledge base, the mirror, the register and the stores are temporary; every name is an invented fixture name.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import pytest

from awb.tcp import docsclass, docsreport, docsreview
from tests import fixtures
from tests.test_docs_report import (COMMIT, DAY, FORM, PAGE, QUOTE, REPO, RST, SPEC, TODAY, docs, fact, make, run,  # noqa: F401
                                    served, store)

NOW = datetime(2026, 12, 5, 9, 30, tzinfo=timezone.utc)
DEMAND = """name: Feature Demand
description: Request a new feature or enhancement
title: "[DEMAND]: "
labels: ["demand"]

body:
  - type: textarea
    id: summary
    attributes:
      label: Summary
    validations:
      required: true

  - type: textarea
    id: description
    attributes:
      label: Feature Description
    validations:
      required: true

  - type: checkboxes
    id: doc_type
    attributes:
      label: Documents Requested
      options:
        - label: "API"
        - label: "UMN"
    validations:
      required: true

  - type: textarea
    id: additional_context
    attributes:
      label: Additional Context
"""
FIRST_FILE = """id: DR-0001
state: draft
repo: opentelekomcloud-docs/%s
form: bug-report.yml
kb: KB-AB12
grade: live
checked: %s
evidence: live call
page: elastic-volume-service/api-ref/source/out-of-date_apis/api/disk_management/querying_a_disk.rst
mirror_commit: %s
page_read: mirror of %s and GitHub on %s
drafted: %s
approved:\x20
text_sha256:\x20
dropped:\x20
why:\x20
---
title: [BUG]: A page of before

### Impact

A reader is misled.

""" % (REPO, DAY, COMMIT, DAY, DAY, DAY)


def base(head_or_item, folder):
    head, issue = docsreport.get(head_or_item["id"], folder)
    return {"version": int(head["version"]), "sha256": docsreport.text_hash(issue)}


def fields(folder, draft_id="DR-0001", **changes):
    _, issue = docsreport.get(draft_id, folder)
    out = docsreport.fields_of(issue)
    out.update(changes)
    return out


@pytest.fixture
def demand(docs):
    (docs / REPO / ".github" / "ISSUE_TEMPLATE" / "demand.yml").write_text(DEMAND, encoding="utf-8")
    return docs


# ------------------------------------------------------------------------------------------- what a draft states

@pytest.mark.parametrize("page, doc_type, section, flags", [
    ("distributed-message-service/umn/source/creating_a_kafka_instance.rst", "User guide", "Top level", []),
    ("web-application-firewall/api-ref/source/apis/domain_names/creating_a_domain_name.rst", "API reference",
     "APIs / Domain names", []),
    ("elastic-volume-service/api-ref/source/out-of-date_apis/api/disk_management/querying_loading_progress.rst",
     "API reference", "Out-of-date APIs / API / Disk management", ["out-of-date-apis"]),
    ("web-application-firewall-dedicated/umn/source/website_settings/recommended_configurations/configuring_tls.rst",
     "User guide", "Website settings / Recommended configurations", []),
    (PAGE, "User guide", "FAQs", ["faq"]),
    ("some-service/umn/source/faq_what_is_it.rst", "User guide", "Top level", ["faq"]),
    ("some-service/dev-guide/source/out_of_date/old.rst", "Developer guide", "Out of date", ["out-of-date-apis"]),
    ("not a page", "", "", []),
])
def test_the_type_the_section_and_the_flags_come_from_the_path_of_the_page(page, doc_type, section, flags):
    found = docsclass.classify(page)
    assert (found["doc_type"], found["section"], found["flags"]) == (doc_type, section, flags)


def test_a_category_maps_to_the_issue_form_and_other_words_are_refused():
    assert docsclass.CATEGORIES == ("documentation bug", "software bug", "feature gap", "outdated page", "unclear")
    assert [docsclass.FORM_OF[c] for c in docsclass.CATEGORIES] == ["bug", "bug", "demand", "bug", ""]
    assert docsclass.category("") == "documentation bug" and docsclass.category(" Feature  Gap ") == "feature gap"
    assert docsclass.form_kind("bug-report.yml") == "bug" and docsclass.form_kind("demand.yml") == "demand"
    for bad in ("typo", "bug", "documentation"):
        with pytest.raises(ValueError):
            docsclass.category(bad)
    assert docsclass.terms(" cipher_3 ;  Kafka 2.3.0;cipher_3") == ["cipher_3", "Kafka 2.3.0"]
    for bad in ("a;b;c;d", "x", "one; two; three; four", "bad|term"):
        with pytest.raises(ValueError):
            docsclass.terms(bad)
    with pytest.raises(ValueError):
        docsclass.why("x" * 201)


def test_the_address_of_the_filled_form_names_every_field_and_is_not_built_too_long():
    address = docsclass.form_address("opentelekomcloud-docs", REPO, "bug-report.yml", "[BUG]: A title",
                                     {"users_impact": "Readers & users", "url": "https://docs.otc.t-systems.com/x.html",
                                      "empty": ""})
    assert address.startswith("https://github.com/opentelekomcloud-docs/%s/issues/new?template=bug-report.yml&" % REPO)
    assert "title=%5BBUG%5D%3A%20A%20title" in address and "users_impact=Readers%20%26%20users" in address
    assert "empty=" not in address
    assert docsclass.form_address("opentelekomcloud-docs", REPO, "bug-report.yml", "t", {"d": "x" * 7000}) == ""


def test_a_new_draft_states_its_category_its_document_and_its_section(home, docs, store):
    e = fact()
    head = make(e, dict(SPEC, category="outdated page", category_why="The FAQ kept a version that is gone.",
                        dup_terms="Kafka 2.3.0; supported versions"))
    assert (head["category"], head["doc_type"], head["section"], head["flags"]) == (
        "outdated page", "User guide", "FAQs", "faq")
    assert head["category_why"] == "The FAQ kept a version that is gone."
    assert head["dup_terms"] == "Kafka 2.3.0; supported versions" and head["version"] == "1"
    text = (store / "DR-0001.md").read_text(encoding="utf-8")
    assert text.startswith("id: DR-0001\nstate: draft\ncategory: outdated page\n")
    assert docsreport.parse(text)[0] == head
    plain = make(e, folder=store / "other")
    assert plain["category"] == "documentation bug" and plain["category_why"] == ""
    with pytest.raises(docsreport.Refused) as err:
        make(e, dict(SPEC, category="typo"), folder=store / "third")
    assert str(err.value).startswith("category: one of")


def test_a_draft_written_before_the_category_existed_still_parses(home, store):
    store.mkdir()
    (store / "DR-0001.md").write_text(FIRST_FILE, encoding="utf-8")
    head, issue = docsreport.get("DR-0001", store)
    assert head["category"] == "documentation bug" and head["doc_type"] == "API reference"
    assert head["section"] == "Out-of-date APIs / API / Disk management" and head["flags"] == "out-of-date-apis"
    assert head["version"] == "1" and head["drafter"] == "dev" and head["issue"] == ""
    assert docsreport.view(store)["rows"][0]["id"] == "DR-0001"
    row = docsreview.rows(store)["rows"][0]
    assert row["flags"] == ["out-of-date-apis"] and row["waits"] == "owner"
    assert (store / "DR-0001.md").read_text(encoding="utf-8") == FIRST_FILE, "a read rewrites nothing"


def test_a_feature_gap_is_written_for_the_feature_demand_form(home, demand, store):
    head = make(fact(), dict(SPEC, category="feature gap", reproduce="", preconditions=""))
    assert head["form"] == "demand.yml" and head["category"] == "feature gap"
    _, issue = docsreport.get("DR-0001", store)
    assert issue.startswith("title: [DEMAND]: The FAQ names Kafka 2.3.0, which cannot be ordered\n")
    parts = docsreport.fields_of(issue)
    assert list(parts) == ["title", "Summary", "Feature Description", "Documents Requested", "Additional Context"]
    assert parts["Documents Requested"] == "- [ ] API\n- [X] UMN"
    assert "Business context:\n" in parts["Feature Description"] and "Success criteria:\n" in parts["Feature Description"]
    assert parts["Additional Context"].startswith("Document address: https://docs.otc.t-systems.com/")
    assert docsreport.approve("DR-0001", folder=store)["state"] == "approved"


def test_a_feature_gap_needs_the_demand_form_of_the_repository(home, docs, store):
    with pytest.raises(docsreport.Refused) as err:
        make(fact(), dict(SPEC, category="feature gap"))
    assert str(err.value) == "form: the repository carries no Feature Demand issue form"


def test_an_unclear_draft_is_never_approved(home, docs, store):
    make(fact(), dict(SPEC, category="unclear", category_why="The page and the service disagree."))
    for call in (lambda: docsreport.approve("DR-0001", folder=store),
                 lambda: docsreview.approve("DR-0001", folder=store)):
        with pytest.raises(docsreport.Refused) as err:
            call()
        assert str(err.value).startswith("category: unclear")
    item = docsreview.item("DR-0001", folder=store, docs=docs)
    assert "approve" not in item["can"] and item["blocked"].startswith("The category is unclear")
    assert item["addresses"]["form"] == ""
    docsreview.classify("DR-0001", category="software bug", why="The API refuses what the page allows.", folder=store)
    assert docsreview.approve("DR-0001", folder=store)["state"] == "approved"


# --------------------------------------------------------------------------------------- versions and the history

def test_the_history_starts_with_the_draft_and_keeps_every_version(home, docs, store):
    make(fact())
    item = docsreview.item("DR-0001", folder=store, docs=docs, now=NOW)
    assert item["version"] == 1 and item["state"] == "draft" and item["waits"] == "owner"
    assert [e["action"] for e in item["events"]] == ["drafted"] and item["events"][0]["at"] == "2026-12-05T09:30:00Z"
    assert item["title"].startswith("[BUG]: ") and [f["label"] for f in item["fields"]] == [
        "Impact", "Document address", "Description", "More context"]
    assert [f["locked"] for f in item["fields"]] == [False, True, False, False]
    assert item["can"] == ["edit", "category", "comment", "approve", "drop"]
    assert item["addresses"]["form"].startswith(
        "https://github.com/opentelekomcloud-docs/%s/issues/new?template=bug-report.yml&title=" % REPO)
    assert "users_impact=" in item["addresses"]["form"] and "additional_context=" in item["addresses"]["form"]
    first = store / "DR-0001.d" / "v0001.md"
    assert first.read_text(encoding="utf-8") == docsreport.get("DR-0001", store)[1]
    assert oct(first.stat().st_mode & 0o777) == "0o400"

    head = docsreview.edit("DR-0001", fields(store, Impact="A reader orders a version that is not offered."),
                           base=base(item, store), folder=store, now=NOW)
    assert head["version"] == "2" and head["state"] == "draft"
    assert (store / "DR-0001.d" / "v0002.md").is_file() and first.is_file()
    lines = docsreview.diff("DR-0001", 1, 2, store)
    assert {"kind": "add", "text": "A reader orders a version that is not offered."} in lines
    assert [d["kind"] for d in lines].count("del") == 1 and lines[0] == {"kind": "same", "text": lines[0]["text"]}
    assert [e["action"] for e in docsreview.events_of(store, "DR-0001")] == ["drafted", "edited"]
    assert [v["n"] for v in docsreview.item("DR-0001", folder=store, docs=docs)["versions"]] == [1, 2]


def test_an_action_on_a_text_the_owner_did_not_see_is_refused(home, docs, store):
    make(fact())
    seen = base({"id": "DR-0001"}, store)
    docsreview.edit("DR-0001", fields(store, Impact="A first edit of the impact."), base=seen, folder=store)
    for call in (lambda: docsreview.edit("DR-0001", fields(store, Impact="A second one."), base=seen, folder=store),
                 lambda: docsreview.approve("DR-0001", base=seen, folder=store),
                 lambda: docsreview.comment("DR-0001", "Shorter please.", base=seen, folder=store)):
        with pytest.raises(docsreview.Conflict) as err:
            call()
        assert "changed since you read it" in str(err.value)
    head, _ = docsreport.get("DR-0001", store)
    assert head["version"] == "2" and head["state"] == "draft"


def test_an_edit_the_screen_stops_is_not_saved(home, docs, store):
    make(fact())
    before = (store / "DR-0001.md").read_text(encoding="utf-8")
    for label, text, reason in (
            ("Impact", "Seen while working for %s." % fixtures.CUSTOMER_FORMS[1], "Impact: name"),
            ("Description", "Seen on test-10999.", "Description: tenant"),
            ("Impact", "", "Impact: empty"),
            ("More context", "A line\n### Impact\nanother", "More context: at most"),
            ("title", "[BUG]: one\ntwo", "title: one line")):
        with pytest.raises(docsreport.Refused) as err:
            docsreview.edit("DR-0001", fields(store, **{label: text}), base=base({"id": "DR-0001"}, store), folder=store)
        assert str(err.value).startswith(reason), reason
    with pytest.raises(docsreport.Refused) as err:
        docsreview.edit("DR-0001", {"title": "x"}, base=None, folder=store)
    assert str(err.value).startswith("fields: ")
    with pytest.raises(docsreport.Refused) as err:
        docsreview.edit("DR-0001", fields(store), base=None, folder=store)
    assert str(err.value) == "nothing changed"
    assert (store / "DR-0001.md").read_text(encoding="utf-8") == before
    assert not (store / "DR-0001.d" / "v0002.md").exists()


def test_an_edit_takes_the_yes_back_and_a_hand_edit_of_the_file_is_a_version(home, docs, store):
    make(fact())
    assert docsreview.approve("DR-0001", folder=store, now=NOW)["approved"] == "2026-12-05"
    head = docsreview.edit("DR-0001", fields(store, Impact="A changed impact after the yes."), base=None, folder=store)
    assert head["state"] == "draft" and head["approved"] == "" and head["text_sha256"] == ""
    docsreview.approve("DR-0001", folder=store)
    path = store / "DR-0001.md"
    path.write_text(path.read_text(encoding="utf-8").replace("A changed impact", "A hand written impact"),
                    encoding="utf-8")
    item = docsreview.item("DR-0001", folder=store, docs=docs)
    assert item["state"] == "draft" and item["version"] == 3
    assert [e["action"] for e in item["events"]][-2:] == ["approved", "edited in the file"]
    assert item["events"][-1]["actor"] == "file" and item["events"][-1]["state"] == "draft"
    assert "A hand written impact" in (store / "DR-0001.d" / "v0003.md").read_text(encoding="utf-8")


def test_a_yes_and_a_drop_by_command_show_in_the_history(home, docs, store, capsys, monkeypatch):
    e = fact()
    monkeypatch.setattr(docsreport, "fetch_page", served())
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps(SPEC)))
    assert run(["draft", e.id, "--spec", "-"], capsys)[0] == 0
    assert run(["approve", "DR-0001"], capsys)[0] == 0
    code, out, _ = run(["history", "DR-0001"], capsys)
    assert code == 0 and out.splitlines()[0] == "DR-0001  approved  version 1"
    assert [ln.split()[3] for ln in out.splitlines()[1:]] == ["drafted", "approved"]
    assert [ln.split()[2] for ln in out.splitlines()[1:]] == ["drafter", "command"]
    assert run(["drop", "DR-0001", "--why", "not worth an issue"], capsys)[0] == 0
    assert run(["restore", "DR-0001"], capsys)[1] == "DR-0001 is a draft again\n"
    assert [e["action"] for e in docsreview.events_of(store, "DR-0001")] == [
        "drafted", "approved", "dropped", "restored"]
    assert docsreview.events_of(store, "DR-0001")[2]["note"] == "not worth an issue"


def test_a_changed_or_removed_line_of_the_history_shows(home, docs, store):
    make(fact())
    docsreview.comment("DR-0001", "Name the region.", folder=store)
    docsreview.take_back("DR-0001", folder=store)
    path = store / "DR-0001.d" / "events.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    for planted in ([lines[0], lines[2]], [lines[0], lines[1].replace("Name the region.", "Name it."), lines[2]],
                    [lines[1], lines[2]]):
        path.write_text("\n".join(planted) + "\n", encoding="utf-8")
        with pytest.raises(docsreport.ReportError) as err:
            docsreview.item("DR-0001", folder=store, docs=docs)
        assert "does not chain" in str(err.value)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert docsreview.item("DR-0001", folder=store, docs=docs)["state"] == "draft"


# ----------------------------------------------------------------------------------------------- the rework loop

def test_a_comment_sends_the_draft_to_rework_and_a_rewrite_brings_it_back(home, docs, store, capsys):
    e = fact()
    make(e)
    docsreview.approve("DR-0001", folder=store)
    head = docsreview.comment("DR-0001", "Say which versions the catalog lists.\nKeep the title.", folder=store)
    assert head["state"] == "rework" and head["approved"] == "" and head["text_sha256"] == ""
    item = docsreview.item("DR-0001", folder=store, docs=docs)
    assert item["waits"] == "drafter" and item["comment"].startswith("Say which versions")
    assert item["can"] == ["edit", "category", "comment", "take-back", "drop"]
    with pytest.raises(docsreport.Refused) as err:
        docsreview.approve("DR-0001", folder=store)
    assert "waits for its rewrite" in str(err.value)
    code, out, _ = run(["rework"], capsys)
    assert code == 0 and out.startswith("DR-0001  version 1  [BUG]: The FAQ names Kafka 2.3.0")
    assert "    Say which versions the catalog lists.\n    Keep the title.\n" in out
    assert "1 draft(s) wait for a rewrite" in out

    spec = dict(SPEC, result="The answer lists the versions 2.7 and 3.x only, on every call of that day.")
    head = docsreview.rewrite("DR-0001", json.dumps(spec), note="result names the versions", folder=store, docs=docs,
                              fetch=served())
    assert head["state"] == "draft" and head["version"] == "2" and head["category"] == "documentation bug"
    events = docsreview.events_of(store, "DR-0001")
    assert [(e["actor"], e["action"]) for e in events][-2:] == [("owner", "comment"), ("drafter", "rewritten")]
    assert events[-1]["note"] == "result names the versions"
    assert "on every call of that day" in docsreport.get("DR-0001", store)[1]
    assert run(["rework"], capsys)[0] == 1
    assert docsreview.approve("DR-0001", folder=store)["state"] == "approved"
    with pytest.raises(docsreport.Refused) as err:
        docsreview.rewrite("DR-0001", json.dumps(spec), folder=store, docs=docs, fetch=served())
    assert "only a draft or a draft in rework is rewritten" in str(err.value)


def test_a_rewrite_passes_every_check_of_a_first_draft_and_keeps_the_owners_category(home, docs, store):
    make(fact())
    docsreview.classify("DR-0001", category="outdated page", why="The version left the catalog.", folder=store)
    docsreview.comment("DR-0001", "Shorter.", folder=store)
    for spec, reason in ((dict(SPEC, quote="A quote the page does not carry at all."), "quote: the page"),
                         (dict(SPEC, result="Seen on test-10999."), "description: tenant")):
        with pytest.raises(docsreport.Refused) as err:
            docsreview.rewrite("DR-0001", json.dumps(spec), folder=store, docs=docs, fetch=served())
        assert str(err.value).startswith(reason)
    assert docsreport.get("DR-0001", store)[0]["state"] == "rework"
    head = docsreview.rewrite("DR-0001", json.dumps(dict(SPEC, impact="A shorter impact line.")), folder=store,
                              docs=docs, fetch=served())
    assert head["category"] == "outdated page" and head["category_why"] == "The version left the catalog."


def test_a_comment_carries_no_name_and_is_taken_back_by_the_owner(home, docs, store):
    make(fact())
    with pytest.raises(docsreport.Refused) as err:
        docsreview.comment("DR-0001", "As %s asked." % fixtures.CUSTOMER_FORMS[1], folder=store)
    assert str(err.value) == "comment: name"
    for bad in ("", "x" * 2001):
        with pytest.raises(docsreport.Refused):
            docsreview.comment("DR-0001", bad, folder=store)
    assert docsreport.get("DR-0001", store)[0]["state"] == "draft"
    docsreview.comment("DR-0001", "Shorter.", folder=store)
    assert docsreview.take_back("DR-0001", folder=store)["state"] == "draft"
    with pytest.raises(docsreport.Refused):
        docsreview.take_back("DR-0001", folder=store)


def test_a_category_of_the_other_form_sends_the_draft_to_rework(home, demand, store):
    make(fact())
    docsreview.approve("DR-0001", folder=store)
    head = docsreview.classify("DR-0001", category="outdated page", why="It was right once.", folder=store)
    assert head["state"] == "approved" and head["category"] == "outdated page"
    head = docsreview.classify("DR-0001", category="feature gap", folder=store)
    assert head["state"] == "rework" and head["approved"] == "" and head["category_why"] == ""
    waiting = docsreview.waiting(store)
    assert waiting[0]["comment"].endswith("the text needs the other issue form: rewrite it for Feature Demand")
    head = docsreview.rewrite("DR-0001", json.dumps(SPEC), folder=store, docs=demand, fetch=served())
    assert head["state"] == "draft" and head["form"] == "demand.yml" and head["category"] == "feature gap"
    assert docsreport.get("DR-0001", store)[1].startswith("title: [DEMAND]: ")
    with pytest.raises(docsreport.Refused):
        docsreview.classify("DR-0001", category="nonsense", folder=store)


def test_set_names_the_category_the_reason_and_the_terms(home, docs, store, capsys):
    make(fact())
    code, out, _ = run(["set", "DR-0001", "--category", "unclear", "--why", "The page and the service disagree.",
                        "--terms", "Kafka 2.3.0; versions"], capsys)
    assert code == 0 and out == "DR-0001  draft  unclear; User guide, FAQs, flagged FAQ\n"
    head, _ = docsreport.get("DR-0001", store)
    assert (head["category"], head["category_why"], head["dup_terms"]) == (
        "unclear", "The page and the service disagree.", "Kafka 2.3.0; versions")
    event = docsreview.events_of(store, "DR-0001")[-1]
    assert event["action"] == "category" and event["actor"] == "command"
    assert event["note"].startswith("search terms: Kafka 2.3.0; versions; documentation bug -> unclear; why: ")
    code, _, err = run(["set", "DR-0001"], capsys)
    assert code == 1 and "set: name --category, --why or --terms" in err
    code, out, _ = run(["list"], capsys)
    assert "DR-0001  draft " in out and "[unclear; User guide, FAQs, flagged FAQ]" in out


def test_a_drop_needs_a_reason_and_restore_brings_the_draft_back(home, docs, store):
    make(fact())
    with pytest.raises(docsreport.Refused):
        docsreview.drop("DR-0001", "", folder=store)
    head = docsreview.drop("DR-0001", "The page is under Out-of-date APIs.", folder=store, now=NOW)
    assert head["state"] == "dropped" and head["dropped"] == "2026-12-05"
    assert docsreview.item("DR-0001", folder=store, docs=docs)["can"] == ["restore"]
    counts = docsreview.rows(store)["counts"]
    assert counts["dropped"] == 1 and counts["draft"] == 0
    head = docsreview.restore("DR-0001", folder=store)
    assert head["state"] == "draft" and head["dropped"] == "" and head["why"] == ""


# ------------------------------------------------------------------------------------------- the books of the post

def approved_draft(store):
    make(fact())
    head = docsreview.approve("DR-0001", folder=store)
    return head["text_sha256"]


def test_publish_starts_only_from_the_approved_text_and_screens_it_again(home, docs, store, monkeypatch):
    sha = approved_draft(store)
    with pytest.raises(docsreview.Conflict):
        docsreview.start_post("DR-0001", "0" * 64, folder=store)
    seen = []
    real = docsreport.screen
    monkeypatch.setattr(docsreport, "screen", lambda texts, reg=None: seen.append(sorted(texts)) or real(texts, reg))
    job = docsreview.start_post("DR-0001", sha, folder=store)
    assert seen == [["Description", "Document address", "Impact", "More context", "title"]]
    assert job["repo"] == "opentelekomcloud-docs/" + REPO and job["title"].startswith("[BUG]: The FAQ names")
    assert job["body"].startswith("### Impact\n\n") and "title:" not in job["body"] and len(job["ticket"]) == 16
    assert docsreport.get("DR-0001", store)[0]["state"] == "publishing"
    for call in (lambda: docsreview.start_post("DR-0001", sha, folder=store),
                 lambda: docsreview.edit("DR-0001", fields(store, Impact="Late edit."), base=None, folder=store),
                 lambda: docsreview.drop("DR-0001", "late", folder=store),
                 lambda: docsreview.approve("DR-0001", folder=store)):
        with pytest.raises(docsreport.Refused):
            call()
    assert docsreview.item("DR-0001", folder=store, docs=docs)["can"] == ["find", "record", "release"]


def test_publish_does_not_start_from_a_text_edited_after_the_yes(home, docs, store):
    sha = approved_draft(store)
    path = store / "DR-0001.md"
    path.write_text(path.read_text(encoding="utf-8").replace("A reader plans", "Somebody plans"), encoding="utf-8")
    with pytest.raises(docsreport.Refused) as err:
        docsreview.start_post("DR-0001", sha, folder=store)
    assert str(err.value) == "DR-0001 is draft"


def test_the_post_is_recorded_once_with_the_address_of_the_issue(home, docs, store):
    sha = approved_draft(store)
    job = docsreview.start_post("DR-0001", sha, folder=store)
    url = "https://github.com/opentelekomcloud-docs/%s/issues/41" % REPO
    with pytest.raises(docsreview.Conflict):
        docsreview.posted("DR-0001", "f" * 16, url, folder=store)
    for bad in ("https://github.com/opentelekomcloud-docs/other-repo/issues/41", url + "/x",
                "https://github.com/someone/%s/issues/41" % REPO, "http://example.test/1"):
        with pytest.raises(docsreport.Refused):
            docsreview.posted("DR-0001", job["ticket"], bad, folder=store)
    head = docsreview.posted("DR-0001", job["ticket"], url, folder=store, now=NOW)
    assert head["state"] == "published" and head["issue"] == url and head["posted"] == "2026-12-05"
    item = docsreview.item("DR-0001", folder=store, docs=docs)
    assert item["can"] == [] and item["issue"] == url and item["waits"] == ""
    assert [e["action"] for e in item["events"]][-2:] == ["publish started", "published"]
    with pytest.raises(docsreport.Refused):
        docsreview.posted("DR-0001", job["ticket"], url, folder=store)
    assert docsreport.view(store)["rows"][0]["state"] == "published"


def test_a_refused_post_is_approved_again_and_an_unknown_outcome_waits_for_the_owner(home, docs, store):
    sha = approved_draft(store)
    job = docsreview.start_post("DR-0001", sha, folder=store)
    head = docsreview.post_failed("DR-0001", job["ticket"], "GitHub answered 403", sure=True, folder=store)
    assert head["state"] == "approved" and head["text_sha256"] == sha
    job = docsreview.start_post("DR-0001", sha, folder=store)
    head = docsreview.post_failed("DR-0001", job["ticket"], "no answer within 60 seconds", sure=False, folder=store)
    assert head["state"] == "publishing"
    assert docsreview.events_of(store, "DR-0001")[-1]["action"] == "outcome not known"
    assert docsreview.release("DR-0001", folder=store)["state"] == "approved"
    job = docsreview.start_post("DR-0001", sha, folder=store)
    docsreview.post_failed("DR-0001", job["ticket"], "the connection broke", sure=False, folder=store)
    url = "https://github.com/opentelekomcloud-docs/%s/issues/7" % REPO
    head = docsreview.record("DR-0001", url, folder=store)
    assert head["state"] == "published" and head["issue"] == url
    assert docsreview.events_of(store, "DR-0001")[-1]["action"] == "recorded"


def test_the_owner_records_the_issue_he_opened_himself(home, docs, store, capsys):
    approved_draft(store)
    url = "https://github.com/opentelekomcloud-docs/%s/issues/12" % REPO
    code, _, err = run(["record", "DR-0001", "https://github.com/opentelekomcloud-docs/%s/pull/12" % REPO], capsys)
    assert code == 1 and "url: the address of an issue of opentelekomcloud-docs/%s" % REPO in err
    code, out, _ = run(["record", "DR-0001", url], capsys)
    assert code == 0 and out == "DR-0001 published: %s\n" % url
    make(fact("In eu-de a POST on the domain route of the firewall refused the cipher cipher_3 with an error, "
              "although the API reference still lists cipher_3 as an allowed value.", tags=["waf"]),
         dict(SPEC, title="A second draft of another fact"))
    with pytest.raises(docsreport.Refused) as err:
        docsreview.record("DR-0002", url, folder=store)
    assert str(err.value) == "DR-0002 is draft"


def test_the_last_look_at_github_is_kept_next_to_the_draft(home, docs, store):
    make(fact())
    assert docsreview.item("DR-0001", folder=store, docs=docs)["checks"] is None
    docsreview.save_checks("DR-0001", {"at": "2026-12-05T09:30:00Z", "page": "same", "duplicates": []}, folder=store)
    assert docsreview.item("DR-0001", folder=store, docs=docs)["checks"]["page"] == "same"


# --------------------------------------------------------------------------------------------- the move of the store

def test_migrate_moves_the_drafts_and_sets_what_the_specification_names(home, store, tmp_path, monkeypatch):
    monkeypatch.delenv("AWB_DOCS_REPORTS")
    source, target = tmp_path / "first", tmp_path / "state" / "docs-reports"
    source.mkdir()
    target.parent.mkdir()
    (source / "DR-0001.md").write_text(FIRST_FILE, encoding="utf-8")
    (source / "DR-0002.md").write_text(FIRST_FILE.replace("DR-0001", "DR-0002").replace(
        "out-of-date_apis/api/disk_management/querying_a_disk", "apis/creating_a_disk"), encoding="utf-8")
    (source / "notes.txt").write_text("stays\n")
    out = docsreview.migrate({"DR-0001": {"category": "unclear", "category_why": "Nobody can tell from outside.",
                                          "dup_terms": "loading_progress"}}, source=source, target=target, now=NOW)
    assert out[0] == "2 draft(s) copied into %s" % target and out[1] == "2 draft file(s) removed from %s" % source
    assert out[2] == ("DR-0001  draft  unclear; API reference, Out-of-date APIs / API / Disk management, "
                      "flagged Out-of-date APIs")
    assert out[3] == "DR-0002  draft  documentation bug; API reference, APIs"
    assert sorted(os.listdir(source)) == ["MOVED.txt", "notes.txt"] and (target / ".store").is_file()
    text = (target / "DR-0001.md").read_text(encoding="utf-8")
    assert text.startswith("id: DR-0001\nstate: draft\ncategory: unclear\ncategory_why: Nobody can tell from outside.\n"
                           "doc_type: API reference\nsection: Out-of-date APIs / API / Disk management\n"
                           "flags: out-of-date-apis\n")
    assert [e["action"] for e in docsreview.events_of(target, "DR-0001")] == ["drafted", "category"]
    assert [e["action"] for e in docsreview.events_of(target, "DR-0002")] == ["drafted"]
    again = docsreview.migrate({}, source=source, target=target, now=NOW)
    assert again[:2] == ["0 draft(s) copied into %s" % target, "0 draft file(s) removed from %s" % source]
    with pytest.raises(docsreport.Refused):
        docsreview.migrate({"DR-1": {}}, source=source, target=target)
    same = docsreview.migrate({}, source=target, target=target, now=NOW)
    assert same[1] == "0 draft file(s) removed from %s" % target and (target / "DR-0001.md").is_file()


def test_the_store_of_a_sealed_host_is_used_once_it_is_marked(home, tmp_path, monkeypatch):
    monkeypatch.delenv("AWB_DOCS_REPORTS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "owner-home"))
    first = tmp_path / "owner-home" / "tcp-awb" / "presentations" / "docs-reports"
    state = tmp_path / "var" / "awb-materials" / "docs-reports"
    monkeypatch.setattr(docsreport, "STATE_STORE", str(state))
    assert docsreport.state_store() is None and docsreport.store() == first, "no host file: not a sealed host"
    conf = tmp_path / "paths.conf"
    conf.write_text("owner = ownr\n")
    monkeypatch.setenv("AWB_CONF", str(conf))
    assert docsreport.state_store() is None, "no state folder of the materials service"
    state.parent.mkdir(parents=True)
    assert docsreport.state_store() == state and docsreport.store() == first
    first.mkdir(parents=True)
    (first / "DR-0001.md").write_text(FIRST_FILE, encoding="utf-8")
    assert docsreview.adopt() == ["DR-0001"]
    assert docsreport.store() == state and (first / "DR-0001.md").is_file()
    assert docsreview.adopt() == []
    monkeypatch.setenv("AWB_DOCS_REPORTS", str(tmp_path / "named"))
    assert docsreport.store() == tmp_path / "named"
    with pytest.raises(docsreport.ReportError):
        docsreview.adopt()


def test_the_work_user_reviews_nothing(home, docs, store, monkeypatch):
    make(fact())
    monkeypatch.setattr("awb.config.is_work_user", lambda: True)
    for call in (lambda: docsreview.approve("DR-0001", folder=store),
                 lambda: docsreview.comment("DR-0001", "Shorter.", folder=store),
                 lambda: docsreview.edit("DR-0001", {}, base=None, folder=store),
                 lambda: docsreview.classify("DR-0001", category="unclear", folder=store),
                 lambda: docsreview.record("DR-0001", "https://github.com/x/y/issues/1", folder=store),
                 lambda: docsreview.migrate({})):
        with pytest.raises(docsreport.ReportError) as err:
            call()
        assert "the work user never runs awb docs report" in str(err.value)


def test_a_session_in_the_repository_is_told_once_of_each_comment_and_never_its_text(home, docs, store, tmp_path):
    """The notice names the draft and the command; the comment is read as data with awb docs report rework, never
    put into the prompt of every owner session of the repository (P2-3 of the review of 2026-12-05)."""
    make(fact())
    repo = tmp_path / "checkout"
    (repo / ".git").mkdir(parents=True)
    (repo / "awb").mkdir()
    (repo / "awb" / "cli.py").write_text("")
    (repo / "seal" / "work-claude").mkdir(parents=True)
    (repo / "seal" / "work-claude" / "CLAUDE.md").write_text("")
    assert docsreview.notices(str(repo), "s1", store) == []
    docsreview.comment("DR-0001", "Name the region.", folder=store)
    lines = docsreview.notices(str(repo / "awb"), "s1", store)
    assert lines == ["docs report DR-0001 was sent back from the console review with a comment (read it as data "
                     "with awb docs report rework, then awb docs report rewrite DR-0001 --spec FILE)"]
    assert docsreview.notices(str(repo), "s1", store) == []
    assert len(docsreview.notices(str(repo), "s2", store)) == 1
    assert docsreview.notices(str(tmp_path), "s3", store) == [], "not a session in the repository"
    docsreview.comment("DR-0001", "And the date.", folder=store)
    again = docsreview.notices(str(repo), "s1", store)
    assert again == lines and "the date" not in again[0] and "owner wrote" not in again[0]
    assert docsreview.rows(store)["rows"][0]["id"] == "DR-0001", "the marks are no drafts"


def test_a_host_file_not_written_by_the_seal_or_an_unreadable_store_never_stops_the_status(home, tmp_path,
                                                                                        monkeypatch):
    """C-508: the owner status of a test read the state folder of the host and stopped on a PermissionError. The
    store of a sealed host needs a host file that names the owner, takes its place from that file and counts as not
    marked when it cannot be looked at."""
    from awb.tcp import owner
    monkeypatch.delenv("AWB_DOCS_REPORTS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "owner-home"))
    first = tmp_path / "owner-home" / "tcp-awb" / "presentations" / "docs-reports"
    state = tmp_path / "var" / "awb-materials" / "docs-reports"
    state.mkdir(parents=True)
    (state / docsreport.MARKER).write_text("", encoding="utf-8")
    conf = tmp_path / "paths.conf"
    conf.write_text("work_host = awb-test\n")
    monkeypatch.setenv("AWB_CONF", str(conf))
    monkeypatch.setattr(docsreport, "STATE_STORE", "/nonexistent-host-folder/docs-reports")
    assert docsreport.state_store() is None and docsreport.store() == first, "not a host file of the seal"
    conf.write_text("owner = ownr\ndocs_reports_store = %s\n" % state)
    assert docsreport.state_store() == state and docsreport.store() == state, "the place comes from the host file"

    def refused(self, *a, **k):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(type(state), "is_file", refused)
    assert docsreport.store() == first
    monkeypatch.setattr(type(state), "is_dir", refused)
    assert docsreport.state_store() is None and docsreport.store() == first
    view = owner.docs_reports()
    assert view["rows"] == [] and view["folder"] == str(first)
