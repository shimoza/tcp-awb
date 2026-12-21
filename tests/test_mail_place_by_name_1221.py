"""A mail lies in emails/ and nowhere else (the owner's word of 2026-12-21): a put whose name or kind says mail,
reply or letter goes into emails/ of the project's folder of the lab bucket even without --mail, and even with
--src or --front, and the session is told to use --mail next time. A document of other words keeps its place.
Runs on the stand-in key service of tests/test_bk1_put_keys.py over an in-memory lab bucket. Codes and invented
text only."""
from __future__ import annotations

import pytest

from awb import bucket_layout as layout
from awb.tcp import keys_exchange as kx
from tests.test_bk1_put_keys import NOW, clock, folder, lab, owner_terminal, put, src, svc, write  # noqa: F401
from tests.test_xchg import cust_project, lab_project, quiet, run  # noqa: F401 (fixtures)

LETTER = "# Antwort\n\nDie Migration der zwei Cluster ist fertig.\n"


@pytest.mark.parametrize("name,flags", [("reply-ru.md", ["--lang", "ru"]), ("mail.html", []),
                                        ("calico-reply.md", ["--src"]), ("partner-email.html", ["--front"]),
                                        ("notes.md", ["--kind", "letter"])])
def test_a_mail_by_its_name_or_kind_goes_into_emails(svc, lab, lab_project, capsys, name, flags):
    c = lab_project.code
    out, _ = put([str(write(lab_project, "m" + name[name.rindex("."):], LETTER)), "--as", name] + flags, capsys)
    mine = [k for k in lab.objects if k.startswith(folder(c)) and not k.endswith(layout.LAB_INDEX)]
    assert mine and all(k.startswith(folder(c) + layout.EMAILS) for k in mine), mine
    assert kx.MAIL_PLACED in out


def test_a_document_of_other_words_keeps_its_place(svc, lab, lab_project, capsys):
    c = lab_project.code
    out, _ = put([str(write(lab_project, "a.md", LETTER)), "--as", "analysis-ru.md", "--lang", "ru"], capsys)
    assert src(c) + "analysis-ru.md" in lab.objects
    assert not [k for k in lab.objects if k.startswith(folder(c) + layout.EMAILS)]
    assert kx.MAIL_PLACED not in out
    assert layout.is_mail("reply-ru-2026-12-19-1920") and not layout.is_mail("analysis-ru-2026-12-19-1145")
