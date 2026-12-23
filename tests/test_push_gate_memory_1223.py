"""The push gate asks each piece of text once and keeps what it found clean for the push to the next remote.

Measured on 2026-12-22: 29 commits took 25 minutes per remote, most of it 43 versions of two large files, each sent
whole to the name check. Invented names only.
"""
from __future__ import annotations

import io
import json
import os
import random

import pytest

from awb import check, gate, vault_client
from tests import fixtures
from tests.test_gate import AK, ORG, SK, push_git, pw, repo_with_one_commit

NAME = fixtures.PERSON_FORMS[0]


class Counting:
    """A name check that counts what it is asked, as check.RemoteCheck answers it."""

    def __init__(self, matcher):
        self.matcher, self.asked = matcher, []

    def name_spans(self, text):
        self.asked.append(text)
        return self.matcher.find(gate.normalize.normalize(text).text)


def big(seed: int = 1, lines: int = 3000) -> list[str]:
    rnd = random.Random(seed)
    words = "the gate reads every line of this file once more and says nothing, für alle Zeilen.".split()
    return [" ".join(rnd.choice(words) for _ in range(rnd.randint(4, 14))) + "." for _ in range(lines)]


def push(repo, monkeypatch, register_path, *lines: str) -> int:
    monkeypatch.setattr("sys.stdin", io.StringIO("".join(x + "\n" for x in lines)))
    return gate.main(["--pushed", "--repo", str(repo), "--register", str(register_path)])


def commit(repo, message: str) -> str:
    push_git(repo, "add", "-A")
    push_git(repo, "commit", "-q", "--no-verify", "-m", message)
    return push_git(repo, "rev-parse", "HEAD")


@pytest.fixture
def scans(monkeypatch):
    """The contents `_scan_bytes` reads."""
    seen = []
    real = gate._scan_bytes
    monkeypatch.setattr(gate, "_scan_bytes", lambda label, data, *a, **k: seen.append(data) or real(label, data, *a, **k))
    return seen


@pytest.fixture
def clean_repo(tmp_path):
    repo, base = repo_with_one_commit(tmp_path)
    (repo / "b.txt").write_text("a clean text\n", encoding="utf-8")
    head = commit(repo, "a clean change")
    return repo, "refs/heads/main %s refs/heads/main %s" % (head, base)


# ------------------------------------------------------------------ one question per piece


def test_the_versions_of_a_large_file_are_asked_once_but_for_what_changed(tmp_path, register_path):
    repo, base = repo_with_one_commit(tmp_path)
    lines = big()
    for n in range(6):
        lines[500 * n] = "version %d changed this line." % n
        (repo / "big.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        head = commit(repo, "version %d" % n)
    names = Counting(gate._load_matcher(register_path))
    updates = gate.parse_push_lines("refs/heads/main %s refs/heads/main %s\n" % (head, base))
    assert gate._scan_pushed(repo, updates, names) == []
    size = len("\n".join(lines))
    assert sum(map(len, names.asked)) < 6 * size            # whole and with its lookalike view it was 12 times
    assert len(names.asked) == len(set(names.asked))


def test_the_pieces_find_what_the_whole_text_finds(register_path):
    matcher = gate._load_matcher(register_path)
    rnd = random.Random(7)
    for seed in range(2):
        lines = big(seed, 1800)
        for _ in range(40):
            i = rnd.randrange(len(lines))
            lines[i] = rnd.choice((NAME, "x " + ORG + ".", "(" + NAME + ")", NAME.replace(" ", "\n"), "&#45;", "a\\u002d"))
        text = "\n".join(lines)
        cuts = gate._name_cuts(text)
        assert cuts, "the text is cut"
        # a name right at a cut, before it, behind it and across it
        at = cuts[len(cuts) // 2]
        first, _, last = NAME.partition(" ")
        for planted in (text[:at] + NAME + text[at:], text[:at - 1] + " " + NAME + ".\n" + text[at:],
                        text[:at - 1] + " " + first + "\n" + last + " " + text[at:], text):
            assert gate._detect_names(planted, gate.PieceMemo(matcher)) == gate._detect_names(planted, matcher)


@pytest.mark.parametrize("line", ["ends with a hyphen-", "ends soft=", "an entity &#45;", "a\\u002d.", "colour\x1b[0}"])
def test_no_cut_after_a_line_the_normalising_may_join(line):
    lines = big(3, 1500)
    text = "\n".join(x + "\n" + line for x in lines)
    for cut in gate._name_cuts(text):
        assert not text[:cut].endswith(line + "\n")


# ------------------------------------------------------------------ equal findings, in processes and here


def planted_repo(tmp_path):
    repo, base = repo_with_one_commit(tmp_path)
    text = big(5, 16_000)
    text[10_000] = "a line for " + NAME
    text[11_000] = "keys %s %s" % (AK, SK)
    text[12_000] = "log under /ho" + "me/builder/x"
    (repo / "big.txt").write_text("\n".join(text) + "\n", encoding="utf-8")
    (repo / "small.txt").write_text("clean\n" + pw() + "\n", encoding="utf-8")
    commit(repo, "offer for " + ORG)
    push_git(repo, "checkout", "-q", "-b", "side", base)
    (repo / "side.txt").write_text("side\n", encoding="utf-8")
    commit(repo, "side")
    push_git(repo, "checkout", "-q", "main")
    push_git(repo, "merge", "-q", "--no-ff", "--no-commit", "side")
    (repo / "merged.txt").write_text("resolved for %s\n" % NAME, encoding="utf-8")
    commit(repo, "merge")
    (repo / ("note " + NAME + ".txt")).write_text("side\n", encoding="utf-8")      # the content of side.txt again
    head = commit(repo, "a file name")
    return repo, base, head


def test_the_planted_push_has_the_same_findings_in_processes_here_and_a_second_time(tmp_path, register_path,
                                                                                    monkeypatch, capsys):
    repo, base, head = planted_repo(tmp_path)
    line = "refs/heads/main %s refs/heads/main %s" % (head, base)
    outs = []
    for processes in (4, 4, 1):
        monkeypatch.setattr(gate, "PARALLEL_MAX", processes)
        assert push(repo, monkeypatch, register_path, line) == 1
        outs.append(capsys.readouterr().out)
    assert outs[0] == outs[1] == outs[2]
    found = sorted((x.split()[0], x.split(":")[-1], x.split("  ", 1)[1].startswith("commit ")) for x in
                   outs[0].splitlines())
    assert found == sorted([("name", "10001", False), ("secret", "11001", False), ("homepath", "12001", False),
                            ("secret", "2", False), ("name", "0", True), ("name", "1", False), ("name", "0", False)])


def test_a_path_with_a_name_is_found_although_its_content_was_read_under_another_path(tmp_path, register_path):
    """The gate read a content once and skipped the path of every other file with that content."""
    repo, base = repo_with_one_commit(tmp_path)
    (repo / "a-first.txt").write_text("the same\n", encoding="utf-8")
    (repo / ("z " + NAME + ".txt")).write_text("the same\n", encoding="utf-8")
    head = commit(repo, "two files")
    updates = gate.parse_push_lines("refs/heads/main %s refs/heads/main %s\n" % (head, base))
    assert [f.cls for f in gate._scan_pushed(repo, updates, gate._load_matcher(register_path))] == ["name"]


# ------------------------------------------------------------------ the memory between two pushes


def test_the_second_push_of_clean_commits_reads_no_file_again(clean_repo, register_path, monkeypatch, scans):
    repo, line = clean_repo
    assert push(repo, monkeypatch, register_path, line) == 0
    assert scans == [b"a clean text\n"]
    assert push(repo, monkeypatch, register_path, line) == 0
    assert len(scans) == 1
    kept = gate.memory_file()
    assert os.stat(kept).st_mode & 0o777 == 0o600 and os.stat(kept.parent).st_mode & 0o777 == 0o700
    text = kept.read_text(encoding="utf-8")
    assert "b.txt" not in text and "clean text" not in text


def test_a_name_registered_between_two_pushes_stops_the_second(clean_repo, register_path, monkeypatch, capsys):
    repo, _ = clean_repo
    base = push_git(repo, "rev-parse", "HEAD")
    (repo / "c.txt").write_text("a visit to %s\n" % NAME, encoding="utf-8")
    line = "refs/heads/main %s refs/heads/main %s" % (commit(repo, "a visit"), base)
    full = register_path.read_text(encoding="utf-8")
    register_path.write_text("".join(x for x in full.splitlines(True) if fixtures.PERSON_FORMS[1] not in x), encoding="utf-8")
    assert push(repo, monkeypatch, register_path, line) == 0
    register_path.write_text(full, encoding="utf-8")
    assert push(repo, monkeypatch, register_path, line) == 1
    assert capsys.readouterr().out.startswith("name  ")


def test_a_new_blocklist_line_stops_the_second_push(clean_repo, register_path, monkeypatch, tmp_path):
    repo, line = clean_repo
    listed = tmp_path / "blocklist.txt"
    listed.write_text("# none\n", encoding="utf-8")
    monkeypatch.setenv("AWB_BLOCKLIST", str(listed))
    assert push(repo, monkeypatch, register_path, line) == 0
    listed.write_text("clean text\n", encoding="utf-8")
    assert push(repo, monkeypatch, register_path, line) == 1


@pytest.mark.parametrize("what", ["rule", "code"])
def test_a_changed_rule_file_or_source_file_voids_the_memory(clean_repo, register_path, monkeypatch, scans, tmp_path,
                                                            what):
    from awb import patterns

    package, rules = tmp_path / "pkg", tmp_path / "rules"
    for folder in (package, rules):
        folder.mkdir()
        (folder / "one").write_text("1", encoding="utf-8")
    monkeypatch.setattr(gate, "__file__", str(package / "gate.py"))
    monkeypatch.setattr(patterns, "RULES_DIR", rules)
    repo, line = clean_repo
    assert push(repo, monkeypatch, register_path, line) == 0
    assert push(repo, monkeypatch, register_path, line) == 0
    assert len(scans) == 1
    ((rules if what == "rule" else package) / "one").write_text("2", encoding="utf-8")
    assert push(repo, monkeypatch, register_path, line) == 0
    assert len(scans) == 2


def test_the_mark_follows_the_revision_of_the_daemon_and_none_keeps_nothing(monkeypatch, tmp_path):
    remote = check.RemoteCheck(tmp_path / "check.sock")
    marks = []
    for revision in ("a" * 64, "b" * 64, ""):
        monkeypatch.setattr(vault_client, "register_revision", lambda sock, _r=revision: _r)
        marks.append(gate.memory_mark(remote, None))
    assert marks[0] and marks[1] and marks[0] != marks[1] and marks[2] == ""
    memory = gate.CleanMemory(gate.memory_file(), "")
    memory.add("k", [])
    memory.save("")
    assert not gate.memory_file().exists()


def test_a_register_that_changes_during_the_push_keeps_nothing():
    memory = gate.CleanMemory(gate.memory_file(), "before")
    memory.add("k", [])
    memory.save("after")
    assert not gate.memory_file().exists()
    memory.save("before")
    assert "k" in gate.CleanMemory(gate.memory_file(), "before")
    assert "k" not in gate.CleanMemory(gate.memory_file(), "after")


def test_a_result_with_a_finding_is_never_kept_and_an_id_alone_is():
    memory = gate.CleanMemory(gate.memory_file(), "m")
    memory.add("bad", [gate.Finding("f", 1, "secret"), gate.Finding("f", 1, "identifier")])
    memory.add("id", [gate.Finding("f", 1, "identifier")])
    memory.save("m")
    assert json.loads(gate.memory_file().read_text(encoding="utf-8"))["clean"] == ["id"]


@pytest.mark.parametrize("change", ["file", "folder", "link"])
def test_a_memory_others_can_reach_is_not_used(change, tmp_path):
    memory = gate.CleanMemory(gate.memory_file(), "m")
    memory.add("k", [])
    memory.save("m")
    kept = gate.memory_file()
    if change == "file":
        kept.chmod(0o620)
    elif change == "folder":
        kept.parent.chmod(0o770)
    else:
        kept.rename(kept.with_name("other.json"))
        kept.symlink_to(kept.with_name("other.json"))
    assert "k" not in gate.CleanMemory(kept, "m")


def test_the_same_bytes_under_another_kind_of_name_have_another_key(tmp_path):
    data = b"PK\x03\x04"
    keys = {gate._content_key(rel, data, tmp_path / rel) for rel in ("a.xlsx", "a.txt", "de-words.txt",
                                                                     "notes/lab-runs/a.log")}
    assert len(keys) == 4


# ------------------------------------------------------------------ the pattern rules in pieces


def test_every_detector_is_in_the_near_or_the_far_part():
    assert set(gate.DETECTORS) == set(gate._NEAR) | set(gate._FAR)


def test_the_patterns_find_in_pieces_what_they_find_in_the_whole_file(register_path):
    matcher = gate._load_matcher(register_path)
    lines = big(11, 2500)
    planted = [pw(), "password:\n\n   " + SK, AK + "\n\n" + SK, "log under /ho" + "me/builder/x", '"kty" : 1',
               "p%61ss" + "word=" + SK, '"d": "%s"' % SK.replace("/", "_"),
               # a credential column whose header stands far above the row
               "| user | password |\n|---|---|\n" + "".join("| a%d | b |\n" % n for n in range(9000)) + "| u | %s |\n" % SK]
    for n, text in enumerate(planted):
        lines.insert(300 * (n + 1), text)
    data = "\n".join(lines).encode("utf-8")
    text = data.decode("utf-8")
    assert [c for c in gate._name_cuts(text) if text.index("| a0 |") < c < text.index("| a8999 |")], "a cut in the table"
    whole = gate._scan_bytes("a.md", data, matcher)
    assert gate._scan_bytes("a.md", data, gate.PieceMemo(matcher)) == whole
    assert [f.cls for f in whole].count("secret") >= 5 and "private-key" in {f.cls for f in whole}


def test_no_cut_inside_a_comment_so_a_name_around_it_is_found(register_path):
    first, _, last = NAME.partition(" ")
    comment = "<!--\n" + "\n".join(big(12, 1500)) + "\n-->"
    assert len(comment) > 2 * gate.NAME_OVERLAP
    text = "\n".join(big(13, 900)) + "\nseen by " + first + comment + last + " today.\n" + "\n".join(big(14, 900)) + "\n"
    matcher = gate._load_matcher(register_path)
    whole = gate._detect_names(text, matcher)
    assert whole and gate._name_cuts(text)
    assert gate._detect_names(text, gate.PieceMemo(matcher)) == whole
    start = text.index("<!--")
    assert not [c for c in gate._name_cuts(text) if start < c < start + len(comment)]


def test_a_push_leaves_a_part_of_the_minutes_budget_to_the_others(monkeypatch, tmp_path):
    from awb import vault

    assert gate.NAME_SHARE[0] < vault.RATE_BYTES and gate.NAME_SHARE[1] < vault.RATE_LIMIT
    clock, sent = [0.0], []
    monkeypatch.setattr(gate.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gate.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(check.RemoteCheck, "name_spans", lambda self, text: sent.append((clock[0], len(text))) or [])
    monkeypatch.setattr(gate, "NAME_SHARE", (1000, 5))
    memo = gate.PieceMemo(check.RemoteCheck(tmp_path / "check.sock"))
    for n in range(30):
        memo.original("%03d" % n + "x" * (297 if n < 15 else 7))
    assert len(sent) == 30
    for at, _ in sent:
        window = [size for t, size in sent if at <= t < at + 60]
        assert sum(window) <= 1000 and len(window) <= 5
