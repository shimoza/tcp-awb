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


def test_the_measure_reads_the_list_of_the_laptop(tmp_path):
    """The measure works in a throw-away laptop home: the word lists are read before it, from the real one."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    (tmp_path / "de-words.txt").write_text(dewords.MARKER + "\n# words: 1\nzzlaterne\n", encoding="utf-8")
    code = ("from pathlib import Path\nfrom awb import dewords\ndewords.LOCAL_FILE = Path('/nonexistent')\n"
            "from awb import cleanlm\ncleanlm._modules = lambda pack, only: []\n"
            "cleanlm.measure(say=lambda line: None)\nfrom awb import laptop\nimport os\n"
            "os.environ[laptop.HOME_ENV] = '/nonexistent'\nfrom awb.intake.wipe import lexicon\n"
            "assert 'zzlaterne' in lexicon._GERMAN_KNOWN")
    env = {k: v for k, v in os.environ.items() if k != "AWB_DE_WORDS"}
    root = str(Path(__file__).resolve().parents[1])
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=root,
                          env=dict(env, AWB_LAPTOP_HOME=str(tmp_path), PYTHONPATH=root))
    assert done.returncode == 0, done.stderr
