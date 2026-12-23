"""`awb watch channels`: is every channel that tells the owner something still alive, end to end where it can be told.

A quiet week can mean nothing happened or that the alerts died: one host elsewhere had a week of silence that was a
dead mail server. Every owner mail of the Workbench goes one way, the key service's notify to the SMN topic
`notify_topic` of keys.conf (awb/tcp/keys.py `_notify`): the daily list (awb-owner-mail.timer), the pushes of the
minute timer (awb/events.py), the build runner and its nudge, the recheck watch, awb ui watch. The CTS alert of a new
access key (`awb tenant setup --alerts`) is published by the cloud to an SMN topic too. The rest the owner reads: the
owner console status (written every minute), the host watch (every 15 minutes) and the timer jobs.

    awb watch channels            one line per channel: ok, silent, failing, unknown or off, with the last proof
    awb watch channels --json     the same as JSON (the owner console reads the same view from the status)
    awb watch channels --test     the delivery check now, and the weekly test mail when it is due

The channels and their proof:

- mail: the key service records every notify it was asked for (the time, sent or not, a fixed word why not and the
  kind of the subject: list, build, test or other) in STATE. Failing when the last notify failed; silent when no mail
  went out for MAIL_DAYS (the weekly test sends one at least every TEST_DAYS).
- delivery: a sent notify proves only that the topic took the message. The delivery check (`notify_check` of the
  key service, once a day from the owner's daily mail timer and on `--test`) reads the subscriptions of the topic and
  counts them by status, never an endpoint: no confirmed subscription means every mail goes nowhere. Silent when the
  check is older than CHECK_DAYS.
- cts-alert: the same check reads the CTS key event notification `awb_new_access_key` of the bucket tenant: absent or
  disabled is failing.
- host-watch: the state of awb host watch (awb/hostwatch.py read): stale or missing is a finding of its own.
- owner-status: the age of the console's status file (only on the command line; the console marks it itself).
- timer NAME: every awb timer job of RHYTHMS whose last run started longer ago than twice its rhythm plus SLACK is
  silent, one whose last run failed is failing (the run times of awb/events.py job_units).

The weekly test mail goes to the owner's topic alone (the one notify of the key service, which sends nowhere else) and
at most once in TEST_DAYS: when no mail at all went out in that time. The key service enforces the week itself, so a
test asked for twice is refused there. Nothing else is ever sent by this module.

The core of the check has no import of the platform package (tests/test_price.py): the key service client, the
topic setting and the owner status file reach it through PLATFORM, which awb/tcp/channelwatch.py fills on import.
`awb watch` and the owner's timers go through that module.

STATE is `$XDG_STATE_HOME/awb-channels/state.json` of the owner (AWB_CHANNELS_STATE for the tests), mode 600, written
by the key service alone: times, counts and fixed words, never an address, a topic or a value.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

STATE_ENV = "AWB_CHANNELS_STATE"
MAIL_DAYS = 8
"""A mail channel without a sent mail for this long is silent: the weekly test sends one every TEST_DAYS."""
TEST_DAYS = 7
CHECK_DAYS = 2
"""The delivery check runs once a day (the owner's 08:00 mail timer); older than this it is silent."""
SLACK_MINUTES = 10
RHYTHMS = {
    "awb-owner-mail": 24 * 60, "awb-host-watch": 15, "awb-build-nudge": 15, "awb-kb-recheck-watch": 15,
    "awb-import-auto": 2, "awb-egress": 5, "awb-check-learn": 24 * 60, "awb-work-update": 24 * 60,
    "awb-kb-commit": 24 * 60, "awb-platform-status": 15, "awb-report-codes": 60, "awb-report-codes-work": 60,
    "awb-kb-recheck": 7 * 24 * 60, "awb-dataset-weekly": 7 * 24 * 60, "awb-refresh-weekly": 7 * 24 * 60,
    "awb-mirror-notes": 24 * 60,
}
"""Minutes between two runs of the timer jobs that tell the owner something or feed what he reads (seal/setup.sh,
seal/*.timer, seal/work-jobs/*.timer)."""
STATUS_STALE_MINUTES = 5
TEST_SUBJECT = "Workbench: weekly channel test"
TEST_BODY = ("This is the weekly test of the mail channel of the Workbench. It goes out only when no other mail went "
             "out for a week. Nothing to do.\n")
KINDS = ("list", "build", "test", "other")
WORD_RE = re.compile(r"^[a-z][a-z0-9 -]{0,59}$")
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
STATES = ("ok", "silent", "failing", "unknown", "off")
NAME_RE = re.compile(r"^(?:mail|delivery|cts-alert|host-watch|owner-status|timer awb-[a-z0-9-]{1,40})$")
ROWS_MAX = 40
OWNER_STATUS = Path("/var/lib/awb-owner-status/status.json")      # awb.tcp.owner.STATUS
PLATFORM: dict = {}
"""Filled by awb/tcp/channelwatch.py: request(sock, obj, timeout) and send(subject, body) of the key service,
admin() its admin socket, topic() True when notify_topic is set."""
_LOCK = threading.Lock()


def state_path() -> Path:
    env = os.environ.get(STATE_ENV)
    if env:
        return Path(env)
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "awb-channels" / "state.json"


def _now(now: dt.datetime | None = None) -> dt.datetime:
    return (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc).replace(microsecond=0)


def _z(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _t(text) -> dt.datetime | None:
    if not isinstance(text, str) or not TIME_RE.match(text):
        return None
    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def kind_of(subject: str) -> str:
    """The kind of an owner mail by its subject: the fixed subjects of the senders, never their text."""
    s = subject or ""
    if s == TEST_SUBJECT:
        return "test"
    if s.startswith("Workbench build "):
        return "build"
    if "wait on you" in s or "waits on you" in s:
        return "list"
    return "other"


def load(path: Path | None = None) -> dict:
    """The record, every field checked again; {} when there is none or it cannot be read."""
    path = path or state_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for key in ("since", "last_ok", "last_fail", "last_test"):
        if _t(raw.get(key)):
            out[key] = raw[key]
    if isinstance(raw.get("fail_why"), str) and WORD_RE.match(raw["fail_why"]):
        out["fail_why"] = raw["fail_why"]
    kinds = raw.get("kinds")
    if isinstance(kinds, dict):
        out["kinds"] = {k: v for k, v in kinds.items() if k in KINDS and _t(v)}
    check = raw.get("check")
    if isinstance(check, dict) and _t(check.get("at")):
        c = {"at": check["at"]}
        for k in ("confirmed", "unconfirmed", "other"):
            if type(check.get(k)) is int and 0 <= check[k] <= 10000:
                c[k] = check[k]
        for k in ("cts", "error"):
            if isinstance(check.get(k), str) and WORD_RE.match(check[k]):
                c[k] = check[k]
        out["check"] = c
    return out


def _write(state: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".state-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, sort_keys=True)
            fh.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _update(change, path: Path | None = None, now: dt.datetime | None = None) -> dict:
    path = path or state_path()
    with _LOCK:
        state = load(path)
        state.setdefault("since", _z(_now(now)))
        change(state)
        _write(state, path)
    return state


def test_refusal(path: Path | None = None, now: dt.datetime | None = None) -> str | None:
    """Why a test mail is refused now (one went out less than TEST_DAYS ago), or None. The key service asks it
    before it sends a mail of TEST_SUBJECT, so the week holds whoever asks."""
    last = _t(load(path).get("last_test"))
    if last and _now(now) - last < dt.timedelta(days=TEST_DAYS):
        return "a test mail went out on %s, the next one from %s" % (_z(last)[:10],
                                                                       _z(last + dt.timedelta(days=TEST_DAYS))[:10])
    return None


def record_send(subject: str, sent: bool, why: str = "", path: Path | None = None,
                now: dt.datetime | None = None) -> None:
    """The key service's record of one notify: sent or not, the kind of the subject and a fixed word. Never raises."""
    kind = kind_of(subject)
    stamp = _z(_now(now))

    def change(state: dict) -> None:
        state.setdefault("kinds", {})[kind] = stamp
        if kind == "test":
            state["last_test"] = stamp
        if sent:
            state["last_ok"] = stamp
        else:
            state["last_fail"] = stamp
            state["fail_why"] = why if WORD_RE.match(why or "") else "not sent"
    try:
        _update(change, path, now)
    except OSError:
        pass


def record_check(answer: dict, path: Path | None = None, now: dt.datetime | None = None) -> None:
    """The key service's record of one delivery check (`notify_check`): counts and fixed words. Never raises."""
    def change(state: dict) -> None:
        state["check"] = {"at": _z(_now(now)), **{k: answer[k] for k in ("confirmed", "unconfirmed", "other", "cts",
                                                                         "error") if k in answer}}
    try:
        _update(change, path, now)
    except OSError:
        pass


def subscription_counts(data) -> dict:
    """{confirmed, unconfirmed, other} of an SMN subscription listing: status 1 is confirmed, 0 waits for the
    confirmation (recipes/smn-http-confirm.json reads the same field), anything else is cancelled or gone."""
    out = {"confirmed": 0, "unconfirmed": 0, "other": 0}
    for s in (data or {}).get("subscriptions") or []:
        status = s.get("status") if isinstance(s, dict) else None
        out["confirmed" if status == 1 else "unconfirmed" if status == 0 else "other"] += 1
    return out


def cts_word(data, name: str) -> str:
    """present, disabled or absent: the CTS key event notification NAME in a listing of /v3/{project}/notifications."""
    for n in (data or {}).get("notifications") or []:
        if isinstance(n, dict) and n.get("notification_name") == name:
            return "disabled" if str(n.get("status") or "").lower() == "disabled" else "present"
    return "absent"


# --------------------------------------------------------------------------- the view


def _row(name: str, state: str, last: str | None, why: str) -> dict:
    return {"channel": name, "state": state, "last": last, "why": why}


def _age(t: dt.datetime, now: dt.datetime) -> str:
    minutes = int((now - t).total_seconds() // 60)
    if minutes < 120:
        return "%d min" % max(minutes, 0)
    if minutes < 48 * 60:
        return "%d h" % (minutes // 60)
    return "%d days" % (minutes // (24 * 60))


def mail_rows(state: dict, now: dt.datetime, topic: bool | None = None) -> list[dict]:
    """The rows mail, delivery and cts-alert from the record. `topic` False: no notify_topic is set, the mail
    channel is off (an unsealed host)."""
    if topic is False:
        return [_row("mail", "off", None, "no notify_topic in keys.conf: no owner mail can go out")]
    rows = []
    ok, fail = _t(state.get("last_ok")), _t(state.get("last_fail"))
    since = _t(state.get("since"))
    if fail and (not ok or fail > ok):
        rows.append(_row("mail", "failing", state.get("last_fail"),
                         "the last mail was not sent (%s)" % state.get("fail_why", "not sent")))
    elif ok and now - ok <= dt.timedelta(days=MAIL_DAYS):
        rows.append(_row("mail", "ok", state["last_ok"], "last mail sent %s ago" % _age(ok, now)))
    elif ok:
        rows.append(_row("mail", "silent", state["last_ok"], "no mail sent for %s" % _age(ok, now)))
    elif since and now - since > dt.timedelta(days=MAIL_DAYS):
        rows.append(_row("mail", "silent", None, "no mail sent since the record began %s ago" % _age(since, now)))
    else:
        rows.append(_row("mail", "unknown", None, "no mail recorded yet"))
    check = state.get("check") or {}
    at = _t(check.get("at"))
    if not at:
        rows.append(_row("delivery", "unknown", None, "the delivery check has not run yet"))
        rows.append(_row("cts-alert", "unknown", None, "the delivery check has not run yet"))
        return rows
    if now - at > dt.timedelta(days=CHECK_DAYS):
        rows.append(_row("delivery", "silent", check["at"], "not checked for %s" % _age(at, now)))
    elif check.get("error"):
        rows.append(_row("delivery", "unknown", check["at"], "the check could not read the topic (%s)" % check["error"]))
    elif check.get("confirmed", 0) > 0:
        rows.append(_row("delivery", "ok", check["at"], "%d confirmed subscription(s) of the topic" % check["confirmed"]))
    else:
        rows.append(_row("delivery", "failing", check["at"],
                         "no confirmed subscription of the topic (%d waiting, %d other): every mail goes nowhere"
                         % (check.get("unconfirmed", 0), check.get("other", 0))))
    cts = check.get("cts")
    if cts == "present":
        rows.append(_row("cts-alert", "ok", check["at"], "the CTS alert of a new access key is set"))
    elif cts in ("absent", "disabled"):
        rows.append(_row("cts-alert", "failing", check["at"],
                         "the CTS alert of a new access key is %s on the bucket tenant" % cts))
    else:
        rows.append(_row("cts-alert", "unknown", check["at"], "the CTS alert could not be read"))
    return rows


def host_row(view: dict | None) -> dict:
    if not view:
        return _row("host-watch", "unknown", None, "the state of the host watch cannot be read")
    word = view.get("state")
    if word == "off":
        return _row("host-watch", "off", None, "no host watch on this host")
    if word == "missing":
        return _row("host-watch", "failing", None, "the timer is there and the check never wrote")
    if word == "stale":
        return _row("host-watch", "silent", view.get("written"), "the check has not run since %s" % view.get("written"))
    return _row("host-watch", "ok", view.get("written"), "ran at %s" % view.get("written"))


def timer_rows(units: list[dict] | None, now: dt.datetime) -> list[dict]:
    """One row per timer job of RHYTHMS that this host runs (events.job_units). None: systemctl could not be
    asked."""
    if units is None:
        return [_row("timer awb-*", "unknown", None, "systemctl could not be asked")]
    rows = []
    for u in units:
        name = u.get("unit")
        rhythm = RHYTHMS.get(name)
        if rhythm is None:
            continue
        start = u.get("start")
        last = _z(start) if isinstance(start, dt.datetime) else None
        if u.get("result") not in ("success", "", None) and not u.get("active"):
            rows.append(_row("timer %s" % name, "failing", last, "the last run failed (%s)" % u["result"]))
        elif start is None:
            rows.append(_row("timer %s" % name, "unknown", None, "no run recorded since the last boot"))
        elif now - start > dt.timedelta(minutes=2 * rhythm + SLACK_MINUTES):
            rows.append(_row("timer %s" % name, "silent", last, "no run for %s, it runs every %s"
                             % (_age(start, now), _age(now - dt.timedelta(minutes=rhythm), now))))
        else:
            rows.append(_row("timer %s" % name, "ok", last, "ran %s ago" % _age(start, now)))
    return rows


def status_row(written: str | None, now: dt.datetime) -> dict:
    t = _t(written)
    if not t:
        return _row("owner-status", "unknown", None, "the status of the console cannot be read")
    if now - t > dt.timedelta(minutes=STATUS_STALE_MINUTES):
        return _row("owner-status", "silent", written, "not written for %s, it is written every minute" % _age(t, now))
    return _row("owner-status", "ok", written, "written %s ago" % _age(t, now))


def _topic_set() -> bool | None:
    topic = PLATFORM.get("topic")
    if topic is None:
        return None
    try:
        return bool(topic())
    except Exception:
        return None


def view(now: dt.datetime | None = None, *, state: dict | None = None, units=False, host=False,
         topic: bool | None = None, status_written: str | None | bool = False) -> dict:
    """{"rows": [...], "bad": n}: every channel with its state. The defaults read the host (the record, the timers,
    the host watch); the tests pass their own. `status_written` False leaves out the owner-status row (the console
    marks its own age)."""
    now = _now(now)
    if state is None:
        state = load()
    if units is False:
        from awb import events

        units = events.job_units() or None
    if host is False:
        try:
            from awb import hostwatch

            host = hostwatch.read()
        except Exception:
            host = None
    rows = mail_rows(state, now, _topic_set() if topic is None else topic)
    rows.append(host_row(host))
    if status_written is not False:
        rows.append(status_row(status_written if isinstance(status_written, str) else None, now))
    rows += timer_rows(units, now)
    rows = rows[:ROWS_MAX]
    return {"rows": rows, "bad": sum(1 for r in rows if r["state"] in ("silent", "failing"))}


def view_ok(v) -> bool:
    """The shape of the status field `channels` (awb/status_shape.py): fixed channel names, state words, a time and a
    reason of fixed words and numbers."""
    if not isinstance(v, dict) or set(v) != {"rows", "bad"} or type(v["bad"]) is not int:
        return False
    rows = v["rows"]
    if not isinstance(rows, list) or len(rows) > ROWS_MAX or not 0 <= v["bad"] <= len(rows):
        return False
    for r in rows:
        if (not isinstance(r, dict) or set(r) != {"channel", "state", "last", "why"}
                or not isinstance(r["channel"], str) or not (NAME_RE.match(r["channel"]) or r["channel"] == "timer awb-*")
                or r["state"] not in STATES or not (r["last"] is None or (isinstance(r["last"], str)
                                                                          and TIME_RE.match(r["last"])))
                or not isinstance(r["why"], str) or len(r["why"]) > 200
                or not re.fullmatch(r"[A-Za-z0-9 ,.:()_/*-]{0,200}", r["why"])):
            return False
    return True


def line(v: dict) -> str:
    """One line for the board and the owner's list: "" when every channel is ok, off or unknown."""
    bad = [r for r in v.get("rows", []) if r["state"] in ("silent", "failing")]
    if not bad:
        return ""
    return "channels: " + "; ".join("%s %s (%s)" % (r["channel"], r["state"], r["why"]) for r in bad[:5])


# --------------------------------------------------------------------------- the daily check and the weekly test


def weekly(request=None, send=None, now: dt.datetime | None = None, path: Path | None = None) -> list[str]:
    """The delivery check through the key service, then the test mail when it is due: no mail went out for
    TEST_DAYS and no test either. Words for the log, never raises. The owner's daily mail timer and `--test` run
    it."""
    request = request or PLATFORM.get("request")
    send = send or PLATFORM.get("send")
    words = []
    try:
        if request is None:
            raise OSError("no key service client")
        admin = PLATFORM.get("admin")
        answer = request(admin() if admin else None, {"op": "notify_check"}, timeout=90)
        if not answer.get("ok"):
            words.append("check refused (%s)" % ("deploy the notify_check operation"
                                                 if answer.get("error") == "unknown operation" else "refused"))
        else:
            words.append("check: %d confirmed, cts %s" % (answer.get("confirmed", 0), answer.get("cts", "unknown")))
    except OSError:
        words.append("check: the key service is not reachable")
    except Exception as err:
        # the client of the key service names the cause in its own error (not running, this user refused, no
        # answer); any other failure is said by its class alone
        known = PLATFORM.get("error")
        words.append("check: %s" % err if known is not None and isinstance(err, known)
                     else "check: failed (%s)" % type(err).__name__)
    state = load(path)
    now = _now(now)
    ok, test = _t(state.get("last_ok")), _t(state.get("last_test"))
    week = dt.timedelta(days=TEST_DAYS)
    if ok and now - ok < week:
        words.append("test: not due, a mail went out %s ago" % _age(ok, now))
    elif test and now - test < week:
        words.append("test: not due, the last test was %s ago" % _age(test, now))
    else:
        try:
            if send is None:
                raise OSError("no key service client")
            words.append("test: %s" % send(TEST_SUBJECT, TEST_BODY))
        except Exception:
            words.append("test: not sent")
    return words


def main(argv: list[str] | None = None) -> int:
    """`awb watch channels [--json|--test]`: 0 when every channel is ok, off or unknown, 1 when one is silent or
    failing, 2 on a usage error."""
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb watch", description="Is every channel that tells the owner something alive.")
    sub = ap.add_subparsers(dest="command", parser_class=SafeParser)
    c = sub.add_parser("channels", help="the mail of the key service, its delivery, the CTS alert, the host watch, "
                                        "the console status and the timer jobs, each against its rhythm")
    c.add_argument("--json", action="store_true", help="the view as JSON")
    c.add_argument("--test", action="store_true",
                   help="the delivery check now and the weekly test mail when it is due (the owner only)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    if args.command != "channels":
        ap.print_usage(sys.stderr)
        return 2
    from awb import config

    if config.is_work_user():
        print("awb watch: the channels are the owner's", file=sys.stderr)
        return 2
    if args.test:
        for w in weekly():
            print("awb watch channels: %s" % w)
    written = None
    try:
        written = json.loads(OWNER_STATUS.read_text(encoding="utf-8")).get("written")
    except Exception:
        pass
    v = view(status_written=written)
    if args.json:
        print(json.dumps(v, indent=1))
    else:
        width = max(len(r["channel"]) for r in v["rows"]) if v["rows"] else 0
        for r in v["rows"]:
            print("%-*s  %-8s %s" % (width, r["channel"], r["state"], r["why"]))
    return 1 if v["bad"] else 0


if __name__ == "__main__":
    sys.exit(main())
