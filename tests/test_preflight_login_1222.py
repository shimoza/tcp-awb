"""Fix 3 of the UX review of 2026-12-21: the preflight tests the admin login before the first create and names
the one command for each missing piece.

On 2026-12-18 a lab started from a parked project took 36 minutes to its first create: the grant was gone and the
admin login of the tenant was stale, which showed only when the first create was refused. `awb projects preflight
CODE --login` now asks the key service for one login with the loaded admin login of each lab tenant (the action
login of `lab_run`, behind the gate of a run start, no run opened), and every preflight ends with one `fix` line per
command. Nobody gets a new right: the plain preflight, the hook, spawn and unpark stay GET only.

The key service is the fake rig of tests/test_preflight.py or the real service against the fake platform of
tests/test_lr_lab_runs.py. No socket leaves the host."""
from __future__ import annotations

import os

import pytest

from awb import cli, hooks, labruns, preflight
from awb.tcp import keys, labadmin, tenanttags
from tests import fixtures as fx
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import LAB, LAB2, NOT_LAB, OTHER, PROJECT, fake, run_op, session, svc  # noqa: F401
from tests.test_preflight import CODE, rig  # noqa: F401

Check = preflight.Check
STALE = labadmin.STALE_LOGIN_LINE


@pytest.fixture
def lab(home, rig, monkeypatch):
    """The rig with one lab tenant whose admin login is loaded; `rig.login` is what the key service answers to
    the login test and `rig.asked` the login tests it got."""
    times = {}
    for part in ("domain", "user", "password"):
        entry = "awb/admin/%s/%s" % (LAB, part)
        path = rig.store / (entry + ".gpg")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"encrypted stand-in")
        times[entry] = path.stat().st_mtime_ns
    rig.metadata.clear()
    rig.metadata[LAB] = {"roles": ["read"], "admin": True, "store_times": times}
    rig.login = {"ok": True, "tenant": LAB, "project": CODE, "login": "ok"}
    rig.asked = []
    plain = keys.request

    def request(sock, req, **kwargs):
        if req.get("op") == "lab_run":
            rig.asked.append(req)
            if isinstance(rig.login, Exception):
                raise rig.login
            return rig.login
        return plain(sock, req, **kwargs)

    monkeypatch.setattr(keys, "request", request)
    monkeypatch.setattr(tenanttags, "preflight_hosts", lambda: [])
    return rig


def seen(home, login=True):
    return {c.handle: c for c in cli.preflight_checks(home, CODE, login=login)}


# --------------------------------------------------------------------------- the one command for a missing piece

@pytest.mark.parametrize("check, who, command", [
    (Check("grant", "missing", "kind=project"), preflight.OWNER, "awb projects kind %s project" % CODE),
    (Check("grant", "missing", "kind=query"), preflight.OWNER, "awb projects kind %s query" % CODE),
    (Check("tenants", "unknown", "key-service"), preflight.OWNER, "awb keys unlock"),
    (Check(LAB + "/read", "missing"), preflight.OWNER, "awb keys status"),
    (Check(LAB + "/eip", "missing", "free=0"), preflight.SESSION, "awb tenant tags " + LAB),
    (Check(LAB + "/vpc", "missing", "free=0"), preflight.SESSION, "awb tenant tags " + LAB),
    (Check(LAB + "/route-table", "missing", "free=0"), preflight.SESSION, "awb tenant tags " + LAB),
    (Check(LAB + "/admin/password", "missing", "store-age"), preflight.OWNER, "awb keys unlock"),
    (Check(LAB + "/admin/login", "missing", "not-loaded"), preflight.OWNER, "awb keys unlock"),
    (Check(LAB + "/admin/login", "missing", "refused"), preflight.OWNER, "awb tenant password " + LAB),
    (Check(preflight.handle("host", "docs.example.org"), "missing", "host-list"), preflight.OWNER,
     "awb doc hosts add HOST"),
])
def test_each_missing_piece_has_its_one_command(check, who, command):
    assert preflight.fix(CODE, check) == (who, command)
    assert preflight.fix_lines(CODE, [check]) == ["%s fix %s -> %s %s" % (CODE, check.handle, who, command)]


def test_a_piece_that_is_there_or_cannot_be_judged_names_no_command():
    for check in (Check("grant", "ok", "kind=project"), Check(LAB + "/read", "ok"), Check(LAB + "/read", "unknown"),
                  Check(LAB + "/eip", "unknown", "unreadable"), Check(LAB + "/admin/login", "ok"),
                  Check(LAB + "/admin/login", "unknown", "key-service"), Check("host-list", "unknown", "unreadable"),
                  Check("grant", "missing", "password-private"), Check("pass", "missing")):
        assert preflight.fix(CODE, check) is None
    assert preflight.fix_lines(CODE, [Check("grant", "ok", "kind=project")]) == []
    with pytest.raises(Exception, match="project code"):
        preflight.fix_lines("not a code", [])


def test_one_line_per_command_names_every_piece_it_brings():
    checks = [Check(LAB + "/admin/%s" % part, "missing", "store-age") for part in ("domain", "user", "password")] \
        + [Check(LAB2 + "/admin/login", "missing", "refused"), Check(LAB + "/eip", "missing", "free=0"),
           Check(LAB + "/vpc", "missing", "free=0"), Check(LAB + "/read", "ok")]
    assert preflight.fix_lines(CODE, checks) == [
        "%s fix %s/admin/domain, %s/admin/user, %s/admin/password -> the owner runs awb keys unlock"
        % (CODE, LAB, LAB, LAB),
        "%s fix %s/admin/login -> the owner runs awb tenant password %s" % (CODE, LAB2, LAB2),
        "%s fix %s/eip, %s/vpc -> the session runs awb tenant tags %s" % (CODE, LAB, LAB, LAB)]


def test_the_commands_the_fix_lines_name_exist(capsys):
    """Every command a fix line names is a command of this version: its help is printed."""
    named = {preflight.fix(CODE, c)[1] for c in (
        Check("grant", "missing", "kind=project"), Check("tenants", "unknown", "key-service"),
        Check(LAB + "/read", "missing"), Check(LAB + "/eip", "missing", "free=0"),
        Check(LAB + "/admin/login", "missing", "refused"),
        Check(preflight.handle("host", "docs.example.org"), "missing", "host-list"))}
    assert len(named) == 6
    for command in sorted(named):
        words = command.split()[1:3]
        try:
            code = cli.main(words + ["--help"])
        except SystemExit as stop:
            code = stop.code
        out = capsys.readouterr()
        assert code in (0, None) and ("usage: awb " + " ".join(words)) in out.out, (command, out.err)
        assert words != ["doc", "hosts"] or "add HOST" in out.out


# --------------------------------------------------------------------------- the command and the hook

def test_the_preflight_ends_with_the_fix_lines(home, lab, capsys):
    lab.resources[0]["used"] = 2                                                   # no free elastic IP
    path = lab.store / ("awb/admin/%s/password.gpg" % LAB)
    stamp = lab.metadata[LAB]["store_times"]["awb/admin/%s/password" % LAB] + 100
    os.utime(path, ns=(stamp, stamp))                                             # the store is newer than loaded
    assert cli.main(["projects", "preflight", CODE]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert "%s %s/eip missing free=0" % (CODE, LAB) in lines
    assert "%s %s/admin/password missing store-age" % (CODE, LAB) in lines
    assert lines[-2:] == ["%s fix %s/eip -> the session runs awb tenant tags %s" % (CODE, LAB, LAB),
                          "%s fix %s/admin/password -> the owner runs awb keys unlock" % (CODE, LAB)]
    assert all(line.startswith(CODE + " ") for line in lines)


def test_the_plain_preflight_makes_no_login_and_login_asks_once_per_lab_tenant(home, lab, capsys):
    assert LAB + "/admin/login" not in seen(home, login=False)
    assert cli.main(["projects", "preflight", CODE]) == 0
    assert lab.asked == [] and "/admin/login" not in capsys.readouterr().out
    assert cli.main(["projects", "preflight", CODE, "--login"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "%s %s/admin/login ok" % (CODE, LAB) in out and not any(" fix " in line for line in out)
    assert len(lab.asked) == 1
    req = lab.asked[0]
    assert (req["op"], req["action"], req["tenant"], req["project"]) == ("lab_run", "login", LAB, CODE)
    assert set(req) == {"op", "action", "tenant", "project", "token"}


def test_a_refused_login_is_missing_with_the_password_command_and_no_error_text(home, lab, capsys):
    lab.login = {"ok": False, "error": STALE.replace("HTTP 401", "HTTP 401 IAM.0062 " + fx.CUSTOMER_FORMS[0], 1)}
    assert seen(home)[LAB + "/admin/login"] == Check(LAB + "/admin/login", "missing", "refused")
    assert cli.main(["projects", "preflight", CODE, "--login"]) == 1
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert "%s %s/admin/login missing refused" % (CODE, LAB) in lines
    assert lines[-1] == "%s fix %s/admin/login -> the owner runs awb tenant password %s" % (CODE, LAB, LAB)
    fx.assert_no_fixture_name(out)
    assert "IAM.0062" not in out and "stale" not in out


def test_a_login_that_is_not_loaded_names_the_unlock(home, lab):
    lab.login = {"ok": False, "error": labadmin.LOGIN_LINE % LAB}
    check = seen(home)[LAB + "/admin/login"]
    assert check == Check(LAB + "/admin/login", "missing", "not-loaded")
    assert preflight.fix(CODE, check) == (preflight.OWNER, "awb keys unlock")


@pytest.mark.parametrize("answer", [{"ok": False, "error": "no answer from iam (TimeoutError)"},
                                    {"ok": False, "error": "busy", "busy": True}, {"ok": True}, {"ok": True, "login": "key"},
                                    "ok", None, OSError("gone"), keys.KeysError("the key service is not running")])
def test_an_answer_that_proves_nothing_is_unknown(home, lab, answer):
    lab.login = answer
    assert seen(home)[LAB + "/admin/login"] == Check(LAB + "/admin/login", "unknown", "key-service")


def test_a_store_newer_than_the_loaded_login_is_not_tried(home, lab):
    """A login with the old password would be a failed login in the tenant; the unlock comes first."""
    path = lab.store / ("awb/admin/%s/password.gpg" % LAB)
    stamp = lab.metadata[LAB]["store_times"]["awb/admin/%s/password" % LAB] + 100
    os.utime(path, ns=(stamp, stamp))
    found = seen(home)
    assert found[LAB + "/admin/password"].status == "missing" and LAB + "/admin/login" not in found
    assert lab.asked == []


def test_only_a_lab_tenant_with_a_loaded_admin_login_is_asked(home, lab):
    lab.metadata[LAB]["admin"] = False
    assert LAB + "/admin/login" not in seen(home) and lab.asked == []
    lab.metadata.clear()
    lab.metadata[fx.TENANT_ONE] = {"roles": ["read"], "admin": True, "store_times": {}}     # no lab tenant
    assert not any(h.endswith("/admin/login") for h in seen(home)) and lab.asked == []


def test_the_session_hook_carries_the_fix_lines_and_never_a_login(home, lab, monkeypatch, capsys):
    monkeypatch.setattr(hooks, "name_hits", lambda *a: [])
    monkeypatch.setattr(hooks, "_sealed", lambda: False)
    lab.resources[0]["used"] = 2
    hooks.hook_session_start({"cwd": str(lab.root), "session_id": "session-fix-lines"})
    out = capsys.readouterr().out
    assert "%s %s/eip missing free=0" % (CODE, LAB) in out
    assert "%s fix %s/eip -> the session runs awb tenant tags %s" % (CODE, LAB, LAB) in out
    assert lab.asked == []


# --------------------------------------------------------------------------- the key service

def test_the_key_service_logs_in_once_and_opens_no_run(session, fake):
    svc, uid = session
    answer = run_op(svc, uid, "login")
    assert answer == {"ok": True, "tenant": LAB, "project": PROJECT, "login": "ok"}
    assert labruns.load_runs(svc.paths_fn()) == [] and fake.store == {} and fake.deleted == []
    assert run_op(svc, uid, "status")["runs"] == []
    run = run_op(svc, uid, "start")                                              # a start after it works as before
    assert run["ok"]


def test_the_key_service_says_a_refused_login_as_http_401(session, fake):
    svc, uid = session
    with svc.lock:
        svc.tenants[LAB]["admin"] = dict(svc.tenants[LAB]["admin"], password="an-old-" + "pass" + "word")
    answer = run_op(svc, uid, "login")
    assert not answer["ok"] and answer["error"].startswith("HTTP 401")
    assert "an-old-" not in str(answer)
    assert labruns.load_runs(svc.paths_fn()) == []
    # the preflight reads that answer as a refused login
    check = tenanttags._login_check(Check, lambda sock, req, **kw: answer, LAB, PROJECT, None)
    assert check == Check(LAB + "/admin/login", "missing", "refused")


def test_the_login_test_has_the_gate_of_a_run_start(session, svc):
    service, uid = session
    for extra in ({"tenant": NOT_LAB}, {"project": "tcp-none"}, {"tenant": "no such tenant"}):
        login, start = run_op(service, uid, "login", **extra), run_op(service, uid, "start", **extra)
        assert not login["ok"] and login["error"] == start["error"]
    service._granted = lambda code: False                                        # no grant of the owner
    login, start = run_op(service, uid, "login"), run_op(service, uid, "start")
    assert not login["ok"] and login["error"] == start["error"]
    service._console_uid = lambda: uid                                           # the console runs no lab run
    assert "console" in run_op(service, uid, "login")["error"]
    assert labruns.load_runs(service.paths_fn()) == []


def test_a_login_that_is_not_loaded_is_refused_like_a_start(session):
    svc, uid = session
    with svc.lock:
        svc.tenants[LAB].pop("admin", None)
    answer = run_op(svc, uid, "login")
    assert not answer["ok"] and answer["error"] == labadmin.LOGIN_LINE % LAB
    check = tenanttags._login_check(Check, lambda sock, req, **kw: answer, LAB, PROJECT, None)
    assert check == Check(LAB + "/admin/login", "missing", "not-loaded")
