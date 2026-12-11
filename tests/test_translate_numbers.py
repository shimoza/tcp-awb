"""`awb write translate` with a German or Russian source (ask 2026-12-11-tcp-bqxi-2): the number words of the source
count as their value, numbers and identifiers are compared paragraph by paragraph, and `--parts` translates a long
file in parts and checks the joined file. Every planted text is invented."""
from __future__ import annotations

from pathlib import Path

import pytest

from awb import cli, translate, writing
from awb.tcp import ask


def differ(before: str, after: str) -> list[str]:
    return [k.kind for k in writing.keep(before, after, across=True) if not k.same]


@pytest.mark.parametrize("before,after", [
    ("Es sind drei Schritte.", "There are 3 steps."),
    ("Wir brauchen zwölf Knoten und null Ausfälle.", "We need 12 nodes and 0 outages."),
    ("Wir brauchen einundzwanzig VMs.", "We need 21 VMs."),
    ("Es sind zweihundert GB für drei Tage.", "It is 200 GB for 3 days."),
    ("der Vertrag läuft vierundzwanzig Monate.", "The contract runs 24 months."),
    ("Es sind dreitausendfünfhundert Nutzer.", "There are 3500 users."),
    ("Mit zweien von vieren.", "With 2 of 4."),
    ("Schritt eins, dann neunzig Minuten.", "Step 1, then 90 minutes."),
    ("Es sind hundert und tausend Dateien.", "There are 100 and 1000 files."),
    ("Это три шага.", "These are 3 steps."),
    ("Нужно двадцать три узла.", "We need 23 nodes."),
    ("Две тысячи пятьсот GB на пяти дисках.", "2500 GB on 5 disks."),
    ("Для двух зон и сорока узлов.", "For 2 zones and 40 nodes."),
    ("Срок двенадцать месяцев.", "The term is 12 months."),
    ("Одна тысяча строк.", "1000 lines."),
    ("ein Knoten in einer Zone.", "1 node in 1 zone."),
    ("ein Knoten in einer Zone.", "A node in a zone."),
    ("Один узел.", "1 node."),
])
def test_a_number_word_of_the_source_is_its_value(before, after):
    assert differ(before, after) == []


@pytest.mark.parametrize("before,after", [
    ("Es sind drei Schritte.", "There are 4 steps."),
    ("Wir brauchen einundzwanzig VMs.", "We need 12 VMs."),
    ("Es sind zweihundert GB.", "It is 200 TB."),
    ("Нужно двадцать три узла.", "We need 20 nodes."),
    ("Нужно двадцать три узла.", "We need 3 nodes."),
    ("Срок двенадцать месяцев.", "The term is 12 weeks."),
])
def test_a_changed_value_of_a_number_word_is_refused(before, after):
    assert differ(before, after) == ["number"]


def test_a_number_word_in_the_translation_is_no_number():
    # the translation writes digits: a spelled number there does not stand for a digit of the source
    assert differ("Es sind 3 Schritte.", "There are three steps.") == []        # English words count as before
    assert differ("It takes 3 steps.", "Es sind drei Schritte.") == ["number"]
    assert differ("It takes 3 steps.", "Это три шага.") == ["number"]


def test_an_article_never_asks_for_a_1():
    assert differ("eine Region hat drei Zonen.", "A region has 3 zones.") == []
    assert differ("ein Knoten.", "1 node, 2 disks.") == ["number"]


def test_a_1_for_an_ein_of_another_paragraph_is_found():
    source = "ein Knoten läuft.\n\nzwei Zonen sind da.\n"
    assert differ(source, "1 node runs.\n\n2 zones are there.\n") == []
    assert differ(source, "A node runs.\n\n2 zones, 1 region.\n") == ["number"]
    kept = writing.keep(source, "A node runs.\n\n2 zones, 1 region.\n", across=True)
    assert kept[0].lines_after == [3] and kept[0].lines_before == []


def test_a_value_moved_to_another_paragraph_is_found():
    source = "Es sind 3 Knoten.\n\nEs sind 5 Zonen.\n"
    assert differ(source, "There are 5 nodes.\n\nThere are 3 zones.\n") == ["number"]
    assert differ(source, "There are 3 nodes.\n\nThere are 5 zones.\n") == []


def test_a_different_paragraph_count_compares_the_whole_file():
    source = "Es sind 3 Knoten.\n\nEs sind 5 Zonen.\n"
    assert writing.paragraph_counts(source, "There are 5 nodes and 3 zones.\n") == (2, 1)
    assert differ(source, "There are 5 nodes and 3 zones.\n") == []
    assert differ(source, "There are 5 nodes and 4 zones.\n") == ["number"]


def test_paragraphs_keep_a_code_block_with_blank_lines_whole():
    text = "# Title\nText.\n\n```\na\n\nb\n```\n\nEnd.\n"
    assert writing.paragraphs(text) == {1: 1, 2: 1, 4: 2, 5: 2, 6: 2, 7: 2, 8: 2, 10: 3}


def test_the_same_language_keep_is_unchanged():
    # a voice pass in one language reads no German or Russian number word and compares one set per file
    assert [k.kind for k in writing.keep("drei Knoten", "3 Knoten") if not k.same] == ["number"]
    assert all(k.same for k in writing.keep("2 nodes.\n\n3 zones.", "3 nodes.\n\n2 zones."))


# --------------------------------------------------------------------------- --parts


def long_source(sections: int = 6) -> str:
    out = []
    for i in range(1, sections + 1):
        out.append("## Part %d\n\nThe zone eu-de holds %d nodes. It runs one more check.\n\n"
                   "```\nopenstack server list --limit %d\n\n# not a heading\n```\n" % (i, i + 10, i))
    return "# Offer\n\n" + "\n".join(out)


def test_split_parts_cuts_at_headings_joins_back_exactly_and_never_inside_code():
    text = long_source()
    parts = translate.split_parts(text, 200)
    assert len(parts) > 1 and "".join(parts) == text
    for p in parts:
        assert len(p) <= 200
        assert p.startswith("#") and not p.startswith("# not")
        assert p.count("```") % 2 == 0
    assert translate.split_parts(text, len(text)) == [text]


def test_a_long_section_is_cut_at_blank_lines_and_a_long_paragraph_is_an_error():
    body = "\n\n".join("Paragraph %d has some words." % i for i in range(20))
    parts = translate.split_parts("# Head\n\n" + body + "\n", 120)
    assert len(parts) > 2 and "".join(parts) == "# Head\n\n" + body + "\n"
    assert all(len(p) <= 120 for p in parts)
    with pytest.raises(translate.TranslateError, match="a paragraph is longer than 50 characters"):
        translate.split_parts("# Head\n\n" + "word " * 30 + "\n", 50)


def test_join_parts_keeps_the_blank_line_of_the_source():
    assert translate.join_parts(["a\n\n", "# b\n"], ["A\n", "# B\n"]) == "A\n\n# B\n"
    assert translate.join_parts(["a\n", "# b\n"], ["A", "# B"]) == "A\n# B\n"


class Echo:
    """A fake Ask path that answers with the text it gets: the translation of an English text into English."""

    def __init__(self):
        self.sizes: list[int] = []

    def __call__(self, body: dict, key):
        text = body["messages"][0]["content"]
        self.sizes.append(len(text))
        return {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 10, "output_tokens": 10}}


@pytest.fixture
def long_draft(home, tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(ask, "USAGE_FILE", tmp_path / "usage.json")
    monkeypatch.setattr(translate, "MAX_SOURCE_CHARS", 250)
    root = tmp_path / "tcp-q7m4"
    (root / "deliverables").mkdir(parents=True)
    (root / "SCOPE.md").write_text("# Scope\n", encoding="utf-8")
    f = root / "deliverables" / "offer.md"
    f.write_text(long_source(), encoding="utf-8")
    return f


def test_a_long_file_needs_parts_and_with_parts_each_part_is_translated_and_the_joined_file_checked(
        long_draft, monkeypatch, capsys):
    echo = Echo()
    monkeypatch.setattr(translate, "default_sender", lambda: (echo, "test-key"))
    assert cli.main(["write", "translate", str(long_draft), "--to", "de"]) == 2
    assert "run the command with --parts" in capsys.readouterr().err
    assert not echo.sizes
    assert cli.main(["write", "translate", str(long_draft), "--to", "de", "--parts"]) == 0
    out = capsys.readouterr().out
    assert len(echo.sizes) > 1 and max(echo.sizes) <= 250
    assert "parts  %d, split at headings" % len(echo.sizes) in out
    assert "paragraphs  " in out and "compared one by one" in out
    assert (long_draft.parent / "offer.de.md").read_text(encoding="utf-8") == long_source()


def test_a_lost_number_in_one_part_refuses_the_joined_file(long_draft, monkeypatch, capsys):
    class Lossy(Echo):
        def __call__(self, body, key):
            r = super().__call__(body, key)
            r["content"][0]["text"] = r["content"][0]["text"].replace("holds 14 nodes", "holds nodes")
            return r

    monkeypatch.setattr(translate, "default_sender", lambda: (Lossy(), "test-key"))
    assert cli.main(["write", "translate", str(long_draft), "--to", "de", "--parts"]) == 1
    assert "numbers  differ" in capsys.readouterr().out
    assert not (long_draft.parent / "offer.de.md").exists()


def test_without_a_model_the_parts_get_prompts_and_verify_joins_the_answers(long_draft, monkeypatch, capsys):
    monkeypatch.setattr(translate, "default_sender", lambda: None)
    monkeypatch.setattr(translate, "default_client", lambda model=None: None)
    assert cli.main(["write", "translate", str(long_draft), "--to", "de", "--parts"]) == 3
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and "<file>.de.part<N>.prompt.md" in out and "--verify --parts" in out
    folder = long_draft.parent.parent / "reviews" / ".translate"
    prompts = sorted(folder.glob("offer.de.part*.prompt.md"))
    chunks = translate.split_parts(long_source(), 250)
    assert len(prompts) == len(chunks) > 1
    assert "offer.de.part1.md" in prompts[0].read_text(encoding="utf-8")
    # the session writes some answers: verify waits for the rest
    (folder / "offer.de.part1.md").write_text(chunks[0], encoding="utf-8")
    assert cli.main(["write", "translate", str(long_draft), "--to", "de", "--parts", "--verify"]) == 1
    assert "1 of %d parts of the German version are there" % len(chunks) in capsys.readouterr().out
    for k, chunk in enumerate(chunks, 1):
        (folder / ("offer.de.part%d.md" % k)).write_text(chunk, encoding="utf-8")
    assert cli.main(["write", "translate", str(long_draft), "--to", "de", "--parts", "--verify"]) == 0
    assert "German  proved next to the source" in capsys.readouterr().out
    assert (long_draft.parent / "offer.de.md").read_text(encoding="utf-8") == long_source()
    assert not list(folder.glob("offer.de.part*"))


def test_a_client_failure_keeps_the_parts_already_translated(long_draft, monkeypatch, capsys):
    calls = []

    class Client(translate.ClientModel):
        def ask(self, system, user, cwd):
            calls.append(user)
            if len(calls) == 2:
                raise translate.ClientFailed("no answer within 1 seconds")
            return user

    monkeypatch.setattr(translate, "default_sender", lambda: None)
    monkeypatch.setattr(translate, "default_client", lambda model=None: Client("client"))
    assert cli.main(["write", "translate", str(long_draft), "--to", "de", "--parts"]) == 3
    captured = capsys.readouterr()
    assert "part 2 of" in captured.err and "no answer within 1 seconds" in captured.err
    folder = long_draft.parent.parent / "reviews" / ".translate"
    assert (folder / "offer.de.part1.md").is_file() and not (folder / "offer.de.part1.prompt.md").exists()
    assert (folder / "offer.de.part2.prompt.md").is_file()
    assert len(calls) == 2
