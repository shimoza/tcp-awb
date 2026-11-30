"""A secret of a customer tenant in the user_data_text of its keyed helper (the owner's word of 2026-11-30, tcp-bytg
ask 2026-11-30-tcp-bytg-6).

On a customer tenant in write mode with a helper key, the user_data_text of the keyed helper create of a lab run may
carry `{{secret:NAME}}` for a secret of that tenant (`awb/tenant/ALIAS/secret/NAME`) beside obs-ak and obs-sk; the key
service fills it. The value is masked, plain, in base64 and in JSON form, in every answer of every call of the run,
also in a later console output, and so in the run log the client writes from those answers. A test tenant keeps the
rule of findings F1 and F2; an unknown name is refused. Every value here is invented.
"""
from __future__ import annotations

import base64
import json

import pytest

from awb.tcp import keys, labadmin
from tests.test_tw_helper_key import (HELPER_AK, HELPER_SK, HELPER_STORE, PROJECT, SERVERS, Platform,  # noqa: F401
                                      with_store)
from tests.test_tw_tenant_write import KEYED, WRITE_AK, WRITE_SK, lab, log_text, start_run, world  # noqa: F401

SECRET_NAME = "veeam-enc"
SECRET = "Invented" + "-Veeam-" + "Pass-4711"
SECRET_STORE = dict(HELPER_STORE, **{"%s/secret/%s" % (KEYED, SECRET_NAME): SECRET})
TEXT = ("#!/bin/sh\nAK='{{secret:obs-ak}}'\nSK='{{secret:obs-sk}}'\n"
        "extract -restore -password '{{secret:%s}}'\n" % SECRET_NAME)
SERVER_ID = "%08x-cccc-4ccc-8ccc-%012x" % (0x7c8d9eaf, 0x777788889999)
SYSTEM_DISK = "%08x-aaaa-4bbb-8ccc-%012x" % (0x5e6f7a8b, 0x444455556666)
CONSOLE = "/v2.1/{project_id}/servers/%s/action" % SERVER_ID


@pytest.fixture
def platform(monkeypatch):
    p = Platform()

    def send(svc, signer, run_id, method, service, path, query, body, headers, scope, held_token, held_cred, **_k):
        p.seen.append((method, service, path, body))
        if method == "POST" and path.endswith("/cloudservers"):
            p.user_data = (body or {}).get("server", {}).get("user_data", "")
            return 200, {}, json.dumps({"serverIds": [SERVER_ID]}).encode(), path
        if method == "POST" and path == CONSOLE:
            # the helper echoes its script and the password in its boot log, plain and in base64
            out = "pw=%s b64=%s key=%s" % (SECRET, base64.b64encode(SECRET.encode()).decode(), HELPER_SK)
            return 200, {}, json.dumps({"output": out}).encode(), path
        if method == "GET" and path.endswith("/cloudservers/" + SERVER_ID):
            # the read of the keyed hold: the server and its system disk
            row = {"id": SERVER_ID, "os-extended-volumes:volumes_attached": [{"id": SYSTEM_DISK, "bootIndex": "0"}]}
            return 200, {}, json.dumps({"server": row}).encode(), path
        return 404, {}, b"{}", path

    monkeypatch.setattr(labadmin, "_send", send)
    monkeypatch.setattr(keys, "public_image", lambda *a, **k: True)
    return p


def create(w, run, text=TEXT):
    body = {"server": {"name": "migr-helper", "user_data_text": text}}
    return lab(w, "lab_call", tenant=KEYED, run=run, method="POST", service="ecs", path=SERVERS, body=body)


def test_secret_the_text_gets_the_secret_and_the_helper_key_never_the_write_key(world, platform):
    w = world
    with_store(w, SECRET_STORE)
    run = start_run(w, KEYED)
    a = create(w, run)
    assert a["ok"] and a["status"] == 200, a
    sent = base64.b64decode([s for s in platform.seen if s[0] == "POST"][0][3]["server"]["user_data"]).decode()
    assert "-password '%s'" % SECRET in sent and HELPER_SK in sent
    assert WRITE_AK not in sent and WRITE_SK not in sent and "{{secret" not in sent
    text = json.dumps(a)
    for value in (SECRET, HELPER_SK, platform.user_data):
        assert value not in text


def test_secret_a_later_console_output_masks_the_secret_in_every_form(world, platform):
    w = world
    with_store(w, SECRET_STORE)
    run = start_run(w, KEYED)
    assert create(w, run)["ok"]
    a = lab(w, "lab_call", tenant=KEYED, run=run, method="POST", service="ecs", path=CONSOLE,
            body={"os-getConsoleOutput": {"length": 100}})
    assert a["ok"], a
    text = json.dumps(a)
    assert "pw=" in text and SECRET not in text and HELPER_SK not in text
    for form in keys.secret_forms(SECRET):
        assert form not in text
    log = log_text(w)
    assert SECRET not in log and base64.b64encode(SECRET.encode()).decode() not in log
    end = lab(w, "lab_run", tenant=KEYED, action="end")
    assert SECRET not in json.dumps(end)


def test_secret_an_unknown_name_is_refused(world, platform):
    w = world
    with_store(w, SECRET_STORE)
    run = start_run(w, KEYED)
    a = create(w, run, TEXT.replace(SECRET_NAME, "no-such-secret"))
    assert not a["ok"] and "awb/tenant/%s/secret/NAME" % KEYED in a["error"], a
    assert [s for s in platform.seen if s[0] == "POST"] == []


def test_secret_without_a_helper_key_the_secret_is_refused(world, platform):
    w = world
    store = {k: v for k, v in SECRET_STORE.items() if "/helper/" not in k}
    with_store(w, store)
    run = start_run(w, KEYED)
    a = create(w, run, "#!/bin/sh\nP='{{secret:%s}}'\n" % SECRET_NAME)
    assert not a["ok"] and "helper" in a["error"], a
    assert [s for s in platform.seen if s[0] == "POST"] == []


def test_secret_a_secret_of_a_customer_tenant_fills_no_other_field(world, platform):
    w = world
    with_store(w, SECRET_STORE)
    run = start_run(w, KEYED)
    a = lab(w, "lab_call", tenant=KEYED, run=run, method="POST", service="ecs", path=SERVERS,
            body={"server": {"name": "x", "adminPass": "{{secret:%s}}" % SECRET_NAME}})
    assert not a["ok"] and "secret" in a["error"], a
    assert [s for s in platform.seen if s[0] == "POST"] == []


def test_secret_a_test_tenant_keeps_the_rule_of_f1_and_f2():
    lab_pair = {"ak": "AKLAB" + "INVENTEDKEY", "sk": "sk-lab-" + "invented-key"}
    body = {"server": {"name": PROJECT + "-reader", "user_data_text": "P='{{secret:%s}}'\n" % SECRET_NAME}}
    with pytest.raises(keys.Refused) as err:
        keys.with_user_data(body, "POST", "ecs", SERVERS, lab_pair, project=PROJECT, region="eu-de",
                            fill_pairs={"lab": lab_pair}, alias="test-1", text_secrets={SECRET_NAME: SECRET})
    assert "takes no reference" in str(err.value)


def test_secret_a_secret_with_a_line_break_is_refused():
    pair = {"ak": HELPER_AK, "sk": HELPER_SK}
    body = {"server": {"name": PROJECT + "-h", "user_data_text": "P='{{secret:%s}}'\n" % SECRET_NAME}}
    with pytest.raises(keys.Refused) as err:
        keys.with_user_data(body, "POST", "ecs", SERVERS, pair, project=PROJECT, region="eu-de",
                            fill_pairs={"helper": pair}, alias="cust-1", fill_role="helper",
                            text_secrets={SECRET_NAME: "two\nlines"})
    assert "one line" in str(err.value)


def test_secret_status_lists_the_secret_of_a_customer_tenant_in_write_mode_only(world, capsys):
    # tcp-bytg ask 7: awb keys status showed "secrets: -" for the customer tenant after the owner's unlock, because
    # the unlock left out every secret of a read-only tenant, in write mode too
    from tests.test_tw_tenant_write import READONLY
    w = world
    with_store(w, SECRET_STORE)
    status = keys.request(w.svc.admin_path, {"op": "status"})
    assert status["tenants"][KEYED]["secrets"] == [SECRET_NAME]
    keys._print_summary(status["tenants"])
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith(KEYED + " ")][0]
    assert "secrets: %s" % SECRET_NAME in line and SECRET not in line
    with_store(w, SECRET_STORE, {"readonly": READONLY})
    assert keys.request(w.svc.admin_path, {"op": "status"})["tenants"][KEYED]["secrets"] == []
