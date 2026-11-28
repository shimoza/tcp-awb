"""C-49 of the review of 2026-11-28: the exit check of a push, on what tests/test_dmz_gate.py names but does not plant.

`test_a_push_with_a_name_in_the_message_or_the_blocklist_word_is_refused` plants no blocklist word, and
`test_a_push_with_a_uuid_a_32_hex_hash_and_a_tenant_number_passes` makes an annotated tag but pushes only
refs/heads/main. Here a blocklist word is planted and the tag itself is pushed. Invented words and names only.
"""
from __future__ import annotations

import io

from awb import gate
from tests.test_dmz_gate import NAME, UUID, pushed_repo
from tests.test_gate import push_git, zero

WORD = "legacy" + "-shared"


def _push(repo, monkeypatch, register_path, lines: str) -> int:
    monkeypatch.setattr("sys.stdin", io.StringIO(lines))
    return gate.main(["--pushed", "--repo", str(repo), "--register", str(register_path)])


def test_a_push_with_a_blocklist_word_is_refused(tmp_path, monkeypatch, register_path, capsys):
    """Planted: an exit check that drops the blocklist class with the identifier class."""
    listed = tmp_path / "blocklist.txt"
    listed.write_text("# the owner's list\n%s\n" % WORD, encoding="utf-8")
    monkeypatch.setenv("AWB_BLOCKLIST", str(listed))
    repo, base, head = pushed_repo(tmp_path / "repo", "see the %s index\n" % WORD)
    line = "refs/heads/main %s refs/heads/main %s\n" % (head, base)
    assert _push(repo, monkeypatch, register_path, line) == 1
    assert capsys.readouterr().out == "blocklist  %s:b.txt:1\n" % head[:10]
    monkeypatch.setenv("AWB_BLOCKLIST", "")
    assert _push(repo, monkeypatch, register_path, line) == 0


def test_a_pushed_annotated_tag_with_an_id_passes_and_one_with_a_name_is_refused(tmp_path, monkeypatch,
                                                                                 register_path, capsys):
    """Planted: a push check that never reads the tag object passes the name in its message."""
    repo, base, head = pushed_repo(tmp_path / "repo", "clean\n")
    push_git(repo, "tag", "-a", "v1", "-m", "release %s" % UUID)
    push_git(repo, "tag", "-a", "v2", "-m", "release for %s" % NAME)
    ok, named = push_git(repo, "rev-parse", "v1"), push_git(repo, "rev-parse", "v2")
    assert _push(repo, monkeypatch, register_path, "refs/tags/v1 %s refs/tags/v1 %s\n" % (ok, zero())) == 0
    assert capsys.readouterr().out == ""
    assert _push(repo, monkeypatch, register_path, "refs/tags/v2 %s refs/tags/v2 %s\n" % (named, zero())) == 1
    assert capsys.readouterr().out == "name  ref refs/tags/v2:0\n"
