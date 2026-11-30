"""The helper key of a customer tenant (the owner's word of 2026-11-30, tcp-bytg ask 2026-11-30-tcp-bytg-2).

A keyed server create (a `user_data_script` of the key service) on a customer tenant in write mode, inside a lab run,
is served only when the tenant holds a `helper` key in the store (`awb/tenant/ALIAS/helper/ak|sk`), a separate narrow
IAM user of the customer; `{{secret:obs-ak}}` and `{{secret:obs-sk}}` are then filled with that key and never with the
write key. Without it the create is refused with the line that names the owner's step. The guards of
REVIEW-SQLBACKUP-F5 stay: the helper key is masked in every answer of the run like the lab key, nothing the service
writes holds it and the plain call path still refuses user data, now naming the lab run. Every key, id and name here is
invented; the platform is a stand-in `_send`.
"""
from __future__ import annotations

import base64
import json

import pytest

from awb.tcp import diskreader, keys, labadmin
from tests.test_tw_tenant_write import (KEYED, PROJECT, READONLY, STORE, WRITE_AK, WRITE_LINE, WRITE_SK, call, lab,
                                        log_text, start_run, world)  # noqa: F401

HELPER_AK = "AKHELPER" + "INVENTED" + "ONE"
HELPER_SK = "sk-" + "helper-" + "invented-one"
HELPER_STORE = dict(STORE, **{"%s/helper/ak" % KEYED: HELPER_AK, "%s/helper/sk" % KEYED: HELPER_SK})
SETTINGS = {"readonly": READONLY, "tenant_write": WRITE_LINE}
SERVERS = "/v1/{project_id}/cloudservers"
VOLUME = "%08x-aaaa-4bbb-8ccc-%012x" % (0x1a2b3c4d, 0x111122223333)
SCRIPT = {"name": "diskreader", "params": {"bucket": PROJECT + "-kit", "region": "eu-de", "volume": VOLUME,
                                             "files": ""}}
ECHO = "/v1/{project_id}/cloudservers/echo"


class Platform:
    def __init__(self):
        self.seen: list[tuple] = []
        self.user_data = ""


@pytest.fixture
def platform(monkeypatch):
    p = Platform()

    def send(svc, signer, run_id, method, service, path, query, body, headers, scope, held_token, held_cred, **_k):
        p.seen.append((method, service, path, body))
        if method == "POST" and path.endswith("/cloudservers"):
            p.user_data = (body or {}).get("server", {}).get("user_data", "")
            return 200, {}, json.dumps({"serverIds": ["b" * 32]}).encode(), path
        if method == "GET" and path == ECHO:
            # a console output that prints the key, plain and in base64
            inner = base64.b64encode(("AK=%s SK=%s" % (HELPER_AK, HELPER_SK)).encode()).decode()
            return 200, {}, json.dumps({"output": "AK=%s SK=%s" % (HELPER_AK, HELPER_SK), "b64": inner}).encode(), path
        return 404, {}, b"{}", path

    monkeypatch.setattr(labadmin, "_send", send)
    monkeypatch.setattr(keys, "public_image", lambda *a, **k: True)
    return p


def with_store(w, store, settings=SETTINGS):
    a = keys.unlock(w.svc.admin_path, sorted(store), reader=lambda e: store[e], settings=dict(settings))
    assert a.get("ok", True), a


def create(w, run, server=None):
    body = {"server": dict({"name": PROJECT + "-migr-helper", "user_data_script": SCRIPT}, **(server or {}))}
    return lab(w, "lab_call", tenant=KEYED, run=run, method="POST", service="ecs", path=SERVERS, body=body)


def _filled(ak, sk):
    return diskreader.from_params(SCRIPT["params"]).replace("{{secret:obs-ak}}", ak).replace("{{secret:obs-sk}}", sk)


def test_helper_a_keyed_create_on_a_customer_tenant_gets_the_helper_key_never_the_write_key(world, platform):
    w = world
    with_store(w, HELPER_STORE)
    run = start_run(w, KEYED)
    a = create(w, run)
    assert a["ok"] and a["status"] == 200, a
    posts = [s for s in platform.seen if s[0] == "POST"]
    assert len(posts) == 1
    sent = base64.b64decode(posts[0][3]["server"]["user_data"]).decode("utf-8")
    assert sent == _filled(HELPER_AK, HELPER_SK)
    assert WRITE_AK not in sent and WRITE_SK not in sent
    text = json.dumps(a)
    for value in (HELPER_AK, HELPER_SK, WRITE_AK, WRITE_SK, platform.user_data):
        assert value not in text
    log = log_text(w)
    assert keys.USER_DATA_LOG in log
    for value in (HELPER_AK, HELPER_SK, WRITE_SK):
        assert value not in log


def test_helper_without_a_helper_key_the_create_is_refused_with_the_owner_step(world, platform):
    w = world
    run = start_run(w, KEYED)
    a = create(w, run)
    assert not a["ok"], a
    assert "test tenant only" in a["error"] and "awb/tenant/%s/helper/ak" % KEYED in a["error"]
    assert "awb keys unlock" in a["error"] and "never the write key" in a["error"]
    assert [s for s in platform.seen if s[0] == "POST"] == []


def test_helper_a_later_answer_of_the_run_masks_the_helper_key_in_every_form(world, platform):
    w = world
    with_store(w, HELPER_STORE)
    run = start_run(w, KEYED)
    a = lab(w, "lab_call", tenant=KEYED, run=run, method="GET", service="ecs", path=ECHO)
    assert a["ok"], a
    text = json.dumps(a)
    assert HELPER_AK not in text and HELPER_SK not in text
    for form in keys._b64_inner(HELPER_SK.encode()):
        assert form not in text


def test_helper_a_keyed_server_with_the_helper_key_is_never_kept_past_the_run(world, platform):
    w = world
    with_store(w, HELPER_STORE)
    run = start_run(w, KEYED)
    body = {"server": {"name": PROJECT + "-migr-helper", "user_data_script": SCRIPT}}
    a = lab(w, "lab_call", tenant=KEYED, run=run, method="POST", service="ecs", path=SERVERS, body=body,
            keep="the helper stays")
    assert not a["ok"] and "never kept" in a["error"], a
    assert [s for s in platform.seen if s[0] == "POST"] == []


def test_helper_the_key_is_held_only_in_write_mode_and_shown_by_its_role_name(world):
    w = world
    with_store(w, HELPER_STORE)
    assert "helper" in w.svc.tenants[KEYED]["roles"]
    assert "helper" in w.svc._summary()[KEYED]["roles"]
    with_store(w, HELPER_STORE, {"readonly": READONLY})
    assert "helper" not in w.svc.tenants[KEYED]["roles"]


def test_helper_the_plain_call_path_refuses_user_data_and_names_the_lab_run(world):
    w = world
    with_store(w, HELPER_STORE)
    body = {"server": {"name": "x", "user_data_script": SCRIPT}}
    a = call(w, "POST", SERVERS, tenant=KEYED, service="ecs", body=body)
    assert not a["ok"], a
    assert "awb lab run start --tenant %s" % KEYED in a["error"] and "lab_call" in a["error"]
    assert "never on awb cloud call" in a["error"]


def test_helper_a_test_tenant_still_fills_the_key_of_the_call(monkeypatch):
    monkeypatch.setattr(keys, "public_image", lambda *a, **k: True)
    lab_pair = {"ak": "AKLAB" + "INVENTEDKEY", "sk": "sk-lab-" + "invented-key"}
    helper = {"ak": HELPER_AK, "sk": HELPER_SK}
    body = {"server": {"name": PROJECT + "-reader", "user_data_script": SCRIPT}}
    out, filled = keys.with_user_data(body, "POST", "ecs", SERVERS, lab_pair, project=PROJECT, region="eu-de",
                                      fill_pairs={"lab": lab_pair, "helper": helper}, alias="test-1")
    assert filled
    assert base64.b64decode(out["server"]["user_data"]).decode() == _filled(lab_pair["ak"], lab_pair["sk"])
    out, filled = keys.with_user_data(body, "POST", "ecs", SERVERS, lab_pair, project=PROJECT, region="eu-de",
                                      fill_pairs={"helper": helper}, alias="cust-1", fill_role="helper")
    assert base64.b64decode(out["server"]["user_data"]).decode() == _filled(HELPER_AK, HELPER_SK)
    with pytest.raises(keys.Refused) as err:
        keys.with_user_data(body, "POST", "ecs", SERVERS, lab_pair, project=PROJECT, region="eu-de",
                            fill_pairs={}, alias="cust-1", fill_role="helper")
    assert "awb/tenant/cust-1/helper/ak" in str(err.value)


def test_helper_the_store_layout_takes_helper_ak_and_sk_and_refuses_half_of_it():
    got = keys.collect(["cust-9/ak", "cust-9/sk", "cust-9/helper/ak", "cust-9/helper/sk"], reader=lambda e: "v" + e)
    assert set(got["cust-9"]["roles"]) == {"read", "helper"}
    with pytest.raises(keys.KeysError):
        keys.collect(["cust-9/ak", "cust-9/sk", "cust-9/helper/ak"], reader=lambda e: "v" + e)


# --------------------------------------------------------------------------- user_data_text with the helper key
# The owner's word of 2026-11-30 (tcp-bytg migr-helper): on a customer tenant in write mode with a helper key, a
# server create of a lab run may carry its own user_data_text with {{secret:obs-ak}} and {{secret:obs-sk}}; the service
# fills them from the helper pair only. A test tenant keeps the rule of findings F1 and F2.

OWN_TEXT = "#!/bin/sh\nAK='{{secret:obs-ak}}'\nSK='{{secret:obs-sk}}'\necho kit\n"


def create_text(w, run, text=OWN_TEXT, **server):
    body = {"server": dict({"name": PROJECT + "-migr-helper", "user_data_text": text}, **server)}
    return lab(w, "lab_call", tenant=KEYED, run=run, method="POST", service="ecs", path=SERVERS, body=body)


def test_helper_text_a_customer_text_is_filled_with_the_helper_key_never_the_write_key(world, platform):
    w = world
    with_store(w, HELPER_STORE)
    run = start_run(w, KEYED)
    a = create_text(w, run)
    assert a["ok"] and a["status"] == 200, a
    posts = [s for s in platform.seen if s[0] == "POST"]
    assert len(posts) == 1 and "user_data_text" not in posts[0][3]["server"]
    sent = base64.b64decode(posts[0][3]["server"]["user_data"]).decode("utf-8")
    assert sent == OWN_TEXT.replace("{{secret:obs-ak}}", HELPER_AK).replace("{{secret:obs-sk}}", HELPER_SK)
    assert WRITE_AK not in sent and WRITE_SK not in sent
    text = json.dumps(a)
    for value in (HELPER_AK, HELPER_SK, WRITE_AK, WRITE_SK, platform.user_data):
        assert value not in text
    log = log_text(w)
    assert keys.USER_DATA_LOG in log and HELPER_SK not in log
    # S1: the server is held as a keyed server of the tenant
    assert w.svc.keyed.get(KEYED)


def test_helper_text_without_a_helper_key_the_references_are_refused(world, platform):
    w = world
    run = start_run(w, KEYED)
    a = create_text(w, run)
    assert not a["ok"] and "awb/tenant/%s/helper/ak" % KEYED in a["error"], a
    assert [s for s in platform.seen if s[0] == "POST"] == []


def test_helper_text_the_keyed_text_server_keeps_the_guards(world, platform):
    w = world
    with_store(w, HELPER_STORE)
    run = start_run(w, KEYED)
    a = lab(w, "lab_call", tenant=KEYED, run=run, method="POST", service="ecs", path=SERVERS, keep="stays",
            body={"server": {"name": PROJECT + "-migr-helper", "user_data_text": OWN_TEXT}})
    # keep is refused on a customer tenant before the keyed check; either line keeps the server out of a keep
    assert not a["ok"] and "keep" in a["error"], a
    a = create_text(w, run, key_name="a-keypair")
    assert not a["ok"] and "key_name" in a["error"], a
    a = create_text(w, run, name="")
    assert not a["ok"] and "needs a name" in a["error"], a
    a = create_text(w, run, text=OWN_TEXT + "{{secret:ecs-admin}}")
    assert not a["ok"] and "takes no reference" in a["error"], a
    assert [s for s in platform.seen if s[0] == "POST"] == []


def test_helper_text_a_text_without_references_on_a_customer_tenant_goes_out_unfilled_as_before(world, platform):
    w = world
    with_store(w, HELPER_STORE)
    run = start_run(w, KEYED)
    a = create_text(w, run, text="#!/bin/sh\necho plain\n", key_name="a-keypair")
    assert a["ok"], a
    sent = [s for s in platform.seen if s[0] == "POST"][0][3]["server"]
    assert base64.b64decode(sent["user_data"]).decode() == "#!/bin/sh\necho plain\n"
    assert not w.svc.keyed.get(KEYED)


def test_helper_text_a_test_tenant_still_refuses_the_references_in_a_text():
    lab_pair = {"ak": "AKLAB" + "INVENTEDKEY", "sk": "sk-lab-" + "invented-key"}
    body = {"server": {"name": PROJECT + "-reader", "user_data_text": OWN_TEXT}}
    with pytest.raises(keys.Refused) as err:
        keys.with_user_data(body, "POST", "ecs", SERVERS, lab_pair, project=PROJECT, region="eu-de",
                            fill_pairs={"lab": lab_pair, "helper": {"ak": HELPER_AK, "sk": HELPER_SK}},
                            alias="test-1")
    assert "takes no reference" in str(err.value)


def test_helper_text_the_plain_call_path_still_refuses_a_text(world):
    w = world
    with_store(w, HELPER_STORE)
    a = call(w, "POST", SERVERS, tenant=KEYED, service="ecs",
             body={"server": {"name": "x", "user_data_text": OWN_TEXT}})
    assert not a["ok"] and "awb lab run start --tenant %s" % KEYED in a["error"], a
