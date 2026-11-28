"""UX review 2026-11-28, item 1: owner items are answered from one place.

`awb owner status` prints a handle per owner item and `awb owner answer HANDLE... --default|--word TEXT` writes a
note with his word into the project. Since U-1 of the review of 2026-11-28 the handle is made from the text of the
item, not from its place (the tests of the first build, which numbered by position, are replaced below under new
names). Invented codes only; the vault and the projects are temporary folders.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from awb import cli, config, devnote, owneranswer, ownerwait, ownerword, projects
from tests import fixtures as fx

REGION = "Decide the region for the move. Default: eu-de"
LONG = ("2026-11-23 owner: chapter 5 (development and test, a quarter of the guide, a 2018 way of working) reads old "
        "against the rest of the guide and the partner asked twice. Default: keep it and mark it as a later revision")
PLAIN = "2026-11-24 owner: say in a meeting which partner signs the offer"
FLAVOR = "Decide the flavor of the reader. Default: s3.medium.2"
OPEN = "## Owner\n\n- %s\n- [x] an old one, settled\n- %s\n- %s\n" % (REGION, LONG, PLAIN)
NOW = dt.datetime(2026, 11, 28, 18, 30, tzinfo=dt.timezone.utc)


@pytest.fixture
def world(home, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    monkeypatch.setattr(config, "paths", lambda: home)
    for name in ("winlab_items", "winlab_ending_items", "winlab_online_items", "tenant_mode_items", "export_items",
                 "lab_run_items"):
        monkeypatch.setattr(ownerwait, name, lambda *a, **k: [])
    proj = projects.spawn(home, "project", "move two app clusters to managed k8s", fx.CUSTOMER_CODE, home.register)
    (Path(proj.path) / "OPEN.md").write_text(OPEN, encoding="utf-8")
    return home, proj, tmp_path / "runs", tmp_path / "none.tsv"


def notes_of(proj) -> list[str]:
    folder = Path(proj.path) / devnote.FOLDER
    return [f.read_text(encoding="utf-8") for f in sorted(folder.glob("*.md"))] if folder.exists() else []


def h(proj, item, items=(REGION, LONG, PLAIN)) -> str:
    return owneranswer.handle(proj.code, item, list(items))


# --------------------------------------------------------------------------- the handle (U-1)


def test_a_handle_is_made_from_the_text_and_reads_code_and_three_digits(world):
    home, proj, runs, queue = world
    names = owneranswer.handles(proj.code, [REGION, LONG, PLAIN])
    tail = proj.code.rsplit("-", 1)[-1]
    assert all(owneranswer.HANDLE_RE.fullmatch(n) and n.startswith(tail + "-") and len(n) == len(tail) + 4
               for n in names)
    assert len(set(names)) == 3
    # the same text has the same handle wherever it stands and whatever stands around it
    assert owneranswer.handles(proj.code, [PLAIN, REGION]) == [names[2], names[0]]
    assert owneranswer.handles(proj.code, [LONG]) == [names[1]]
    assert owneranswer.handles(proj.code, [REGION + " now"]) != [names[0]]


def test_two_texts_whose_three_digits_meet_get_five_digits(monkeypatch):
    numbers = {"a": 0x64 + 900 * 3, "b": 0x64 + 900 * 7, "c": 5}
    monkeypatch.setattr(owneranswer, "item_hash", lambda item: "%x" % numbers[item])
    names = owneranswer.handles("tcp-q7m4", ["a", "b", "c", "a"])
    assert names[2] == "q7m4-105"
    assert names[0] != names[1] and names[0] == names[3]
    assert all(len(n) == len("q7m4-") + 5 and owneranswer.HANDLE_RE.fullmatch(n) for n in names[:2])


def test_the_list_prints_the_handle_of_each_item_and_the_default_first_when_it_cuts(world):
    """Replaces test_the_list_prints_a_handle_per_owner_item_and_the_default_first_when_it_cuts (U-1): the handles
    are those of the texts."""
    home, proj, runs, queue = world
    items, _ = ownerwait.collect(home, queue, runs)
    owner = [it for it in items if it.kind == "owner"]
    assert [it.handle for it in owner] == [h(proj, REGION), h(proj, LONG), h(proj, PLAIN)]
    lines = ownerwait.render(items, 0)
    assert "%s %s  %s  [project session]" % (proj.code, h(proj, REGION), REGION) in lines
    cut = next(ln for ln in lines if ln.startswith("%s %s  " % (proj.code, h(proj, LONG))))
    assert cut.split("  ")[1].startswith("Default: keep it and mark it as a later revision; 2026-11-23 owner: chapter 5")
    assert len(cut.split("  ")[1]) <= ownerwait.TEXT_MAX
    assert owner[1].text == ownerwait._short(LONG)          # the text of the owner page and its take-default stays


def test_the_handle_of_his_list_still_names_its_item_after_another_one_was_settled(world, capsys):
    """U-1, the case of the review: he answers the first item, the project settles it, he answers the second from
    the same list. The note carries the text of the second item, never of the one that moved up."""
    home, proj, runs, queue = world
    first, second, third = h(proj, REGION), h(proj, LONG), h(proj, PLAIN)
    assert cli.main(["owner", "answer", first, "--default"]) == 0
    (Path(proj.path) / "OPEN.md").write_text(OPEN.replace("- %s" % REGION, "- [x] %s" % REGION), encoding="utf-8")
    items, _ = ownerwait.collect(home, queue, runs)
    assert [it.handle for it in items if it.kind == "owner"] == [second, third]          # nothing moved
    capsys.readouterr()
    assert cli.main(["owner", "answer", second, "--default"]) == 0
    note = notes_of(proj)[-1]
    assert "Item: %s" % LONG in note and PLAIN not in note
    assert "Answer: take the Default: keep it and mark it as a later revision" in note


def test_a_handle_whose_item_was_settled_or_rewritten_is_refused(world, capsys):
    home, proj, runs, queue = world
    first, third = h(proj, REGION), h(proj, PLAIN)
    path = Path(proj.path) / "OPEN.md"
    path.write_text(OPEN.replace("- %s" % REGION, "- [x] %s" % REGION), encoding="utf-8")
    assert cli.main(["owner", "answer", first, "--default"]) == 2
    assert "the item was settled or rewritten since the list" in capsys.readouterr().err
    path.write_text(OPEN.replace(PLAIN, PLAIN + ". Default: the first partner"), encoding="utf-8")
    assert cli.main(["owner", "answer", third, "--default"]) == 2
    err = capsys.readouterr().err
    assert "settled or rewritten" in err and err.count("\n") == 1
    assert notes_of(proj) == []


def test_an_item_answered_before_is_refused_a_second_answer(world, capsys):
    home, proj, runs, queue = world
    first = h(proj, REGION)
    assert cli.main(["owner", "answer", first, "--default"]) == 0
    capsys.readouterr()
    assert cli.main(["owner", "answer", first, "--word", "eu-nl"]) == 2
    err = capsys.readouterr().err
    assert "was answered at" in err and "Decide the region for the move" in err
    assert len(notes_of(proj)) == 1


def test_the_answer_line_prints_the_start_of_the_item(world, capsys):
    home, proj, runs, queue = world
    assert cli.main(["owner", "answer", h(proj, LONG), "--default"]) == 0
    out = capsys.readouterr().out.strip()
    start = owneranswer.shown(LONG)
    assert start.startswith("2026-11-23 owner: chapter 5 (development and test") and len(start) <= owneranswer.SHOWN
    assert out.startswith('%s "%s": answer written to %s' % (h(proj, LONG), start, proj.code))
    assert "its next session prompt shows it" in out


def test_two_lines_with_the_same_text_share_a_handle_and_get_one_answer(world, capsys):
    home, proj, runs, queue = world
    (Path(proj.path) / "OPEN.md").write_text("## Owner\n\n- %s\n- %s\n" % (FLAVOR, FLAVOR), encoding="utf-8")
    name = owneranswer.handle(proj.code, FLAVOR)
    assert cli.main(["owner", "answer", name, "--default"]) == 0          # one text, one answer for both lines
    assert len(notes_of(proj)) == 1


def test_a_parked_or_closed_project_takes_no_answer(world, capsys):
    """U-6 of the review: the filter on active projects had no test."""
    home, proj, runs, queue = world
    name = h(proj, REGION)
    projects.close(home, proj.code, force=True)
    assert cli.main(["owner", "answer", name, "--default"]) == 2
    assert "no active project has this code" in capsys.readouterr().err
    assert notes_of(proj) == []


# --------------------------------------------------------------------------- the answers


def test_default_answers_several_items_with_one_note_each_by_their_text_handles(world, capsys):
    """Replaces test_default_answers_several_items_with_one_note_each (U-1)."""
    home, proj, runs, queue = world
    h1, h2 = h(proj, REGION), h(proj, LONG)
    assert cli.main(["owner", "answer", h1, h2, "--default"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert [ln.split(" ")[0] for ln in out] == [h1, h2] and all("its next session prompt shows it" in ln for ln in out)
    first, second = notes_of(proj)
    assert first.startswith("# owner answer %s\n" % h1)
    assert "Item: %s" % REGION in first and "Answer: take the Default: eu-de" in first
    assert "Item: %s" % LONG in second and "Answer: take the Default: keep it and mark it as a later revision" in second
    assert ownerword.stamped(first) and 'owner\'s word: "default", ' in first


def test_word_answers_one_item_with_his_words_by_its_text_handle(world, capsys):
    """Replaces test_word_answers_one_item_with_his_words (U-1)."""
    home, proj, runs, queue = world
    assert cli.main(["owner", "answer", h(proj, PLAIN), "--word", "нет, подписывает первый партнёр"]) == 0
    capsys.readouterr()
    (note,) = notes_of(proj)
    assert "Item: %s" % PLAIN in note and "Answer: нет, подписывает первый партнёр" in note
    assert 'owner\'s word: "нет, подписывает первый партнёр", ' in note and ownerword.stamped(note)


def test_an_answered_item_leaves_his_list_and_the_handles_of_the_others_stay(world):
    """Replaces test_an_answered_item_leaves_his_list_until_the_project_settles_it (U-1)."""
    home, proj, runs, queue = world
    owneranswer.answer(home, [h(proj, REGION)], default=True, now=NOW)
    items, _ = ownerwait.collect(home, queue, runs)
    assert [it.source for it in items if it.kind == "owner"] == [LONG, PLAIN]
    assert [it.handle for it in items if it.kind == "owner"] == [h(proj, LONG), h(proj, PLAIN)]
    everything, _ = ownerwait.collect(home, queue, runs, view="all")
    assert [it.quiet for it in everything if it.kind == "owner"] == [True, False, False]
    (Path(proj.path) / "OPEN.md").write_text(OPEN.replace("- %s" % REGION, "- [x] %s" % REGION), encoding="utf-8")
    items, _ = ownerwait.collect(home, queue, runs, view="all")
    assert [it.source for it in items if it.kind == "owner"] == [LONG, PLAIN]


def refusals(proj):
    return [(["q7m4", "--default"], "a handle reads like q7m4-417"),
            (["q7m4-3", "--default"], "a handle reads like q7m4-417"),
            (["zz99-417", "--default"], "no active project has this code"),
            ([h(proj, PLAIN), "--default"], "names no Default: answer it with --word"),
            ([h(proj, REGION), h(proj, LONG), "--word", "да"], "--word answers one item"),
            ([h(proj, REGION)], "give --default or --word TEXT"),
            ([h(proj, REGION), "--default", "--word", "да"], "give --default or --word TEXT")]


def test_each_refusal_is_one_line_and_writes_nothing(world, capsys):
    """Replaces test_a_refusal_is_one_line_and_writes_nothing (U-1): the same refusals with text handles; a handle
    of the old shape (q7m4-3) is refused by its shape."""
    home, proj, runs, queue = world
    for argv, said in refusals(proj):
        assert cli.main(["owner", "answer", *argv]) == 2, argv
        err = capsys.readouterr().err
        assert said in err and err.count("\n") == 1 and err.startswith("awb owner answer: "), argv
    assert notes_of(proj) == []


def test_a_bad_handle_in_a_batch_writes_no_note(world, capsys):
    """Replaces test_a_bad_handle_in_a_batch_writes_no_note_at_all (U-1)."""
    home, proj, runs, queue = world
    assert cli.main(["owner", "answer", h(proj, REGION), h(proj, PLAIN), "--default"]) == 2
    assert notes_of(proj) == [] and owneranswer.answered(home, proj.code) == {}


def test_the_work_user_answers_and_has_no_status(world, monkeypatch, capsys):
    """Replaces test_the_work_user_may_answer_and_has_no_status (U-1)."""
    home, proj, runs, queue = world
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    assert cli.main(["owner", "answer", h(proj, REGION), "--default"]) == 0
    assert len(notes_of(proj)) == 1
    assert cli.main(["owner", "status"]) == 2
