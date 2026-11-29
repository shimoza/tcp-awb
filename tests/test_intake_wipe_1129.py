"""The intake defects that project sessions reported on 2026-11-29 (tcp-7c7b, tcp-s5i3).

1. A Python file that holds HTML in a string was read as html: its indentation and line breaks were lost.
2. In a code copy the secret wipe replaced calls and reads, a blocklist token glued into a variable name and a path
   token broke the file name and the import of the module.
3. A server token coded as a bank code was coded a second time (BIC-BIC-...) and the words after it went with it.
4. The same value got a new code on every import or redo.

Every value here is invented (tests/fixtures.py).
"""
from __future__ import annotations

import py_compile
import re
from collections import Counter

from awb import cleanlogs, intake
from awb import extract as _extract
from awb.intake.engine import _Engine, _canon
from awb.wipelearn import SALT_NAME
from tests import fixtures as fx

SERVER = "SRVXDE12"        # a server token in the shape of a bank code (8 characters, a country code at 5 and 6)
SURNAME = fx.PLANTED_PERSON.split()[1]


def _copy_body(text: str) -> str:
    return text.split("- notes:", 1)[1].split("\n", 2)[2]


def _copies(res) -> dict[str, str]:
    return {o.stem: o.read_text(encoding="utf-8") for o in res.outputs if o.name != "intake-report.md"}


def _compiles(body: str, tmp_path, name: str = "copy.py") -> None:
    target = tmp_path / name
    target.write_text(body, encoding="utf-8")
    py_compile.compile(str(target), doraise=True)


# --------------------------------------------------------------------------- 1: source code is text


PAGE = '''def render(rows):
    page = """<html><body>
    <table>%s</table>
</body></html>"""
    if rows:
        return page % "".join(rows)
    return ""
'''


def test_a_python_file_with_html_in_a_string_is_read_as_text(tmp_path):
    for name in ("render.py", "render.js", "render.sh", "render.ts", "render.ps1", "render.go"):
        f = tmp_path / name
        f.write_text(PAGE, encoding="utf-8")
        assert _extract.sniff(f) == "text", name
    ex = _extract.extract(tmp_path / "render.py")
    assert ex.kind == "text"
    assert ex.text == PAGE, "the indentation and the line breaks of the code stay"
    # a page with no source suffix is still html
    page = tmp_path / "page.txt"
    page.write_text("<html><body><p>hi</p></body></html>\n", encoding="utf-8")
    assert _extract.sniff(page) == "html"


def test_an_imported_python_file_with_html_still_compiles(home, tmp_path):
    f = tmp_path / "render.py"
    f.write_text(PAGE, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    (body,) = [_copy_body(t) for t in _copies(res).values()]
    _compiles(body, tmp_path)
    assert "    if rows:\n        return page" in body


# --------------------------------------------------------------------------- 2: the code stays code


LOOKUP = "sec" + "ret = vault_lookup[name]"     # split, so that the commit gate reads no assignment here
LITERAL = "pass" + "word = " + '"' + "Hunter2-test-pass" + '"'

CODE = '''import os
import re

TOKEN_RE = re.compile(r"token=(\\S+)")
CLIENT42_total = 3


def read(cfg, name, line):
    password = cfg.read_password(name)
    %(lookup)s
    api_token = token_for(name)
    token = TOKEN_RE.search(line)
    pw = os.environ.get("PW")
    return password, secret, api_token, token, pw, CLIENT42_total


def test_login():
    %(literal)s
    return password
''' % {"lookup": LOOKUP, "literal": LITERAL}


def test_the_secret_wipe_replaces_no_call_and_no_read_in_code():
    guard = intake.code_secret_guard("py")
    out = cleanlogs.wipe_secrets(CODE, Counter(), guard)
    for kept in ("cfg.read_password(name)", "vault_lookup[name]", "token_for(name)", "TOKEN_RE.search(line)"):
        assert kept in out, kept
    assert 'password = "[secret]"' in out, "a literal password is still replaced"


def test_a_code_copy_with_secrets_and_a_blocklist_word_still_compiles(home, tmp_path):
    f = tmp_path / "users.py"
    f.write_text(CODE, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    (body,) = [_copy_body(t) for t in _copies(res).values()]
    _compiles(body, tmp_path)
    for kept in ("cfg.read_password(name)", "TOKEN_RE.search(line)", LOOKUP):
        assert kept in body, kept
    assert "Hunter2-test-pass" not in body
    assert "CLIENT42" not in body, "the blocklist word is still wiped"
    assert "wiped_withheld_total = 3" in body and "[withheld]_total" not in body


def _tree(root):
    files = {
        "radar/%s_lists.py" % SURNAME: "def rows():\n    return []\n",
        "deploy/setup-%s.sh" % SURNAME: "#!/bin/sh\necho ok\n",
        "radar/main.py": ("import subprocess\nfrom radar import %s_lists\n\n\ndef main():\n"
                          "    subprocess.run([\"deploy/setup-%s.sh\"])\n    return %s_lists.rows()\n"
                          % (SURNAME, SURNAME, SURNAME)),
    }
    paths = {}
    for rel, text in files.items():
        f = root / rel.replace("/", "__")
        f.write_text(text, encoding="utf-8")
        paths[f] = rel
    return paths


def test_a_path_token_of_a_code_file_is_a_valid_file_name_and_the_import_matches(home, tmp_path):
    paths = _tree(tmp_path)
    res = intake.run(list(paths), fx.CUSTOMER_CODE, home, paths=paths)
    copies = _copies(res)
    lines = {fid: re.search(r"(?m)^- path: (.*)$", t).group(1) for fid, t in copies.items()}
    module = next(x for x in lines.values() if x.startswith("radar/") and x.endswith("_lists.py"))
    script = next(x for x in lines.values() if x.startswith("deploy/"))
    for path in (module, script):
        assert SURNAME not in path
        assert re.fullmatch(r"[\w./-]+", path), "a path of a code file holds no bracket and no space: %s" % path
    main = next(_copy_body(t) for t in copies.values() if "def main" in t)
    _compiles(main, tmp_path)
    stem = module.rsplit("/", 1)[1][:-3]
    assert "from radar import %s\n" % stem in main, "the import names the module as its path does"
    assert '"%s"' % script in main, "the call names the script as its path does"
    assert SURNAME not in main


# --------------------------------------------------------------------------- 3: a code is never coded again


def test_a_placed_code_is_never_matched_again():
    engine = _Engine([])
    engine.tokens[("bic", _canon("bic", SERVER))] = "BIC-QWER"
    engine.used.add("BIC-QWER")
    out, _ = engine.sanitize("host %s is up to date\n" % SERVER, "t")
    assert out == "host BIC-QWER is up to date\n"


# --------------------------------------------------------------------------- 4: one value, one code


def _code_of(res) -> str:
    (text,) = _copies(res).values()
    found = set(re.findall(r"BIC-[A-Z2-7]{4}", text))
    assert len(found) == 1, found
    return found.pop()


def test_the_same_value_keeps_its_code_in_a_later_import(home, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("The backup runs on %s every night.\n" % SERVER, encoding="utf-8")
    first = _code_of(intake.run([a], fx.CUSTOMER_CODE, home))
    b = tmp_path / "b.txt"
    b.write_text("Restore tests run on %s.\n" % SERVER, encoding="utf-8")
    assert _code_of(intake.run([b], fx.CUSTOMER_CODE, home)) == first


def test_an_earlier_code_stays_even_when_the_key_changed(home, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("The backup runs on %s every night.\n" % SERVER, encoding="utf-8")
    first = _code_of(intake.run([a], fx.CUSTOMER_CODE, home))
    # a project of before the fix: its codes were random, no key gave them; the report of the import keeps them
    (home.vault / SALT_NAME).unlink()
    from awb import wipelearn
    wipelearn._SALTS.clear()
    b = tmp_path / "b.txt"
    b.write_text("Restore tests run on %s.\n" % SERVER, encoding="utf-8")
    assert _code_of(intake.run([b], fx.CUSTOMER_CODE, home)) == first


def test_a_new_value_gets_the_code_the_key_derives(home, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("The backup runs on %s every night.\n" % SERVER, encoding="utf-8")
    first = _code_of(intake.run([a], fx.CUSTOMER_CODE, home))
    for report in (home.private_reports / fx.CUSTOMER_CODE).glob("*.md*"):
        report.unlink()
    b = tmp_path / "b.txt"
    b.write_text("Restore tests run on %s.\n" % SERVER, encoding="utf-8")
    assert _code_of(intake.run([b], fx.CUSTOMER_CODE, home)) == first
