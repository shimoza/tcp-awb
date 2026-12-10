"""The login names a key service signs with are masked as values (tcp-bvem ask 2026-12-10-1): the MRS
job-executions answer carried the IAM user of the admin login in `job_detail.user`, a Spark DESCRIBE line named it
as the table Owner and a YARN path as the user, each in the letter case of the platform. The class: field-name
masking missed a login that stands as a plain value, and the login of a run was masked in its exact case only.
Now the key service, the one process that holds the names, replaces every occurrence of them in any case
(labsecrets.mask_names), and the user fields of an MRS answer are masked by key. Every value here is invented."""
from __future__ import annotations

import json

from awb import labsecrets
from awb.tcp import keys, labadmin

LOGIN = "".join(("Zentro", "Lab7"))                 # an invented IAM user name, built at run time
DOMAIN = "".join(("tcp-dom", "ain-q7m4"))
PLATFORM_CASE = LOGIN.lower()
STORE = {"test-1/lab/ak": "AKLABFAKE", "test-1/lab/sk": "sk-lab-fake-secret",
         "test-1/login/domain": DOMAIN, "test-1/login/user": LOGIN, "test-1/login/password": "pw-fake-q7m4-x"}
DESCRIBE = "# detailed table information\nOwner                 \t%s\t\ncreated time\tthu dec 10 07:50:01 UTC 2026\n"
FREE = "stage name: collect at /srv/BigData/data1/nm/localdir/usercache/%s/appcache/application_1/x.py:40"


def _answer(name: str) -> dict:
    return {"ok": True, "status": 202, "headers": {},
            "data": {"job_detail": {"user": name, "job_name": "awbpollcluster", "job_state": "FINISHED",
                                    "arguments": "[--master, yarn]"}},
            "text": (DESCRIBE % name) + (FREE % name)}


def _gone(shown) -> None:
    text = json.dumps(shown)
    assert LOGIN.lower() not in text.lower(), "a login name is left"


def test_the_key_service_masks_its_login_names_in_a_json_field_a_describe_line_and_free_text(tmp_path):
    tenants = keys.collect(sorted(STORE), STORE.get)
    assert keys.login_names(tenants["test-1"]) == [DOMAIN, LOGIN]
    svc = keys.Service(tmp_path / "admin.sock", tmp_path / "call.sock", log_dir=tmp_path / "log")
    for name in (LOGIN, PLATFORM_CASE, LOGIN.upper()):
        shown = svc._mask(_answer(name), tenants["test-1"])
        _gone(shown)
        assert shown["data"]["job_detail"]["user"] == labsecrets.LOGIN
        assert "Owner                 \t[login]\t" in shown["text"]
        assert "usercache/[login]/appcache" in shown["text"]
        assert shown["data"]["job_detail"]["job_name"] == "awbpollcluster"


def test_a_lab_answer_masks_the_run_login_and_the_held_names_in_the_platform_case():
    login = {"domain": DOMAIN, "user": LOGIN, "password": "pw-fake-q7m4-x"}
    shown = labadmin.shorten_answer(_answer(PLATFORM_CASE), login, [])
    _gone(shown)
    assert shown["data"]["job_detail"]["user"] == labsecrets.LOGIN and "usercache/[login]/" in shown["text"]
    other = labadmin.shorten_answer({"ok": True, "text": DESCRIBE % PLATFORM_CASE}, {}, [], names=[LOGIN])
    assert "\t[login]\t" in other["text"]


def test_a_name_inside_a_longer_word_stays_and_the_count_says_how_many_places():
    text = "%s owns x; pre%s and %s_tmp stay; \"%s\"" % (PLATFORM_CASE, LOGIN, LOGIN, LOGIN.upper())
    out, n = labsecrets.mask_names(text, [LOGIN])
    assert n == 2 and out.startswith("[login] owns x") and out.endswith('"[login]"')
    assert "pre" + LOGIN in out and LOGIN + "_tmp" in out
    assert labsecrets.mask_names("short ab here", ["ab"]) == ("short ab here", 0)


def test_the_user_field_of_an_mrs_job_is_masked_by_key_without_the_name_list():
    body = json.dumps({"job_detail": {"user": "op-q7m4", "submit_user": "op-q7m4", "job_id": "j-1"}}, indent=1)
    out, counts = labsecrets.shorten(body)
    assert "op-q7m4" not in out and counts["login"] == 2 and '"job_id": "j-1"' in out
    nested = json.dumps({"user": {"name": "op-q7m4", "id": "u-1"}})
    assert "op-q7m4" not in labsecrets.shorten(nested)[0]
