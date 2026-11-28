"""C-23, C-24, C-45 of the review of 2026-11-28 (awb/lessons.py): a failed lessons side keeps its episodes for the
next distill; a grep without a match, an unstage, a commit message that names a revert and a dated layer below the
decisions ask nothing; a shorter transcript under the same session id is read from the start."""
from __future__ import annotations

from pathlib import Path

from awb import cli, lessons, side
from tests.test_lessons_distill import fail_then_work, result, say, tool, transcript, world
from tests.test_lifecycle import spawn


def test_a_failed_lessons_side_keeps_its_episodes_for_the_next_distill(home, register_path, tmp_path,
                                                                     monkeypatch, capsys):
    pr, other, own, started, opened, _ = world(home, register_path, tmp_path, monkeypatch)
    assert cli.main(["lessons", "distill", pr.code]) == 0 and len(started) == 1
    record = Path(pr.path) / side.SIDE_DIR / (lessons.SIDE_NAME + ".state")
    record.parent.mkdir(exist_ok=True)
    record.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(side, "_state", lambda paths: ("failed", {}))
    monkeypatch.setattr(side, "drop", lambda name, cwd=None: record.unlink())
    (Path(pr.path) / lessons.DIGEST).unlink()
    capsys.readouterr()
    assert cli.main(["lessons", "distill", pr.code]) == 0
    out = capsys.readouterr().out
    assert "nothing new" not in out and len(started) == 2
    digest = (Path(pr.path) / lessons.DIGEST).read_text(encoding="utf-8")
    assert "lab role" in digest and "second zone" in digest and "managed" in digest


def test_a_done_lessons_side_moves_the_marks(home, register_path, tmp_path, monkeypatch, capsys):
    pr, other, own, started, opened, _ = world(home, register_path, tmp_path, monkeypatch)
    assert cli.main(["lessons", "distill", pr.code]) == 0
    record = Path(pr.path) / side.SIDE_DIR / (lessons.SIDE_NAME + ".state")
    record.parent.mkdir(exist_ok=True)
    record.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(side, "_state", lambda paths: ("done", {}))
    capsys.readouterr()
    assert cli.main(["lessons", "distill", pr.code]) == 0
    assert "nothing new" in capsys.readouterr().out and len(started) == 1


def test_a_grep_without_a_match_an_unstage_and_a_dated_layer_do_not_ask(home, register_path, tmp_path):
    pr = spawn(home, register_path)
    root = Path(pr.path)
    with open(root / "STATE.md", "a", encoding="utf-8") as f:
        f.write("\n- Keep the bucket private.\n\n### 2026-11-28 step\n\n- did the work\n")
    t = transcript(tmp_path / "t.jsonl",
                   tool("grep -rn needle src", "g1"), result("g1", "Exit code 1", True),
                   tool("grep -rn other src", "g2"), result("g2", "src/a.py:1:other"),
                   tool("git restore --staged notes.md", "g3"), result("g3"),
                   tool('git commit -m "say why we did not git revert"', "g4"), result("g4"),
                   tool("diff a b", "g5"), result("g5", "Exit code 1\n< x", True),
                   tool("diff a c", "g6"), result("g6"))
    assert lessons.due(home, t, "c24-s1", root) is None
    t2 = transcript(tmp_path / "t2.jsonl", say("hello"))
    with open(root / "STATE.md", "a", encoding="utf-8") as f:
        f.write("- one more step of the day\n")
    transcript(t2, say("went on"))
    assert lessons.due(home, t2, "c24-s2", root) is None
    assert "Keep the bucket private." in lessons.decisions(root)
    assert "did the work" not in lessons.decisions(root)


def test_a_real_revert_and_an_owner_decisions_heading_still_count(home, register_path, tmp_path):
    pr = spawn(home, register_path)
    root = Path(pr.path)
    for cmd in ("cd x && git revert --no-edit HEAD", "git restore notes.md", "git checkout -- a.py",
                "sudo git reset --hard HEAD~1"):
        assert lessons.reverts(cmd), cmd
    (root / "STATE.md").write_text("# State\n\n## Decisions (owner)\n\n- Use one region.\n", encoding="utf-8")
    assert lessons.decisions(root) == ["Use one region."]
    t = transcript(tmp_path / "t.jsonl", tool("grep -rn x src", "h1"), result("h1", "Exit code 2\nno such dir", True),
                   tool("grep -rn x lib", "h2"), result("h2", "lib/a:1:x"))
    assert "fail and then work" in lessons.due(home, t, "c24-s3", root)


def test_a_shorter_transcript_under_the_same_session_id_is_read_from_the_start(home, register_path, tmp_path):
    pr = spawn(home, register_path)
    root = Path(pr.path)
    long = transcript(tmp_path / "long.jsonl", *[say("line %d" % i) for i in range(20)])
    assert lessons.due(home, long, "c45-s1", root) is None
    assert lessons.events(long, 25)[1] == 20
    short = transcript(tmp_path / "short.jsonl", *fail_then_work("s"))
    assert "fail and then work" in lessons.due(home, short, "c45-s1", root)
