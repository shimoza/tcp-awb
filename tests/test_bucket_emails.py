"""emails/ beside in/ in every project folder (the owner's word of 2026-12-11).

The folder holds the project's correspondence: what the owner asks and the mail of customers or partners. It is
material before the intake as in/ is: spawn, `awb bucket folder` and `sync` make its folder mark, `awb import CODE`
and the exchange's take find its files beside those of in/, run them through the same intake and keep the folder in
what they report, and no session reads a file of it raw. The layout grows by emails/ and no other folder. Every name
is an invented fixture name of tests/fixtures.py.
"""
from __future__ import annotations

import itertools
from pathlib import Path

import pytest

import awb
from awb import bucket, bucket_layout, cli, filesplan, importcmd, projects
from awb.tcp import keys, keys_exchange
from tests import fixtures as fx
from tests.obs_fake import FakeOBS
from tests.test_project_folder import GOAL, MONTH, buckets, quiet, svc  # noqa: F401  (the fixtures of the key service)

ROOT = Path(awb.__file__).resolve().parent.parent
FIRST, LAST = fx.PLANTED_PERSON.split()
_SERIAL = itertools.count(1)


def _mail() -> bytes:
    return ("Subject: Angebot zur landing zone\n\nHallo, Herr %s von der %s fragt nach dem Angebot. Mail %d.\n"
            % (fx.PLANTED_PERSON, fx.PLANTED_CANDIDATE, next(_SERIAL))).encode("utf-8")


# --------------------------------------------------------------------------- the layout


def test_the_layout_names_emails_beside_in_and_no_other_folder():
    assert bucket_layout.EMAILS == "emails/"
    assert bucket_layout.ORIGINALS == ("in/", "emails/")
    folder = "2026-12/tcp-q7m4/"
    assert bucket_layout.original_folder(folder, folder + "emails/re-offer.eml") == "emails/"
    assert bucket_layout.original_folder(folder, folder + "in/brief.txt") == "in/"
    assert bucket_layout.original_folder(folder, folder + "offer.pdf") is None
    assert bucket_layout.original_folder(folder, folder + "src/emails/x.md") is None
    assert not bucket_layout.is_result(folder, folder + "emails/re-offer.eml"), "a mail is never a result"
    assert bucket_layout.is_result(folder, folder + "offer.pdf")


def test_a_file_of_emails_is_an_original_the_client_keeps_from_a_session():
    assert bucket._is_original("2026-12/tcp-q7m4/emails/re-offer.eml")
    assert bucket._is_original("2026-12/tcp-q7m4/in/brief.txt")
    assert not bucket._is_original("2026-12/tcp-q7m4/offer.pdf")


def test_the_move_plan_reads_a_file_of_emails_as_an_original():
    assert filesplan._bucket_kind("owner-bucket", "2026-12/tcp-q7m4/emails/re-offer.eml") == "in"
    assert filesplan._bucket_kind("owner-bucket", "2026-12/tcp-q7m4/offer.pdf") == "out"


def test_a_session_never_reads_a_mail_of_the_lab_bucket_raw():
    folder = "2026-12/tcp-q7m4/"
    for method in ("GET", "HEAD", "DELETE", "PUT"):
        assert not keys_exchange.allowed_key(folder + "emails/re-offer.eml", method, "tcp-q7m4", folder), method
    assert keys_exchange.allowed_key(folder + "in/brief.txt", "GET", "tcp-q7m4", folder), "in/ as it was"
    assert not keys_exchange.allowed_prefix(folder + "emails/", "tcp-q7m4", folder)


# --------------------------------------------------------------------------- the folder


def test_spawn_makes_the_emails_folder_beside_in(svc, buckets, home, register_path):
    _, own = buckets
    pr = projects.spawn(home, "query", GOAL, None, register_path)
    base = "%s/%s/" % (MONTH, pr.code)
    assert base + "emails/" in own.objects and own.objects[base + "emails/"] == b""
    assert base + "in/.keep" in own.objects
    extra = {k[len(base):].split("/")[0] for k in own.objects if k.startswith(base)} - {"", "in", "emails"}
    assert not extra, "no other folder"


def test_bucket_folder_and_sync_make_emails_once(home, register_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    pr = projects.spawn(home, "query", GOAL, None, register_path)
    with FakeOBS() as fake:
        c = fake.client()
        folder, _ = bucket.ensure_folder(c, pr)
        assert bucket.ensure_emails(c, folder) is True
        assert bucket.ensure_emails(c, folder) is False, "there already"
        del fake.objects[folder + "emails/"]
        bucket.sync(home, c)
        assert folder + "emails/" in fake.objects


# --------------------------------------------------------------------------- awb import CODE


@pytest.fixture
def project(home, register_path, monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    return projects.spawn(home, "engagement", GOAL, fx.CUSTOMER_CODE, register_path)


def _copies(home) -> dict[str, str]:
    return {f.stem: f.read_text(encoding="utf-8") for f in sorted((home.outbox / fx.CUSTOMER_CODE).glob("F-*.md"))}


def test_awb_import_takes_emails_beside_in_and_names_each_folder(home, project, monkeypatch, capsys):
    with FakeOBS() as fake:
        monkeypatch.setattr(bucket, "client", lambda: fake.client())
        folder, _ = bucket.ensure_folder(fake.client(), project)
        fake.objects[folder + "in/brief-%s.txt" % LAST.lower()] = _mail()
        fake.objects[folder + "emails/re-offer-%s.eml" % LAST.lower()] = _mail()
        fake.objects[folder + "emails/question-%s.txt" % LAST.lower()] = _mail()
        assert importcmd.run(home, project.code, []) == 0
        out, err = capsys.readouterr()
        assert "3 file(s) from the bucket folders in/ (1) and emails/ (2) of %s" % project.code in out
        fx.assert_no_fixture_name(out + err, "the output of awb import")
        copies = _copies(home)
        assert len(copies) == 3
        fx.assert_no_fixture_name("\n".join(copies.values()), "the copies of in/ and emails/")
        assert sum("emails/" in t for t in copies.values()) == 2, "a copy of emails/ keeps its folder"
        assert all("[person 1]" in t for t in copies.values()), "the same anonymisation"
        assert importcmd.run(home, project.code, []) == 0
        assert "no new file" in "".join(capsys.readouterr())


def test_awb_import_of_emails_alone_names_emails(home, project, monkeypatch, capsys):
    with FakeOBS() as fake:
        monkeypatch.setattr(bucket, "client", lambda: fake.client())
        folder, _ = bucket.ensure_folder(fake.client(), project)
        fake.objects[folder + "emails/question.txt"] = _mail()
        assert importcmd.run(home, project.code, []) == 0
        assert "1 file(s) from the bucket folder emails/ of %s" % project.code in capsys.readouterr().out


def test_the_owner_cli_may_get_and_drop_a_mail_and_put_only_the_emails_mark(svc, buckets, home, register_path):
    _, own = buckets
    pr = projects.spawn(home, "query", GOAL, None, register_path)
    base = "%s/%s/" % (MONTH, pr.code)
    f = home.vault / "keep.txt"
    f.write_bytes(b"")
    assert keys.request(svc.admin_path, {"op": "bucket_put", "key": base + "emails/"}, upload=f)["ok"] is True
    f.write_bytes(b"x")
    for key in (base + "emails/.keep", base + "emails/a.txt", base + "mails/"):
        assert keys.request(svc.admin_path, {"op": "bucket_put", "key": key}, upload=f)["ok"] is False, key
    own.objects[base + "emails/a.txt"] = b"mail"
    assert keys.request(svc.admin_path, {"op": "bucket_drop_in", "key": base + "emails/a.txt"})["ok"] is True
    assert base + "emails/a.txt" not in own.objects


# --------------------------------------------------------------------------- the exchange


def test_take_the_emails_runs_the_intake_and_names_the_folder(svc, buckets, home, register_path, monkeypatch,
                                                               capsys):
    _, own = buckets
    pr = projects.spawn(home, "query", GOAL, None, register_path)
    monkeypatch.chdir(pr.path)
    base = "%s/%s/" % (MONTH, pr.code)
    own.objects[base + "emails/re-offer.txt"] = _mail()
    assert cli.main(["inbox", "list"]) == 0
    assert "folder emails/" in capsys.readouterr().out
    assert cli.main(["inbox", "take", "take", "the", "emails"]) == 0
    out, err = capsys.readouterr()
    assert "taken from the project's folder emails/ through the intake" in out, out + err
    (copy,) = [f for f in (Path(pr.path) / "input").iterdir() if f.name != ".gitkeep"]
    got = copy.read_text(encoding="utf-8")
    fx.assert_no_fixture_name(got + out + err, "what the session got from emails/")
    assert "[person 1]" in got and "emails/" in got
    assert base + "emails/re-offer.txt" in own.objects, "the mail stays, marked taken"
    assert cli.main(["inbox", "take", "take", "the", "emails"]) == 1, "taken once"
    assert "the folder emails/ of %s holds no new file" % pr.code in capsys.readouterr().err


def test_take_all_takes_in_and_emails_each_under_its_folder(svc, buckets, home, register_path, monkeypatch,
                                                            capsys):
    _, own = buckets
    pr = projects.spawn(home, "query", GOAL, None, register_path)
    monkeypatch.chdir(pr.path)
    base = "%s/%s/" % (MONTH, pr.code)
    own.objects[base + "in/brief.txt"] = _mail()
    own.objects[base + "emails/question.txt"] = _mail()
    assert cli.main(["inbox", "take", "--all"]) == 0
    out = capsys.readouterr().out
    assert "taken from the project's folder in/" in out and "taken from the project's folder emails/" in out
