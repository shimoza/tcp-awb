"""`awb write out FILE` (V14 and V15, his yes of 2026-12-24): one command checks a text that leaves under his name, makes
its Russian copy from exactly this text, puts both into deliverables/ and prints the Russian text. It sends nothing.

The model is the fake of tests/test_translate.py. Every planted text is invented.
"""
from __future__ import annotations

import socket

import pytest

from awb import cli, translate
from tests.test_draft_gate import stop, turn  # noqa: F401
from tests.test_hooks import project, run_hook  # noqa: F401
from tests.test_translate import RUSSIAN, SOURCE, FakeModel, draft, use  # noqa: F401

NEW = SOURCE.replace("I checked the quota", "I compared the quota")
NEW_RUSSIAN = RUSSIAN.replace("Я проверил", "Я сравнил")


@pytest.fixture
def root(draft, monkeypatch):  # noqa: F811
    """A project whose text lies in notes/, the current folder being the project."""
    folder = draft.parent.parent
    (folder / "notes").mkdir()
    draft.rename(folder / "notes" / "offer.md")
    monkeypatch.chdir(folder)
    return folder


def model(monkeypatch, russian=RUSSIAN):
    fake = FakeModel({"ru": russian})
    use(monkeypatch, fake)
    return fake


def out(*args) -> int:
    return cli.main(["write", "out", *map(str, args)])


def placed(root) -> list[str]:
    return sorted(p.name for p in (root / "deliverables").iterdir())


def test_a_clean_text_ends_as_master_and_copy_with_the_whole_russian_text_printed(root, monkeypatch, capsys):
    fake = model(monkeypatch)
    assert out("notes/offer.md") == 0
    said = capsys.readouterr().out
    assert said.startswith(RUSSIAN)
    assert said[len(RUSSIAN):].splitlines() == [
        "", said[len(RUSSIAN):].splitlines()[1], "source: notes/offer.md", "master: deliverables/offer.md",
        "copy: deliverables/offer.ru.md", "nothing was sent"]
    assert "\nresult: 0 blocking, " in said
    assert (root / "deliverables" / "offer.md").read_text(encoding="utf-8") == SOURCE
    assert (root / "deliverables" / "offer.ru.md").read_text(encoding="utf-8") == RUSSIAN
    assert fake.bodies[0]["messages"][0]["content"] == SOURCE
    assert not (root / "notes" / "offer.ru.md").exists()


def test_a_file_in_the_folder_stays_there_at_any_depth(root, monkeypatch, capsys):
    model(monkeypatch)
    deep = root / "deliverables" / "part"
    deep.mkdir()
    (root / "notes" / "offer.md").rename(deep / "offer.md")
    assert out("deliverables/part/offer.md") == 0
    assert placed(root) == ["part"] and sorted(p.name for p in deep.iterdir()) == ["offer.md", "offer.ru.md"]
    said = capsys.readouterr().out
    assert "master: deliverables/part/offer.md" in said and "source:" not in said


@pytest.mark.parametrize("more, cls", [
    ("\nThe backup is a game changer.\n", "sales-tone"),
    ("\nFor you, not part of the text\nThe price is from the live page.\n", "owner-block"),
])
@pytest.mark.parametrize("mode", ["mail", "doc"])
def test_a_blocking_tell_refuses_with_its_line_and_nothing_is_placed(root, monkeypatch, capsys, more, cls, mode):
    fake = model(monkeypatch)
    (root / "notes" / "offer.md").write_text(SOURCE + more, encoding="utf-8")
    assert out("notes/offer.md", "--mode", mode) == 1
    said = capsys.readouterr().out
    assert "%s  " % cls in said and "nothing was placed" in said and "result: 0 blocking" not in said
    assert placed(root) == [] and fake.bodies == []


def test_a_text_under_reviews_loses_its_exemption_from_source_traces(root, monkeypatch, capsys):
    model(monkeypatch)
    (root / "reviews").mkdir()
    f = root / "reviews" / "offer.md"
    f.write_text(SOURCE + "\nThe price is 20 EUR (source: price page).\n", encoding="utf-8")
    assert cli.main(["write", "check", str(f)]) == 0
    assert out(f) == 1
    assert "source-trace" in capsys.readouterr().out and placed(root) == []


def test_a_russian_master_is_refused(root, monkeypatch, capsys):
    fake = model(monkeypatch)
    (root / "notes" / "offer.md").write_text(RUSSIAN, encoding="utf-8")
    assert out("notes/offer.md") == 1
    assert "the master never is" in capsys.readouterr().err
    assert placed(root) == [] and fake.bodies == []


def test_outside_a_project_it_refuses_and_a_scratch_file_goes_into_the_current_project(root, tmp_path, monkeypatch,
                                                                                       capsys):
    model(monkeypatch)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    (scratch / "answer.md").write_text(SOURCE, encoding="utf-8")
    monkeypatch.chdir(scratch)
    assert out("answer.md") == 1
    assert "this is no project" in capsys.readouterr().err
    assert [p.name for p in scratch.iterdir()] == ["answer.md"]
    monkeypatch.chdir(root)
    assert out(scratch / "answer.md") == 0
    assert placed(root) == ["answer.md", "answer.ru.md"]


@pytest.mark.parametrize("name", ["offer.md", "offer.ru.md"])
def test_a_file_this_command_did_not_write_is_never_replaced(root, monkeypatch, capsys, name):
    fake = model(monkeypatch)
    other = root / "deliverables" / name
    other.write_text("Other content.\n", encoding="utf-8")
    assert out("notes/offer.md") == 1
    assert "nothing was replaced" in capsys.readouterr().err
    assert placed(root) == [name] and other.read_text(encoding="utf-8") == "Other content.\n" and fake.bodies == []


def test_its_own_files_are_replaced_and_an_edit_of_either_is_kept(root, monkeypatch, capsys):
    model(monkeypatch)
    assert out("notes/offer.md") == 0
    (root / "notes" / "offer.md").write_text(NEW, encoding="utf-8")
    model(monkeypatch, NEW_RUSSIAN)
    assert out("notes/offer.md") == 0
    assert (root / "deliverables" / "offer.md").read_text(encoding="utf-8") == NEW
    assert (root / "deliverables" / "offer.ru.md").read_text(encoding="utf-8") == NEW_RUSSIAN
    (root / "notes" / "offer.md").write_text(SOURCE, encoding="utf-8")
    for name in ("offer.ru.md", "offer.md"):
        f = root / "deliverables" / name
        before = f.read_text(encoding="utf-8")
        f.write_text(before + "\nHis edit.\n", encoding="utf-8")
        assert out("notes/offer.md") == 1, name
        assert f.read_text(encoding="utf-8").endswith("His edit.\n")
        f.write_text(before, encoding="utf-8")


def test_a_copy_is_used_again_only_when_it_was_made_from_the_present_text(root, monkeypatch, capsys):
    (root / "reviews").mkdir()                                               # every spawned project has it
    f = root / "deliverables" / "offer.md"
    f.write_text(SOURCE, encoding="utf-8")
    first = model(monkeypatch)
    assert cli.main(["write", "translate", str(f), "--to", "ru"]) == 0      # the copy of the edit rounds counts
    capsys.readouterr()
    assert out(f) == 0 and len(first.bodies) == 1
    said = capsys.readouterr().out
    assert said.startswith(RUSSIAN) and "made from this text before" in said
    # the wording alone changed: every fact is the same and the old copy is still no copy of this text
    f.write_text(NEW, encoding="utf-8")
    second = model(monkeypatch, NEW_RUSSIAN)
    assert out(f) == 0 and len(second.bodies) == 1
    assert capsys.readouterr().out.startswith(NEW_RUSSIAN)


def test_without_a_model_the_prompt_is_written_and_verify_goes_on(root, monkeypatch, capsys):
    use(monkeypatch, None)
    assert out("notes/offer.md", "--mode", "mail") == 3
    said = capsys.readouterr().out
    assert said.count("\n") == 1 and said.startswith("not ready") and "result:" not in said
    assert "--mode mail --scope tcp --verify" in said and placed(root) == []
    prompt = (root / "reviews" / ".translate" / "offer.ru.prompt.md").read_text(encoding="utf-8")
    assert "awb write out" in prompt and "awb write translate" not in prompt
    staged = root / "reviews" / ".translate" / "out" / "offer.ru.md"
    assert str(staged) in prompt and SOURCE.strip() in prompt
    assert out("notes/offer.md", "--verify") == 1                           # nothing translated yet
    staged.write_text(RUSSIAN.replace("2,5", "3,5"), encoding="utf-8")
    assert out("notes/offer.md", "--verify") == 1                           # a lost number
    assert placed(root) == []
    staged.write_text(RUSSIAN, encoding="utf-8")
    capsys.readouterr()
    assert out("notes/offer.md", "--verify") == 0
    assert capsys.readouterr().out.startswith(RUSSIAN) and placed(root) == ["offer.md", "offer.ru.md"]


def test_verify_refuses_a_text_that_changed_since_the_prompt(root, monkeypatch, capsys):
    use(monkeypatch, None)
    assert out("notes/offer.md", "--verify") == 1
    assert out("notes/offer.md") == 3
    staged = root / "reviews" / ".translate" / "out" / "offer.ru.md"
    staged.write_text(RUSSIAN, encoding="utf-8")
    (root / "notes" / "offer.md").write_text(NEW, encoding="utf-8")
    capsys.readouterr()
    assert out("notes/offer.md", "--verify") == 1
    assert "no prompt was made from the present text" in capsys.readouterr().err
    assert out("notes/offer.md") == 3 and not staged.exists()               # the answer to the old text is gone
    assert out("notes/offer.md", "--verify") == 1 and placed(root) == []


def test_a_long_text_goes_part_by_part_and_an_answer_to_an_older_text_is_dropped(root, monkeypatch, capsys):
    monkeypatch.setattr(translate, "MAX_SOURCE_CHARS", 60)
    use(monkeypatch, None)
    f = root / "notes" / "plan.md"
    f.write_text("# One\n\nThe quota in eu-de is 20 vCPU for the lab.\n\n# Two\n\nThe disk has 40 GB in this region.\n",
                 encoding="utf-8")
    old = root / "reviews" / ".translate" / "plan.ru.part1.md"
    old.parent.mkdir(parents=True)
    old.write_text("# Старое\n\nКвота в eu-de 20 vCPU.\n", encoding="utf-8")
    assert out(f) == 3 and not old.exists()
    assert "each of the 2 prompts" in capsys.readouterr().out
    old.write_text("# Один\n\nКвота в eu-de 20 vCPU для лаборатории.\n", encoding="utf-8")
    old.with_name("plan.ru.part2.md").write_text("# Два\n\nДиск в этом регионе 40 GB.\n", encoding="utf-8")
    assert out(f, "--verify") == 0
    said = capsys.readouterr().out
    assert said.startswith("# Один\n") and "Диск в этом регионе 40 GB.\n\nresult: 0 blocking" in said


@pytest.mark.parametrize("answer", [RUSSIAN.replace("2,5", "3,5"), SOURCE])
def test_a_model_copy_with_a_lost_number_or_no_russian_is_refused(root, monkeypatch, capsys, answer):
    model(monkeypatch, answer)
    assert out("notes/offer.md") == 1
    said = capsys.readouterr()
    assert placed(root) == [] and "nothing was placed" in said.out + said.err and "result: 0 blocking" not in said.out


def test_a_text_that_changes_while_the_model_works_is_refused(root, monkeypatch, capsys):
    f = root / "notes" / "offer.md"
    fake = FakeModel({"ru": RUSSIAN})

    def slow(body, key):
        f.write_text(NEW, encoding="utf-8")
        return fake(body, key)
    use(monkeypatch, slow)
    assert out(f) == 1
    assert "changed while the command ran" in capsys.readouterr().err and placed(root) == []


def test_links_are_never_written_through(root, tmp_path, monkeypatch, capsys):
    model(monkeypatch)
    outside = tmp_path / "outside.md"
    outside.write_text("Other content.\n", encoding="utf-8")
    (root / "deliverables" / "offer.ru.md").symlink_to(outside)
    assert out("notes/offer.md") == 1
    (root / "deliverables" / "offer.ru.md").unlink()
    (root / "deliverables").rmdir()
    (root / "deliverables").symlink_to(tmp_path)
    assert out("notes/offer.md") == 1
    assert outside.read_text(encoding="utf-8") == "Other content.\n" and not (tmp_path / "offer.md").exists()


def test_it_opens_no_connection(root, monkeypatch, capsys):
    model(monkeypatch)

    def no(*a, **k):
        raise AssertionError("a connection")
    monkeypatch.setattr(socket.socket, "connect", no)
    assert out("notes/offer.md", "--mode", "mail") == 0
    assert capsys.readouterr().out.endswith("nothing was sent\n")


# ------------------------------------------------------------------------- the stop hook


def _said(master, blocking=0):
    return "Текст.\n\nresult: %d blocking, 1 reported\nmaster: %s\ncopy: x\nnothing was sent\n" % (blocking, master)


CLEAN = "Hello,\n\nI checked the quota in eu-de. It is 20 vCPU.\n\nBest regards\n"


@pytest.mark.parametrize("command, answer, error, code", [
    ("awb write out deliverables/mail-a.md --mode mail", _said("deliverables/mail-a.md"), False, 0),
    ("awb write out deliverables/mail-a.md --mode mail 2>&1", _said("deliverables/mail-a.md"), False, 0),
    ("awb write out deliverables/mail-a.md", _said("deliverables/mail-a.md"), False, 2),              # the mode
    ("awb write out deliverables/mail-a.md --mode mail", _said("deliverables/mail-a.md"), True, 2),   # refused
    ("awb write out deliverables/mail-a.md --mode mail", "not ready, no model gave the copy\n", False, 2),
    ("awb write out deliverables/b/mail-a.md --mode mail", _said("deliverables/b/mail-a.md"), False, 2),
    ("awb write out deliverables/mail-a.md --mode mail && sed -i s/20/30/ deliverables/mail-a.md",
     _said("deliverables/mail-a.md"), False, 2),
    ("awb write out deliverables/mail-a.md --mode mail > deliverables/mail-a.md",
     _said("deliverables/mail-a.md"), False, 2),
])
def test_the_stop_hook_takes_a_clean_run_as_the_check_of_that_file(project, turn, monkeypatch, capsys,  # noqa: F811
                                                                   command, answer, error, code):
    t = turn.write(project / "deliverables" / "mail-a.md", CLEAN).bash(command, answer, error=error)
    assert stop(project, t.reply("The mail is deliverables/mail-a.md."), monkeypatch, capsys)[0] == code


def test_a_change_after_the_run_is_held(project, turn, monkeypatch, capsys):  # noqa: F811
    path = project / "deliverables" / "mail-a.md"
    t = turn.write(path, CLEAN).bash("awb write out deliverables/mail-a.md --mode mail", _said("deliverables/mail-a.md"))
    t.write(path, CLEAN.replace("20", "30"))
    assert stop(project, t.reply("The mail is deliverables/mail-a.md."), monkeypatch, capsys)[0] == 2


def test_the_real_answer_of_the_command_satisfies_the_hook(project, turn, monkeypatch, capsys):  # noqa: F811
    model(monkeypatch, "Здравствуйте,\n\nя проверил квоту в eu-de. Она 20 vCPU.\n\nС уважением\n")
    t = turn.write(project / "deliverables" / "mail-a.md", CLEAN)
    monkeypatch.chdir(project)
    assert out("deliverables/mail-a.md", "--mode", "mail") == 0
    t.bash("awb write out deliverables/mail-a.md --mode mail", capsys.readouterr().out)
    assert stop(project, t.reply("The mail is deliverables/mail-a.md."), monkeypatch, capsys) == (0, "", "")
