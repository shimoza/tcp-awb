"""Lean mode: the Workbench on a small subscription (docs/lean-mode.md).

    awb context lean [status]        the switch, the client settings and what each job used this week
    awb context lean week [--json]   the week's counts per job
    sudo awb context lean on|off     set the switch in the host file and install or remove the client settings

One switch: the line `lean = on` of the host file (/etc/awb/paths.conf, root's; `seal/setup.sh` keeps a line it does
not name). No line, `off` or any other word is off, which is how every host runs until the owner switches it. The
build user cannot read the host file and is never lean: the runner decides for it.

What changes while the switch is on (nothing else does):

- models: a side session starts on SIDE_MODEL when the main session names none; a model of HEAVY (opus, fable,
  the aliases best, default and opusplan) is refused unless the call carries `--heavy`, which a session passes only
  on the owner's word. The client settings below make sonnet the model a new session starts with.
- weekly caps: each job that uses the login by itself has a cap per ISO week (UTC), CAPS, changed with a line
  `lean_cap_<job> = N` of the host file. A job asks `check(job, amount)` before it starts and writes `spend(job,
  amount)` after; a job over its cap does not start and says so with the cap and the line that lifts it. The jobs:
  `side` (side sessions started, lessons apart), `lessons` (the side session that turns a digest into lesson
  cards) and `crosscheck` (tokens of `awb anon crosscheck`, the nightly check of the anonymised copies). The cross
  check keeps its model: it is a privacy check, the cap only spreads its reading over more nights and the owner
  status shows the job at its cap. The build runner has its own pot and cap (`build_model`, `key_week_cap_usd`).
- hook texts: the block of the knowledge base lists a fact line the session saw before as its id only
  (`fold_repeats`); 35 % of the fact lines of December 2026 were such repeats. Every other note of the prompt hook
  already goes out once per change. The session start stays as it is: its short form orders the session to read
  the three project files, which costs more than the 2 KB it leaves out.
- seen cost: a session whose context passed CONTEXT_FIRST tokens is told so by the prompt hook, once per
  CONTEXT_STEP more (`context_line`): every further call reads the whole context again, which was 41 % of the
  list-price cost of December 2026 (docs/lean-mode.md).

The client settings of lean mode (`client_settings`) are a managed drop-in of their own, MANAGED_FILE, beside the
hooks file of the seal: the start model sonnet, sonnet for subagents, no 1M context window and an earlier
compaction. `on` writes it and `off` removes it; `status` says when the switch and the file disagree. A managed
`model` is a starting choice: the owner still switches with /model.

The week's counts are lines `time<TAB>job<TAB>amount<TAB>note` in `<shared>/lean/<ISO week>.tsv` for the work user
and in `~/.local/state/awb/lean/` for everybody else; `status` adds both up. A count is a cost control, never a
guard: a session of the work user can write the file. Numbers and fixed words only, never a text of a session.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

from awb import config

KEY = "lean"
SIDE_MODEL = "sonnet"
"""The model of a side session in lean mode when the main session names none (side.DEFAULT_MODEL without it)."""
START_MODEL = "sonnet"
HEAVY = ("opus", "fable", "best", "default")
"""A model alias or id that holds one of these words is heavy: `default` and `best` resolve to the largest model
of the plan, `opusplan` holds opus."""
CAPS = {"side": 6, "lessons": 3, "crosscheck": 400_000}
UNITS = {"side": "starts", "lessons": "starts", "crosscheck": "tokens"}
CAP_MAX = 100_000_000
MANAGED_FILE = Path("/etc/claude-code/managed-settings.d/awb-lean.json")
COMPACT_WINDOW = "150k"
CONTEXT_FIRST = 100_000
CONTEXT_STEP = 50_000
TAIL = 600_000
"""Bytes of the end of a transcript `context_tokens` reads for the last answer's usage."""
CONTEXT_LINE = ("lean mode: this session carries about %d thousand tokens of context and every further call reads "
                "them again. Finish the running step, write the state down (STATE.md of the project, the hand-over "
                "in the repository) and tell him to open a new session for the next task.")
FOLD_LINE = "%d fact%s shown earlier in this session, not repeated (awb kb show ID): %s"
HEAVY_LINE = ("lean mode is on (lean = on in the host file): a side session runs on sonnet or haiku. On the owner's "
              "word add --heavy for %s")
CAP_LINE = ("lean mode: the job %s used %d of %d %s this week and does not start. The owner lifts it with a line "
            "lean_cap_%s = N in the host file or runs it by hand")
_JOB_RE = re.compile(r"[a-z][a-z0-9_]{0,30}")
_SID_RE = re.compile(r"[A-Za-z0-9_-]{1,80}")


class LeanError(Exception):
    """A refusal of lean mode; the message is a fixed line with numbers and job names only."""


def on(conf: dict | None = None) -> bool:
    """True when the host file says `lean = on`. Never raises: a file that cannot be read is off."""
    try:
        conf = config.host_conf() if conf is None else conf
    except Exception:
        return False
    return str(conf.get(KEY, "")).strip().lower() == "on"


def is_heavy(model) -> bool:
    return isinstance(model, str) and any(word in model.lower() for word in HEAVY)


def side_model(model: str | None, heavy: bool = False, default: str = "sonnet", conf: dict | None = None) -> str:
    """The model a side session starts on: `model` as given, else `default`; in lean mode SIDE_MODEL when none is
    given and LeanError for a heavy one without `heavy`."""
    if not on(conf):
        return model or default
    if model is None:
        return SIDE_MODEL
    if is_heavy(model) and not heavy:
        raise LeanError(HEAVY_LINE % model)
    return model


# --------------------------------------------------------------------------- the weekly counts

def week(now: float | None = None) -> str:
    d = datetime.datetime.fromtimestamp(time.time() if now is None else now, datetime.timezone.utc).isocalendar()
    return "%04d-W%02d" % (d[0], d[1])


def _home_dir() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "awb" / "lean"


def _dirs(p: config.Paths | None = None) -> list[Path]:
    """The folders that hold counts: the shared one (the work user's jobs) and this user's own."""
    out = []
    try:
        out.append((p or config.paths()).shared / "lean")
    except Exception:
        pass
    return out + [_home_dir()]


def _write_dir(p: config.Paths | None = None) -> Path:
    """Where this user writes: `<shared>/lean` when the shared side is its own to write, else its state folder."""
    try:
        shared = (p or config.paths()).shared
        if shared.is_dir() and not shared.is_symlink() and os.access(shared, os.W_OK):
            return shared / "lean"
    except Exception:
        pass
    return _home_dir()


def cap(job: str, conf: dict | None = None) -> int:
    """The cap of `job` per week: `lean_cap_<job>` of the host file when it is a whole number from 0 to CAP_MAX,
    else CAPS."""
    try:
        conf = config.host_conf() if conf is None else conf
        value = int(str(conf.get("lean_cap_" + job, "")).strip())
        if 0 <= value <= CAP_MAX:
            return value
    except (ValueError, TypeError, OSError):
        pass
    return CAPS[job]


def used(job: str, now: float | None = None, p: config.Paths | None = None) -> int:
    """What `job` used this week: the sum of its lines in every folder of counts. A line that is not a count is
    left out, a file that is a link or cannot be read counts nothing."""
    total, name = 0, week(now) + ".tsv"
    for folder in _dirs(p):
        f = folder / name
        try:
            if f.is_symlink() or not f.is_file() or f.stat().st_size > 4 * 1024 * 1024:
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and parts[1] == job and parts[2].isdigit():
                total += int(parts[2])
    return total


def check(job: str, amount: int = 1, now: float | None = None, p: config.Paths | None = None,
          conf: dict | None = None) -> str | None:
    """None when lean mode is off or `amount` more of `job` fits its weekly cap, else the line that says why the job
    does not start. An unknown job raises KeyError: a job is named in CAPS first."""
    CAPS[job]
    if not on(conf):
        return None
    limit = cap(job, conf)
    have = used(job, now, p)
    if have + max(0, int(amount)) <= limit:
        return None
    return CAP_LINE % (job, have, limit, UNITS[job], job)


def room(job: str, now: float | None = None, p: config.Paths | None = None, conf: dict | None = None) -> int | None:
    """What is left of the weekly cap of `job` in lean mode (0 or more); None when lean mode is off."""
    if not on(conf):
        return None
    return max(0, cap(job, conf) - used(job, now, p))


def spend(job: str, amount: int, note: str = "", now: float | None = None, p: config.Paths | None = None,
          conf: dict | None = None) -> bool:
    """Write that `job` used `amount` (lean mode only; a count never fails the job). `note` is one fixed word such
    as a model alias: every other character than letters, digits, dot and dash is dropped."""
    if not on(conf) or job not in CAPS or int(amount) <= 0:
        return False
    stamp = datetime.datetime.fromtimestamp(time.time() if now is None else now, datetime.timezone.utc)
    line = "%s\t%s\t%d\t%s\n" % (stamp.strftime("%Y-%m-%dT%H:%M:%SZ"), job, int(amount),
                                 re.sub(r"[^A-Za-z0-9.\-]", "", str(note))[:60])
    try:
        folder = _write_dir(p)
        if folder.is_symlink():
            return False
        folder.mkdir(mode=0o750, parents=True, exist_ok=True)
        fd = os.open(folder / (week(now) + ".tsv"), os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o640)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(line)
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------- the client settings

def client_settings() -> dict:
    """The managed drop-in of lean mode. Every key is one the client documents (code.claude.com, model-config and
    env-vars): the model a session starts with, the model of subagents that name none, no 1M context window and a
    compaction at COMPACT_WINDOW tokens."""
    return {"model": START_MODEL,
            "env": {"CLAUDE_CODE_SUBAGENT_MODEL": START_MODEL, "CLAUDE_CODE_DISABLE_1M_CONTEXT": "1",
                    "CLAUDE_CODE_AUTO_COMPACT_WINDOW": COMPACT_WINDOW}}


def settings_text() -> str:
    return json.dumps(client_settings(), indent=2, sort_keys=True) + "\n"


def settings_state(path: Path | None = None) -> str:
    """`installed`, `missing` or `differs`: the managed file against client_settings()."""
    f = MANAGED_FILE if path is None else path
    try:
        if f.is_symlink() or not f.is_file():
            return "missing"
        return "installed" if f.read_text(encoding="utf-8") == settings_text() else "differs"
    except (OSError, UnicodeDecodeError):
        return "differs"


def _conf_path() -> Path:
    return Path(os.environ.get("AWB_CONF") or config.HOST_CONF)


def switch(word: str, conf_path: Path | None = None, managed: Path | None = None, euid: int | None = None) -> str:
    """Set `lean = on|off` in the host file and install or remove the managed file. The host file keeps its mode
    and owner; every other line stays as it is. Root only for the real host file."""
    if word not in ("on", "off"):
        raise LeanError("the switch is on or off")
    path = _conf_path() if conf_path is None else conf_path
    target = MANAGED_FILE if managed is None else managed
    euid = os.geteuid() if euid is None else euid
    if path == Path(config.HOST_CONF) and euid != 0:
        raise LeanError("run it with sudo: sudo awb context lean %s" % word)
    try:
        if path.is_symlink():
            raise LeanError("the host file is a link")
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise LeanError("the host file is missing: run seal/setup.sh first") from None
    except (OSError, UnicodeDecodeError):
        raise LeanError("the host file cannot be read") from None
    lines = [line for line in text.splitlines() if not re.match(r"\s*%s\s*=" % KEY, line)]
    lines.append("%s = %s" % (KEY, word))
    st = path.stat()
    tmp = path.with_name(".%s.lean-%d" % (path.name, os.getpid()))
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        os.chmod(tmp, st.st_mode & 0o755)
        if euid == 0:
            os.chown(tmp, st.st_uid, st.st_gid)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise LeanError("the host file could not be written") from None
    try:
        if word == "on":
            target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            part = target.with_name(".%s.%d" % (target.name, os.getpid()))
            fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(settings_text())
            os.chmod(part, 0o644)
            os.replace(part, target)
        elif target.is_symlink() or target.exists():
            target.unlink()
    except OSError:
        raise LeanError("lean = %s is set, the client settings file could not be %s"
                        % (word, "written" if word == "on" else "removed")) from None
    return ("lean = %s in the host file; the client settings of lean mode are %s. A running session keeps its "
            "model: the next session starts with the new settings" % (word, "installed" if word == "on" else "removed"))


# --------------------------------------------------------------------------- what the hooks ask

def _mark(p: config.Paths, session_id, kind: str) -> Path | None:
    """The mark file of one session for `kind`, in the sessions folder of the shared side when this user may write
    there, else in its own state folder; None without a session id."""
    if not isinstance(session_id, str) or not session_id:
        return None
    sid = session_id if _SID_RE.fullmatch(session_id) else \
        "." + hashlib.sha256(session_id.encode("utf-8", "surrogatepass")).hexdigest()
    folder = p.shared / "sessions"
    try:
        writable = folder.is_dir() and os.access(folder, os.W_OK)
    except OSError:
        writable = False
    return (folder if writable else _home_dir() / "sessions") / ("lean-%s-%s.json" % (kind, sid))


def _read_mark(path: Path | None):
    try:
        if path is None or path.is_symlink() or path.stat().st_size > 256 * 1024:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_mark(path: Path | None, obj) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
        tmp = path.with_name(".%s.%d" % (path.name, os.getpid()))
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh)
        os.replace(tmp, path)
    except OSError:
        pass


_FACT_RE = re.compile(r"^((?:KB|LC)-[A-Z0-9]{4,12}) \S+ \S+: ")


def fold_repeats(p: config.Paths, session_id, block: str, conf: dict | None = None) -> str:
    """The block of the knowledge base as the session gets it in lean mode: a fact or lesson line the session was
    shown before, word for word, is left out and its id goes into one last line; a line whose text changed since
    is shown again. Off, without a session id or without a repeat: the block as it is. A block whose every fact
    line is a repeat keeps its head and the one line of ids, so the session still knows the base was asked."""
    if not on(conf) or not isinstance(block, str) or not block:
        return block
    path = _mark(p, session_id, "kb")
    if path is None:
        return block
    seen = _read_mark(path)
    seen = [x for x in seen if isinstance(x, str)] if isinstance(seen, list) else []
    known, kept, folded = set(seen), [], []
    for line in block.splitlines():
        m = _FACT_RE.match(line)
        if not m:
            kept.append(line)
            continue
        digest = hashlib.sha256(line.encode("utf-8", "replace")).hexdigest()[:24]
        if digest in known:
            folded.append(m.group(1))
        else:
            kept.append(line)
            seen.append(digest)
            known.add(digest)
    _write_mark(path, seen[-2000:])
    if not folded:
        return block
    return "\n".join(kept + [FOLD_LINE % (len(folded), "" if len(folded) == 1 else "s", ", ".join(folded))])


def context_tokens(transcript) -> int | None:
    """The context the last answer of a session read (fresh input, cache write and cache read of its usage), from
    the end of the client's transcript; None when it cannot be read or names no usage. Reads numbers only."""
    try:
        path = Path(str(transcript))
        if not transcript or path.is_symlink() or not path.is_file():
            return None
        size = path.stat().st_size
        with path.open("rb") as fh:
            fh.seek(max(0, size - TAIL))
            tail = fh.read(TAIL).decode("utf-8", errors="replace")
    except (OSError, ValueError):
        return None
    for line in reversed(tail.splitlines()):
        if '"usage"' not in line or '"assistant"' not in line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict) or obj.get("type") != "assistant" or obj.get("isSidechain"):
            continue
        usage = (obj.get("message") or {}).get("usage") if isinstance(obj.get("message"), dict) else None
        if not isinstance(usage, dict):
            continue
        total = 0
        for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            value = usage.get(key)
            total += value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0
        return total
    return None


def context_line(p: config.Paths, data: dict, conf: dict | None = None) -> str:
    """The line that tells a session its context is large, once per CONTEXT_STEP tokens from CONTEXT_FIRST on; ""
    when lean mode is off, the context is smaller or the step was said. After a compaction the context is small
    again and the steps start over."""
    try:
        if not on(conf) or not isinstance(data, dict):
            return ""
        tokens = context_tokens(data.get("transcript_path"))
        if tokens is None:
            return ""
        step = 0 if tokens < CONTEXT_FIRST else 1 + (tokens - CONTEXT_FIRST) // CONTEXT_STEP
        path = _mark(p, data.get("session_id"), "ctx")
        if path is None:
            return ""
        said = _read_mark(path)
        said = said if isinstance(said, int) and not isinstance(said, bool) else 0
        if step != said:
            _write_mark(path, step)
        return CONTEXT_LINE % round(tokens / 1000) if step > said else ""
    except Exception:
        return ""


# --------------------------------------------------------------------------- what the owner sees

def view(now: float | None = None, p: config.Paths | None = None, conf: dict | None = None,
         managed: Path | None = None) -> dict:
    """The status field `lean` of the owner console: the switch, the state of the client settings and one row per
    job with what it used this week, its cap and its unit. Numbers and fixed words only."""
    try:
        conf = config.host_conf() if conf is None else conf
    except Exception:
        conf = {}
    is_on = on(conf)
    jobs = [{"job": job, "used": used(job, now, p), "cap": cap(job, conf), "unit": UNITS[job]} for job in CAPS]
    return {"readable": True, "on": is_on, "week": week(now), "settings": settings_state(managed),
            "start_model": START_MODEL if is_on else None, "jobs": jobs}


VIEW_KEYS = {"readable", "on", "week", "settings", "start_model", "jobs"}
JOB_KEYS = {"job", "used", "cap", "unit"}


def _count(value) -> bool:
    return type(value) is int and 0 <= value <= 10 * CAP_MAX


def view_ok(v) -> bool:
    """The shape of the status field `lean` (awb/status_shape.py): the fixed words of view() and numbers, or
    {"readable": False} alone."""
    if v == {"readable": False}:
        return True
    if not isinstance(v, dict) or set(v) != VIEW_KEYS or v["readable"] is not True or type(v["on"]) is not bool:
        return False
    if not isinstance(v["week"], str) or not re.fullmatch(r"\d{4}-W\d{2}", v["week"]):
        return False
    if v["settings"] not in ("installed", "missing", "differs") or v["start_model"] not in (None, START_MODEL):
        return False
    jobs = v["jobs"]
    return isinstance(jobs, list) and len(jobs) <= 10 and all(
        isinstance(j, dict) and set(j) == JOB_KEYS and j["job"] in CAPS and j["unit"] == UNITS[j["job"]]
        and _count(j["used"]) and _count(j["cap"]) for j in jobs)


def status_line(v: dict | None = None) -> str:
    """The one line of `awb owner status`: `lean mode: off` or the switch with the week's counts."""
    try:
        v = view() if v is None else v
    except Exception:
        return "lean mode: unknown"
    if not v.get("on"):
        extra = "" if v.get("settings") == "missing" else \
            "; its client settings file is still there: sudo awb context lean off"
        return "lean mode: off" + extra
    jobs = ", ".join("%s %d of %d %s" % (j["job"], j["used"], j["cap"], j["unit"]) for j in v["jobs"])
    fix = "" if v.get("settings") == "installed" else \
        "; the client settings of lean mode are %s: sudo awb context lean on" % v.get("settings")
    return "lean mode: on, new sessions start on %s; this week: %s%s" % (v.get("start_model"), jobs, fix)


def status_lines(v: dict | None = None) -> list[str]:
    v = view() if v is None else v
    out = [status_line(v), "week %s (UTC), client settings %s (%s)" % (v["week"], v["settings"], MANAGED_FILE)]
    for j in v["jobs"]:
        out.append("  %-11s %9d of %9d %s" % (j["job"], j["used"], j["cap"], j["unit"]))
    if not v["on"]:
        out.append("switch it on with: sudo awb context lean on (docs/lean-mode.md says what changes)")
    return out


WORDS = ("status", "week", "on", "off")


def add_parser(sub) -> None:
    """The subcommand `lean` of `awb context`, so the command list and the check of the texts see it."""
    p = sub.add_parser("lean", help="lean mode for a small subscription: small models, weekly caps of the automatic "
                                    "jobs and short hook texts; status|week show it, on|off switch it (sudo)")
    p.add_argument("word", nargs="?", choices=WORDS, default="status",
                   help="status (default): the switch, the client settings and the week's counts; week: the counts "
                        "per job; on|off: set the line lean of the host file and install or remove the client "
                        "settings (sudo)")
    p.add_argument("--json", action="store_true", help="with week: the counts as one JSON object")


def run(word: str = "status", as_json: bool = False) -> int:
    try:
        if word in ("on", "off"):
            print(switch(word))
        elif word == "week":
            v = view()
            if as_json:
                print(json.dumps(v, indent=2, sort_keys=True))
            else:
                print("\n".join(status_lines(v)[1:]))
        else:
            print("\n".join(status_lines()))
    except LeanError as err:
        print("awb context lean: %s" % err, file=sys.stderr)
        return 2
    return 0
