"""The long German word list on a laptop (2026-12-14): the measure on the owner's Mac lost words the host knows, because
the list is local to the host and never in the repository."""
from awb import clean, dewords


def test_a_laptop_reads_its_own_copy_of_the_list(tmp_path, monkeypatch):
    monkeypatch.delenv("AWB_DE_WORDS", raising=False)
    monkeypatch.setenv("AWB_LAPTOP_HOME", str(tmp_path))
    monkeypatch.setattr(dewords, "LOCAL_FILE", tmp_path / "etc" / "de-words.txt")
    assert dewords.load() == frozenset() and "absent" in clean.words_line()
    (tmp_path / "de-words.txt").write_text(dewords.MARKER + "\n# words: 2\nlaterne\nwerkbank\n", encoding="utf-8")
    assert dewords.load() == {"laterne", "werkbank"} and clean.words_line() == "German word list: 2 words"
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc" / "de-words.txt").write_text(dewords.MARKER + "\n# words: 1\nhobel\n", encoding="utf-8")
    assert dewords.load() == {"hobel"}, "the list of a host comes first"
