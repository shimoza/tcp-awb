"""`awb import CODE` in the owner's terminal said "no new file in the bucket folder in/ and none in the vault
inbox", exit 0, when it had not read the bucket at all: the key service locked or down, no folder (bug hunt of
2026-12-23). Every error of the fetch was dropped without a word. The line now says that the folder could not be
read and why; a bucket that was read and is empty keeps the old line."""
from __future__ import annotations

from awb import bucket, cli
from tests.obs_fake import FakeOBS
from tests.test_ux10_assistant import TEXT, _lines, project  # noqa: F401 (fixture)


def _locked():
    raise bucket.BucketError(bucket.LOCKED_LINE)


def test_a_bucket_that_could_not_be_read_is_said_with_its_cause(home, project, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(bucket, "client", _locked)
    assert cli.main(["import", project.code]) == 0
    out = _lines(capsys)
    assert ("%s: the bucket folder in/ could not be read (%s), so no new file from it, and none in the vault inbox: "
            "nothing was imported" % (project.code, bucket.LOCKED_LINE)) in out
    assert "no new file in the bucket folder" not in out


def test_the_vault_inbox_is_still_taken_and_the_bucket_is_named(home, project, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(bucket, "client", _locked)
    home.inbox.mkdir(parents=True, exist_ok=True)
    (home.inbox / "waiting.txt").write_text(TEXT, encoding="utf-8")
    cli.main(["import", project.code, "--trusted"])
    out = _lines(capsys)
    assert "%s: the bucket folder in/ could not be read (%s)" % (project.code, bucket.LOCKED_LINE) in out
    assert "1 file(s) from the vault inbox" in out


def test_a_bucket_that_was_read_and_is_empty_keeps_its_line(home, project, monkeypatch, capsys):  # noqa: F811
    with FakeOBS() as fake:
        monkeypatch.setattr(bucket, "client", lambda: fake.client())
        bucket.ensure_folder(fake.client(), project)
        assert cli.main(["import", project.code]) == 0
    out = _lines(capsys)
    assert "no new file in the bucket folder in/ and none in the vault inbox" in out and "could not be read" not in out
