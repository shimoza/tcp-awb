"""`awb host clients` (awb/clients.py, the owner's word of 2026-12-12): the version and the end of the login of every
Claude client of the host, a warning 7 days before the end and no account data anywhere."""
import datetime as dt
import json
import subprocess

import pytest

from awb import clients, hostwatch, ownerwait, status_shape

NOW = dt.datetime(2026, 12, 12, 17, 0, tzinfo=dt.timezone.utc)
TODAY = NOW.date()
HEAD = "Login method: Claude plan\nOrganization: secret-org\nEmail: someone@example.invalid\n"


def signed(line):
    return HEAD + line + "\n"


@pytest.mark.parametrize("role,text,want", [
    ("work", signed("Sign-in ends: between 2027-01-07 and 2027-01-10 (2027-01-10T07:48:58.664Z)"),
     ("ok", "2027-01-07", "2027-01-10")),
    ("work", signed("Sign-in ends: between 2026-12-18 and 2026-12-21 (2026-12-21T07:48:58.664Z)"),
     ("soon", "2026-12-18", "2026-12-21")),
    ("work", signed("Sign-in ends: between 2026-12-19 and 2026-12-21 (2026-12-21T07:48:58.664Z)"),
     ("ok", "2026-12-19", "2026-12-21")),
    ("work", signed("Sign-in ends: any day now, by 2026-12-13 (2026-12-13T15:14:11.266Z)"),
     ("soon", "2026-12-12", "2026-12-13")),
    ("work", signed("Sign-in ends: between 2026-12-01 and 2026-12-04 (2026-12-04T07:48:58.664Z)"),
     ("over", "2026-12-01", "2026-12-04")),
    ("build", HEAD, ("unknown", None, None)),
    ("owner", "Not logged in. Run claude auth login to authenticate.", ("off", None, None)),
    ("work", "Not logged in. Run claude auth login to authenticate.", ("over", None, None)),
    ("work", None, ("silent", None, None)),
    ("work", "something else", ("silent", None, None)),
])
def test_the_sign_in_line_gives_the_state_and_the_days(role, text, want):
    assert clients.judge(role, text, TODAY) == want


def fake(answers):
    def run(args, **kw):
        assert args[:2] == ["runuser", "-u"] and args[4:6] == ["env", "-i"] and kw["timeout"] == clients.TIMEOUT
        return subprocess.CompletedProcess(args, 0, answers["version" if "--version" in args else "auth"], "")
    return run


def sample(tmp_path, line):
    import getpass

    who = [("work", getpass.getuser(), str(tmp_path / "claude"))]
    (tmp_path / "claude").write_text("x")
    return clients.collect(NOW, fake({"version": "2.1.346 (client)\n", "auth": signed(line)}), who)


def test_the_state_carries_no_account_data_and_reads_back(tmp_path):
    view = sample(tmp_path, "Sign-in ends: between 2026-12-14 and 2026-12-17 (2026-12-17T07:48:58.664Z)")
    path = tmp_path / "state" / "clients.json"
    clients.write(view, path)
    text = path.read_text()
    assert "secret-org" not in text and "@" not in text and "plan" not in text
    assert clients.read(path) == view and view["rows"][0]["version"] == "2.1.346"
    assert view["rows"][0]["state"] == "soon"
    path.write_text(json.dumps(dict(view, rows=[dict(view["rows"][0], state="someone@example.invalid")])))
    assert clients.read(path) == {"written": None, "rows": []}


def test_a_login_that_ends_soon_reaches_his_list_the_board_and_the_console(tmp_path, monkeypatch):
    from awb.tcp import board
    from awb.tcp.web import owner_actions

    monkeypatch.setenv("AWB_HOST_WATCH", str(tmp_path / "hw" / "state.json"))
    monkeypatch.setattr(clients, "accounts", lambda conf=None: [("work", "worker", "/w/claude")])
    assert ownerwait.client_items() == [] and board.host_line(NOW) == ""
    view = sample(tmp_path, "Sign-in ends: between 2026-12-14 and 2026-12-17 (2026-12-17T07:48:58.664Z)")
    clients.write(view)
    item, = ownerwait.client_items()
    assert "work user ends by 2026-12-17, possibly from 2026-12-14" in item.text
    assert item.block == "cd /tmp && sudo -u worker -H /w/claude auth login"
    assert board.host_line(NOW).startswith("host: the Claude login of the work user ends by 2026-12-17")
    status_shape.validate_extras({"clients": view})
    with pytest.raises(status_shape.StatusError, match="clients"):
        status_shape.validate_extras({"clients": dict(view, account="x")})
    status = {"written": "2026-12-12T17:00:00Z", "vault": {}, "keys": {}, "deployed": {}, "page": {}}
    assert owner_actions.answer("/api/owner/state", dict(status, clients=view), NOW.timestamp())[1]["clients"] == view
    assert owner_actions.answer("/api/owner/state", status, NOW.timestamp())[1]["clients"]["rows"] == []


def test_a_fault_of_the_client_check_never_stops_the_host_check(monkeypatch, capsys):
    monkeypatch.setattr(clients, "collect", lambda: 1 / 0)
    hostwatch._write_clients()
    assert "not checked (ZeroDivisionError)" in capsys.readouterr().err


def test_the_command_prints_the_table(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AWB_HOST_WATCH", str(tmp_path / "state.json"))
    assert hostwatch.main(["clients"]) == 0 and "no check yet" in capsys.readouterr().out
    clients.write(sample(tmp_path, "Sign-in ends: between 2027-01-07 and 2027-01-10 (2027-01-10T07:48:58.664Z)"))
    assert hostwatch.main(["clients"]) == 0
    assert "2027-01-07 .. 2027-01-10" in capsys.readouterr().out


def test_an_old_build_client_is_named_to_development_and_not_to_him(tmp_path, monkeypatch):
    row = {"user": "build", "version": "2.1.296", "updated": "2026-11-12", "from": None, "until": None,
           "state": "unknown"}
    view = {"written": "2026-12-12T17:00:00Z", "rows": [row]}
    assert clients.old_build(view, TODAY) == ""
    assert "2.1.296 is 31 days old" in clients.old_build(view, TODAY + dt.timedelta(days=1))
    assert clients.warnings(view) == []
    path = tmp_path / "clients.json"
    clients.write(dict(view, rows=[dict(row, updated="2020-01-01")]), path)
    item, = ownerwait.client_items(path)
    assert item.kind == "dev" and item.block is None


def test_the_build_login_is_no_step_of_his_while_the_builds_run_on_the_key():
    view = {"written": None, "rows": [{"user": "build", "version": "2.1.346", "updated": "2026-12-12",
                                       "from": "2026-12-18", "until": "2026-12-21", "state": "soon"}]}
    assert clients.warnings(view, {"build_model": "key"}) == []
    assert len(clients.warnings(view, {"build_model": "login"})) == 1 == len(clients.warnings(view, {}))


def test_the_clients_are_asked_twice_a_day_and_at_each_run_while_a_warning_stands():
    row = {"user": "work", "version": "2.1.346", "updated": "2026-12-12", "from": "2027-01-07", "until": "2027-01-10",
           "state": "ok"}
    view = {"written": "2026-12-12T17:00:00Z", "rows": [row]}
    assert clients.due({"written": None, "rows": []}, NOW)
    assert not clients.due(view, NOW + dt.timedelta(hours=11))
    assert clients.due(view, NOW + dt.timedelta(hours=12))
    assert clients.due(dict(view, rows=[dict(row, state="soon")]), NOW + dt.timedelta(minutes=15))
