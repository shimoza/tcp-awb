"""`awb budget`: the model budget of the Workbench (presentations/model-budget/DESIGN.md, the owner's yes to D1-D5
of 2026-12-05 with the change to D3: the weekly billing reading comes from the home harness).

    awb budget show [--json]            the pots, the modes, the decision, proposals and warnings
    awb budget decide [--apply]         compute the decision; --apply writes it, with the runner part for the build
                                        runner (`runs/budget-decision.json`), as far as the owner rules allow
    awb budget model CLASS              the model id and the pot of a task class (mechanical, build, review,
                                        judgment, ask)
                                        show, decide and model print a reminder line when a class changed its
                                        model and that model has no `awb kb bench run` of the last 7 days
    awb budget observe sub --weekly PCT [--model fable=PCT] --reset ISO [--extra on|off]
                                        the subscription reading of the app's usage card (a session in the app)
    awb budget statusline               the client's statusline: reads its JSON on stdin, keeps the weekly window
                                        (one small write, only when it changed), prints one short line
    awb budget statusline --install     sets that statusline in the calling user's ~/.claude/settings.json
    awb budget credit set --grant "NAME=USD@EXPIRES" ... [--purchased USD] [--org-limit USD --org-spent USD
                          --org-reset DAY] [--browser] [--owner-word TEXT]
                                        the Console reading: Billing (grants, purchased) and Spend limits (the
                                        organisation monthly limit, its use, its reset); --browser for the daily
                                        reading in the owner's Chrome (BROWSER-READING.md)
    awb budget observe account [--usage-credits EUR --usage-credits-cap EUR --usage-credits-spent EUR
                          --usage-credits-on on|off --auto-reload on|off] [--fable-resets N --fable-resets-expire ISO]
                          [--cloud-credit EUR] [--currency EUR] [--source browser|screenshot|app] [--owner-word TEXT]
                                        the claude.ai account numbers no other reading carries: usage credits,
                                        free Fable resets, the cloud session credit (account.json)
    awb budget reading-failed console|account|usage --reason TEXT
                                        a reading that could not be taken (no browser, a login page, a number not
                                        found, a timeout): a warning until a reading of that page replaces it; a
                                        reading from another source names that fallback
    awb budget sync                     the shared budget file in the exchange bucket: read home.json and
                                        billing.json, compare shares.json with the owner's shares of this host
                                        (never taken from the bucket), write awb.json; an object dated more than
                                        10 minutes ahead or larger than 256 KiB (HEAD first) is refused
    awb budget share propose AWB HOME --why TEXT      a request for other shares, sent with the next sync
    awb budget share accept AWB HOME --owner-word TEXT the owner's confirmed shares: shares.json in the bucket
                                        (under sudo every command but rules set runs as SUDO_USER)
    awb budget keys                     the keys in use, their expiry and the balance estimate
    awb budget rules [show]             the owner rules with their defaults
    sudo awb budget rules set NAME VALUE  one owner rule, a dated backup of the file first

The pure policy is awb/budget_core.py (the home harness copies that file). This module keeps the readings on the
owner's side, `AWB_BUDGET_DIR` or `$XDG_STATE_HOME/awb-budget/` (`~/.local/state/awb-budget/`; 700, files 600), and reads the owner rules from
`AWB_BUDGET_RULES` or `/etc/awb/budget-rules.conf` (root, group awb, 640). It reads no key, no login and no vault:
the bucket pair comes from the password store at call time (awb/obs.py), the key spend from the runner's ledger.
Numbers, grant names and fixed words only.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from awb import budget_core as core

RULES_FILE = "/etc/awb/budget-rules.conf"
OWNER_SHARES = "shares-owner.json"
"""The shares `awb budget share accept` wrote on this host: the only shares the Workbench trusts. The copy in the
bucket is compared with it and never taken (attacker review 2026-12-05, P1-2: the bucket pair is shared with the home
side, which could write "by": "owner" with any numbers or a confirmed_at in 2099)."""
FILES = ("sub.json", "billing.json", OWNER_SHARES, "home.json", "decision.json", "request.json", "account.json",
         "failures.json")
SHARED = ("shares.json", "home.json", "billing.json", "awb.json")
"""The four objects under the prefix of the exchange bucket; the Workbench writes awb.json and, on the owner's
command, shares.json, never home.json or billing.json."""
READ_MAX = 256 << 10
LEDGER_DAYS = 60


class BudgetFailed(Exception):
    pass


# --------------------------------------------------------------------------- places

def _env(name: str) -> str | None:
    """A path variable, never for root (attacker review 2026-12-05, P3-4: with an env_keep sudo rule `rules set` would
    write, chown and back up any path as root)."""
    return None if os.geteuid() == 0 else os.environ.get(name)


def state_dir() -> Path:
    env = _env("AWB_BUDGET_DIR")
    if env:
        return Path(env)
    return Path(_env("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "awb-budget"


def rules_path() -> Path:
    return Path(_env("AWB_BUDGET_RULES") or RULES_FILE)


def _mkdir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def _read_json(path: Path):
    try:
        with open(path, "rb") as f:
            data = f.read(READ_MAX + 1)
    except OSError:
        return None
    if len(data) > READ_MAX:
        return None
    try:
        return json.loads(data)
    except ValueError:
        return None


def _write_json(path: Path, obj, mode: int = 0o600) -> None:
    from awb import safefile

    _mkdir(path.parent)
    safefile.write_atomic(path, (json.dumps(obj, indent=1, sort_keys=True) + "\n").encode("ascii"), mode=mode)


def load_rules() -> dict:
    """The owner rules; the defaults when there is no file. A file that is there and cannot be read or parsed
    raises: a broken rules file never reads as more spending."""
    path = rules_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return dict(core.RULE_DEFAULTS)
    except OSError as err:
        raise BudgetFailed("the rules file cannot be read (%s)" % type(err).__name__) from None
    try:
        return core.parse_rules(text)
    except core.BudgetError as err:
        raise BudgetFailed("the rules file is refused: %s" % err) from None


def build_mode() -> str:
    from awb import config

    try:
        return config.host_conf().get("build_model", "login")
    except Exception:
        return "login"


def runs_dir() -> Path:
    from awb import buildbudget

    return buildbudget.runs_dir()


# --------------------------------------------------------------------------- the Workbench key spend

def key_spend(runs: Path, now: float) -> dict:
    """From the runner's ledger (key runs only: the login is a subscription, not money): day rows of the last
    LEDGER_DAYS days, the USD of the last 7 days and the USD of key runs that ran Fable (modelUsage of the run)."""
    from awb import buildbudget

    days: dict[str, float] = {}
    week = fable = 0.0
    for f in buildbudget._ledger_rows(runs):
        try:
            epoch, usd = int(f[1]), max(0.0, float(f[5]))
        except ValueError:
            continue
        if now - epoch > LEDGER_DAYS * core.DAY:
            continue
        day = dt.datetime.fromtimestamp(epoch, dt.timezone.utc).date().isoformat()
        days[day] = days.get(day, 0.0) + usd
        if now - epoch <= 7 * core.DAY:
            week += usd
        if _ran_fable(runs, f[2], f[3]):
            fable += usd
    return {"spent": [{"day": d, "usd": round(v, 4)} for d, v in sorted(days.items())],
            "week_usd": round(week, 4), "fable_usd": round(fable, 4)}


def _ran_fable(runs: Path, tid: str, n: str) -> bool:
    if not re.fullmatch(r"[BC]-[0-9]{3,4}", tid) or not re.fullmatch(r"[0-9]{1,4}", n):
        return False
    obj = _read_json(runs / tid / n / "result.json")
    usage = obj.get("modelUsage") if isinstance(obj, dict) else None
    return isinstance(usage, dict) and any("fable" in str(k) for k in usage)


# --------------------------------------------------------------------------- the state

def _checked(name: str, check):
    obj = _read_json(state_dir() / name)
    if obj is None:
        return None
    try:
        return check(obj)
    except core.BudgetError:
        return None


def state(now: float, runs: Path | None = None) -> dict:
    """Everything the policy reads: the readings of the state folder and the key spend of the runner."""
    spend = key_spend(runs or runs_dir(), now)
    home = _checked("home.json", lambda o: core.side_object(o, "home", now))
    return {"sub": _checked("sub.json", lambda o: core.sub_reading(o, now)),
            "billing": _checked("billing.json", lambda o: core.billing_reading(o, now)),
            "shares": _checked(OWNER_SHARES, lambda o: core.shares_object(o, now)), "home": home,
            "awb": {"spent": spend["spent"], "week_usd": spend["week_usd"]},
            "fable_credit_usd": spend["fable_usd"], "home_fable_usd": (home or {}).get("fable_credit_usd", 0.0)}


def decide(apply: bool = False, now: float | None = None, runs: Path | None = None) -> dict:
    """The decision of now; with `apply` written into the state folder and, for build_model = auto, the runner part
    into the runs folder."""
    now = time.time() if now is None else now
    runs = runs or runs_dir()
    rules = load_rules()
    mode = build_mode()
    st = state(now, runs)
    d = core.evaluate(st, rules, mode, now)
    d["home_stale"] = bool(st["home"]) and now - core.parse_time(st["home"]["at"]) > core.SIDE_STALE_DAYS * core.DAY
    if st["home"] is None:
        d["warnings"].append("the home harness has not reported its spend")
    elif d["home_stale"]:
        d["warnings"].append("the home harness has not reported for %d days" % core.SIDE_STALE_DAYS)
    d["warnings"].extend(_watch_warnings(st, d, load_rules(), now))
    if st["home"] and st["home"].get("request"):
        r = st["home"]["request"]
        d["proposals"].append("the home harness asks for shares awb %.2f, home %.2f: awb budget share accept"
                              % (r["awb"], r["home"]))
    before = _read_json(state_dir() / "decision.json")
    due = _bench_due(before, d, now)
    if due:
        d["bench_due"] = due
    if apply:
        _write_json(state_dir() / "decision.json", d)
        if mode == "auto":
            a = d["applied"]
            _write_json(runs / "budget-decision.json",
                        {"version": 1, "at": d["at"], "until": d["until"],
                         "runner_pot": a["runner_pot"] if a["runner_pot"] in ("key", "login", "login-only")
                         else "login", "key_cap_usd": a["key_cap_usd"],
                         "keep_models_on_key": a["keep_models_on_key"], "fable_on_key": a["fable_on_key"]})
        _announce(before, d, now)
    return d


def _bench_due(before, d: dict, now: float) -> dict:
    """{class: model id} of the classes that changed their model with no bench run of that model in the last 7 days
    (awb/benchruns.py, `awb kb bench run`). A reminder only: it changes nothing of the decision and never raises."""
    try:
        from awb import benchruns

        return benchruns.bench_due(before, d, now)
    except Exception:
        return {}


def bench_reminders(d: dict) -> list[str]:
    """The reminder lines of a decision, empty when no class waits for a bench run."""
    try:
        from awb import benchruns

        return benchruns.reminder_lines(d.get("bench_due"))
    except Exception:
        return []


def _announce(before, d: dict, now: float) -> None:
    """One event of kind budget when the runner goes on or off the key by the policy; never raises."""
    from awb import events

    try:
        was = (before or {}).get("applied", {}).get("runner_pot")
        pot = d["applied"]["runner_pot"]
        if was == pot:
            return
        at = dt.datetime.fromtimestamp(now, dt.timezone.utc)
        if pot == "key":
            events.start("budget", "policy-key", now=at)
        elif was == "key":
            events.end("budget", "policy-key", "ok", now=at)
    except Exception:
        pass


INPUTS = ("sub.json", "billing.json", OWNER_SHARES, "home.json", "request.json", "account.json", "failures.json")
"""The readings a decision is made of: one written after the decision makes it old."""


def current(now: float | None = None) -> dict:
    """The decision written last while it is fresh and no reading or rule is newer than it, else a new one (not
    written). A sync, credit set, observe or share accept after the last tick counts at once: `awb budget show` after
    a sync said "no billing reading" for up to two hours on 2026-12-05 because the decision of the tick before it was
    still within its `until`."""
    now = time.time() if now is None else now
    d = _read_json(state_dir() / "decision.json")
    if core.fresh(d, now) and not _newer_inputs(d):
        return d
    return decide(False, now)


def _newer_inputs(d: dict) -> bool:
    try:
        made = core.parse_time(d["at"])
    except (core.BudgetError, KeyError, TypeError):
        return True
    for path in [state_dir() / n for n in INPUTS] + [rules_path()]:
        try:
            if path.stat().st_mtime > made:
                return True
        except OSError:
            continue
    return False


# --------------------------------------------------------------------------- readings

def observe_sub(weekly: float, reset: str, models: dict[str, float], extra: bool | None, source: str,
                now: float | None = None, where: Path | None = None) -> dict:
    """The subscription reading into sub.json of `where` (the state folder when None)."""
    now = time.time() if now is None else now
    reading = core.sub_reading({"version": 1, "weekly": weekly, "models": models, "reset": reset,
                                "read_at": core.iso(now), "source": source, "extra": extra})
    _write_json((where or state_dir()) / "sub.json", reading)
    return reading


def _sub_at(where: Path, now: float) -> dict | None:
    obj = _read_json(where / "sub.json")
    try:
        return core.sub_reading(obj, now) if obj is not None else None
    except core.BudgetError:
        return None


def limit_reading(where: Path, reset: int, now: float) -> dict:
    """The build runner saw the weekly limit text with its reset on the login: weekly 100 % until that reset. The
    per-model windows of the last reading stay while its reset is the same. A second source beside the statusline,
    for the hours no interactive session runs (the app and the runner run the client headless, which never calls a
    statusline)."""
    old = _sub_at(where, now)
    when = core.iso(reset)
    models = old["models"] if old and old["reset"] == when else {}
    return observe_sub(100.0, when, models, old["extra"] if old else None, "runner limit", now, where)


def closed_until(where: Path, now: float) -> int | None:
    """The reset of a weekly window the reading of `where` shows closed (at or above core.CLOSED_AT); None when it is
    open, unknown, already reset or resets later than a weekly window can (core.WEEK_MAX). The weekly percent only
    grows until its reset, so an old reading still holds."""
    r = _sub_at(where, now)
    if r is None or r["weekly"] < core.CLOSED_AT:
        return None
    try:
        reset = core.parse_time(r["reset"])
    except core.BudgetError:
        return None
    return reset if now < reset <= now + core.WEEK_MAX else None


STATUSLINE_KEEP = 600
"""The client calls the statusline after every answer: sub.json is written only when the percent or the reset
changed or the reading on file is older than this many seconds, so most calls write nothing."""
STATUSLINE_COMMAND = "/usr/local/bin/awb budget statusline"


def statusline(raw: str, now: float | None = None) -> str:
    """The client's statusline JSON: `rate_limits.seven_day.used_percentage` and `.resets_at` become the weekly
    reading; the per-model windows of the last reading stay while its reset is the same. One short line back; a
    failure is silent and never stops the line."""
    now = time.time() if now is None else now
    try:
        obj = json.loads(raw or "{}")
        week = (obj.get("rate_limits") or {}).get("seven_day") or {}
        pct, resets = week.get("used_percentage"), week.get("resets_at")
        if isinstance(pct, (int, float)) and isinstance(resets, (int, float)) and not isinstance(pct, bool):
            old = _checked("sub.json", lambda o: core.sub_reading(o, now))
            reset = core.iso(resets)
            if not (old and old["reset"] == reset and abs(old["weekly"] - float(pct)) < 0.5
                    and now - core.parse_time(old["read_at"]) < STATUSLINE_KEEP):
                models = old["models"] if old and old["reset"] == reset else {}
                observe_sub(float(pct), reset, models, old["extra"] if old else None, "statusline", now)
    except (ValueError, TypeError, AttributeError, core.BudgetError, OSError):
        pass
    try:
        d = current(now)
        s, c = d["subscription"], d["credit"]
        week = "week %d%%" % round(100 - s["left"]) if s.get("left") is not None else "week ?"
        fable = " · fable closed" if "fable" in s.get("closed", []) else ""
        return "%s%s · credit %s" % (week, fable, c["mode"])
    except Exception:
        return "budget ?"


def statusline_install(settings: Path | None = None, command: str = STATUSLINE_COMMAND) -> str:
    """The statusline of the calling user's client settings (`~/.claude/settings.json`) runs `awb budget statusline`:
    every other key stays, a statusline that runs another command is refused (never overwritten), the file keeps its
    mode. Only an interactive client calls a statusline; the app and the runner run the client headless."""
    path = settings or Path.home() / ".claude" / "settings.json"
    try:
        text = path.read_text(encoding="utf-8")
        mode = path.stat().st_mode & 0o777
    except FileNotFoundError:
        text, mode = "{}", 0o600
    except OSError as err:
        raise BudgetFailed("the client settings cannot be read (%s)" % type(err).__name__) from None
    try:
        obj = json.loads(text or "{}")
    except ValueError:
        raise BudgetFailed("the client settings are not JSON; nothing written") from None
    if not isinstance(obj, dict):
        raise BudgetFailed("the client settings are not a JSON object; nothing written")
    have = obj.get("statusLine")
    if isinstance(have, dict) and have.get("command") == command:
        return "already set: %s" % path
    if have is not None:
        raise BudgetFailed("the client settings have another statusLine; nothing written")
    obj["statusLine"] = {"type": "command", "command": command, "padding": 0}
    from awb import safefile

    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    safefile.write_atomic(path, json.dumps(obj, indent=2, ensure_ascii=False) + "\n", mode=mode, chmod=True)
    return "written: %s" % path


def credit_set(grants: list[str], purchased: float, word: str | None, now: float | None = None,
               org: dict | None = None, browser: bool = False) -> dict:
    """`NAME=USD@EXPIRES` per grant (EXPIRES an ISO time with its offset or a day); the Console reading. `org` is
    {"limit_usd", "spent_usd", "resets": DAY} of the Spend limits page; `browser` marks the daily reading in the
    owner's Chrome (presentations/model-budget/BROWSER-READING.md)."""
    now = time.time() if now is None else now
    rows = []
    for g in grants:
        m = re.fullmatch(r"(.{1,60})=([0-9]+(?:\.[0-9]{1,2})?)@(\S{10,40})", g.strip())
        if not m:
            raise BudgetFailed("a grant is NAME=USD@EXPIRES, for example 'API credit (Max)=96.58@2026-12-20T01:00+01:00'")
        rows.append({"name": m.group(1).strip(), "remaining_usd": float(m.group(2)), "expires": m.group(3)})
    source = BROWSER_SOURCE if browser else "owner's word" if word else "owner command"
    obj = {"version": 1, "side": "awb", "kind": "billing-reading", "read_at": core.iso(now), "source": source,
           "purchased_usd": purchased, "grants": rows}
    if org is not None:
        obj["org"] = org
    reading = core.billing_reading(obj)
    _write_json(state_dir() / "billing.json", reading)
    return reading


BROWSER_SOURCE = "browser reading"
READING_HOURS = 24
"""The daily browser reading (BROWSER-READING.md) is due when the newest Console or account reading is older than
this; the numbers of the last reading stay and are shown with their date."""
READING_HOUR_BERLIN = 9
"""The reading is asked for from 09:00 Europe/Berlin on (the owner's day)."""
SOURCES = ("browser", "screenshot", "app")
CURRENCIES = ("EUR", "USD")


def account_reading(obj, now: float | None = None) -> dict:
    """account.json: the claude.ai account numbers of the Settings, Usage page that no other reading carries. Every
    part is optional; a part is a dict of numbers and on/off words only."""
    if not isinstance(obj, dict) or obj.get("version") != 1:
        raise core.BudgetError("the account reading has the wrong shape")
    cur = obj.get("currency", "EUR")
    if cur not in CURRENCIES:
        raise core.BudgetError("the account reading has the wrong currency")
    out = {"version": 1, "read_at": core.iso(core.past_time(obj.get("read_at"), now)),
           "source": core._text(obj.get("source", ""), 40), "currency": cur,
           "usage_credits": None, "fable_resets": None, "cloud_credit": None}
    uc = obj.get("usage_credits")
    if uc is not None:
        if not isinstance(uc, dict) or any(uc.get(k) not in (True, False, None) for k in ("on", "auto_reload")):
            raise core.BudgetError("the usage credits of the account reading have the wrong shape")
        out["usage_credits"] = {
            "balance": core._num(uc.get("balance"), 0, 100000),
            "cap": None if uc.get("cap") is None else core._num(uc["cap"], 0, 100000),
            "spent": None if uc.get("spent") is None else core._num(uc["spent"], 0, 100000),
            "on": uc.get("on"), "auto_reload": uc.get("auto_reload")}
    fr = obj.get("fable_resets")
    if fr is not None:
        if not isinstance(fr, dict) or not isinstance(fr.get("count"), int) or isinstance(fr["count"], bool) \
                or not 0 <= fr["count"] <= 50:
            raise core.BudgetError("the Fable resets of the account reading have the wrong shape")
        out["fable_resets"] = {"count": fr["count"],
                               "expires": None if fr.get("expires") is None else core.iso(core.parse_time(fr["expires"]))}
    cc = obj.get("cloud_credit")
    if cc is not None:
        if not isinstance(cc, dict):
            raise core.BudgetError("the cloud credit of the account reading has the wrong shape")
        out["cloud_credit"] = {"balance": core._num(cc.get("balance"), 0, 100000),
                               "expires": None if cc.get("expires") is None else core.iso(core.parse_time(cc["expires"]))}
    return out


def account_set(usage_credits: dict | None = None, fable_resets: dict | None = None, cloud_credit: dict | None = None,
                currency: str = "EUR", source: str = "browser", now: float | None = None) -> dict:
    """`awb budget observe account`: the parts given replace those of the last reading, the others stay with it."""
    now = time.time() if now is None else now
    if source not in SOURCES:
        raise BudgetFailed("--source is one of %s" % ", ".join(SOURCES))
    old = _checked("account.json", lambda o: account_reading(o, now)) or {}
    obj = {"version": 1, "read_at": core.iso(now), "source": source, "currency": currency,
           "usage_credits": usage_credits if usage_credits is not None else old.get("usage_credits"),
           "fable_resets": fable_resets if fable_resets is not None else old.get("fable_resets"),
           "cloud_credit": cloud_credit if cloud_credit is not None else old.get("cloud_credit")}
    if all(obj[k] is None for k in ("usage_credits", "fable_resets", "cloud_credit")):
        raise BudgetFailed("observe account needs at least one of the usage credits, the Fable resets or the cloud credit")
    reading = account_reading(obj, now)
    _write_json(state_dir() / "account.json", reading)
    return reading


PAGES = {"console": "billing.json", "account": "account.json", "usage": "sub.json"}
"""The readings a daily reading takes and the file each lands in: console (Billing and Spend limits), account
(claude.ai Settings, Usage), usage (the app's usage card)."""
BROWSER_SOURCES = {"console": (BROWSER_SOURCE,), "account": ("browser",), "usage": ("app usage", "statusline")}
"""The source of a reading that counts as the way the daily reading meant to take it; any other is a fallback."""
FAIL_REASON_RE = re.compile(r"^[A-Za-z0-9 ,.;:()%/_'+-]{1,200}$")


def reading_failed(page: str, reason: str, now: float | None = None) -> dict:
    """`awb budget reading-failed PAGE --reason TEXT`: a reading that could not be taken (the browser not connected,
    a login page, a number not found, a timeout, a page the tool refuses). It stays a warning in show, the console
    tile and the steering status until a reading of that page taken after it replaces it; a reading from a fallback
    source keeps a line that names that source (the owner's word of 2026-12-08: every failure reaches him)."""
    now = time.time() if now is None else now
    if page not in PAGES:
        raise BudgetFailed("the page is one of %s" % ", ".join(PAGES))
    reason = " ".join((reason or "").split())
    if not FAIL_REASON_RE.match(reason):
        raise BudgetFailed("--reason is one plain line of at most 200 characters")
    failures = _failures()
    failures[page] = {"at": core.iso(now), "reason": reason}
    _write_json(state_dir() / "failures.json", failures)
    return failures[page]


def _failures() -> dict:
    obj = _read_json(state_dir() / "failures.json")
    out = {}
    if isinstance(obj, dict):
        for page, f in obj.items():
            if page in PAGES and isinstance(f, dict) and isinstance(f.get("reason"), str) \
                    and FAIL_REASON_RE.match(f["reason"]):
                try:
                    out[page] = {"at": core.iso(core.parse_time(f.get("at"))), "reason": f["reason"]}
                except core.BudgetError:
                    continue
    return out


def failure_rows(now: float) -> list[dict]:
    """Per failed page: {page, at, reason, state, source, read_at}. state: open (no reading after it), fallback (a
    reading after it from another source), cleared (a reading after it the way the daily reading takes it; such a
    failure is dropped from the file)."""
    readers = {"console": lambda o: core.billing_reading(o, now), "account": lambda o: account_reading(o, now),
               "usage": lambda o: core.sub_reading(o, now)}
    rows, keep = [], {}
    for page, f in sorted(_failures().items()):
        r = _checked(PAGES[page], readers[page])
        after = r is not None and core.parse_time(r["read_at"]) > core.parse_time(f["at"])
        if after and r["source"] in BROWSER_SOURCES[page]:
            continue
        keep[page] = f
        rows.append({"page": page, "at": f["at"], "reason": f["reason"], "state": "fallback" if after else "open",
                     "source": r["source"] if r else None, "read_at": r["read_at"] if r else None})
    if keep != _failures():
        try:
            _write_json(state_dir() / "failures.json", keep)
        except OSError:
            pass
    return rows


def failure_lines(now: float) -> list[str]:
    out = []
    for f in failure_rows(now):
        if f["state"] == "open":
            out.append("the %s reading failed at %s: %s; the last good reading is %s" % (
                f["page"], f["at"], f["reason"], f["read_at"] or "none"))
        else:
            out.append("the %s reading failed at %s (%s); the numbers come from the fallback %s of %s" % (
                f["page"], f["at"], f["reason"], f["source"] or "?", f["read_at"]))
    return out


def reading_age(now: float) -> dict:
    """The age of the readings the daily browser reading renews: {"console": ISO|None, "account": ISO|None,
    "hours": float|None (of the older one), "due": bool}."""
    billing = _checked("billing.json", lambda o: core.billing_reading(o, now))
    account = _checked("account.json", lambda o: account_reading(o, now))
    ats = [core.parse_time(r["read_at"]) for r in (billing, account) if r]
    hours = round((now - min(ats)) / 3600, 1) if len(ats) == 2 else None
    return {"console": billing["read_at"] if billing else None, "account": account["read_at"] if account else None,
            "hours": hours, "due": hours is None or hours > READING_HOURS}


def _watch_warnings(st: dict, d: dict, rules: dict, now: float) -> list[str]:
    """The warnings of the daily watch (the steering session's own decisions, DESIGN.md section 13): a grant that
    lapses within credit_lapse_warn_days with more left than the 7-day pace will use, the organisation monthly limit
    at org_warn_percent, a Console or account reading older than READING_HOURS. Never raises."""
    out = []
    try:
        est = d.get("estimate") or {"grants": []}
        pace = st["awb"]["week_usd"] / 7
        for g in est["grants"]:
            days = (core.parse_time(g["expires"]) - now) / core.DAY
            left = g["estimate_usd"]
            if 3 < days <= rules["credit_lapse_warn_days"] and left >= 1 and pace * days < left:
                out.append("%s: about %.2f USD lapse on %s (in %.0f days); at the 7-day pace %.2f of it is used"
                           % (g["name"], left, g["expires"][:10], days, pace * days))
        org = (st.get("billing") or {}).get("org")
        if org and org["limit_usd"] > 0:
            since = core.spent_since(st["awb"]["spent"], core.parse_time(st["billing"]["read_at"]))
            used = org["spent_usd"] + since
            if used >= org["limit_usd"] * rules["org_warn_percent"] / 100:
                out.append("the organisation monthly limit is at about %.0f %% (%.2f of %.2f USD, resets %s): "
                           "only the owner raises it" % (100 * used / org["limit_usd"], used, org["limit_usd"],
                                                         org["resets"]))
        out.extend(failure_lines(now))
        age = reading_age(now)
        if age["due"]:
            out.append("the daily browser reading is due (%s): the numbers of the last reading stay"
                       % ("last Console %s, account %s" % (age["console"] or "never", age["account"] or "never")))
    except Exception:
        pass
    return out


def reading_notice(cwd: str, session_id, now: float | None = None) -> str:
    """One line for the steering session's prompt hook (awb/hooks.py): from 09:00 Europe/Berlin, when the daily
    browser reading is older than READING_HOURS, once per session and day. Only an owner session in a checkout of
    this repository sees it; it never raises and reads nothing but the state folder."""
    try:
        from awb import config

        if config.is_work_user() or config.is_build_user() or not isinstance(session_id, str) or not session_id:
            return ""
        root = Path(cwd).resolve()
        if not any((r / ".git").exists() and (r / "awb/budget.py").is_file() for r in (root, *root.parents)):
            return ""
        now = time.time() if now is None else now
        from zoneinfo import ZoneInfo

        local = dt.datetime.fromtimestamp(now, ZoneInfo("Europe/Berlin"))
        if local.hour < READING_HOUR_BERLIN:
            return ""
        age = reading_age(now)
        failed = failure_lines(now)
        if not age["due"] and not failed:
            return ""
        mark = state_dir() / "notice-seen.json"
        seen = _read_json(mark)
        seen = seen if isinstance(seen, dict) else {}
        key = hashlib.sha256(session_id.encode()).hexdigest()[:16]
        day = local.date().isoformat()
        # a new failure is said again the same day: the mark holds the day and the failures it told
        told = day + " " + hashlib.sha256("\n".join(failed).encode()).hexdigest()[:12]
        if seen.get(key) == told:
            return ""
        seen = {k: v for k, v in seen.items() if str(v).startswith(day)}
        seen[key] = told
        _write_json(mark, seen)
        lines = ["budget: " + f + " (name it in every status reply until a reading replaces it)" for f in failed]
        if age["due"]:
            lines.append("budget: the daily browser reading is due (last Console %s, account %s): read the pages of "
                         "presentations/model-budget/BROWSER-READING.md and record them" % (
                             age["console"] or "never", age["account"] or "never"))
        return "\n".join(lines)
    except Exception:
        return ""


# --------------------------------------------------------------------------- the shared file

def _client(rules: dict):
    from awb import obs

    if not rules["bucket"] or not rules["bucket_keys"]:
        raise BudgetFailed("no exchange bucket in the rules (bucket and bucket_keys): sudo awb budget rules set")
    return obs.Client(rules["bucket"], obs.keys_from_reference(rules["bucket_keys"]), rules["bucket_region"])


def _get(client, key: str):
    from awb import obs

    name = key.rsplit("/", 1)[-1]
    try:
        headers = client.head(key)
    except obs.OBSError as err:
        raise BudgetFailed("the bucket answered %d %s for %s" % (err.status, err.code or "", name))
    if headers is None:
        return None
    size = {k.lower(): v for k, v in dict(headers).items()}.get("content-length")
    try:
        size = int(size)
    except (TypeError, ValueError):
        raise BudgetFailed("%s has no size in its headers" % name) from None
    if size > READ_MAX:
        # attacker review 2026-12-05, P3-2: never fetch an object of any size into the runner's /tmp first
        raise BudgetFailed("%s is larger than %d KiB" % (name, READ_MAX >> 10))
    with tempfile.TemporaryDirectory(prefix="awb-budget-") as tmp:
        target = Path(tmp) / "object.json"
        try:
            client.get(key, target)
        except obs.OBSError as err:
            if err.status == 404:
                return None
            raise BudgetFailed("the bucket answered %d %s for %s" % (err.status, err.code or "", key.rsplit("/", 1)[-1]))
        if target.stat().st_size > READ_MAX:
            raise BudgetFailed("%s is larger than %d KiB" % (key.rsplit("/", 1)[-1], READ_MAX >> 10))
        try:
            return json.loads(target.read_text(encoding="utf-8"))
        except ValueError:
            return {"__broken__": True}


def _put(client, key: str, obj) -> None:
    from awb import obs

    try:
        client.put_bytes(key, (json.dumps(obj, indent=1, sort_keys=True) + "\n").encode("ascii"), "application/json")
    except obs.OBSError as err:
        raise BudgetFailed("the bucket refused %s (%d %s)" % (key.rsplit("/", 1)[-1], err.status, err.code or ""))


def awb_object(now: float, runs: Path | None = None) -> dict:
    spend = key_spend(runs or runs_dir(), now)
    req = _read_json(state_dir() / "request.json")
    obj = {"version": 1, "side": "awb", "at": core.iso(now), "spent": spend["spent"],
           "fable_credit_usd": spend["fable_usd"], "request": req if isinstance(req, dict) else None}
    return core.side_object(obj, "awb")


def sync(now: float | None = None, client=None, runs: Path | None = None) -> list[str]:
    """Read the owner's shares, the home side and the billing reading of the home harness; write awb.json. Returns
    one line per object."""
    now = time.time() if now is None else now
    rules = load_rules()
    client = client or _client(rules)
    prefix = rules["bucket_prefix"]
    lines = []
    mine = _checked(OWNER_SHARES, lambda o: core.shares_object(o, now))
    base = ("the owner's shares awb %.2f, home %.2f" % (mine["shares"]["awb"], mine["shares"]["home"]) if mine
            else "no owner's shares on this host, the rules give awb %.2f, home %.2f"
            % (rules["share_awb_usd"], rules["share_home_usd"]))
    obj = _get(client, prefix + "shares.json")
    if obj is None:
        lines.append("shares.json: none in the bucket; " + base)
    else:
        try:
            theirs = core.shares_object(obj, now)
            same = mine is not None and theirs["shares"] == mine["shares"] and \
                theirs["confirmed_at"] == mine["confirmed_at"]
            lines.append("shares.json: " + ("the same as " + base if same else
                                            "differs from this host, not taken; " + base))
            # the policy version, never the file hash: a hash changed with every edit of the file, so shares
            # accepted before a deploy read as another core ever after (live 2026-12-05)
            if theirs["core_version"] is not None and theirs["core_version"] != core.CORE_VERSION:
                lines.append("shares.json: confirmed under budget policy version %d, this host runs version %d"
                             % (theirs["core_version"], core.CORE_VERSION))
        except core.BudgetError as err:
            lines.append("shares.json: refused (%s); %s" % (err, base))
    obj = _get(client, prefix + "home.json")
    if obj is not None:
        try:
            home = core.side_object(obj, "home", now)
            _write_json(state_dir() / "home.json", home)
            lines.append("home.json: %d days, written %s" % (len(home["spent"]), home["at"]))
        except core.BudgetError as err:
            lines.append("home.json: refused (%s)" % err)
    else:
        lines.append("home.json: none in the bucket")
    obj = _get(client, prefix + "billing.json")
    if obj is not None:
        try:
            reading = core.billing_reading(obj, now)
            if reading["side"] != "home":
                raise core.BudgetError("billing.json is written by the home side only")
            reading["source"] = "home billing reading"
            local = _checked("billing.json", lambda o: core.billing_reading(o, now))
            if local is None or core.parse_time(reading["read_at"]) >= core.parse_time(local["read_at"]):
                if local and "org" in local and "org" not in reading:
                    reading["org"] = local["org"]       # the home harness reads Billing only, not Spend limits
                _write_json(state_dir() / "billing.json", reading)
            stale = now - core.parse_time(reading["read_at"]) > core.BILLING_STALE_DAYS * core.DAY
            lines.append("billing.json: read %s%s" % (reading["read_at"], ", stale" if stale else ""))
        except core.BudgetError as err:
            lines.append("billing.json: refused (%s)" % err)
    else:
        lines.append("billing.json: none in the bucket")
    own = awb_object(now, runs)
    _put(client, prefix + "awb.json", own)
    lines.append("awb.json: written, %d days" % len(own["spent"]))
    return lines


SYNC_EVERY = 1800
"""The runner syncs the shared file at most this often (seconds)."""


def tick(now: float | None = None, runs: Path | None = None) -> dict:
    """What the serving build runner runs each minute (awb/buildrun.py budget_tick; the owner status unit has no
    network and a read-only home): the shared file when the last sync is older than SYNC_EVERY and a bucket is set,
    then the decision applied; never raises. Returns the console view."""
    now = time.time() if now is None else now
    last = _read_json(state_dir() / "sync.json")
    try:
        rules = load_rules()
        due = rules["bucket"] and (not isinstance(last, dict) or not isinstance(last.get("epoch"), (int, float))
                                   or now - last["epoch"] >= SYNC_EVERY)
        if due:
            try:
                result = {"epoch": int(now), "at": core.iso(now), "ok": True, "lines": sync(now, runs=runs)}
            except Exception as err:
                word = str(err) if isinstance(err, BudgetFailed) else type(err).__name__
                result = {"epoch": int(now), "at": core.iso(now), "ok": False, "lines": [word[:200]]}
            _write_json(state_dir() / "sync.json", result)
        decide(True, now, runs)
    except Exception:
        pass
    return view(now)


def share_propose(awb: float, home: float, why: str) -> dict:
    req = {"awb": float(awb), "home": float(home), "why": why}
    core.side_object({"version": 1, "side": "awb", "at": core.iso(time.time()), "spent": [], "request": req})
    _write_json(state_dir() / "request.json", req)
    return req


def share_accept(awb: float, home: float, word: str, now: float | None = None, client=None) -> dict:
    """The owner's confirmed shares: shares.json in the bucket and in the state folder; the request is done."""
    if not word or not word.strip():
        raise BudgetFailed("share accept needs --owner-word with his words")
    now = time.time() if now is None else now
    rules = load_rules()
    obj = core.shares_object({"version": 1, "by": "owner", "confirmed_at": core.iso(now),
                              "shares": {"awb": float(awb), "home": float(home)}, "core_sha256": core_sha256(),
                              "core_version": core.CORE_VERSION})
    client = client or _client(rules)
    _put(client, rules["bucket_prefix"] + "shares.json", obj)
    _write_json(state_dir() / OWNER_SHARES, obj)
    with contextlib.suppress(FileNotFoundError):
        (state_dir() / "request.json").unlink()
    return obj


def core_sha256() -> str:
    return hashlib.sha256(Path(core.__file__).read_bytes()).hexdigest()


# --------------------------------------------------------------------------- rules

def rules_set(name: str, value: str, now: float | None = None) -> str:
    """One owner rule into the rules file, a dated backup of the old file next to it first."""
    now = time.time() if now is None else now
    core.rule_value(name, value)
    path = rules_path()
    try:
        old = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        old = ""
    lines, done = [], False
    for raw in old.splitlines():
        if raw.split("#", 1)[0].split("=", 1)[0].strip() == name:
            if not done:
                lines.append("%s = %s" % (name, value))
                done = True
            continue
        lines.append(raw)
    if not done:
        lines.append("%s = %s" % (name, value))
    text = "\n".join(lines) + "\n"
    core.parse_rules(text)
    if old:
        stamp = dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
        backup = path.with_name(path.name + ".bak-" + stamp)
        shutil.copy2(path, backup)
        _rules_group(backup)
    from awb import safefile

    safefile.write_atomic(path, text.encode("utf-8"), mode=RULES_MODE)
    _rules_group(path)
    return "%s = %s" % (name, value)


RULES_MODE = 0o640
RULES_GROUP = "awb"
"""The rules file is root's, group awb, 640: the owner (in group awb) and the runner read it, only root writes it."""


def _rules_group(path: Path) -> None:
    """Written by root: the group awb and 640, else the owner's sync cannot read the rules (live 2026-12-05). A run
    that is not root leaves owner and group as they are."""
    if os.geteuid() != 0:
        return
    import grp

    try:
        gid = grp.getgrnam(RULES_GROUP).gr_gid
    except KeyError:
        raise BudgetFailed("the group %s is missing: the rules file stays root's alone" % RULES_GROUP) from None
    os.chown(path, 0, gid)
    os.chmod(path, RULES_MODE)


# --------------------------------------------------------------------------- views

def keys_rows(d: dict, rules: dict) -> list[dict]:
    """The keys in use (names and where they are used, never a value): expiry from the rules."""
    used = {"awb-ask": "the Ask page of the console and awb write translate (/etc/awb/anthropic.key)",
            "awb-build": "the build runner on the key (/etc/awb/build-model-source.key, copy build-model.key)"}
    out = []
    for name, day in sorted(core.key_expiry(rules["key_expiry"]).items()):
        out.append({"key": name, "expires": day, "used_by": used.get(name, "-")})
    out.append({"key": "home", "expires": None, "used_by": "the home harness (its own side, reported by sync)"})
    return out


def view(now: float | None = None) -> dict:
    """The status field `budget` of the owner console (awb/tcp/owner.py): modes, the pots, the runner part, the
    model table, the shares, proposals and warnings. Numbers, grant names and fixed words only."""
    now = time.time() if now is None else now
    d = current(now)
    s, c, est = d["subscription"], d["credit"], d.get("estimate") or {"grants": [], "purchased_usd": None}
    billing = _checked("billing.json", lambda o: core.billing_reading(o, now))
    sub = _checked("sub.json", lambda o: core.sub_reading(o, now))
    return {
        "readable": True, "at": d["at"],
        "subscription": {"mode": s["mode"], "used": None if s["left"] is None else round(100 - s["left"], 1),
                         "closed": s["closed"], "hours_to_reset": s["hours_to_reset"],
                         "reset": sub["reset"] if sub else None, "read_at": sub["read_at"] if sub else None,
                         "models": sub["models"] if sub else {}},
        "credit": {"mode": c["mode"], "why": c["why"], "stale": c["stale"],
                   "read_at": billing["read_at"] if billing else None,
                   "source": billing["source"] if billing else None,
                   "grants": [{"name": g["name"], "remaining_usd": g["remaining_usd"],
                               "estimate_usd": g["estimate_usd"], "expires": g["expires"]} for g in est["grants"]],
                   "purchased_usd": est["purchased_usd"], "awb_left": c["awb_left"], "home_left": c["home_left"],
                   "share": c["share"], "org": (billing or {}).get("org")},
        "runner": {"build_mode": d["build_mode"], "pot": d["applied"]["runner_pot"],
                   "key_cap_usd": d["applied"]["key_cap_usd"]},
        "fable_credit_usd": d["fable_credit_usd"],
        "models": {k: {"id": v["id"], "pot": v["pot"]} for k, v in d["models"].items()},
        "sync": _sync_view(), "account": _account_view(now),
        "proposals": d["proposals"][:10], "warnings": d["warnings"][:10]}


def _account_view(now: float) -> dict:
    """The claude.ai account reading and the age of the daily browser reading, for the console tile."""
    a = _checked("account.json", lambda o: account_reading(o, now)) or {}
    age = reading_age(now)
    return {"read_at": a.get("read_at"), "source": a.get("source"), "currency": a.get("currency"),
            "usage_credits": a.get("usage_credits"), "fable_resets": a.get("fable_resets"),
            "cloud_credit": a.get("cloud_credit"), "reading_hours": age["hours"], "reading_due": age["due"],
            "failures": [{k: f[k] for k in ("page", "at", "reason", "state", "source")} for f in failure_rows(now)]}


def _sync_view() -> dict:
    last = _read_json(state_dir() / "sync.json")
    if not isinstance(last, dict) or not isinstance(last.get("at"), str):
        return {"at": None, "ok": None}
    return {"at": last["at"], "ok": bool(last.get("ok"))}


def account_lines(now: float) -> list[str]:
    """The organisation limit, the claude.ai account numbers and the age of the daily browser reading."""
    out = []
    billing = _checked("billing.json", lambda o: core.billing_reading(o, now))
    org = (billing or {}).get("org")
    if org:
        out.append("organisation limit: %.2f of %.2f USD spent this month (read %s), resets %s" % (
            org["spent_usd"], org["limit_usd"], billing["read_at"], org["resets"]))
    else:
        out.append("organisation limit: no reading")
    a = _checked("account.json", lambda o: account_reading(o, now))
    if a is None:
        out.append("claude.ai account: no reading")
    else:
        cur, onoff = a["currency"], (lambda v: "unknown" if v is None else "on" if v else "off")
        out.append("claude.ai account (read %s, %s):" % (a["read_at"], a["source"]))
        uc = a["usage_credits"]
        if uc:
            out.append("  usage credits %.2f %s, %s, monthly cap %s%s, auto-reload %s" % (
                uc["balance"], cur, onoff(uc["on"]), "-" if uc["cap"] is None else "%.2f %s" % (uc["cap"], cur),
                "" if uc["spent"] is None else " (%.2f spent)" % uc["spent"], onoff(uc["auto_reload"])))
        fr = a["fable_resets"]
        if fr:
            out.append("  free Fable resets: %d%s (only the owner uses one)" % (
                fr["count"], "" if not fr["expires"] else ", expire " + fr["expires"]))
        cc = a["cloud_credit"]
        out.append("  cloud session credit: " + ("no reading" if not cc else "%.2f %s%s" % (
            cc["balance"], cur, "" if not cc["expires"] else " until " + cc["expires"])))
    age = reading_age(now)
    out.append("daily browser reading: %s" % ("never" if age["console"] is None and age["account"] is None else
               "Console %s, account %s%s" % (age["console"] or "never", age["account"] or "never",
                                             ", due (older than %d h): the numbers above are of that date"
                                             % READING_HOURS if age["due"] else "")))
    return out


DECISIONS_TEXT = """\
# Who decides (presentations/model-budget/DESIGN.md section 13)
# the steering session alone, written in the chat in one line each:
#   the runner on login or key (build_model inside the owner rules and the weekly key cap)
#   Fable or Opus per task (the model table, Fable from the credit inside fable_credit_cap_usd)
#   the weekly key cap inside auto_key_cap_max_usd and the organisation monthly limit
#   a warning before a grant lapses (credit_lapse_warn_days) or the organisation limit nears (org_warn_percent)
#   the daily browser reading (BROWSER-READING.md)
# only the owner: the organisation monthly limit, buying credit, auto-reload, usage credits on or off,
#   enabling or disabling a key, using a free Fable reset, the shares
"""


def show_text(d: dict) -> list[str]:
    s, c = d["subscription"], d["credit"]
    lines = ["subscription: %s%s%s" % (
        s["mode"], "" if s["left"] is None else ", %.0f %% used, reset in %.1f h" % (100 - s["left"], s["hours_to_reset"]),
        ", closed: " + ", ".join(s["closed"]) if s["closed"] else "")]
    lines.append("credit: %s (%s)" % (c["mode"], c["why"]))
    est = d.get("estimate")
    if est:
        for g in est["grants"]:
            lines.append("  %s: about %.2f USD until %s" % (g["name"], g["estimate_usd"], g["expires"]))
        lines.append("  purchased: about %.2f USD" % est["purchased_usd"])
        lines.append("  Workbench part left %.2f of %.2f, home part left %.2f of %.2f" % (
            c["awb_left"], c["share"]["awb"], c["home_left"], c["share"]["home"]))
    a = d["applied"]
    lines.append("runner: %s (build_model = %s), key cap %s" % (
        a["runner_pot"], d["build_mode"], "%.2f USD a week" % a["key_cap_usd"] if a["key_cap_usd"] is not None
        else "of the host file"))
    lines.append("Fable from the credit: %.2f USD" % d["fable_credit_usd"])
    for k, v in d["models"].items():
        lines.append("  %-10s %s on the %s" % (k, v["id"], v["pot"]))
    lines += account_lines(time.time())
    lines += ["proposal: " + p for p in d["proposals"]]
    lines += ["warning: " + w for w in d["warnings"]]
    lines += ["reminder: " + r for r in bench_reminders(d)]
    return lines


# --------------------------------------------------------------------------- the command

def _drop_to_owner() -> None:
    """Under sudo every command but `rules set` runs as the owner who called sudo (SUDO_USER): his state folder, his
    password store for the bucket pair (root has none; `sudo awb budget share accept` failed live on 2026-12-05) and
    his runs folder. Root without SUDO_USER, or SUDO_USER root, is refused."""
    import pwd

    user = os.environ.get("SUDO_USER") or ""
    try:
        pw = pwd.getpwnam(user) if re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", user) else None
    except KeyError:
        pw = None
    if pw is None or pw.pw_uid == 0:
        raise BudgetFailed("run awb budget as the owner (only rules set needs sudo)")
    os.initgroups(user, pw.pw_gid)
    os.setgid(pw.pw_gid)
    os.setuid(pw.pw_uid)
    os.environ.update(HOME=pw.pw_dir, USER=user, LOGNAME=user)
    for name in ("XDG_STATE_HOME", "GNUPGHOME", "PASSWORD_STORE_DIR"):
        os.environ.pop(name, None)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="awb budget", description=__doc__.strip().splitlines()[0])
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("show")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("decide")
    s.add_argument("--apply", action="store_true")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("model")
    s.add_argument("cls", choices=core.CLASSES)
    s = sub.add_parser("observe")
    s.add_argument("what", choices=("sub", "account"))
    s.add_argument("--weekly", type=float)
    s.add_argument("--model", action="append", default=[], metavar="NAME=PCT")
    s.add_argument("--reset")
    s.add_argument("--extra", choices=("on", "off"))
    s.add_argument("--usage-credits", type=float)
    s.add_argument("--usage-credits-cap", type=float)
    s.add_argument("--usage-credits-spent", type=float)
    s.add_argument("--usage-credits-on", choices=("on", "off"))
    s.add_argument("--auto-reload", choices=("on", "off"))
    s.add_argument("--fable-resets", type=int)
    s.add_argument("--fable-resets-expire")
    s.add_argument("--cloud-credit", type=float)
    s.add_argument("--cloud-credit-expire")
    s.add_argument("--currency", choices=CURRENCIES, default="EUR")
    s.add_argument("--source", choices=SOURCES, default="browser")
    s.add_argument("--owner-word")
    s = sub.add_parser("statusline")
    s.add_argument("--install", action="store_true")
    s = sub.add_parser("credit")
    s.add_argument("what", choices=("set",))
    s.add_argument("--grant", action="append", required=True, metavar="NAME=USD@EXPIRES")
    s.add_argument("--purchased", type=float, default=0.0)
    s.add_argument("--org-limit", type=float)
    s.add_argument("--org-spent", type=float)
    s.add_argument("--org-reset", metavar="DAY")
    s.add_argument("--browser", action="store_true")
    s.add_argument("--owner-word")
    s = sub.add_parser("reading-failed")
    s.add_argument("page", choices=tuple(PAGES))
    s.add_argument("--reason", required=True)
    sub.add_parser("sync")
    s = sub.add_parser("share")
    s.add_argument("what", choices=("propose", "accept"))
    s.add_argument("awb", type=float)
    s.add_argument("home", type=float)
    s.add_argument("--why", default="")
    s.add_argument("--owner-word")
    sub.add_parser("keys")
    s = sub.add_parser("rules")
    s.add_argument("what", nargs="?", choices=("show", "set"), default="show")
    s.add_argument("name", nargs="?")
    s.add_argument("value", nargs="?")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = _parser()
    a = ap.parse_args(list(sys.argv[1:] if argv is None else argv))
    if a.cmd is None:
        ap.print_usage(sys.stderr)
        return 2
    if os.geteuid() == 0 and not (a.cmd == "rules" and a.what == "set"):
        try:
            _drop_to_owner()
        except BudgetFailed as err:
            print("awb budget: %s" % err, file=sys.stderr)
            return 2
    try:
        if a.cmd == "show":
            d = current()
            print(json.dumps(view(), indent=1, sort_keys=True) if getattr(a, "json", False)
                  else "\n".join(show_text(d)))
        elif a.cmd == "decide":
            d = decide(a.apply)
            print(json.dumps(d, indent=1, sort_keys=True) if a.json else "\n".join(show_text(d)))
            if a.apply:
                print("written: the decision until %s" % d["until"])
        elif a.cmd == "model":
            d = current()
            mid, pot = core.model_for(d, a.cls)
            print("%s %s" % (mid, pot))
            for r in bench_reminders({"bench_due": {k: v for k, v in (d.get("bench_due") or {}).items()
                                                    if k == a.cls}}):
                print("reminder: " + r, file=sys.stderr)
        elif a.cmd == "observe" and a.what == "account":
            onoff = lambda v: None if v is None else v == "on"  # noqa: E731
            uc = None if a.usage_credits is None else {
                "balance": a.usage_credits, "cap": a.usage_credits_cap, "spent": a.usage_credits_spent,
                "on": onoff(a.usage_credits_on), "auto_reload": onoff(a.auto_reload)}
            fr = None if a.fable_resets is None else {"count": a.fable_resets, "expires": a.fable_resets_expire}
            cc = None if a.cloud_credit is None else {"balance": a.cloud_credit, "expires": a.cloud_credit_expire}
            account_set(uc, fr, cc, a.currency, a.source)
            print("\n".join(account_lines(time.time())[1:-1]))
        elif a.cmd == "observe":
            if a.weekly is None or a.reset is None:
                raise BudgetFailed("observe sub needs --weekly and --reset")
            models = {}
            for m in a.model:
                name, _, pct = m.partition("=")
                try:
                    models[name] = float(pct)
                except ValueError:
                    raise BudgetFailed("--model is NAME=PCT, for example fable=100") from None
            r = observe_sub(a.weekly, a.reset, models, None if a.extra is None else a.extra == "on", "app usage")
            print("subscription reading: %.0f %% weekly, reset %s" % (r["weekly"], r["reset"]))
        elif a.cmd == "statusline":
            print(statusline_install() if a.install else statusline(sys.stdin.read(64 << 10)))
        elif a.cmd == "credit":
            org = None
            if any(v is not None for v in (a.org_limit, a.org_spent, a.org_reset)):
                if None in (a.org_limit, a.org_spent, a.org_reset):
                    raise BudgetFailed("the organisation limit needs --org-limit, --org-spent and --org-reset")
                org = {"limit_usd": a.org_limit, "spent_usd": a.org_spent, "resets": a.org_reset}
            r = credit_set(a.grant, a.purchased, a.owner_word, org=org, browser=a.browser)
            print("billing reading: %s, purchased %.2f" % (", ".join("%s %.2f" % (g["name"], g["remaining_usd"])
                                                                   for g in r["grants"]), r["purchased_usd"]))
        elif a.cmd == "reading-failed":
            f = reading_failed(a.page, a.reason)
            print("failed reading recorded: %s at %s; it stays a warning until a reading of %s replaces it"
                  % (a.page, f["at"], a.page))
        elif a.cmd == "sync":
            print("\n".join(sync()))
        elif a.cmd == "share":
            if a.what == "propose":
                if not a.why:
                    raise BudgetFailed("share propose needs --why")
                r = share_propose(a.awb, a.home, a.why)
                print("request written: awb %.2f, home %.2f; it goes with the next awb budget sync" % (r["awb"], r["home"]))
            else:
                r = share_accept(a.awb, a.home, a.owner_word or "")
                print("shares.json written: awb %.2f, home %.2f, confirmed %s" % (
                    r["shares"]["awb"], r["shares"]["home"], r["confirmed_at"]))
        elif a.cmd == "keys":
            rules = load_rules()
            d = current()
            for row in keys_rows(d, rules):
                print("%-10s expires %-10s %s" % (row["key"], row["expires"] or "-", row["used_by"]))
            est = d.get("estimate")
            if est:
                print("balance: about %.2f USD (grants and purchased, from the reading of %s)" % (
                    sum(g["estimate_usd"] for g in est["grants"]) + est["purchased_usd"], d["credit"].get("why")))
            for w in d["warnings"]:
                print("warning: " + w)
        elif a.cmd == "rules":
            if a.what == "show":
                sys.stdout.write(core.rules_text(load_rules()) + DECISIONS_TEXT)
            else:
                if not a.name or a.value is None:
                    raise BudgetFailed("rules set NAME VALUE")
                print("written: " + rules_set(a.name, a.value))
    except (BudgetFailed, core.BudgetError) as err:
        print("awb budget: %s" % err, file=sys.stderr)
        return 2
    except PermissionError:
        print("awb budget: no permission (the rules file is root's: sudo awb budget rules set)", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
