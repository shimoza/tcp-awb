"""awb/channels.py: the liveness of every channel that tells the owner something (`awb watch channels`).

Planted faults: a mail that was never sent, a topic with no confirmed subscription, a deleted CTS alert, a timer that
stopped firing, a timer whose last run failed and a host watch that went stale. Each must show as silent or failing;
the weekly test mail goes out at most once a week and only through the key service's notify. The key service is the
real one on throw-away sockets with its cloud calls stood in; every time, count and id is invented.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import shutil
import tempfile
from pathlib import Path

import pytest

from awb import channels, cli, status_shape
from awb.tcp import keys, owner
from awb.tcp.web import owner_actions

NOW = dt.datetime(2026, 12, 6, 9, 0, 0, tzinfo=dt.timezone.utc)


def ago(**kw) -> str:
    return channels._z(NOW - dt.timedelta(**kw))


@pytest.fixture
def state(tmp_path, monkeypatch):
    path = tmp_path / "channels" / "state.json"
    monkeypatch.setenv(channels.STATE_ENV, str(path))
    return path


def by_name(v: dict) -> dict:
    return {r["channel"]: r for r in v["rows"]}


def view(st: dict, units=(), host=None, topic=True, written=False) -> dict:
    return channels.view(NOW, state=st, units=list(units), host=host or {"state": "ok", "written": ago(minutes=3)},
                         topic=topic, status_written=written)


GOOD_CHECK = {"at": ago(hours=1), "confirmed": 1, "unconfirmed": 0, "other": 0, "cts": "present"}


# --------------------------------------------------------------------------- the mail and its delivery


def test_a_recent_mail_and_a_confirmed_subscription_are_ok():
    v = view({"since": ago(days=30), "last_ok": ago(days=2), "check": GOOD_CHECK})
    rows = by_name(v)
    assert rows["mail"]["state"] == "ok" and rows["delivery"]["state"] == "ok" and rows["cts-alert"]["state"] == "ok"
    assert v["bad"] == 0 and channels.line(v) == ""


def test_a_week_without_any_sent_mail_is_silent():
    rows = by_name(view({"since": ago(days=30), "last_ok": ago(days=channels.MAIL_DAYS + 1), "check": GOOD_CHECK}))
    assert rows["mail"]["state"] == "silent" and "no mail sent for 9 days" in rows["mail"]["why"]


def test_a_mail_that_was_never_sent_is_silent_once_the_record_is_old():
    rows = by_name(view({"since": ago(days=channels.MAIL_DAYS + 2), "check": GOOD_CHECK}))
    assert rows["mail"]["state"] == "silent"
    assert by_name(view({"since": ago(days=1)}))["mail"]["state"] == "unknown"


def test_the_last_mail_failed_is_failing_with_its_word():
    rows = by_name(view({"since": ago(days=30), "last_ok": ago(days=2), "last_fail": ago(hours=2),
                         "fail_why": "no lab key of the bucket tenant", "check": GOOD_CHECK}))
    assert rows["mail"]["state"] == "failing" and "no lab key of the bucket tenant" in rows["mail"]["why"]


def test_no_confirmed_subscription_means_every_mail_goes_nowhere():
    check = dict(GOOD_CHECK, confirmed=0, unconfirmed=1)
    v = view({"since": ago(days=30), "last_ok": ago(hours=5), "check": check})
    row = by_name(v)["delivery"]
    assert row["state"] == "failing" and "goes nowhere" in row["why"]
    assert v["bad"] == 1 and channels.line(v).startswith("channels: delivery failing")


def test_a_delivery_check_that_stopped_running_is_silent():
    rows = by_name(view({"since": ago(days=30), "last_ok": ago(hours=5),
                         "check": dict(GOOD_CHECK, at=ago(days=channels.CHECK_DAYS + 1))}))
    assert rows["delivery"]["state"] == "silent"


@pytest.mark.parametrize("word", ["absent", "disabled"])
def test_a_deleted_or_disabled_cts_alert_is_failing(word):
    rows = by_name(view({"since": ago(days=30), "last_ok": ago(hours=5), "check": dict(GOOD_CHECK, cts=word)}))
    assert rows["cts-alert"]["state"] == "failing" and word in rows["cts-alert"]["why"]


def test_a_host_without_a_topic_has_the_mail_off():
    rows = by_name(view({}, topic=False))
    assert rows["mail"]["state"] == "off" and "delivery" not in rows


# --------------------------------------------------------------------------- the host watch, the status, the timers


def test_a_stale_or_missing_host_watch_is_named():
    assert by_name(view({}, host={"state": "stale", "written": ago(hours=2)}))["host-watch"]["state"] == "silent"
    assert by_name(view({}, host={"state": "missing", "written": None}))["host-watch"]["state"] == "failing"
    assert by_name(view({}, host={"state": "bad", "written": ago(minutes=5)}))["host-watch"]["state"] == "ok"


def test_the_console_status_is_silent_after_five_minutes():
    assert by_name(view({}, written=ago(minutes=2)))["owner-status"]["state"] == "ok"
    assert by_name(view({}, written=ago(minutes=30)))["owner-status"]["state"] == "silent"
    assert "owner-status" not in by_name(view({}))


def unit(name, minutes_ago, result="success", active=False):
    return {"unit": name, "active": active, "result": result, "start": NOW - dt.timedelta(minutes=minutes_ago),
            "exit": None}


def test_a_timer_that_stopped_firing_is_silent_and_a_failed_run_failing():
    rows = by_name(view({}, units=[
        unit("awb-owner-mail", 60 * 24 * 3),                 # daily, last run three days ago
        unit("awb-build-nudge", 20),                         # every 15 minutes, within twice plus slack
        unit("awb-kb-recheck-watch", 15, result="exit-code"),
        unit("awb-dataset-weekly", 60 * 24 * 8),             # weekly, eight days is fine
        unit("awb-task-b-101", 60 * 24 * 30),                # not a timer job of RHYTHMS
    ]))
    assert rows["timer awb-owner-mail"]["state"] == "silent"
    assert rows["timer awb-build-nudge"]["state"] == "ok"
    assert rows["timer awb-kb-recheck-watch"]["state"] == "failing"
    assert rows["timer awb-dataset-weekly"]["state"] == "ok"
    assert "timer awb-task-b-101" not in rows


def test_no_systemctl_is_one_unknown_row():
    v = channels.view(NOW, state={}, units=None, host=None, topic=True)
    assert by_name(v)["timer awb-*"]["state"] == "unknown" and by_name(v)["host-watch"]["state"] == "unknown"


# --------------------------------------------------------------------------- the weekly test


def test_the_weekly_test_goes_out_only_when_no_mail_went_out_for_a_week(state):
    sent, asked = [], []

    def request(sock, obj, timeout=None):
        asked.append(obj["op"])
        return {"ok": True, "confirmed": 1, "cts": "present"}

    def send(subject, body):
        sent.append(subject)
        return "sent"

    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"since": ago(days=40), "last_ok": ago(days=2)}))
    words = channels.weekly(request, send, NOW)
    assert asked == ["notify_check"] and sent == [] and "not due" in words[-1]
    state.write_text(json.dumps({"since": ago(days=40), "last_ok": ago(days=9), "last_test": ago(days=3)}))
    assert channels.weekly(request, send, NOW)[-1].startswith("test: not due, the last test") and sent == []
    state.write_text(json.dumps({"since": ago(days=40), "last_ok": ago(days=9), "last_test": ago(days=8)}))
    assert channels.weekly(request, send, NOW)[-1] == "test: sent"
    assert sent == [channels.TEST_SUBJECT]


def test_the_weekly_run_never_raises_and_names_an_old_key_service(state):
    def request(sock, obj, timeout=None):
        return {"ok": False, "error": "unknown operation"}

    def send(subject, body):
        raise OSError("down")

    words = channels.weekly(request, send, NOW)
    assert words == ["check refused (deploy the notify_check operation)", "test: not sent"]


# --------------------------------------------------------------------------- the key service


@contextlib.contextmanager
def service(tmp_path):
    d = Path(tempfile.mkdtemp(prefix="awbc", dir="/tmp"))
    s = keys.Service(d / "admin.sock", d / "call.sock", log_dir=tmp_path / "log")
    s.sent = []
    s._notify = lambda subject, message: s.sent.append(subject) or s.topic_ok
    s.topic_ok = True
    s.start()
    try:
        yield s
    finally:
        s.stop()
        shutil.rmtree(d, ignore_errors=True)


def test_the_key_service_records_every_notify_and_holds_the_test_to_one_a_week(home, tmp_path, state):
    with service(tmp_path) as s:
        ask = lambda obj: keys.request(s.admin_path, obj)          # noqa: E731
        assert ask({"op": "notify", "subject": "Workbench build B-101: green", "message": "m"})["sent"] is True
        rec = channels.load()
        assert rec["last_ok"] and rec["kinds"]["build"] == rec["last_ok"] and "last_fail" not in rec
        s.topic_ok = False
        assert ask({"op": "notify", "subject": "Workbench: 2 items wait on you", "message": "m"})["sent"] is False
        rec = channels.load()
        assert rec["fail_why"] == "no notify topic" and "list" in rec["kinds"]
        assert ask({"op": "notify", "subject": channels.TEST_SUBJECT, "message": "m"})["ok"] is True
        again = ask({"op": "notify", "subject": channels.TEST_SUBJECT, "message": "m"})
        assert again["ok"] is False and "a test mail went out on" in again["error"]
        assert s.sent.count(channels.TEST_SUBJECT) == 1
        assert json.loads(state.read_text()) == channels.load() and oct(state.stat().st_mode)[-3:] == "600"


def test_the_delivery_check_records_counts_and_never_an_endpoint(home, tmp_path, state):
    with service(tmp_path) as s:
        s._notify_check = lambda: {"confirmed": 0, "unconfirmed": 2, "other": 1, "cts": "absent"}
        answer = keys.request(s.admin_path, {"op": "notify_check"})
        assert answer == {"ok": True, "confirmed": 0, "unconfirmed": 2, "other": 1, "cts": "absent"}
    check = channels.load()["check"]
    assert {k: check[k] for k in ("confirmed", "unconfirmed", "other", "cts")} == {
        "confirmed": 0, "unconfirmed": 2, "other": 1, "cts": "absent"}
    assert "notify_check" in keys.ADMIN_OPS


def test_the_counts_read_the_status_of_each_subscription_and_the_cts_listing():
    data = {"subscriptions": [{"status": 1, "endpoint": "invented"}, {"status": 0}, {"status": 3}, {"status": 1}]}
    assert channels.subscription_counts(data) == {"confirmed": 2, "unconfirmed": 1, "other": 1}
    assert channels.subscription_counts({}) == {"confirmed": 0, "unconfirmed": 0, "other": 0}
    name = "awb_new_access_key"
    assert channels.cts_word({"notifications": [{"notification_name": name, "status": "enabled"}]}, name) == "present"
    assert channels.cts_word({"notifications": [{"notification_name": name, "status": "disabled"}]}, name) == "disabled"
    assert channels.cts_word({"notifications": []}, name) == "absent"


def test_a_record_with_a_foreign_value_reads_without_it(state):
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"last_ok": "yesterday", "fail_why": "Topic urn:smn:invented", "since": ago(days=1),
                                 "check": {"at": ago(hours=1), "confirmed": "many", "error": "x" * 300}}))
    assert channels.load() == {"since": ago(days=1), "check": {"at": ago(hours=1)}}


# --------------------------------------------------------------------------- the console and the command


def test_the_view_is_a_valid_status_field_and_reaches_the_owner_state():
    v = view({"since": ago(days=30), "last_ok": ago(days=2), "check": dict(GOOD_CHECK, confirmed=0)},
             units=[unit("awb-owner-mail", 60 * 24 * 3)], written=ago(minutes=1))
    assert channels.view_ok(v)
    status_shape.validate_extras({"channels": v})
    with pytest.raises(status_shape.StatusError, match="channels"):
        status_shape.validate_extras({"channels": dict(v, rows=[dict(v["rows"][0], why="an address a@b.example")])})
    status = {"written": ago(minutes=1), "vault": {}, "keys": {}, "deployed": {}, "page": {}, "channels": v}
    code, data = owner_actions.answer("/api/owner/state", status, NOW.timestamp())
    assert code == 200 and data["channels"] == v
    code, data = owner_actions.answer("/api/owner/state", dict(status, channels=None) and
                                      {k: x for k, x in status.items() if k != "channels"}, NOW.timestamp())
    assert data["channels"] == {"rows": [], "bad": 0}


def test_the_owner_page_shows_the_channels_tile():
    page = (Path(owner.__file__).parent / "web" / "owner.html").read_text(encoding="utf-8")
    assert "Alert channels" in page and "s.channels" in page


def test_the_command_prints_one_line_per_channel_and_exits_1_on_a_silent_one(home, monkeypatch, capsys):
    v = view({"since": ago(days=30), "last_ok": ago(days=20), "check": GOOD_CHECK})
    monkeypatch.setattr(channels, "view", lambda **kw: v)
    assert cli.main(["watch", "channels"]) == 1
    out = capsys.readouterr().out
    assert "mail" in out and "silent" in out and "delivery" in out
    assert cli.main(["watch", "channels", "--json"]) == 1
    assert json.loads(capsys.readouterr().out) == v


def test_the_daily_mail_timer_runs_the_check_and_the_weekly_test(home, monkeypatch, capsys):
    from awb import ownerwait

    runs = []
    monkeypatch.setattr(ownerwait, "mail", lambda send=None: "empty")
    monkeypatch.setattr(channels, "weekly", lambda: runs.append(1) or ["check: 1 confirmed, cts present",
                                                                       "test: not due"])
    assert owner.main(["status", "--mail"]) == 0
    out = capsys.readouterr().out
    assert runs == [1] and "awb owner: channels check: 1 confirmed" in out


def test_the_owner_page_draws_the_tile_and_a_note_per_bad_channel():
    """The page run in node with the stand-in DOM of tests/test_console_now_health.py; the input goes through
    standard input, not the command line (one argument of node -e holds at most 128 KiB, docs/limits.md L-TEST-2)."""
    import re
    import subprocess

    from tests.test_console_now_health import OWNER_HARNESS

    page = (Path(owner.__file__).parent / "web" / "owner.html").read_text(encoding="utf-8")
    script = re.search(r"<script>(.*?)</script>", page, re.S)[1]
    harness = OWNER_HARNESS.replace(
        "const out={health:", "const out={state:text(nodes.state),stateCls:cls(nodes.state),"
        "note:nodes['state-note'].textContent,health:")
    assert harness != OWNER_HARNESS
    v = view({"since": ago(days=30), "last_ok": ago(days=20), "check": GOOD_CHECK})
    state = {"csrf": "c", "vault": {"state": "unlocked"}, "keys": {"state": "unlocked"}, "written": ago(minutes=1),
             "stale": False, "channels": v}

    def render(answer):
        prog = "const INPUT=JSON.parse(require('fs').readFileSync(0,'utf8'));\n" + harness
        r = subprocess.run(["node", "-e", prog], input=json.dumps({"html": page, "script": script, "answers": {
            "/api/owner/state": answer}}), capture_output=True, text=True, timeout=15)
        assert r.returncode == 0, r.stderr
        return {k: re.sub(r"\s+", " ", x) if isinstance(x, str) else x for k, x in json.loads(r.stdout).items()}

    out = render(state)
    assert "Alert channels mail silent" in out["state"] and "mail: no mail sent for 20 days." in out["note"]
    good = render(dict(state, channels=view({"since": ago(days=30), "last_ok": ago(days=1), "check": GOOD_CHECK})))
    assert "Alert channels alive" in good["state"] and "mail:" not in good["note"]
    assert "Alert channels" not in render({k: x for k, x in state.items() if k != "channels"})["state"]
