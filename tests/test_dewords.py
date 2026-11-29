"""The local German word list of the wipe (D-W1, 2026-11-29): awb/dewords.py builds it from a hunspell dictionary,
awb/intake/wipe/lexicon.py reads it, the commit gate refuses it, the owner console shows it.

The dictionary here is a small invented .dic and .aff written by the test: no test needs the real one. The words
are plain German nouns; a surname comes from tests/fixtures.py or from the builder's own list at run time.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from awb import dewords, gate
from tests import fixtures as fx

REPO = Path(__file__).resolve().parents[1]

AFF = """# the affix file of an invented test dictionary
#
# Version: 20260101
SET UTF-8
NEEDAFFIX h
ONLYINCOMPOUND o
FORBIDDENWORD d

SFX S Y 1
SFX S   0  s  .

SFX N Y 1
SFX N   0  n  .

SFX E Y 1
SFX E   0  e  .

SFX F Y 3
SFX F   0  in     er
SFX F   0  innen  er
SFX F   e  in     e

SFX j Y 1
SFX j   0  -/o  .

PFX U Y 1
PFX U   0  un  .
"""

DIC = """14
Tresor/ES
Kantine/N
Pförtner/FS
Wandfach/hS
Stück/o
fähig/U
Verbot/d
Zugang/Ej
Wolkenburg/S
Mittelberg/ES
Nordlicht/ES
Neuerung/N
Achim/NS
Gehäuse/N
"""


def _write(tmp_path: Path, extra: list[str] | None = None) -> tuple[Path, Path]:
    dic = tmp_path / "test.dic"
    aff = tmp_path / "test.aff"
    lines = DIC.splitlines() + [w + "/EN" for w in (extra or [])]
    dic.write_text("\n".join(lines) + "\n", encoding="utf-8")
    aff.write_text(AFF, encoding="utf-8")
    return dic, aff


def _words(tmp_path, extra=None) -> set[str]:
    dic, aff = _write(tmp_path, extra)
    words, _ = dewords.build_words(dic.read_text(encoding="utf-8"), dewords.parse_aff(aff.read_text(encoding="utf-8")))
    return words


# --------------------------------------------------------------------------- the affix expansion


def test_suffixes_prefixes_and_the_flags_that_change_a_stem():
    aff = dewords.parse_aff(AFF)
    assert aff.version == "20260101" and aff.needaffix == "h" and aff.onlyincompound == "o"
    assert dewords.expand("Tresor", "ES", aff) == {"Tresor", "Tresore", "Tresors"}
    assert dewords.expand("Pförtner", "FS", aff) == {"Pförtner", "Pförtnerin", "Pförtnerinnen", "Pförtners"}
    assert dewords.expand("fähig", "U", aff) == {"fähig", "unfähig"}   # expanded, but the list reads nouns only
    assert dewords.expand("Wandfach", "hS", aff) == {"Wandfachs"}       # needs an affix: no bare stem
    assert dewords.expand("Stück", "o", aff) == set()                    # a compound piece only
    assert dewords.expand("Verbot", "d", aff) == set()                   # forbidden
    assert dewords.expand("Zugang", "Ej", aff) == {"Zugang", "Zugange"}  # the hyphen piece lives in compounds only


def test_the_leak_guard_drops_names_and_name_shapes(tmp_path):
    words = _words(tmp_path)
    for w in ("tresor", "tresore", "kantine", "kantinen", "pförtnerin", "zugang", "gehäuse", "neuerung"):
        assert w in words, w
    assert "wolkenburg" not in words      # the shape of a proper name: the genitive alone
    assert "mittelberg" not in words and "mittelberge" not in words   # a surname or place tail (berg)
    assert "nordlicht" not in words       # a place head (Nord)
    assert "achim" not in words and "achims" not in words             # a first name of rules/first-names.txt
    assert "stück" not in words and "verbot" not in words and "wandfach" not in words
    assert "fähig" not in words and "unfähig" not in words           # no lower-case entry: nouns only


def test_a_common_surname_that_is_a_noun_stays_out(tmp_path):
    surnames = sorted(w.capitalize() for w in dewords.SURNAMES)
    words = _words(tmp_path, surnames)
    assert not (set(dewords.SURNAMES) & words)
    # an invented surname the dictionary carried as a noun would stay: the deny list is what keeps one out
    other = tmp_path / "other"
    other.mkdir()
    assert fx.SECOND_LAST.casefold() in _words(other, [fx.SECOND_LAST])


# --------------------------------------------------------------------------- the file


def test_build_writes_the_marker_header_and_mode_644_and_status_reads_it(tmp_path):
    dic, aff = _write(tmp_path)
    out = tmp_path / "rules-local" / "de-words.txt"
    path, n = dewords.build(dic, aff, out, today="2026-11-29")
    assert path == out and n > 5
    text = out.read_text(encoding="utf-8")
    assert text.startswith(dewords.MARKER + "\n")
    assert oct(out.stat().st_mode & 0o777) == "0o644"
    s = dewords.status(out)
    assert s == {"present": True, "path": str(out), "words": n, "built": "2026-11-29", "version": "20260101"}
    assert "tresor" in dewords.load(out) and len(dewords.load(out)) == n
    assert "%d words, built 2026-11-29" % n in dewords.status_line(out)


def test_a_missing_file_or_one_without_the_marker_gives_nothing(tmp_path, monkeypatch):
    assert dewords.load(tmp_path / "none.txt") == frozenset()
    assert dewords.status(tmp_path / "none.txt")["present"] is False
    plain = tmp_path / "plain.txt"
    plain.write_text("tresor\n", encoding="utf-8")
    assert dewords.load(plain) == frozenset() and not dewords.status(plain)["present"]
    monkeypatch.setenv(dewords.ENV, "")
    assert dewords.local_path() is None and dewords.load() == frozenset()
    monkeypatch.delenv(dewords.ENV)
    assert dewords.local_path() == dewords.LOCAL_FILE


def test_the_command_builds_and_reports(tmp_path, capsys):
    dic, aff = _write(tmp_path)
    out = tmp_path / "de-words.txt"
    assert dewords.main(["build-de-words", "--dic", str(dic), "--aff", str(aff), "--out", str(out)]) == 0
    assert "German words written" in capsys.readouterr().out
    assert dewords.main(["build-de-words", "--dic", str(tmp_path / "no.dic"), "--aff", str(aff),
                         "--out", str(out)]) == 1
    assert "hunspell-de-de" in capsys.readouterr().err


# --------------------------------------------------------------------------- the gate


def test_the_gate_refuses_the_local_file_inside_and_at_the_exit(tmp_path):
    dic, aff = _write(tmp_path)
    out = tmp_path / "words.txt"
    dewords.build(dic, aff, out)
    data = out.read_bytes()
    assert [f.cls for f in gate._scan_bytes("rules/words.txt", data, None)] == ["local-licence"]
    assert [f.cls for f in gate._inside_bytes("rules/words.txt", data)] == ["local-licence"]
    assert [f.cls for f in gate._inside_bytes("x/de-words.txt", b"tresor\n")] == ["local-licence"]
    assert "local-licence" in gate.INSIDE_KEPT and "local-licence" not in gate.EXIT_FREE
    assert gate._scan_bytes("rules/other.txt", b"tresor\n", None) == []
    ignored = subprocess.run(["git", "check-ignore", "-q", "rules/de-words.txt"], cwd=REPO)
    assert ignored.returncode == 0


# --------------------------------------------------------------------------- the wipe reads it


def _probe(env_value: str | None, code: str) -> dict:
    env = dict(os.environ)
    env.pop(dewords.ENV, None)
    if env_value is not None:
        env[dewords.ENV] = env_value
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


LEXICON_PROBE = """
import json
from awb.intake.wipe import lexicon as l
print(json.dumps({"local": len(l._GERMAN_LOCAL), "known": len(l._GERMAN_KNOWN), "hand": len(l._list("known-words-de.txt")),
                  "tresor": l._known_word("Tresor"), "person": l._person_known("Tresor"),
                  "dictionary": l._dictionary_word("Tresor"), "compound": l._noun_compound("Tresorkantine")}))
"""


def test_the_lexicon_reads_the_file_and_without_it_works_as_before(tmp_path):
    dic, aff = _write(tmp_path)
    out = tmp_path / "de-words.txt"
    dewords.build(dic, aff, out)
    on = _probe(str(out), LEXICON_PROBE)
    assert on["local"] > 5 and on["tresor"] and on["person"] and on["dictionary"] and on["compound"]
    for off in (_probe("", LEXICON_PROBE), _probe(str(tmp_path / "missing.txt"), LEXICON_PROBE)):
        assert off["local"] == 0 and off["known"] == off["hand"]
        assert not off["tresor"] and not off["dictionary"] and not off["compound"]


REGISTER_PROBE = """
import json, sys
from pathlib import Path
from calibration.redteam.wipe import harness
from tests import fixtures as fx
place, person = fx.PLACE_FORMS[0], fx.PERSON_FORMS[1]
def build(inbox):
    p = inbox / "notiz.txt"
    p.write_text("Ort: %s\\nVerantwortlich: Herr %s\\nDer %s meldet den Tresor.\\n" % (place, person, person),
                 encoding="utf-8")
    return p
case = {"id": "register-wins", "values": [place, person], "keep": ["Tresor"], "code": True, "build": build}
entry = harness.run_case(case, Path(sys.argv[1]))
rec = entry["run"]
print(json.dumps({"leaks": len(rec["leaks"]), "losses": len(rec["losses"]), "code": rec["code"],
                  "error": rec["error"]}))
"""


def test_a_registered_form_wins_over_the_local_list(tmp_path):
    out = tmp_path / "de-words.txt"
    forms = [fx.PLACE_FORMS[0].casefold(), fx.PERSON_FORMS[1].casefold(), "tresor"]
    out.write_text(dewords.MARKER + "\n# words: 3\n" + "\n".join(forms) + "\n", encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    code = REGISTER_PROBE.replace("sys.argv[1]", repr(str(work)))
    got = _probe(str(out), code)
    assert got == {"leaks": 0, "losses": 0, "code": True, "error": None}


# --------------------------------------------------------------------------- the console


def test_the_owner_status_carries_the_list_in_its_fixed_shape(tmp_path, monkeypatch):
    from awb import status_shape
    from awb.tcp import owner
    from awb.tcp.web import owner_actions

    dic, aff = _write(tmp_path)
    out = tmp_path / "de-words.txt"
    _, n = dewords.build(dic, aff, out, today="2026-11-29")
    monkeypatch.setenv(dewords.ENV, str(out))
    assert owner.de_words() == {"present": True, "words": n, "built": "2026-11-29"}
    status_shape.validate_extras({"de_words": owner.de_words()})
    monkeypatch.setenv(dewords.ENV, str(tmp_path / "missing.txt"))
    assert owner.de_words() == {"present": False, "words": 0, "built": None}
    status_shape.validate_extras({"de_words": owner.de_words()})
    page = (REPO / "awb" / "tcp" / "web" / "owner.html").read_text(encoding="utf-8")
    assert "s.de_words" in page and "German word list" in page
    assert "de_words" in Path(owner_actions.__file__).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- comparing two import runs

REPORT_A = """# Intake report

## Wiped

| token | rules that fired |
| --- | --- |
| [person] | label-person 3, title 1 |
| [name] | capital-run 9 |

## Kept as written

| reason | rule | candidates |
| --- | --- | --- |
| german-noun | capital-run | 2 |
"""

REPORT_B = """# Intake report

## Wiped

| token | rules that fired |
| --- | --- |
| [person] | label-person 3, title 1 |
| [name] | capital-run 2 |

## Kept as written

| reason | rule | candidates |
| --- | --- | --- |
| german-noun | capital-run | 8 |
| german-noun | label-person | 1 |
"""


def test_compare_counts_tokens_and_kept_words_per_rule(tmp_path, capsys):
    from awb import reportcompare as rc

    rows = rc.compare(REPORT_A, REPORT_B)
    assert rows == [("capital-run", 9, 2, 2, 8), ("label-person", 3, 3, 0, 1), ("title", 1, 1, 0, 0)]
    a, b = tmp_path / "a.md", tmp_path / "b.md"
    a.write_text(REPORT_A, encoding="utf-8")
    b.write_text(REPORT_B, encoding="utf-8")
    assert rc.main([str(a), str(b)]) == 0
    out = capsys.readouterr().out
    assert "| capital-run | 9 | 2 | -7 | 2 | 8 | +6 |" in out and "| total | 13 | 6 | -7 | 2 | 9 | +7 |" in out
    assert rc.main([str(a), str(tmp_path / "none.md")]) == 1
