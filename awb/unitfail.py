"""A failed awb unit mails the owner at once (UX review 2026-12-21, fix 2, his yes U2: mail only, no SMS).

Every awb-* unit names `OnFailure=awb_unit_failed@%n.service` through one drop-in of the prefix awb- that
seal/setup.sh writes (awb-.service.d/ and awb-.timer.d/). When a unit fails, systemd starts that template as the owner,
which runs `awb owner failed UNIT` (awb/tcp/owner.py: it passes the mail path and the check, the core never
imports the platform package):

- one mail through the key service's notify (`keys.send_mail`, the path of the 08:00 mail of `awb owner status
  --mail`): the unit, the time in German time (MEZ or MESZ), the result and the last journal lines of the failed run;
- every journal line is treated as the owner status treats a text it mails (`owner.push_check`): the mail goes to
  the owner, so it is inside and runs no name check (B-089, DMZ 4; customer data is checked once at entry, and the
  units print codes and words, never a value); our own output gets the secret check, so a line with a secret, a
  private key, a token or a home path is [withheld];
- a unit that fails again within six hours gets one more mail, then none until the window is over (a timer of a
  minute never fills his mailbox); a planned exit for a restart (75, the build runner after a deploy) is no failure;
- one row in the state file `failed.json` of the template's state folder (`/var/lib/awb-unit-failed`, the owner's):
  unit, result, time and the word of the mail. Unit names, words and times only.

`awb owner status` lists a failed unit first (`ownerwait.unit_items`), the console marks it red on the System tile
(the `host` view gets the units of the state file, `merge`) and the dev view of `awb owner status --dev` carries it
for development. A unit leaves the list when systemd says it ran again after the failure and that run succeeded.

The template's name starts with awb_, so the drop-in never reaches it and its own failure starts nothing. A task unit
of the build runner (awb-task-*) is skipped here: its board line and `awb build nudge` report it.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

TEMPLATE = "awb_unit_failed@.service"
ON_FAILURE = "OnFailure=awb_unit_failed@%n.service"
"""The line every awb unit of the seal carries in its [Unit] section (seal/verify.sh proves it)."""
STATE_DIR = Path("/var/lib/awb-unit-failed")   # StateDirectory= of the template, the owner's
STATE_ENV = "AWB_UNIT_FAILED"                   # another folder for the tests
STATE_FILE = "failed.json"
UNIT_RE = re.compile(r"awb-[a-z0-9@-]{1,60}\.(?:service|timer)")   # status_shape.HOST_UNIT_RE
WORD_RE = re.compile(r"[a-z][a-z-]{0,29}")
INVOCATION_RE = re.compile(r"[0-9a-f]{32}")
JOURNAL_LINES = 15
LINE_MAX = 300
KEEP = 50
PLANNED_EXIT = "75"
"""The exit of a unit that leaves for its own restart (awb/buildrun.py after a deploy): systemd counts it as failed
and starts the unit again, so it is no failure to mail."""
REPEAT_HOURS = 6
REPEAT_NOTE = ("It failed again. More failures of this unit stay without a mail for %d hours; awb owner status keeps "
               "showing it" % REPEAT_HOURS)
"""The second mail of a unit says this: a timer of one minute mailed six times in six minutes on 2026-12-22."""
_TIME = "%Y-%m-%dT%H:%M:%SZ"


def state_path() -> Path:
    return Path(os.environ.get(STATE_ENV) or STATE_DIR) / STATE_FILE


def _now(now: dt.datetime | None) -> dt.datetime:
    return (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc).replace(microsecond=0)


def _valid_row(unit, row) -> bool:
    return (isinstance(unit, str) and UNIT_RE.fullmatch(unit) is not None and isinstance(row, dict)
            and isinstance(row.get("result"), str) and WORD_RE.fullmatch(row["result"]) is not None
            and isinstance(row.get("since"), str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",
                                                                   row["since"]) is not None
            and isinstance(row.get("mail"), str) and WORD_RE.fullmatch(row["mail"]) is not None
            and (row.get("again") is None or _time(row["again"]) is not None))


def _time(text) -> dt.datetime | None:
    try:
        return dt.datetime.strptime(text, _TIME).replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def load(path: Path | None = None) -> dict[str, dict]:
    """{unit: {result, since, mail}}; empty when there is no state or it cannot be read. A bad row is dropped."""
    try:
        fd = os.open(path or state_path(), os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return {}
    try:
        data = os.read(fd, 256 * 1024)
    except OSError:
        return {}
    finally:
        os.close(fd)
    try:
        units = json.loads(data.decode("utf-8")).get("units")
    except (ValueError, UnicodeDecodeError, AttributeError):
        return {}
    if not isinstance(units, dict):
        return {}
    return {u: {k: r[k] for k in ("result", "since", "mail", "again") if k in r} for u, r in units.items()
            if _valid_row(u, r)}


def save(units: dict[str, dict], path: Path | None = None) -> None:
    path = Path(path or state_path())
    keep = dict(sorted(units.items(), key=lambda kv: kv[1]["since"])[-KEEP:])
    fd, tmp = tempfile.mkstemp(prefix=".failed.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"version": 1, "units": keep}, indent=1, sort_keys=True) + "\n")
        os.chmod(tmp, 0o640)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def last_results(units: list[str], run=subprocess.run) -> dict[str, str] | None:
    """{unit: Result} from systemctl as any user may ask it; None when systemctl gives no answer."""
    if not units:
        return {}
    try:
        res = run(["systemctl", "show", "--no-pager", "-p", "Id,Result", *units], capture_output=True, text=True,
                  timeout=20)
    except Exception:
        return None
    if getattr(res, "returncode", 1) != 0:
        return None
    out, unit = {}, None
    for line in (res.stdout or "").splitlines():
        if line.startswith("Id="):
            unit = line[3:].strip()
        elif line.startswith("Result=") and unit:
            out[unit] = line[7:].strip()
    return out


def last_runs(units: list[str], run=subprocess.run) -> dict[str, dict] | None:
    """{unit: {"load": LoadState or None, "start": the start of the last run as epoch seconds or None}} from
    systemctl; None when systemctl gives no answer. A timer has no run of its own: its start is the start of the
    service of the same name."""
    if not units:
        return {}
    ask = list(units) + [u[:-len(".timer")] + ".service" for u in units if u.endswith(".timer")]
    try:
        res = run(["systemctl", "show", "--no-pager", "--timestamp=unix", "-p",
                   "Id,Result,LoadState,ExecMainStartTimestamp", *ask], capture_output=True, text=True, timeout=20)
    except Exception:
        return None
    if getattr(res, "returncode", 1) != 0:
        return None
    seen: dict[str, dict] = {}
    unit = None
    for line in (res.stdout or "").splitlines():
        if line.startswith("Id="):
            unit = line[3:].strip()
            seen.setdefault(unit, {"load": None, "start": None})
        elif line.startswith("LoadState=") and unit:
            seen[unit]["load"] = line[len("LoadState="):].strip()
        elif line.startswith("ExecMainStartTimestamp=") and unit:
            m = re.fullmatch(r"@(\d{1,12})", line[len("ExecMainStartTimestamp="):].strip())
            seen[unit]["start"] = int(m.group(1)) if m else None
    out = {}
    for u in units:
        row = dict(seen.get(u) or {"load": None, "start": None})
        if u.endswith(".timer"):
            row["start"] = (seen.get(u[:-len(".timer")] + ".service") or {}).get("start")
        out[u] = row
    return out


def _ran_since(row: dict, run_row: dict | None) -> bool:
    """True when systemd knows the unit and its last run started after the failure of ROW."""
    if not run_row or run_row.get("load") != "loaded" or run_row.get("start") is None:
        return False
    try:
        since = dt.datetime.strptime(row["since"], _TIME).replace(tzinfo=dt.timezone.utc).timestamp()
    except ValueError:
        return False
    return run_row["start"] > since


def current(path: Path | None = None, run=subprocess.run) -> list[dict]:
    """The failed units of the state file that have not run with success since, oldest first: [{unit, result,
    since}]. A row leaves only when systemd says the unit is loaded, its result is success and its last run (for a
    timer: the run of its service) started after the row's time. Without an answer of systemctl every row stays.
    An answer that carries no LoadState line for a unit is judged by its result alone."""
    rows = load(path)
    results = last_results(sorted(rows), run)
    good = sorted(u for u in rows if results is not None and results.get(u) == "success")
    runs = last_runs(good, run) if good else {}
    out = []
    for unit, row in sorted(rows.items(), key=lambda kv: (kv[1]["since"], kv[0])):
        if unit in good and runs is not None:
            seen = runs.get(unit)
            if seen is not None and seen.get("load") is None and seen.get("start") is None:
                continue                    # an answer of Id and Result only
            if _ran_since(row, seen):
                continue
        out.append({"unit": unit, "result": row["result"], "since": row["since"]})
    return out


def merge(view: dict, rows: list[dict]) -> dict:
    """The host view (hostwatch.read) with the failed units of ROWS that it does not list yet, failed first; its
    state is bad once a unit is in it."""
    if not rows:
        return view
    seen = {u.get("unit") for u in view.get("units", [])}
    units = [r for r in rows if r["unit"] not in seen] + list(view.get("units", []))
    return dict(view, units=units[:50], state="bad" if view.get("state") != "stale" else "stale")


# --------------------------------------------------------------------------- the handler of the template


def journal(unit: str, invocation: str = "", run=subprocess.run, lines: int = JOURNAL_LINES) -> list[str] | None:
    """The last LINES lines of the failed run (by its invocation id when systemd gave one, else of the unit); None
    when the journal cannot be read."""
    match = ("_SYSTEMD_INVOCATION_ID=%s" % invocation if INVOCATION_RE.fullmatch(invocation or "")
             else "--unit=%s" % unit)
    try:
        res = run(["journalctl", "--no-pager", "--quiet", "-o", "cat", "-n", str(lines), match],
                  capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    if getattr(res, "returncode", 1) != 0:
        return None
    return [ln for ln in (res.stdout or "").splitlines() if ln.strip()][-lines:]


def screened(lines: list[str], check=None) -> tuple[list[str], str]:
    """LINES as the owner status treats a text it mails (awb/tcp/owner.py push_check, B-089 and DMZ 4: a mail to the
    owner is inside and runs no name check; check once at entry), plus the secret check of our own output: each line
    printable and bounded, a line with a secret, a private key, a token or a home path replaced by [withheld], and no
    line at all when the check says found. Returns (the lines that may go out, a note)."""
    from awb import check as _check, gate

    check = check or (lambda text: "passed")      # the platform passes owner.push_check (`awb owner failed`)
    out, dropped = [], 0
    for ln in lines:
        text = "".join(c if c.isprintable() else " " for c in ln)[:LINE_MAX]
        if any(gate.DETECTORS[cls](text) for cls in _check.SECRET_CLASSES):
            out.append("[withheld]")
            dropped += 1
            continue
        out.append(text)
    try:
        word = check("\n".join(out))
    except Exception:
        word = "found"
    if word != "passed":
        return [], "%d journal line(s) left out by the check of the owner status" % len(lines)
    return out, ("%d journal line(s) withheld: a secret, a key, a token or a home path" % dropped) if dropped else ""


def message(unit: str, result: str, when: dt.datetime, lines: list[str] | None, note: str = "") -> tuple[str, str]:
    from awb import when as _when

    subject = "Workbench: FAILED %s" % unit
    body = ["%s failed at %s (%s)." % (unit, _when.full(when), result), ""]
    if lines is None:
        body.append("The journal of the run could not be read.")
    elif lines:
        body.append("The last journal lines of the run:")
        body += ["    %s" % ln for ln in lines]
    if note:
        body.append(note + ".")
    body += ["", "awb owner status lists it first until the unit runs again with success.",
             "The journal in full: journalctl -u %s -n 50 (as ubuntu, in your terminal)." % unit]
    return subject, "\n".join(body) + "\n"


def handle(unit: str, *, env: dict | None = None, send=None, run=subprocess.run, check=None,
           now: dt.datetime | None = None, path: Path | None = None) -> str:
    """What the template runs: the mail and the row of the state file. Returns the word of the mail."""
    env = os.environ if env is None else env
    if not UNIT_RE.fullmatch(unit or ""):
        raise ValueError("not an awb unit")
    if unit.startswith("awb-task-"):
        return "skipped"            # a task unit of the build runner: its board line and awb build nudge have it
    if env.get("MONITOR_EXIT_STATUS") == PLANNED_EXIT:
        return "skipped"
    now = _now(now)
    window = dt.timedelta(hours=REPEAT_HOURS)
    before = load(path).get(unit)
    again = _time(before.get("again")) if before else None
    result = env.get("MONITOR_SERVICE_RESULT", "") or "failed"
    result = result if WORD_RE.fullmatch(result) else "failed"
    if again is not None and now - again < window:
        # two mails went out in this window: the row takes the new time, no third mail
        with contextlib.suppress(OSError):
            rows = load(path)
            rows[unit] = {**before, "result": result, "since": now.strftime(_TIME)}
            save(rows, path)
        return "quiet"
    last = _time(before["since"]) if before and before["mail"] == "sent" else None
    second = last is not None and now - last < window
    raw = journal(unit, env.get("MONITOR_INVOCATION_ID", ""), run)
    lines, note = (None, "") if raw is None else screened(raw, check)
    if second:
        note = "%s. %s" % (note, REPEAT_NOTE) if note else REPEAT_NOTE
    subject, body = message(unit, result, now, lines, note)
    from awb.ownerwait import MAIL_MAX

    body = body[:MAIL_MAX]
    if send is None:
        raise ValueError("no mail path")          # `awb owner failed` passes the key service's notify
    try:
        word = send(subject, body)
    except Exception:
        word = "not sent"
    mail = "sent" if word == "sent" or word is True else "not-sent"
    try:
        rows = load(path)
        rows[unit] = {"result": result, "since": now.strftime(_TIME), "mail": mail}
        if second and mail == "sent":
            rows[unit]["again"] = now.strftime(_TIME)
        save(rows, path)
    except OSError:
        pass
    return mail
