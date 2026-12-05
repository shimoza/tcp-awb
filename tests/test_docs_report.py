"""`awb docs report` (Q-0033): proven errors of the TCP documentation as drafts of bug report issues.

A candidate comes only from a live fact of the knowledge base that records the error itself; a draft needs the
quote on the page of the docs mirror and on GitHub, fills the form of the repository and passes the screen; the owner
says yes per draft and nothing is ever posted. The knowledge base, the mirror, the register and the store are
temporary; every name is an invented fixture name.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from awb import cli, config, kb, status_shape
from awb.tcp import docsreport, owner
from awb.tcp.web import contract, owner_actions
from tests import fixtures

ROOT = Path(__file__).resolve().parent.parent
TODAY = date.today()
DAY = TODAY.isoformat()
REPO = "distributed-message-service"
PAGE = REPO + "/umn/source/faqs/which_versions_are_supported.rst"
QUOTE = "Kafka instances support versions 2.3.0, 2.7 and 3.x."
COMMIT = "0123456789abcdef0123456789abcdef01234567"
STATEMENT = ("On the check day in eu-de, GET /v2/kafka/products on the DMS endpoint listed Kafka versions 2.7 and 3.x "
             "for new instances, although the user guide still names version 2.3.0 as a cluster version.")
FORM = """name: %s
description: Report a bug that needs to be fixed
title: "[BUG]: "
labels: ["bug"]

body:
  - type: markdown
    attributes:
      value: |
        Thanks for taking the time to fill out this bug report!

  - type: textarea
    id: users_impact
    attributes:
      label: Impact
      description: Describe how this issue impacts users
    validations:
      required: true

  - type: textarea
    id: url
    attributes:
      label: Document address
      placeholder: "https://..."
    validations:
      required: true

  - type: textarea
    id: description
    attributes:
      label: Description
    validations:
      required: true

  - type: textarea
    id: additional_context
    attributes:
      label: More context
    validations:
      required: false
""" % docsreport.FORM_NAME
RST = """:original_name: kafka-faq-0001.html

.. _kafka-faq-0001:

Which versions are supported?
=============================

Kafka instances support versions
2.3.0, 2.7 and 3.x.
"""
SPEC = {
    "page": PAGE, "quote": QUOTE,
    "title": "The FAQ names Kafka 2.3.0, which cannot be ordered",
    "impact": "A reader plans a Kafka 2.3.0 instance and finds at creation that the version is not offered.",
    "detail": "The FAQ page lists version 2.3.0 as supported. The product catalog of the API does not offer it.",
    "preconditions": "Any project in eu-de.",
    "reproduce": "Call GET /v2/kafka/products on the DMS endpoint and read the versions of the answer.",
    "result": "The answer lists the versions 2.7 and 3.x only.",
    "expected": "The page names the versions that can be ordered.",
}


@pytest.fixture
def docs(tmp_path, monkeypatch) -> Path:
    """A docs mirror with one repository: the form, the conf.py of the user guide and one page."""
    root = tmp_path / "mirrors"
    folder = root / "docs"
    (folder / REPO / ".github" / "ISSUE_TEMPLATE").mkdir(parents=True)
    (folder / REPO / ".github" / "ISSUE_TEMPLATE" / "bug-report.yml").write_text(FORM, encoding="utf-8")
    (folder / REPO / ".github" / "ISSUE_TEMPLATE" / "config.yml").write_text("blank_issues_enabled: false\n")
    page = folder / PAGE
    page.parent.mkdir(parents=True)
    page.write_text(RST, encoding="utf-8")
    (folder / REPO / "umn" / "source" / "conf.py").write_text(
        "otcdocs_doc_type = 'umn'\notcdocs_doc_link = '/%s/umn/'\n" % REPO, encoding="utf-8")
    manifest(folder, TODAY)
    monkeypatch.setenv("AWB_MIRRORS", str(root))
    return folder


def manifest(folder: Path, day: date) -> None:
    (folder / "MANIFEST.json").write_text(json.dumps({"repos": {REPO: {
        "commit": COMMIT, "at": day.isoformat() + "T17:00:05Z", "state": "unchanged"}}}), encoding="utf-8")


@pytest.fixture
def store(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "docs-reports"
    monkeypatch.setenv("AWB_DOCS_REPORTS", str(folder))
    return folder


def fact(statement: str = STATEMENT, **kw) -> kb.Entry:
    args = dict(scope="tcp", tags=["dms"], grade="live", cls="api", source="live call on a test tenant, eu-de")
    args.update(kw)
    return kb.add(statement, **args)


def served(text: str = RST):
    calls = []

    def fetch(url: str) -> str:
        calls.append(url)
        return text
    fetch.calls = calls
    return fetch


def flat_has(text: str, part: str) -> bool:
    return part in docsreport.flat(text)


def make(e: kb.Entry, spec: dict | None = None, **kw) -> dict:
    kw.setdefault("fetch", served())
    return docsreport.draft(e.id, json.dumps(SPEC if spec is None else spec), **kw)


def run(argv, capsys):
    code = cli.main(["docs", "report"] + argv)
    out, err = capsys.readouterr()
    return code, out, err


# ------------------------------------------------------------------------------------------------------ candidates

def test_a_candidate_is_a_live_fact_in_date_that_records_the_documentation_error(home):
    good = fact()
    fact("GET /v2/kafka/products lists the versions 2.7 and 3.x in eu-de.", tags=["dms", "api"])
    fact("The API reference of DMS lists Kafka 3 only, although the user guide still names an older line as a "
         "cluster version.", grade="docs", source="docs mirror, user guide")
    fact("The create call accepts the field secure_boot_enabled in eu-de; the field is undocumented and works.",
         tags=["ecs"])
    old = fact("In eu-nl the catalog call lists three zones, although the documentation states two zones for that "
               "region.", cls="availability", checked=(TODAY - timedelta(days=40)).isoformat(), tags=["dms", "api"])
    fact("A plan run reports the private address as nics, although the documentation names another attribute for "
         "the address.", source="plan and apply on a test tenant", tags=["ecs"])
    found, left = docsreport.candidates()
    assert [e.id for e in found] == [good.id]
    assert left == {"not proven live": 1, "check date passed": 1, "no live evidence in the source": 1}
    assert docsreport.why_not(old) == "check date passed"


def test_the_kind_of_evidence_is_read_from_the_source():
    assert docsreport.evidence("live call on a test tenant, lab run of the same day") == "lab run"
    assert docsreport.evidence("price API of the same day") == "price API"
    assert docsreport.evidence("GET /v2/kafka/products on the dms endpoint") == "live call"
    assert docsreport.evidence("docs mirror, user guide") == ""


def test_find_prints_the_candidates_and_what_it_left_out(home, docs, store, capsys):
    e = fact()
    fact("The user guide names Kafka 2.3.0 for clusters, although the documentation of the API lists 3.x only.",
         grade="docs", source="docs mirror, user guide")
    code, out, err = run(["find"], capsys)
    assert code == 0 and e.id in out and "1 candidate(s), 0 more with a draft" in out
    assert "not proven live 1" in out
    make(e)
    code, out, err = run(["find"], capsys)
    assert code == 1 and e.id not in out and "1 more with a draft" in out
    code, out, err = run(["find", "--all"], capsys)
    assert code == 0 and "[DR-0001]" in out


# ----------------------------------------------------------------------------------------------------------- draft

def test_a_draft_fills_the_form_of_the_repository_in_its_order(home, docs, store):
    e = fact()
    fetch = served()
    head = make(e, fetch=fetch)
    assert head["id"] == "DR-0001" and head["state"] == "draft" and head["kb"] == e.id
    assert head["repo"] == "opentelekomcloud-docs/" + REPO and head["form"] == "bug-report.yml"
    assert head["evidence"] == "live call" and head["checked"] == DAY and head["mirror_commit"] == COMMIT
    assert head["page_read"] == "mirror of %s and GitHub on %s" % (DAY, DAY)
    assert fetch.calls == ["https://raw.githubusercontent.com/opentelekomcloud-docs/%s/HEAD/"
                           "umn/source/faqs/which_versions_are_supported.rst" % REPO]
    text = (store / "DR-0001.md").read_text(encoding="utf-8")
    header, issue = docsreport.parse(text)
    assert header == head
    assert issue.startswith("title: [BUG]: The FAQ names Kafka 2.3.0, which cannot be ordered\n")
    labels = [ln[4:] for ln in issue.splitlines() if ln.startswith("### ")]
    assert labels == ["Impact", "Document address", "Description", "More context"]
    parts = docsreport.fields_of(issue)
    assert parts["Document address"] == ("https://docs.otc.t-systems.com/%s/umn/faqs/which_versions_are_supported.html"
                                     % REPO)
    assert parts["Impact"] == SPEC["impact"]
    for label in ("Bug detail description:", "Preconditions:", "How to reproduce:", "Result of the issue:",
                  "Expected result:"):
        assert label in parts["Description"]
    assert "\n\n```\n%s\n```\n\n" % QUOTE in parts["More context"]
    assert "https://github.com/opentelekomcloud-docs/%s/blob/%s/umn/source/faqs/" % (REPO, COMMIT) \
        in parts["More context"]
    assert "The behaviour was checked on %s in a live test." % DAY in parts["More context"]
    assert e.id not in issue and "KB-" not in issue


def test_the_quote_must_stand_on_the_page_of_the_mirror(home, docs, store):
    e = fact()
    with pytest.raises(docsreport.Refused) as err:
        make(e, dict(SPEC, quote="Kafka instances support version 1.1.0 only."))
    assert "quote: the page of the docs mirror does not carry it as written" in str(err.value)
    assert "1.1.0" not in str(err.value)
    assert not list(store.glob("DR-*.md")) if store.exists() else True


def test_the_quote_is_a_code_block_the_style_check_leaves_alone(home, docs, store, tmp_path):
    """A quote is the page as written: a comma before "and" in it is no tell of the draft (drafts of 2026-12-04)."""
    from awb import writing

    quote = "Kafka instances support versions 2.3.0, 2.7, and 3.x."
    page = RST.replace("versions\n2.3.0, 2.7 and", "versions\n2.3.0, 2.7, and")
    assert flat_has(page, quote)
    (docs / PAGE).write_text(page, encoding="utf-8")
    e = fact()
    make(e, dict(SPEC, quote=quote), fetch=served(page))
    _, issue = docsreport.get("DR-0001", store)
    assert "```\n%s\n```" % quote in issue and "> " + quote not in issue
    text = tmp_path / "issue.md"
    text.write_text(issue, encoding="utf-8")
    assert writing.main(["check", str(text), "--mode", "doc"]) == 0
    text.write_text(issue.replace("```\n", ""), encoding="utf-8")
    assert writing.main(["check", str(text), "--mode", "doc"]) == 1
    with pytest.raises(docsreport.Refused) as err:
        make(e, dict(SPEC, quote="``` " + QUOTE))
    assert str(err.value).startswith("quote: it carries a code fence")


def test_a_page_fixed_on_github_since_the_mirror_is_refused(home, docs, store):
    e = fact()
    fixed = served(RST.replace("2.3.0, 2.7", "2.7"))
    with pytest.raises(docsreport.Refused) as err:
        make(e, fetch=fixed)
    assert "the quote is gone" in str(err.value) and len(fixed.calls) == 1
    assert docsreport.load(store) == []


def test_a_page_that_cannot_be_read_on_github_stops_the_draft_unless_offline(home, docs, store):
    e = fact()

    def down(url):
        raise docsreport.ReportError("the page could not be read from GitHub")
    with pytest.raises(docsreport.ReportError):
        make(e, fetch=down)
    assert docsreport.load(store) == []
    head = make(e, fetch=down, offline=True)
    assert head["page_read"] == "mirror of %s, not read on GitHub" % DAY


def test_an_old_mirror_is_refused(home, docs, store):
    e = fact()
    manifest(docs, TODAY - timedelta(days=docsreport.MIRROR_MAX_DAYS + 1))
    with pytest.raises(docsreport.Refused) as err:
        make(e)
    assert "run awb mirror docs first" in str(err.value)
    manifest(docs, TODAY - timedelta(days=docsreport.MIRROR_MAX_DAYS))
    assert make(e)["id"] == "DR-0001"


@pytest.mark.parametrize("page", [
    "../" + PAGE, REPO + "/umn/source/../../../secret.rst", "/etc/passwd", REPO + "/umn/source/conf.py",
    REPO + "/umn/source/faqs/missing.rst", "unknown-repository/umn/source/index.rst", REPO + "/README.rst"])
def test_only_a_page_of_the_mirror_is_taken(home, docs, store, page):
    e = fact()
    with pytest.raises(docsreport.Refused) as err:
        make(e, dict(SPEC, page=page))
    assert str(err.value).startswith("page: ")


def test_a_fact_that_is_no_candidate_gets_no_draft(home, docs, store):
    plain = fact("GET /v2/kafka/products lists the versions 2.7 and 3.x in eu-de.")
    said = fact(STATEMENT.replace("eu-de", "eu-nl").replace("2.3.0", "2.4.0 of the old line"), grade="docs",
                source="docs mirror, user guide")
    for e, why in ((plain, "no documentation error in the statement"), (said, "not proven live")):
        with pytest.raises(docsreport.Refused) as err:
            make(e)
        assert str(err.value) == "%s is no candidate: %s" % (e.id, why)
    with pytest.raises(docsreport.ReportError):
        docsreport.draft("KB-ZZZZ", json.dumps(SPEC), fetch=served())
    assert docsreport.load(store) == []


def test_a_repository_without_the_bug_report_form_is_refused(home, docs, store):
    e = fact()
    form = docs / REPO / ".github" / "ISSUE_TEMPLATE" / "bug-report.yml"
    form.write_text(FORM.replace("name: " + docsreport.FORM_NAME, "name: Question"), encoding="utf-8")
    with pytest.raises(docsreport.Refused) as err:
        make(e)
    assert "the repository carries no %s issue form" % docsreport.FORM_NAME in str(err.value)
    form.write_text(FORM + "\n  - type: input\n    id: tenant\n    attributes:\n      label: Tenant\n"
                    "    validations:\n      required: true\n", encoding="utf-8")
    with pytest.raises(docsreport.Refused) as err:
        make(e)
    assert "it requires 1 field(s) this command does not fill" in str(err.value)
    form.unlink()
    with pytest.raises(docsreport.Refused):
        make(e)


def test_the_form_is_read_as_the_repository_carries_it(home, docs):
    form = docsreport.form_of(REPO, docs)
    assert form["file"] == "bug-report.yml" and form["title"] == "[BUG]: "
    assert [(f["id"], f["label"], f["required"]) for f in form["fields"]] == [
        ("users_impact", "Impact", True), ("url", "Document address", True), ("description", "Description", True),
        ("additional_context", "More context", False)]


@pytest.mark.parametrize("missing", ["title", "impact", "detail", "reproduce", "result", "expected", "quote"])
def test_every_required_text_of_the_specification_is_needed(home, docs, store, missing):
    e = fact()
    with pytest.raises(docsreport.Refused) as err:
        make(e, {k: v for k, v in SPEC.items() if k != missing})
    assert str(err.value).startswith(missing + ": ")


def test_the_specification_takes_known_keys_only(home, docs, store):
    e = fact()
    for raw in (json.dumps(dict(SPEC, labels="bug")), "not json", json.dumps([SPEC])):
        with pytest.raises(docsreport.Refused):
            docsreport.draft(e.id, raw, fetch=served())


LEAKS = {
    "name": "Seen while working for %s." % fixtures.CUSTOMER_FORMS[1],
    "code": "Found in the project tcp-q7m4 during a test.",
    "code ": "The fact KB-Q7M4 records it.",
    "code  ": "Seen for %s." % fixtures.CUSTOMER_CODE,
    "tenant": "Checked on the tenant test-10999.",
    "tenant ": "Checked on tcp-10998 in eu-de.",
    "id": "The project %s answered." % ("0123456789abcdef" * 2),
    "id ": "The instance %s was used." % "-".join(("1f0e8a7c", "2b3d", "4c5e", "8f90", "a1b2c3d4e5f6")),
    "address": "The call came from 203.0.113.7.",
    "path": "The log lies in evidence/recheck/summary.md.",
    "path ": "See /srv/mirror/notes for the run.",
    "run": "The lab run run-20260101-101010-ab12 shows it.",
    "em-dash": "The page is wrong — the catalog is right.",
}


@pytest.mark.parametrize("kind", sorted(LEAKS))
def test_the_screen_refuses_what_must_not_leave_and_never_shows_the_value(home, docs, store, kind):
    e = fact()
    leak = LEAKS[kind]
    with pytest.raises(docsreport.Refused) as err:
        make(e, dict(SPEC, preconditions=leak))
    assert "description: %s" % kind.strip() in err.value.reasons
    said = str(err.value)
    for word in leak.rstrip(".").split():
        if any(ch.isdigit() for ch in word) or word in fixtures.CUSTOMER_FORMS:
            assert word.rstrip(".") not in said
    assert docsreport.load(store) == []


def test_the_screen_names_the_field(home, docs, store):
    e = fact()
    with pytest.raises(docsreport.Refused) as err:
        make(e, dict(SPEC, title="Kafka page wrong, seen on test-10999", impact="Readers of tcp-q7m4 are misled."))
    assert set(err.value.reasons) >= {"title: tenant", "users_impact: code"}


def test_the_screen_fails_closed_without_a_register(home, docs, store):
    e = fact()
    home.register.unlink()
    with pytest.raises(docsreport.ReportError) as err:
        make(e)
    assert not isinstance(err.value, docsreport.Refused)
    assert docsreport.load(store) == []


def test_an_empty_page_is_a_candidate_page_only_while_it_is_empty(home, docs, store):
    e = fact("On the check day the DMS endpoint in eu-de answered GET /v2/kafka/products with the versions 2.7 and "
             "3.x, while the user guide page on supported versions is empty and names none.")
    empty = ":original_name: kafka-faq-0001.html\n\n.. _kafka-faq-0001:\n\nWhich versions are supported?\n" \
            "=============================\n\n"
    spec = dict({k: v for k, v in SPEC.items() if k != "quote"}, empty=True)
    with pytest.raises(docsreport.Refused) as err:
        make(e, spec)
    assert "page: it carries text below its title" in str(err.value)
    (docs / PAGE).write_text(empty, encoding="utf-8")
    with pytest.raises(docsreport.Refused) as err:
        make(e, spec, fetch=served(RST))
    assert "the page is no longer empty" in str(err.value)
    head = make(e, spec, fetch=served(empty))
    _, issue = docsreport.get(head["id"], store)
    assert "The page carries no text below its title." in issue
    with pytest.raises(docsreport.Refused):
        make(e, dict(spec, quote=QUOTE))


def test_one_fact_and_page_get_one_open_draft(home, docs, store):
    e = fact()
    make(e)
    with pytest.raises(docsreport.Refused) as err:
        make(e)
    assert str(err.value) == "DR-0001 already reports this fact for this page"
    docsreport.drop("DR-0001", "the page was fixed", folder=store)
    assert make(e)["id"] == "DR-0002"


# ---------------------------------------------------------------------------------------------- the owner's yes

def test_approve_records_the_yes_and_an_edit_after_it_needs_a_new_yes(home, docs, store):
    e = fact()
    make(e)
    head = docsreport.approve("DR-0001", folder=store)
    assert head["state"] == "approved" and head["approved"] == DAY and len(head["text_sha256"]) == 64
    saved, issue = docsreport.get("DR-0001", store)
    assert docsreport.state_of(saved, issue) == "approved"
    path = store / "DR-0001.md"
    path.write_text(path.read_text(encoding="utf-8").replace("lists the versions", "offers the versions"),
                    encoding="utf-8")
    saved, issue = docsreport.get("DR-0001", store)
    assert saved["state"] == "approved" and docsreport.state_of(saved, issue) == "draft"
    assert docsreport.view(store)["rows"][0]["state"] == "draft"
    again = docsreport.approve("DR-0001", folder=store)
    assert again["text_sha256"] != head["text_sha256"]


def test_approve_screens_the_text_as_the_owner_left_it(home, docs, store):
    e = fact()
    make(e)
    path = store / "DR-0001.md"
    clean = path.read_text(encoding="utf-8")
    path.write_text(clean.replace("Any project in eu-de.", "Any project of test-10999."), encoding="utf-8")
    with pytest.raises(docsreport.Refused) as err:
        docsreport.approve("DR-0001", folder=store)
    assert "Description: tenant" in err.value.reasons and "10999" not in str(err.value)
    assert docsreport.get("DR-0001", store)[0]["state"] == "draft"
    path.write_text(clean.replace(SPEC["impact"], ""), encoding="utf-8")
    with pytest.raises(docsreport.Refused) as err:
        docsreport.approve("DR-0001", folder=store)
    assert "a field of the issue is empty" in str(err.value)


def test_a_dropped_draft_is_not_approved_and_not_listed(home, docs, store, capsys):
    e = fact()
    make(e)
    code, out, err = run(["drop", "DR-0001", "--why", "the page was fixed upstream"], capsys)
    assert code == 0 and out == "DR-0001 dropped\n"
    code, out, err = run(["approve", "DR-0001"], capsys)
    assert code == 1 and "refused: DR-0001 was dropped" in err
    code, out, err = run(["list"], capsys)
    assert "DR-0001" not in out and "0 draft(s)" in out
    code, out, err = run(["list", "--all"], capsys)
    assert "DR-0001  dropped" in out
    assert docsreport.view(store)["rows"] == []


# ---------------------------------------------------------------------------------------------------- the command

def test_the_command_says_where_the_draft_lies_and_posts_nothing(home, docs, store, capsys, monkeypatch, tmp_path):
    e = fact()
    fetch = served()
    monkeypatch.setattr(docsreport, "fetch_page", fetch)
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(SPEC), encoding="utf-8")
    code, out, err = run(["draft", e.id, "--spec", str(spec)], capsys)
    assert code == 0, err
    assert "DR-0001 drafted for opentelekomcloud-docs/%s from %s" % (REPO, e.id) in out
    assert "The draft lies here: %s" % (store / "DR-0001.md") in out
    assert "awb docs report approve DR-0001" in out and len(fetch.calls) == 1
    code, out, err = run(["list"], capsys)
    assert code == 0 and "DR-0001  draft " in out and "[BUG]: The FAQ names Kafka 2.3.0" in out
    assert "1 draft(s) in %s, 1 wait for the owner's yes" % store in out and "Nothing is posted from here." in out
    code, out, err = run(["show", "DR-0001"], capsys)
    assert code == 0 and out.startswith("file: %s\n" % (store / "DR-0001.md")) and "### Document address" in out
    assert "kb: %s" % e.id in out and "evidence: live call" in out
    code, out, err = run(["approve", "DR-0001"], capsys)
    assert code == 0 and "DR-0001 approved on %s: %s" % (DAY, store / "DR-0001.md") in out
    assert "Nothing was posted. Posting is a separate step of the owner:" in out
    assert "https://github.com/opentelekomcloud-docs/%s/issues/new?template=bug-report.yml" % REPO in out
    assert len(fetch.calls) == 1
    code, out, err = run(["list"], capsys)
    assert "DR-0001  approved" in out and "0 wait for the owner's yes" in out


def test_a_refusal_of_the_command_names_fields_and_exits_1(home, docs, store, capsys, monkeypatch):
    e = fact()
    monkeypatch.setattr(docsreport, "fetch_page", served())
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps(dict(SPEC, result="Seen on test-10999."))))
    code, out, err = run(["draft", e.id, "--spec", "-"], capsys)
    assert code == 1 and out == "" and err == "awb docs report: refused: description: tenant\n"
    code, out, err = run(["show", "DR-0009"], capsys)
    assert code == 2 and "no draft DR-0009" in err
    code, out, err = run([], capsys)
    assert code == 2
    assert cli.main(["docs"]) == 2
    capsys.readouterr()


def test_the_work_user_never_runs_it(home, docs, store, capsys, monkeypatch):
    e = fact()
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    for argv in (["find"], ["list"], ["approve", "DR-0001"], ["draft", e.id, "--spec", "-"]):
        code, out, err = run(argv, capsys)
        assert code == 2 and "the work user never runs awb docs report" in err
    with pytest.raises(docsreport.ReportError):
        docsreport.approve("DR-0001", folder=store)


def test_the_module_reads_github_and_has_no_way_to_write_there():
    """One plain GET of a public source file is the only request; no API host, no token, no method, no body."""
    source = (ROOT / "awb" / "tcp" / "docsreport.py").read_text(encoding="utf-8")
    assert source.count("urlopen(") == 1 and "urllib.request.Request(url, headers=" in source
    for word in ("api.github.com", "method=", "data=", "Authorization", "subprocess", "gh issue", "GH_TOKEN",
                 "GITHUB_TOKEN"):
        assert word not in source


def test_the_command_is_registered(capsys):
    assert cli.DELEGATED["docs"][0] == "tcp.docsreport"


# ---------------------------------------------------------------------------------------------------- the console

def test_the_owner_status_carries_the_drafts_and_its_shape_is_checked(home, docs, store):
    assert docsreport.view(store) == {"readable": True, "folder": str(store), "rows": []}
    e = fact()
    make(e)
    view = owner.docs_reports()
    assert view["readable"] and view["folder"] == str(store)
    assert view["rows"] == [{
        "id": "DR-0001", "state": "draft", "repo": "opentelekomcloud-docs/" + REPO, "kb": e.id, "checked": DAY,
        "title": "[BUG]: The FAQ names Kafka 2.3.0, which cannot be ordered", "drafted": DAY, "file": "DR-0001.md",
        "url": "https://docs.otc.t-systems.com/%s/umn/faqs/which_versions_are_supported.html" % REPO}]
    status_shape.validate_extras({"docs_reports": view})
    assert "docs_reports" in status_shape.OPTIONAL_FIELDS
    row = view["rows"][0]
    for bad in (dict(view, rows=[dict(row, id="DR-1")]), dict(view, rows=[dict(row, state="posted")]),
                dict(view, rows=[dict(row, repo="another-org/" + REPO)]), dict(view, rows=[dict(row, kb="KB-1")]),
                dict(view, rows=[dict(row, url="https://example.org/x.html")]),
                dict(view, rows=[dict(row, file="other.md")]), dict(view, rows=[dict(row, extra=1)]),
                dict(view, folder=""), {"readable": True, "rows": []}):
        with pytest.raises(status_shape.StatusError):
            status_shape.validate_extras({"docs_reports": bad})


def test_a_store_that_cannot_be_read_says_so(home, store):
    store.mkdir()
    (store / "DR-0001.md").write_text("not a draft\n", encoding="utf-8")
    assert docsreport.view(store) == {"readable": False, "folder": str(store), "rows": []}
    status_shape.validate_extras({"docs_reports": docsreport.view(store)})


def test_owner_state_answers_the_drafts_and_a_default_for_an_old_status(home, docs, store):
    base = {"written": "2026-11-30T10:00:00Z", "vault": {"state": "unlocked", "since": None},
            "keys": {"state": "unlocked", "since": None}, "deployed": {"release": None, "journal": None},
            "page": {"size": None, "time": None, "backup_time": None, "backups": 0}}
    _, old = owner_actions.answer("/api/owner/state", base, 0)
    assert old["docs_reports"] == {"readable": True, "folder": None, "rows": []}
    make(fact())
    view = docsreport.view(store)
    _, new = owner_actions.answer("/api/owner/state", dict(base, docs_reports=view), 0)
    assert new["docs_reports"] == view


def test_the_pages_and_the_contract_show_the_drafts():
    page = (ROOT / "awb/tcp/web/owner.html").read_text(encoding="utf-8")
    assert 'id="docsrep"' in page and "showDocsReports(s)" in page and "s.docs_reports" in page
    assert "Nothing is posted from here" in page
    portal = (ROOT / "awb/tcp/web/portal.html").read_text(encoding="utf-8")
    assert 'id="docs-reports"' in portal and "loadDocsReports()" in portal and ".docs_reports" in portal
    schemas = contract._schemas()
    assert "docs_reports" in schemas["OwnerState"]["properties"]
    assert set(schemas["OwnerDocsReports"]["properties"]["rows"]["items"]["properties"]) == \
        status_shape.DOCS_REPORT_KEYS
