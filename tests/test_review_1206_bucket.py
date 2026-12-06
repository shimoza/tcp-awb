"""Findings G2, G3, G5, G6 and G7 of the attacker review of 2026-12-06 (bucket layout and key service).

- G2: a put deleted and put again under the same key is fetched again, since its INDEX.md row says fetched "no";
  so is a put whose fetched mark failed (awb/tcp/fetch.py, awb/tcp/keys_exchange.py PUTS).
- G3: a take into in/ looks first and never replaces an original of the same name (serve_take_lab,
  serve_take_owner).
- G5: a project row without a created date never gets a folder that moves with the month (lab_folder).
- G6: an XML body is built only for the root of its own call (obs.request_body, cloud.Client.request).
- G7: a bucket PUT that answers 409 BucketAlreadyOwnedByYou is no "not created" row (awb cloud call).

Key services, buckets and projects are the stand-ins of the other test files; every name is an invented fixture name.
"""
from __future__ import annotations

import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from awb import obs
from awb.tcp import cloud, keys_exchange, xchg
from tests import fixtures as fx
from tests.test_bk1_put_keys import MemBucket, folder, index, put, rows, write
from tests.test_bk1_put_keys import clock, lab, owner_terminal, svc  # noqa: F401 (fixtures)
from tests.test_refused_write_not_made import _answer, _rows
from tests.test_refused_write_not_made import project as res_project  # noqa: F401 (fixture)
from tests.test_xchg import cust_project, lab_project, run  # noqa: F401 (fixtures)

CODE = "tcp-q7m4"
NOW = datetime.datetime(2026, 12, 6, 14, 32, 10, tzinfo=ZoneInfo("Europe/Berlin"))


# --------------------------------------------------------------------------- G2


def test_g2_a_put_deleted_and_put_again_under_the_same_key_is_fetched_again(svc, lab, cust_project, capsys, clock,
                                                                         tmp_path, owner_terminal):
    c = cust_project.code
    put([str(write(cust_project, "sizes.csv", "first,1\n")), "--kind", "sizing"], capsys)
    key = folder(c) + "sizing.csv"
    into = tmp_path / "fetched"
    code, out, err = run(["fetch", c, "--into", str(into)], capsys)
    assert code == 0 and "1 new file(s)" in out, err
    code, out, err = run(["xchg", "clean", c, "--go"], capsys)
    assert code == 0 and key not in lab.objects, err
    put([str(write(cust_project, "sizes.csv", "second,2\n")), "--kind", "sizing"], capsys)
    assert key in lab.objects and rows(lab, c)[0][2] == key and rows(lab, c)[0][-1] == "no"
    code, out, err = run(["fetch", c, "--into", str(into)], capsys)
    assert code == 0 and "1 new file(s)" in out, err
    assert any(f.read_text(encoding="utf-8") == "second,2\n" for f in into.iterdir()), "the new version is here"
    assert rows(lab, c)[0][-1] != "no"
    code, out, _ = run(["fetch", c, "--into", str(into)], capsys)
    assert code == 0 and "0 new file(s)" in out, "a row marked fetched is not taken again"


def test_g2_a_put_whose_fetched_mark_failed_is_fetched_once_more(svc, lab, cust_project, capsys, clock, tmp_path,
                                                                 owner_terminal):
    c = cust_project.code
    put([str(write(cust_project, "sizes.csv", "a,b\n")), "--kind", "sizing"], capsys)
    into = tmp_path / "fetched"
    assert run(["fetch", c, "--into", str(into)], capsys)[0] == 0
    # the mark did not arrive: the row says "no" although the local record knows the key
    text = lab.objects[index(c)].decode("utf-8")
    lab.objects[index(c)] = text.replace("| none | %s |" % rows(lab, c)[0][-1], "| none | no |").encode("utf-8")
    assert rows(lab, c)[0][-1] == "no"
    code, out, err = run(["fetch", c, "--into", str(into)], capsys)
    assert code == 0 and "1 new file(s)" in out, err


def test_g2_an_old_put_without_a_row_is_still_fetched_once(svc, lab, cust_project, capsys, clock, tmp_path,
                                                           owner_terminal):
    c = cust_project.code
    lab.objects["%s/from-session/2026-10-14/put-0123456789ab.md" % c] = b"An old put.\n"
    into = tmp_path / "fetched"
    assert "1 new file(s)" in run(["fetch", c, "--into", str(into)], capsys)[1]
    assert "0 new file(s)" in run(["fetch", c, "--into", str(into)], capsys)[1]
