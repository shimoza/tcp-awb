"""The code copies of the tcp-7c7b redo 2026-12-08-162621 (asks 2026-12-09-tcp-7c7b-1 and -2).

1. In six code files the import failed with "final check failed (unknown 1)": the wipe reads each comment of a code
   file on its own, the final check read the prose of the whole file as one text, where a comment line is a Markdown
   heading and the rule of a document's length took a capitalised word in it. The check now reads as the wipe did.
2. Technical words of code became tokens: a learned form in lower case took a SQL column, a host, a module path and a
   service user; a learned form glued by a hyphen took a test value; an f-string field was wiped as data; a base64 file
   name in a URL was replaced by its decoded text; a path token had the underscore form inside a kebab-case id.
   A capitalised learned name in a comment and a docstring still goes, and so does a registered name everywhere.

Every value here is invented (tests/fixtures.py); a learned form comes from a document of the same import (a first
name of the list and a surname: a strong person shape, which matches in any case).
"""
from __future__ import annotations

import base64
import py_compile
import re

from awb import intake
from tests import fixtures as fx

PERSON = fx.FIRST_LAST                      # a first name of the list: a strong person shape
FIRST, SURNAME = PERSON.split()
LOWER = SURNAME.lower()
REGISTERED = fx.PERSON_FORMS[0]
VENDOR = "ZORVAL"            # an invented vendor word in capitals: no list knows it, the comment keeps it


def _body(copy: str) -> str:
    return copy.split("- notes:", 1)[1].split("\n", 2)[2] if "- notes:" in copy else copy.split("\n\n", 2)[2]


def _run(home, files: dict[str, str]):
    inbox = home.inbox
    paths = {}
    for rel, text in files.items():
        f = inbox / rel.replace("/", "__")
        f.write_text(text, encoding="utf-8")
        paths[f] = rel
    res = intake.run(list(paths), "new", home, paths=paths)
    copies = {}
    for out in res.outputs:
        text = out.read_text(encoding="utf-8")
        m = re.search(r"(?m)^- path: (.*)$", text)
        copies[m.group(1) if m else out.stem] = text
    return res, copies


NOTES = ("# Meeting notes\n\nThe kick-off was held with %s from the operations team. %s agreed to send the list of "
         "the portals and the dates of the next steps.\n" % (PERSON, PERSON))


# --------------------------------------------------------------------------- 1: the comments of a long code file


def test_a_vendor_word_in_a_comment_line_of_a_long_code_file_passes_the_final_check(home, tmp_path):
    comments = "".join("# step %d: the feed lists the tenders of the week and the dates they open and close\n" % i
                       for i in range(12))
    source = ("import os\n\n%s"
              "# 1. known tenders: the opening date moved in the feed, %s-B unchanged, P1 has a new version\n"
              "ROWS = []\n\n\ndef rows():\n    \"\"\"The rows of the feed, newest first.\"\"\"\n    return ROWS\n"
              % (comments, VENDOR))
    res, copies = _run(home, {"radar/feed.py": source})
    assert set(res.states.values()) == {"ok"}, res.public_report.read_text(encoding="utf-8")
    body = _body(copies["radar/feed.py"])
    assert "%s-B unchanged" % VENDOR in body, "the comment keeps the vendor word as the wipe read it"
    target = tmp_path / "feed.py"
    target.write_text(body, encoding="utf-8")
    py_compile.compile(str(target), doraise=True)


# --------------------------------------------------------------------------- 2: technical words stay, names go


def test_lower_case_words_of_code_stay_and_a_capitalised_name_in_a_comment_goes(home, tmp_path):
    common = (
        '"""The rows of the portal. Owner: %(person)s."""\n'
        "import sqlite3\n\n"
        "from radar import %(low)s_lists\n\n"
        'SCHEMA = """CREATE TABLE notices (id TEXT PRIMARY KEY, %(low)s TEXT, %(low)s_city TEXT, title TEXT)"""\n'
        'HOST = "https://%(low)s.example.int/rss"\n'
        'PORTAL_ID = "%(low)s-portal"\n'
        'SERVICE_USER = "%(low)s"\n\n\n'
        "def %(low)s_dates(con):\n"
        "    # %(surname)s asked for the dates on 2026-10-12; the %(low)s column holds the buyer name\n"
        '    return con.execute("SELECT %(low)s FROM notices").fetchall() + %(low)s_lists.rows()\n'
    ) % {"person": PERSON, "low": LOWER, "surname": SURNAME}
    lists = "def rows():\n    return []\n"
    res, copies = _run(home, {"notes.md": NOTES, "radar/common.py": common, "radar/%s_lists.py" % LOWER: lists})
    assert set(res.states.values()) == {"ok"}, res.public_report.read_text(encoding="utf-8")
    assert "notes.md" not in copies or SURNAME not in copies["notes.md"]
    assert "radar/%s_lists.py" % LOWER in copies, "the module path keeps its lower-case word"
    body = _body(copies["radar/common.py"])
    for kept in ("from radar import %s_lists" % LOWER, "%s TEXT, %s_city TEXT" % (LOWER, LOWER),
                 '"https://%s.example.int/rss"' % LOWER, '"%s-portal"' % LOWER, 'SERVICE_USER = "%s"' % LOWER,
                 "def %s_dates(con):" % LOWER, "the %s column holds" % LOWER, '"SELECT %s FROM notices"' % LOWER):
        assert kept in body, kept
    assert SURNAME not in body and FIRST not in body, "the capitalised name in the docstring and the comment goes"
    assert re.search(r"Owner: \[person \d+\]", body) and re.search(r"# \[person \d+\] asked", body)
    target = tmp_path / "common.py"
    target.write_text(body, encoding="utf-8")
    py_compile.compile(str(target), doraise=True)


def test_an_fstring_field_a_hyphen_glued_value_and_a_base64_file_name_in_data_stay(home, tmp_path):
    file_name = base64.b64encode(b"N01-N05_Nachsendungen.pdf").decode("ascii")
    named = base64.b64encode(("Minutes of %s" % REGISTERED).encode("utf-8")).decode("ascii")
    source = (
        "from pathlib import Path\n\n\n"
        "def test_stub(tmp):\n"
        "    %(surname)s = Path(tmp) / 'ran'\n"
        "    (Path(tmp) / 'stub.py').write_text(f\"open({str(%(surname)s)!r}, 'w').write('ran')\\n\")\n"
        "    env = {'portal': 'tok-%(surname)s'}\n"
        "    assert env['portal'] == 'tok-%(surname)s'\n"
        "    url = 'https://h/x?documentOID=OID&Document=%(file)s'\n"
        "    minutes = '%(named)s'\n"
        "    return url, minutes\n"
    ) % {"surname": SURNAME, "file": file_name, "named": named}
    res, copies = _run(home, {"notes.md": NOTES, "radar/tests/test_stub.py": source})
    assert set(res.states.values()) == {"ok"}, res.public_report.read_text(encoding="utf-8")
    body = _body(copies["radar/tests/test_stub.py"])
    assert "f\"open({str(%s)!r}, 'w')" % SURNAME in body, "the field of an f-string is code"
    assert body.count("'tok-%s'" % SURNAME) == 2, "a value glued by a hyphen stays, setup and check agree"
    assert "&Document=%s'" % file_name in body, "a base64 file name with nothing to wipe stays as written"
    assert named not in body and REGISTERED not in body, "a registered name behind base64 still goes"
    assert fx.PERSON_CODE in body
    target = tmp_path / "test_stub.py"
    target.write_text(body, encoding="utf-8")
    py_compile.compile(str(target), doraise=True)


def test_a_path_token_glued_by_a_hyphen_takes_the_hyphen_form(home, tmp_path):
    main = ('import subprocess\n\nPORTALS = {"%(s)s-rss": "https://example.int/rss"}\n\n\ndef main():\n'
            '    subprocess.run(["deploy/setup-%(s)s.sh"])\n    return PORTALS\n') % {"s": SURNAME}
    res, copies = _run(home, {"notes.md": NOTES, "deploy/setup-%s.sh" % SURNAME: "#!/bin/sh\necho ok\n",
                              "radar/main.py": main})
    assert set(res.states.values()) == {"ok"}, res.public_report.read_text(encoding="utf-8")
    script = next(p for p in copies if p.startswith("deploy/"))
    assert SURNAME not in script and re.fullmatch(r"deploy/setup-wiped-[a-z]+-\d+\.sh", script), script
    body = _body(copies["radar/main.py"])
    assert '"%s"' % script in body, "the call names the script as its path does"
    key = re.search(r'PORTALS = \{"([^"]+)"', body).group(1)
    assert SURNAME not in key and re.fullmatch(r"[a-z0-9-]+", key), "an id keeps the character class of its rule"
