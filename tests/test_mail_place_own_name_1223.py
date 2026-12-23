"""A mail lies in emails/ whatever the flag when its name or kind says mail, reply or letter (the owner's word of
2026-12-21). The rule read the words of the key, which are the stem of an --as name or else the kind (doc): the
name of the file that is put was never looked at, so `awb xchg put reply-ru.md` lay in src/ as doc-ru.md and
`mail.html` at the top of the folder (bug hunt of 2026-12-23)."""
from __future__ import annotations

import pytest

from awb import bucket_layout as layout
from awb.tcp import keys_exchange as kx
from tests.test_bk1_put_keys import NOW, clock, folder, lab, owner_terminal, put, src, svc, write  # noqa: F401
from tests.test_xchg import cust_project, lab_project, quiet, run  # noqa: F401 (fixtures)

LETTER = "# Antwort\n\nDie Migration der zwei Cluster ist fertig.\n"


@pytest.mark.parametrize("name,flags", [("reply-ru.md", ["--lang", "ru"]), ("mail.html", []),
                                        ("customer-reply.md", []), ("partner-letter.md", ["--src"])])
def test_a_file_whose_own_name_says_mail_goes_into_emails_without_as(svc, lab, lab_project, capsys, name, flags):
    c = lab_project.code
    out, _ = put([str(write(lab_project, name, LETTER))] + flags, capsys)
    mine = [k for k in lab.objects if k.startswith(folder(c)) and not k.endswith(layout.LAB_INDEX)]
    assert mine and all(k.startswith(folder(c) + layout.EMAILS) for k in mine), mine
    assert kx.MAIL_PLACED in out


def test_a_file_of_other_words_keeps_its_place_without_as(svc, lab, lab_project, capsys):
    c = lab_project.code
    out, _ = put([str(write(lab_project, "analysis.md", LETTER))], capsys)
    assert not [k for k in lab.objects if k.startswith(folder(c) + layout.EMAILS)]
    assert kx.MAIL_PLACED not in out
