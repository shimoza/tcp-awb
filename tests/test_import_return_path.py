"""B-133, dev asks 2026-12-11-tcp-bqxi-8 and -9 (the owner's word of 2026-12-11): the return path of a review round.

A project puts its own document, the owner edits it and sends it back through in/. The key service records every text
put on the owner's side (awb/putbase.py); the import finds the put an incoming file comes back from, shows only the
owner's changed or added lines to the name and secret checks, keeps every other line as the project wrote it, adds
no head to the copy and lists every wipe with its line against the put in the public report. A file that matches no
put takes the normal path.

Codes and the invented names of tests/fixtures.py only. The IAM action names are public words of the cloud's API.
"""
from __future__ import annotations

import datetime
import stat
from types import SimpleNamespace

import pytest

from awb import gate, inputcopy, intake, putbase
from awb.tcp import keys_exchange, xchg
from tests import fixtures as fx
from tests.test_bk1_put_keys import MemBucket

CODE = "tcp-q7m4"
IAM_ROW = "| `iam:credentials:createCredential` | ключ доступа |"
GUIDE = "\n".join([
    "# Руководство по ротации ключей",
    "",
    "Этот документ описывает ротацию ключей в проекте.",
    "",
    "| Действие | Зачем |",
    "| --- | --- |",
    IAM_ROW,
    "| `iam:tokens:assume` | роль |",
    "",
    "## Шаги",
    "",
    "1. Создать новый ключ.",
    "2. Проверить доступ.",
    "3. Удалить старый ключ.",
    "",
]) + "\n"


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(gate, "blocklist_files", lambda: [])
    monkeypatch.setattr(inputcopy, "put_copies", lambda *a, **k: {})


def _put(home, text: str, key: str = "2026-12/%s/src/guide-rotation-ru.md" % CODE, name: str = "guide-rotation.md"):
    body = home.vault / "tmp" / "put-body"
    body.parent.mkdir(parents=True, exist_ok=True)
    body.write_bytes(text.encode("utf-8"))
    assert putbase.record(home, CODE, key, name, body)
    body.unlink()


def _edited() -> str:
    return GUIDE.replace("2. Проверить доступ.", "2. Проверить доступ, контакт %s." % fx.CUSTOMER_FORMS[0]) \
        .replace("3. Удалить старый ключ.", "3. Удалить старый ключ.\n4. Сообщить в %s." % fx.CUSTOMER_FORMS[1])


def _run(home, tmp_path, text: str, name: str = "guide-rotation-ru (1).md", trusted: bool = True):
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home, trusted=trusted, project=CODE)
    (fid,) = res.states
    out = home.outbox / fx.CUSTOMER_CODE / ("%s.md" % fid)
    return res, fid, out.read_text(encoding="utf-8") if out.exists() else None


# --------------------------------------------------------------------------- the put record


def test_the_record_keeps_the_bytes_and_a_row_owner_only(home):
    _put(home, GUIDE)
    top = putbase.folder(home, CODE)
    (row,) = putbase.records(home, CODE)
    assert row["key"].endswith("guide-rotation-ru.md") and row["name"] == "guide-rotation.md"
    assert (top / ("%s.txt" % row["sha256"])).read_text(encoding="utf-8") == GUIDE
    assert stat.S_IMODE(top.stat().st_mode) == 0o700
    for f in top.iterdir():
        assert stat.S_IMODE(f.stat().st_mode) == 0o600, f.name


def test_a_binary_a_large_file_and_a_bad_code_get_no_record(home, tmp_path):
    binary = tmp_path / "picture.png"
    binary.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00binary")
    big = tmp_path / "dump.txt"
    big.write_bytes(b"a\n" * (putbase.MAX_BYTES // 2 + 1))
    text = tmp_path / "t.md"
    text.write_text("x\n", encoding="utf-8")
    assert not putbase.record(home, CODE, "k/picture.png", "picture.png", binary)
    assert not putbase.record(home, CODE, "k/dump.txt", "dump.txt", big)
    assert not putbase.record(home, "../escape", "k/t.md", "t.md", text)
    assert putbase.records(home, CODE) == []


def test_the_key_service_records_a_put_of_a_session(home, tmp_path, monkeypatch):
    monkeypatch.setattr(keys_exchange, "_now", lambda: datetime.datetime(2026, 12, 11, 9, 0, tzinfo=datetime.timezone.utc))
    c = MemBucket("awb-lab-eu-de")
    settings = dict(xchg.DEFAULTS, bucket_tenant="test-1", max_mb="1")
    ctx = keys_exchange.Context(settings, lambda alias: object(), lambda bucket, keys_: c, lambda: home,
                                lambda code: SimpleNamespace(code=code, customer="") if code == CODE else None,
                                lambda subject, message: None)
    up = tmp_path / "guide-rotation.md"
    up.write_text(GUIDE, encoding="utf-8")
    answer, _ = keys_exchange.serve_obs(ctx, {"method": "PUT", "project": CODE, "name": up.name, "lang": "ru"}, up)
    assert answer["ok"]
    (row,) = putbase.records(home, CODE)
    assert row["key"] == answer["key"] and row["name"] == up.name


# --------------------------------------------------------------------------- the match


def test_the_same_bytes_a_renamed_edit_and_an_unrelated_file(home):
    _put(home, GUIDE)
    same = putbase.find(home, CODE, "whatever.md", GUIDE.encode("utf-8"))
    assert same is not None and same.same
    edited = putbase.find(home, CODE, "guide-rotation-ru (1).md", _edited().encode("utf-8"))
    assert edited is not None and not edited.same and edited.text == GUIDE
    assert putbase.find(home, CODE, "notes.md", "# Протокол\n\nДругой текст совсем.\n".encode("utf-8")) is None
    assert putbase.find(home, "tcp-zz99", "guide-rotation-ru.md", GUIDE.encode("utf-8")) is None


def test_a_name_match_needs_half_the_lines_another_name_most_of_them(home):
    _put(home, GUIDE)
    lines = GUIDE.split("\n")
    # about two thirds of the lines kept
    half = "\n".join(lines[:10] + ["новая строка %d" % i for i in range(6)])
    assert putbase.find(home, CODE, "guide-rotation-ru-edited.md", half.encode("utf-8")) is not None
    assert putbase.find(home, CODE, "other-name.md", half.encode("utf-8")) is None


def test_the_copy_tails_of_a_name_are_no_part_of_its_stem():
    assert putbase.stem("2026-12/tcp-q7m4/src/guide-ru-2026-12-11-1015.md") == "guide-ru"
    assert putbase.stem("Guide-RU (2).md") == "guide-ru"
    assert putbase.stem("guide_ru-edited.md") == "guide-ru"


# --------------------------------------------------------------------------- the import of a returned file


def test_a_trusted_return_keeps_the_projects_lines_and_wipes_the_owners(home, tmp_path):
    _put(home, GUIDE)
    res, fid, copy = _run(home, tmp_path, _edited())
    assert copy is not None
    assert IAM_ROW in copy, "the IAM action name of the project's own row stays whole"
    assert copy.startswith("# Руководство по ротации ключей\n"), "no head before the first heading"
    assert "# %s" % fid not in copy
    assert fx.CUSTOMER_FORMS[0] not in copy and fx.CUSTOMER_FORMS[1] not in copy
    assert "контакт %s." % fx.CUSTOMER_CODE in copy and "4. Сообщить в %s." % fx.CUSTOMER_CODE in copy
    r = res.returned[fid]
    assert r["checked"] == 2 and r["kept"] == len(GUIDE.rstrip("\n").split("\n")) - 1
    assert [(w["line"], w["against"]) for w in r["wipes"]] == [(13, "base line 13"), (15, "added after base line 14")]


def test_the_public_report_lists_every_wipe_with_its_line(home, tmp_path):
    _put(home, GUIDE)
    res, fid, _ = _run(home, tmp_path, _edited())
    report = res.public_report.read_text(encoding="utf-8")
    assert "## Returned files" in report
    assert "| %s | 13 | base line 13 |" % fid in report
    assert "| %s | 15 | added after base line 14 |" % fid in report
    assert fx.CUSTOMER_FORMS[1] not in report


def test_the_same_bytes_come_back_whole(home, tmp_path):
    _put(home, GUIDE)
    res, fid, copy = _run(home, tmp_path, GUIDE, name="guide-rotation-ru.md")
    assert copy == GUIDE
    assert res.returned[fid]["same"] and res.returned[fid]["checked"] == 0 and res.returned[fid]["wipes"] == []


def test_wipe_mode_reads_only_the_owners_lines(home, tmp_path):
    project_line = "Пилот согласован с командой %s." % fx.CONTROL_UNREGISTERED
    base = GUIDE.replace("Этот документ описывает ротацию ключей в проекте.", project_line)
    _put(home, base)
    edited = base.replace("1. Создать новый ключ.", "1. Создать новый ключ, спросить %s." % fx.PERSON_FORMS[0])
    res, fid, copy = _run(home, tmp_path, edited, trusted=False)
    assert copy is not None and project_line in copy and IAM_ROW in copy
    assert fx.PERSON_FORMS[0] not in copy
    assert [w["line"] for w in res.returned[fid]["wipes"]] == [12]


def test_a_secret_the_owner_added_is_removed_and_listed(home, tmp_path):
    _put(home, GUIDE)
    secret = "pass" + "word" + " = " + "Hq7#vR2m" + "Xz9!pLw4"
    res, fid, copy = _run(home, tmp_path, GUIDE.replace("2. Проверить доступ.", "2. Проверить доступ.\n" + secret))
    assert copy is not None and "Hq7#vR2m" not in copy and IAM_ROW in copy
    (w,) = res.returned[fid]["wipes"]
    assert w["line"] == 14 and w["against"] == "added after base line 13"


def test_a_file_that_matches_no_put_takes_the_normal_path(home, tmp_path):
    _put(home, GUIDE)
    res, fid, copy = _run(home, tmp_path, "# Протокол встречи\n\nДругой текст совсем, %s.\n" % fx.CUSTOMER_FORMS[0],
                          name="meeting.md")
    assert copy.startswith("# %s\n" % fid) and res.returned == {}
    assert fx.CUSTOMER_FORMS[0] not in copy


def test_without_a_project_nothing_is_matched(home, tmp_path):
    _put(home, GUIDE)
    f = tmp_path / "guide-rotation-ru.md"
    f.write_text(GUIDE, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home, trusted=True)
    assert res.returned == {}
