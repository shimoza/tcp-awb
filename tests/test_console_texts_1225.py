"""The finished letters and reports on the console (the owner's word of 2026-12-25): the shared folder is for every
login, everything else for the owner alone; a name is blanked, a text with a secret is withheld with its kind; no path
comes from a request; the pages show and copy a text without taking markup from it. Every text is invented."""
from __future__ import annotations

import json
import os
import re

import pytest

from awb import check
from awb.tcp.web import contract, gateway, texts
from tests import fixtures as fx
from tests import portalpage
from tests.test_crosscheck_review_console import Service
from tests.test_owner_console_rail import HEALTH, ITEMS, PAGE, SECTIONS, STATE
from tests.test_owner_console_rail import run as run_owner
from tests.test_web_owner_api import DOMAIN, OWNER, owner_headers, site  # noqa: F401  (the gateway with its two hosts)

SECRET = "password: " + "Zk7" + "pQ2vR9" + "xW4!"


def put(path, text, age=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, (1_790_000_000 - age, 1_790_000_000 - age))
    return path


@pytest.fixture
def desk(home, tmp_path, monkeypatch):
    root = tmp_path / "console"
    monkeypatch.setenv(texts.FOLDER_ENV, str(root))
    put(root / "shared" / "december.md", "# Report for December\n\nTwo projects ended.\n")
    put(root / "shared" / "december.ru.md", "# Отчёт за декабрь\n\nДва проекта закончены.\n")
    put(root / "reports" / "night.md", "# Night report\n\nInternal.\n", 10)
    put(root / "letters" / "tcp-q7m4" / "mail-correction.md",
        "Subject: One correction\n\nHello,\n\nthe limit is 40.\n\nBest regards\nA.\n", 20)
    out = home.projects_root / "tcp-q7m4" / "deliverables"
    put(out / "answer-mail.md", "Subject: The answer\n\nHello,\n\nyes.\n", 30)
    put(out / "deep" / "concept.md", "# Concept\n\n| A | B |\n|---|---|\n| 1 | 2 |\n", 40)
    put(home.projects_root / "tcp-q7m4" / "STATE.md", "# Not a deliverable\n")
    return root


@pytest.fixture
def service(home, desk, tmp_path):
    s = Service(home, tmp_path)
    yield s
    s.close()


def get(service, path, level="owner", schema=None):
    status, headers, raw = service.call(path, level=level)
    data = json.loads(raw)
    if schema and status == 200:
        assert contract.validate(contract.build(), data, contract.ref(schema)) == []
        assert "no-store" in headers["Cache-Control"]
    return status, data


def test_the_owner_reads_every_text_with_its_languages_in_one_row(service):
    status, data = get(service, texts.OWNER_ROWS, schema="FinishedTexts")
    assert status == 200
    assert [(r["title"], r["kind"], r["project"], r["shared"]) for r in data["rows"]] == [
        ("Report for December", "report", None, True), ("Night report", "report", None, False),
        ("One correction", "letter", "tcp-q7m4", False), ("The answer", "letter", "tcp-q7m4", False),
        ("Concept", "report", "tcp-q7m4", False)]
    assert [v["lang"] for v in data["rows"][0]["versions"]] == ["original", "ru"]


def test_a_reader_gets_the_shared_reports_and_nothing_else(service):
    owner = {r["title"]: r["id"] for r in get(service, texts.OWNER_ROWS)[1]["rows"]}
    status, data = get(service, texts.READER_ROWS, level="reader", schema="FinishedTexts")
    assert status == 200 and [r["title"] for r in data["rows"]] == ["Report for December"]
    assert get(service, texts.READER_ITEM + "?id=" + owner["Report for December"], "reader", "FinishedText")[0] == 200
    for title in ("Night report", "One correction", "The answer", "Concept"):
        assert get(service, texts.READER_ITEM + "?id=" + owner[title], "reader") == (404, {"error": texts.GONE})
    for path in (texts.OWNER_ROWS, texts.OWNER_ITEM + "?id=" + owner["Night report"]):
        assert get(service, path, "reader") == (403, {"error": "Not allowed."})
    # the reader route shows the shared texts alone, whoever asks
    assert len(get(service, texts.READER_ROWS, "owner")[1]["rows"]) == 1


def test_a_letter_comes_with_its_subject_apart_and_the_name_on_its_own_line(service):
    row = next(r for r in get(service, texts.OWNER_ROWS)[1]["rows"] if r["title"] == "One correction")
    _, item = get(service, texts.OWNER_ITEM + "?id=" + row["id"], schema="FinishedText")
    assert item["subject"] == "One correction" and "Subject" not in item["html"]
    assert "<p>Best regards</p>\n<p>A.</p>" in item["html"] and item["found"] == [] and not item["withheld"]


def test_a_secret_withholds_the_text_and_a_name_is_blanked(service, desk):
    put(desk / "shared" / "leak.md", "# Leak\n\nThe %s is here.\n" % SECRET)
    put(desk / "shared" / "name.md", "# Name\n\nWe met %s today.\n" % fx.CUSTOMER_FORMS[0])
    put(desk / "shared" / "title.md", "# The plan of %s\n\nText.\n" % fx.CUSTOMER_FORMS[0])
    status, _, raw = service.call(texts.READER_ROWS, level="reader")
    rows = {r["title"]: r["id"] for r in json.loads(raw)["rows"]}
    assert fx.CUSTOMER_FORMS[0] not in raw.decode() and texts.WITHHELD_TITLE in rows
    _, leak = get(service, texts.READER_ITEM + "?id=" + rows["Leak"], "reader", "FinishedText")
    assert leak["withheld"] and leak["html"] == "" and leak["found"] == ["secret"]
    _, name = get(service, texts.READER_ITEM + "?id=" + rows["Name"], "reader", "FinishedText")
    assert not name["withheld"] and name["found"] and fx.CUSTOMER_FORMS[0] not in name["html"]


def test_nothing_is_shown_when_the_check_does_not_answer(service, monkeypatch):
    row = get(service, texts.READER_ROWS)[1]["rows"][0]

    def gone(*a, **k):
        raise check.CheckUnavailable("no socket")
    monkeypatch.setattr(texts.check, "screen", gone)
    texts.Texts._titles.clear()
    assert get(service, texts.READER_ROWS) == (503, {"error": texts.DOWN})
    assert get(service, texts.READER_ITEM + "?id=" + row["id"]) == (503, {"error": texts.DOWN})


def test_no_path_no_link_and_no_write(service, desk, tmp_path):
    outside = put(tmp_path / "elsewhere" / "private.md", "# Private\n")
    (desk / "shared" / "link.md").symlink_to(outside)
    (desk / "shared" / "folder").symlink_to(outside.parent)
    put(desk / "shared" / "note.prompt.md", "# Prompt\n")
    put(desk / "shared" / "big.md", "# Big\n" + "x" * texts.MAX_BYTES)
    assert [r["title"] for r in get(service, texts.READER_ROWS)[1]["rows"]] == ["Report for December"]
    for bad in ("../../etc/passwd", "", "0" * 15, "G" * 16):
        assert get(service, texts.OWNER_ITEM + "?id=" + bad)[0] == 400
    assert get(service, texts.OWNER_ITEM + "?id=" + "0" * 16)[0] == 404
    assert service.call(texts.OWNER_ROWS, "POST", {})[0] == 405


def test_the_gateway_keeps_the_letters_on_the_owner_host(site):  # noqa: F811
    reader = {"Cookie": "__Host-awb-session=" + site.reader_session()}
    token = site.owner_session()
    for path in texts.READER_PATHS:
        status, _, body = site.request(path + "?id=" + "0" * 16, headers=reader)
        assert status == 200 and json.loads(body)["backend"] == "materials"
        assert site.request(path)[0] in (302, 303, 401)
    for path in texts.OWNER_TEXT_PATHS:
        assert site.request(path, headers=reader)[0] == 404
        status, _, body = site.request(path + "?id=" + "0" * 16, host=OWNER, headers=owner_headers(site, token))
        assert status == 200 and json.loads(body)["backend"] == "materials"


def test_a_login_limited_to_some_projects_gets_no_report(site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(site.auth, "projects_of", lambda user: frozenset({"tcp-q7m4"}))
    reader = {"Cookie": "__Host-awb-session=" + site.reader_session()}
    for path in texts.READER_PATHS:
        assert site.request(path, headers=reader)[0] == 404
    assert set(texts.READER_PATHS) == set(gateway.REPORT_PATHS)


ROW = {"id": "0" * 16, "kind": "report", "project": "tcp-q7m4", "title": "A <b>report</b>", "shared": True,
       "changed": "2026-12-25T09:00:00Z", "versions": [{"id": "0" * 16, "lang": "original"},
                                                       {"id": "1" * 16, "lang": "ru"}]}


def test_the_reader_page_lists_the_reports_and_opens_the_first():
    item = dict(contract.TEXT_ANSWER)
    html = portalpage.run("await wait();return {page:$('#reports').innerHTML,calls,nav:availableSections().map(s=>s[0])}",
                          {"/api/reports": {"rows": [ROW]}, "/api/reports/item": item}, "#reports")
    assert "reports" in html["nav"] and "A &lt;b&gt;report" in html["page"] and "<b>report" not in html["page"]
    assert "Copy report" in html["page"] and "Русский" in html["page"]
    assert "/api/reports/item?id=" + "0" * 16 in [c[1] for c in html["calls"]]


@pytest.mark.parametrize("answers,said", [
    ({"/api/reports": {"rows": []}}, "No report yet."),
    ({"/api/reports": [404, {"error": "Not found."}]}, "Your login has no reports."),
    ({"/api/reports": {"rows": [ROW]}, "/api/reports/item": dict(contract.TEXT_ANSWER, withheld=True, html="")},
     "held back by the name and secret check")])
def test_the_reader_page_says_why_there_is_nothing_to_read(answers, said):
    html = portalpage.run("await wait();return $('#reports').innerHTML", answers, "#reports")
    assert said in portalpage.text(html)


def test_the_owner_page_counts_the_texts_and_never_takes_markup_from_one():
    out = run_owner("#texts", [], {"/api/owner/state": STATE, "/api/owner/items": ITEMS, "/api/health": HEALTH,
                                   "/api/owner/texts": {"rows": [ROW, dict(ROW, id="2" * 16, kind="letter")]}})
    assert out["first"] == ["texts"] and out["counts"]["texts"] == "2"
    page = PAGE.read_text(encoding="utf-8")
    kept = re.search(r"var KEPT=\{([^}]*)\}", page)[1]
    assert not {"A", "IMG", "SCRIPT", "STYLE", "IFRAME", "SVG", "FORM"} & {k.split(":")[0] for k in kept.split(",")}
    assert "innerHTML" not in page and "setAttribute" not in page[page.index("function copyNodes"):page.index(
        "function loadTexts")]


def test_the_rail_lists_the_twelve_sections_in_order_and_each_has_its_view():
    """Replaces test_the_rail_lists_the_eleven_sections_in_order_and_each_has_its_view (2026-12-25: his word, the
    letters and reports come to the console)."""
    html = PAGE.read_text(encoding="utf-8")
    rail = re.findall(r'<a class="item" href="#([a-z]+)" data-view="([a-z]+)"', html)
    assert [h for h, _ in rail] == SECTIONS and all(h == v for h, v in rail) and len(rail) == 12
    assert re.findall(r'<section class="view" id="v-([a-z]+)"', html) == SECTIONS
    assert re.findall(r'<section class="view" id="v-([a-z]+)"(?![^>]*hidden)', html) == ["home"]
