"""Fonts, empty files, images and binary base64 blocks after the redo of tcp-7c7b (2026-12-08).

The redo of one import left 27 files without a copy: 16 web fonts (no reader), 3 empty files and 2 images without a
text layer, all held for development, and 6 text files whose base64 picture gave random printable strings that the
final check read as unknown words. A font and an empty file now hold "no text" (final, no failure), an image stays
"unreadable" for the owner's review but leaves the line for development, and a larger base64 block that decodes to
binary is a placeholder in the copy. Every name comes from tests/fixtures.py."""
from __future__ import annotations

import base64
import re
import struct
import time
import zlib

from awb import extract, importfail, intake, report
from awb.extract import text as text_mod
from tests import fixtures as fx
from tests.test_import import project  # noqa: F401  (fixture)

PERSON = fx.PERSON_FORMS[0]
SURNAME = fx.PERSON_FORMS[1]


def _png(width: int = 24) -> bytes:
    """A valid grey PNG with noisy rows, so that its base64 is long and its bytes look random."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    rows = b"".join(b"\x00" + bytes((x * 37 + y * 91) % 256 for x in range(width)) for y in range(width))
    ihdr = struct.pack(">IIBBBBB", width, width, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def _wrapped(raw: bytes) -> str:
    b64 = base64.b64encode(raw).decode("ascii")
    return "\n".join(b64[i:i + 76] for i in range(0, len(b64), 76))


# --------------------------------------------------------------------------- fonts and empty files


def test_fonts_by_magic_and_by_suffix_are_kind_font_with_nothing_to_read(tmp_path):
    tables = b"\x00\x0c\x00\x80\x00\x03\x00\x40" + b"cmap" + b"\x00" * 40
    samples = {
        "a.woff": b"wOFF\x00\x01\x00\x00" + b"\x00" * 64,
        "b.woff2": b"wOF2\x00\x01\x00\x00" + b"\x00" * 64,
        "c.otf": b"OTTO" + tables,
        "d.ttf": b"\x00\x01\x00\x00" + tables,
        "e.bin": b"wOF2" + bytes(range(200)),         # the magic wins over the suffix
        "f.eot": b"\x10\x02\x00\x00" + bytes(range(1, 30)) + b"LP" + bytes(range(200)),   # eot: suffix only
    }
    for name, data in samples.items():
        path = tmp_path / name
        path.write_bytes(data)
        assert extract.sniff(path) == "font", name
        ex = extract.extract(path)
        assert (ex.kind, ex.state, ex.notes) == ("font", extract.NO_TEXT, [extract.FONT_NOTE]), name
        assert ex.text == "" and ex.detect_text == ""
    # a text file named like a font stays text, and a binary that only starts with 00 01 00 00 is no font
    named = tmp_path / "notes.ttf"
    named.write_text("plan for %s\n" % fx.CONTROL_UNREGISTERED, encoding="utf-8")
    assert extract.sniff(named) == "text"
    blob = tmp_path / "data.bin"
    blob.write_bytes(b"\x00\x01\x00\x00" + bytes(range(1, 32)) * 8)
    assert extract.sniff(blob) == "unknown"


def test_an_empty_file_holds_no_text_and_says_so(tmp_path):
    path = tmp_path / "empty.txt"
    path.write_bytes(b"")
    ex = extract.extract(path)
    assert (ex.state, ex.notes, ex.text) == (extract.NO_TEXT, [extract.EMPTY_NOTE], "")


# --------------------------------------------------------------------------- the intake log and the board


def _log(home, project, rows) -> None:
    box = home.outbox / project.customer
    box.mkdir(parents=True, exist_ok=True)
    (box / importfail.LOG_NAME).write_text("".join(
        "| %s | %s | %s | %s | %s | no | vault |\n" % (stamp, project.code, fid, kind, state)
        for stamp, fid, kind, state in rows), encoding="utf-8")


def test_no_text_is_no_failure_and_an_image_is_for_review_not_for_development(home, project):
    stamp = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(time.time() - 60))
    _log(home, project, [(stamp, "F-ABCD", "font", "no text"), (stamp, "F-ABCE", "text", "no text"),
                         (stamp, "F-ABCF", "image", "unreadable"), (stamp, "F-ABCG", "unknown", "unsupported")])
    assert not importfail.is_failure("no text", "no", "vault")
    rows = importfail.all_open(home)
    assert [r["file"] for r in rows] == ["F-ABCF", "F-ABCG"]
    assert importfail.redo_rows(rows) == []
    assert [r["file"] for r in importfail.held_rows(rows)] == ["F-ABCG"]
    assert [r["file"] for r in importfail.review_rows(rows)] == ["F-ABCF"]
    held = importfail.held_line(rows)
    assert held.startswith("imports held: 1 file(s) a redo does not bring (unsupported 1)")
    assert "F-ABCF" not in held and "F-ABCD" not in held and "F-ABCE" not in held
    assert [r["file"] for r in importfail.console_held(home)] == ["F-ABCG"]
    assert importfail.console_rows(home) == []
    lines = importfail.lines(rows)
    assert any("F-ABCF" in line and "review the original" in line for line in lines)
    assert not any("F-ABCD" in line or "F-ABCE" in line for line in lines)


def test_an_intake_of_a_font_an_empty_file_and_an_image_keeps_each_state_visible(home):
    inbox = home.inbox
    (inbox / "brand.woff2").write_bytes(b"wOF2\x00\x01\x00\x00" + bytes(range(256)))
    (inbox / "leer.txt").write_bytes(b"")
    (inbox / "scan.png").write_bytes(_png())
    (inbox / "notes.txt").write_text("Plan of %s for the migration.\n" % PERSON, encoding="utf-8")
    res = intake.run(sorted(inbox.iterdir()), "new", home)
    public = res.public_report.read_text(encoding="utf-8")
    fx.assert_no_fixture_name(public, "the public report")
    kinds = dict(re.findall(r"^\| (F-[A-Z2-7]{4}) \| (\w+) \| ", public, re.M))
    by_kind = {k: fid for fid, k in kinds.items()}
    assert res.states[by_kind["font"]] == "no text"
    assert re.search(r"^\| %s \| font \| no text \| .*font, no text to read" % by_kind["font"], public, re.M)
    assert res.states[by_kind["image"]] == "unreadable"
    assert "review the original in the vault: %s." % by_kind["image"] in public
    blank = [fid for fid, state in res.states.items() if state == "no text"]
    assert len(blank) == 2
    assert "No text to read (a font or an empty file), no copy needed: %s." % ", ".join(blank) in public
    log = {r["file"]: r for r in importfail.read(home, res.customer)}
    assert log[by_kind["font"]]["kind"] == "font" and log[by_kind["font"]]["state"] == "no text"
    assert all(log[fid]["state"] == "no text" for fid in blank)
    assert [r["file"] for r in importfail.all_open(home)] == [by_kind["image"]]
    assert importfail.held_line(importfail.all_open(home)) == ""


def test_the_public_report_names_files_with_no_text():
    run = report.Run(date="2026-12-08", time="10:00:00", customer=fx.CUSTOMER_CODE, new_customer=False)
    run.files.append(report.FileRecord(file_id="F-ABCD", original_name="x", kind="font", state="no text"))
    assert "No text to read (a font or an empty file), no copy needed: F-ABCD." in report.render_public(run)


# --------------------------------------------------------------------------- binary base64 blocks


def test_a_binary_base64_block_is_a_placeholder_and_a_short_one_stays():
    raw = _png()
    out, n, binary = text_mod.expand_encoded("picture:\n%s\nend\n" % _wrapped(raw))
    assert (n, binary) == (0, 1)
    assert out == "picture:\n%s\nend\n" % (text_mod.BINARY_PLACEHOLDER % len(raw))
    token = base64.b64encode(bytes(range(200, 248))).decode("ascii")   # 48 bytes inline: a key, kept
    assert text_mod.expand_encoded("key %s\n" % token) == ("key %s\n" % token, 0, 0)
    # a text block is still replaced by its text
    told = base64.b64encode(("Note of %s" % SURNAME).encode()).decode("ascii")
    assert text_mod.expand_base64_blocks("x %s\n" % told)[0] == "x [decoded base64: Note of %s]\n" % SURNAME


def test_a_mail_text_with_a_base64_picture_is_copied_with_the_placeholder_and_the_names_wiped(home):
    raw = _png(40)
    hidden = "Minutes by %s of %s.\n" % (PERSON, fx.CUSTOMER_FORMS[1])
    text = ("Hello,\n\n%s sends the network plan below.\n\nAttachment plan.png:\n\n%s\n\n"
            "Attachment minutes.txt:\n\n%s\n\nRegards\n" % (PERSON, _wrapped(raw), _wrapped(hidden.encode())))
    (home.inbox / "mail.txt").write_text(text, encoding="utf-8")
    res = intake.run([home.inbox / "mail.txt"], "new", home)
    (fid, state), = res.states.items()
    assert state == "ok", res.public_report.read_text(encoding="utf-8")
    (out,) = res.outputs
    copy = out.read_text(encoding="utf-8")
    assert text_mod.BINARY_PLACEHOLDER % len(raw) in copy
    assert _wrapped(raw).splitlines()[0] not in copy and _wrapped(hidden.encode()).splitlines()[0] not in copy
    # the name in the prose and the name inside the decoded text block are both wiped
    fx.assert_no_fixture_name(copy, "the copy")
    assert "[decoded base64: Minutes by %s of %s.]" % (fx.PERSON_CODE, fx.CUSTOMER_CODE) in copy
    assert "%s sends the network plan" % fx.PERSON_CODE in copy


def test_a_binary_base64_block_in_a_data_literal_of_code_stays_and_the_literal_stays_data(home):
    # the redo 2026-12-08-120333 of tcp-7c7b: six Python files failed with "final check failed (unknown 1)". A data
    # literal is wiped without the candidate rules (a key, a token: awb/extract/text.py literal_pieces); the
    # placeholder of a larger binary block reads as words, so the copy held a prose literal and the final check ran
    # the candidate rules on what the wipe had read as data. A data literal now keeps its binary block as written.
    raw = bytes((x * 151 + 89) % 256 for x in range(150))
    blob = base64.b64encode(raw).decode("ascii")
    assert text_mod.expand_encoded(blob)[2] == 1              # large enough for a placeholder in prose
    word = fx.MEETING_LASTS[7]
    source = 'import os\n\nHEADER = "Owner:%s;%s"\n\n\ndef note():\n    """Plan of %s."""\n    return HEADER\n' % (
        word, blob, PERSON)
    (home.inbox / "accounts.py").write_text(source, encoding="utf-8")
    res = intake.run([home.inbox / "accounts.py"], "new", home)
    (fid, state), = res.states.items()
    assert state == "ok", res.public_report.read_text(encoding="utf-8")
    (out,) = res.outputs
    copy = out.read_text(encoding="utf-8")
    assert 'HEADER = "Owner:%s;%s"' % (word, blob) in copy    # the data literal as written, the file still runs
    assert text_mod.BINARY_PLACEHOLDER % len(raw) not in copy
    fx.assert_no_fixture_name(copy, "the copy")
    assert '"""Plan of %s."""' % fx.PERSON_CODE in copy
