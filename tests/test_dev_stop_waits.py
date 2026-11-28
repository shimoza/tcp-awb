"""UX review 2026-11-28, item 2: the development session still stopped and waited for "ок, работай дальше".

B-099 never held once: the replies before the nudges of 2026-11-27 waited for the session's own running work, asked
a housekeeping question or named their next step in words B-099 did not know. The phrases below are from those
replies; ids and codes are invented. The cases of B-099 stay in tests/test_dev_stop_next_step.py.
"""
from __future__ import annotations

import pytest

from awb import events, hooks
from tests.test_dev_stop_next_step import checkout, stop, world  # noqa: F401

WAITS = "you wait on your own running work"
HOUSE = "a yes or no question about housekeeping does not end the turn"
NEXT = "you named your next step: do it now"


@pytest.fixture
def running(world, monkeypatch):
    home, seen = world
    board = home.shared / "build"
    board.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(events, "folder", lambda p=None: board)
    return board, seen


@pytest.mark.parametrize("reply", [
    "Проверка C-301 ещё идёт. Как только она закончится, выложу релиз.\n\nСессия чистки перенесла 283 объекта.",
    "Обе сборки работают параллельно. Когда закончат, я вмержу и выложу их одним релизом.",
    "Импорт ещё идёт. Как закончится, посмотрю копии.",
    "```bash\nawb import tcp-q7m4 --redo\n```\nПока идёт проверка, эту команду не запускай.\n\n"
    "Твои шаги: 1. awb import tcp-q7m4 --redo",
    "The check runs. Once it ends I deploy.",
])
def test_a_reply_that_waits_while_its_own_check_runs_is_held(running, tmp_path, capsys, reply):
    board, seen = running
    events.start("check", "C-301", board=board)
    code, err = stop(checkout(tmp_path), tmp_path, reply, capsys)
    assert code == hooks.BLOCK and WAITS in err and "check C-301" in err and "awb build wait ID" in err
    assert err.count("\n") == 1
    assert len(seen) == 1 and seen[0][2] == "held-note" and seen[0][3] == ["next-step"]


def test_the_same_reply_passes_when_nothing_of_its_own_runs(running, tmp_path, capsys):
    board, seen = running
    reply = "Импорт ещё идёт. Как закончится, посмотрю копии."
    co = checkout(tmp_path)
    assert stop(co, tmp_path, reply, capsys) == (hooks.OK, "")
    events.start("lab", "lab-1", project="tcp-q7m4", board=board)             # a project's window is not its work
    events.start("ask", "2026-11-21-tcp-q7m4-13", project="tcp-q7m4", board=board)
    assert stop(co, tmp_path, reply, capsys) == (hooks.OK, "")
    events.start("task", "B-120", board=board)
    events.end("task", "B-120", "ok", board=board)                             # ended: nothing to wait for
    assert stop(co, tmp_path, reply, capsys) == (hooks.OK, "")
    assert seen == []


def test_a_reply_without_a_wait_passes_while_a_check_runs(running, tmp_path, capsys):
    board, _ = running
    events.start("check", "C-301", board=board)
    assert stop(checkout(tmp_path), tmp_path, "Done. The tests pass.\n\nYour steps: none", capsys) == (hooks.OK, "")


@pytest.mark.parametrize("reply", [
    "Ещё: у tcp-q7m4 строка Next длиннее 300 символов.\n\nСессии B-117 и B-118 закончили работу. Убрать их в архив?",
    "Готово.\n\nПочистить старые ветки?",
    "Both sessions ended. Archive them?",
])
def test_a_housekeeping_question_at_the_end_is_held(running, tmp_path, capsys, reply):
    _, seen = running
    code, err = stop(checkout(tmp_path), tmp_path, reply, capsys)
    assert code == hooks.BLOCK and HOUSE in err and "final report" in err
    assert len(seen) == 1


@pytest.mark.parametrize("reply", [
    "Сессии закончили работу. Убрать их в архив?\n\nТесты проходят, релиз выложен.",      # not the last paragraph
    "Архив собран и лежит в бакете.",                                                    # no question
    "Какой регион взять для переноса: eu-de или eu-nl?",                                 # a decision of his
    "Удалить том данных tcp-q7m4?",                                                      # a delete is asked
])
def test_another_question_or_an_archive_word_without_a_question_passes(running, tmp_path, capsys, reply):
    assert stop(checkout(tmp_path), tmp_path, reply, capsys) == (hooks.OK, "")


@pytest.mark.parametrize("reply", [
    "Цикл выкатки снова запущен. Следующие задачи: B-096, B-097 и B-109.",
    "Дальше беру шесть новых запросов от проектов.",
    "От tcp-q7m4 пришли ещё два вопроса. Займусь ими сейчас.",
    "Деплой запустится сам. Потом запущу projects sync и проверю копии.",
])
def test_the_next_step_phrases_of_the_replies_before_the_nudges_are_held(running, tmp_path, capsys, reply):
    code, err = stop(checkout(tmp_path), tmp_path, reply, capsys)
    assert code == hooks.BLOCK and NEXT in err


def test_stop_hook_active_and_a_desk_folder_still_pass(running, tmp_path, capsys):
    board, _ = running
    events.start("check", "C-301", board=board)
    reply = "Как только проверка закончится, выложу релиз."
    assert stop(checkout(tmp_path), tmp_path, reply, capsys, stop_hook_active=True) == (hooks.OK, "")
    desk = tmp_path / "desk"
    desk.mkdir()
    assert stop(desk, tmp_path, "Убрать их в архив?", capsys)[0] == hooks.OK
