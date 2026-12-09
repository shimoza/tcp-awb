"""The front, src/ and _archive/ of a project folder (PROPOSAL of 2026-12-09, the owner's yes the same day):
awb/bucket_layout.py (place_of, issue_of, is_result), the put, list, clean and fetch of the exchange
(awb/tcp/keys_exchange.py, awb/tcp/xchg.py, awb/tcp/fetch.py) and the one-off move of tools/bucket_src_archive.py
(awb/srcmove.py).

The exchange runs on the stand-in key service of tests/test_bk1_put_keys.py over an in-memory lab bucket with a fixed
clock; the one-off move runs on the local OBS stand-in of tests/obs_fake.py. No call leaves the process. Codes and the
invented names of tests/fixtures.py only.
"""
from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

import pytest

from awb import bucket_layout as layout
from awb import srcmove
from awb.tcp import keys_exchange as kx
from awb.tcp import xchg
from tests.obs_fake import FakeOBS
from tests.test_bk1_put_keys import (DAY, NOW, clock, folder, index, lab, owner_terminal, put, puts,  # noqa: F401
                                     rows, src, svc, write)
from tests.test_xchg import cust_project, lab_project, quiet, run  # noqa: F401 (fixtures)

LETTER = "# Reply\n\nThe migration of the two clusters is done and the load balancer test passed.\n"
RUSSIAN = "# Ответ\n\nМиграция двух кластеров завершена, тест балансировщика нагрузки прошёл успешно.\n"
CODE = "tcp-q7m4"
BERLIN = ZoneInfo("Europe/Berlin")


# --------------------------------------------------------------------------- the rule (bucket_layout)


@pytest.mark.parametrize("name,lang,place", [
    ("reply-de.html", None, layout.FRONT), ("offer-de.pdf", None, layout.FRONT), ("sizing.xlsx", None, layout.FRONT),
    ("deck.pptx", None, layout.FRONT), ("network-picture.png", None, layout.FRONT), ("plan.docx", None, layout.FRONT),
    ("reply-de.md", None, layout.SOURCE), ("reply.html", "ru", layout.SOURCE), ("reply-ru.html", None, layout.SOURCE),
    ("reply-ru-2026-12-09-1040-2.pdf", None, layout.SOURCE), ("api-calls.json", None, layout.SOURCE),
    ("run.log", None, layout.SOURCE), ("hosts.csv", None, layout.SOURCE), ("setup.ps1", None, layout.SOURCE),
    ("main.tf", None, layout.SOURCE), ("cert.pem", None, layout.SOURCE), ("dump", None, layout.SOURCE),
    ("notes.txt", "de", layout.SOURCE), ("ru.html", None, layout.SOURCE), ("guru.html", None, layout.FRONT),
])
def test_the_place_of_a_file_comes_from_its_suffix_and_language_alone(name, lang, place):
    assert layout.place_of(name, lang) == place


def test_an_issue_is_the_name_without_its_stamp():
    assert layout.issue_of("reply-de-2026-12-09-1040") == ("reply-de", "2026-12-09-1040")
    assert layout.issue_of("reply-de-2026-12-09-1040-3") == ("reply-de", "2026-12-09-1040")
    assert layout.issue_of("reply-de") == ("reply-de", None)
    assert layout.issue_of("plan-2") == ("plan-2", None)


def test_a_result_is_also_a_file_of_src_and_never_one_of_archive_or_deeper():
    f = layout.folder_of("2026-12", CODE)
    assert layout.is_result(f, f + "src/reply-de.md") and layout.is_result(f, f + "reply-de.html")
    for key in (f + "src/", f + "src/x/a.md", f + "src/INDEX.md", f + "src/.keep", f + "_archive/reply-de.md",
                f + "_archive/src/a.md", f + "in/brief.pdf"):
        assert not layout.is_result(f, key), key


@pytest.mark.parametrize("key,ok", [
    ("2026-12/tcp-q7m4/src/reply-de.md", True), ("2026-12/tcp-q7m4/reply-de.html", True),
    ("2026-12/tcp-q7m4/src/x/reply-de.md", False), ("2026-12/tcp-q7m4/_archive/reply-de.md", False),
    ("2026-12/tcp-q7m4/src/INDEX.md", False), ("2026-12/tcp-q7m4/in/reply-de.md", False),
    ("2026-12/tcp-zzzz/src/reply-de.md", False),
])
def test_a_put_key_of_src_is_a_put_and_archive_or_in_never(key, ok):
    assert xchg.put_key_ok(key, CODE) is ok


# --------------------------------------------------------------------------- a new put


def test_a_markdown_put_goes_to_src_its_page_to_the_top_and_get_it_names_the_page(svc, lab, lab_project, capsys):
    c = lab_project.code
    out, _ = put([str(write(lab_project, "r.md", LETTER)), "--as", "reply.md"], capsys)
    md, page = src(c) + "reply.md", folder(c) + "reply.html"
    assert puts(lab, c) == [page, md]
    lines = out.splitlines()
    assert lines[-1] == xchg.get_it_line("awb-lab-eu-de", page) and "folder %s " % folder(c) in lines[-1]
    assert [r[2] for r in rows(lab, c)] == [md], "INDEX.md stays at the top and names the md"
    assert index(c) in lab.objects and folder(c) + "src/INDEX.md" not in lab.objects


def test_a_russian_reading_copy_goes_to_src_with_its_page(svc, lab, lab_project, capsys):
    c = lab_project.code
    put([str(write(lab_project, "r.md", RUSSIAN)), "--as", "reply.md", "--lang", "ru"], capsys)
    assert puts(lab, c) == [src(c) + "reply-ru.html", src(c) + "reply-ru.md"]
    put([str(write(lab_project, "letter.html", "<p>ru</p>\n")), "--as", "letter.html", "--lang", "ru"], capsys)
    assert src(c) + "letter-ru.html" in lab.objects


def test_evidence_goes_to_src_and_the_deliverable_stays_at_the_top(svc, lab, lab_project, capsys):
    c = lab_project.code
    put([str(write(lab_project, "calls.json", '{"a": 1}\n')), "--as", "api-calls.json"], capsys)
    put([str(write(lab_project, "run.txt", "ok\n")), "--as", "run.txt"], capsys)
    put([str(write(lab_project, "letter.html", "<p>de</p>\n")), "--as", "reply.html", "--lang", "de"], capsys)
    assert puts(lab, c) == [folder(c) + "reply-de.html", src(c) + "api-calls.json", src(c) + "run.txt"]


def test_front_and_src_override_the_rule_and_never_go_together(svc, lab, lab_project, capsys):
    c = lab_project.code
    put([str(write(lab_project, "setup.ps1", "Write-Host ok\n")), "--as", "setup.ps1", "--front"], capsys)
    put([str(write(lab_project, "page.html", "<p>x</p>\n")), "--as", "draft.html", "--src"], capsys)
    assert puts(lab, c) == [folder(c) + "setup.ps1", src(c) + "draft.html"]
    code, _, _ = run(["xchg", "put", str(write(lab_project, "x.html", "<p>y</p>\n")), "--front", "--src"], capsys)
    assert code == 2 and puts(lab, c) == [folder(c) + "setup.ps1", src(c) + "draft.html"]


def test_a_name_is_free_only_when_it_is_free_at_the_top_and_in_src(svc, lab, lab_project, capsys):
    c = lab_project.code
    put([str(write(lab_project, "r.md", LETTER)), "--as", "reply.md"], capsys)
    # an html of the same name: the top holds the page of the md, so the html is a later issue
    put([str(write(lab_project, "r.html", "<p>x</p>\n")), "--as", "reply.html"], capsys)
    again = "reply-%s-1432" % DAY
    assert folder(c) + again + ".html" in lab.objects
    # an md of a name whose page would land on that html: stamped once more, md and page under one stem
    put([str(write(lab_project, "r.md", LETTER)), "--as", "reply.md"], capsys)
    assert src(c) + again + "-2.md" in lab.objects and folder(c) + again + "-2.html" in lab.objects
    assert lab.objects[folder(c) + again + ".html"] == b"<p>x</p>\n", "never overwritten"


# --------------------------------------------------------------------------- older issues to _archive/


def _issue(project, capsys, clock, when, text=LETTER, name="reply.md"):
    clock["t"] = when
    put([str(write(project, "r.md", text)), "--as", name], capsys)


def test_an_older_issue_moves_to_archive_three_days_after_a_newer_one_with_its_page(svc, lab, lab_project, capsys,
                                                                                   clock):
    c = lab_project.code
    _issue(lab_project, capsys, clock, NOW, LETTER + "first\n")
    _issue(lab_project, capsys, clock, NOW + datetime.timedelta(days=1), LETTER + "second\n")
    newer = "reply-%s-1432" % (NOW + datetime.timedelta(days=1)).date().isoformat()
    assert len(puts(lab, c)) == 4
    clock["t"] = NOW + datetime.timedelta(days=3, hours=23)          # the newer one is 2 days 23 hours old
    code, out, err = run(["xchg", "list"], capsys)
    assert code == 0 and "_archive" not in out and len(puts(lab, c)) == 4, err
    clock["t"] = NOW + datetime.timedelta(days=4)                    # three days
    code, out, err = run(["xchg", "list"], capsys)
    assert code == 0, err
    assert "moved 2 file(s) of older issues to _archive/" in out
    assert puts(lab, c) == [folder(c) + newer + ".html", src(c) + newer + ".md"]
    assert b"first" in lab.objects[folder(c) + "_archive/reply.md"]
    assert b"first" in lab.objects[folder(c) + "_archive/reply.html"], "the page goes with its md"
    text = lab.objects[index(c)].decode("utf-8")
    assert [r["key"] for r in kx.index_rows(text, c)] == [src(c) + newer + ".md"], "the row of the moved issue goes"
    assert "## Moved to _archive/" in text
    assert "| %s | %s |" % (src(c) + "reply.md", folder(c) + "_archive/reply.md") in text
    assert "| %s | %s |" % (folder(c) + "reply.html", folder(c) + "_archive/reply.html") in text
    # idempotent: a second list moves nothing and the record stays, also across the next put
    before = dict(lab.objects)
    code, out, _ = run(["xchg", "list"], capsys)
    assert "moved" not in out and lab.objects == before
    put([str(write(lab_project, "x.json", "{}\n")), "--as", "x.json"], capsys)
    assert "| %s | %s |" % (src(c) + "reply.md", folder(c) + "_archive/reply.md") in \
        lab.objects[index(c)].decode("utf-8")


def test_the_next_put_archives_older_issues_of_every_name(svc, lab, lab_project, capsys, clock):
    c = lab_project.code
    _issue(lab_project, capsys, clock, NOW)
    _issue(lab_project, capsys, clock, NOW + datetime.timedelta(hours=2))
    clock["t"] = NOW + datetime.timedelta(days=5)
    out, _ = put([str(write(lab_project, "s.html", "<p>s</p>\n")), "--as", "summary.html"], capsys)
    assert "put: 2 file(s) of older issues moved to _archive/" in out
    assert folder(c) + "_archive/reply.html" in lab.objects and src(c) + "reply.md" not in lab.objects


def test_two_letters_within_three_days_stay_and_other_names_and_languages_are_apart(svc, lab, lab_project, capsys,
                                                                                    clock):
    c = lab_project.code
    _issue(lab_project, capsys, clock, NOW)
    _issue(lab_project, capsys, clock, NOW + datetime.timedelta(days=2))
    _issue(lab_project, capsys, clock, NOW, RUSSIAN, "reply-ru.md")
    _issue(lab_project, capsys, clock, NOW, LETTER, "offer.md")
    clock["t"] = NOW + datetime.timedelta(days=4)
    code, out, _ = run(["xchg", "list"], capsys)
    assert code == 0 and "moved" not in out
    assert not [k for k in lab.objects if "/_archive/" in k]


def test_a_first_issue_without_a_row_counts_as_the_oldest(svc, lab, lab_project, capsys, clock):
    c = lab_project.code
    lab.objects[folder(c) + "offer-de.pdf"] = b"%PDF first"                  # put before INDEX.md knew it
    stamped = folder(c) + "offer-de-%s-0900.pdf" % (NOW - datetime.timedelta(days=4)).date().isoformat()
    lab.objects[stamped] = b"%PDF second"
    code, out, _ = run(["xchg", "list"], capsys)
    assert code == 0 and "moved 1 file(s)" in out
    assert lab.objects[folder(c) + "_archive/offer-de.pdf"] == b"%PDF first" and stamped in lab.objects


def test_in_shared_datasets_and_reports_are_untouched_by_put_list_and_archive(svc, lab, lab_project, capsys, clock):
    c = lab_project.code
    others = {folder(c) + "in/reply.md": b"original", folder(c) + "in/reply-2026-11-01-0900.md": b"original 2",
              "shared/inbox/reply.md": b"inbox", "shared/images/disk.qcow2": b"image",
              "datasets/tcp-facts/2026-11-01/reply.md": b"data", "reports/projects.csv": b"codes",
              folder(c) + "_archive/reply.md": b"kept"}
    lab.objects.update(others)
    _issue(lab_project, capsys, clock, NOW)
    _issue(lab_project, capsys, clock, NOW + datetime.timedelta(days=1))
    clock["t"] = NOW + datetime.timedelta(days=9)
    assert run(["xchg", "list"], capsys)[0] == 0
    assert all(lab.objects.get(k) == v for k, v in others.items())
    archived = sorted(k for k in lab.objects if "/_archive/" in k)
    stamp = layout.stamp(clock["t"])
    assert archived == [folder(c) + "_archive/reply-%s.html" % stamp, folder(c) + "_archive/reply-%s.md" % stamp,
                        folder(c) + "_archive/reply.md"], "a name taken in _archive/ gets the stamp, md and page alike"


def test_a_failed_move_leaves_the_issue_and_its_row_and_never_fails_the_put(svc, lab, lab_project, capsys, clock,
                                                                           monkeypatch):
    c = lab_project.code
    _issue(lab_project, capsys, clock, NOW)
    _issue(lab_project, capsys, clock, NOW + datetime.timedelta(days=1))

    def broken(source, target):
        raise OSError("copy refused")

    monkeypatch.setattr(lab, "copy", broken)
    clock["t"] = NOW + datetime.timedelta(days=5)
    code, out, _ = run(["xchg", "list"], capsys)
    assert code == 0 and "2 move(s) to _archive/ failed" in out
    assert src(c) + "reply.md" in lab.objects and src(c) + "reply.md" in [r[2] for r in rows(lab, c)]


# --------------------------------------------------------------------------- list, clean and fetch


def test_the_list_shows_the_top_first_then_src(svc, lab, lab_project, capsys):
    c = lab_project.code
    put([str(write(lab_project, "a.json", "{}\n")), "--as", "a.json"], capsys)
    put([str(write(lab_project, "r.md", LETTER)), "--as", "reply.md"], capsys)
    code, out, _ = run(["xchg", "list"], capsys)
    keys_ = [line.split()[1] for line in out.splitlines()]
    assert keys_[0] == folder(c) + "reply.html" and sorted(keys_[1:]) == [src(c) + "a.json", src(c) + "reply.md"]


@pytest.mark.parametrize("named", ["reply.html", "reply.md", "src/reply.md"])
def test_clean_key_of_a_markdown_or_its_page_deletes_the_pair_and_nothing_else(svc, lab, lab_project, capsys, named):
    c = lab_project.code
    put([str(write(lab_project, "r.md", LETTER)), "--as", "reply.md"], capsys)
    put([str(write(lab_project, "a.json", "{}\n")), "--as", "a.json"], capsys)
    code, out, err = run(["xchg", "clean", c, "--key", named, "--go"], capsys)
    assert code == 0 and "2 object(s) deleted" in out, err
    assert puts(lab, c) == [src(c) + "a.json"] and [r[2] for r in rows(lab, c)] == [src(c) + "a.json"]


def test_fetch_takes_the_top_marks_the_md_row_by_its_page_and_takes_src_with_all(svc, lab, cust_project, capsys,
                                                                                 tmp_path, owner_terminal):
    c = cust_project.code
    put([str(write(cust_project, "r.md", LETTER)), "--as", "reply.md"], capsys)
    put([str(write(cust_project, "a.json", "{}\n")), "--as", "a.json"], capsys)
    lab.objects[folder(c) + "_archive/old.html"] = b"<p>old</p>\n"
    into = tmp_path / "f"
    code, out, err = run(["fetch", c, "--into", str(into)], capsys)
    assert code == 0 and "1 new file(s)" in out, err
    assert sorted(p.name for p in into.iterdir()) == ["reply.html"]
    assert {r[2]: r[-1] for r in rows(lab, c)}[src(c) + "reply.md"] == NOW.date().isoformat(), \
        "the page fetched marks the row of its md"
    code, out, err = run(["fetch", c, "--all", "--into", str(into)], capsys)
    assert code == 0 and "1 new file(s)" in out, err                  # the json; the md counts as fetched
    assert sorted(p.name for p in into.iterdir()) == ["a.json", "reply.html"]


# --------------------------------------------------------------------------- the one-off move


@pytest.fixture
def lab_fake():
    with FakeOBS(srcmove.LAB_BUCKET) as f:
        yield f


MOVE_NOW = datetime.datetime(2026, 12, 9, 12, 0, tzinfo=BERLIN)
F = "2026-11/%s/" % CODE


def _row(key, date="2026-11-20", time="10:40", fetched="no"):
    return {"date": date, "time": time, "key": key, "kind": "reply", "lang": "de", "size": 1, "review": "none",
            "fetched": fetched}


def _old_folder(fake):
    """A project folder as the move of 2026-12-05 left it, with the other places of the bucket beside it."""
    o = fake.objects
    o[F + "reply-de.md"] = b"md 1"
    o[F + "reply-de.html"] = b"page 1"
    o[F + "reply-de-2026-11-25-0900.md"] = b"md 2"
    o[F + "reply-de-2026-11-25-0900.html"] = b"page 2"
    o[F + "reply-de-2026-12-08-0900.md"] = b"md 3"                       # one day old: the issue before it stays
    o[F + "reply-de-2026-12-08-0900.html"] = b"page 3"
    o[F + "reply-ru.html"] = b"ru page"
    o[F + "api-calls.json"] = b"{}"
    o[F + "offer-de.pdf"] = b"%PDF"
    o[F + "sizing.xlsx"] = b"xlsx"
    o[F + "put-0123456789ab.pdf"] = b"%PDF old"
    o[F + "put-0123456789ab.html"] = b"old page"
    o[F + "src/notes.md"] = b"already there"
    o[F + "in/brief.pdf"] = b"original"
    o[F + "_archive/plan.md"] = b"archived"
    o["shared/inbox/a.md"] = b"inbox"
    o["datasets/tcp-facts/2026-11-01/facts.md"] = b"data"
    o["reports/projects.csv"] = b"codes"
    o[F + "INDEX.md"] = kx.index_text(CODE, [
        _row(F + "reply-de.md", "2026-11-20", "10:40", "2026-11-21"),
        _row(F + "reply-de-2026-11-25-0900.md", "2026-11-25", "09:00"),
        _row(F + "reply-de-2026-12-08-0900.md", "2026-12-08", "09:00"),
        _row(F + "api-calls.json", "2026-11-20", "11:00")]).encode()
    return {k: v for k, v in o.items()}


def _plan(fake):
    c = fake.client()
    listing = srcmove.relayout._listing(c)
    return srcmove.plan_lab(listing, srcmove._rows_of(c, listing, None), MOVE_NOW)


def test_the_plan_files_markdown_russian_and_evidence_into_src_and_archives_hex_names_and_older_issues(lab_fake):
    _old_folder(lab_fake)
    plan = _plan(lab_fake)
    got = {m.old[len(F):]: (m.new[len(F):], m.why) for m in plan.moves}
    assert got["reply-de.md"] == ("_archive/reply-de.md", "issue")
    assert got["reply-de.html"] == ("_archive/reply-de.html", "issue")
    assert got["reply-de-2026-11-25-0900.md"] == ("src/reply-de-2026-11-25-0900.md", "src"), "a day-old newer issue"
    assert got["reply-de-2026-12-08-0900.md"] == ("src/reply-de-2026-12-08-0900.md", "src")
    assert got["reply-ru.html"] == ("src/reply-ru.html", "src") and got["api-calls.json"] == ("src/api-calls.json",
                                                                                              "src")
    assert got["put-0123456789ab.pdf"] == ("_archive/put-0123456789ab.pdf", "hex")
    assert got["put-0123456789ab.html"] == ("_archive/put-0123456789ab.html", "hex")
    assert set(got) == {"reply-de.md", "reply-de.html", "reply-de-2026-11-25-0900.md",
                        "reply-de-2026-12-08-0900.md", "reply-ru.html", "api-calls.json", "put-0123456789ab.pdf",
                        "put-0123456789ab.html"}, "the pages, the pdf, the xlsx, src/, in/ and _archive/ stay"
    assert plan.indexes == {CODE: F + "INDEX.md"} and plan.count() == {"src": 4, "hex": 2, "issue": 2}


def test_a_dry_run_changes_nothing(lab_fake, capsys):
    before = _old_folder(lab_fake)
    assert srcmove.main(["--dry-run"], client=lab_fake.client(), now=MOVE_NOW) == 0
    out = capsys.readouterr().out
    assert "src   %sreply-ru.html -> %ssrc/reply-ru.html" % (F, F) in out and "dry run: nothing changed" in out
    assert "4 to src/, 2 hex names and 2 older issues to _archive/, 1 INDEX.md to rewrite" in out
    assert lab_fake.objects == before


def test_the_run_copies_verifies_maps_rewrites_index_and_only_then_deletes_and_runs_once(lab_fake, tmp_path, capsys):
    before = _old_folder(lab_fake)
    assert srcmove.main(["--go", "--out", str(tmp_path)], client=lab_fake.client(), now=MOVE_NOW) == 0
    o = lab_fake.objects
    assert o[F + "src/reply-ru.html"] == b"ru page" and F + "reply-ru.html" not in o
    assert o[F + "_archive/reply-de.md"] == b"md 1" and o[F + "_archive/reply-de.html"] == b"page 1"
    assert o[F + "_archive/put-0123456789ab.pdf"] == b"%PDF old"
    for k in ("offer-de.pdf", "sizing.xlsx", "reply-de-2026-11-25-0900.html", "src/notes.md", "in/brief.pdf",
              "_archive/plan.md"):
        assert o[F + k] == before[F + k], k
    for k in ("shared/inbox/a.md", "datasets/tcp-facts/2026-11-01/facts.md", "reports/projects.csv"):
        assert o[k] == before[k], k
    text = o[F + "INDEX.md"].decode("utf-8")
    keys_ = [r["key"] for r in kx.index_rows(text, CODE)]
    assert keys_ == [F + "src/reply-de-2026-12-08-0900.md", F + "src/reply-de-2026-11-25-0900.md",
                     F + "src/api-calls.json"]
    assert {(r["key"], r["target"]) for r in kx.moved_rows(text, CODE)} >= {
        (F + "reply-de.md", F + "_archive/reply-de.md"), (F + "put-0123456789ab.pdf", F + "_archive/put-0123456789ab.pdf")}
    mapping = list(tmp_path.glob("src-archive-*.tsv"))
    assert len(mapping) == 1 and "%sreply-ru.html\t%ssrc/reply-ru.html\tsrc" % (F, F) in mapping[0].read_text()
    after = dict(o)
    assert _plan(lab_fake).moves == [], "a second run finds nothing left to move"
    assert srcmove.main(["--go", "--out", str(tmp_path / "again")], client=lab_fake.client(), now=MOVE_NOW) == 0
    assert lab_fake.objects == after


def test_a_copy_that_differs_keeps_its_source_and_its_row(lab_fake, tmp_path, monkeypatch, capsys):
    _old_folder(lab_fake)
    c = lab_fake.client()
    monkeypatch.setattr(type(c), "copy", lambda self, source, target: self.put_bytes(target, b"x"))
    assert srcmove.main(["--go", "--out", str(tmp_path)], client=c, now=MOVE_NOW) == 1
    o = lab_fake.objects
    assert o[F + "api-calls.json"] == b"{}" and o[F + "reply-de.md"] == b"md 1"
    rows_ = [r["key"] for r in kx.index_rows(o[F + "INDEX.md"].decode("utf-8"), CODE)]
    assert F + "api-calls.json" in rows_ and F + "reply-de.md" in rows_
    assert F + "src/api-calls.json" not in o, "the copy that differs is deleted"
