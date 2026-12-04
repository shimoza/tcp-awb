"""Every text a lab log takes passes one secret masking (tcp-xjg4 ask 2026-12-04-10): the answer of
os-getConsoleOutput went into a run log with the line `Initial login with ubuntu:<password>` that the public Ubuntu
images of TCP print (KB-3QNO). The class: the masking (awb/labsecrets.py) knew only the cloud-init and chpasswd
forms of a console password and the camelCase password keys of a create body, and two writers of a lab log (the
Windows lab log outside a project, the OBS job lines of the key service) never called it. Now lablog.mask is the
one sink, and awb/lablogscan.py lists the lines of old logs that still hold a secret, by file, line and kind only.
Every value here is invented and built at run time."""
from __future__ import annotations

import json
import os

from awb import lablog, labclient, lablogscan, labsecrets
from tests.test_lr_lab_runs import _HARD_RUN, _hard_project

PASSWORD = "".join(("Lq4w", "Nz8x", "Pk2v", "Hy7j"))
ODD_PASSWORD = "".join(("Ab", " c(d)", "e,f", "9!"))          # a space, brackets and a comma inside
ACCESS_KEY = "".join(("QWERT", "ZUIOP", "ASDFG", "HJKL7"))     # 20 capitals and a digit
SECRET_KEY = "".join(("aB3dE", "fG5hI", "jK7lM", "nO9pQ", "rS1tU", "vW3xY", "zA5bC", "dE7fG"))
CONSOLE = ("[  OK  ] Finished cloud-final.service.\r\n"
           "Initial login with ubuntu:%s\r\n"
           "Ubuntu 22.04.5 LTS lab-host ttyS0\r\n\r\nlab-host login: " % PASSWORD)
_KEY_KIND = " ".join(("OPENSSH", "PRIVATE", "KEY"))        # spelled in parts: the gate reads a whole header as a key
PRIVATE = "-----BEGIN %s-----\nb3BlbnNzaC1rZXktdjEAAAAA%s\n-----END %s-----" % (_KEY_KIND, PASSWORD, _KEY_KIND)
USER_DATA = "#cloud-config\nchpasswd:\n  list: |\n    root:%s\n  expire: false\n" % PASSWORD


def _clean(text: str) -> None:
    for value in (PASSWORD, ODD_PASSWORD, "c(d)", SECRET_KEY):
        assert value not in text, "a secret is left"


def test_the_login_with_line_of_a_console_is_masked_raw_and_as_json():
    for text in (CONSOLE, CONSOLE.replace("\r\n", "\n"), json.dumps({"output": CONSOLE}, indent=1),
                 "login as root/%s" % PASSWORD, "log in using user admin:%s" % PASSWORD):
        out, counts = labsecrets.shorten(text)
        _clean(out)
        assert counts["secret"] == 1, out
    out, _ = labsecrets.shorten(CONSOLE)
    assert "Initial login with ubuntu:" + labsecrets.SECRET in out and out.endswith("lab-host login: ")
    for prose in ("Please login with your account", "Login with ubuntu: then change the password",
                  "pull ubuntu:22.04 and log in"):
        assert labsecrets.shorten(prose) == (prose, labsecrets.Counter())


def test_every_password_key_of_a_json_body_is_masked_whole_and_bypass_stays():
    body = {"server": {"adminPass": PASSWORD, "admin_pass": PASSWORD, "rootPassword": PASSWORD,
                       "passwd": ODD_PASSWORD, "password": ODD_PASSWORD, "bypass": "enabled", "compass": "north"}}
    for text in (json.dumps(body), json.dumps(body, indent=1), json.dumps(json.dumps(body))):
        out, counts = labsecrets.shorten(text)
        _clean(out)
        assert counts["secret"] == 5, out
        assert '"enabled"' in out.replace('\\"', '"') and '"north"' in out.replace('\\"', '"')


def test_chpasswd_private_keys_and_key_pairs_are_masked_in_any_text():
    for text in (USER_DATA, json.dumps({"error": USER_DATA}), PRIVATE, json.dumps({"key": PRIVATE}),
                 "id %s\nkey %s\n" % (ACCESS_KEY, SECRET_KEY), json.dumps({"ak": ACCESS_KEY, "sk": SECRET_KEY})):
        out, counts = labsecrets.shorten(text)
        _clean(out)
        assert counts, text[:20]


def test_lablog_append_masks_whatever_writer_sends(tmp_path):
    root = tmp_path / "proj"
    path = root / "notes" / "lab-runs" / (_HARD_RUN + ".log")
    text = "\n".join(("## answer", CONSOLE, json.dumps({"adminPass": PASSWORD}), USER_DATA, PRIVATE)) + "\n"
    lablog.append(root, path, text)
    log = path.read_text()
    _clean(log)
    assert "Initial login with ubuntu:" + labsecrets.SECRET in log and labsecrets.PRIVATE_KEY in log
    assert lablog.mask(text) == lablog.mask(lablog.mask(text))     # twice is once


def test_the_lab_client_writes_no_console_login_into_the_run_log(tmp_path, monkeypatch):
    root, logs = _hard_project(tmp_path, monkeypatch)
    monkeypatch.setattr(labclient, "_request", lambda *a: {"ok": True, "status": 200, "headers": {},
                                                           "data": {"output": CONSOLE}})
    status, _, out = labclient.call("POST", "ecs", "/v2/{project_id}/servers/srv-1/action",
                                    body={"os-getConsoleOutput": {}, "adminPass": PASSWORD})
    assert status == 200 and out["output"] == CONSOLE        # the script still gets the whole answer
    log = (logs / (_HARD_RUN + ".log")).read_text()
    _clean(log)
    assert "Initial login with ubuntu:" + labsecrets.SECRET in log


def test_the_obs_job_line_of_the_key_service_is_masked(tmp_path):
    from awb.tcp import labobs

    log_path = tmp_path / "run.log"
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        job = {"id": "job-1", "action": "put", "state": "failed", "bucket": "b", "key": "k", "size": 1,
               "error": "the vendor said password=%s" % PASSWORD}
        labobs._log_line(labobs.Live("job-1", -1, fd), job)
    finally:
        os.close(fd)
    log = log_path.read_text()
    assert "obs job job-1" in log
    _clean(log)


def test_the_windows_lab_log_outside_a_project_is_masked(tmp_path):
    from awb import winlabsession

    path = tmp_path / "outside" / "w.log"
    winlabsession._append(path, ["## console", "Initial login with admin:%s" % PASSWORD])
    _clean(path.read_text())


def test_the_scanner_names_file_line_and_kind_never_a_value_and_changes_nothing(tmp_path, capsys):
    root = tmp_path / "tcp-scan"
    logs = root / "notes" / "lab-runs"
    (logs / "full").mkdir(parents=True)
    old = "\n".join(("## 2026-12-01T10:00:00Z POST ecs /v2/x/action",       # 1
                     "answer body:",                                        # 2
                     json.dumps({"output": CONSOLE}),                       # 3: console login
                     "## 2026-12-01T10:01:00Z POST ecs /v1/x/cloudservers",  # 4
                     "request body:",                                       # 5
                     json.dumps({"adminPass": PASSWORD}),                   # 6: secret
                     PRIVATE,                                               # 7 to 9: private key on 7
                     "chpasswd:", "  list: |", "    root:%s" % PASSWORD,    # 10 to 12: secret on 12
                     "answer: 200", ""))
    (logs / "run-20261201-100000-abcd.log").write_text(old)
    (logs / "full" / "run-20261130-100000-abcd.log").write_text("## x\nInitial login with ubuntu:%s\n" % PASSWORD)
    (logs / "run-20261202-100000-abcd.log").write_text(lablog.mask(old))       # written by today's writer
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in logs.rglob("*") if p.is_file()}

    found = lablogscan.scan_project(root)
    lines = {(p.name, p.parent.name, n): kind for p, n, kind in found}
    assert lines == {("run-20261201-100000-abcd.log", "lab-runs", 3): "console login",
                     ("run-20261201-100000-abcd.log", "lab-runs", 6): "secret",
                     ("run-20261201-100000-abcd.log", "lab-runs", 7): "private key",
                     ("run-20261201-100000-abcd.log", "lab-runs", 12): "secret in context",
                     ("run-20261130-100000-abcd.log", "full", 2): "console login"}, lines

    assert lablogscan.main([str(root)]) == 1
    printed = capsys.readouterr().out
    _clean(printed)
    assert "tcp-scan: 5 line(s)" in printed and "run-20261201-100000-abcd.log:6 secret" in printed
    assert before == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in logs.rglob("*") if p.is_file()}
    assert lablogscan.main([str(tmp_path / "tcp-none")]) == 0


def _apply_tree(tmp_path, monkeypatch):
    base = tmp_path / "projects"
    root = base / "tcp-m4sk"
    logs = root / "notes" / "lab-runs"
    (logs / "full").mkdir(parents=True)
    (base / "tcp-c1ea" / "notes" / "lab-runs").mkdir(parents=True)
    monkeypatch.setenv("AWB_PROJECTS", str(base))
    clean_entry = "## 2026-12-01T09:59:00Z GET ecs /v1/x/cloudservers\nanswer: 200 \xe4 ok\n"
    small = (clean_entry + "## 2026-12-01T10:00:00Z POST ecs /v2/x/action\nanswer body:\n%s\n"
             "## 2026-12-01T10:01:00Z POST ecs /v1/x/cloudservers\nrequest body:\n%s\n%s\n"
             % (json.dumps({"output": CONSOLE}), json.dumps({"adminPass": ODD_PASSWORD}), PRIVATE))
    (logs / "run-20261201-100000-abcd.log").write_bytes(small.encode() + b"## raw\nbyte \xff kept\n")
    os.chmod(logs / "run-20261201-100000-abcd.log", 0o640)
    full = "## x\nInitial login with ubuntu:%s\n## y\nid %s\nkey %s\n" % (PASSWORD, ACCESS_KEY, SECRET_KEY)
    (logs / "full" / "run-20261130-100000-abcd.log").write_text(full)
    lablog.ignore(root, "notes/lab-runs")
    lablog.refresh(root, logs / "run-20261130-100000-abcd.log")
    return base, root, logs, clean_entry


def test_apply_masks_in_place_keeps_the_file_and_writes_no_copy(tmp_path, monkeypatch, capsys):
    import hashlib

    base, root, logs, clean_entry = _apply_tree(tmp_path, monkeypatch)
    small = logs / "run-20261201-100000-abcd.log"
    big = logs / "full" / "run-20261130-100000-abcd.log"
    before = {p: os.stat(p) for p in (small, big)}
    names = sorted(p.relative_to(root) for p in root.rglob("*"))

    assert lablogscan.main([]) == 1                                   # the dry run writes nothing
    dry = capsys.readouterr().out
    assert "tcp-m4sk: 6 line(s)" in dry and "tcp-c1ea: 0 line(s)" in dry
    assert {p: os.stat(p).st_mtime_ns for p in (small, big)} == {p: s.st_mtime_ns for p, s in before.items()}

    assert lablogscan.main(["--apply"]) == 0
    out = capsys.readouterr().out
    _clean(out)
    assert "tcp-m4sk: 6 line(s) masked in 2 file(s)" in out and "tcp-c1ea: 0 line(s) masked in 0 file(s)" in out
    for p in (small, big):
        _clean(p.read_text(errors="surrogateescape"))
        st = os.stat(p)
        assert (st.st_ino, st.st_mode, st.st_uid, st.st_gid) == (before[p].st_ino, before[p].st_mode,
                                                                 before[p].st_uid, before[p].st_gid)
    data = small.read_bytes()
    assert data.startswith(clean_entry.encode()) and data.endswith(b"## raw\nbyte \xff kept\n")
    assert b"Initial login with ubuntu:" + labsecrets.SECRET.encode() in data
    assert sorted(p.relative_to(root) for p in root.rglob("*")) == names       # no backup, no temp file
    summary = (logs / "run-20261130-100000-abcd.summary.md").read_text()
    assert hashlib.sha256(big.read_bytes()).hexdigest() in summary            # the summary follows the new text

    assert lablogscan.main(["--apply", "tcp-m4sk"]) == 0                       # a second run masks 0
    assert "tcp-m4sk: 0 line(s) masked in 0 file(s)" in capsys.readouterr().out
    assert lablogscan.main(["tcp-m4sk"]) == 0
    assert "tcp-m4sk: 0 line(s)" in capsys.readouterr().out


def test_awb_lab_logs_mask_is_the_same_command_and_refuses_a_wrong_code(tmp_path, monkeypatch, capsys):
    from awb.tcp import lab

    _apply_tree(tmp_path, monkeypatch)
    assert lab.main(["logs", "mask", "tcp-m4sk"]) == 1
    assert "tcp-m4sk: 6 line(s)" in capsys.readouterr().out
    assert lab.main(["logs", "mask", "--apply", "tcp-m4sk"]) == 0
    assert lab.main(["logs", "mask", "Not-A-Code"]) == 2
