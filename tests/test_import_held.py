"""A failed import a redo cannot bring is held for development, never a redo step of the owner (2026-12-06).

tcp-7c7b: 21 files failed the same way after a redo (16 without a reader, 3 empty, 2 images without a text layer),
and the board asked the owner for the same redo again under the new stamp. A file in a state without a reader
(importfail.NO_READER_STATES), or one whose redo failed the same way, moves from the owner's redo step to the line
"imports held:" with a development step; a transient failure still asks for its redo. Every row is invented."""
from __future__ import annotations

import time

from awb import importfail, ownerwait, status_shape, statusstep
from awb.tcp import board, owner
from awb.tcp.web import owner_actions
from tests.test_import import project  # noqa: F401  (fixture)


def _log(home, project, rows) -> None:
    box = home.outbox / project.customer
    box.mkdir(parents=True, exist_ok=True)
    (box / importfail.LOG_NAME).write_text("".join(
        "| %s | %s | %s | %s | %s | no | vault |\n" % (stamp, project.code, fid, kind, state)
        for stamp, fid, kind, state in rows), encoding="utf-8")


def _stamps():
    now = time.time()
    return (time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now - 120)),
            time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now - 60)))


def test_a_file_without_a_reader_is_held_for_development_and_no_redo_is_asked(home, project):
    first, _ = _stamps()
    _log(home, project, [(first, "F-ABCD", "unknown", "unsupported"), (first, "F-ABCE", "image", "unreadable")])
    rows = importfail.all_open(home)
    assert [r["redo"] for r in rows] == [False, False]
    assert board.imports_line(home) == "" and ownerwait.import_failed_items(home) == []
    held = board.imports_held_line(home)
    # spec change 2026-12-08 (tcp-7c7b): an image without a text layer is the owner's review of the original, no
    # longer held for development (tests/test_intake_no_text.py)
    assert held == ("imports held: 1 file(s) a redo does not bring (unsupported 1), originals in the "
                    "vault: %s F-ABCD" % project.code)
    assert [who for who, _ in statusstep.of(held)] == [statusstep.DEVELOPMENT]
    assert owner.import_failed(home) == []
    assert [r["file"] for r in owner.import_held(home)] == ["F-ABCD"]


def test_a_failure_a_redo_repeated_is_held_and_a_first_failure_still_asks_for_its_redo(home, project):
    first, second = _stamps()
    _log(home, project, [(first, "F-ABCD", "pdf", "failed"), (second, "F-ABCD", "pdf", "failed"),
                         (second, "F-ABCF", "pdf", "failed")])
    by_file = {r["file"]: r for r in importfail.all_open(home)}
    assert by_file["F-ABCD"]["redo"] is False and by_file["F-ABCF"]["redo"] is True
    line = board.imports_line(home)
    assert line == "imports: 1 file(s) failed, originals in the vault: %s %s F-ABCF" % (project.code, second)
    assert statusstep.of(line) == [(statusstep.OWNER, "awb import %s --redo %s" % (project.code, second))]
    (item,) = ownerwait.import_failed_items(home)
    assert "F-ABCF" in item.text and "F-ABCD" not in item.text
    assert "F-ABCD" in board.imports_held_line(home)


def test_the_console_carries_the_held_files_in_their_own_checked_field(home, project):
    first, _ = _stamps()
    _log(home, project, [(first, "F-ABCD", "unknown", "unsupported")])
    held = owner.import_held(home)
    status_shape.validate_extras({"import_held": held})
    try:
        status_shape.validate_extras({"import_held": [dict(held[0], file="a name")]})
    except status_shape.StatusError:
        pass
    else:
        raise AssertionError("a row out of its shape passed")
    status = {"written": "2026-12-06T15:00:00Z", "vault": {}, "keys": {}, "deployed": {}, "page": {},
              "import_held": held}
    assert owner_actions.answer("/api/owner/state", status, 0.0)[1]["import_held"] == held
    page = (owner_actions.__file__.rsplit("/", 1)[0] + "/owner.html")
    assert "s.import_held" in open(page, encoding="utf-8").read()


def test_an_unknown_format_names_its_suffix_and_never_a_longer_word(tmp_path):
    from awb import extract

    blob = bytes(range(256)) * 4
    short = tmp_path / "plan.dwg"
    short.write_bytes(blob)
    long = tmp_path / "plan.abcdefgh"
    long.write_bytes(blob)
    assert extract.extract(short).notes == ["unknown format, no reader (.dwg)"]
    assert extract.extract(long).notes == ["unknown format, no reader"]
