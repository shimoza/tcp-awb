"""C-06, C-29, C-34 and C-35 of the correctness review of 2026-11-28 (awb/labclient.py, awb/tcp/labadmin.py,
awb/tcp/lab.py, tools/gen_docs.py). Every name, key and id here is invented."""
from __future__ import annotations

import pytest

from awb import labclient
from tests.test_lo_lab_obs import world  # noqa: F401 (fixture)

PROJECT = "tcp-q7m4"


@pytest.mark.parametrize("value", ["", ",", " , "])
def test_an_empty_keep_value_refuses_and_deletes_nothing(monkeypatch, tmp_path, capsys, value):
    """C-06: `--keep "$BUCKET"` with the variable unset sent `keep: []` and the end deleted the bucket."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(labclient, "_request", lambda *a, **k: pytest.fail("a request was sent"))
    assert labclient.run_main(["end", "--keep", value, "--project", PROJECT, "--tenant", "tcp-00001"]) \
        == labclient.EXIT_REFUSED
    assert "--keep names no bucket" in capsys.readouterr().err


def test_kept_drop_of_a_bucket_with_an_unrecorded_object(world):
    """C-29: a kept bucket that holds files a server wrote (the disk reader's files/ and manifest.json) answered 409
    on every drop and blocked `awb close`. The drop deletes every object of the kept bucket first."""
    from tests.test_lo_lab_obs import BUCKET, LAB, PROJECT as CODE, SESSION, make_bucket, start_run

    run = start_run(world)
    make_bucket(world, run)
    ended = world.svc._call_socket({"op": "lab_run", "action": "end", "tenant": LAB, "project": CODE,
                                    "keep": [BUCKET]}, SESSION, caller=CODE)
    assert ended["ok"] and [k["id"] for k in ended["kept"]] == [BUCKET], ended
    world.fake.buckets[BUCKET]["objects"]["files/Windows/setupact.log"] = {"data": b"row\n"}
    world.fake.buckets[BUCKET]["objects"]["manifest.json"] = {"data": b"{}"}
    dropped = world.svc._call_socket({"op": "lab_run", "action": "drop", "project": CODE, "name": BUCKET},
                                     SESSION, caller=CODE)
    assert dropped["ok"] and dropped["dropped"] is True, dropped
    assert BUCKET not in world.fake.buckets


@pytest.mark.parametrize("error", ["HTTP 409 BucketNotEmpty", "HTTP 400 Ecs.0114", "HTTP 400 ECS.0114"])
def test_the_client_shows_the_platform_code_of_a_failed_delete(error):
    """C-29: the client hid `HTTP 409 BucketNotEmpty` and a mixed-case code such as `Ecs.0114` behind "operation
    failed"; a code that could be a key stays hidden."""
    assert labclient._display_error(error) == error
    assert labclient._display_error("HTTP 403 AKLABPERMANENTFIXTURE") == "operation failed"


def test_the_reference_names_lab_kept_drop_and_keep(capsys):
    """C-35: `awb lab kept drop` and `--keep` were missing from the reference, the commands row and the help."""
    from pathlib import Path

    from awb.tcp import lab

    root = Path(__file__).resolve().parents[1]
    text = (root / "COMMANDS.md").read_text(encoding="utf-8")
    assert "### `awb lab kept drop NAME" in text
    assert "### `awb lab run end [--keep NAME[,NAME...]]" in text or "--keep NAME[,NAME...]" in text
    row = next(line for line in (root / "docs" / "commands-guide.md").read_text(encoding="utf-8").splitlines()
               if line.startswith("| `awb lab run start"))
    assert "`awb lab kept drop NAME`" in row and "--keep NAME[,NAME...]" in row
    assert "a second end tries again" not in row
    lab.main(["--help"])
    assert "awb lab kept drop NAME" in " ".join(capsys.readouterr().out.split())
    assert labclient.kept_main(["drop", "--help"]) == 0
    assert "every object in it first" in capsys.readouterr().out
