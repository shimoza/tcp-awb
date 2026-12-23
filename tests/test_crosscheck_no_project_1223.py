"""The nightly cross check starts its client in a project folder, since the prompt hook of a sealed host refuses a
call from any other place. For a copy whose outbox folder has no project (a customer code registered before its
first project) the folder was still the shared side: the call was refused, the run ended `failed`, the copy was
never marked and stood before every newer copy night after night (bug hunt of 2026-12-23)."""
from __future__ import annotations

import os
import time
from pathlib import Path

from awb import crosscheck, projects
from tests import fixtures as fx

CODE = "tcp-q7m4"


def _project(home, code=CODE, state="active") -> Path:
    folder = home.projects_root / code
    folder.mkdir(parents=True)
    rows = home.projects_register.read_text(encoding="utf-8") if home.projects_register.exists() \
        else "\t".join(projects.HEADER) + "\n"
    home.projects_register.write_text(rows + "\t".join(
        [code, "project", "none", "tcp", str(folder), projects.memory_key(folder), state, "2026-12-01"]) + "\n",
        encoding="utf-8")
    return folder


def _copy(home, code, name, age) -> None:
    folder = home.outbox / code
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("Nothing here.\n", encoding="utf-8")
    os.utime(folder / name, (time.time() - age, time.time() - age))


def test_a_copy_without_a_project_is_sent_from_an_active_project_and_the_run_goes_on(home):
    folder = _project(home)
    _copy(home, fx.CUSTOMER_CODE, "F-AB2C.md", 100)        # the older copy: a customer without a project
    _copy(home, CODE, "F-AB2D.md", 50)
    calls = []

    def send(system, user, cwd):
        calls.append(Path(cwd))
        if Path(cwd) == home.shared:        # the prompt hook of a sealed host there: the client ends with no answer
            raise crosscheck.CrossError("the client ended with exit 2 and no finished answer")
        return crosscheck.Answer("NONE")

    res = crosscheck.run(home, sender=send, canary=False)
    assert calls == [folder, folder]
    assert (res.end, res.files) == ("done", 2)


def test_the_folder_of_the_own_project_wins_and_a_closed_project_lends_none(home):
    other = _project(home, "tcp-ab2c")
    own = _project(home, CODE)
    assert crosscheck._client_cwd(home, CODE) == own
    assert crosscheck._client_cwd(home, fx.CUSTOMER_CODE) == other      # the first active one by its code
    home.projects_register.unlink()
    for folder in (other, own):
        folder.rmdir()
    _project(home, "tcp-ab2c", state="closed")
    assert crosscheck._client_cwd(home, fx.CUSTOMER_CODE) == home.shared
