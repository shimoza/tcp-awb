"""awb clean expands a file pattern itself, since PowerShell hands *.txt over unexpanded (2026-12-11)."""
from awb import clean


def test_a_pattern_is_expanded_sorted_and_only_to_files(tmp_path):
    for name in ("b.txt", "a.txt", "c.eml"):
        (tmp_path / name).write_text("x")
    (tmp_path / "d.txt").mkdir()
    got = clean.expand_files([str(tmp_path / "*.txt")])
    assert [p.name for p in got] == ["a.txt", "b.txt"]


def test_a_pattern_without_a_match_stays_as_written(tmp_path):
    pattern = str(tmp_path / "*.msg")
    assert [str(p) for p in clean.expand_files([pattern])] == [pattern]


def test_a_plain_name_is_kept(tmp_path):
    f = tmp_path / "one.txt"
    f.write_text("x")
    assert clean.expand_files([str(f)]) == [f]
