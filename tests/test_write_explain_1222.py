"""`awb write translate --explain` and `awb write keep --explain` (UX review 2026-12-21, fix 5): on a refusal on
numbers both number lists of each place are printed as the comparison reads them, so the writer need not guess the
shape. The lines are those of the four asks of tcp-q4zj of 2026-12-19 and 2026-12-20 (the year with its sentence
dot, the version before a full stop, the Russian year word and the Russian case of a unit), and the class is
widened by the shapes the same comparison still refused. Every planted text is invented."""
from __future__ import annotations

from pathlib import Path

import pytest

from awb import cli, writing

# the lines of the asks: master (English) and the Russian copy
LINE_3 = ("CCE maintains Kubernetes v1.35 until October 2028.",
          "CCE поддерживает Kubernetes v1.35 до октября 2028 года.")
LINE_48 = ("The lab ran 20 nodes with 120 pods. CCE offers 1.34 and 1.35, upstream maintains 1.35 and 1.36. "
           "A CCE version gets 3 minor releases in 24 months and 1.31 has left. Then 1.36 follows 1.35 in 2028 and "
           "the end of 1.36 is not before 2028.",
           "В лаборатории работали 20 узлов и 120 подов. CCE предлагает 1.34 и 1.35, upstream поддерживает 1.35 и "
           "1.36. За 24 месяца версия CCE получает 3 минорных релиза, а 1.31 ушла. Затем 1.36 следует за 1.35 в "
           "2028 году, а конец 1.36 не раньше 2028.")
LINE_50 = ("Upstream maintains the release branches 1.38, 1.37 and 1.36, each with about 12 months of patch support. "
           "So v1.35 has already left upstream maintenance, while CCE maintains its v1.35 until October 2028 under "
           "its own policy.",
           "Upstream поддерживает релизные ветки 1.38, 1.37 и 1.36, каждую примерно с 12 месяцами patch-поддержки. "
           "Таким образом, v1.35 уже вышла из upstream-поддержки, тогда как CCE по своей политике поддерживает "
           "свою v1.35 до октября 2028 года.")
ASK_LINES = (LINE_3, LINE_48, LINE_50)


def same(before: str, after: str) -> bool:
    return all(k.same for k in writing.keep(before, after, across=True))


@pytest.mark.parametrize("before,after", ASK_LINES)
def test_the_lines_of_the_four_asks_pass_and_explain_has_nothing_to_say(before, after):
    assert same(before, after)
    assert writing.explain(before, after, across=True) == []


@pytest.fixture
def project(home, tmp_path) -> Path:
    root = tmp_path / "tcp-q7m4"
    (root / "deliverables").mkdir(parents=True)
    (root / "SCOPE.md").write_text("# Scope\n", encoding="utf-8")
    return root / "deliverables" / "calico.md"


def write_pair(master: Path, source: str, copy: str) -> None:
    master.write_text(source, encoding="utf-8")
    master.with_name("calico.ru.md").write_text(copy, encoding="utf-8")


def test_translate_explain_prints_both_number_lists_of_a_refused_paragraph(project, capsys):
    source = "# Versions\n\n%s\n\n%s\n" % (LINE_3[0], LINE_50[0])
    copy = "# Версии\n\n%s\n\n%s\n" % (LINE_3[1], LINE_50[1].replace("12 месяцами", "14 месяцами"))
    write_pair(project, source, copy)
    assert cli.main(["write", "translate", str(project), "--to", "ru", "--verify"]) == 1
    plain = capsys.readouterr().out
    assert "Russian  numbers  differ" in plain
    assert "Russian  refused; --explain prints both number lists" in plain
    assert "1.38" not in plain and "month" not in plain                  # without the flag never a value
    assert cli.main(["write", "translate", str(project), "--to", "ru", "--verify", "--explain"]) == 1
    out = capsys.readouterr().out
    assert ("Russian  numbers of paragraph 3, the source line 5: 1.38 | 1.37 | 1.36 | 12 month | 2028") in out
    assert ("Russian  numbers of paragraph 3, the translation line 5: 1.38 | 1.37 | 1.36 | 14 month | 2028") in out
    assert "Russian    only in the source: 12 month" in out
    assert "Russian    only in the translation: 14 month" in out
    assert "paragraph 2" not in out                                      # the paragraph that is the same is not listed
    assert "Russian  refused\n" in out and "--explain prints" not in out
    for word in ("Upstream", "CCE", "v1.35", "calico"):                 # numbers only, no identifier and no name
        assert word not in out


def test_translate_explain_is_silent_on_a_clean_copy(project, capsys):
    write_pair(project, "# Versions\n\n%s\n" % LINE_48[0], "# Версии\n\n%s\n" % LINE_48[1])
    assert cli.main(["write", "translate", str(project), "--to", "ru", "--verify", "--explain"]) == 0
    out = capsys.readouterr().out
    assert "numbers of" not in out and "Russian  proved next to the source" in out


def test_with_another_paragraph_count_the_lines_that_differ_are_listed():
    before = "%s\n\nThe second part has 5 zones.\n" % LINE_3[0]
    after = "%s\n" % LINE_3[1].replace("2028", "2029")
    assert writing.explain(before, after, across=True) == [
        "numbers of BEFORE line 1: 2028", "  not in AFTER: 2028",
        "numbers of BEFORE line 3: 5", "  not in AFTER: 5",
        "numbers of AFTER line 1: 2029", "  not in BEFORE: 2029"]


def test_keep_explain_on_two_files_of_one_language(tmp_path, capsys):
    a, b = tmp_path / "before.md", tmp_path / "after.md"
    a.write_text("The lab ran 20 nodes with 120 pods in eu-de.\n", encoding="utf-8")
    b.write_text("The lab ran 20 nodes with 121 pods in eu-de.\n", encoding="utf-8")
    assert cli.main(["write", "keep", str(a), str(b)]) == 1
    assert "120" not in capsys.readouterr().out
    assert cli.main(["write", "keep", str(a), str(b), "--explain"]) == 1
    out = capsys.readouterr().out
    assert "numbers of BEFORE line 1: 20 | 120\n  not in AFTER: 120\n" in out
    assert "numbers of AFTER line 1: 20 | 121\n  not in BEFORE: 121\n" in out
    assert "eu-de" not in out and "nodes" not in out
    b.write_text("The lab ran 20 nodes with 120 pods in eu-de.\n", encoding="utf-8")
    assert cli.main(["write", "keep", str(a), str(b), "--explain"]) == 0
    assert "numbers of" not in capsys.readouterr().out


def test_a_long_list_of_differences_is_cut():
    before = "\n\n".join("Part %d has %d nodes." % (i, 100 + i) for i in range(1, 31))
    after = "\n\n".join("Part %d has %d nodes." % (i, 200 + i) for i in range(1, 31))
    lines = writing.explain(before, after, across=True)
    assert lines[-1] == "and 10 more" and len(lines) == 4 * writing.EXPLAIN_SHOWN + 1


# ---- the class: shapes of one number that the comparison across languages still read as two

@pytest.mark.parametrize("before,after", [
    ("The disk costs 1,000 EUR.", "Диск стоит 1 000 EUR."),               # thousands with a plain space
    ("It gives 10,000 IOPS.", "Er liefert 10 000 IOPS."),
    ("Диск стоит 12 500 EUR.", "The disk costs 12,500 EUR."),
    ("It is the 2nd step.", "Это 2-й шаг."),                              # an ordinal in digits
    ("Every 5th request fails.", "Каждый 5-й запрос падает."),
    ("It is the 2nd step.", "Das ist der 2. Schritt."),
    ("It is 3x faster.", "Это в 3 раза быстрее."),                        # a factor
    ("It is 1.5x faster.", "Das ist 1,5-mal schneller."),
    ("A 12-month term.", "12-месячный срок."),                            # the adjective of a time unit
    ("A 30-day trial.", "30-дневный пробный период."),
    ("A 12-month term.", "Eine 12-monatige Laufzeit."),
    ("A 2-year term.", "Eine 2-jährige Laufzeit."),
    ("It has 8 GiB of memory.", "У него 8 ГиБ памяти."),                  # a binary unit in Cyrillic
    ("It costs EUR 0.05/hour.", "Это стоит 0,05 EUR/час."),               # a number glued to its rate
    ("The lab ran 20 nodes and 120 pods.", "В лаборатории 20 120 узлов."),      # two numbers stay two
])
def test_one_number_in_two_written_shapes_is_one_number(before, after):
    assert same(before, after), writing.explain(before, after, across=True)


@pytest.mark.parametrize("before,after", [
    ("The disk costs 1,000 EUR.", "Диск стоит 2 000 EUR."),
    ("The lab ran 20120 nodes.", "В лаборатории 20 и 120 узлов."),
    ("It is the 2nd step.", "Это 3-й шаг."),
    ("It is 3x faster.", "Это в 4 раза быстрее."),
    ("A 12-month term.", "12-дневный срок."),
    ("A 12-month term.", "13-месячный срок."),
    ("It has 8 GiB of memory.", "У него 8 ГБ памяти."),
    ("It costs EUR 0.05/hour.", "Это стоит 0,06 EUR/час."),
    ("It costs EUR 0.05/hour.", "Это стоит 0,05 EUR/месяц."),
])
def test_another_number_or_unit_still_differs(before, after):
    assert not same(before, after)
    assert writing.explain(before, after, across=True) or not all(
        k.same for k in writing.keep(before, after, across=True) if k.kind == "identifier")
