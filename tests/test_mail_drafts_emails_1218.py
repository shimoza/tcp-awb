"""`awb xchg put --mail` (the owner's word of 2026-12-18): a mail draft for the owner to send goes into emails/ of the
project's folder of the lab bucket, with its HTML page beside it, instead of lying flat among the documents. The
intake reads in/ and emails/ of the owner bucket only, so a draft is never taken back. A draft is an issue of its own
name in emails/: it never sends a document of the same words at the top to _archive/. Runs on the stand-in key
service of tests/test_bk1_put_keys.py over an in-memory lab bucket. Codes and invented text only."""
from __future__ import annotations

import datetime

from awb import bucket_layout as layout
from awb.tcp import keys_exchange as kx
from awb.tcp import xchg
from tests.test_bk1_put_keys import (NOW, clock, folder, index, lab, owner_terminal, put, rows, src, svc,  # noqa: F401
                                     write)
from tests.test_xchg import cust_project, lab_project, quiet, run  # noqa: F401 (fixtures)

LETTER = "# Reply\n\nThe migration of the two clusters is done and the load balancer test passed.\n"


def mails(code: str) -> str:
    return folder(code) + layout.EMAILS


def test_a_mail_draft_and_its_page_go_into_emails(svc, lab, lab_project, capsys):
    c = lab_project.code
    out, _ = put([str(write(lab_project, "m.md", LETTER)), "--as", "reply-mail.md", "--mail"], capsys)
    assert mails(c) + "reply-mail.md" in lab.objects and mails(c) + "reply-mail.html" in lab.objects
    assert not [k for k in lab.objects if k.startswith(folder(c)) and "reply-mail" in k
                and not k.startswith(mails(c))], "nothing of the draft at the top or in src/"
    assert out.splitlines()[-1] == xchg.get_it_line("awb-lab-eu-de", mails(c) + "reply-mail.html")
    assert [r[2] for r in rows(lab, c)] == [mails(c) + "reply-mail.md"]


def test_a_put_without_mail_is_unchanged(svc, lab, lab_project, capsys):
    c = lab_project.code
    put([str(write(lab_project, "m.md", LETTER)), "--as", "summary.md"], capsys)
    assert src(c) + "summary.md" in lab.objects and folder(c) + "summary.html" in lab.objects
    assert not [k for k in lab.objects if k.startswith(mails(c))]


def test_mail_goes_with_neither_front_nor_src(svc, lab, lab_project, capsys):
    c = lab_project.code
    for flag in ("--front", "--src"):
        code, _, _ = run(["xchg", "put", str(write(lab_project, "m.html", "<p>x</p>\n")), "--mail", flag], capsys)
        assert code == 2
    assert not [k for k in lab.objects if k.startswith(mails(c))]


def test_a_second_draft_of_the_same_name_gets_the_minute_and_list_shows_both(svc, lab, lab_project, capsys):
    c = lab_project.code
    put([str(write(lab_project, "m.html", "<p>one</p>\n")), "--as", "reply-mail.html", "--mail"], capsys)
    put([str(write(lab_project, "m.html", "<p>two</p>\n")), "--as", "reply-mail.html", "--mail"], capsys)
    drafts = sorted(k for k in lab.objects if k.startswith(mails(c)))
    assert len(drafts) == 2 and lab.objects[mails(c) + "reply-mail.html"] == b"<p>one</p>\n"
    code, out, _ = run(["xchg", "list"], capsys)
    assert code == 0 and all(d.rsplit("/", 1)[-1] in out for d in drafts)


def test_a_draft_never_archives_a_document_of_the_same_words(svc, lab, lab_project, capsys, clock):
    c = lab_project.code
    clock["t"] = NOW
    put([str(write(lab_project, "d.html", "<p>doc</p>\n")), "--as", "overview.html"], capsys)
    clock["t"] = NOW + datetime.timedelta(hours=1)
    put([str(write(lab_project, "m.html", "<p>mail</p>\n")), "--as", "overview.html", "--mail"], capsys)
    clock["t"] = NOW + datetime.timedelta(days=5)
    put([str(write(lab_project, "s.html", "<p>s</p>\n")), "--as", "summary.html"], capsys)
    assert folder(c) + "overview.html" in lab.objects and mails(c) + "overview.html" in lab.objects
    assert not [k for k in lab.objects if "/_archive/" in k]


def test_the_keys_of_emails_a_session_may_and_may_not_touch():
    f = "2026-12/tcp-q7m4/"
    key = f + "emails/reply-mail.html"
    assert kx.put_key_ok(key, "tcp-q7m4") and kx.in_emails(key)
    assert not kx.put_key_ok(f + "emails/x/reply.html", "tcp-q7m4")
    for method in ("GET", "HEAD", "DELETE", "PUT"):
        assert not kx.allowed_key(key, method, "tcp-q7m4", f), "emails/ is written by the key service alone"
    assert kx.page_key(f + "emails/reply-mail.md", "tcp-q7m4") == key
