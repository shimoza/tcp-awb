"""The model budget, the part both sides run (presentations/model-budget/DESIGN.md, the owner's yes to D1-D5 of
2026-12-05): the money pots, the modes, the decision and the shared budget file with the home harness.

Standard library only and no import of any other awb module: the home harness copies this one file and runs it
with its own state (`python3 budget_core.py show|decide|model CLASS --state DIR`).

The pots and their readings:

    subscription   the weekly window of all models and the weekly window per model (Fable), percent used and the
                   reset; read by the client's statusline or by a session from the app (sub.json)
    credit         the promotional grants (name, remaining, expiry) and the purchased balance, read from the
                   Console billing page by the home harness (budget/billing.json in the shared bucket) or typed
                   with `awb budget credit set`; a reading older than BILLING_STALE_DAYS is stale
    key spend      the USD of the API key runs since the reading (the Workbench ledger and the home side object);
                   the earliest-expiring grant is drawn first (B-118, 2026-12-05: 0.16 USD of a key run came off
                   the Max grant, the purchased balance untouched)

The modes: subscription burn, save, normal or unknown; credit spend, save, normal or unknown. An unknown mode (no
reading or a stale one) never switches anything. The decision: the pot of the build runner (inside
build_model = auto), the weekly key cap, the model per task class and whether Fable comes from the login, from
the credit or not at all, plus warnings and proposals. What the owner rules do not allow stays a proposal.

The shared file is four objects under one prefix of the exchange bucket, each written by one side only:
shares.json (the owner), awb.json (the Workbench), home.json and billing.json (the home harness).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import sys
from pathlib import Path

VERSION = 1
CORE_VERSION = 1
"""The version of the budget policy in this file. Raise it when a change alters what a decision is made of or how;
shares.json names the version they were confirmed under (never the file hash, which every edit changed)."""
DAY = 86400
WEEK = 7 * DAY
SUB_STALE = 12 * 3600
"""A subscription reading older than this is unknown: the statusline writes after every answer."""
BILLING_STALE_DAYS = 8
"""A billing reading older than this many days is stale (the home harness reads it every Monday)."""
SIDE_STALE_DAYS = 3
"""A side that has not written its object for this many days is stale: its whole remaining share stays reserved."""
SHARE_MARGIN = 5.0
"""A side stops its credit spend this many USD before its share is used up."""
CLOSED_AT = 95
"""A weekly window per model at or above this percent is closed for that model."""
WEEK_MAX = 8 * 86400
"""A weekly window resets at most 7 days ahead, a day of margin on top: a reading whose reset lies beyond that is no
reading of a weekly window (review of 2026-12-06, B1: the runner's reading takes its reset from text of a session)."""
SIDES = ("awb", "home")
CLASSES = ("mechanical", "build", "review", "judgment", "ask")
MODEL_IDS = {"fable": "claude-fable-5-2", "opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5",
             "haiku": "claude-haiku-5-5"}
"""The full ids the decision names: an alias of a pinned client can map to an older model (fable to 5.1)."""

RULE_DEFAULTS: dict[str, object] = {
    "auto_runner_pot": True,
    "auto_key_cap_max_usd": 100.0,
    "auto_model_table": True,
    "auto_fable_from_credit": True,
    "burn_window_hours": 30.0,
    "burn_left_percent": 25.0,
    "save_ahead_percent": 15.0,
    "spend_margin": 0.8,
    "fable_credit_cap_usd": 150.0,
    "key_min_usd": 20.0,
    "key_warn_days": 3.0,
    "key_expiry_warn_days": 30.0,
    "credit_lapse_warn_days": 14.0,
    "org_warn_percent": 85.0,
    "share_awb_usd": 200.0,
    "share_home_usd": 26.0,
    "bucket": "",
    "bucket_keys": "",
    "bucket_region": "eu-de",
    "bucket_prefix": "budget/",
    "key_expiry": "awb-ask=2027-01-31,awb-build=2027-01-31",
}
"""The owner rules (`/etc/awb/budget-rules.conf`, one `name = value` per line) and their defaults (D1-D5 of
2026-12-05). Never automatic in any rule: the organisation spend limit, extra usage, a key and the shares."""

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ()._-]{0,59}$")
BUCKET_RE = re.compile(r"^(?:[a-z0-9][a-z0-9.-]{1,61}[a-z0-9])?$")
PREFIX_RE = re.compile(r"^[a-z0-9][a-z0-9/_-]{0,40}/$")
KEYREF_RE = re.compile(r"^(?:pass:[A-Za-z0-9][A-Za-z0-9/_.-]{0,100})?$")
KEY_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WHY_MAX = 300


class BudgetError(Exception):
    """A rule, a reading or a shared object that does not have the expected shape."""


# --------------------------------------------------------------------------- times

def parse_time(text) -> int:
    """An ISO time with its offset (or Z) to an epoch; a naive time is refused, a day alone is 00:00 UTC."""
    if not isinstance(text, str) or len(text) > 40:
        raise BudgetError("a time must be ISO text with its offset")
    value = text.strip()
    if DAY_RE.match(value):
        value += "T00:00:00+00:00"
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        t = dt.datetime.fromisoformat(value)
    except ValueError:
        raise BudgetError("a time must be ISO text with its offset") from None
    if t.tzinfo is None:
        raise BudgetError("a time must carry its offset")
    return int(t.timestamp())


FUTURE_SKEW = 600
"""A reading, a side object or shares may be at most this many seconds ahead of the clock that reads them (attacker
review 2026-12-05, P1-1: a read_at in 2030 kept the credit in spend mode for good)."""


def past_time(text, now: float | None) -> int:
    """parse_time, and with `now` a time more than FUTURE_SKEW after it is refused."""
    t = parse_time(text)
    if now is not None and t > now + FUTURE_SKEW:
        raise BudgetError("time in the future")
    return t


def iso(epoch: float | None) -> str | None:
    if epoch is None:
        return None
    return dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z")


def _num(value, lo: float = 0.0, hi: float = 1_000_000.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise BudgetError("a number was expected")
    if not lo <= value <= hi:
        raise BudgetError("a number is out of range")
    return float(value)


def _text(value, cap: int = WHY_MAX) -> str:
    if not isinstance(value, str) or len(value) > cap or not value.isprintable():
        raise BudgetError("a text field has the wrong shape")
    return value


# --------------------------------------------------------------------------- the owner rules

def parse_rules(text: str) -> dict:
    """The rules file to a dict over RULE_DEFAULTS. An unknown name or a bad value raises: a broken rules file must
    never be read as more spending."""
    rules = dict(RULE_DEFAULTS)
    for n, raw in enumerate((text or "").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "=" not in line:
            raise BudgetError("line %d of the rules is not name = value" % n)
        name, value = (part.strip() for part in line.split("=", 1))
        rules[name] = rule_value(name, value)
    return rules


def rule_value(name: str, value: str):
    """One rule value from its text, checked against the type of its default."""
    if name not in RULE_DEFAULTS:
        raise BudgetError("unknown rule %s" % (name if re.fullmatch(r"[a-z_]{1,40}", name) else "?"))
    default = RULE_DEFAULTS[name]
    if isinstance(default, bool):
        if value.lower() in ("yes", "true", "on", "1"):
            return True
        if value.lower() in ("no", "false", "off", "0"):
            return False
        raise BudgetError("rule %s is yes or no" % name)
    if isinstance(default, float):
        try:
            number = float(value)
        except ValueError:
            raise BudgetError("rule %s is a number" % name) from None
        hi = 1.0 if name == "spend_margin" else 100.0 if name.endswith("percent") else 100000.0
        if not math.isfinite(number) or not 0 <= number <= hi:
            raise BudgetError("rule %s is out of range" % name)
        return number
    checks = {"bucket": BUCKET_RE, "bucket_keys": KEYREF_RE, "bucket_prefix": PREFIX_RE,
              "bucket_region": re.compile(r"^[a-z]{2}-[a-z]{2,10}(?:-[0-9])?$")}
    if name in checks and not checks[name].match(value):
        raise BudgetError("rule %s has the wrong shape" % name)
    if name == "key_expiry":
        key_expiry(value)
    return value


def key_expiry(value: str) -> dict[str, str]:
    """`awb-ask=2027-01-31,awb-build=2027-01-31` to {key name: day}."""
    out = {}
    for part in (value or "").split(","):
        if not part.strip():
            continue
        name, _, day = part.strip().partition("=")
        if not KEY_NAME_RE.match(name) or not DAY_RE.match(day):
            raise BudgetError("key_expiry is name=YYYY-MM-DD, comma separated")
        out[name] = day
    return out


def rules_text(rules: dict) -> str:
    """The rules as the file holds them, every name with its value."""
    def show(v):
        if isinstance(v, bool):
            return "yes" if v else "no"
        if isinstance(v, float):
            return ("%.4f" % v).rstrip("0").rstrip(".")
        return str(v)

    return "".join("%s = %s\n" % (k, show(rules.get(k, d))) for k, d in RULE_DEFAULTS.items())


# --------------------------------------------------------------------------- readings

def sub_reading(obj, now: float | None = None) -> dict:
    """{"version", "weekly", "models": {name: pct}, "reset": ISO, "read_at": ISO, "source", "extra": bool|None}."""
    if not isinstance(obj, dict) or obj.get("version") != VERSION:
        raise BudgetError("the subscription reading has the wrong shape")
    models = obj.get("models", {})
    if not isinstance(models, dict) or len(models) > 8:
        raise BudgetError("the subscription reading has the wrong shape")
    extra = obj.get("extra")
    if extra not in (True, False, None):
        raise BudgetError("the subscription reading has the wrong shape")
    return {"version": VERSION, "weekly": _num(obj.get("weekly"), 0, 100),
            "models": {_model_name(k): _num(v, 0, 100) for k, v in models.items()},
            "reset": iso(parse_time(obj.get("reset"))), "read_at": iso(past_time(obj.get("read_at"), now)),
            "source": _text(obj.get("source", ""), 60), "extra": extra}


def _model_name(name) -> str:
    if not isinstance(name, str) or name not in ("fable", "opus", "sonnet", "haiku"):
        raise BudgetError("a model of the reading is fable, opus, sonnet or haiku")
    return name


def billing_reading(obj, now: float | None = None) -> dict:
    """The shape of budget/billing.json (HOME-HARNESS-PROMPT.md) or of `awb budget credit set`: purchased_usd,
    grants with name, remaining_usd, granted_usd, expires and granted_on, read_at, source, optional org (the
    organisation monthly limit: limit_usd, spent_usd, resets as a day). Numbers and grant names
    only."""
    if not isinstance(obj, dict) or obj.get("version") != VERSION or obj.get("kind") != "billing-reading":
        raise BudgetError("the billing reading has the wrong shape")
    if obj.get("side") not in ("home", "awb"):
        raise BudgetError("the billing reading names no side")
    grants = obj.get("grants")
    if not isinstance(grants, list) or len(grants) > 12:
        raise BudgetError("the billing reading has the wrong shape")
    out = []
    for g in grants:
        if not isinstance(g, dict) or not isinstance(g.get("name"), str) or not NAME_RE.match(g["name"]):
            raise BudgetError("a grant of the billing reading has the wrong shape")
        granted_on = g.get("granted_on")
        if granted_on is not None and not (isinstance(granted_on, str) and DAY_RE.match(granted_on)):
            raise BudgetError("a grant of the billing reading has the wrong shape")
        out.append({"name": g["name"], "remaining_usd": _num(g.get("remaining_usd"), 0, 100000),
                    "granted_usd": _num(g.get("granted_usd", g.get("remaining_usd")), 0, 100000),
                    "expires": iso(parse_time(g.get("expires"))), "granted_on": granted_on})
    out.sort(key=lambda g: g["expires"])
    reading = {"version": VERSION, "side": obj["side"], "kind": "billing-reading",
               "read_at": iso(past_time(obj.get("read_at"), now)), "source": _text(obj.get("source", ""), 80),
               "purchased_usd": _num(obj.get("purchased_usd", 0.0), 0, 100000), "grants": out}
    if "promo_total_usd" in obj:
        reading["promo_total_usd"] = _num(obj["promo_total_usd"], 0, 1000000)
    org = obj.get("org")
    if org is not None:
        if not isinstance(org, dict) or not (isinstance(org.get("resets"), str) and DAY_RE.match(org["resets"])):
            raise BudgetError("the organisation limit of the billing reading has the wrong shape")
        reading["org"] = {"limit_usd": _num(org.get("limit_usd"), 0, 1000000),
                          "spent_usd": _num(org.get("spent_usd"), 0, 1000000), "resets": org["resets"]}
    return reading


def shares_object(obj, now: float | None = None) -> dict:
    """budget/shares.json: written by the owner's command alone."""
    if not isinstance(obj, dict) or obj.get("version") != VERSION or obj.get("by") != "owner":
        raise BudgetError("the shares are not the owner's")
    shares = obj.get("shares")
    if not isinstance(shares, dict) or set(shares) != set(SIDES):
        raise BudgetError("the shares name each side once")
    core = obj.get("core_sha256", "")
    if not (isinstance(core, str) and re.fullmatch(r"(?:[0-9a-f]{64})?", core)):
        raise BudgetError("core_sha256 has the wrong shape")
    version = obj.get("core_version")
    if version is not None and (type(version) is not int or not 1 <= version <= 100000):
        raise BudgetError("core_version has the wrong shape")
    return {"version": VERSION, "by": "owner", "confirmed_at": iso(past_time(obj.get("confirmed_at"), now)),
            "shares": {s: _num(shares[s], 0, 100000) for s in SIDES}, "core_sha256": core, "core_version": version}


def side_object(obj, side: str | None = None, now: float | None = None) -> dict:
    """budget/awb.json and budget/home.json: the spend of one side per day, its Fable spend from the credit and an
    optional request for other shares."""
    if not isinstance(obj, dict) or obj.get("version") != VERSION or obj.get("side") not in SIDES:
        raise BudgetError("the side object has the wrong shape")
    if side is not None and obj["side"] != side:
        raise BudgetError("the side object belongs to the other side")
    days = obj.get("spent", [])
    if not isinstance(days, list) or len(days) > 120:
        raise BudgetError("the side object has the wrong shape")
    spent = []
    for d in days:
        if not isinstance(d, dict) or not isinstance(d.get("day"), str) or not DAY_RE.match(d["day"]):
            raise BudgetError("a day of the side object has the wrong shape")
        spent.append({"day": d["day"], "usd": _num(d.get("usd"), 0, 100000)})
    request = obj.get("request")
    if request is not None:
        if not isinstance(request, dict) or set(request) != {"awb", "home", "why"}:
            raise BudgetError("the request of the side object has the wrong shape")
        request = {"awb": _num(request["awb"], 0, 100000), "home": _num(request["home"], 0, 100000),
                   "why": _text(request["why"])}
    return {"version": VERSION, "side": obj["side"], "at": iso(past_time(obj.get("at"), now)), "spent": spent,
            "fable_credit_usd": _num(obj.get("fable_credit_usd", 0.0), 0, 100000), "request": request}


def merge_shares(seen: dict | None, new, now: float | None = None) -> tuple[dict | None, str | None]:
    """(the shares to use, a warning). A shares object that is not the owner's or older than the one seen before
    (a rollback) is refused and the one seen stays."""
    try:
        cand = shares_object(new, now)
    except BudgetError as err:
        return seen, "the shares in the bucket are refused (%s)" % err
    if seen is not None and parse_time(cand["confirmed_at"]) < parse_time(seen["confirmed_at"]):
        return seen, "the shares in the bucket are older than the ones seen before; kept the newer ones"
    return cand, None


# --------------------------------------------------------------------------- the estimate

def spent_since(days: list[dict], since: float) -> float:
    """USD of the day rows strictly after the day of `since` (a reading's day is in the reading)."""
    day = dt.datetime.fromtimestamp(int(since), dt.timezone.utc).date().isoformat()
    return round(sum(d["usd"] for d in days if d["day"] > day), 4)


def estimate(billing: dict, awb_since: float, home_since: float, now: float | None = None) -> dict:
    """The grants and the purchased balance after the spend since the reading, earliest expiry drawn first (B-118),
    the purchased balance last. With `now` a grant that has lapsed is 0 and absorbs nothing (attacker review
    2026-12-05, P3-1: a dead grant made the purchased balance look higher)."""
    left = awb_since + home_since
    grants = []
    for g in billing["grants"]:
        if now is not None and parse_time(g["expires"]) <= now:
            grants.append(dict(g, estimate_usd=0.0))
            continue
        take = min(g["remaining_usd"], left)
        left -= take
        grants.append(dict(g, estimate_usd=round(g["remaining_usd"] - take, 4)))
    purchased = round(max(0.0, billing["purchased_usd"] - left), 4)
    return {"grants": grants, "purchased_usd": purchased, "overdrawn_usd": round(max(0.0, left -
                                                                                     billing["purchased_usd"]), 4)}


# --------------------------------------------------------------------------- the modes

def sub_mode(sub: dict | None, rules: dict, now: float) -> dict:
    """{"mode": burn|save|normal|unknown, "left", "hours_to_reset", "pace", "closed": [models]}."""
    if sub is None or not -FUTURE_SKEW <= now - parse_time(sub["read_at"]) <= SUB_STALE:
        return {"mode": "unknown", "left": None, "hours_to_reset": None, "pace": None, "closed": []}
    reset = parse_time(sub["reset"])
    if reset <= now or reset > now + WEEK_MAX:              # reset after the reading, or no weekly window at all
        return {"mode": "unknown", "left": None, "hours_to_reset": None, "pace": None, "closed": []}
    hours = (reset - now) / 3600
    pace = max(0.0, min(100.0, (1 - hours / 168) * 100))
    left = 100 - sub["weekly"]
    closed = sorted(m for m, p in sub["models"].items() if p >= CLOSED_AT)
    if sub["weekly"] >= CLOSED_AT:
        closed = sorted(set(closed) | {"all"})
    if hours <= rules["burn_window_hours"] and left >= rules["burn_left_percent"]:
        mode = "burn"
    elif sub["weekly"] > pace + rules["save_ahead_percent"]:
        mode = "save"
    else:
        mode = "normal"
    return {"mode": mode, "left": round(left, 1), "hours_to_reset": round(hours, 1), "pace": round(pace, 1),
            "closed": closed}


def credit_mode(billing: dict | None, awb: dict, home: dict | None, shares: dict | None, rules: dict,
                now: float) -> dict:
    """{"mode": spend|save|normal|unknown, the estimate, the Workbench part left, the projection, why}.

    `awb` holds `spent` (day rows of the Workbench key spend) and `week_usd` (the last 7 days); `home` is the home
    side object or None."""
    share = (shares or {}).get("shares") or {"awb": rules["share_awb_usd"], "home": rules["share_home_usd"]}
    base = {"mode": "unknown", "stale": True, "estimate": None, "awb_left": None, "home_left": None,
            "projected": None, "need_week": None, "share": share, "why": "no billing reading"}
    if billing is None:
        return base
    read_at = parse_time(billing["read_at"])
    if read_at > now + FUTURE_SKEW:
        return dict(base, why="the billing reading is dated in the future")
    stale = now - read_at > BILLING_STALE_DAYS * DAY
    awb_since = spent_since(awb["spent"], read_at)
    home_since = spent_since(home["spent"], read_at) if home else 0.0
    est = estimate(billing, awb_since, home_since, now)
    since_share = parse_time(shares["confirmed_at"]) if shares else read_at
    awb_left = round(share["awb"] - spent_since(awb["spent"], since_share), 4)
    home_left = round(share["home"] - (spent_since(home["spent"], since_share) if home else 0.0), 4)
    open_grants = [g for g in est["grants"] if parse_time(g["expires"]) > now and g["estimate_usd"] > 0]
    total = round(sum(g["estimate_usd"] for g in open_grants), 4)
    out = dict(base, stale=stale, estimate=est, awb_left=awb_left, home_left=home_left, total_left=total)
    if stale:
        return dict(out, why="the billing reading is older than %d days" % BILLING_STALE_DAYS)
    if total + est["purchased_usd"] < rules["key_min_usd"] or awb_left <= SHARE_MARGIN:
        return dict(out, mode="save", why="the credit or the Workbench part is nearly used up")
    if not open_grants:
        return dict(out, mode="normal", why="no open grant")
    last = max(parse_time(g["expires"]) for g in open_grants)
    days = max(0.0, (last - now) / DAY)
    projected = round(awb["week_usd"] / 7 * days, 2)
    usable = min(awb_left - SHARE_MARGIN, total)
    need_week = round(max(0.0, usable - projected) / max(days / 7, 1 / 7), 2)
    out.update(projected=projected, need_week=need_week)
    if projected < rules["spend_margin"] * usable:
        return dict(out, mode="spend", why="at the pace of the last 7 days %.2f of %.2f USD would be used before "
                                            "the grants lapse" % (projected, usable))
    return dict(out, mode="normal", why="the pace uses the Workbench part in time")


# --------------------------------------------------------------------------- the decision

def decide(sub: dict, credit: dict, rules: dict, build_mode: str, fable_credit_usd: float, now: float) -> dict:
    """The decision from the modes. `applied` holds what the rules let the Workbench set by itself, `proposals`
    what waits on the owner."""
    proposals, warnings = [], []
    c, s = credit["mode"], sub["mode"]
    fable_room = rules["fable_credit_cap_usd"] - fable_credit_usd
    # 1. the pot of the build runner
    if build_mode != "auto":
        pot = "pinned " + (build_mode if build_mode in ("login", "key") else "unknown")
    elif c == "save":
        pot = "login-only"
    elif c == "spend":
        pot = "key" if rules["auto_runner_pot"] else "login"
        if not rules["auto_runner_pot"]:
            proposals.append("put the runner on the key: the credit lapses unused (auto_runner_pot = yes)")
    elif "all" in sub["closed"] and c == "normal":
        pot = "key" if rules["auto_runner_pot"] else "login"
    else:
        pot = "login"
    # 2. the weekly key cap
    cap = None
    if c == "spend" and build_mode == "auto":
        want = round(min(rules["auto_key_cap_max_usd"], max(0.0, credit["need_week"] or 0.0)), 2)
        cap = want if want > 0 else None
    # 3. the model per class
    fable = "login" if "fable" not in sub["closed"] and "all" not in sub["closed"] and s != "unknown" else None
    if fable is None and rules["auto_fable_from_credit"] and c in ("spend", "normal") and fable_room > 0:
        fable = "key"
    if fable is None and c in ("spend", "normal") and fable_room > 0 and not rules["auto_fable_from_credit"]:
        proposals.append("allow Fable from the credit for judgment work (auto_fable_from_credit = yes)")
    # a closed weekly window of all models moves the login classes to the key while the credit holds
    base = "key" if "all" in sub["closed"] and c in ("spend", "normal") else "login"
    table = {"mechanical": ("sonnet", base), "build": ("opus", base), "review": ("opus", base),
             "judgment": ("fable", fable) if fable else ("opus", base), "ask": ("ask", "key")}
    if not rules["auto_model_table"]:
        proposals.append("the model table is shown, not applied (auto_model_table = no)")
    models = {k: {"model": m, "id": MODEL_IDS.get(m, m), "pot": p} for k, (m, p) in table.items()}
    # 4. warnings
    if credit["stale"] and credit["estimate"] is not None:
        warnings.append("the billing reading is older than %d days" % BILLING_STALE_DAYS)
    if credit["estimate"] is None:
        warnings.append("no billing reading: the credit is unknown")
    if credit["estimate"] is not None:
        est = credit["estimate"]
        total = credit.get("total_left", 0.0) + est["purchased_usd"]
        if total < rules["key_min_usd"]:
            warnings.append("the API balance is about %.2f USD, below %.2f" % (total, rules["key_min_usd"]))
        if est["overdrawn_usd"] > 0:
            warnings.append("the spend since the reading is above the whole balance by %.2f USD"
                            % est["overdrawn_usd"])
        for g in est["grants"]:
            left_days = (parse_time(g["expires"]) - now) / DAY
            if 0 < left_days <= 3 and g["estimate_usd"] >= 1:
                warnings.append("%s lapses in %.1f days with about %.2f USD left" % (g["name"], left_days,
                                                                                     g["estimate_usd"]))
    if fable_room <= 0:
        warnings.append("the Fable cap from the credit (%.2f USD) is reached" % rules["fable_credit_cap_usd"])
    for name, day in sorted(key_expiry(rules["key_expiry"]).items()):
        days = (parse_time(day) - now) / DAY
        if days <= rules["key_expiry_warn_days"]:
            warnings.append("the key %s expires %s" % (name, day) if days > 0 else "the key %s expired %s"
                            % (name, day))
    applied = {"runner_pot": pot, "key_cap_usd": cap, "keep_models_on_key": pot == "key",
               "fable_on_key": fable_room > 0,
               "model_table": bool(rules["auto_model_table"])}
    return {"version": VERSION, "at": iso(now), "until": iso(now + 2 * 3600), "build_mode": build_mode,
            "subscription": sub, "credit": {k: v for k, v in credit.items() if k != "estimate"},
            "estimate": credit["estimate"], "fable_credit_usd": round(fable_credit_usd, 4),
            "models": models, "applied": applied, "proposals": proposals, "warnings": warnings}


def model_for(decision: dict | None, cls: str) -> tuple[str, str]:
    """(model id, pot) of a task class from a decision; the table of normal mode when there is none."""
    if cls not in CLASSES:
        raise BudgetError("the class is one of %s" % ", ".join(CLASSES))
    if decision and isinstance(decision.get("models"), dict) and isinstance(decision["models"].get(cls), dict):
        m = decision["models"][cls]
        return str(m.get("id")), str(m.get("pot"))
    default = {"mechanical": "sonnet", "build": "opus", "review": "opus", "judgment": "opus", "ask": "ask"}[cls]
    return MODEL_IDS.get(default, default), "key" if cls == "ask" else "login"


def fresh(decision: dict | None, now: float) -> bool:
    """A decision is used until its `until`; an older one is as none."""
    try:
        return bool(decision) and decision.get("version") == VERSION and parse_time(decision["until"]) > now
    except (BudgetError, KeyError, TypeError):
        return False


def evaluate(state: dict, rules: dict, build_mode: str, now: float) -> dict:
    """The one call both sides make: state holds sub, billing, shares, awb (spent, week_usd), home,
    fable_credit_usd (this side's Fable from the credit) and home_fable_usd (the other side's); the result is the
    decision. Both sides' Fable counts against the one cap (attacker review 2026-12-05, P2-4)."""
    sub = sub_mode(state.get("sub"), rules, now)
    credit = credit_mode(state.get("billing"), state.get("awb") or {"spent": [], "week_usd": 0.0},
                         state.get("home"), state.get("shares"), rules, now)
    fable = float(state.get("fable_credit_usd") or 0.0) + float(state.get("home_fable_usd") or 0.0)
    return decide(sub, credit, rules, build_mode, fable, now)


# --------------------------------------------------------------------------- standalone use (the home harness)

def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def local_state(folder: Path, now: float | None = None) -> dict:
    """A folder with sub.json, billing.json, shares.json, awb.json and home.json (any may be missing); an object
    dated in the future is as missing."""
    def get(name, check):
        obj = _load(folder / name)
        try:
            return check(obj) if obj is not None else None
        except BudgetError:
            return None

    home = get("home.json", lambda o: side_object(o, "home", now))
    awb = get("awb.json", lambda o: side_object(o, "awb", now))
    return {"sub": get("sub.json", lambda o: sub_reading(o, now)),
            "billing": get("billing.json", lambda o: billing_reading(o, now)),
            "shares": get("shares.json", lambda o: shares_object(o, now)), "home": home,
            "awb": {"spent": awb["spent"], "week_usd": 0.0} if awb else None,
            "fable_credit_usd": (home or {}).get("fable_credit_usd", 0.0),
            "home_fable_usd": (awb or {}).get("fable_credit_usd", 0.0)}


def main(argv: list[str] | None = None) -> int:
    import argparse
    import time

    ap = argparse.ArgumentParser(prog="budget_core.py", description="the model budget, standalone")
    ap.add_argument("action", choices=("show", "decide", "model"))
    ap.add_argument("cls", nargs="?")
    ap.add_argument("--state", type=Path, default=Path("."))
    ap.add_argument("--rules", type=Path)
    ap.add_argument("--build-mode", default="auto")
    a = ap.parse_args(argv)
    try:
        rules = parse_rules(a.rules.read_text(encoding="utf-8")) if a.rules else dict(RULE_DEFAULTS)
        now = time.time()
        d = evaluate(local_state(a.state, now), rules, a.build_mode, now)
        if a.action == "model":
            mid, pot = model_for(d, a.cls or "")
            print("%s %s" % (mid, pot))
        elif a.action == "decide":
            print(json.dumps(d, indent=1, sort_keys=True))
        else:
            print("subscription %s, credit %s; %s" % (d["subscription"]["mode"], d["credit"]["mode"],
                                                     "; ".join(d["warnings"]) or "no warning"))
    except (BudgetError, OSError) as err:
        print("budget_core: %s" % err, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
