"""Check tiers, fingerprints and a baseline (B-122, the owner's decision of 2026-12-10 and his word of 2026-12-11).

A registered name and a secret block everywhere; a heuristic class (a URL-shaped file name) warns in an internal
file of a project and blocks in deliverables/; a fingerprint of `awb check ignore` silences its own value only and is
refused for the register class; a short registered form glued into an identifier warns, in prose it blocks; a
picture and an office file are read by their metadata blocks, never their pixels; a refusal of a held picture names
the class and the place; the owner accepts a held picture by its hash with his word; the trusted import keeps a
name-shaped value under a key word with a warning. Every name here is an invented one of tests/fixtures.py.
"""
from __future__ import annotations

import hashlib
import io
import json
import struct
import types
import zlib
from pathlib import Path

import docx
import pytest

from awb import check, checktier, cleanlogs, gate, images
from awb.extract import media
from awb.extract import pdf as pdf_reader
from tests import fixtures as fx

CODE = "tcp-q7m4"
SHORT = fx.CUSTOMER_FORMS[2]            # the acronym, three letters
LONG = fx.CUSTOMER_FORMS[0]
FILE_NAME = "settings.prod.dev"         # a file name the url pattern reads as a host
OTHER_NAME = "deploy.backup.cloud"


def _secret_line() -> str:
    # built from pieces so that this file does not match the gate itself (as gate._selftest_cases does)
    return "db_pass" + "word = \"" + "t7Kq2Zp9" + "Lw4Rx8Vn3Bm6Yc" + "\"\n"


@pytest.fixture
def project(tmp_path) -> Path:
    root = tmp_path / "work" / CODE
    for sub in ("notes", "deliverables", "evidence"):
        (root / sub).mkdir(parents=True)
    (root / "SCOPE.md").write_text("# Scope\n", encoding="utf-8")
    return root


def _check(register_path, capsys, *files) -> tuple[int, list[dict], str]:
    code = check.main(["--register", str(register_path)] + [str(f) for f in files])
    out, err = capsys.readouterr()
    return code, [json.loads(line) for line in out.splitlines()], err


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


# --------------------------------------------------------------------------- tiers


def test_a_registered_name_blocks_in_notes_and_in_deliverables(project, register_path, capsys):
    for sub in ("notes", "deliverables"):
        f = _write(project / sub / "call.md", "call with %s about the landing zone\n" % LONG)
        code, records, _ = _check(register_path, capsys, f)
        assert code == 1, sub
        assert [r["cls"] for r in records] == ["name"] and "tier" not in records[0]


def test_a_secret_blocks_in_notes_and_in_deliverables(project, register_path, capsys, monkeypatch):
    monkeypatch.chdir(project)
    for sub in ("notes", "deliverables"):
        f = _write(project / sub / "setup.md", "the database\n" + _secret_line())
        assert gate.main(["--register", str(register_path), str(f)]) == 1, sub
        out = capsys.readouterr().out
        assert "secret" in out and "t7Kq2Zp9" not in out


def test_a_url_shaped_file_name_warns_in_notes_and_blocks_in_deliverables(project, register_path, capsys, tmp_path):
    text = "the old values are in %s, see there\n" % FILE_NAME
    note = _write(project / "notes" / "values.md", text)
    code, records, err = _check(register_path, capsys, note)
    assert code == 0
    assert records == [{"file": str(note), "start": records[0]["start"], "length": len(FILE_NAME), "cls": "url",
                        "tier": "warn"}]
    assert "warning" in err and FILE_NAME not in err
    for internal in ("STATE.md", "evidence/run.log"):
        f = _write(project / internal, text)
        assert _check(register_path, capsys, f)[0] == 0, internal
    deliverable = _write(project / "deliverables" / "design.md", text)
    code, records, _ = _check(register_path, capsys, deliverable)
    assert code == 1 and [r["cls"] for r in records] == ["url"] and "tier" not in records[0]
    outside = _write(tmp_path / "loose.md", text)
    assert _check(register_path, capsys, outside)[0] == 1


def test_a_fingerprint_silences_only_its_own_value(project, register_path, capsys):
    text = "first %s, then %s\n" % (FILE_NAME, OTHER_NAME)
    design = _write(project / "deliverables" / "design.md", text)
    code, records, _ = _check(register_path, capsys, design)
    assert code == 1 and len(records) == 2
    first = records[0]["start"]
    assert check.main(["ignore", "%s:%d" % (design, first), "--reason", "a config file of tcp-q7m4, no host",
                       "--register", str(register_path)]) == 0
    capsys.readouterr()
    code, records, _ = _check(register_path, capsys, design)
    assert code == 1 and [r["start"] for r in records] == [text.index(OTHER_NAME)]
    # the same value in another file is another fingerprint
    other = _write(project / "deliverables" / "other.md", "first %s\n" % FILE_NAME)
    assert _check(register_path, capsys, other)[0] == 1
    stored = (project / checktier.IGNORE_FILE).read_text(encoding="utf-8")
    assert FILE_NAME not in stored and "url" in stored and "a config file" in stored
    assert check.main(["ignore", "--list", str(project)]) == 0
    listed = capsys.readouterr().out
    assert "url" in listed and "a config file of tcp-q7m4" in listed and FILE_NAME not in listed


def test_ignore_is_refused_for_the_register_class(project, register_path, capsys):
    f = _write(project / "notes" / "call.md", "call with %s\n" % LONG)
    _, records, _ = _check(register_path, capsys, f)
    assert check.main(["ignore", "%s:%d" % (f, records[0]["start"]), "--reason", "known",
                       "--register", str(register_path)]) == 1
    err = capsys.readouterr().err
    assert "name" in err and "not ignorable" in err and LONG not in err
    assert not (project / checktier.IGNORE_FILE).exists()
    # a line written by hand for the name class is never read
    fp = checktier.fingerprint(CODE, "notes/call.md", "name", LONG)
    checktier.append_rows(project / checktier.IGNORE_FILE, [(fp, "name", "2026-12-11", "by hand")])
    assert _check(register_path, capsys, f)[0] == 1


def test_a_short_form_glued_into_an_identifier_warns_and_in_prose_blocks(project, register_path, capsys):
    glued = _write(project / "deliverables" / "main.tf", "name = \"%scloud_net\"\n" % SHORT)
    code, records, _ = _check(register_path, capsys, glued)
    assert code == 0
    assert [(r["cls"], r["tier"], r["reason"]) for r in records] == [("name", "warn", checktier.SHORT_REASON)]
    prose = _write(project / "deliverables" / "design.md", "the %s team runs it\n" % SHORT)
    code, records, _ = _check(register_path, capsys, prose)
    assert code == 1 and [r["cls"] for r in records] == ["name"]
    # a longer form is never weakened
    longer = _write(project / "deliverables" / "net.tf", "name = \"%scloud\"\n" % fx.CUSTOMER_FORMS[1])
    assert _check(register_path, capsys, longer)[0] == 1


def test_the_baseline_records_the_heuristic_findings_once(project, register_path, capsys):
    design = _write(project / "deliverables" / "design.md", "values in %s\n" % FILE_NAME)
    named = _write(project / "deliverables" / "names.md", "for %s\n" % LONG)
    assert check.main(["baseline", str(project), "--register", str(register_path)]) == 0
    out = capsys.readouterr().out
    assert "url 1" in out and FILE_NAME not in out
    assert _check(register_path, capsys, design)[0] == 0
    assert _check(register_path, capsys, named)[0] == 1
    rows = checktier.read_rows(project / checktier.IGNORE_FILE)
    assert {r["reason"] for r in rows} == {checktier.BASELINE_REASON} and {r["cls"] for r in rows} == {"url"}
    _write(project / "deliverables" / "later.md", "values in %s\n" % OTHER_NAME)
    assert check.main(["baseline", str(project), "--register", str(register_path)]) == 0
    assert "recorded already" in capsys.readouterr().out
    assert len(checktier.read_rows(project / checktier.IGNORE_FILE)) == 1


def test_the_gate_of_a_project_warns_for_a_heuristic_class_in_an_internal_file(project):
    note, deliverable = str(project / "notes" / "a.md"), str(project / "deliverables" / "a.md")
    findings = [gate.Finding(note, 3, "candidate-person"), gate.Finding(deliverable, 3, "candidate-person"),
                gate.Finding(note, 4, "name"), gate.Finding(note, 5, "secret")]
    block, warn = gate.project_tiers(findings)
    assert warn == [findings[0]] and block == findings[1:]


def test_the_owner_status_counts_the_ignores_per_project(project, home, monkeypatch):
    from awb import projects
    from awb.tcp import owner

    checktier.append_rows(project / checktier.IGNORE_FILE, [("a" * 64, "url", "2026-12-11", "r1"),
                                                            ("b" * 64, "ip", "2026-12-11", "r2")])
    row = types.SimpleNamespace(code=CODE, path=str(project), state="active")
    monkeypatch.setattr(projects, "load", lambda p: [row])
    assert owner.check_ignores(home) == [{"project": CODE, "count": 2}]
    assert checktier.status_line(home).startswith("check ignores: %s 2" % CODE)
    from awb import status_shape

    assert status_shape.check_ignores_ok(owner.check_ignores(home))


# --------------------------------------------------------------------------- binaries: what carries text


def _png(chunks) -> bytes:
    out = media.PNG_SIGNATURE
    for kind, body in chunks:
        out += struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    return out


IHDR = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)


def test_the_pixels_of_a_picture_in_an_office_file_are_no_text(tmp_path, register_path):
    noisy = _png([(b"IHDR", IHDR), (b"IDAT", b"\x00" * 9 + LONG.encode() + b"\x00" * 9), (b"IEND", b"")])
    d = docx.Document()
    d.add_paragraph("The landing zone plan of the invented test.")
    d.add_picture(io.BytesIO(noisy))
    d.save(str(tmp_path / "plan.docx"))
    assert [h for h in check.check_file(tmp_path / "plan.docx", register_path) if h["cls"] == "name"] == []
    tagged = _png([(b"IHDR", IHDR), (b"tEXt", b"Author\x00" + LONG.encode()), (b"IDAT", b"\x00"), (b"IEND", b"")])
    d = docx.Document()
    d.add_picture(io.BytesIO(tagged))
    d.save(str(tmp_path / "tagged.docx"))
    assert [h for h in check.check_file(tmp_path / "tagged.docx", register_path) if h["cls"] == "name"]


def test_carried_strings_read_the_metadata_of_a_gif_and_the_runs_of_an_unknown_binary():
    comment = LONG.encode()
    gif = (b"GIF89a\x01\x00\x01\x00\x00\x00\x00" + b"\x21\xfe" + bytes([len(comment)]) + comment + b"\x00"
           + b"\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00" + b"\x02" + b"\x02" + b"ZL" + b"\x00\x3b")
    strings, binary = media.carried_strings(gif)
    assert strings[0] == LONG and binary is False         # the strings of the comment, also read as UTF-16
    assert [place for place, _ in media.metadata_parts(gif)] == ["comment extension 1"]
    strings, binary = media.carried_strings(b"BM\x00\x00" + b"some text run" + b"\x00")
    assert strings[0] == "some text run" and binary is True


def test_a_pdf_reads_no_strings_from_an_image_stream(tmp_path):
    literal = b"BT (" + LONG.encode() + b") Tj ET"
    image = zlib.compress(literal)
    page = zlib.compress(b"BT (stage two) Tj ET")
    data = (b"%PDF-1.4\n1 0 obj\n<< /Type /XObject /Subtype /Image /Filter /FlateDecode /Length "
            + str(len(image)).encode() + b" >>\nstream\n" + image + b"\nendstream\nendobj\n"
            + b"2 0 obj\n<< /Filter /FlateDecode /Length " + str(len(page)).encode() + b" >>\nstream\n" + page
            + b"\nendstream\nendobj\n%%EOF\n")
    (tmp_path / "plan.pdf").write_bytes(data)
    found = pdf_reader.raw_strings(tmp_path / "plan.pdf")
    assert "stage two" in found and LONG not in found


# --------------------------------------------------------------------------- held pictures


def _hold(home, tmp_path, file_id: str, name: str, data: bytes, kind: str = "image") -> None:
    (tmp_path / name).write_bytes(data)
    images.hold(home, fx.CUSTOMER_CODE, file_id, tmp_path / name, kind)


def _gif(comment: bytes, pixel: bytes = b"ZL") -> bytes:
    """A GIF of one pixel with a comment extension (the scrub of a release keeps a GIF as it is)."""
    return (b"GIF89a\x01\x00\x01\x00\x00\x00\x00" + b"\x21\xfe" + bytes([len(comment)]) + comment + b"\x00"
            + b"\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00" + b"\x02" + bytes([len(pixel)]) + pixel + b"\x00\x3b")


def test_a_refusal_of_a_picture_names_the_class_and_the_place_without_the_value(home, tmp_path):
    _hold(home, tmp_path, "g01", "logo.gif", _gif(b"made by " + LONG.encode()))
    with pytest.raises(images.ImageError) as err:
        images.release(home, fx.CUSTOMER_CODE, "g01", [1])
    text = str(err.value)
    assert "class name" in text and "picture 1" in text and "comment extension 1" in text
    assert LONG not in text and fx.CUSTOMER_CODE not in text


def test_a_short_form_in_the_runs_of_an_unknown_binary_warns_and_a_long_one_holds(home, tmp_path):
    noise = b"BM\x00\x00\x00\x00 " + SHORT.encode() + b"cloud \x00\x00 run of noise\x00"
    _hold(home, tmp_path, "g02", "plan.bmp", noise)
    assert [f.name for f in images.release(home, fx.CUSTOMER_CODE, "g02", [1])] == ["g02-img-001.bmp"]
    assert images.WARNINGS and SHORT not in images.WARNINGS[0] and "binary run" in images.WARNINGS[0]
    _hold(home, tmp_path, "g03", "logo.bmp", b"BM\x00\x00\x00\x00 " + LONG.encode() + b" \x00\x00")
    with pytest.raises(images.ImageError, match="binary run"):
        images.release(home, fx.CUSTOMER_CODE, "g03", [1])


def test_the_owner_accepts_a_held_picture_by_its_hash_with_his_word(home, tmp_path, capsys):
    tagged = _gif(b"made by " + LONG.encode())
    _hold(home, tmp_path, "g04", "logo.gif", tagged)
    assert check.main(["ignore", "--picture", fx.CUSTOMER_CODE, "g04", "1", "--reason", "our own diagram"]) == 1
    assert "--owner-word" in capsys.readouterr().err
    with pytest.raises(images.ImageError):
        images.release(home, fx.CUSTOMER_CODE, "g04", [1])
    assert check.main(["ignore", "--picture", fx.CUSTOMER_CODE, "g04", "1", "--reason", "our own diagram",
                       "--owner-word", "release it, the author field is mine"]) == 0
    capsys.readouterr()
    assert [f.name for f in images.release(home, fx.CUSTOMER_CODE, "g04", [1])] == ["g04-img-001.gif"]
    stored = images.ignore_path(home, fx.CUSTOMER_CODE).read_text(encoding="utf-8")
    assert LONG not in stored and hashlib.sha256(tagged).hexdigest() not in stored
    # another picture with the same name in it is not accepted by that hash
    _hold(home, tmp_path, "g05", "other.gif", _gif(b"made by " + LONG.encode(), b"QV"))
    with pytest.raises(images.ImageError):
        images.release(home, fx.CUSTOMER_CODE, "g05", [1])


# --------------------------------------------------------------------------- the trusted import


def test_the_trusted_wipe_keeps_a_name_shaped_value_and_counts_it():
    from collections import Counter

    text = 'secret = "kms_master_key_name"\n' + _secret_line()
    wiped = Counter()
    with cleanlogs.keeping_name_shapes():
        out = cleanlogs.wipe_secrets(text, wiped)
    assert 'secret = "kms_master_key_name"' in out and "t7Kq2Zp9" not in out
    assert wiped["secret-shape"] == 1 and wiped["secret"] == 1
    # outside the trusted import (awb clean, the full intake) the wipe is as before
    assert "kms_master_key_name" not in cleanlogs.wipe_secrets(text, Counter())
