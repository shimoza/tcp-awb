"""The egress filter of the work user (seal/egress/, D-M16 of presentations/modes/DESIGN.md on the sealed host).

    awb egress status [--json]                    any user: the mode, the load and the counts of the last 24 hours
    sudo awb egress load                          root: resolve the hosts of ALLOW.md, load the table or refresh its
                                                  address sets, record the counters (setup.sh, awb-egress.service and
                                                  its timer every 5 minutes)
    sudo awb egress enforce [--accept CLASS]...   the owner with sudo: refused unless 24 hours of counts allow it
    sudo awb egress count                         the owner with sudo: back to counting
    sudo awb egress --ask-mode count|enforce      the owner with sudo: the verdict of the Ask uid's chain alone
    awb egress allow HOST --project CODE --until DATE --why TEXT
                                                  the owner, no sudo: one host for the work user for a limited
                                                  time (awb/egressgrant.py); allow --list, revoke HOST --project CODE

The table `inet awb_egress` (seal/egress/work-egress.nft) sends every packet of the work user's uid (work_user of
/etc/awb/paths.conf) through a chain of its own; every other uid passes the base chain untouched: the key service,
the vault daemon and the owner run as the owner, the Ask page and the project chat as awb-ask. In that chain
loopback (the resolver, the local services) passes, a new connection on tcp 443 to an address of the allow list (the
host names of seal/egress/ALLOW.md, resolved by root) passes with the conntrack mark MARK_ALLOWED and every other
new connection is counted in the named counter of its class (CLASSES), marked MARK_OTHER and then accepted in the
mode count or refused in the mode enforce. An established connection passes only with MARK_ALLOWED; without it, it
passes uncounted in the mode count and is refused in the mode enforce: a connection opened outside the list in the
mode count and an inbound connection to a listener of the work user never pass in enforce. The switch to enforce
also deletes the conntrack entries marked MARK_OTHER when conntrack is installed (forget).

A second table, `inet awb_egress_ask` (seal/egress/ask-egress.nft), has a base chain of its own that sends the uid of
the Ask user (ask_user of /etc/awb/paths.conf, awb-ask without the line) and no other into the chain ask. The table
of the work user is not touched by it, so the work chain and its jump stay as they were. It is loaded, refreshed and
recorded by `awb egress load` when the host file carries an `ask_mode` line (seal/setup.sh writes it). It has a list of its own (the rows of the set ask of ALLOW.md: the model endpoint
and the price host; an address of the work user's list does not pass in it), lets loopback through (the host's
resolver 127.0.0.53 and so the DNS of the Ask page), counts every other new connection in the counters ask_dns,
ask_web and ask_other and accepts it in the mode count or refuses it in the mode enforce. Its mode is the line
`ask_mode = count|enforce` of the same file (count without the line), set with `sudo awb egress --ask-mode MODE`. The
mode of the work user does not depend on it. The counts of the Ask uid are recorded in history-ask.tsv, are shown as a
block of their own and never stop `enforce` of the work user.

A third table, `inet awb_egress_tf` (seal/egress/tf-egress.nft), sends the uid of the Terraform user (tf_user of the
host file, awb-tf; awb/labtfexec.py) and no other into the chain tf. It is loaded and refreshed by `awb egress load`
only when the host file has the line and the user exists. It has no mode: DNS to loopback and a new connection on tcp
443 to the rows of the set tf of ALLOW.md (the eu-de API hosts, conntrack mark MARK_TF) pass, everything else is
counted in tf_refused and refused. The work user's table counts these hosts as tcp_api, as before.

The mode is the line `egress = count|enforce` of /etc/awb/paths.conf, read from that root file alone and never from
AWB_CONF; without the line it is count. Another word or a second line is no mode: load refuses and the loaded table
stays as it is.

The state lives in /var/lib/awb-egress (root, readable for every user; classes, counts and times, never the address
of a connection): addresses.json (every address a listed host resolved to and when it was last seen, kept 7 days, so
a host that answers with a changing set keeps the addresses it gave of late), history.tsv (one line per load: the
time, the mode and what each class counted since the line before) and status.json (what `awb egress status`, `awb
seal check` and `awb deploy status` show). The counters of nftables count from the load of the table; a load that
replaces the table records them first, so a deploy loses no count. A reboot loses what came after the last load (at
most 5 minutes) and shows as a gap in the history.

`enforce` is refused unless the history covers the last 24 hours in the mode count without a gap of more than 30
minutes and no class counted a connection in that time, but probe (the planted connection of verify.sh to
192.0.2.0/24 and 2001:db8::/32) and the classes the owner names with --accept, because he expects to lose them.
"""
from __future__ import annotations

import argparse
import fcntl
import functools
import hashlib
import ipaddress
import json
import os
import pwd
import re
import secrets
import socket
import subprocess
import stat
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import wait as wait_for
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from awb import config, egressgrant, safefile
from awb import jsonlimit

TABLE = "awb_egress"
MODES = ("count", "enforce")
DEFAULT_MODE = "count"
CLASSES = ("probe", "metadata", "dns", "ntp", "tcp_api", "github", "ssh", "mail", "web", "other_tcp", "other_udp",
           "icmp", "other")
"""The classes of a connection outside the allow list, in the order of the rules of the chain work."""
EXPECTED = frozenset({"probe"})
"""Classes whose counts never stop `enforce`: the planted connection of verify.sh."""
COUNTER_PREFIX = "c_"
"""A named counter of the table is the class with this prefix (c_web): a bare icmp is a keyword of nft."""
ALLOWED = "allowed"
"""The counter of the new connections to the allow list: shown, never a class."""
ASK_CLASSES = ("dns", "web", "other")
"""The classes of a connection of the Ask uid outside its list, in the order of the rules of the chain ask."""
ASK_PREFIX = "ask_"
"""A named counter of the chain ask is ASK_PREFIX and the class (ask_dns) or ASK_PREFIX + ALLOWED."""
ASK_SET = "ask"
ASK_TABLE = "awb_egress_ask"
ASK_TEMPLATE = "ask-egress.nft"
ASK_HISTORY = "history-ask.tsv"
DEFAULT_ASK_USER = "awb-ask"
ASK_NAMES = tuple(ASK_PREFIX + c for c in ASK_CLASSES + (ALLOWED,))
"""The counters of the chain ask as the Ask history and the status name them (ask_dns, ..., ask_allowed)."""
TF_SET = "tf"
TF_TABLE = "awb_egress_tf"
TF_TEMPLATE = "tf-egress.nft"
TF_NAMES = ("tf_allowed", "tf_refused")
MARK_TF = 0xa0b005
"""The conntrack mark of a connection of the Terraform uid its chain accepted (dev ask 2026-12-09-tcp-bqxi-7)."""
WATCH = ("tcp_api", "github")
"""Classes ALLOW.md fills by address: counted, never allowed."""
SETS = ("allow",) + WATCH
STATE_DIR = Path("/var/lib/awb-egress")
SOURCE = Path(__file__).resolve().parents[1] / "seal" / "egress"
TEMPLATE = "work-egress.nft"
ALLOW_FILE = "ALLOW.md"
NFT = "/usr/sbin/nft"
CONNTRACK = "/usr/sbin/conntrack"
MARK_ALLOWED = 0xa0b001
"""The conntrack mark of a connection the allow rules accepted: its established packets pass in both modes."""
MARK_OTHER = 0xa0b002
"""The conntrack mark of a connection of the work user that went through the chain refused."""
MARK_ASK_ALLOWED = 0xa0b003
"""The conntrack mark of a connection of the Ask uid the chain ask accepted from its list."""
MARK_ASK_OTHER = 0xa0b004
"""The conntrack mark of a connection of the Ask uid that went through the chain ask_refused."""
WINDOW = 24 * 3600
MAX_GAP = 30 * 60
STALE = 15 * 60
KEEP_ADDRESSES = 7 * 86400
KEEP_HISTORY = 8 * 86400
RESOLVE_TIMEOUT = 10.0
VERDICTS = {
    "count": "        accept",
    "enforce": "        meta l4proto tcp reject with tcp reset\n        reject with icmpx admin-prohibited",
}

_EGRESS_RE = re.compile(r"^[ \t]*egress[ \t]*=[ \t]*(.*?)[ \t]*$")
_ASK_MODE_RE = re.compile(r"^[ \t]*ask_mode[ \t]*=[ \t]*(.*?)[ \t]*$")
_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
_HOST_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_ROW_RE = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|")
_TIME_FMT = "%Y-%m-%dT%H:%M:%SZ"
_MAX_FILE = 4 * 1024 * 1024
_locks = threading.local()


class EgressError(Exception):
    """Exit 2: nothing was changed by the step that raised it. The message carries no value of the caller."""


class Refused(Exception):
    """Exit 1: `enforce` refused on the counts; the mode stays count."""


@dataclass
class Host:
    """What the commands touch, replaced by the tests."""
    conf: Path | None = None            # None: config.HOST_CONF at call time
    state: Path | None = None           # None: STATE_DIR at call time
    source: Path | None = None          # None: SOURCE at call time
    run: Callable = subprocess.run
    now: Callable = time.time
    resolve: Callable | None = None     # None: _resolve
    geteuid: Callable = os.geteuid
    environ: dict = field(default_factory=lambda: dict(os.environ))
    boot_id: Callable = lambda: _boot_id()    # the id of this boot (the tests set one)
    chown_root: bool = True             # a root write gives the file to root:root (the tests run as a user)
    conntrack: Callable | None = None   # None: _conntrack, the real conntrack as root
    grants: Path | None = None          # None: ~/.config/awb/egress-grants.tsv of the owner of the host file
    grants_uid: int | None = None       # the uid that must own `grants` (None: the current uid)

    @property
    def conf_path(self) -> Path:
        return Path(self.conf if self.conf is not None else config.HOST_CONF)

    @property
    def state_dir(self) -> Path:
        return Path(self.state if self.state is not None else STATE_DIR)

    @property
    def source_dir(self) -> Path:
        return Path(self.source if self.source is not None else SOURCE)


# --------------------------------------------------------------------------- the mode


def _boot_id() -> str:
    return (_read(Path("/proc/sys/kernel/random/boot_id")) or "").strip()


@contextmanager
def _parent(path: Path, *, create: bool = False):
    """Open each directory without following links, then keep the parent pinned for the operation."""
    path = Path(os.path.abspath(path))
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            if create:
                try:
                    os.mkdir(part, 0o755, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, path.name
    finally:
        os.close(fd)


def _regular(fd: int) -> None:
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise OSError("not a private regular file")


def _read(path: Path, *, strict: bool = False) -> str | None:
    try:
        with _parent(path) as (parent, name):
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as fh:
                _regular(fh.fileno())
                raw = fh.read(_MAX_FILE + 1)
                if len(raw) > _MAX_FILE:
                    raise OSError("file too large")
                return raw.decode("utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        if strict:
            raise EgressError("an egress file cannot be read safely") from None
        return None


def _serialized(function):
    """One writer per state directory, including the complete mode change and its rollback."""
    @functools.wraps(function)
    def run(host: Host, *args, **kwargs):
        _require_root(host, "load")
        key = os.path.abspath(host.state_dir)
        held = getattr(_locks, "held", set())
        try:
            if key in held:
                return function(host, *args, **kwargs)
            with _parent(host.state_dir / ".lock", create=True) as (parent, name):
                fd = os.open(name, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600,
                             dir_fd=parent)
                try:
                    _regular(fd)
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        raise EgressError("another egress change is running") from None
                    _locks.held = held | {key}
                    try:
                        return function(host, *args, **kwargs)
                    finally:
                        _locks.held = held
                finally:
                    os.close(fd)
        except (OSError, UnicodeError, subprocess.SubprocessError):
            raise EgressError("an egress file or command could not be accessed safely") from None
    return run


def parse_mode(text: str | None, key: str = "egress") -> tuple[str | None, str]:
    """(mode, note) of the text of a host file: count without a file or without the line; (None, why) for another
    word or a second line. `key` is egress (the work user) or ask_mode (the Ask uid)."""
    pattern = _ASK_MODE_RE if key == "ask_mode" else _EGRESS_RE
    name = "ask_mode" if key == "ask_mode" else "egress"
    if text is None:
        return DEFAULT_MODE, "no host file"
    found = [m.group(1) for m in map(pattern.match, text.splitlines()) if m]
    if not found:
        return DEFAULT_MODE, "no %s line, the default" % name
    if len(found) > 1:
        return None, "two %s lines" % name
    if found[0] not in MODES:
        return None, "an %s line that is neither count nor enforce" % name
    return found[0], ""


def mode(host: Host | None = None) -> str | None:
    """The mode the root host file names (never AWB_CONF): count by default, None when the line is no mode."""
    return parse_mode(_read((host or Host()).conf_path))[0]


def has_line(host: Host | None = None) -> bool:
    """True when the root host file carries an egress line: the seal of this host installed the filter."""
    text = _read((host or Host()).conf_path) or ""
    return any(_EGRESS_RE.match(line) for line in text.splitlines())


def conf_value(text: str, key: str) -> str | None:
    m = re.search(r"(?m)^[ \t]*%s[ \t]*=[ \t]*(\S+)[ \t]*$" % re.escape(key), text)
    return m.group(1) if m else None


def _atomic_write(path: Path, text: str, host: Host, mode_bits: int = 0o644, gid: int = 0) -> None:
    try:
        with _parent(path) as (parent, name):
            try:
                st = os.stat(name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                st = None
            if st is not None and (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1):
                raise EgressError("an egress destination is not a regular file")
            safefile.write_atomic(name, text, dir_fd=parent, mode=mode_bits, create_mode=0o600, chmod=True,
                                  owner=(0, gid) if host.chown_root and host.geteuid() == 0 else None,
                                  temp=lambda _name: ".egress-" + secrets.token_hex(16), fsync_dir=True)
    except OSError:
        raise EgressError("an egress file could not be written safely") from None


def write_mode(host: Host, new: str, key: str = "egress") -> None:
    """Put `egress = NEW` (or `ask_mode = NEW`) into the root host file in place of any such line, atomically; every
    other line stays. Not serialized itself: its commands (enforce, count, the ask mode) hold the lock, and the seal
    rewrites the host file with it as a plain helper."""
    if new not in MODES:
        raise EgressError("the mode is count or enforce")
    pattern = _ASK_MODE_RE if key == "ask_mode" else _EGRESS_RE
    path = host.conf_path
    text = _read(path)
    if text is None:
        raise EgressError("the host file cannot be read: run seal/setup.sh first")
    lines = [line for line in text.splitlines() if not pattern.match(line)]
    lines.append("%s = %s" % ("ask_mode" if key == "ask_mode" else "egress", new))
    # the host file keeps its mode, never a group or other write bit, and its group (640 root:awb since SB1 of the
    # self-build, closed to other users)
    st = path.stat()
    _atomic_write(path, "\n".join(lines) + "\n", host, st.st_mode & 0o755, st.st_gid)


# --------------------------------------------------------------------------- the allow list


@dataclass(frozen=True)
class Entry:
    dest: str       # a host name or a network
    port: str       # "tcp 443" for the allow set, "any" for a watched class
    set: str        # allow, tcp_api or github


def _network(text: str):
    try:
        return ipaddress.ip_network(text, strict=True)
    except ValueError:
        return None


def _rows(text: str) -> list[Entry]:
    """Every machine row of ALLOW.md: a table row whose first three cells are in backticks (destination, `tcp 443`
    or `any`, set). Every other line is prose. A row that names an unknown set, an allowed row on another port or a
    destination that is neither a host name nor a network stops the load."""
    out: list[Entry] = []
    for line in text.splitlines():
        m = _ROW_RE.match(line.strip())
        if not m:
            if re.match(r"^\|\s*`", line.strip()) and line.count("|") >= 4:
                raise EgressError("ALLOW.md: a machine row is malformed")
            continue
        dest, port, kind = m.groups()
        if kind not in SETS + (ASK_SET, TF_SET):
            raise EgressError("ALLOW.md: a row names a set other than %s" % ", ".join(SETS + (ASK_SET, TF_SET)))
        if port not in ("tcp 443", "any") or (kind in ("allow", ASK_SET, TF_SET)) != (port == "tcp 443"):
            raise EgressError("ALLOW.md: an allowed row is tcp 443, a watched row is any")
        if not (_HOST_RE.match(dest) or _network(dest)):
            raise EgressError("ALLOW.md: a row names neither a host name nor a network")
        out.append(Entry(dest, port, kind))
    return out


def read_allow(text: str) -> list[Entry]:
    """The rows of the work user's lists: the allowed rows and the watched rows. The rows of the Ask uid
    (read_ask) are not among them."""
    out = [e for e in _rows(text) if e.set not in (ASK_SET, TF_SET)]
    if not any(e.set == "allow" for e in out):
        raise EgressError("ALLOW.md lists no allowed host")
    return out


def read_ask(text: str) -> list[Entry]:
    """The rows of the set ask: what the Ask uid may reach on tcp 443, a list of its own."""
    return [e for e in _rows(text) if e.set == ASK_SET]


def read_tf(text: str) -> list[Entry]:
    """The rows of the set tf: what the Terraform uid may reach on tcp 443, a list of its own."""
    return [e for e in _rows(text) if e.set == TF_SET]


def _resolve(name: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(name, 443, type=socket.SOCK_STREAM)
    except OSError:
        return []
    return sorted({i[4][0] for i in infos if i[0] in (socket.AF_INET, socket.AF_INET6) and "%" not in i[4][0]})


def resolve_all(names: list[str], resolve: Callable, timeout: float = RESOLVE_TIMEOUT) -> dict[str, list[str] | None]:
    """{name: addresses} for every name, None for a name without an answer within `timeout` (it keeps its cache)."""
    pool = ThreadPoolExecutor(max_workers=8)
    futures = {n: pool.submit(resolve, n) for n in names}
    done, _ = wait_for(list(futures.values()), timeout=timeout)
    pool.shutdown(wait=False, cancel_futures=True)
    out: dict[str, list[str] | None] = {}
    for name, fut in futures.items():
        if fut in done and fut.exception() is None:
            result = fut.result()
            addrs = [a for a in result if _address(a)] if isinstance(result, (list, tuple)) else []
            out[name] = addrs
        else:
            out[name] = None
    return out


def _address(value) -> bool:
    if not isinstance(value, str) or "%" in value:
        return False
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def update_cache(cache: dict, entries: list[Entry], resolve: Callable, now: float) -> tuple[dict, int]:
    """The address cache {host: {address: last seen}} after one round of resolving: a host keeps the addresses it
    gave within KEEP_ADDRESSES, a host no longer listed goes. Returns the cache and the number of hosts without an
    answer this round."""
    hosts = sorted({e.dest for e in entries if _network(e.dest) is None})
    answers = resolve_all(hosts, resolve)
    out: dict[str, dict[str, float]] = {}
    missing = 0
    for h in hosts:
        previous = cache.get(h)
        seen = {a: t for a, t in (previous.items() if isinstance(previous, dict) else [])
                if type(t) in (int, float) and 0 <= t <= now and now - t <= KEEP_ADDRESSES
                and _address(a)}
        got = answers.get(h)
        if not got:
            missing += 1
        for a in got or []:
            seen[a] = now
        out[h] = seen
    return out, missing


def _plain(net) -> str:
    return str(net.network_address) if net.prefixlen == net.max_prefixlen else str(net)


def set_elements(entries: list[Entry], cache: dict) -> dict[str, list[str]]:
    """{set name: elements} for the six sets (allow4, allow6, tcp_api4, ...): addresses and networks, collapsed so
    that no two elements of an interval set overlap."""
    nets: dict[str, list] = {"%s%s" % (s, v): [] for s in SETS for v in "46"}
    for e in entries:
        found = [_network(e.dest)] if _network(e.dest) else [_network(a) for a in (cache.get(e.dest) or {})]
        for n in found:
            if n is not None:
                nets["%s%d" % (e.set, n.version)].append(n)
    return {k: [_plain(n) for n in ipaddress.collapse_addresses(v)] if v else [] for k, v in nets.items()}


# --------------------------------------------------------------------------- the rules


def render_rules(template: str, work_user: str, mode_word: str) -> str:
    """The template with the work user and the verdict of the mode; refused when a placeholder stays."""
    if mode_word not in MODES:
        raise EgressError("the mode is count or enforce")
    if not _USER_RE.fullmatch(work_user or ""):
        raise EgressError("the work user is no user name")
    text = template.replace("@WORK_USER@", work_user).replace("@VERDICT@", VERDICTS[mode_word])
    if re.search(r"@[A-Z_]+@", text):
        raise EgressError("the template keeps a placeholder after rendering")
    return text


def element_lines(elements: dict[str, list[str]]) -> list[str]:
    return ["add element inet %s %s { %s }" % (TABLE, name, ", ".join(values))
            for name, values in sorted(elements.items()) if values]


def render(template: str, work_user: str, mode_word: str, elements: dict[str, list[str]]) -> str:
    """The whole file `nft -f` loads as one transaction: the table, then its addresses."""
    rules = render_rules(template, work_user, mode_word).rstrip("\n")
    return "\n".join([rules] + element_lines(elements)) + "\n"


def render_ask_rules(template: str, ask_user: str, ask_mode: str) -> str:
    """The template of the Ask table with the Ask user and the verdict of its mode; refused when a placeholder
    stays or the name is no user name."""
    if ask_mode not in MODES:
        raise EgressError("the mode is count or enforce")
    if not _USER_RE.fullmatch(ask_user or ""):
        raise EgressError("the Ask user is no user name")
    text = template.replace("@ASK_USER@", ask_user).replace("@ASK_VERDICT@", VERDICTS[ask_mode])
    if re.search(r"@[A-Z_]+@", text):
        raise EgressError("the template of the Ask table keeps a placeholder after rendering")
    return text


def render_tf_rules(template: str, tf_user: str) -> str:
    """The template of the Terraform table with its user; refused when a placeholder stays or the name is no user
    name."""
    if not _USER_RE.fullmatch(tf_user or ""):
        raise EgressError("the Terraform user is no user name")
    text = template.replace("@TF_USER@", tf_user)
    if re.search(r"@[A-Z_]+@", text):
        raise EgressError("the template of the Terraform table keeps a placeholder after rendering")
    return text


def tf_elements(entries: list[Entry], cache: dict) -> dict[str, list[str]]:
    """{"tf4": [...], "tf6": [...]}: the addresses the hosts of the set tf resolved to, collapsed."""
    nets: dict[str, list] = {"tf4": [], "tf6": []}
    for e in entries:
        for n in [_network(a) for a in (cache.get(e.dest) or {})] if _network(e.dest) is None else [_network(e.dest)]:
            if n is not None:
                nets["tf%d" % n.version].append(n)
    return {k: [_plain(n) for n in ipaddress.collapse_addresses(v)] if v else [] for k, v in nets.items()}


def _set_lines(table: str, elements: dict[str, list[str]]) -> list[str]:
    return ["add element inet %s %s { %s }" % (table, name, ", ".join(values))
            for name, values in sorted(elements.items()) if values]


def render_tf(template: str, tf_user: str, elements: dict[str, list[str]]) -> str:
    """The whole file `nft -f` loads for the Terraform table: the table, then its addresses."""
    return "\n".join([render_tf_rules(template, tf_user).rstrip("\n")] + _set_lines(TF_TABLE, elements)) + "\n"


def refresh_tf_text(elements: dict[str, list[str]]) -> str:
    """One transaction that replaces the addresses of the Terraform sets and leaves its rules and counters alone."""
    return "\n".join(["flush set inet %s %s" % (TF_TABLE, name) for name in sorted(elements)]
                      + _set_lines(TF_TABLE, elements)) + "\n"


def ask_elements(entries: list[Entry], cache: dict) -> dict[str, list[str]]:
    """{"ask4": [...], "ask6": [...]}: the addresses the hosts of the set ask resolved to, collapsed."""
    nets: dict[str, list] = {"ask4": [], "ask6": []}
    for e in entries:
        for n in [_network(a) for a in (cache.get(e.dest) or {})] if _network(e.dest) is None else [_network(e.dest)]:
            if n is not None:
                nets["ask%d" % n.version].append(n)
    return {k: [_plain(n) for n in ipaddress.collapse_addresses(v)] if v else [] for k, v in nets.items()}


def render_ask(template: str, ask_user: str, ask_mode: str, elements: dict[str, list[str]]) -> str:
    """The whole file `nft -f` loads for the Ask table: the table, then its addresses."""
    lines = ["add element inet %s %s { %s }" % (ASK_TABLE, name, ", ".join(values))
             for name, values in sorted(elements.items()) if values]
    return "\n".join([render_ask_rules(template, ask_user, ask_mode).rstrip("\n")] + lines) + "\n"


def refresh_ask_text(elements: dict[str, list[str]]) -> str:
    """One transaction that replaces the addresses of the Ask sets and leaves its rules and counters alone."""
    return "\n".join(["flush set inet %s %s" % (ASK_TABLE, name) for name in sorted(elements)]
                      + ["add element inet %s %s { %s }" % (ASK_TABLE, name, ", ".join(values))
                         for name, values in sorted(elements.items()) if values]) + "\n"


def refresh_text(elements: dict[str, list[str]]) -> str:
    """One transaction that replaces the addresses of every set and leaves the rules and the counters alone."""
    return "\n".join(["flush set inet %s %s" % (TABLE, name) for name in sorted(elements)]
                     + element_lines(elements)) + "\n"


# --------------------------------------------------------------------------- nftables


def _nft(host: Host, args: list[str], text: str | None = None) -> subprocess.CompletedProcess:
    try:
        return host.run([NFT] + args, input=text, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        raise EgressError("nft could not be run") from None


def _rule_verdict(rule, table: str, chain: str, current: str | None) -> str | None:
    if not isinstance(rule, dict) or rule.get("table") != table or rule.get("chain") != chain:
        return current
    expr = rule.get("expr")
    if not isinstance(expr, list):
        return current
    return "enforce" if any(isinstance(e, dict) and "reject" in e for e in expr) else (current or "count")


def table_state(host: Host) -> dict | None:
    """{"counters": {name: packets}, "verdict": "count" or "enforce"} of the loaded table, None when there is none."""
    r = _nft(host, ["-j", "list", "table", "inet", TABLE])
    if r.returncode != 0:
        return None
    try:
        data = jsonlimit.loads(r.stdout)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("nftables"), list):
        return None
    counters: dict[str, int] = {}
    verdict = None
    for item in data.get("nftables", []) if isinstance(data, dict) else []:
        c = item.get("counter") if isinstance(item, dict) else None
        if isinstance(c, dict) and c.get("table") == TABLE and _count_value(c.get("packets")) \
                and c.get("name") in tuple(COUNTER_PREFIX + n for n in CLASSES + (ALLOWED,)):
            counters[str(c["name"])[len(COUNTER_PREFIX):]] = c["packets"]
        rule = item.get("rule") if isinstance(item, dict) else None
        verdict = _rule_verdict(rule, TABLE, "refused", verdict)
    return {"counters": counters, "verdict": verdict}


def ask_state(host: Host) -> dict | None:
    """{"counters": {ask_x: packets}, "verdict": ...} of the loaded Ask table, None when there is none."""
    r = _nft(host, ["-j", "list", "table", "inet", ASK_TABLE])
    if r.returncode != 0:
        return None
    try:
        data = jsonlimit.loads(r.stdout)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("nftables"), list):
        return None
    counters: dict[str, int] = {}
    verdict = None
    for item in data.get("nftables", []) if isinstance(data, dict) else []:
        c = item.get("counter") if isinstance(item, dict) else None
        if isinstance(c, dict) and c.get("table") == ASK_TABLE and _count_value(c.get("packets")) \
                and str(c.get("name")) in ASK_NAMES:
            counters[str(c["name"])] = c["packets"]
        rule = item.get("rule") if isinstance(item, dict) else None
        verdict = _rule_verdict(rule, ASK_TABLE, "ask_refused", verdict)
    return {"counters": counters, "verdict": verdict}


def _first_line(text: str) -> str:
    # Diagnostics can quote an entire rule, user name, path or secret. Never relay them.
    return "Operation failed"


def _conntrack(args: list[str]) -> subprocess.CompletedProcess | None:
    """conntrack ARGS; None when it is not installed or this process is not root (a test that fakes the euid)."""
    if os.geteuid() != 0 or not os.access(CONNTRACK, os.X_OK):
        return None
    return subprocess.run([CONNTRACK] + args, capture_output=True, text=True, timeout=60)


def forget(host: Host, mark: int = MARK_OTHER, who: str = "the work user") -> str:
    """Delete the conntrack entries marked MARK_OTHER (the work user's connections outside the list that passed in
    the mode count), for IPv4 and IPv6; with MARK_ASK_OTHER those of the Ask uid. Never raises: without conntrack
    the entries stay until they time out and the chain refuses their packets anyway, since they lack the mark of the
    allow rules. Returns a note for the owner."""
    run = host.conntrack or _conntrack
    deleted = 0
    for family in ("ipv4", "ipv6"):
        try:
            r = run(["-D", "-f", family, "-m", "0x%x" % mark])
        except (OSError, subprocess.SubprocessError):
            r = subprocess.CompletedProcess([], 2, "", "conntrack did not run")
        if r is None:
            return ("conntrack is not available: the connections opened outside the list stay in conntrack until "
                    "they time out and the filter refuses their packets")
        # conntrack prints "N flow entries have been deleted" and exits 1 when none matched
        m = re.search(r"(?<![0-9])([0-9]{1,20}) flow entr", (r.stderr or "") + (r.stdout or ""))
        if r.returncode not in (0, 1) or m is None or not _count_value(int(m.group(1))):
            return ("conntrack failed (%s): the connections opened outside the list stay in conntrack until they "
                    "time out and the filter refuses their packets" % _first_line(r.stderr))
        deleted += int(m.group(1))
    return "conntrack: %d connections of %s outside the list deleted" % (deleted, who)


# --------------------------------------------------------------------------- the state


def _now_text(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime(_TIME_FMT)


def _parse_time(text) -> float | None:
    if not isinstance(text, str):
        return None
    return _parse_time_text(text)


@functools.lru_cache(maxsize=8192)
def _parse_time_text(text: str) -> float | None:
    """strptime of one stamp, kept: every load reads the whole history again and parsed each of its lines anew (one
    test of the enforce rules spent 30 of its 43 seconds here, Q-0013). Eight days at one line per five minutes are
    2304 stamps."""
    try:
        return datetime.strptime(text, _TIME_FMT).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def _read_json(path: Path, *, strict: bool = False) -> dict:
    text = _read(path, strict=strict)
    if text is None:
        return {}
    try:
        data = jsonlimit.loads(text)
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _history_path(host: Host, file: str) -> Path:
    if file not in ("history.tsv", ASK_HISTORY):
        raise EgressError("unknown egress history file")
    return host.state_dir / file


def _count_value(value) -> bool:
    return type(value) is int and 0 <= value <= 2**64 - 1


def read_history(host: Host, file: str = "history.tsv",
                 names: tuple = CLASSES + (ALLOWED,)) -> list[tuple[float, str, dict[str, int]]]:
    """(time, mode, counts) per line of history.tsv (or the Ask history), oldest first; a line that does not parse is
    left out."""
    out = []
    for line in (_read(_history_path(host, file), strict=True) or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        t = _parse_time(parts[0])
        if t is None or parts[1] not in MODES:
            continue
        counts: dict[str, int] = {}
        if parts[2] != "-":
            for pair in parts[2].split(","):
                k, _, v = pair.partition("=")
                if k in names:
                    if not re.fullmatch(r"[0-9]{1,20}", v) or k in counts or not _count_value(int(v)):
                        raise EgressError("the egress history contains an invalid count")
                    counts[k] = int(v)
        out.append((t, parts[1], counts))
    return sorted(out, key=lambda x: x[0])


def _write_history(host: Host, rows: list[tuple[float, str, dict[str, int]]], file: str = "history.tsv") -> None:
    lines = ["%s\t%s\t%s" % (_now_text(t), m, ",".join("%s=%d" % kv for kv in sorted(c.items())) or "-")
             for t, m, c in rows]
    _atomic_write(_history_path(host, file), "\n".join(lines) + ("\n" if lines else ""), host)


def record(host: Host, st: dict, counters: dict[str, int], mode_word: str, now: float,
           names: tuple = CLASSES + (ALLOWED,), file: str = "history.tsv") -> dict[str, int]:
    """Append what each class counted since the last record; a counter below its last value counts from zero (the
    table was loaded again). Returns the counts of the line. `names` and `file` select the Ask history."""
    last = st.get("last") if isinstance(st.get("last"), dict) else {}
    delta: dict[str, int] = {}
    for name in names:
        cur = counters.get(name, 0)
        prev = last.get(name, 0) if isinstance(last.get(name, 0), int) else 0
        d = cur - prev if cur >= prev else cur
        if d > 0:
            delta[name] = d
    st["last"] = {name: counters.get(name, 0) for name in names}
    rows = [r for r in read_history(host, file, names) if now - r[0] <= KEEP_HISTORY]
    rows.append((now, mode_word, delta))
    _write_history(host, rows, file)
    return delta


def window(rows: list[tuple[float, str, dict[str, int]]], now: float, count_since: float | None) -> dict:
    """The last 24 hours of the history: {"covered", "why", "counts", "allowed"}. Covered means: counting since 24
    hours at least, a line at or before the start of the window, no gap of more than MAX_GAP between two lines or
    between the last line and now, every line of the window in the mode count."""
    start = now - WINDOW
    inside = [r for r in rows if r[0] > start]
    counts: dict[str, int] = {}
    allowed = 0
    for _, _, c in inside:
        for k, v in c.items():
            if k == ALLOWED:
                allowed += v
            else:
                counts[k] = counts.get(k, 0) + v
    why = ""
    before = [r for r in rows if r[0] <= start]
    if count_since is None:
        why = "the filter does not count now"
    elif count_since > start:
        why = "counting since %s, less than 24 hours" % _now_text(count_since)
    elif not before:
        why = "the history begins inside the last 24 hours"
    else:
        times = [before[-1][0]] + [r[0] for r in inside] + [now]
        gap = max(b - a for a, b in zip(times, times[1:]))
        if gap > MAX_GAP:
            why = "a gap of %d minutes in the history (the timer did not run or the host was down)" % (gap // 60)
        elif any(m != "count" for _, m, _ in inside):
            why = "the window holds a time in the mode enforce"
    return {"covered": not why, "why": why, "counts": dict(sorted(counts.items())), "allowed": allowed}


def unexpected(counts: dict[str, int], accepted: set[str]) -> dict[str, int]:
    return {k: v for k, v in counts.items() if v and k not in EXPECTED and k not in accepted}


# --------------------------------------------------------------------------- the commands


def _require_root(host: Host, what: str) -> None:
    if host.geteuid() != 0:
        raise EgressError("run it as root: sudo awb egress %s" % what)


def _require_owner(host: Host, text: str, what: str) -> None:
    _require_root(host, what)
    owner = conf_value(text, "owner")
    if not owner or host.environ.get("SUDO_USER") != owner:
        raise EgressError("run it with sudo as the owner of the host file: sudo awb egress %s" % what)


def _work_user(text: str) -> str:
    user = conf_value(text, "work_user")
    owner = conf_value(text, "owner")
    if not user or not _USER_RE.match(user):
        raise EgressError("the host file names no work user")
    if user == owner or user == "root":
        raise EgressError("the work user must be neither the owner nor root")
    try:
        if pwd.getpwnam(user).pw_uid == 0:
            raise EgressError("the work user must not have uid 0")
    except KeyError:
        raise EgressError("the work user of the host file does not exist") from None
    return user


def _ask_user(text: str, work_user: str) -> str:
    """The Ask user of the host file (awb-ask without the line). Its existence is not checked here: nft refuses the
    rules when the user is missing and the table before stays."""
    user = conf_value(text, "ask_user") or DEFAULT_ASK_USER
    if not _USER_RE.match(user):
        raise EgressError("the host file names no valid Ask user")
    if user in (work_user, "root", conf_value(text, "owner")):
        raise EgressError("the Ask user must be neither the work user nor the owner nor root")
    return user


def _tf_user(text: str, work_user: str) -> str | None:
    """The Terraform user of the host file when the line is there and the user exists, else None: the table is
    loaded only then (a missing user would make nft refuse the table)."""
    user = conf_value(text, "tf_user")
    if not user:
        return None
    if not _USER_RE.match(user):
        raise EgressError("the host file names no valid Terraform user")
    if user in (work_user, "root", conf_value(text, "owner"), conf_value(text, "ask_user")):
        raise EgressError("the Terraform user must be neither the work user nor the Ask user nor the owner nor root")
    try:
        if pwd.getpwnam(user).pw_uid == 0:
            raise EgressError("the Terraform user must not have uid 0")
    except KeyError:
        return None
    return user


def tf_state(host: Host) -> dict | None:
    """{"counters": {tf_x: packets}} of the loaded Terraform table, None when there is none."""
    r = _nft(host, ["-j", "list", "table", "inet", TF_TABLE])
    if r.returncode != 0:
        return None
    try:
        data = jsonlimit.loads(r.stdout)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("nftables"), list):
        return None
    counters: dict[str, int] = {}
    for item in data["nftables"]:
        c = item.get("counter") if isinstance(item, dict) else None
        if isinstance(c, dict) and c.get("table") == TF_TABLE and _count_value(c.get("packets")) \
                and str(c.get("name")) in TF_NAMES:
            counters[str(c["name"])] = c["packets"]
    return {"counters": counters}


def _load_tf(host: Host, st: dict, template: str, tf_user: str, entries: list[Entry], cache: dict,
             now: float, force_reload: bool) -> None:
    """Load the Terraform table when its rules changed or refresh its address sets in place; its state goes under
    st["tf"]. The table has no mode and no history: it always refuses what its list does not name."""
    tst = st.get("tf") if isinstance(st.get("tf"), dict) else {}
    digest = hashlib.sha256(render_tf_rules(template, tf_user).encode("utf-8")).hexdigest()
    elements = tf_elements(entries, cache)
    current = tf_state(host)
    if current is not None and not force_reload and tst.get("rules_sha256") == digest:
        r = _nft(host, ["-f", "-"], refresh_tf_text(elements))
        if r.returncode != 0:
            raise EgressError("nft refused the address sets of the Terraform table: %s" % _first_line(r.stderr))
    else:
        path = host.state_dir / TF_TEMPLATE
        _atomic_write(path, render_tf(template, tf_user, elements), host)
        r = _nft(host, ["-f", str(path)])
        if r.returncode != 0:
            st["tf"] = tst
            raise EgressError("nft refused the rules of the Terraform table, the table before stays: %s"
                              % _first_line(r.stderr))
        tst["rules_sha256"] = digest
        tst["loaded_at"] = _now_text(now)
    after = tf_state(host)
    tst["user"] = tf_user
    tst["counters"] = after["counters"] if after is not None else {}
    tst["hosts"] = len({e.dest for e in entries})
    tst["refreshed_at"] = _now_text(now)
    st["tf"] = tst


def has_ask_line(host: Host) -> bool:
    """True when the root host file carries an ask_mode line: the Ask table is part of this host's filter."""
    return any(_ASK_MODE_RE.match(line) for line in (_read(host.conf_path) or "").splitlines())


def ask_counts(rows: list[tuple[float, str, dict[str, int]]], now: float) -> dict[str, int]:
    """What the Ask chain counted in the last 24 hours, by class, with "allowed" for its list."""
    out: dict[str, int] = {}
    for t, _, c in rows:
        if t > now - WINDOW:
            for k, v in c.items():
                out[k[len(ASK_PREFIX):]] = out.get(k[len(ASK_PREFIX):], 0) + v
    return dict(sorted(out.items()))


def _load_ask(host: Host, st: dict, template: str, ask_user: str, ask_mode: str, entries: list[Entry], cache: dict,
              now: float, force_reload: bool) -> None:
    """Load the Ask table when its rules changed (recording the counters of the old one first) or refresh its
    address sets in place, record its counters in the Ask history and keep its state under st["ask"]."""
    ast = st.get("ask") if isinstance(st.get("ask"), dict) else {}
    digest = hashlib.sha256(render_ask_rules(template, ask_user, ask_mode).encode("utf-8")).hexdigest()
    elements = ask_elements(entries, cache)
    current = ask_state(host)
    if current is not None and not force_reload and ast.get("rules_sha256") == digest \
            and current.get("verdict") == ask_mode:
        r = _nft(host, ["-f", "-"], refresh_ask_text(elements))
        if r.returncode != 0:
            raise EgressError("nft refused the address sets of the Ask table: %s" % _first_line(r.stderr))
    else:
        if current is not None:
            record(host, ast, current["counters"], ast.get("mode") if ast.get("mode") in MODES else ask_mode, now,
                   ASK_NAMES, ASK_HISTORY)
        path = host.state_dir / ASK_TEMPLATE
        _atomic_write(path, render_ask(template, ask_user, ask_mode, elements), host)
        r = _nft(host, ["-f", str(path)])
        if r.returncode != 0:
            st["ask"] = ast
            raise EgressError("nft refused the rules of the Ask table, the table before stays: %s"
                              % _first_line(r.stderr))
        ast["last"] = {}
        ast["rules_sha256"] = digest
        ast["loaded_at"] = _now_text(now)
        ast["mode"] = ask_mode
    after = ask_state(host)
    if after is not None:
        record(host, ast, after["counters"], ask_mode, now, ASK_NAMES, ASK_HISTORY)
    ast["refreshed_at"] = _now_text(now)
    ast["window"] = ask_counts(read_history(host, ASK_HISTORY, ASK_NAMES), now)
    st["ask"] = ast


@_serialized
def load(host: Host, *, force_reload: bool = False) -> dict:
    """Resolve, then load the table when its rules changed (recording the counters of the old one first) or refresh
    its address sets in place, record the counters and write status.json. The mode comes from the host file."""
    _require_root(host, "load")
    text = _read(host.conf_path)
    if text is None:
        raise EgressError("the host file cannot be read: run seal/setup.sh first")
    mode_word, why = parse_mode(text)
    if mode_word is None:
        raise EgressError("the host file has %s: the loaded table stays as it is" % why)
    ask_mode, why = parse_mode(text, "ask_mode")
    if ask_mode is None:
        raise EgressError("the host file has %s: the loaded table stays as it is" % why)
    user = _work_user(text)
    with_ask = has_ask_line(host)
    ask_user = _ask_user(text, user) if with_ask else DEFAULT_ASK_USER
    template = _read(host.source_dir / TEMPLATE)
    allow_text = _read(host.source_dir / ALLOW_FILE)
    if template is None or allow_text is None:
        raise EgressError("seal/egress of the installed release cannot be read")
    entries = read_allow(allow_text)
    now = host.now()
    granted, grant_counts = _granted(host, text, {e.dest for e in _rows(allow_text)}, now)
    entries += [Entry(h, "tcp 443", "allow") for h in granted]
    ask_entries = read_ask(allow_text) if with_ask else []
    tf_user = _tf_user(text, user)
    tf_entries = read_tf(allow_text) if tf_user else []
    tf_template = _read(host.source_dir / TF_TEMPLATE) if tf_user else None
    if tf_user and (not tf_entries or tf_template is None):
        raise EgressError("ALLOW.md lists no host for the Terraform user or %s cannot be read" % TF_TEMPLATE)
    ask_template = _read(host.source_dir / ASK_TEMPLATE) if with_ask else None
    if with_ask and (not ask_entries or ask_template is None):
        raise EgressError("ALLOW.md lists no host for the Ask user or %s cannot be read" % ASK_TEMPLATE)
    rules = render_rules(template, user, mode_word)
    digest = hashlib.sha256(rules.encode("utf-8")).hexdigest()
    host.state_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
    st = _read_json(host.state_dir / "status.json", strict=True)
    st["grants"] = grant_counts
    cache, missing = update_cache(_read_json(host.state_dir / "addresses.json", strict=True),
                                  entries + ask_entries + tf_entries, host.resolve or _resolve, now)
    _atomic_write(host.state_dir / "addresses.json", json.dumps(cache, indent=1, sort_keys=True) + "\n", host)
    elements = set_elements(entries, cache)
    current = table_state(host)
    boot = host.boot_id()
    if st.get("boot_id") != boot:
        st.pop("table_lost_at", None)
    # a table missing within the boot of the last load was removed (systemctl restart nftables flushes the ruleset)
    lost = current is None and bool(boot) and bool(st.get("loaded_at")) and st.get("boot_id") == boot
    if current is not None and not force_reload and st.get("rules_sha256") == digest \
            and current.get("verdict") == mode_word:
        r = _nft(host, ["-f", "-"], refresh_text(elements))
        if r.returncode != 0:
            raise EgressError("nft refused the address sets: %s" % _first_line(r.stderr))
        action = "refreshed"
    else:
        if current is not None:
            record(host, st, current["counters"], st.get("mode") if st.get("mode") in MODES else mode_word, now)
        path = host.state_dir / "work-egress.nft"
        _atomic_write(path, render(template, user, mode_word, elements), host)
        r = _nft(host, ["-f", str(path)])
        if r.returncode != 0:
            _save_status(host, st)
            raise EgressError("nft refused the rules, the table before stays: %s" % _first_line(r.stderr))
        st["last"] = {}
        st["loaded_at"] = _now_text(now)
        st["rules_sha256"] = digest
        if lost:
            st["table_lost_at"] = _now_text(now)
        if mode_word == "count" and (st.get("mode") != "count" or not st.get("count_since") or lost):
            st["count_since"] = _now_text(now)
        if mode_word == "enforce":
            st["count_since"] = None
        st["mode"] = mode_word
        action = "loaded"
    after = table_state(host)
    if after is not None:
        record(host, st, after["counters"], mode_word, now)
    if with_ask:
        try:
            _load_ask(host, st, ask_template, ask_user, ask_mode, ask_entries, cache, now, force_reload)
        except EgressError:
            _save_status(host, st)
            raise
    if tf_user:
        try:
            _load_tf(host, st, tf_template, tf_user, tf_entries, cache, now, force_reload)
        except EgressError:
            _save_status(host, st)
            raise
    else:
        st.pop("tf", None)
    st["boot_id"] = boot
    st["refreshed_at"] = _now_text(now)
    st["hosts"] = {"listed": len({e.dest for e in entries + ask_entries + tf_entries if _network(e.dest) is None}),
                   "unanswered": missing}
    st["window"] = window(read_history(host), now, _parse_time(st.get("count_since")))
    _save_status(host, st)
    return {"action": action, "mode": mode_word, "unanswered": missing}


def _granted(host: Host, conf_text: str, listed: set[str], now: float) -> tuple[list[str], dict[str, int]]:
    """The hosts of the owner's active grants (awb egress allow, awb/egressgrant.py) and their counts. A grants
    file that is not safe to trust adds no host and counts as refused; the load goes on with the shared list."""
    if host.grants is not None:
        found = (Path(host.grants), host.grants_uid if host.grants_uid is not None else os.getuid())
    else:
        found = egressgrant.owner_file(conf_value(conf_text, "owner"))
    if found is None:
        return [], {"active": 0, "expired": 0, "left_out": 0}
    try:
        text = egressgrant.read_trusted(*found)
    except egressgrant.GrantError:
        return [], {"active": 0, "expired": 0, "left_out": 0, "refused": 1}
    return egressgrant.active_hosts(text, now, listed)


def _save_status(host: Host, st: dict) -> None:
    _atomic_write(host.state_dir / "status.json", json.dumps(st, indent=1, sort_keys=True) + "\n", host)


@_serialized
def enforce(host: Host, accepted: set[str]) -> str:
    """Switch to enforce when the last 24 hours allow it; refused (Refused) otherwise, the mode stays count."""
    bad = sorted(accepted - set(CLASSES))
    if bad:
        raise EgressError("--accept takes a class: %s" % ", ".join(CLASSES))
    text = _read(host.conf_path)
    if text is None:
        raise EgressError("the host file cannot be read: run seal/setup.sh first")
    _require_owner(host, text, "enforce")
    current, why = parse_mode(text)
    if current is None:
        raise EgressError("the host file has %s: fix it to egress = count first" % why)
    if current == "enforce":
        load(host)
        return "egress: the mode is enforce already; the table is loaded"
    load(host)
    st = _read_json(host.state_dir / "status.json")
    if table_state(host) is None:
        raise Refused("the egress table is not loaded: sudo awb egress load, then read the counts")
    w = window(read_history(host), host.now(), _parse_time(st.get("count_since")))
    if not w["covered"]:
        raise Refused("the counts do not cover the last 24 hours (%s): the mode stays count" % w["why"])
    left = unexpected(w["counts"], accepted)
    if left:
        raise Refused("the last 24 hours counted %s: allow what is needed in seal/egress/ALLOW.md and deploy, or "
                      "name a class you expect to lose with --accept; the mode stays count"
                      % ", ".join("%s %d" % kv for kv in sorted(left.items())))
    write_mode(host, "enforce")
    try:
        load(host)
    except EgressError:
        write_mode(host, "count")
        load(host, force_reload=True)
        raise
    taken = {k: v for k, v in w["counts"].items() if k in accepted}
    note = ("; accepted: %s" % ", ".join("%s %d" % kv for kv in sorted(taken.items()))) if taken else ""
    return ("egress: enforce, every connection of the work user outside the list is refused%s\negress: %s"
            % (note, forget(host)))


def _restore_conf(host: Host, text: str) -> None:
    st = host.conf_path.stat()
    _atomic_write(host.conf_path, text, host, st.st_mode & 0o755, st.st_gid)
    try:
        load(host, force_reload=True)
    except EgressError:
        pass


@_serialized
def count(host: Host) -> str:
    text = _read(host.conf_path)
    if text is None:
        raise EgressError("the host file cannot be read: run seal/setup.sh first")
    _require_owner(host, text, "count")
    write_mode(host, "count")
    try:
        load(host)
    except EgressError:
        _restore_conf(host, text)
        raise
    return "\n".join(["egress: count, nothing is refused; the 24 hours start again now"] + ask_lines(host))


@_serialized
def set_ask_mode(host: Host, new: str) -> str:
    """Put ask_mode NEW into the host file and load: the verdict of the chain ask alone changes, the table of the
    work user and its mode stay. The owner with sudo; no window of counts is asked for. A failed load puts the
    word before back."""
    if new not in MODES:
        raise EgressError("--ask-mode takes count or enforce")
    text = _read(host.conf_path)
    if text is None:
        raise EgressError("the host file cannot be read: run seal/setup.sh first")
    _require_owner(host, text, "--ask-mode %s" % new)
    before, why = parse_mode(text, "ask_mode")
    if before is None:
        raise EgressError("the host file has %s: fix it to ask_mode = count first" % why)
    write_mode(host, new, "ask_mode")
    try:
        load(host)
    except EgressError:
        _restore_conf(host, text)
        raise
    head = ("egress: the Ask uid is refused outside its list now" if new == "enforce"
            else "egress: the Ask uid is counted outside its list, nothing is refused")
    if new == "enforce":
        head += "\negress: " + forget(host, MARK_ASK_OTHER, "the Ask uid")
    return "\n".join([head] + ask_lines(host))


# --------------------------------------------------------------------------- what every user can read


def _public_counts(value, names: tuple) -> dict | None:
    if not isinstance(value, dict):
        return None
    return {k: v for k, v in value.items() if k in names and _count_value(v)}


def _public_time(value) -> str | None:
    parsed = _parse_time(value)
    return _now_text(parsed) if parsed is not None else None


def _public_window(value) -> dict | None:
    if not isinstance(value, dict):
        return None
    why = value.get("why")
    fixed = ("", "the filter does not count now", "the history begins inside the last 24 hours",
             "the window holds a time in the mode enforce")
    valid = isinstance(why, str) and (why in fixed or re.fullmatch(
        r"counting since [0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z, less than 24 hours"
        r"|a gap of [0-9]{1,10} minutes in the history \(the timer did not run or the host was down\)", why))
    return {"covered": value.get("covered") is True and bool(valid),
            "why": why if valid else "invalid history summary",
            "counts": _public_counts(value.get("counts"), CLASSES) or {},
            "allowed": value.get("allowed") if _count_value(value.get("allowed")) else 0}


def status(host: Host | None = None) -> dict:
    """The status file with the mode of the host file and its age: what status_lines and the seal check show."""
    host = host or Host()
    st = _read_json(host.state_dir / "status.json")
    host_mode, why = parse_mode(_read(host.conf_path))
    refreshed = _parse_time(st.get("refreshed_at"))
    ast = st.get("ask") if isinstance(st.get("ask"), dict) else {}
    return {"host_mode": host_mode, "host_why": why, "line": has_line(host),
            "loaded": _public_time(st.get("loaded_at")) is not None,
            "mode": st.get("mode") if st.get("mode") in MODES else None,
            "loaded_at": _public_time(st.get("loaded_at")),
            "refreshed_at": _public_time(st.get("refreshed_at")),
            "table_lost_at": _public_time(st.get("table_lost_at")),
            "stale": refreshed is None or host.now() - refreshed > STALE,
            "window": _public_window(st.get("window")),
            "hosts": _public_counts(st.get("hosts"), ("listed", "unanswered")),
            "ask_line": has_ask_line(host),
            "ask_host_mode": parse_mode(_read(host.conf_path), "ask_mode")[0],
            "ask_mode": ast.get("mode") if ast.get("mode") in MODES else None,
            "ask": _public_counts(ast.get("window"), ASK_CLASSES + (ALLOWED,)),
            "grants": _public_counts(st.get("grants"), ("active", "expired", "left_out", "refused"))}


def ask_lines(host: Host | None = None) -> list[str]:
    """The block of the Ask uid: its mode and what its chain counted in the last 24 hours, apart from the work
    user's lines (status_lines). `awb egress status` and `count` print it after them. Empty while no table is
    loaded."""
    s = status(host)
    if not s["loaded"] or not s["ask_line"]:
        return []
    if s["ask_host_mode"] is None:
        return ["egress ask: the host file has an ask_mode that is neither count nor enforce: "
                "sudo awb egress --ask-mode count sets it right"]
    ask = s["ask"] if isinstance(s["ask"], dict) else {}
    counted = ", ".join("%s %d" % (k, v) for k, v in sorted(ask.items()) if k != ALLOWED and isinstance(v, int) and v)
    lines = ["egress ask: mode %s, last 24 hours: allowed %s; counted outside its list: %s"
             % (s["ask_mode"] or s["ask_host_mode"], ask.get(ALLOWED, 0), counted or "none")]
    if s["ask_mode"] != s["ask_host_mode"]:
        lines.append("egress ask: the host file says %s, the table runs %s: sudo awb egress load"
                     % (s["ask_host_mode"], s["ask_mode"] or "no mode"))
    return lines


def status_lines(host: Host | None = None) -> list[str]:
    s = status(host)
    if s["host_mode"] is None:
        return ["egress: the host file has %s: sudo awb egress count sets it right" % s["host_why"]]
    if not s["loaded"]:
        return ["egress: no filter loaded on this host (mode %s in the host file; seal/setup.sh loads it)"
                % s["host_mode"]]
    lines = ["egress: mode %s, loaded %s, refreshed %s%s" % (
        s["mode"], s["loaded_at"], s["refreshed_at"],
        " (older than 15 minutes: systemctl status awb-egress.timer)" if s["stale"] else "")]
    if s["mode"] != s["host_mode"]:
        lines.append("egress: the host file says %s, the table runs %s: sudo awb egress load" % (s["host_mode"],
                                                                                                s["mode"]))
    if s["table_lost_at"]:
        lines.append("egress: the table was missing at %s within this boot (nftables restarted?) and was loaded "
                     "again; counting restarted" % s["table_lost_at"])
    w = s["window"] or {}
    counts = w.get("counts") if isinstance(w.get("counts"), dict) else {}
    counted = ", ".join("%s %d" % (k, v) for k, v in sorted(counts.items()) if isinstance(v, int) and v)
    lines.append("egress: last 24 hours%s: allowed %s; counted outside the list: %s" % (
        "" if w.get("covered") else " (%s)" % (w.get("why") or "no history yet"),
        w.get("allowed", 0), counted or "none"))
    g = s["grants"] or {}
    if g.get("refused"):
        lines.append("egress: the owner's grants file is not a private file of the owner: no grant is loaded")
    elif g.get("active") or g.get("left_out"):
        lines.append("egress: %d host(s) granted for a limited time%s (awb egress allow --list)"
                     % (g.get("active", 0), ", %d grant line(s) left out" % g["left_out"] if g.get("left_out") else ""))
    return lines


def check(host: Host | None = None) -> tuple[bool, str] | None:
    """For `awb seal check`: None when the host file carries no egress line (the filter is not part of this
    host's seal), else (ok, what): loaded, refreshed within 15 minutes and in the mode of the host file."""
    s = status(host)
    if not s["line"]:
        return None
    ok = s["host_mode"] is not None and s["loaded"] and not s["stale"] and s["mode"] == s["host_mode"]
    return ok, "the egress filter is loaded and refreshed in the mode of the host file (%s)" % (s["host_mode"]
                                                                                               or "no mode")


def _grant_command(args, owner: egressgrant.Owner) -> int:
    """awb egress allow|revoke: the owner's grants (awb/egressgrant.py); exit 1 when the reason fails the name
    check, 2 for every other refusal."""
    try:
        if args.command == "revoke":
            print(egressgrant.revoke(owner, args.host, args.project))
        elif args.list:
            if args.host or args.project or args.until or args.why:
                raise egressgrant.GrantError("--list stands alone: awb egress allow --list")
            print("\n".join(egressgrant.listing(owner)))
        else:
            if not (args.host and args.project and args.why):
                raise egressgrant.GrantError("awb egress allow HOST --project CODE [--until DATE] --owner-word TEXT")
            print(egressgrant.allow(owner, args.host, args.project, args.until, args.why))
        return 0
    except egressgrant.GrantRefused as err:
        print("awb egress: %s" % err, file=sys.stderr)
        return 1
    except egressgrant.GrantError as err:
        print("awb egress: %s" % err, file=sys.stderr)
        return 2
    except OSError:
        print("awb egress: the grants file could not be read or written safely", file=sys.stderr)
        return 2


def main(argv: list[str] | None = None, host: Host | None = None,
         owner: egressgrant.Owner | None = None) -> int:
    from awb.cli import SafeParser

    class EgressParser(SafeParser):
        def error(self, message):
            # argparse's quoting changes with the input. Redacting quoted fragments is insufficient.
            self.print_usage(sys.stderr)
            print("awb egress: invalid arguments", file=sys.stderr)
            raise SystemExit(2)

    host = host or Host()
    ap = EgressParser(prog="awb egress", description="The egress filter of the work user (seal/egress/ALLOW.md).")
    ap.add_argument("--ask-mode", choices=MODES, default=None, metavar="count|enforce",
                    help="the owner with sudo: the verdict of the Ask uid's chain (count refuses nothing)")
    sub = ap.add_subparsers(dest="command", parser_class=EgressParser)
    st = sub.add_parser("status", help="the mode, the load and the counts of the last 24 hours")
    st.add_argument("--json", action="store_true")
    sub.add_parser("load", help="root: resolve the list, load the table or refresh its sets, record the counters")
    en = sub.add_parser("enforce", help="the owner with sudo: refuse every connection outside the list")
    en.add_argument("--accept", nargs="+", default=[], metavar="CLASS", help="a class you expect to lose")
    sub.add_parser("count", help="the owner with sudo: count again, refuse nothing")
    al = sub.add_parser("allow", help="the owner, no sudo: grant one host to the work user for one project and a "
                                      "limited time (awb/egressgrant.py); the desk runs it on your word")
    al.add_argument("host", nargs="?", default=None, metavar="HOST", help="one host name")
    al.add_argument("--project", default=None, metavar="CODE", help="the project that asked (tcp-xxxx)")
    al.add_argument("--until", default=None, metavar="DATE", help="the last day, YYYY-MM-DD, at most 30 days ahead (default: 14 days from today)")
    al.add_argument("--owner-word", "--why", dest="why", default=None, metavar="TEXT",
                    help="your word or the reason, with codes, never a name (--why is the old name of the option)")
    al.add_argument("--list", action="store_true", help="every grant, active or expired")
    rv = sub.add_parser("revoke", help="the owner, no sudo: end a grant before its date")
    rv.add_argument("host", metavar="HOST")
    rv.add_argument("--project", required=True, metavar="CODE")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        if args.ask_mode:
            if args.command:
                raise EgressError("--ask-mode stands alone: sudo awb egress --ask-mode count|enforce")
            print(set_ask_mode(host, args.ask_mode))
            return 0
        if args.command == "status":
            if args.json:
                print(json.dumps(status(host), sort_keys=True))
            else:
                for line in status_lines(host) + ask_lines(host):
                    print(line)
            return 0
        if args.command == "load":
            done = load(host)
            print("egress: %s in the mode %s%s" % (done["action"], done["mode"],
                                                 ", %d hosts without an answer kept their addresses"
                                                 % done["unanswered"] if done["unanswered"] else ""))
            return 0
        if args.command == "enforce":
            print(enforce(host, set(args.accept)))
            return 0
        if args.command == "count":
            print(count(host))
            return 0
        if args.command in ("allow", "revoke"):
            return _grant_command(args, owner or egressgrant.Owner())
    except Refused as err:
        print("awb egress: %s" % err, file=sys.stderr)
        return 1
    except EgressError as err:
        print("awb egress: %s" % err, file=sys.stderr)
        return 2
    ap.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
