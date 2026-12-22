"""F4 of the leak analysis of 2026-12-22 (awb/backscan.py): `awb register add` looks back for the new forms in what is
public, in the knowledge base, in the shared layer and in the open projects. Every name is invented (tests/fixtures.py), the
vault is a temporary one."""
from __future__ import annotations

import json
import os

import pytest

from awb import backscan, cli, projects, register
from tests import fixtures as fx

CODE = "PART-KX2B"
FORM = fx.LAB_ACRONYM
TEXT = "A server renamed to %s answers 200" % fx.LAB_SERVER
CLEAN = "A server renamed to NAME-WITH-HYPHENS answers 200"


def add_form(capsys, *forms: str) -> tuple[int, str, str]:
    capsys.readouterr()
    code = cli.main(["register", "add", CODE, "PART", *(forms or (FORM,))])
    out = capsys.readouterr()
    assert out.out.startswith("added ") and out.out.count("\n") == 1     # the answer of the command stays as it was
    return code, out.err, out.out


def stored(home) -> list[str]:
    return [e.form for e in register.load(home.register) if e.code == CODE]


def put(path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def places(home, monkeypatch):
    """A release, a knowledge base, a shared layer, an open and a closed project, all without the name."""
    monkeypatch.setattr("awb.vault.in_assistant_session", lambda *a, **k: False)
    data = home.shared / "datasets"
    put(data / "RELEASED.jsonl", json.dumps({"id": "KB-AB2C", "statement": CLEAN}) + "\n")
    put(data / "RELEASED-CHANGES.jsonl", json.dumps({"releases": ["2026-10-08"], "since": "2026-10-01"}) + "\n")
    put(data / "tcp-facts-2026-10-08" / "facts.md", CLEAN)
    put(home.kb / "entries" / "KB-AB2C.md", CLEAN)
    put(home.shared / "ledger" / "2026-10.jsonl", "{}\n")
    for code in ("tcp-q7m4", "tcp-r6tj"):
        put(home.projects_root / code / "STATE.md", "# State\n")
    home.projects_register.write_text(
        "code\tkind\tcustomer\tplatform\tpath\tmemory_key\tstate\tcreated\n" + "".join(
            "%s\tlab\tnone\ttcp\t%s\t%s\t%s\t2026-10-01\n" % (c, home.projects_root / c, projects.memory_key(home.projects_root / c), state)
            for c, state in (("tcp-q7m4", "active"), ("tcp-r6tj", "closed"))))
    return home


def test_a_form_that_stands_nowhere_gives_one_line(places, capsys):
    code, out, _ = add_form(capsys)
    assert code == 0 and stored(places) == [FORM]
    said = [x for x in out.splitlines() if x.startswith("look back:")]
    assert said == ["look back: the new forms stand in none of 7 files"] and "not read" not in out


def test_every_place_is_named_the_public_one_first_and_the_name_never(places, capsys):
    data = places.shared / "datasets"
    put(data / "RELEASED.jsonl", json.dumps({"id": "KB-AB2C", "statement": CLEAN}) + "\n"
        + json.dumps({"id": "KB-WR2X", "statement": TEXT}) + "\n")
    put(data / "tcp-facts-2026-10-08" / "facts.md", "x\n" + TEXT + " (KB-WR2X, V3 live)\n")
    put(places.kb / "entries" / "KB-WR2X.md", "id: KB-WR2X\n---\n" + TEXT + "\n")
    put(places.shared / "ledger" / "2026-10.jsonl", json.dumps({"what": TEXT}) + "\n")
    put(places.projects_root / "tcp-q7m4" / "notes" / "a.md", TEXT)
    put(places.projects_root / "tcp-r6tj" / "notes" / "a.md", TEXT)            # a closed project is no open one
    code, out, err = add_form(capsys)
    assert code == 0 and stored(places) == [FORM]
    order = [out.index(x) for x in (
        "PUBLIC, the released dataset:", "RELEASED.jsonl: in the text, line 2 (KB-WR2X)",
        "tcp-facts-2026-10-08/facts.md: in the text, line 2 (KB-WR2X)", "the knowledge base:",
        "entries/KB-WR2X.md: in the text, line 3 (KB-WR2X)", "the shared layer:",
        "ledger/2026-10.jsonl: in the text, line 1", "the open project folders:", "tcp-q7m4/notes/a.md: in the text, line 1")]
    assert order == sorted(order) and "already stand in 5 places" in out
    assert "tcp-r6tj" not in out and FORM.lower() not in (out + err).lower()


def test_only_the_new_forms_are_searched(places, capsys):
    put(places.kb / "entries" / "KB-WR2X.md", "a form the register knows already: %s\n" % fx.CUSTOMER_FORMS[0])
    assert "stand in none" in add_form(capsys)[1]


def test_a_file_name_with_the_name_is_shown_without_it(places, capsys):
    put(places.projects_root / "tcp-q7m4" / "evidence" / (fx.LAB_SERVER + ".log"), "nothing\n")
    out = add_form(capsys)[1]
    assert "tcp-q7m4/evidence/[name]-Summit-Test.log: in the file name" in out and FORM.lower() not in out.lower()


def test_a_name_with_an_umlaut_in_an_escaped_json_file_is_found(places, capsys):
    form = "Qvb" + chr(0xFC) + "rth"
    put(places.shared / "datasets" / "RELEASED.jsonl", json.dumps({"id": "KB-WR2X", "statement": "host of " + form}) + "\n")
    out = add_form(capsys, form)[1]
    assert "RELEASED.jsonl: in the text, line 1 (KB-WR2X)" in out and form.lower() not in out.lower()


@pytest.mark.parametrize("text", ["Q.V.B.", "QVB01", "backupqvb", "Qvb<b>zw</b>k", "Q-V-B-Z-W-K", "srvQVB", "the_qvb_host"])
def test_the_fast_check_loses_no_shape_the_matcher_finds(text):
    forms = backscan.Forms([register.Entry(CODE, "PART", f, fx.TODAY, "active") for f in (FORM, FORM + "zwk")])
    assert forms._matcher.find(text) and forms.starts(text)
    assert forms.starts("a plain text about a listener") == []


def test_a_place_that_cannot_be_read_is_named_and_the_form_is_stored(places, capsys, monkeypatch):
    (places.shared / "datasets" / "RELEASED.jsonl").unlink()
    put(places.shared / "ledger" / "closed.md", TEXT)
    monkeypatch.setattr(backscan, "MAX_FILE", 60)
    put(places.shared / "ledger" / "large.md", "x" * 70)
    put(places.projects_root / "tcp-q7m4" / "a.bin", "\0\1")
    real = os.open

    def refuse(path, *a, **k):
        if str(path).endswith("closed.md"):
            raise PermissionError(13, "no")
        return real(path, *a, **k)

    monkeypatch.setattr(backscan.os, "open", refuse)
    code, out, _ = add_form(capsys)
    assert code == 0 and stored(places) == [FORM]
    assert "not read, PUBLIC, the released dataset: RELEASED.jsonl (not on this machine)" in out
    assert "ledger/closed.md (cannot be read)" in out and "ledger/large.md (over 0 MB)" in out
    assert "not searched: 1 binary files" in out


def test_many_closed_files_are_counted_per_folder_and_empty_marks_left_out(places, capsys, monkeypatch):
    notes = places.projects_root / "tcp-q7m4" / "notes"
    for n in range(5):
        put(notes / "side" / ("%d.md" % n), "x")
    put(notes / "side" / ".seen", "")
    real = backscan._read

    def refuse(path):
        if "/side/" in path:
            raise PermissionError(13, "no")
        return real(path)

    monkeypatch.setattr(backscan, "_read", refuse)
    out = add_form(capsys)[1]
    assert "not read, the open project folders: 5 files or folders (cannot be read by you), in tcp-q7m4/notes 5" in out


def test_a_slow_search_ends_at_its_limit_and_says_what_is_left(places, capsys, monkeypatch):
    monkeypatch.setattr(backscan, "TIME_LIMIT", -1.0)
    code, out, _ = add_form(capsys)
    assert code == 0 and stored(places) == [FORM]
    for title in ("PUBLIC, the released dataset: the rest", "the knowledge base: all of it",
                  "the shared layer: all of it", "the open project folders: all of it"):
        assert "not read, %s (the time limit" % title in out


@pytest.mark.parametrize("err, said", [(RuntimeError("about " + FORM), "it failed (RuntimeError)"),
                                       (KeyboardInterrupt(), "stopped by you")])
def test_a_search_that_breaks_never_loses_the_registration(places, capsys, monkeypatch, err, said):
    def broken(*a, **k):
        assert stored(places) == [FORM]                     # the name is stored before the search starts
        raise err

    monkeypatch.setattr(backscan, "scan", broken)
    code, out, text = add_form(capsys)
    assert code == 0 and stored(places) == [FORM] and said in out and FORM not in out + text


def test_ctrl_c_in_the_middle_keeps_what_was_found(places, capsys, monkeypatch):
    put(places.shared / "datasets" / "RELEASED.jsonl", json.dumps({"id": "KB-WR2X", "statement": TEXT}) + "\n")
    real = backscan._Scan.tree

    def tree(self, place, *a, **k):
        if place == backscan.KNOWLEDGE:
            raise KeyboardInterrupt
        return real(self, place, *a, **k)

    monkeypatch.setattr(backscan._Scan, "tree", tree)
    code, out, _ = add_form(capsys)
    assert code == 0 and "RELEASED.jsonl: in the text, line 1 (KB-WR2X)" in out
    assert "not read, the knowledge base: the rest (stopped by you)" in out
