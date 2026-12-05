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
from tests.test_lr_lab_runs import fake, lab_call, run_op, session, svc  # noqa: F401

PATH = "/v1/{project_id}/cloudservers"
PROJECT = "tcp-ab2c"
AK, SK = "AKSQLFAKEKEY", "sk-sql-fake-secret"
LAB_PAIR = {"ak": "AKLABFAKEKEY", "sk": "sk-lab-fake-secret"}
PAIR = {"ak": AK, "sk": SK}                  # the key of awb-sqlserver (role sqlserver)
ROLES = {"lab": LAB_PAIR, "sqlserver": PAIR}
BUCKET = sqlbackup.BUCKET
PARAMS = {"bucket": BUCKET, "region": "eu-de", "key": PROJECT + "/sqltest/awbtest.bak", "size_mb": "1024"}
RECIPE = Path(__file__).resolve().parent.parent / "recipes" / "sql-backup-obs.json"


def spec(**change) -> dict:
    return {"name": "sqlbackup", "params": dict(PARAMS, **change)}


def create(server: dict, **kw):
    kw.setdefault("fill_pairs", ROLES)
    return keys.with_user_data({"server": dict({"name": "lab-sql"}, **server)}, "POST", "ecs", PATH, LAB_PAIR, **kw)


def test_the_sqlserver_key_is_filled_only_into_the_template_never_the_lab_key():
    """Replaces test_the_key_is_filled_only_into_the_template_of_the_service: the key filled is the one of the IAM
    user awb-sqlserver (role sqlserver), never the lab key of the tenant (S1 of REVIEW-SQLBACKUP-F5, the owner's word
    of 2026-11-28); a tenant without that key is refused."""
    body, filled = create({"user_data_script": spec()}, project=PROJECT, region="eu-de")
    server = body["server"]
    assert filled and "user_data_script" not in server
    text = base64.b64decode(server["user_data"]).decode("utf-8")
    want = sqlbackup.from_params(PARAMS).replace("{{secret:obs-ak}}", AK).replace("{{secret:obs-sk}}", SK)
    assert text == want and "{{secret" not in text
    assert LAB_PAIR["ak"] not in text and LAB_PAIR["sk"] not in text
    template = sqlbackup.from_params(PARAMS)
    assert AK not in template and SK not in template and template.count("{{secret:") == 2
    with pytest.raises(keys.Refused, match="no sqlserver key: the owner runs awb tenant sqlserver tcp-10503"):
        create({"user_data_script": spec()}, project=PROJECT, region="eu-de", fill_pairs={"lab": LAB_PAIR},
               alias="tcp-10503")


def test_a_project_text_with_a_reference_is_still_refused():
    for text in ("CREATE CREDENTIAL x WITH SECRET = '{{secret:obs-ak}}:{{secret:obs-sk}}'",
                 "#!/bin/sh\nsqlcmd -Q \"{{secret:obs-sk}}\"\n"):
        with pytest.raises(keys.Refused):
            create({"user_data_text": text}, project=PROJECT, region="eu-de")
    with pytest.raises(keys.Refused, match="obs-ak"):
        create({"user_data": base64.b64encode(b"{{secret:obs-ak}}").decode()}, project=PROJECT)


@pytest.mark.parametrize("change", [{"bucket": PROJECT + "-lab-20261128-abcd"}, {"bucket": "awb-sqlserver-lab2"},
                                    {"key": "tcp-zz9z/sqltest/a.bak"}, {"key": "sqltest/a.bak"},
                                    {"key": PROJECT + "x/a.bak"}])
def test_a_bucket_other_than_the_shared_one_or_a_key_outside_the_project_is_refused(change):
    """Replaces test_a_bucket_other_than_the_run_bucket_is_refused and
    test_a_lab_run_of_the_projects_scripts_takes_only_a_bucket_that_run_made: the backup goes only into
    awb-sqlserver-lab, under the project's code."""
    with pytest.raises(keys.Refused, match="user_data_script sqlbackup"):
        create({"user_data_script": spec(**change)}, project=PROJECT, region="eu-de")
    with pytest.raises(keys.Refused, match="user_data_script sqlbackup"):
        create({"user_data_script": spec()}, region="eu-de")


def test_the_lab_call_hands_the_roles_of_the_tenant_to_the_fill(session, monkeypatch):
    """Replaces test_the_lab_call_hands_the_live_buckets_of_the_open_run_to_the_check: the lab run hands the key
    roles of the tenant, so the fill can take the sqlserver key."""
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    seen = {}

    def capture(body, *a, **kw):
        seen.update(kw)
        raise keys.Refused("stop here")

    monkeypatch.setattr(keys, "with_user_data", capture)
    out = lab_call(svc, uid, "POST", "ecs", PATH, run, body={"server": {"name": "x", "user_data_script": spec()}})
    assert not out["ok"] and "fill_pairs" in seen and seen["alias"]


def test_a_session_reads_only_its_own_prefix_of_the_shared_bucket():
    read = keys.Service._obs_read_ok
    assert read(BUCKET, PROJECT + "/sqltest/a.bak.result.json", {}, PROJECT)
    assert not read(BUCKET, "tcp-zz9z/sqltest/a.bak", {}, PROJECT)
    assert not read(BUCKET, "", {}, PROJECT) and not read(BUCKET, "x", {}, None)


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


def test_the_server_script_sends_the_key_on_stdin_only_and_scrubs_every_form_of_it():
    """Replaces test_the_server_script_sends_the_key_on_stdin_only_and_scrubs_what_leaves: scrub takes the key also
    as the pair AK:SK, in another case, broken over lines and in base64 (S9 of REVIEW-SQLBACKUP-F5)."""
    text = sqlbackup.from_params(PARAMS).replace("{{secret:obs-ak}}", AK).replace("{{secret:obs-sk}}", SK)
    assert text.rstrip().endswith("main()")
    ns = _module(text)
    sql = ns["backup_sql"](AK, SK)
    order = [sql.index(w) for w in ("CREATE CREDENTIAL", "BACKUP DATABASE", "RESTORE VERIFYONLY")]
    assert order == sorted(order) and "SECRET = '%s:%s'" % (AK, SK) in sql
    assert "s3://obs.eu-de.otc.t-systems.com/%s/%s/sqltest/awbtest.bak" % (BUCKET, PROJECT) in sql
    assert "DROP CREDENTIAL" in ns["drop_sql"]()
    calls = []
    ns["run"] = lambda argv, timeout=600, stdin=None, env=None: calls.append((argv, stdin, env)) or (0, "")
    ns["sqlcmd"](sql, "pw-of-the-box", 60)
    argv, stdin, env = calls[0]
    assert AK not in " ".join(argv) and SK not in " ".join(argv) and "pw-of-the-box" not in " ".join(argv)
    assert stdin == sql and env == {"SQLCMDPASSWORD": "pw-of-the-box"}
    assert ns["scrub"]("Msg 1: %s:%s failed" % (AK, SK)) == "Msg 1: [secret] failed"
    assert ns["scrub"]("a %s b" % SK.upper()) == "a [secret] b"
    assert ns["scrub"]("a %s\n  %s b" % (SK[:7], SK[7:])) == "a [secret] b"
    assert ns["scrub"](base64.b64encode(SK.encode()).decode()) in ("[secret]", "[secret]=", "[secret]==")
    assert ns["scrub"]("Msg 3201 Cannot open backup device") == "Msg 3201 Cannot open backup device"
    assert ns["q"]("a'b") == "'a''b'"
    assert "DECLARE @left int = %d;" % (1024 * 128) in ns["fill_sql"]()      # one page of 8000 bytes per row
    assert all(AK not in p and SK not in p for p in (ns["fill_sql"](), ns["drop_sql"]()))


def test_the_recipe_writes_into_the_shared_bucket_and_its_dry_run_shows_it():
    """Replaces test_the_recipe_names_the_script_and_its_dry_run_shows_it: the recipe makes no bucket of its own,
    the backup goes into awb-sqlserver-lab under the project's code."""
    r = lab.load(RECIPE)
    server = next(s for s in r["steps"] if s["id"] == "server")
    assert server["call"]["body"]["server"]["user_data_script"] == "${script:sqlbackup}"
    assert "user_data_text" not in json.dumps(r) and "{{secret" not in json.dumps(r)
    lines = "\n".join(lab.dry_run_lines(r, lab.params_of(r, []), PROJECT, "tcp-10503"))
    assert '"user_data_script": "<user_data of sqlbackup>"' in lines and "dry run: no call was made" in lines
    env = {"project": PROJECT, "region": "eu-de", "key": "sqltest/awbtest.bak", "size_mb": "1024"}
    assert lab.expand("${script:sqlbackup}", env) == {"name": "sqlbackup", "params": PARAMS}
    with pytest.raises(lab.Stop):
        lab.expand("${script:sqlbackup}", dict(env, size_mb="99999"))
    assert set(r["teardown"]) == {"server", "sg"}
    assert not [s for s in r["steps"] if s["do"] == "create" and s["call"]["service"] == "obs"]
    assert "/awb-sqlserver-lab/tcp-ab2c/sqltest/awbtest.bak.result.json" in lines


def test_the_image_is_pinned_by_a_tag_mcr_serves_and_checked_by_its_image_id():
    """Dev ask 2026-11-28-tcp-j5sy-2: mcr does not serve the manifest by digest, so TAG@DIGEST could not be pulled;
    the script pulls the tag and runs only the image whose id is the pinned one."""
    assert "@" not in sqlbackup.IMAGE and sqlbackup.IMAGE.endswith(":2022-CU28-ubuntu-22.04")
    assert sqlbackup.IMAGE_ID.startswith("sha256:") and len(sqlbackup.IMAGE_ID) == 71
    text = sqlbackup.from_params(PARAMS).replace("{{secret:obs-ak}}", AK).replace("{{secret:obs-sk}}", SK)
    ns = _module(text)
    calls = []

    def run(argv, timeout=600, stdin=None, env=None):
        calls.append(argv)
        if argv[:3] == ["docker", "image", "inspect"]:
            return 0, "sha256:" + "0" * 64 + "\n"
        return 0, ""

    ns["run"], ns["shutil"].which = run, (lambda name: "/usr/bin/" + name)
    assert "not the pinned one" in ns["docker_up"]("pw")
    assert not [a for a in calls if a[:2] == ["docker", "run"]]


def test_a_failed_image_pull_puts_its_own_output_into_the_result_scrubbed():
    """Dev ask 2026-11-28-tcp-j5sy-2: a keyed server has no console output, so the result carries the exit code and
    the last 400 characters of the step that failed, the key replaced."""
    text = sqlbackup.from_params(PARAMS).replace("{{secret:obs-ak}}", AK).replace("{{secret:obs-sk}}", SK)
    ns = _module(text)
    out = "Error response from daemon: manifest for mcr.microsoft.com/mssql/server unknown %s" % SK

    def run(argv, timeout=600, stdin=None, env=None):
        return (1, out) if argv[:2] == ["docker", "pull"] else (0, "")

    ns["run"], ns["shutil"].which = run, (lambda name: "/usr/bin/" + name)
    why = ns["docker_up"]("pw")
    assert "could not be pulled (see detail)" in why
    detail = ns["DETAIL"]
    assert detail["step"] == "docker pull" and detail["exit"] == 1
    assert "manifest for mcr.microsoft.com/mssql/server unknown" in detail["output"] and SK not in detail["output"]


def test_the_recipe_waits_for_the_result_with_get_never_head():
    """Dev ask 2026-11-28-tcp-j5sy-2: a HEAD of an object of the shared bucket answered 403 through the key service
    while a GET answered 200, so the run waited its whole budget; the wait and the reads are GETs."""
    r = lab.load(RECIPE)
    obs_steps = [s for s in r["steps"] if s["call"]["service"] == "obs"]
    assert obs_steps and all(s["call"]["method"] == "GET" for s in obs_steps)
    wait = next(s for s in r["steps"] if s["id"] == "result")
    assert wait["do"] == "wait" and wait["until"] == {"status": [200]}
    assert any(c["field"] == "backup_bytes" for c in r["checks"] if c.get("field"))


def test_the_wait_and_the_read_of_the_result_use_the_read_key():
    """Dev ask 2026-11-29-tcp-j5sy-1: the lab key got 403 from awb-sqlserver-lab (its policy names awb-sqlserver
    only) while the read key reads the project's prefix; the two reads of the result go with role read, and a role
    on a write is refused when the recipe loads."""
    r = lab.load(RECIPE)
    assert {s["id"]: s.get("role") for s in r["steps"] if s["call"]["service"] == "obs"} == {"result": "read",
                                                                                           "read": "read"}
    bad = json.loads(RECIPE.read_text(encoding="utf-8"))
    next(s for s in bad["steps"] if s["id"] == "subnet")["role"] = "lab"
    with pytest.raises(lab.LabError, match="role is read, for a GET or HEAD only"):
        lab.validate(bad)
    sent = []
    from types import SimpleNamespace

    handles = SimpleNamespace(mask=lambda value, *a, **k: value, handle=lambda *a, **k: "h-1", save=lambda: None,
                              drop=lambda *a, **k: None, rebind=lambda *a, **k: None)
    run = lab.Run(r, lab.params_of(r, []), PROJECT, "tcp-10503", Path("/nonexistent"), handles,
                  send=lambda req: sent.append(req) or {"ok": True, "status": 200, "data": {"result": "verified"}})
    run._plain(next(s for s in r["steps"] if s["id"] == "read"))
    assert sent[-1]["role"] == "read" and sent[-1]["method"] == "GET"


@pytest.mark.parametrize("reported", sqlbackup.IMAGE_IDS)
def test_the_image_id_is_taken_in_each_form_docker_reports_and_run_by_it(reported):
    """Dev ask 2026-11-29-tcp-j5sy-1: docker with the containerd image store reported the OCI manifest digest of the
    same image (4525e3...), not its config digest; each form of that one image is taken and the container is run
    by the id docker reported."""
    text = sqlbackup.from_params(PARAMS).replace("{{secret:obs-ak}}", AK).replace("{{secret:obs-sk}}", SK)
    ns = _module(text)
    calls = []

    def run(argv, timeout=600, stdin=None, env=None):
        calls.append(argv)
        if argv[:3] == ["docker", "image", "inspect"]:
            return 0, reported + "\n"
        return 0, ""

    ns["run"], ns["shutil"].which = run, (lambda name: "/usr/bin/" + name)
    ns["sqlcmd"] = lambda text, pw, timeout: (0, "")
    assert ns["docker_up"]("pw") == ""
    assert [a for a in calls if a[:2] == ["docker", "run"]][0][-1] == reported


def test_apt_get_waits_for_the_package_lock_and_never_for_cloud_init():
    """Dev ask 2026-11-28-tcp-j5sy-3: at the first boot another apt may hold the lock, so both apt-get calls wait
    for it up to ten minutes inside their own time limit and never ask for input. The script never waits for
    cloud-init: cloud-init runs it, the wait would never end."""
    text = sqlbackup.from_params(PARAMS).replace("{{secret:obs-ak}}", AK).replace("{{secret:obs-sk}}", SK)
    ns = _module(text)
    calls = []

    def run(argv, timeout=600, stdin=None, env=None):
        calls.append((argv, timeout, env))
        if argv[:3] == ["docker", "image", "inspect"]:
            return 0, sqlbackup.IMAGE_ID + "\n"
        return 0, ""

    ns["run"], ns["shutil"].which, ns["sqlcmd"] = run, (lambda name: None), (lambda *a, **kw: (0, ""))
    assert ns["docker_up"]("pw") == ""
    apt = [(argv, timeout, env) for argv, timeout, env in calls if argv[0] == "apt-get"]
    assert [argv[-1] for argv, _, _ in apt] == ["update", "docker.io"]
    for argv, timeout, env in apt:
        assert "DPkg::Lock::Timeout=600" in argv and argv[argv.index("DPkg::Lock::Timeout=600") - 1] == "-o"
        assert timeout > 600 and env == {"DEBIAN_FRONTEND": "noninteractive"}
    assert not [argv for argv, _, _ in calls if argv[0] == "cloud-init"]
    assert '"cloud-init"' not in text and "['cloud-init'" not in text


def test_a_failed_package_install_puts_its_own_output_into_the_result():
    """Dev ask 2026-11-28-tcp-j5sy-3: the output of apt-get is not dropped, the result names the step, its exit code
    and what it printed."""
    text = sqlbackup.from_params(PARAMS).replace("{{secret:obs-ak}}", AK).replace("{{secret:obs-sk}}", SK)
    ns = _module(text)
    out = "E: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 1234 (unattended-upgr)"

    def run(argv, timeout=600, stdin=None, env=None):
        return (100, out) if argv[0] == "apt-get" and argv[-1] == "docker.io" else (1, "") \
            if argv[:2] == ["systemctl", "start"] else (0, "")

    ns["run"], ns["shutil"].which = run, (lambda name: None)
    assert "docker could not be installed" in ns["docker_up"]("pw")
    detail = ns["DETAIL"]
    assert detail["step"] == "apt-get install docker.io" and detail["exit"] == 100
    assert "Could not get lock" in detail["output"]
