"""Dev ask 2026-11-28-tcp-j5sy-1: SQL Server 2022 in a container on a run ECS backs up with BACKUP TO URL into the
run's OBS bucket and checks it with RESTORE VERIFYONLY. The key reaches the server the way of the disk reader: the
key service renders its own template (awb/tcp/sqlbackup.py) from checked parameters and fills the key only into it;
a text of the project with a reference stays refused and the bucket is the run's. No loopback and no tenant: the
service functions are called in this process. Every key, id and name here is invented."""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from awb.tcp import keys, lab, sqlbackup
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import PROJECT as RUN_PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

PATH = "/v1/{project_id}/cloudservers"
PROJECT = "tcp-ab2c"
AK, SK = "AKSQLFAKEKEY", "sk-sql-fake-secret"
PAIR = {"ak": AK, "sk": SK}
BUCKET = PROJECT + "-lab-20261128-abcd"
PARAMS = {"bucket": BUCKET, "region": "eu-de", "key": "sqltest/awbtest.bak", "size_mb": "1024"}
RECIPE = Path(__file__).resolve().parent.parent / "recipes" / "sql-backup-obs.json"


def spec(**change) -> dict:
    return {"name": "sqlbackup", "params": dict(PARAMS, **change)}


def create(server: dict, **kw):
    return keys.with_user_data({"server": dict({"name": "lab-sql"}, **server)}, "POST", "ecs", PATH, PAIR, **kw)


def test_the_key_is_filled_only_into_the_template_of_the_service():
    body, filled = create({"user_data_script": spec()}, project=PROJECT, region="eu-de")
    server = body["server"]
    assert filled and "user_data_script" not in server
    text = base64.b64decode(server["user_data"]).decode("utf-8")
    want = sqlbackup.from_params(PARAMS).replace("{{secret:obs-ak}}", AK).replace("{{secret:obs-sk}}", SK)
    assert text == want and "{{secret" not in text
    template = sqlbackup.from_params(PARAMS)
    assert AK not in template and SK not in template and template.count("{{secret:") == 2
    assert "awb SQL Server backup test" in text and json.dumps(BUCKET)[1:-1] in text


def test_a_project_text_with_a_reference_is_still_refused():
    for text in ("CREATE CREDENTIAL x WITH SECRET = '{{secret:obs-ak}}:{{secret:obs-sk}}'",
                 "#!/bin/sh\nsqlcmd -Q \"{{secret:obs-sk}}\"\n"):
        with pytest.raises(keys.Refused):
            create({"user_data_text": text}, project=PROJECT, region="eu-de")
    with pytest.raises(keys.Refused, match="obs-ak"):
        create({"user_data": base64.b64encode(b"{{secret:obs-ak}}").decode()}, project=PROJECT)


@pytest.mark.parametrize("bucket", [PROJECT + "-tools", PROJECT + "-lab-x", "tcp-zz9z-lab-20261128-abcd",
                                    "shared-images", PROJECT + "-lab-20261128-abcd.x"])
def test_a_bucket_other_than_the_run_bucket_is_refused(bucket):
    with pytest.raises(keys.Refused, match="user_data_script sqlbackup"):
        create({"user_data_script": spec(bucket=bucket)}, project=PROJECT, region="eu-de")


def test_a_lab_run_of_the_projects_scripts_takes_only_a_bucket_that_run_made():
    mine = {PROJECT + "-made-by-run"}
    body, filled = create({"user_data_script": spec(bucket=PROJECT + "-made-by-run")}, project=PROJECT,
                          region="eu-de", run_buckets=mine)
    assert filled
    with pytest.raises(keys.Refused, match="bucket of this run"):
        create({"user_data_script": spec()}, project=PROJECT, region="eu-de", run_buckets=mine)
    with pytest.raises(keys.Refused, match="bucket of this run"):
        create({"user_data_script": spec()}, region="eu-de")


def test_the_lab_call_hands_the_live_buckets_of_the_open_run_to_the_check(session, monkeypatch):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    assert lab_call(svc, uid, "PUT", "obs", "/%s-sqlrun" % RUN_PROJECT, run)["created"] == ["obs bucket"]
    seen = {}

    def capture(body, *a, **kw):
        seen.update(kw)
        raise keys.Refused("stop here")

    monkeypatch.setattr(keys, "with_user_data", capture)
    out = lab_call(svc, uid, "POST", "ecs", PATH, run, body={"server": {"name": "x", "user_data_script": spec()}})
    assert not out["ok"] and seen["run_buckets"] == {"%s-sqlrun" % RUN_PROJECT}


@pytest.mark.parametrize("change", [
    {"size_mb": "0"}, {"size_mb": "10241"}, {"size_mb": "1e3"}, {"size_mb": "12;rev"}, {"key": "x.txt"},
    {"key": "../x.bak"}, {"key": "a//b.bak"}, {"key": "a'b.bak"}, {"key": "{{secret:obs-sk}}.bak"},
    {"region": "eu-de;id"}, {"bucket": BUCKET + "\n"}, {"size_mb": 1024},
])
def test_a_parameter_outside_its_pattern_is_refused(change):
    with pytest.raises(keys.Refused, match="user_data_script sqlbackup"):
        create({"user_data_script": spec(**change)}, project=PROJECT, region="eu-de")


def test_the_script_has_no_other_parameter():
    with pytest.raises(keys.Refused, match="user_data_script"):
        create({"user_data_script": {"name": "sqlbackup", "params": dict(PARAMS, image="evil/sql")}},
               project=PROJECT, region="eu-de")


def _module(text: str) -> dict:
    ns: dict = {"__name__": "sqlserver"}
    exec(compile(text.rstrip()[:-len("main()")], "sqlserver", "exec"), ns)
    return ns


def test_the_server_script_sends_the_key_on_stdin_only_and_scrubs_what_leaves():
    text = sqlbackup.from_params(PARAMS).replace("{{secret:obs-ak}}", AK).replace("{{secret:obs-sk}}", SK)
    assert text.rstrip().endswith("main()")
    ns = _module(text)
    sql = ns["backup_sql"](AK, SK)
    order = [sql.index(w) for w in ("CREATE CREDENTIAL", "BACKUP DATABASE", "RESTORE VERIFYONLY")]
    assert order == sorted(order) and "SECRET = '%s:%s'" % (AK, SK) in sql
    assert "s3://obs.eu-de.otc.t-systems.com/%s/sqltest/awbtest.bak" % BUCKET in sql
    assert "DROP CREDENTIAL" in ns["drop_sql"]()
    calls = []
    ns["run"] = lambda argv, timeout=600, stdin=None, env=None: calls.append((argv, stdin, env)) or (0, "")
    ns["sqlcmd"](sql, "pw-of-the-box", 60)
    argv, stdin, env = calls[0]
    assert AK not in " ".join(argv) and SK not in " ".join(argv) and "pw-of-the-box" not in " ".join(argv)
    assert stdin == sql and env == {"SQLCMDPASSWORD": "pw-of-the-box"}
    assert ns["scrub"]("Msg 1: %s:%s failed" % (AK, SK)) == "Msg 1: [secret]:[secret] failed"
    assert ns["q"]("a'b") == "'a''b'"
    assert "DECLARE @left int = %d;" % (1024 * 128) in ns["fill_sql"]()      # one page of 8000 bytes per row
    assert all(AK not in p and SK not in p for p in (ns["fill_sql"](), ns["drop_sql"]()))


def test_the_recipe_names_the_script_and_its_dry_run_shows_it():
    r = lab.load(RECIPE)
    server = next(s for s in r["steps"] if s["id"] == "server")
    assert server["call"]["body"]["server"]["user_data_script"] == "${script:sqlbackup}"
    assert "user_data_text" not in json.dumps(r) and "{{secret" not in json.dumps(r)
    lines = "\n".join(lab.dry_run_lines(r, lab.params_of(r, []), PROJECT, "tcp-10503"))
    assert '"user_data_script": "<user_data of sqlbackup>"' in lines and "dry run: no call was made" in lines
    env = {"name": BUCKET, "region": "eu-de", "key": "sqltest/awbtest.bak", "size_mb": "1024"}
    assert lab.expand("${script:sqlbackup}", env) == {"name": "sqlbackup", "params": PARAMS}
    with pytest.raises(lab.Stop):
        lab.expand("${script:sqlbackup}", dict(env, size_mb="99999"))
    assert set(r["teardown"]) == {"server", "sg"}
    assert next(s for s in r["steps"] if s["id"] == "bucket").get("keep")
