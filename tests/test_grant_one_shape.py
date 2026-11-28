"""UX review 2026-11-28, item 9: one shape for his grants.

`--owner-word` is the flag for his word on `awb egress allow` (the old `--why` stays) and on
`awb tenant bucket-grant`. The help of each grant says who runs it: the desk for egress allow, his own terminal for
the tenant grants (U-2 of the review of 2026-11-28). Without `--until` a grant runs 14 days (his word of 2026-11-28).
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from awb import config, egress, egressgrant
from awb.tcp import bucketgrant, tenants
from tests.test_bucket_grant import BUCKET, DAY, EXCHANGE, PROJECT, TENANT, WORD, vault  # noqa: F401
from tests.test_egress_grants import owner  # noqa: F401


def test_egress_allow_takes_owner_word_and_the_old_why(owner, capsys):
    o, _, _ = owner
    assert egress.main(["allow", "docs.example.org", "--project", "tcp-q7m4", "--until", "2026-11-27",
                        "--owner-word", "vendor docs"], owner=o) == 0
    assert egress.main(["allow", "pkg.example.org", "--project", "tcp-q7m4", "--until", "2026-11-27",
                        "--why", "packages for the PoC"], owner=o) == 0
    capsys.readouterr()
    assert egress.main(["allow", "--list"], owner=o) == 0
    out = capsys.readouterr().out
    assert "docs.example.org\ttcp-q7m4\tuntil 2026-11-27\tactive\tvendor docs" in out
    assert "pkg.example.org\ttcp-q7m4\tuntil 2026-11-27\tactive\tpackages for the PoC" in out


def test_egress_allow_without_until_grants_fourteen_days_and_prints_the_last_day(owner, capsys):
    """Replaces test_egress_allow_still_needs_its_day (his word of 2026-11-28, Q-B of the UX review): no --until
    grants `egressgrant.DEFAULT_DAYS` days and the answer names the last day and its end in German time."""
    o, _, _ = owner
    today = o.day()
    last = today + timedelta(days=14)
    assert egressgrant.DEFAULT_DAYS == 14
    assert egress.main(["allow", "docs.example.org", "--project", "tcp-q7m4", "--owner-word", "vendor docs"],
                       owner=o) == 0
    out = capsys.readouterr().out
    assert "egress: no --until, so 14 days: the last day is %s\n" % last.isoformat() in out
    assert "until the end of %s UTC (%s 01:00 MEZ)" % (last.isoformat(), (last + timedelta(days=1)).isoformat()) in out
    assert egress.main(["allow", "--list"], owner=o) == 0
    assert "docs.example.org\ttcp-q7m4\tuntil %s\tactive\tvendor docs" % last.isoformat() in capsys.readouterr().out


def test_egress_allow_with_until_says_nothing_of_a_default_and_keeps_the_limit_of_thirty_days(owner, capsys):
    o, _, _ = owner
    today = o.day()
    assert egress.main(["allow", "docs.example.org", "--project", "tcp-q7m4", "--until",
                        (today + timedelta(days=30)).isoformat(), "--owner-word", "vendor docs"], owner=o) == 0
    assert "no --until" not in capsys.readouterr().out
    assert egress.main(["allow", "pkg.example.org", "--project", "tcp-q7m4", "--until",
                        (today + timedelta(days=31)).isoformat(), "--owner-word", "packages"], owner=o) != 0
    assert "at most 30 days ahead" in capsys.readouterr().err
    assert egress.main(["allow", "pkg.example.org", "--project", "tcp-q7m4"], owner=o) == 2      # his word is needed


def test_bucket_grant_keeps_owner_word_alone_and_refuses_an_assistant_session(vault, monkeypatch, capsys):
    """Replaces test_bucket_grant_takes_why_as_the_owner_word (U-2 of the review of 2026-11-28): the grant writes
    into the vault and is his own command, so it takes no second name for his word and an assistant session of the
    owner user is refused like the work user; nothing is written."""
    monkeypatch.setattr(config, "paths", lambda: vault)
    monkeypatch.setattr(bucketgrant, "_exchange_buckets", lambda: EXCHANGE)
    assert tenants.main(["bucket-grant", TENANT, BUCKET, PROJECT, "--why", WORD, "--day", DAY]) != 0
    capsys.readouterr()
    monkeypatch.setenv("CLAUDECODE", "1")
    for argv in (["bucket-grant", TENANT, BUCKET, PROJECT, "--owner-word", WORD, "--day", DAY],
                 ["bucket-revoke", TENANT, BUCKET], ["bucket-grants"]):
        assert tenants.main(argv) == 1
        err = capsys.readouterr().err
        assert "in his own terminal, not an assistant session" in err
    assert bucketgrant.load(vault) == []
    monkeypatch.delenv("CLAUDECODE")
    assert tenants.main(["bucket-grant", TENANT, BUCKET, PROJECT, "--owner-word", WORD, "--day", DAY]) == 0
    assert len(bucketgrant.load(vault)) == 1


def test_the_help_of_bucket_grant_says_his_own_terminal(capsys):
    """Replaces the tenants case "the desk runs it on your word" of test_the_help_of_a_grant_says_who_runs_it (U-2
    of the review of 2026-11-28)."""
    try:
        tenants.main(["--help"])
    except SystemExit:
        pass
    out = " ".join(capsys.readouterr().out.split())
    assert "the owner's word (owner side); your own terminal" in out
    assert "the desk runs it on your word" not in out


@pytest.mark.parametrize("main, argv, ending", [
    (egress.main, ["--help"], "the desk runs it on your word"),
    (tenants.main, ["--help"], "your own terminal"),
])
def test_the_help_of_egress_allow_and_tenant_grant_says_who_runs_it(main, argv, ending, capsys):
    """Replaces test_the_help_of_a_grant_says_who_runs_it without its bucket-grant case (U-2)."""
    try:
        main(argv)
    except SystemExit:
        pass
    assert ending in " ".join(capsys.readouterr().out.split())
