"""Bucket handles (the owner's word of 2026-11-30, asks 2026-11-30-tcp-bytg-3 and -4): a customer bucket whose name
carries a registered form is registered once by the owner and written everywhere as a fixed token.

`awb register bucket CODE NAME -` reads the real bucket name on standard input and writes it to the vault only.
`awb paste` writes the token in place of the name and lets the text through; the prompt hook gives the session the
token; the vault daemon answers where a registered bucket stands in a text, never its form; the key service fills the
token back in a call of that customer's project, refuses it for any other and writes the token in every answer and
in its run log lines; `awb check` and the commit gate read the token as clean. Every name here is invented
(tests/fixtures.py).
"""
from __future__ import annotations

import io
import json
import os
import sys
from types import SimpleNamespace

import pytest

from awb import check, cli, gate, handles, hooks, paste
from awb.tcp import keys
from tests import fixtures
from tests.test_hooks import project, run_hook  # noqa: F401  (the project folder of the paste tests)
from tests.test_tw_tenant_write import BUCKET, KEYED, LOGGED, PROJECT, a_file, call, job_record, lab, \
    start_run, world  # noqa: F401
from tests.test_vault import daemon, encrypt_vault, fast_gpg, raw, sockets, vp  # noqa: F401

FORM = fixtures.BUCKET_FORM
TOKEN = fixtures.BUCKET_TOKEN
CODE = fixtures.CUSTOMER_CODE
OTHER_CUSTOMER = fixtures.PARTNER_CODE.replace("PART", "CUST")


def register(p, form: str = FORM, monkeypatch=None, capsys=None) -> int:
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO(form + "\n"))
    return cli.main(["register", "bucket", CODE, fixtures.BUCKET_HANDLE_NAME, "-"])


# --------------------------------------------------------------------------- the token and the register

def test_the_token_has_a_code_and_a_plain_name():
    assert handles.token(CODE, "backup") == TOKEN
    assert handles.TOKEN_RE.fullmatch(TOKEN)
    for code, name in ((CODE, "Backup"), (CODE, "1x"), ("tcp-q7m4", "backup"), (fixtures.PARTNER_CODE, "backup")):
        with pytest.raises(handles.HandleError):
            handles.token(code, name)


def test_register_bucket_reads_the_name_on_stdin_and_keeps_it_in_the_vault(home, monkeypatch, capsys):
    assert register(home, monkeypatch=monkeypatch, capsys=capsys) == 0
    out = capsys.readouterr()
    assert TOKEN in out.out and FORM not in out.out + out.err
    stored = (home.vault / handles.FILE).read_text(encoding="utf-8")
    assert FORM in stored and TOKEN in stored
    assert oct((home.vault / handles.FILE).stat().st_mode & 0o777) == "0o600"
    assert [h.token for h in handles.load(home)] == [TOKEN]
    # the list names the token, never the form
    assert cli.main(["register", "list"]) == 0
    out = capsys.readouterr().out
    assert "bucket handles: %s" % TOKEN in out and FORM not in out
    # the same token again is refused, a form on the command line too, and a session is refused at once
    assert register(home, monkeypatch=monkeypatch, capsys=capsys) != 0
    assert "registered already" in capsys.readouterr().err
    assert cli.main(["register", "bucket", CODE, "other", FORM]) != 0
    assert FORM not in capsys.readouterr().err
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setattr(sys, "stdin", io.StringIO(FORM + "\n"))
    assert cli.main(["register", "bucket", CODE, "other", "-"]) != 0
    assert "never inside an assistant session" in capsys.readouterr().err
    monkeypatch.delenv("CLAUDECODE")
    assert cli.main(["register", "bucket", CODE, fixtures.BUCKET_HANDLE_NAME, "--drop"]) == 0
    assert handles.load(home) == []


def test_register_bucket_refuses_a_code_that_is_not_in_the_register(home, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(FORM + "\n"))
    assert cli.main(["register", "bucket", OTHER_CUSTOMER, "backup", "-"]) != 0
    assert "not in the register" in capsys.readouterr().err
    assert not (home.vault / handles.FILE).exists()


# --------------------------------------------------------------------------- the table

def table() -> handles.Table:
    return handles.Table([handles.Handle(TOKEN, FORM, fixtures.TODAY)])


def test_the_table_masks_a_whole_bucket_name_only():
    t = table()
    assert t.mask("obs://%s/kit and %s.obs.eu-de.example" % (FORM, FORM.upper())) == \
        "obs://%s/kit and %s.obs.eu-de.example" % (TOKEN, TOKEN)
    # a longer bucket name is another bucket and stays as it is (the name check decides about it)
    assert t.mask(FORM + "-2") == FORM + "-2"
    assert t.mask_obj({"Buckets": [{"Name": FORM}]}) == {"Buckets": [{"Name": TOKEN}]}


def test_the_table_fills_a_token_for_its_customer_only():
    t = table()
    body = {"path": "/%s/kit" % TOKEN, "user_data_text": "obsutil cp obs://%s/x ." % TOKEN}
    assert t.fill(body, CODE) == {"path": "/%s/kit" % FORM, "user_data_text": "obsutil cp obs://%s/x ." % FORM}
    with pytest.raises(handles.HandleError) as err:
        t.fill(body, OTHER_CUSTOMER)
    assert "another customer" in str(err.value) and FORM not in str(err.value)
    with pytest.raises(handles.HandleError) as err:
        t.fill({"path": "/<bucket:%s:other>" % CODE}, CODE)
    assert "not registered" in str(err.value) and "awb register bucket" in str(err.value)


# --------------------------------------------------------------------------- the vault daemon

def test_the_check_socket_answers_where_a_bucket_stands_never_its_form(vp, daemon):
    handles.save(vp, [handles.Handle(TOKEN, FORM, fixtures.TODAY)])
    text = "list: %s, other-bucket" % FORM
    answer, wire = raw(vp.check_socket, {"op": "handles", "text": text})
    assert answer == {"ok": True, "spans": [{"start": 6, "length": len(FORM), "token": TOKEN}]}
    assert FORM.encode() not in wire
    assert handles.replace_text(text, vp) == ("list: %s, other-bucket" % TOKEN, [TOKEN])


def test_an_encrypted_vault_keeps_the_handles_sealed(vp, daemon, monkeypatch):
    assert encrypt_vault(monkeypatch) == 0
    h = handles.Handle(TOKEN, FORM, fixtures.TODAY)
    handles.save(vp, [h])
    assert (vp.vault / handles.SEALED).exists() and not (vp.vault / handles.FILE).exists()
    assert FORM.encode() not in (vp.vault / handles.SEALED).read_bytes()
    assert handles.load(vp) == [h]
    answer, _ = raw(vp.check_socket, {"op": "handles", "text": "obs://%s/x" % FORM})
    assert answer["spans"] == [{"start": 6, "length": len(FORM), "token": TOKEN}]
    # locked: no form is read, nothing is answered and nothing can be written
    from awb import vault_client

    vault_client.admin_call("lock", vp.admin_sock)
    answer, _ = raw(vp.check_socket, {"op": "handles", "text": "obs://%s/x" % FORM})
    assert answer == {"ok": True, "spans": []}
    with pytest.raises(handles.HandleError):
        handles.save(vp, [])
    assert (vp.vault / handles.SEALED).exists() and not (vp.vault / handles.FILE).exists()


# --------------------------------------------------------------------------- paste and prompt

def test_paste_writes_the_token_and_lets_the_text_through(home, project, monkeypatch, capsys):
    text = '{"Statement": [{"Resource": ["arn:aws:s3:::%s/*"]}]}\n' % FORM
    monkeypatch.chdir(project)
    monkeypatch.setattr(sys, "stdin", io.StringIO(text))
    assert paste.main(["--as", "policy"]) == 2        # without the handle the bucket name is a registered name
    capsys.readouterr()
    assert register(home, monkeypatch=monkeypatch, capsys=capsys) == 0
    capsys.readouterr()
    monkeypatch.setattr(sys, "stdin", io.StringIO(text))
    assert paste.main(["--as", "policy"]) == 0
    out = capsys.readouterr().out
    assert "bucket 1" in out and FORM not in out
    (written,) = (project / "notes" / "pastes").glob("*-policy.txt")
    assert written.read_text(encoding="utf-8") == text.replace(FORM, TOKEN)
    # our own output takes the token too
    monkeypatch.setattr(sys, "stdin", io.StringIO("bucket %s listed\n" % FORM))
    assert paste.main(["--own", "--as", "list"]) == 0
    (own,) = (project / "notes" / "pastes").glob("*-list.txt")
    assert own.read_text(encoding="utf-8") == "bucket %s listed\n" % TOKEN
    # another registered name next to it still refuses
    monkeypatch.setattr(sys, "stdin", io.StringIO("%s of %s\n" % (FORM, fixtures.CUSTOMER_FORMS[0])))
    assert paste.main([]) == 2


def test_the_prompt_hook_gives_the_token_of_a_bucket_in_a_paste(home, project, monkeypatch, capsys):
    pasted = 'the policy:\n<pasted_content id="p1">\n"Resource": "arn:aws:s3:::%s/*"\n</pasted_content id="p1">' % FORM
    prompt = {"prompt": pasted, "cwd": str(project), "session_id": "s1"}
    code, out, _ = run_hook("prompt", prompt, monkeypatch, capsys)
    assert code == 0 and TOKEN not in out
    assert register(home, monkeypatch=monkeypatch, capsys=capsys) == 0
    capsys.readouterr()
    code, out, _ = run_hook("prompt", prompt, monkeypatch, capsys)
    assert code == 0
    context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert hooks.BUCKET_LINE % TOKEN in context and FORM not in context
    # typed text is not read (DMZ 2): the name typed outside a paste gets no line
    typed = dict(prompt, prompt="the policy holds %s" % FORM)
    code, out, _ = run_hook("prompt", typed, monkeypatch, capsys)
    assert code == 0 and TOKEN not in out


# --------------------------------------------------------------------------- the key service

def _with_handles(w, customer=CODE):
    w.svc.handles.loader = lambda: [handles.Handle(TOKEN, FORM, fixtures.TODAY)]
    w.svc.handles.read_at = None
    row = SimpleNamespace(code=PROJECT, kind="project", state="active", customer=customer)
    w.svc._project_row = lambda code: row if code == PROJECT else None


def test_a_call_fills_the_token_and_the_answer_carries_the_token(world):
    w = world
    _with_handles(w)
    a = call(w, "PUT", "/%s/kit/readme.txt" % TOKEN, service="obs", body={"note": "copy of %s" % TOKEN})
    assert a["ok"], a
    sent = w.api.calls[-1]
    assert sent["path"] == "/%s/kit/readme.txt" % FORM and sent["body"] == {"note": "copy of %s" % FORM}
    w.svc.handles.read_at = None
    echo = keys.Service._call_socket_op

    def answer_with_name(self, req, uid, upload=None, caller=keys._NOT_ASKED, fds=()):
        out = echo(self, req, uid, upload, caller, fds)
        return dict(out, data={"Buckets": [{"Name": FORM}], "Location": "https://%s.obs.example/" % FORM})

    w.svc._call_socket_op = answer_with_name.__get__(w.svc)
    b = call(w, "GET", "/", service="obs")
    assert FORM not in json.dumps(b) and b["data"]["Buckets"] == [{"Name": TOKEN}], b


def test_a_token_of_another_customer_is_refused_before_anything_is_sent(world):
    w = world
    _with_handles(w, customer=OTHER_CUSTOMER)
    a = call(w, "PUT", "/%s/kit" % TOKEN, service="obs")
    assert not a["ok"] and "another customer" in a["error"] and FORM not in a["error"]
    assert w.api.calls == []


def test_a_lab_obs_job_writes_the_token_in_the_run_log(world):
    w = world
    _with_handles(w)
    # the stand-in platform knows the bucket of the run by the fixture name of the write tests: it is the form here
    w.svc.handles.loader = lambda: [handles.Handle(TOKEN, BUCKET, fixtures.TODAY)]
    w.svc.handles.read_at = None
    run = start_run(w)
    # the run made the bucket; the session names it by its token from here on
    made = lab(w, "lab_call", run=run, method="PUT", service="obs", path="/" + TOKEN)
    assert made["ok"] and made["created"] == ["obs bucket"], made
    path = a_file(w)
    fds = [os.open(path, os.O_RDONLY),
           os.open(w.folder / "notes" / "lab-runs" / ("%s.log" % run), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)]
    try:
        a = w.svc._call_socket({"op": "lab_obs", "action": "put", "tenant": LOGGED, "project": PROJECT, "run": run,
                                "bucket": TOKEN, "key": "images/disk.vhdx"}, os.getuid() + 1, caller=PROJECT, fds=fds)
    finally:
        for fd in fds:
            os.close(fd)
    assert a["ok"], a
    if a["job"] in w.svc.obs_jobs.live:
        w.svc.obs_jobs.live[a["job"]].thread.join(30)
    assert job_record(w, a["job"])["state"] == "done"
    assert w.fake.buckets[BUCKET]["objects"]["images/disk.vhdx"]["data"] == path.read_bytes()
    log = (w.folder / "notes" / "lab-runs" / ("%s.log" % run)).read_text(encoding="utf-8")
    assert "obs://%s/images/disk.vhdx" % TOKEN in log and "obs://%s/" % BUCKET not in log
    assert BUCKET not in json.dumps(a)


# --------------------------------------------------------------------------- check and gate

def test_awb_check_and_the_gate_read_the_token_as_clean(home, tmp_path):
    text = "Copy the backup into %s before the cut-over.\n" % TOKEN
    assert check.check_text(text, home.register) == []
    f = tmp_path / "notes.md"
    f.write_text(text, encoding="utf-8")
    assert gate.scan_files([f], home.register) == []
    # the real name still is a finding
    f.write_text(text.replace(TOKEN, FORM), encoding="utf-8")
    assert gate.scan_files([f], home.register) != []
