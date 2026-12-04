"""Ask 2026-12-04-tcp-qg4v-2: the Administrator password of a Windows server a lab run made with key_name goes into
the owner's password store, never into an answer, a log or the session (awb/tcp/labwinpass.py). The key pairs and
the password here are invented and made by the test; no call leaves the host."""
from __future__ import annotations

import base64
import json
import subprocess
from types import SimpleNamespace

import pytest

from awb import config, labclient
from awb.tcp import labwinpass, tenants
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import LAB, OTHER, P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

VALUE = "-".join(("Invented", "Win", "Pass", "4711"))


def _keypair(folder, name):
    key = folder / ("%s.pem" % name)
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(key)],
                   check=True, capture_output=True)
    pub = folder / ("%s.pub" % name)
    subprocess.run(["openssl", "pkey", "-in", str(key), "-pubout", "-out", str(pub)], check=True, capture_output=True)
    return key, pub


def _encrypt(pub, value: str) -> str:
    out = subprocess.run(["openssl", "pkeyutl", "-encrypt", "-pubin", "-inkey", str(pub), "-pkeyopt",
                          "rsa_padding_mode:pkcs1"], input=value.encode(), check=True, capture_output=True).stdout
    return base64.b64encode(out).decode()


class Store:
    def __init__(self):
        self.put: dict[str, str] = {}

    def __call__(self):
        return self

    def insert(self, entry, value, replace=False):
        self.put[entry] = value


@pytest.fixture
def made(session, fake, tmp_path):
    """A server of a run of PROJECT on LAB whose encrypted password the platform holds; the key pair of the test."""
    svc, uid = session
    store = Store()
    svc.winpass_store = store
    run = run_op(svc, uid, "start")["run"]
    server = lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers", run,
                      body={"server": {"name": "win-1", "key_name": "kp-1"}})["data"]["serverIds"][0]
    key, pub = _keypair(tmp_path, "kp-1")
    fake.store["/v2.1/%s/servers/%s/os-server-password" % (P_DE, server)] = {"password": _encrypt(pub, VALUE)}
    return svc, uid, server, key, store


def _ask(svc, uid, server, key_text, project=PROJECT, tenant=LAB):
    return svc._call_socket({"op": "lab_winpass", "project": project, "tenant": tenant, "server": server,
                             "key": key_text}, uid, caller=project)


def _service_log(tmp_path) -> str:
    return "".join(f.read_text(encoding="utf-8") for f in (tmp_path / "log").glob("cloud-*.tsv"))


def test_the_password_goes_to_the_store_and_only_the_entry_comes_back(made, tmp_path):
    svc, uid, server, key, store = made
    key_text = key.read_text()
    answer = _ask(svc, uid, server, key_text)
    entry = "awb/lab/%s/%s/administrator" % (PROJECT, server)
    assert answer == {"ok": True, "project": PROJECT, "tenant": LAB, "server": server, "entry": entry}
    assert store.put == {entry: VALUE}
    log = _service_log(tmp_path)
    assert "\tWINPASS\tecs\teu-de\tok\t%s" % PROJECT in log
    assert VALUE not in log and "PRIVATE KEY" not in log and VALUE not in json.dumps(answer)


def test_a_server_of_no_run_of_the_project_is_refused(made, session):
    svc, uid, server, key, store = made
    other = _ask(svc, uid, "1" * 32, key.read_text())
    assert not other["ok"] and other["error"] == labwinpass.NOT_OURS_LINE % ("1" * 32, PROJECT, LAB)
    rows = {c: SimpleNamespace(code=c, kind="project", state="active", customer=None) for c in (PROJECT, OTHER)}
    svc._project_row = lambda code: rows.get(code)
    theirs = _ask(svc, uid, server, key.read_text(), project=OTHER)
    assert not theirs["ok"] and theirs["error"] == labwinpass.NOT_OURS_LINE % (server, OTHER, LAB)
    assert store.put == {}


def test_a_wrong_key_stores_nothing_and_says_so_in_one_line(made, tmp_path):
    svc, uid, server, _key, store = made
    wrong, _pub = _keypair(tmp_path, "kp-2")
    answer = _ask(svc, uid, server, wrong.read_text())
    assert not answer["ok"] and answer["error"] == labwinpass.DECRYPT_LINE % server and store.put == {}
    assert "\tWINPASS\tecs\teu-de\trefused\t%s" % PROJECT in _service_log(tmp_path)


def test_no_encrypted_password_yet_and_a_bad_key_text_are_refused(made, fake):
    svc, uid, server, key, store = made
    bad = _ask(svc, uid, server, "not a key")
    assert not bad["ok"] and bad["error"] == labwinpass.KEY_LINE
    head = "ENCRYPTED PRIVATE" + " KEY"
    encrypted = _ask(svc, uid, server, "-----BEGIN %s-----\nAAAA\n-----END %s-----\n" % (head, head))
    assert not encrypted["ok"] and encrypted["error"] == labwinpass.KEY_LINE
    assert not _ask(svc, uid, "../x", key.read_text())["ok"]
    fake.store["/v2.1/%s/servers/%s/os-server-password" % (P_DE, server)] = {"password": ""}
    empty = _ask(svc, uid, server, key.read_text())
    assert not empty["ok"] and empty["error"] == labwinpass.EMPTY_LINE % server and store.put == {}


def test_a_failing_store_names_no_value(made):
    svc, uid, server, key, _store = made

    class Broken:
        def insert(self, entry, value, replace=False):
            raise tenants.TenantError("pass insert of %s failed (exit 1)" % entry)

    svc.winpass_store = Broken
    answer = _ask(svc, uid, server, key.read_text())
    assert not answer["ok"] and answer["error"].startswith("refused: the password store cannot take the value")
    assert VALUE not in answer["error"]


def test_a_keyed_server_is_refused_before_its_password_is_read(made, monkeypatch):
    svc, uid, server, key, store = made
    monkeypatch.setattr(svc, "keyed_refusal", lambda *a: "refused: the server holds the tenant key")
    answer = _ask(svc, uid, server, key.read_text())
    assert not answer["ok"] and answer["error"] == "refused: the server holds the tenant key" and store.put == {}


def test_decrypt_takes_the_key_on_stdin_and_never_an_argument(tmp_path):
    key, pub = _keypair(tmp_path, "kp-3")
    seen = []

    def run(cmd, **kw):
        seen.append((cmd, kw))
        return subprocess.run(cmd, **kw)

    assert labwinpass.decrypt(_encrypt(pub, VALUE), key.read_text(), "s1", run=run) == VALUE
    cmd, kw = seen[0]
    assert "/dev/stdin" in cmd and str(key) not in " ".join(cmd) and kw["input"].startswith(b"-----BEGIN")
    assert not any(VALUE in c for c in cmd)


def test_the_client_sends_the_key_and_prints_only_the_entry(svc, fake, tmp_path, monkeypatch, capsys):
    folder = tmp_path / "projects" / PROJECT
    folder.mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n" % (PROJECT, PROJECT), encoding="utf-8")
    svc._project_row = lambda code: SimpleNamespace(code=code, kind="project", state="active", customer=None,
                                                    path=str(folder)) if code == PROJECT else None
    store = Store()
    svc.winpass_store = store
    monkeypatch.chdir(folder)
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    _s, _h, body = labclient.call("POST", "ecs", "/v1/{project_id}/cloudservers",
                                  body={"server": {"name": "win-1", "key_name": "kp-1"}})
    server = body["serverIds"][0]
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    key, pub = _keypair(scratch, "kp-1")
    fake.store["/v2.1/%s/servers/%s/os-server-password" % (P_DE, server)] = {"password": _encrypt(pub, VALUE)}
    capsys.readouterr()
    assert labclient.winpass_main([server, "--key", str(key)]) == 0
    out = capsys.readouterr()
    entry = "awb/lab/%s/%s/administrator" % (PROJECT, server)
    assert entry in out.out and VALUE not in out.out + out.err and store.put == {entry: VALUE}
    for f in (folder / "notes").rglob("*"):
        assert not f.is_file() or VALUE not in f.read_text(encoding="utf-8", errors="replace")
    assert labclient.winpass_main([server, "--key", str(scratch / "missing.pem")]) == 2
    assert "the key file cannot be opened" in capsys.readouterr().err
