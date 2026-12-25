"""Authenticated front door for AWB. No application imports or model credentials."""
# Moved from the web adapters of 2026-10-02 into the repository on 2026-10-04, behaviour unchanged (tests/test_web_*.py).
# The host name of the site is a setting (--domain), so no host of the owner is written into the repository.

import argparse
import base64
import calendar
import fcntl
import hashlib
import hmac
import http.client
import html
import ipaddress
import secrets
import json
import os
import re
import pwd
import socket
import socketserver
import stat
import struct
import sys
import threading
import time
from collections import OrderedDict, deque, namedtuple
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from urllib.parse import urlsplit, parse_qs, urlencode

FONT_DIR = Path('/srv/awb-web/fonts')
FONTS = {'/fonts/InterVariable.woff2': ('InterVariable.woff2', '693b77d4f32ee9b8bfc995589b5fad5e99adf2832738661f5402f9978429a8e3')}
"""The font files the gateway serves itself, by request path: the file in FONT_DIR and its SHA-256 (2026-11-07).
Inter 4.1 of rsms/inter (SIL OFL 1.1, the licence in awb/tcp/web/fonts/). A binary never enters the repository (the
commit gate calls it opaque), so the owner installs it next to the page; a file with another hash is not served."""
MAX_BODY = 16_384
ASK_FORM_BODY = 48 * 1024        # the form of /ask with a mail: awb/tcp/ask.py FORM_BYTES
MAX_UPLOAD = 25 * 1024 * 1024   # one file of the owner page into a project's in/: bucket_layout.MAX_UPLOAD
UPLOAD_PATH = re.compile(r'/api/projects/tcp-[a-z2-7]{4}/materials/upload')
MAX_RESPONSE = 12 * 1024 * 1024
BACKEND_ROUTES = {'/ask'}   # the server-rendered pages; the portal's pages went with it (F1 step 10)


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout=150):
        super().__init__('localhost', timeout=timeout)
        self.socket_path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


LINGER_SECONDS = 1.0
LINGER_BYTES = 1 << 20
LINGER_THREADS = threading.BoundedSemaphore(32)
"""The refused connections that may wait for their peer at once; one more is closed at once, as before."""


def linger(sock, seconds=LINGER_SECONDS, cap=LINGER_BYTES):
    """End our side of a connection and throw away what the peer still sends until it closes, for at most `seconds`
    and `cap` bytes; the caller closes. A plain close while the peer still writes its request (a refusal sent before
    the body was read, a peer of another uid) breaks the peer's send (EPIPE) or resets the connection, and the
    answer is lost with it. Nothing read here is parsed or kept. The twin of awb.handover.end_conn: this file
    imports nothing of the application."""
    try:
        sock.shutdown(socket.SHUT_WR)
    except OSError:
        pass
    deadline = time.monotonic() + seconds
    try:
        while cap > 0:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            sock.settimeout(left)
            chunk = sock.recv(min(cap, 65536))
            if not chunk:
                break
            cap -= len(chunk)
    except OSError:
        pass


def refuse(request):
    """A connection refused before a byte of it is read (verify_request, in the accept loop): the wait of `linger`
    runs in a thread of its own on a copy of the socket, so the loop accepts the next connection at once. The
    server closes its own copy as before; the connection ends when the thread is done."""
    if not LINGER_THREADS.acquire(blocking=False):
        return
    try:
        copy = request.dup()
    except OSError:
        LINGER_THREADS.release()
        return

    def run():
        try:
            linger(copy)
        finally:
            try:
                copy.close()
            except OSError:
                pass
            LINGER_THREADS.release()

    try:
        threading.Thread(target=run, daemon=True, name='awb-linger').start()
    except RuntimeError:
        copy.close()
        LINGER_THREADS.release()


LOGIN_RE = re.compile(r'[a-z][a-z0-9._-]{1,31}')
NOT_A_LOGIN = '(not a login name)'
SERIES = 5                  # failures of one login within SERIES_WINDOW start a wait
SERIES_WINDOW = 15*60
FIRST_WAIT = 15*60          # doubles with each further series, up to MAX_WAIT; a success resets it
MAX_WAIT = 24*3600
SITE_CAP = 30               # failures of the whole site within SITE_WINDOW close every sign-in
SITE_WINDOW = 3600
COOLDOWN_TEXT = 'Too many failed sign-ins. Try again later.'
BUSY_TEXT = 'The sign-in is busy. Try again in a moment.'
LOG_MAX = 2*1024*1024
REFUSED = ('limited', 'cooldown', 'site-cap', 'owner-limited', 'owner-delayed',   # cheap tries, logged counted
           'slots', 'slow')                                                        # a slot refused, a timeout
REFUSED_WINDOW = 60         # one line per address key and result within this many seconds, the rest counted
SEVERAL = '(several logins)'
WAITS_KEPT = 2048           # logins kept in the state file of the waits, the newest first
DEFAULT_ROUNDS = 600_000


class Limiter:
    """The per-login wait and the site-wide cap (F4). Pure: every call gets the time, the log replays into it.
    A sign-in reserves its try (`reserve`) before the pbkdf2 and gives it back (`release`) after it, so parallel
    guesses for one login never pass the series together (finding 11 of the review of 2026-10-10)."""

    def __init__(self):
        self.logins = {}        # key -> {'fails': [t], 'until': t, 'level': n, 'last': t}
        self.site = deque()
        self.pending = {}       # key -> tries of that key in flight (reserved before the pbkdf2)

    def _prune(self, now):
        while self.site and now-self.site[0] >= SITE_WINDOW:
            self.site.popleft()
        for key in [k for k, s in self.logins.items() if now-max(s['until'], s['last']) > MAX_WAIT]:
            del self.logins[key]

    def site_closed_until(self, now):
        self._prune(now)
        return self.site[0]+SITE_WINDOW if len(self.site) >= SITE_CAP else 0

    def waits_until(self, key, now):
        state = self.logins.get(key)
        return state['until'] if state and state['until'] > now else 0

    def refused(self, key, now):
        """'site', 'login' or '' (free to try). A try in flight counts as a failure until it is released."""
        if self.site_closed_until(now) or len(self.site) + sum(self.pending.values()) >= SITE_CAP:
            return 'site'
        if key is None:
            return ''
        if self.waits_until(key, now):
            return 'login'
        state = self.logins.get(key)
        recent = sum(1 for t in state['fails'] if now-t < SERIES_WINDOW and t >= state['until']) if state else 0
        return 'login' if recent + self.pending.get(key, 0) >= SERIES else ''

    def reserve(self, key):
        self.pending[key] = self.pending.get(key, 0) + 1

    def release(self, key):
        left = self.pending.get(key, 0) - 1
        if left > 0:
            self.pending[key] = left
        else:
            self.pending.pop(key, None)

    def failure(self, key, now):
        self.site.append(now)
        if key is None:
            return
        state = self.logins.setdefault(key, {'fails': [], 'until': 0, 'level': 0, 'last': now})
        state['fails'] = [t for t in state['fails'] if now-t < SERIES_WINDOW and t >= state['until']] + [now]
        state['last'] = now
        if len(state['fails']) >= SERIES:
            state['until'] = now + min(FIRST_WAIT * 2**state['level'], MAX_WAIT)
            state['level'] += 1
            state['fails'] = []

    def success(self, key):
        """Forget the login's failures; True when there were any."""
        return self.logins.pop(key, None) is not None

    def snapshot(self, now):
        """The state worth keeping across a restart (finding 13 of the review of 2026-10-10): the last SITE_CAP
        failures of the site and per login its running wait, its level and the failures of its current series, at
        most WAITS_KEPT logins, the running waits first, then the newest."""
        self._prune(now)
        kept = sorted(self.logins.items(), key=lambda kv: (kv[1]['until'] > now, kv[1]['last']), reverse=True)
        return {'version': 1, 'site': list(self.site)[-SITE_CAP:],
                'logins': {k: {'fails': v['fails'][-SERIES:], 'until': v['until'], 'level': v['level'],
                               'last': v['last']} for k, v in kept[:WAITS_KEPT]}}

    def merge(self, data):
        """Take the state a snapshot kept: its site failures, and per login the entry with the later wait."""
        def number(x):
            if isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 <= x < 1e11:
                raise ValueError
            return float(x)
        site = [number(t) for t in data['site']][-SITE_CAP:]
        logins = {}
        for key, v in data['logins'].items():
            if not isinstance(key, str) or len(key) > 100:
                raise ValueError
            logins[key] = {'fails': [number(t) for t in v['fails']][-SERIES:], 'until': number(v['until']),
                           'level': int(number(v['level'])), 'last': number(v['last'])}
        if len(site) >= len(self.site):
            self.site = deque(sorted(site))
        for key, v in list(logins.items())[:WAITS_KEPT]:
            have = self.logins.get(key)
            if have is None or (v['until'], v['level'], v['last']) > (have['until'], have['level'], have['last']):
                self.logins[key] = v

    def cooldowns(self, now):
        self._prune(now)
        return {k: s['until'] for k, s in self.logins.items() if s['until'] > now}


TOTP_STEP = 30
TOTP_DIGITS = 6


def totp_code(secret, step):
    """The RFC 6238 code of a base32 secret for one time step (HMAC-SHA1, 6 digits)."""
    key = base64.b32decode(secret.upper() + '=' * (-len(secret) % 8))
    mac = hmac.new(key, struct.pack('>Q', step), 'sha1').digest()
    offset = mac[-1] & 15
    return '%0*d' % (TOTP_DIGITS, (struct.unpack('>I', mac[offset:offset+4])[0] & 0x7fffffff) % 10**TOTP_DIGITS)


def totp_step(secret, code, now, skew=1):
    """The time step `code` belongs to within one step of skew, or None."""
    if not secret or not isinstance(code, str) or not re.fullmatch(r'\d{%d}' % TOTP_DIGITS, code):
        return None
    current = int(now // TOTP_STEP)
    for step in range(current - skew, current + skew + 1):
        if hmac.compare_digest(totp_code(secret, step), code):
            return step
    return None


class Delays:
    """The delays of the owner host (design section 2 item 4): after each failure of a key its next allowed time
    moves 1, 2, 4 ... 60 seconds ahead; a try before it is answered like a wrong password without a pbkdf2, is not
    counted and does not move the time. Never a hard lock. sign_in_owner keys a delay on the name and the address
    key, so a stranger delays only his own address (finding 4 of the review of 2026-10-10), and keeps one more per
    name that only a wrong code after the right password starts. The times live in a fixed array indexed by a keyed
    hash, so a flood of junk keys cannot evict a real one (it can at worst share a cell and delay it, never longer
    than 60 seconds)."""
    CELLS = 65536
    MAX = 60

    def __init__(self):
        self.key = secrets.token_bytes(32)
        self.until = [0.0] * self.CELLS
        self.level = [0] * self.CELLS

    def cell(self, name):
        return int.from_bytes(hmac.new(self.key, name.encode('utf-8', 'replace'), 'sha256').digest()[:4], 'big') % self.CELLS

    def waiting(self, name, now):
        return self.until[self.cell(name)] > now

    def failure(self, name, now):
        i = self.cell(name)
        self.until[i] = now + min(2 ** self.level[i], self.MAX)
        self.level[i] = min(self.level[i] + 1, 6)

    def success(self, name):
        i = self.cell(name)
        self.until[i], self.level[i] = 0.0, 0


def log_time(t):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(t))


def read_log(path, since, counted=False):
    """The entries (time, login, result) of the sign-in log and its rotated copy at or after `since`, oldest first;
    with `counted` (time, login, result, tries), where a counted line of refused tries stands for its count."""
    out = []
    for name in (str(path)+'.1', str(path)):
        try:
            lines = Path(name).read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                entry = json.loads(line)
                t = calendar.timegm(time.strptime(entry['time'], '%Y-%m-%dT%H:%M:%SZ'))
                login, result = str(entry['login']), str(entry['result'])
                tries = int(entry.get('count', 1))
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if t >= since:
                out.append((t, login, result, max(tries, 1)) if counted else (t, login, result))
    out.sort(key=lambda e: e[0])
    return out


def load_waits(path, limiter):
    """Merge the state file of the waits into `limiter`; a missing or broken file adds nothing."""
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if data.get('version') != 1:
            raise ValueError
        limiter.merge(data)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return limiter


def replay(entries):
    """A Limiter in the state the logged attempts leave it in."""
    limiter = Limiter()
    for t, login, result in entries:
        key = None if login == NOT_A_LOGIN else login
        if result == 'ok':
            limiter.success(key)
        elif result == 'fail':
            limiter.failure(key, t)
    return limiter


# projects: the codes a reader may open (`awb web user projects`); empty means every project, as before the list
Account = namedtuple('Account', 'salt hash rounds level totp generation projects', defaults=((),))
LEVELS = ('reader', 'owner')
PROJECT_CODE = re.compile(r'tcp-[a-z0-9]{4}')
PROJECT_PATH = re.compile(r'/api/projects/(tcp-[a-z0-9]{4})(?:/|$)')     # every route of one project
REPORT_PATHS = ('/api/reports', '/api/reports/item')     # the shared reports of awb/tcp/web/texts.py, for every login
HEALTH_PATHS = ('/api/health',)       # Q-0026: the health strip and Now of both pages, from the console data service
SLOT_WAIT = 3.0             # a sign-in waits this long for a free pbkdf2 slot, then answers busy (never counted)
UNAUTHENTICATED = 64        # requests without a session at once
PER_ADDRESS = 4             # of them per address key; the next answers 429 before a byte of its body is read
UNAUTHENTICATED_TIMEOUT = 5  # seconds for the headers of any request and the body of one without a session
AUTHENTICATED_TIMEOUT = 20   # seconds for the body of a request with a session
SESSIONS_PER_USER = 5
SESSION_TABLE = 128
READER_TTL = 8*3600
OWNER_IDLE = 15*60
OWNER_MAX = 3600
OWNER_TABLE = 8


def address_key(client):
    """The key of the per-address limit: the /64 of an IPv6 address, an IPv4 address whole, anything else as given."""
    try:
        ip = ipaddress.ip_address(client.strip())
    except ValueError:
        return client[:100]
    if ip.version == 6:
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(str(ip) + '/64', strict=False))
    return str(ip)


def parse_cookie(header, name):
    """The value of the first cookie called exactly `name`; a malformed neighbour never hides it (RT-20)."""
    for part in (header or '').split(';'):
        key, sep, value = part.strip().partition('=')
        if sep and key.strip() == name:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] == '"':
                value = value[1:-1]
            return value
    return ''


class Auth:
    """The sign-in. The users file (per login a salt and PBKDF2 digest, a level, a generation and for an owner entry
    a TOTP secret; `awb web user`) is read on every change; while it does not exist the single login of `path`
    works as before, with the per-address limit only."""

    def __init__(self, path, users=None, log=None, clock=time.time):
        self.path = Path(path)
        self.users_path = Path(users) if users else self.path.parent / 'users.json'
        self.log_path = Path(log) if log else None
        self.clock = clock
        self.lock = threading.Lock()
        self.log_lock = threading.Lock()
        self.failures = OrderedDict()
        self.inflight = set()
        self.cache_key = secrets.token_bytes(32)
        self.slots = threading.BoundedSemaphore(4)
        self.unauthenticated = threading.BoundedSemaphore(UNAUTHENTICATED)
        self.holds = {}                 # address key -> its requests without a session in flight (hold)
        self.holds_lock = threading.Lock()
        self.used_csrf = OrderedDict()
        self.sessions = OrderedDict()
        self.owners = {}
        self.stamp = None
        self.users = None
        self.legacy = None
        self.username = None
        if self.path.exists() or not self.users_path.exists():
            data = json.loads(self.path.read_text())
            self.username = data['username']
            self.legacy = {data['username']: Account(bytes.fromhex(data['salt']), bytes.fromhex(data['hash']),
                                                     data['rounds'], 'reader', None, 0)}
        now = clock()
        self.limiter = replay(read_log(self.log_path, now-2*MAX_WAIT)) if self.log_path else Limiter()
        # the waits also live in a small state file next to the log, written on every change, so a flood of the
        # log or its rotation never lets a restart forget one (finding 13 of the review of 2026-10-10)
        self.waits_path = self.log_path.parent / 'waits.json' if self.log_path else None
        self.waits_lock = threading.Lock()
        self.waits_seq = self.waits_written = 0
        if self.waits_path:
            load_waits(self.waits_path, self.limiter)
        self.refused_lines = OrderedDict()      # (address key, result) -> [window start, tries counted, login]
        self.delays = Delays()
        self.owner_slots = threading.BoundedSemaphore(2)
        self.owner_failures = {}
        self.owner_inflight = set()
        self.owner_sessions = OrderedDict()
        self.used_path = self.log_path.parent / 'totp-used.json' if self.log_path else None
        self.used = self.load_used(now)

    def accounts(self):
        """(per-user mode, {login: Account}), the users file read again when it changed. A users file that cannot
        be read lets nobody in."""
        try:
            st = os.stat(self.users_path)
        except FileNotFoundError:
            return False, self.legacy or {}
        except OSError:
            return True, {}
        stamp = (st.st_ino, st.st_mtime_ns, st.st_size)
        with self.lock:
            if stamp == self.stamp:
                return True, self.users
        try:
            data = json.loads(self.users_path.read_text())
            users = {}
            for login, u in data['users'].items():
                level = u.get('level', 'reader')
                projects = u.get('projects') or []
                if not LOGIN_RE.fullmatch(login) or level not in LEVELS:
                    continue
                if not isinstance(projects, list) or not all(isinstance(c, str) and PROJECT_CODE.fullmatch(c)
                                                             for c in projects):
                    continue        # a project list that is not a list of codes: the login stays out, like a bad level
                users[login] = Account(bytes.fromhex(u['salt']), bytes.fromhex(u['hash']), int(u['rounds']), level,
                                       u.get('totp') if level == 'owner' else None, int(u.get('generation', 0)),
                                       tuple(projects))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            print('AWB gateway: the users file cannot be read; nobody signs in', flush=True)
            users = {}
        with self.lock:
            self.stamp, self.users = stamp, users
        return True, users

    def log(self, now, login, result, client=None):
        """One line per attempt. A refused try (REFUSED, no pbkdf2) of an address key writes the first line of its
        window of REFUSED_WINDOW seconds and is counted after that; the count goes out as one line with `count`
        once the window is over, so cheap tries cannot flood the log (finding 13 of the review of 2026-10-10)."""
        if not self.log_path:
            return

        def line(t, name, word, count=None):
            shown = name if name == SEVERAL or LOGIN_RE.fullmatch(name) else NOT_A_LOGIN
            entry = {'time': log_time(t), 'login': shown, 'result': word}
            if count:
                entry['count'] = count
            return json.dumps(entry) + '\n'

        with self.log_lock:
            lines = []
            # every window that is over goes out first, as one line with its count
            for key in [k for k, w in self.refused_lines.items() if now - w[0] >= REFUSED_WINDOW]:
                begun, count, name = self.refused_lines.pop(key)
                if count:
                    lines.append(line(begun, name, key[1], count))
            key = (client, result) if result in REFUSED and client is not None else None
            if key is None:
                lines.append(line(now, login, result))
            elif key in self.refused_lines:
                window = self.refused_lines[key]
                window[1] += 1
                window[2] = login if window[2] in (None, login) else SEVERAL
            else:
                self.refused_lines[key] = [now, 0, None]
                lines.append(line(now, login, result))
                while len(self.refused_lines) > 2048:
                    (_, word), (begun, count, name) = self.refused_lines.popitem(last=False)
                    if count:
                        lines.append(line(begun, name, word, count))
            if not lines:
                return
            try:
                if self.log_path.exists() and self.log_path.stat().st_size > LOG_MAX:
                    os.replace(self.log_path, str(self.log_path)+'.1')
                fd = os.open(self.log_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                with os.fdopen(fd, 'a', encoding='utf-8') as fh:
                    fh.write(''.join(lines))
            except OSError:
                print('AWB gateway: the sign-in log cannot be written', flush=True)

    def save_waits(self, snapshot, seq):
        """Write a snapshot of the limiter to the state file, never an older one over a newer one."""
        if not self.waits_path:
            return
        with self.waits_lock:
            if seq <= self.waits_written:
                return
            tmp = self.waits_path.with_name('.waits.next')
            try:
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                    json.dump(snapshot, fh)
                os.replace(tmp, self.waits_path)
                self.waits_written = seq
            except OSError:
                print('AWB gateway: the waits cannot be written', flush=True)

    def password(self, account, password, rounds=DEFAULT_ROUNDS):
        """The PBKDF2 of one attempt in a slot: True, False, or None when no slot came free within SLOT_WAIT. An
        unknown login runs the same PBKDF2 with `rounds` and is False."""
        if not self.slots.acquire(timeout=SLOT_WAIT):
            return None
        try:
            salt, digest, rounds = (account.salt, account.hash, account.rounds) if account else (
                b'\0'*16, b'\0'*32, rounds)
            computed = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8', 'replace'), salt, rounds)
            return account is not None and hmac.compare_digest(computed, digest)
        finally:
            self.slots.release()

    def sign_in(self, login, password, client):
        """The main host's sign-in: 'ok', 'fail' (wrong password or unknown login, the same answer), 'cooldown'
        (the login waits or the site is closed), 'limited' (this address key failed 8 times within a minute or has
        a sign-in in flight) or 'busy' (no free slot within SLOT_WAIT; not counted). An owner entry is a login like
        any other here, cooldown and site cap included, so its name answers exactly like an unknown one (finding 10
        of the review of 2026-10-10); the owner host has its own sign-in and its own delay (sign_in_owner)."""
        login = login[:100]
        now = self.clock()
        per_user, accounts = self.accounts()
        key = login if LOGIN_RE.fullmatch(login) else 'h:'+hashlib.sha256(login.encode()).hexdigest()[:24]
        client = address_key(client)
        with self.lock:
            recent = [t for t in self.failures.get(client, []) if now-t < 60]
            if len(recent) >= 8 or client in self.inflight:
                result = 'limited'
            elif per_user and self.limiter.refused(key, now):
                result = 'cooldown'
                self.failures[client] = recent + [now]
            else:
                result = ''
                # the failure is counted before the pbkdf2 starts and taken back on a success or a busy slot: for
                # the address key here, for the login by the reservation of the limiter
                self.inflight.add(client)
                if per_user:
                    self.limiter.reserve(key)
                self.failures[client] = recent + [now]
                self.failures.move_to_end(client)
                while len(self.failures) > 2048:
                    self.failures.popitem(last=False)
        if result:
            self.log(now, login, result if result != 'cooldown' else
                     ('site-cap' if self.limiter.site_closed_until(now) else 'cooldown'), client)
            return result
        valid = None
        changed = None
        try:
            account = accounts.get(login)
            valid = self.password(account, password,
                                  next(iter(accounts.values())).rounds if accounts else DEFAULT_ROUNDS)
        finally:
            with self.lock:
                self.inflight.discard(client)
                if per_user:
                    self.limiter.release(key)
                    # the outcome is recorded under the same lock as the release, so no other try sees neither
                    if (valid and self.limiter.success(key)) or valid is False:
                        if valid is False:
                            self.limiter.failure(key, now)
                        self.waits_seq += 1
                        changed = (self.limiter.snapshot(now), self.waits_seq)
        if changed:
            self.save_waits(*changed)
        with self.lock:
            if valid is None or valid:
                kept = self.failures.get(client, [])
                if now in kept:
                    kept.remove(now)
            if valid:
                self.failures.pop(client, None)
        if valid is None:
            self.log(now, login, 'busy')
            return 'busy'
        self.log(now, login, 'ok' if valid else 'fail')
        return 'ok' if valid else 'fail'

    def check(self, header, client):
        """The sign-in from a Basic header: 200, 401 or 429."""
        if not header or len(header) > 1024:
            return 401
        try:
            scheme, encoded = header.split(' ', 1)
            if scheme.lower() != 'basic':
                return 401
            login, password = base64.b64decode(encoded, validate=True).decode('utf-8').split(':', 1)
        except (ValueError, UnicodeError):
            return 401
        return {'ok': 200, 'fail': 401}.get(self.sign_in(login, password, client), 429)

    def hold(self, client):
        """A slot for a request without a session, taken after its headers and before its body: '' when taken,
        'slots' when its address key (address_key) already holds PER_ADDRESS of them (logged counted, one line per
        key and minute, as the refused tries are) or 'busy' when all UNAUTHENTICATED are held. A slow body of one
        address key can thus hold four slots, never the site (n8). release_hold gives the slot back."""
        key = address_key(client)
        with self.holds_lock:
            if self.holds.get(key, 0) >= PER_ADDRESS:
                result = 'slots'
            elif not self.unauthenticated.acquire(blocking=False):
                result = 'busy'
            else:
                self.holds[key] = self.holds.get(key, 0) + 1
                return ''
        if result == 'slots':
            self.log(self.clock(), NOT_A_LOGIN, 'slots', key)
        return result

    def release_hold(self, client):
        key = address_key(client)
        with self.holds_lock:
            left = self.holds.get(key, 0) - 1
            if left > 0:
                self.holds[key] = left
            else:
                self.holds.pop(key, None)
        self.unauthenticated.release()

    def timed_out(self, client):
        """A request whose headers or body did not arrive within its timeout: logged counted by address key, as a
        refused try is, never with a byte of what arrived."""
        self.log(self.clock(), NOT_A_LOGIN, 'slow', address_key(client))

    def status(self):
        """For awb web status: the sign-ins of the last day by result and the waits that hold now."""
        now = self.clock()
        return now, read_log(self.log_path, now-24*3600), self.limiter

    def csrf_token(self):
        payload = str(int(time.time())) + '.' + secrets.token_urlsafe(24)
        return payload + '.' + hmac.new(self.cache_key, payload.encode(), 'sha256').hexdigest()

    def valid_csrf(self, token):
        try:
            stamp, nonce, sig = token.split('.')
            payload = stamp + '.' + nonce
            return 0 <= time.time()-int(stamp) < 600 and hmac.compare_digest(sig, hmac.new(self.cache_key, payload.encode(), 'sha256').hexdigest())
        except (ValueError, TypeError):
            return False

    def use_csrf(self, token):
        """A valid login token, taken once: a second use of the same token is refused (RT2-01)."""
        if not self.valid_csrf(token):
            return False
        now = time.time()
        with self.lock:
            while self.used_csrf and next(iter(self.used_csrf.values())) < now-600:
                self.used_csrf.popitem(last=False)
            if token in self.used_csrf:
                return False
            self.used_csrf[token] = now
            while len(self.used_csrf) > 20000:
                self.used_csrf.popitem(last=False)
        return True

    def new_session(self, login=None):
        """A session token, or None when the table is full. One bound to a login ends when that login is removed,
        gets a new password or a new generation; a login keeps at most SESSIONS_PER_USER, its oldest goes first;
        a full table refuses and never evicts another user's session (RT-19)."""
        token = secrets.token_urlsafe(32)
        key = hashlib.sha256(token.encode()).digest()
        bound = None
        if login is not None:
            account = self.accounts()[1].get(login)
            bound = (login, account.hash if account else b'', account.level if account else 'reader',
                     account.generation if account else 0)
        with self.lock:
            now = time.monotonic()
            self.sessions = OrderedDict((k, v) for k, v in self.sessions.items() if v > now)
            self.owners = {k: v for k, v in self.owners.items() if k in self.sessions}
            if bound:
                mine = [k for k in self.sessions if k in self.owners and self.owners[k][0] == login]
                for old in mine[:max(0, len(mine) - SESSIONS_PER_USER + 1)]:
                    self.sessions.pop(old, None)
                    self.owners.pop(old, None)
            if len(self.sessions) >= SESSION_TABLE:
                return None
            self.sessions[key] = now + READER_TTL
            if bound:
                self.owners[key] = bound
        return token

    def session_user(self, token):
        """(login, level) of a valid session, ('', 'reader') for an unbound one, None when not valid."""
        if not token or len(token) > 100:
            return None
        key = hashlib.sha256(token.encode()).digest()
        with self.lock:
            expires = self.sessions.get(key, 0)
            if expires <= time.monotonic():
                self.sessions.pop(key, None)
                return None
            bound = self.owners.get(key)
        per_user, accounts = self.accounts()
        if bound is None:
            return None if per_user else ('', 'reader')
        account = accounts.get(bound[0])
        if account and hmac.compare_digest(account.hash, bound[1]) and account.generation == bound[3]:
            return bound[0], account.level
        self.revoke_session(token)
        return None

    def session_valid(self, token):
        return self.session_user(token) is not None

    def projects_of(self, login):
        """The codes the login may open, read from the users file as it is now; () for every project (an empty or
        missing list, the single login)."""
        account = self.accounts()[1].get(login) if login else None
        return account.projects if account else ()

    # ------------------------------------------------------------------------------------- the owner level

    def load_used(self, now):
        """{login: [time steps]} of the TOTP codes used and not yet over, kept across a restart."""
        if not self.used_path:
            return {}
        try:
            data = json.loads(self.used_path.read_text())
            current = int(now // TOTP_STEP)
            return {k: [int(s) for s in v if int(s) >= current - 1] for k, v in data.items() if LOGIN_RE.fullmatch(k)}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def use_code(self, login, step, now):
        """Take a TOTP step for `login` once: False when it was used before (also before a restart)."""
        current = int(now // TOTP_STEP)
        with self.lock:
            steps = [s for s in self.used.get(login, []) if s >= current - 1]
            if step in steps:
                return False
            self.used[login] = steps + [step]
            snapshot = json.dumps(self.used)
        if self.used_path:
            try:
                tmp = self.used_path.with_name('.totp-used.next')
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, 'w') as fh:
                    fh.write(snapshot)
                os.replace(tmp, self.used_path)
            except OSError:
                print('AWB gateway: the used codes cannot be written', flush=True)
        return True

    def sign_in_owner(self, login, password, code, client):
        """The owner host's sign-in: an owner entry's password, then a current TOTP code that was not used before.
        'ok', 'fail' (a wrong password, a wrong or used code and a waiting try answer alike), 'limited' (this
        address key failed 8 times within a minute or has a sign-in in flight) or 'busy'. Every failure moves the
        next try of this name from this address key 1 ... 60 seconds ahead, so a stranger's wrong passwords delay
        his own address and never the owner's (finding 4 of the review of 2026-10-10); a wrong code after the right
        password also delays the name from every address, so whoever holds the password guesses at most 60 codes
        an hour (the owner's way out is `awb web user reset`). A try inside a delay costs no pbkdf2 and moves
        nothing; the right password and a current code always pass once the delays of the try are over. The code
        counts only after the password matched. The owner host has its own PBKDF2 slots."""
        login = login[:100]
        now = self.clock()
        per_user, accounts = self.accounts()
        account = accounts.get(login) if per_user else None
        if account is not None and account.level != 'owner':
            account = None
        client = address_key(client)
        name = 'owner:' + login + '\0' + client
        code_name = 'owner-code:' + login
        with self.lock:
            recent = [t for t in self.owner_failures.get(client, []) if now-t < 60]
            if len(recent) >= 8 or client in self.owner_inflight:
                result = 'limited'
            elif self.delays.waiting(name, now) or self.delays.waiting(code_name, now):
                result = 'delayed'
            else:
                result = ''
                self.owner_inflight.add(client)
                self.owner_failures[client] = recent + [now]
                while len(self.owner_failures) > 2048:
                    self.owner_failures.pop(next(iter(self.owner_failures)))
        if result:
            self.log(now, login, 'owner-' + result, client)
            return 'fail' if result == 'delayed' else result
        try:
            if not self.owner_slots.acquire(timeout=SLOT_WAIT):
                valid = None
            else:
                try:
                    salt, digest, rounds = (account.salt, account.hash, account.rounds) if account else (
                        b'\0'*16, b'\0'*32, next(iter(accounts.values())).rounds if accounts else DEFAULT_ROUNDS)
                    computed = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8', 'replace'), salt, rounds)
                    valid = account is not None and hmac.compare_digest(computed, digest)
                finally:
                    self.owner_slots.release()
        finally:
            with self.lock:
                self.owner_inflight.discard(client)
        word = 'owner-ok'
        if valid:
            step = totp_step(account.totp, code, now)
            if step is None or not self.use_code(login, step, now):
                valid, word = False, 'owner-code'
        elif valid is False:
            word = 'owner-fail'
        with self.lock:
            if valid is None or valid:
                kept = self.owner_failures.get(client, [])
                if now in kept:
                    kept.remove(now)
            if valid:
                self.owner_failures.pop(client, None)
                self.delays.success(name)
                self.delays.success(code_name)
            elif valid is False:
                self.delays.failure(name, now)
                if word == 'owner-code':
                    self.delays.failure(code_name, now)
        if valid is None:
            self.log(now, login, 'owner-busy')
            return 'busy'
        self.log(now, login, word)
        return 'ok' if valid else 'fail'

    def new_owner_session(self, login):
        """An owner session: 15 minutes idle and one hour at most; None when the owner table is full."""
        account = self.accounts()[1].get(login)
        if account is None or account.level != 'owner':
            return None
        token = secrets.token_urlsafe(32)
        key = hashlib.sha256(token.encode()).digest()
        with self.lock:
            now = time.monotonic()
            self.owner_sessions = OrderedDict((k, v) for k, v in self.owner_sessions.items()
                                              if now - v['seen'] < OWNER_IDLE and now - v['created'] < OWNER_MAX)
            mine = [k for k, v in self.owner_sessions.items() if v['login'] == login]
            for old in mine[:max(0, len(mine) - SESSIONS_PER_USER + 1)]:
                self.owner_sessions.pop(old, None)
            if len(self.owner_sessions) >= OWNER_TABLE:
                return None
            self.owner_sessions[key] = {'login': login, 'hash': account.hash, 'generation': account.generation,
                                        'created': now, 'seen': now}
        return token

    def owner_session(self, token):
        """The login of a valid owner session (its idle time starts again), else None."""
        if not token or len(token) > 100:
            return None
        key = hashlib.sha256(token.encode()).digest()
        now = time.monotonic()
        with self.lock:
            s = self.owner_sessions.get(key)
            if s is None:
                return None
            if now - s['seen'] >= OWNER_IDLE or now - s['created'] >= OWNER_MAX:
                self.owner_sessions.pop(key, None)
                return None
        account = self.accounts()[1].get(s['login'])
        if account is None or account.level != 'owner' or not hmac.compare_digest(account.hash, s['hash']) \
                or account.generation != s['generation']:
            self.revoke_owner_session(token)
            return None
        with self.lock:
            s['seen'] = now
        return s['login']

    def revoke_owner_session(self, token):
        with self.lock:
            self.owner_sessions.pop(hashlib.sha256((token or '').encode()).digest(), None)

    def owner_csrf(self, token):
        """A CSRF token bound to one owner session, valid for 10 minutes."""
        stamp = str(int(time.time()))
        bound = hashlib.sha256((token or '').encode()).hexdigest()
        return stamp + '.' + hmac.new(self.cache_key, ('owner\0' + bound + '\0' + stamp).encode(), 'sha256').hexdigest()

    def valid_owner_csrf(self, token, value):
        try:
            stamp, sig = value.split('.')
            bound = hashlib.sha256((token or '').encode()).hexdigest()
            expected = hmac.new(self.cache_key, ('owner\0' + bound + '\0' + stamp).encode(), 'sha256').hexdigest()
            return 0 <= time.time() - int(stamp) < 600 and hmac.compare_digest(sig, expected)
        except (ValueError, TypeError, AttributeError):
            return False

    def revoke_session(self, token):
        key = hashlib.sha256(token.encode()).digest()
        with self.lock:
            self.sessions.pop(key, None)
            self.owners.pop(key, None)


OWNER_COOKIE = '__Host-awb-owner'
OWNER_LOGIN_COOKIE = '__Host-awb-owner-login'
OWNER_FAIL_TEXT = 'The username, password or code is incorrect.'
OWNER_ROUTES = (
    # the one table of the owner routes (F1 step 9): method, path, the socket of the server it goes to and whether
    # the query string goes along. owner_actions answers the rows of owner_socket and reads them from here.
    ('GET', '/api/owner/state', 'owner_socket', False),
    ('GET', '/api/owner/ui-runs', 'owner_socket', False),
    ('GET', '/api/owner/intake', 'owner_socket', False),
    ('GET', '/api/owner/items', 'owner_socket', False),
    ('GET', '/api/ui-runs', 'owner_socket', False),
    ('POST', '/api/owner/publish', 'owner_socket', False),
    ('POST', '/api/owner/items/take-default', 'project_socket', False),
    # the review queue of the wipe learning loop (awb/tcp/web/wipe_review.py): the materials service, the owner user;
    # the value of one row goes out on /value alone, with its id in the query string
    ('GET', '/api/owner/wipe-review', 'materials_socket', False),
    ('GET', '/api/owner/wipe-review/value', 'materials_socket', True),
    ('POST', '/api/owner/wipe-review/decide', 'materials_socket', False),
    # the review of the cross-check candidates (awb/tcp/web/crosscheck_review.py): the materials service too; the line
    # of one candidate goes out on /line alone, with its id in the query string
    ('GET', '/api/owner/crosscheck', 'materials_socket', False),
    ('GET', '/api/owner/crosscheck/line', 'materials_socket', True),
    ('POST', '/api/owner/crosscheck/apply', 'materials_socket', False),
    # the held pictures of the intake (awb/tcp/web/picture_review.py): the materials service too; one picture goes out
    # on /item alone, named by code, file id and number in the query string
    ('GET', '/api/owner/pictures', 'materials_socket', False),
    ('GET', '/api/owner/pictures/item', 'materials_socket', True),
    ('POST', '/api/owner/pictures/release', 'materials_socket', False),
    # the open decisions of the build diary (awb/tcp/web/open_decisions.py): the materials service too
    ('GET', '/api/owner/open-decisions', 'materials_socket', False),
    ('POST', '/api/owner/open-decisions/take-default', 'materials_socket', False),
    # the finished reports and letters (awb/tcp/web/texts.py): the materials service too; one text is named by its id
    ('GET', '/api/owner/texts', 'materials_socket', False),
    ('GET', '/api/owner/texts/item', 'materials_socket', True),
    ('GET', '/api/owner/texts/mail', 'materials_socket', True),
    # the review of the drafts of awb docs report (awb/tcp/web/docs_review.py): the materials service too; one draft
    # is named in the query string
    ('GET', '/api/owner/docs-reports', 'materials_socket', False),
    ('GET', '/api/owner/docs-reports/item', 'materials_socket', True),
    ('POST', '/api/owner/docs-reports/act', 'materials_socket', False),
    ('POST', '/api/owner/docs-reports/publish', 'materials_socket', False),
    # the IAM domain names: on the tenant service's owner socket, which answers this uid alone (finding 14)
    ('GET', '/api/owner/tenants', 'owner_tenants_socket', True),
)
OWNER_PATHS = frozenset(path for _, path, _, _ in OWNER_ROUTES)
OWNER_LONG_BODIES = {'/api/owner/docs-reports/act': 65536}
"""The owner POSTs whose JSON may be longer than MAX_BODY: the text of an issue edited in place."""
OWNER_ACTIONS = tuple(path for method, path, sock, _ in OWNER_ROUTES if method == 'GET' and sock == 'owner_socket')
OWNER_ONLY_TEXT = b'{"error":"Owner only."}'
OWNER_POSTS = tuple(path for method, path, sock, _ in OWNER_ROUTES if method == 'POST' and sock == 'owner_socket')


# ----------------------------------------------------------------------- project requests of a reader (2026-12-09)
# A reader cannot create a project: creation and the customer list live on the owner host (T9 step 2). A reader asks
# for one instead. The gateway keeps the requests itself, in its state folder, because it alone knows the login; the
# name and secret check runs in the project creation service (`REQUEST_CHECK`), which reads the register. The owner
# creates the project from a request on the owner host (the same creation as New project) or declines it; a created
# request is also the grant: its code joins the project list of the requesting login (G10).
REQUESTS_NAME = 'project-requests.json'
REQUEST_ID = re.compile(r'R-[a-z2-7]{6}')
REQUEST_KINDS = ('query', 'project')      # projects.PROJECT_KINDS, the kinds of the owner's New project
REQUEST_GOAL_MAX = 500
REQUEST_NOTES_MAX = 1000
REQUEST_REASON_MAX = 200
REQUEST_RATE = 5                # requests of one login within REQUEST_WINDOW
REQUEST_WINDOW = 24*3600
REQUEST_TRIES = 20              # submissions of one login within REQUEST_TRIES_WINDOW, refused ones counted
REQUEST_TRIES_WINDOW = 3600
REQUEST_OPEN_MAX = 10           # open requests of one login
REQUESTS_KEPT = 500             # rows of the file; the oldest decided ones go first
REQUESTS_BYTES = 1 << 20
REQUEST_CHECK = '/internal/text-check'
NAME_FOUND_TEXT = ('The text contains a name, an address or another protected value. Write codes (CUST-XXXX, '
                   'tcp-xxxx), never a customer or person name.')
HIDDEN_VALUE_TEXT = 'The text contains a password, a key or a token. Leave it out.'
REQUEST_TEXT = {'name': NAME_FOUND_TEXT, 'secret': HIDDEN_VALUE_TEXT}
"""What a refusal of the check says, by what the check found (never the value)."""
REQUEST_CHECK_DOWN = 'The name check cannot run right now, so nothing was saved. Try again later.'
REQUEST_LIST_DOWN = 'The request list cannot be read right now.'
REQUEST_PATH = '/api/project-requests'
OWNER_REQUESTS = '/api/owner/project-requests'
FACT_REPORT = '/api/kb/report'          # a reader says that a fact is wrong: create_api.FACT_REPORT, a desk ask
REPORT_TRIES = 10                       # reports of one login within REQUEST_TRIES_WINDOW, refused ones counted
OWNER_REQUEST_POSTS = (OWNER_REQUESTS + '/create', OWNER_REQUESTS + '/decline')


# --------------------------------------------------------------------------- forgotten passwords (2026-12-24)
# There is no mail and no reset by the page: the owner alone sets a password (awb web user reset LOGIN) and hands it
# over himself. The sign-in page only tells him who asked. The file holds known logins alone, so its size is bounded,
# and the answer of the page is the same for a login that does not exist.
FORGOT_NAME = 'forgotten.json'
FORGOT_TRIES = 5                # requests of one address key within FORGOT_WINDOW
FORGOT_SITE = 60                # of the whole site
FORGOT_WINDOW = 3600
FORGOT_DAYS = 14                # an older request left the list
FORGOT_TEXT = ('The owner of this console is asked. When the username exists you get a new password from the owner in '
               'person or by phone, never by mail.')
FORGOT_LIMIT = 'Too many requests. Try again in an hour or call the owner of this console.'


class PasswordRequests:
    """Who asked for a new password: login -> first and last time and count, one row per login. A row is over when the
    password was changed after it (`changed` of the users file), when the login signed in or after FORGOT_DAYS."""

    def __init__(self, path, clock=time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self.lock = threading.Lock()
        self.tries = []             # (time, address key) within FORGOT_WINDOW

    def allowed(self, client):
        now = self.clock()
        with self.lock:
            self.tries = [t for t in self.tries if now - t[0] < FORGOT_WINDOW]
            if len(self.tries) >= FORGOT_SITE or sum(1 for t in self.tries if t[1] == client) >= FORGOT_TRIES:
                return False
            self.tries.append((now, client))
            return True

    def rows(self):
        """login -> {asked, last, count}; an unreadable file is an error of the reader, OSError or ValueError."""
        if self.path is None:
            return {}
        try:
            with open(self.path, 'rb') as fh:
                data = json.loads(fh.read(REQUESTS_BYTES))
        except FileNotFoundError:
            return {}
        rows = data.get('passwords') if isinstance(data, dict) else None
        if not isinstance(rows, dict):
            raise ValueError('no list')
        return {k: v for k, v in rows.items() if LOGIN_RE.fullmatch(k) and isinstance(v, dict)
                and type(v.get('count')) is int and stamp_time(v.get('last'))}

    def write(self, rows):
        tmp = self.path.with_name('.%s.new-%s' % (self.path.name, secrets.token_hex(4)))
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, 'w') as fh:
                json.dump({'version': 1, 'passwords': rows}, fh, indent=1, sort_keys=True)
            os.replace(tmp, self.path)
        finally:
            if tmp.exists():
                tmp.unlink()

    def ask(self, login, auth):
        """Note the request of a known login. An unknown one writes the same file unchanged, so the time of the answer
        tells nothing either."""
        if self.path is None:
            return
        with self.lock:
            try:
                rows = self.rows()
            except (OSError, ValueError):
                rows = {}
            known = set(auth.accounts()[1])
            rows = {k: v for k, v in rows.items() if k in known}
            if login in known:
                now, old = utc_stamp(self.clock()), rows.get(login)
                if old and not self.over(old, changed_stamps(auth).get(login)):
                    rows[login] = {'asked': old.get('asked', now), 'last': now, 'count': min(old['count'] + 1, 999)}
                else:
                    rows[login] = {'asked': now, 'last': now, 'count': 1}
            self.write(rows)

    def done(self, login):
        """The login signed in: it knows its password."""
        if self.path is None:
            return
        with self.lock:
            try:
                rows = self.rows()
                if rows.pop(login, None) is not None:
                    self.write(rows)
            except (OSError, ValueError):
                pass

    def over(self, row, changed):
        return (stamp_time(changed) >= stamp_time(row['last'])
                or self.clock() - stamp_time(row['last']) > FORGOT_DAYS * 86400)

    def open(self, auth):
        """The requests that wait, the oldest first; a request whose login is gone waits for nobody."""
        known, changed = auth.accounts()[1], changed_stamps(auth)
        rows = [dict(row, login=login) for login, row in self.rows().items()
                if login in known and not self.over(row, changed.get(login))]
        return sorted(({'login': r['login'], 'asked': r.get('asked', r['last']), 'last': r['last'],
                        'count': r['count']} for r in rows), key=lambda r: (r['asked'], r['login']))


def changed_stamps(auth):
    """login -> when its password was last set, from the users file; empty without one."""
    try:
        data = json.loads(auth.users_path.read_text())['users']
        return {k: v.get('changed') for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


class RequestRefused(Exception):
    """A request route refused: the HTTP status and a plain reason."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def request_text(value, limit, field, required=False, lines=True):
    """`value` stripped, or a refusal: a string of at most `limit` characters without control characters (a line
    break and a tab only where `lines`)."""
    if value is None and not required:
        return ''
    if not isinstance(value, str):
        raise RequestRefused(400, 'The %s must be text.' % field)
    value = value.strip()
    if required and not value:
        raise RequestRefused(400, 'Enter the %s.' % field)
    if len(value) > limit:
        raise RequestRefused(400, 'The %s is at most %d characters long.' % (field, limit))
    allowed = '\n\t' if lines else ''
    if any((ord(c) < 32 or 0x7f <= ord(c) < 0xa0) and c not in allowed for c in value):
        raise RequestRefused(400, 'The %s has a control character.' % field)
    return value


def request_fields(data):
    """(goal, notes, kind) of a reader's request body, or a refusal. No customer field: a reader never names one."""
    if not isinstance(data, dict) or set(data) - {'goal', 'notes', 'kind'}:
        raise RequestRefused(400, 'A request has a goal, notes and a kind, nothing else.')
    kind = data.get('kind') or 'project'
    if kind not in REQUEST_KINDS:
        raise RequestRefused(400, 'The kind is query or project.')
    return (request_text(data.get('goal'), REQUEST_GOAL_MAX, 'goal', required=True),
            request_text(data.get('notes'), REQUEST_NOTES_MAX, 'notes'), kind)


def utc_stamp(now):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now))


def stamp_time(value):
    """The seconds of a `utc_stamp`; 0 for anything else."""
    try:
        return calendar.timegm(time.strptime(value, '%Y-%m-%dT%H:%M:%SZ'))
    except (TypeError, ValueError):
        return 0


class ProjectRequests:
    """The requests file (`REQUESTS_NAME` in the gateway's state folder): per request its id, the login, the time,
    the goal, the notes, the kind and the state (open, created with its code, declined with an optional reason).
    Written whole and atomically under a lock file, so `awb web requests` (root) and the gateway never write over
    each other; a file root writes gets the owner of its folder, so the gateway reads it again."""

    def __init__(self, path, clock=time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self.lock = threading.Lock()
        self.tries = {}             # login -> [times of its submissions in REQUEST_TRIES_WINDOW]
        self.creating = set()       # ids whose project is being created now

    def locked(self):
        """A context of the thread lock and the lock file next to the requests file."""
        store = self

        class Held:
            def __enter__(self):
                if store.path is None:
                    raise RequestRefused(503, REQUEST_LIST_DOWN)
                store.lock.acquire()
                try:
                    lock = store.path.with_name('.' + store.path.name + '.lock')
                    self.fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
                    store.own(self.fd)
                    fcntl.flock(self.fd, fcntl.LOCK_EX)
                except BaseException:
                    store.lock.release()
                    raise
                return self

            def __exit__(self, *exc):
                try:
                    os.close(self.fd)
                finally:
                    store.lock.release()
        return Held()

    def own(self, fd):
        """Give a file root made to the owner of the folder (the gateway's user)."""
        if os.geteuid() == 0:
            st = os.stat(self.path.parent)
            os.fchown(fd, st.st_uid, st.st_gid)

    def rows(self):
        """Every request, oldest first; a refusal when the file cannot be read."""
        if self.path is None:
            raise RequestRefused(503, REQUEST_LIST_DOWN)
        try:
            with open(self.path, 'rb') as fh:
                raw = fh.read(REQUESTS_BYTES + 1)
        except FileNotFoundError:
            return []
        except OSError:
            raise RequestRefused(503, REQUEST_LIST_DOWN) from None
        try:
            if len(raw) > REQUESTS_BYTES:
                raise ValueError
            rows = json.loads(raw)['requests']
            if not isinstance(rows, list):
                raise ValueError
        except (ValueError, KeyError, TypeError, UnicodeError):
            raise RequestRefused(503, REQUEST_LIST_DOWN) from None
        return [r for r in rows if isinstance(r, dict) and REQUEST_ID.fullmatch(str(r.get('id', '')))
                and LOGIN_RE.fullmatch(str(r.get('login', '')))]

    def write(self, rows):
        if len(rows) > REQUESTS_KEPT:
            decided = [r for r in rows if r.get('state') != 'open']
            drop = {id(r) for r in decided[:len(rows) - REQUESTS_KEPT]}
            rows = [r for r in rows if id(r) not in drop]
        data = (json.dumps({'version': 1, 'requests': rows}, indent=1, sort_keys=True) + '\n').encode()
        if len(rows) > REQUESTS_KEPT or len(data) > REQUESTS_BYTES:
            raise RequestRefused(503, 'The request list is full. Ask the owner to decide the open requests.')
        tmp = self.path.with_name('.%s.new-%s' % (self.path.name, secrets.token_hex(4)))
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, 'wb') as fh:
                fh.write(data)
                fh.flush()
                self.own(fh.fileno())
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
        finally:
            if tmp.exists():
                tmp.unlink()
        try:
            dfd = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass

    def attempt(self, login, limit=REQUEST_TRIES):
        """Count one submission of `login`; a refusal past `limit` within the window (refused ones count, so
        the check cannot be probed without end)."""
        now = self.clock()
        with self.lock:
            times = [t for t in self.tries.get(login, []) if now - t < REQUEST_TRIES_WINDOW]
            if len(times) >= limit:
                self.tries[login] = times
                raise RequestRefused(429, 'Too many tries. Try again in an hour.')
            self.tries[login] = times + [now]
            if len(self.tries) > 4096:
                self.tries.pop(next(iter(self.tries)))

    def add(self, login, goal, notes, kind):
        now = self.clock()
        with self.locked():
            rows = self.rows()
            mine = [r for r in rows if r['login'] == login]
            if sum(1 for r in mine if r.get('state') == 'open') >= REQUEST_OPEN_MAX:
                raise RequestRefused(429, 'You have %d open requests. Wait until the owner decides them.'
                                     % REQUEST_OPEN_MAX)
            recent = [r for r in mine if now - stamp_time(r.get('created')) < REQUEST_WINDOW]
            if len(recent) >= REQUEST_RATE:
                raise RequestRefused(429, 'At most %d requests a day. Try again tomorrow.' % REQUEST_RATE)
            used = {r['id'] for r in rows}
            while True:
                ident = 'R-' + ''.join(secrets.choice('abcdefghijklmnopqrstuvwxyz234567') for _ in range(6))
                if ident not in used:
                    break
            row = {'id': ident, 'login': login, 'created': utc_stamp(now), 'goal': goal, 'notes': notes,
                   'kind': kind, 'state': 'open'}
            self.write(rows + [row])
        return row

    def mine(self, login):
        return [r for r in reversed(self.rows()) if r['login'] == login]

    def get(self, ident):
        row = next((r for r in self.rows() if r['id'] == ident), None) if REQUEST_ID.fullmatch(ident or '') else None
        if row is None:
            raise RequestRefused(404, 'No such request.')
        return row

    def begin(self, ident):
        """The open request `ident`, marked as being created; a refusal when it is decided or created right now."""
        with self.lock:
            if ident in self.creating:
                raise RequestRefused(409, 'This request is being created right now.')
            row = self.get(ident)
            if row.get('state') != 'open':
                raise RequestRefused(409, 'This request is decided already.')
            self.creating.add(ident)
        return row

    def end(self, ident):
        with self.lock:
            self.creating.discard(ident)

    def decide(self, ident, state, code=None, reason=''):
        """Set an open request to created (with its code) or declined (with a reason)."""
        with self.locked():
            rows = self.rows()
            row = next((r for r in rows if r['id'] == ident), None)
            if row is None:
                raise RequestRefused(404, 'No such request.')
            if row.get('state') != 'open':
                raise RequestRefused(409, 'This request is decided already.')
            row.update({'state': state, 'decided': utc_stamp(self.clock())})
            if code:
                row['code'] = code
            if reason:
                row['reason'] = reason
            self.write(rows)
        return row

    def granted(self, login):
        """The codes created from the requests of `login`: they join its project list."""
        try:
            return tuple(r['code'] for r in self.rows() if r['login'] == login and r.get('state') == 'created'
                         and PROJECT_CODE.fullmatch(str(r.get('code', ''))))
        except RequestRefused:
            return ()


def request_view(row, owner=False):
    """A request as the pages show it: the login only for the owner."""
    keys = ('id', 'created', 'goal', 'notes', 'kind', 'state', 'code', 'reason', 'decided') + (('login',) if owner else ())
    return {k: row[k] for k in keys if k in row}


# ---------------------------------------------------------------- a reader limited to some projects (G10, C2)
# What is not of his projects is cut from a list, by an allow list of keys at every level that is not a project of his
# own: a new key of an answer is hidden from him until someone allows it here (security review 2026-12-22, C2).

LIST_KEYS = ("source", "fetched_at")
BOARD_KEYS = ("source", "generated_at", "view", "platform")
TENANTS_KEYS = ("collected_at", "timestamp", "refreshing", "stale", "error", "refresh_interval_seconds")
TENANT_KEYS = ("alias", "name", "old_alias", "domain_digits", "domain_status", "regions", "collected_at", "status",
               "project_grants")
RESOURCE_KEYS = ("handle", "kind", "region", "state", "size", "amount", "project", "project_source", "expiry",
                 "created")
COVERAGE_KEYS = ("region", "kind", "status", "error")
PARKED_KEYS = ("code", "kind", "customer", "reason", "since", "board_redacted")
STEP_KEYS = ("about", "who", "what")
SCOPE_NOTE = "Only the resources of your projects. Everything else of the tenant is not counted here."
COVERAGE_NOTE = "Coverage: ECS servers, EVS disks, elastic IPs, VPCs and private images."


def limited_pick(row: dict, keys) -> dict:
    return {k: row[k] for k in keys if k in row}


def limited_rows(answer: dict, key: str) -> list[dict]:
    rows = answer.get(key)
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("no rows")
    return rows


def limited_projects(answer: dict, codes: frozenset) -> dict:
    return {**limited_pick(answer, LIST_KEYS), "projects": [r for r in limited_rows(answer, "projects") if r.get("code") in codes]}


def limited_board(answer: dict, codes: frozenset) -> dict:
    """The board of his projects: the summary counts them alone. No build line: it is about no project."""
    rows = [r for r in limited_rows(answer, "projects") if r.get("code") in codes]
    status = [r.get("status") if isinstance(r.get("status"), dict) else {} for r in rows]
    out = {**limited_pick(answer, BOARD_KEYS), "limited": True, "build": "", "projects": rows,
           "summary": {"projects": len(rows),
                       "current": sum(1 for s in status if s.get("summary") and s.get("behind") == 0),
                       "lagging": sum(1 for s in status if s.get("behind")),
                       "without_status": sum(1 for s in status if not s.get("summary"))}}
    for key, name, keys in (("parked", "code", PARKED_KEYS), ("steps", "about", STEP_KEYS)):
        if key in answer:
            out[key] = [limited_pick(r, keys) for r in limited_rows(answer, key) if r.get(name) in codes]
    return out


def limited_counts(resources: list[dict], coverage: list[dict]) -> dict:
    """The counts of awb/tcp/web/tenant_api.py over his resources; null where a listing is not complete."""
    def count(kind, test=lambda r: True):
        listed = [c for c in coverage if c.get("kind") == kind]
        if not listed or any(c.get("status") != "complete" for c in listed):
            return None
        return sum(1 for r in resources if r.get("kind") == kind and test(r))

    def state(r):
        return str(r.get("state") or "").upper()

    out = {kind: count(kind) for kind in dict.fromkeys(c.get("kind") for c in coverage)}
    out.update(running=count("ecs", lambda r: state(r) == "ACTIVE"), stopped=count("ecs", lambda r: state(r) == "SHUTOFF"),
               attached_disks=count("evs", lambda r: state(r) == "IN-USE"))
    sizes = [r.get("amount") for r in resources if r.get("kind") == "evs"]
    out["disk_gib"] = sum(sizes) if out.get("evs") is not None and None not in sizes else None
    return out


def limited_tenants(answer: dict, codes: frozenset) -> dict:
    """The tenants that carry a resource of his projects, with these resources alone. No cost: the estimate names
    every project."""
    out = []
    for t in limited_rows(answer, "tenants"):
        mine = [limited_pick(r, RESOURCE_KEYS) for r in limited_rows(t, "resources") if r.get("project") in codes]
        if not mine:
            continue
        coverage = [{**limited_pick(c, COVERAGE_KEYS),
                     "count": sum(1 for r in mine if (r.get("kind"), r.get("region")) == (c.get("kind"), c.get("region")))
                     if c.get("status") == "complete" else None} for c in limited_rows(t, "coverage")]
        out.append({**limited_pick(t, TENANT_KEYS), "scope": "projects", "scope_label": SCOPE_NOTE,
                    "ownership_verified": False, "coverage": coverage, "resources": mine, "errors": [], "shared": [],
                    "counts": limited_counts(mine, coverage)})
    return {**limited_pick(answer, TENANTS_KEYS), "limited": True, "tenants": out, "registered_count": len(out),
            "scope_note": SCOPE_NOTE, "coverage_note": COVERAGE_NOTE, "cost": None}


LIMITED_VIEWS = {"/api/projects": limited_projects, "/api/board": limited_board, "/api/tenants": limited_tenants}
PROJECT_LISTS = tuple(LIMITED_VIEWS)     # the lists the gateway cuts for him


def restrict(answer, only, path):
    """The JSON answer of `path` as bytes for a reader limited to the codes in `only`: LIMITED_VIEWS cuts it by an
    allow list of keys. As it is when `only` is empty."""
    if only:
        answer = LIMITED_VIEWS[path](answer, frozenset(only))
    return json.dumps(answer).encode()


def owner_route_of(method, path):
    """(socket attribute, query goes along) of an owner route; None for any other. A HEAD is the GET."""
    method = 'GET' if method == 'HEAD' else method
    for m, p, sock, query in OWNER_ROUTES:
        if (m, p) == (method, path):
            return sock, query
    return None


def is_moved(path, method):
    """The routes that show or take customer data or create something: on the owner host only (T9 step 2)."""
    return (path == '/api/customers' or (path == '/api/projects' and method == 'POST')
            or bool(re.fullmatch(r'/api/(?:customer|project)-operations/[a-f0-9]{32}', path))
            or bool(re.fullmatch(r'/api/projects/tcp-[a-z2-7]{4}/materials(?:/(?:sources|imports|upload|M-[A-Z]{24}))?', path)))


def document_csp(data):
    text = data.decode('utf-8')
    def hashes(tag):
        return ' '.join("'sha256-"+base64.b64encode(hashlib.sha256(x.encode()).digest()).decode()+"'" for x in re.findall(r'<'+tag+r'\b[^>]*>(.*?)</'+tag+r'>', text, re.S | re.I))
    return "default-src 'none'; script-src " + (hashes('script') or "'none'") + "; style-src 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"


def sign_out_page():
    """The question before a sign-out, in the look of the sign-in page."""
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            'initial-scale=1"><title>Sign out - AWB</title><style>:root{color-scheme:dark;--bg:#0b0c0e;--box:#111315;'
            '--line:#2e3237;--ink:#e8e9eb;--accent:#f0b167;--on:#1f1407}@media(prefers-color-scheme:light){:root{'
            'color-scheme:light;--bg:#f6f7f9;--box:#fff;--line:#dfe2e8;--ink:#1a1d22;--accent:#cf006a;--on:#fff}}'
            '*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;'
            'background:var(--bg);color:var(--ink);font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,'
            'sans-serif}main{width:100%;max-width:380px;background:var(--box);border:1px solid var(--line);'
            'border-radius:12px;padding:30px}h1{font-size:20px;margin:0 0 20px}button{width:100%;min-height:44px;border:0;'
            'border-radius:7px;background:var(--accent);color:var(--on);font:inherit;font-weight:600;cursor:pointer}'
            'a{display:block;margin-top:18px;color:var(--ink)}</style></head><body><main><h1>Sign out of AWB?</h1>'
            '<form method="post" action="/logout"><button>Sign out</button></form><a href="/">Return to workspace</a>'
            '</main></body></html>').encode()


class DeadlineReader:
    """The read side of a connection with one monotonic deadline for all reads together: a client that sends a byte
    every few seconds cannot keep the thread past it (K17). `restart` starts a new deadline (the body of a request
    with a session)."""

    def __init__(self, conn, seconds):
        self.conn = conn
        self.buffer = b''
        self.restart(seconds)

    def restart(self, seconds):
        self.seconds = seconds
        self.deadline = time.monotonic() + seconds

    def fill(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise socket.timeout('timed out')
        self.conn.settimeout(remaining)
        try:
            chunk = self.conn.recv(65536)
        finally:
            self.conn.settimeout(self.seconds)   # the writes keep the wait of the connection
        self.buffer += chunk
        return bool(chunk)

    def read(self, size=-1):
        while (size < 0 or len(self.buffer) < size) and self.fill():
            pass
        if size < 0:
            size = len(self.buffer)
        out, self.buffer = self.buffer[:size], self.buffer[size:]
        return out

    def readline(self, limit=-1):
        while b'\n' not in self.buffer and (limit < 0 or len(self.buffer) < limit) and self.fill():
            pass
        end = self.buffer.find(b'\n') + 1 or len(self.buffer)
        if limit >= 0:
            end = min(end, limit)
        out, self.buffer = self.buffer[:end], self.buffer[end:]
        return out

    def close(self):
        pass


class Gateway(BaseHTTPRequestHandler):
    server_version = 'AWB'
    sys_version = ''
    protocol_version = 'HTTP/1.0'

    def setup(self):
        super().setup()
        # the session is known only after the headers, so every request reads them within the short timeout; a
        # request with a session gets AUTHENTICATED_TIMEOUT for its body in dispatch (n8)
        self.connection.settimeout(UNAUTHENTICATED_TIMEOUT)
        # one deadline for the request line, the headers and the body together, not a wait per read (K17)
        self.rfile = DeadlineReader(self.connection, UNAUTHENTICATED_TIMEOUT)

    def finish(self):
        # every answer ends the connection, some before the body of the request was read (405, 403, 413, 415):
        # the peer finishes its write and reads the answer before the close
        try:
            super().finish()
        finally:
            linger(self.connection)

    def reply(self, status, body=b'', headers=None):
        self.close_connection = True
        self.send_response(status)
        baseline = {
            'Content-Type': 'text/html; charset=utf-8',
            'Cache-Control': 'no-store, private',
            'X-Content-Type-Options': 'nosniff',
            'X-Frame-Options': 'DENY',
            'Referrer-Policy': 'same-origin',
            'Strict-Transport-Security': 'max-age=31536000',
            'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            'Connection': 'close',
        }
        baseline.update(headers or {})
        baseline['Content-Length'] = str(len(body))
        for name, value in baseline.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def cookie(self, name):
        return parse_cookie(self.headers.get('Cookie', ''), name)

    def safe_next(self, value):
        return value if value in BACKEND_ROUTES | {'/'} else '/'

    def login_page(self, next_path='/', error='', status=200, note=''):
        token = self.server.auth.csrf_token()
        next_path = self.safe_next(next_path)
        message = '<p role="alert" class="error">'+html.escape(error)+'</p>' if error else ''
        message += '<p role="status" class="note">'+html.escape(note)+'</p>' if note else ''
        content = ('''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sign in · AWB</title><style>
@font-face{font-family:"Inter AWB";src:url(/fonts/InterVariable.woff2) format("woff2");font-weight:100 900;font-display:swap}:root{--bg:#0b0c0e;--box:#111315;--line:#2e3237;--ink:#e8e9eb;--muted:#a1a5ab;--field:#15171a;--accent:#f0b167;--on:#1f1407;--hover:#f5c385;--err:#f2555a;--errbg:rgba(242,85,90,.1);color-scheme:dark}:root[data-theme=light]{--bg:#f6f7f9;--box:#fff;--line:#dfe2e8;--ink:#1a1d22;--muted:#5f6772;--field:#fff;--accent:#cf006a;--on:#fff;--hover:#af005b;--err:#a82435;--errbg:#f8e7e5;color-scheme:light}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 "Inter AWB",-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;-webkit-font-smoothing:antialiased;min-height:100vh;display:grid;place-items:center;padding:24px}.box{width:100%;max-width:380px;background:var(--box);border:1px solid var(--line);border-radius:12px;padding:30px}.brand{display:inline-grid;place-items:center;width:30px;height:30px;background:var(--accent);color:var(--on);border-radius:7px;font-weight:700;font-size:10px}h1{font-size:20px;margin:18px 0 4px;letter-spacing:-.4px;font-weight:650}.muted{color:var(--muted);font-size:13px;margin:0 0 20px}label{display:block;font-size:12px;color:var(--muted);margin:14px 0 6px}input{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:7px;font:inherit;background:var(--field);color:var(--ink)}button{width:100%;padding:11px;border:0;border-radius:7px;background:var(--accent);color:var(--on);font:600 14px inherit;margin-top:22px;cursor:pointer}button:hover{background:var(--hover)}input:focus-visible,button:focus-visible{outline:2px solid var(--accent);outline-offset:3px}.error{color:var(--err);background:var(--errbg);border-radius:7px;padding:10px 12px;font-size:13px}.foot{margin:20px 0 0;color:var(--muted);font-size:12px}.forgot{margin-top:18px;font-size:13px;color:var(--muted)}.forgot summary{cursor:pointer;color:var(--ink);padding:6px 0}.forgot p{margin:6px 0 0}.second{background:transparent;border:1px solid var(--line);color:var(--ink);margin-top:12px}.second:hover{background:var(--field)}.note{background:var(--field);border:1px solid var(--line);border-radius:7px;padding:10px 12px;font-size:13px;margin:0 0 14px}@media(max-width:700px){input,button{font-size:16px!important;min-height:44px}}a{color:var(--accent)}</style><script>try{if(localStorage.getItem("awb-theme")==="light")document.documentElement.setAttribute("data-theme","light")}catch(e){}</script></head><body><main class="box"><div class="brand">AWB</div><h1>Welcome to your workspace</h1><p class="muted">Sign in to Architect Workbench.</p>''' + message +
            '<form action="/login" method="post"><input type="hidden" name="csrf" value="'+html.escape(token)+'"><input type="hidden" name="next" value="'+html.escape(next_path)+'"><label for="username">Username</label><input id="username" name="username" autocomplete="username" required maxlength="100" autofocus><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required maxlength="200"><button type="submit">Sign in</button></form><details class="forgot"><summary>Forgot your password?</summary><p>Type your username and press the button: the owner of this console sees it and gives you a new password.</p><form action="/login" method="post"><input type="hidden" name="csrf" value="'+html.escape(token)+'"><input type="hidden" name="forgot" value="1"><label for="forgot-username">Username</label><input id="forgot-username" name="username" autocomplete="username" autocapitalize="none" required maxlength="100"><button type="submit" class="second">Ask for a new password</button></form></details><p class="foot">Private access · Your session lasts up to 8 hours.</p></main></body></html>').encode()
        self.reply(status, content, {'Content-Security-Policy': document_csp(content), 'Set-Cookie': '__Host-awb-login='+token+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=600'})

    def read_form(self, origin=None):
        origin = origin or 'https://' + self.server.domain
        if self.headers.get('Origin') != origin or self.headers.get('Sec-Fetch-Site') not in {None, 'same-origin', 'none'}:
            self.reply(403, b'Open this form on the AWB site.\n')
            return None
        lengths = self.headers.get_all('Content-Length', [])
        if self.headers.get('Transfer-Encoding') or len(lengths) != 1:
            self.reply(400, b'A single content length is required.\n')
            return None
        try:
            length = int(lengths[0])
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.reply(413, b'Request is too large.\n')
            return None
        if self.headers.get('Content-Type', '').split(';')[0].lower() != 'application/x-www-form-urlencoded':
            self.reply(415, b'Use the sign-in form.\n')
            return None
        try:
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError()
            return parse_qs(data.decode('utf-8'), max_num_fields=10)
        except socket.timeout:
            self.timed_out()
            return None
        except (OSError, ValueError, UnicodeError):
            self.reply(400, b'Invalid form.\n')
            return None

    def read_body(self, expected_type, limit=MAX_BODY):
        """The body of a POST after the length and type checks, or None when a refusal was sent."""
        lengths = self.headers.get_all('Content-Length', [])
        if self.headers.get('Transfer-Encoding') or len(lengths) != 1:
            self.reply(400, b'A single content length is required.\n')
            return None
        try:
            length = int(lengths[0])
        except ValueError:
            length = -1
        if not 0 <= length <= limit:
            self.reply(413, b'Request is too large.\n')
            return None
        if self.headers.get('Content-Type', '').split(';')[0].lower() != expected_type:
            self.reply(415, b'Use the Ask form.\n')
            return None
        try:
            body = self.rfile.read(length)
        except socket.timeout:
            self.timed_out()
            return None
        except OSError:
            self.reply(408, b'Request timed out.\n')
            return None
        if len(body) != length:
            self.reply(400, b'Incomplete request.\n')
            return None
        return body

    def timed_out(self, reply=True):
        """The body (`reply`: 408) or the headers of a request did not arrive within the timeout of the
        connection: one counted log line for the address key, never a byte of what arrived (n8)."""
        self.refusal = 'slow'
        self.server.auth.timed_out(self.client_key())
        if reply:
            self.reply(408, b'Request timed out.\n')

    def dispatch(self):
        self.refusal, self.level, self.host_label = '', '-', 'main'
        self.user = self.owner_login = self.only = None
        owner_side = bool(self.server.owner_host) and self.headers.get('Host', '').lower() == self.server.owner_host
        if owner_side:
            self.host_label = 'owner'
            session = self.cookie(OWNER_COOKIE)
            self.owner_login = self.server.auth.owner_session(session)
            signed_in = self.owner_login is not None
        else:
            session = self.cookie('__Host-awb-session')
            self.user = self.server.auth.session_user(session)
            signed_in = self.user is not None
        if signed_in:
            self.level = 'owner' if owner_side else self.user[1]
            self.connection.settimeout(AUTHENTICATED_TIMEOUT)
            self.rfile.restart(AUTHENTICATED_TIMEOUT)
            return self.owner_route(session) if owner_side else self.route(session)
        peer = self.client_key()
        refused = self.server.auth.hold(peer)
        if refused:
            # before a byte of the body: the address key holds PER_ADDRESS slots already (429) or the site holds
            # all UNAUTHENTICATED (503); the owner host's own limiter is not touched
            self.refusal = refused
            self.reply(429 if refused == 'slots' else 503, b'The site is busy. Try again in a moment.\n',
                       {'Retry-After': '5'})
            return
        try:
            return self.owner_route(session) if owner_side else self.route(session)
        finally:
            self.server.auth.release_hold(peer)

    def client_key(self):
        """The client address for the limiter: CF-Connecting-IP only on a listener whose one peer is the tunnel's
        user, checked before a byte was read; anywhere else the TCP peer, whatever the header says (finding 12 of
        the review of 2026-10-10: a local client picked a new address key per try)."""
        if isinstance(self.client_address, tuple) and self.client_address:
            fallback = str(self.client_address[0])
        else:
            fallback = 'local'
        if getattr(self.server, 'peer', None) is None or getattr(self, 'headers', None) is None:
            # no headers yet: they did not arrive within the timeout and the peer is all there is
            return fallback[:100]
        return self.headers.get('CF-Connecting-IP', fallback)[:100]

    def first_checks(self):
        """The method and the request target; the path, or None when a refusal was sent."""
        v1 = self.server.v1_marker
        if v1 and self.headers.get('X-AWB-V1') == v1:
            print('v1: CF-Connecting-IP %s' % ('arrived as the client sent it' if self.headers.get('CF-Connecting-IP') == v1
                                               else 'was replaced by the edge'), flush=True)
        if self.command not in {'GET', 'HEAD', 'POST'}:
            self.reply(405, b'Method not allowed.\n', {'Allow': 'GET, HEAD, POST'})
            return None
        url = urlsplit(self.path)
        if url.scheme or url.netloc or self.path.startswith('//'):
            self.reply(400, b'Invalid request target.\n')
            return None
        if url.path == '/favicon.ico':
            self.reply(204)
            return None
        if url.path in FONTS and self.command in {'GET', 'HEAD'}:
            # the one font of the page (Inter, SIL OFL 1.1), public and the same for everybody: served before the
            # login so the sign-in page can use it too; the page's CSP allows a font only from this origin
            name, digest = FONTS[url.path]
            try:
                data = (FONT_DIR / name).read_bytes()
            except OSError:
                data = None
            if data is None or hashlib.sha256(data).hexdigest() != digest:
                self.reply(404, b'Not found.\n')
                return None
            self.reply(200, data, {'Content-Type': 'font/woff2', 'Cache-Control': 'public, max-age=31536000, immutable',
                                   'Content-Security-Policy': "default-src 'none'"})
            return None
        return url

    def route(self, session):
        if self.headers.get('Host', '').lower() != self.server.domain:
            self.reply(400, b'Invalid host.\n')
            return
        url = self.first_checks()
        if url is None:
            return
        path = url.path
        peer = self.client_key()
        authenticated = self.user is not None
        if path == '/login':
            if self.command in {'GET', 'HEAD'}:
                try:
                    query = parse_qs(url.query, max_num_fields=10)
                except ValueError:
                    self.reply(400, b'Invalid query.\n')
                    return
                next_path = self.safe_next((query.get('next') or ['/'])[0])
                if authenticated:
                    self.reply(303, headers={'Location': next_path})
                else:
                    self.login_page(next_path)
                return
            form = self.read_form()
            if form is None:
                return
            csrf = (form.get('csrf') or [''])[0]
            if not csrf or not hmac.compare_digest(csrf.encode(), self.cookie('__Host-awb-login').encode()) or not self.server.auth.use_csrf(csrf):
                self.login_page(error='The sign-in form expired. Please try again.', status=403)
                return
            username = (form.get('username') or [''])[0]
            if (form.get('forgot') or [''])[0] == '1':
                self.forgotten(username.strip().lower(), peer)
                return
            password = (form.get('password') or [''])[0]
            next_path = self.safe_next((form.get('next') or ['/'])[0])
            result = self.server.auth.sign_in(username, password, peer)
            if result != 'ok':
                text = {'fail': 'The username or password is incorrect.', 'cooldown': COOLDOWN_TEXT,
                        'busy': BUSY_TEXT}.get(result, 'Too many attempts. Try again in one minute.')
                if result != 'fail':
                    self.refusal = 'busy' if result == 'busy' else 'limited'
                self.login_page(next_path, text, {'fail': 200, 'busy': 503}.get(result, 429))
                return
            token = self.server.auth.new_session(username)
            if token is None:
                self.refusal = 'busy'
                self.login_page(next_path, 'The workspace has too many open sessions. Try again later.', 503)
                return
            if getattr(self.server, 'passwords', None) is not None:
                self.server.passwords.done(username)
            self.reply(303, headers={'Location': next_path, 'Set-Cookie': '__Host-awb-session='+token+'; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=28800'})
            return
        if not authenticated:
            if path.startswith('/api/'):
                self.reply(401, b'{"error":"Sign in to open the project data."}', {'Content-Type':'application/json; charset=utf-8'})
            elif self.command in {'GET', 'HEAD'}:
                self.reply(303, headers={'Location': '/login?'+urlencode({'next': self.safe_next(path)})})
            else:
                self.reply(403, b'Sign in before submitting a question.\n')
            return
        if path == '/logout':
            if self.command in {'GET', 'HEAD'}:
                content = sign_out_page()
                self.reply(200, content, {'Content-Security-Policy': document_csp(content)})
            elif self.read_form() is not None:
                self.server.auth.revoke_session(session)
                self.reply(303, headers={'Location': '/login', 'Set-Cookie': '__Host-awb-session=; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=0'})
            return
        if path.startswith('/api/owner/') or is_moved(path, self.command):
            # T9 step 2: the owner routes and the routes that show or take customer data live on the owner host
            self.reply(404, b'Not found.\n')
            return
        if path in OWNER_PATHS:
            # T7 part 2: an owner route outside /api/owner/ (the UI runs) answers on the owner host only; a session
            # of the main host is a reader's
            self.refusal = 'level'
            self.reply(403, OWNER_ONLY_TEXT, {'Content-Type': 'application/json; charset=utf-8'})
            return
        if path == REQUEST_PATH:
            # a reader asks for a project; the owner creates it on the owner host (2026-12-09)
            self.reader_requests()
            return
        if path == FACT_REPORT:
            self.fact_report()
            return
        # G10: a reader with a project list opens the listed codes alone; a route of another project is not there.
        # A project created from a request of the login joins its list.
        allowed = self.server.auth.projects_of(self.user[0])
        if allowed and getattr(self.server, 'requests', None) is not None:
            allowed = tuple(allowed) + self.server.requests.granted(self.user[0])
        one = PROJECT_PATH.match(path)
        if allowed and one and one.group(1) not in allowed:
            self.refusal = 'project'
            self.reply(404, b'Not found.\n')
            return
        if allowed and path in HEALTH_PATHS + REPORT_PATHS:
            # Q-0026: the health strip names build ids and the codes of lab windows; a limited reader gets none. A
            # shared report may speak of every project, so he gets none of them either
            self.refusal = 'project'
            self.reply(404, b'Not found.\n')
            return
        if self.command == 'POST':
            # Cookie sessions require the exact HTTPS origin for submitted questions.
            is_chat = bool(re.fullmatch(r'/api/projects/tcp-[a-z0-9]{4}/chat', path)) or path == '/api/ask'
            if path != '/ask' and not is_chat:
                self.reply(405, b'Method not allowed.\n')
                return
            if self.headers.get('Origin') != 'https://' + self.server.domain:
                self.reply(403, b'Open Ask on the AWB site to submit a question.\n')
                return
            if self.headers.get('Sec-Fetch-Site') not in {None, 'same-origin', 'none'}:
                self.reply(403, b'Cross-site requests are not allowed.\n')
                return
            body = (self.read_body('application/json') if is_chat
                    else self.read_body('application/x-www-form-urlencoded', ASK_FORM_BODY))
            if body is None:
                return
        else:
            body = None
        if path in {'/', '/architect-workbench.html'} and self.command in {'GET', 'HEAD'}:
            try:
                content = self.server.index.read_bytes()
            except OSError:
                self.reply(503, b'The workspace is temporarily unavailable.\n')
                return
            self.reply(200, content, {'Content-Security-Policy': document_csp(content)})
            return
        if path == '/api/ask' and self.command != 'POST':
            self.reply(405, b'Method not allowed.\n')
            return
        backend = self.backend(path, reader_pages=True)
        if backend is None:
            self.reply(404, b'Not found.\n')
            return
        self.only = allowed if allowed and path in PROJECT_LISTS else None
        self.forward(backend, self.path, body)

    def backend(self, path, reader_pages=False):
        """Where a route goes: ('tcp', port) or ('unix', socket path); None for a path no backend serves."""
        s = self.server
        if reader_pages and path in BACKEND_ROUTES:
            return ('tcp', s.ask_port)
        if path == '/api/tenants':
            return ('tcp', s.tenants_port)
        if re.fullmatch(r'/api/projects(?:/tcp-[a-z0-9]{4})?', path) or path in ('/api/board', '/api/kb', '/api/price', '/api/availability', '/api/usage') + HEALTH_PATHS:
            if path == '/api/projects' and self.command == 'POST':
                return ('unix', s.project_socket)
            return ('tcp', s.projects_port)
        if reader_pages and (path in ('/api/ask', '/api/ask/budget') or re.fullmatch(r'/api/projects/tcp-[a-z0-9]{4}/chat', path)):
            return ('tcp', s.ask_port)
        if re.fullmatch(r'/api/projects/tcp-[a-z2-7]{4}/materials(?:/(?:sources|imports|upload|M-[A-Z]{24}))?', path):
            return ('unix', s.materials_socket)
        if path in REPORT_PATHS:
            return ('unix', s.materials_socket)
        if path == '/api/customers' or re.fullmatch(r'/api/customer-operations/[a-f0-9]{32}', path):
            return ('unix', s.customer_socket)
        if path == '/api/project-options' or re.fullmatch(r'/api/project-operations/[a-f0-9]{32}', path):
            return ('unix', s.project_socket)
        return None

    def forward(self, backend, target, body, extra=None):
        """Hand the request to its backend and its answer back. Never forwards Authorization, cookies or a forwarding
        header of the client; adds the level and a fresh request id. `self.only` (codes, set by a reader route)
        keeps of a JSON answer's `projects` rows those whose code is listed (G10)."""
        kind, where = backend
        only = getattr(self, 'only', None)
        forwarded = {'Host': self.server.domain, 'X-Forwarded-Proto': 'https', 'X-AWB-Level': self.level,
                     'X-AWB-Request': secrets.token_hex(16)}
        if getattr(self, 'tell_login', None):
            forwarded['X-AWB-Login'] = self.tell_login      # set by a route of the gateway, never from the client
        if self.command == 'POST':
            forwarded.update({'Origin': 'https://' + self.server.domain,
                              'Content-Type': self.headers.get('Content-Type', '').split(';')[0].lower()})
            if UPLOAD_PATH.fullmatch(urlsplit(target).path):
                # the upload names its extension alone, never a file name (D-F3)
                ext = self.headers.get('X-AWB-Extension', '').lower()
                if re.fullmatch(r'\.[a-z0-9]{1,8}', ext):
                    forwarded['X-AWB-Extension'] = ext
        conn = UnixConnection(where) if kind == 'unix' else http.client.HTTPConnection('127.0.0.1', where, timeout=150)
        try:
            conn.request('GET' if self.command == 'HEAD' else self.command, target, body=body, headers=forwarded)
            response = conn.getresponse()
            data = response.read(MAX_RESPONSE+1)
            if len(data) > MAX_RESPONSE:
                self.reply(502, b'The response was too large.\n')
                return
            if (extra or only) and response.status == 200:
                try:
                    data = restrict({**json.loads(data), **(extra or {})}, only, urlsplit(target).path)
                except (ValueError, TypeError, AttributeError):
                    self.reply(502, b'The AWB service is temporarily unavailable.\n')
                    return
            permitted = {'content-type', 'content-security-policy', 'allow'}
            headers = {k: v for k, v in response.getheaders() if k.lower() in permitted}
            self.reply(response.status, data, headers)
        except (OSError, http.client.HTTPException):
            self.reply(502, b'The AWB service is temporarily unavailable.\n')
        finally:
            conn.close()

    # -------------------------------------------------------------------------------- project requests (2026-12-09)

    def reply_json(self, status, data):
        self.reply(status, json.dumps(data).encode(), {'Content-Type': 'application/json; charset=utf-8'})

    def requests_store(self):
        store = getattr(self.server, 'requests', None)
        if store is None:
            raise RequestRefused(503, REQUEST_LIST_DOWN)
        return store

    def backend_json(self, where, path, data):
        """POST `data` as JSON to the Unix socket `where`: (status, answer) or None when no JSON object came back."""
        conn = UnixConnection(where, timeout=60)
        try:
            conn.request('POST', path, body=json.dumps(data).encode(), headers={
                'Host': self.server.domain, 'X-Forwarded-Proto': 'https', 'X-AWB-Level': self.level,
                'X-AWB-Request': secrets.token_hex(16), 'Origin': 'https://' + self.server.domain,
                'Content-Type': 'application/json'})
            response = conn.getresponse()
            answer = json.loads(response.read(MAX_BODY * 4))
            return (response.status, answer) if isinstance(answer, dict) else None
        except (OSError, http.client.HTTPException, ValueError, UnicodeError):
            return None
        finally:
            conn.close()

    def check_texts(self, texts):
        """The name and secret check of the project creation service on every text; a refusal names what it found
        (never the value) and a check that cannot run saves nothing."""
        texts = [t for t in texts if t]
        if not texts:
            return
        got = self.backend_json(self.server.project_socket, REQUEST_CHECK, {'texts': texts})
        if got is None or got[0] != 200:
            raise RequestRefused(503, REQUEST_CHECK_DOWN)
        found = got[1].get('found')
        if found:
            raise RequestRefused(400, REQUEST_TEXT.get(found, REQUEST_TEXT['name']))

    def json_body(self, body):
        try:
            data = json.loads(body)
        except (ValueError, UnicodeError, TypeError):
            raise RequestRefused(400, 'Invalid request.') from None
        if not isinstance(data, dict):
            raise RequestRefused(400, 'Invalid request.')
        return data

    def reader_requests(self):
        """GET: the requests of this login and what the page may offer (never creation on this host). POST: a new
        request, after the per-login limits and the name and secret check."""
        login = self.user[0]
        try:
            store = self.requests_store()
            if self.command in ('GET', 'HEAD'):
                rows = store.mine(login) if login else []
                self.reply_json(200, {'requests': [request_view(r) for r in rows], 'can_create': False,
                                      'can_request': bool(login), 'kinds': list(REQUEST_KINDS)})
                return
            if self.command != 'POST':
                raise RequestRefused(405, 'Method not allowed.')
            if self.headers.get('Origin') != 'https://' + self.server.domain or \
                    self.headers.get('Sec-Fetch-Site') not in {None, 'same-origin', 'none'}:
                raise RequestRefused(403, 'Cross-site requests are not allowed.')
            body = self.read_body('application/json')
            if body is None:
                return
            if not login:
                raise RequestRefused(403, 'A project request needs a personal login. Ask the owner for one.')
            store.attempt(login)
            goal, notes, kind = request_fields(self.json_body(body))
            self.check_texts([goal, notes])
            row = store.add(login, goal, notes, kind)
            self.reply_json(201, {'request': request_view(row),
                                  'message': 'Request %s is sent. The owner decides it; its state shows here.'
                                             % row['id']})
        except RequestRefused as err:
            self.refusal = 'request'
            self.reply_json(err.status, {'error': err.message})

    def forgotten(self, login, peer):
        """The request for a new password of the sign-in page. The answer is the same whether the login exists or not."""
        store = getattr(self.server, 'passwords', None)
        if store is not None and not store.allowed(address_key(peer)):
            self.refusal = 'limited'
            self.login_page(error=FORGOT_LIMIT, status=429)
            return
        try:
            if store is not None:
                store.ask(login, self.server.auth)
        except OSError:
            self.login_page(error='Your request could not be stored. Call the owner of this console.', status=503)
            return
        self.login_page(note=FORGOT_TEXT)

    def password_rows(self):
        """The forgotten passwords for the owner's list; None when they cannot be read, never an empty list then."""
        store = getattr(self.server, 'passwords', None)
        try:
            return store.open(self.server.auth) if store is not None else []
        except (OSError, ValueError):
            return None

    def fact_report(self):
        """POST: a reader's report of a wrong fact goes on to the project service with his login, which writes the desk
        ask. The gateway counts the tries; the service checks the fact and the text."""
        try:
            if self.command != 'POST':
                raise RequestRefused(405, 'Method not allowed.')
            if self.headers.get('Origin') != 'https://' + self.server.domain or \
                    self.headers.get('Sec-Fetch-Site') not in {None, 'same-origin', 'none'}:
                raise RequestRefused(403, 'Cross-site requests are not allowed.')
            if not self.user[0]:
                raise RequestRefused(403, 'A report needs a personal login. Ask the owner for one.')
            body = self.read_body('application/json')
            if body is None:
                return
            self.server.reports.attempt(self.user[0], REPORT_TRIES)
        except RequestRefused as err:
            self.refusal = 'request'
            self.reply_json(err.status, {'error': err.message})
            return
        self.tell_login = self.user[0]
        self.forward(('unix', self.server.project_socket), FACT_REPORT, body)

    def owner_requests(self, path, body):
        """The owner's list of the requests, Create (the same creation as New project, the goal of the request) and
        Decline (an optional reason the reader sees, checked like the reader's text)."""
        try:
            store = self.requests_store()
            if path == OWNER_REQUESTS:
                if self.command not in ('GET', 'HEAD'):
                    raise RequestRefused(405, 'Method not allowed.')
                rows = list(reversed(store.rows()))
                self.reply_json(200, {'requests': [request_view(r, owner=True) for r in rows],
                                      'open': sum(1 for r in rows if r.get('state') == 'open'),
                                      'passwords': self.password_rows(),
                                      'kinds': list(REQUEST_KINDS)})
                return
            if self.command != 'POST':
                raise RequestRefused(405, 'Method not allowed.')
            data = self.json_body(body)
            ident = data.get('id')
            if not isinstance(ident, str) or not REQUEST_ID.fullmatch(ident):
                raise RequestRefused(400, 'A request id reads R-xxxxxx.')
            if path.endswith('/decline'):
                if set(data) - {'id', 'reason'}:
                    raise RequestRefused(400, 'A decline has an id and a reason, nothing else.')
                reason = request_text(data.get('reason'), REQUEST_REASON_MAX, 'reason', lines=False)
                if store.get(ident).get('state') != 'open':
                    raise RequestRefused(409, 'This request is decided already.')
                self.check_texts([reason])
                self.reply_json(200, {'request': request_view(store.decide(ident, 'declined', reason=reason), True)})
                return
            if set(data) - {'id', 'customer', 'kind', 'tags', 'request_id'}:
                raise RequestRefused(400, 'Unsupported form fields.')
            row = store.begin(ident)
            try:
                got = self.backend_json(self.server.project_socket, '/api/projects', {
                    'request_id': data.get('request_id'), 'kind': data.get('kind') or row.get('kind') or 'project',
                    'goal': row['goal'], 'customer': data.get('customer', 'none'), 'tags': data.get('tags', [])})
                if got is None:
                    raise RequestRefused(502, 'The project service did not answer. Press Create again: the same '
                                              'submission is checked and never made twice.')
                status, answer = got
                code = answer.get('code')
                if status not in (200, 201) or not isinstance(code, str) or not PROJECT_CODE.fullmatch(code):
                    self.refusal = 'request'
                    self.reply_json(status if status >= 400 else 502,
                                    answer if isinstance(answer.get('error'), str) else
                                    {'error': 'The project was not created.'})
                    return
                done = store.decide(ident, 'created', code=code)
            finally:
                store.end(ident)
            out = {'request': request_view(done, True), 'code': code}
            if isinstance(answer.get('warning'), str):
                out['warning'] = answer['warning']
            self.reply_json(201, out)
        except RequestRefused as err:
            self.refusal = 'request'
            self.reply_json(err.status, {'error': err.message})

    # ------------------------------------------------------------------------------------------- the owner host

    def fresh_code(self, body):
        """Publish needs a TOTP code of the signed-in owner of the current step (or the next), used once."""
        try:
            code = json.loads(body).get('code')
        except (ValueError, AttributeError, UnicodeError):
            return False
        account = self.server.auth.accounts()[1].get(self.owner_login)
        now = self.server.auth.clock()
        step = totp_step(account.totp if account else None, code, now)
        return step is not None and step >= int(now // TOTP_STEP) and self.server.auth.use_code(self.owner_login, step, now)

    def owner_origin(self):
        return 'https://' + self.server.owner_host

    def owner_login_page(self, error='', status=200):
        token = self.server.auth.csrf_token()
        message = '<p role="alert" class="error">'+html.escape(error)+'</p>' if error else ''
        content = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Owner sign in · AWB</title><style>'
                   '*{box-sizing:border-box}body{margin:0;background:#1d2530;color:#121a24;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;min-height:100vh;display:grid;place-items:center;padding:24px}.box{width:100%;max-width:400px;background:white;border-radius:12px;padding:34px}h1{font-size:23px;margin:0 0 6px}.muted{color:#636d78;font-size:13px;margin:0 0 20px}label{display:block;font-size:13px;margin:14px 0 6px}input{width:100%;padding:11px 12px;border:1px solid #d8dfe8;border-radius:7px;font:inherit}button{width:100%;padding:12px;border:0;border-radius:7px;background:#c4006a;color:white;font:600 14px inherit;margin-top:22px;cursor:pointer}input:focus-visible,button:focus-visible{outline:2px solid #c4006a;outline-offset:3px}.error{color:#b33a31;background:#f8e7e5;border-radius:7px;padding:12px;font-size:13px}</style></head>'
                   '<body><main class="box"><h1>Owner level</h1><p class="muted">Your password and the code of your authenticator app.</p>' + message +
                   '<form action="/login" method="post"><input type="hidden" name="csrf" value="'+html.escape(token)+'"><label for="username">Username</label><input id="username" name="username" autocomplete="username" required maxlength="100" autofocus><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required maxlength="200"><label for="code">Code</label><input id="code" name="code" inputmode="numeric" autocomplete="one-time-code" required maxlength="6" pattern="[0-9]{6}"><button type="submit">Sign in</button></form></main></body></html>').encode()
        self.reply(status, content, {'Content-Security-Policy': document_csp(content), 'Cross-Origin-Opener-Policy': 'same-origin',
                                     'Set-Cookie': OWNER_LOGIN_COOKIE+'='+token+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=600'})

    def owner_route(self, session):
        if self.headers.get('Sec-Fetch-Site') not in {None, 'same-origin', 'none'}:
            # the main host is the same site, so SameSite=Strict still sends the owner cookie with a request of its
            # page: every request from another origin is refused here, GETs too (finding 15 of the review)
            self.refusal = 'owner-site'
            self.reply(403, b'Open the owner page directly.\n')
            return
        url = self.first_checks()
        if url is None:
            return
        path = url.path
        origin = self.owner_origin()
        if path == '/login':
            if self.command in {'GET', 'HEAD'}:
                if self.owner_login is not None:
                    self.reply(303, headers={'Location': '/'})
                else:
                    self.owner_login_page()
                return
            form = self.read_form(origin)
            if form is None:
                return
            csrf = (form.get('csrf') or [''])[0]
            if not csrf or not hmac.compare_digest(csrf.encode(), self.cookie(OWNER_LOGIN_COOKIE).encode()) or not self.server.auth.use_csrf(csrf):
                self.owner_login_page('The sign-in form expired. Please try again.', 403)
                return
            username = (form.get('username') or [''])[0]
            result = self.server.auth.sign_in_owner(username, (form.get('password') or [''])[0],
                                                    (form.get('code') or [''])[0], self.client_key())
            if result != 'ok':
                if result != 'fail':
                    self.refusal = 'busy' if result == 'busy' else 'limited'
                self.owner_login_page({'fail': OWNER_FAIL_TEXT, 'busy': BUSY_TEXT}.get(
                    result, 'Too many attempts. Try again in one minute.'), {'fail': 200, 'busy': 503}.get(result, 429))
                return
            token = self.server.auth.new_owner_session(username)
            if token is None:
                self.refusal = 'busy'
                self.owner_login_page('Too many owner sessions are open. Sign out elsewhere first.', 503)
                return
            self.reply(303, headers={'Location': '/', 'Set-Cookie': OWNER_COOKIE+'='+token+'; Path=/; Secure; HttpOnly; SameSite=Strict'})
            return
        if self.owner_login is None:
            if path.startswith('/api/'):
                self.reply(401, b'{"error":"Sign in to open the project data."}', {'Content-Type': 'application/json; charset=utf-8'})
            elif self.command in {'GET', 'HEAD'}:
                self.reply(303, headers={'Location': '/login'})
            else:
                self.reply(403, b'Sign in before submitting a question.\n')
            return
        if path == '/logout':
            if self.command in {'GET', 'HEAD'}:
                self.reply(200, b'<html><head><title>Sign out - AWB owner</title></head><body><form method="post" action="/logout"><button>Sign out</button></form></body></html>')
            elif self.read_form(origin) is not None:
                self.server.auth.revoke_owner_session(session)
                self.reply(303, headers={'Location': '/login', 'Set-Cookie': OWNER_COOKIE+'=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0'})
            return
        if path in {'/', '/docs', '/facts'} and self.command in {'GET', 'HEAD'}:
            # /docs is the review of the drafts of awb docs report (owner-docs.html), /facts the fact statistics
            # (owner-facts.html), pages of their own beside the owner page so each stays small; all are read once at
            # start with the hashes of their scripts
            page = (self.server.owner_page if path == '/' else
                    getattr(self.server, 'owner_docs_page' if path == '/docs' else 'owner_facts_page', None))
            if page is None:
                self.reply(503, b'The workspace is temporarily unavailable.\n')
                return
            self.reply(200, page[0], {'Content-Security-Policy': page[1], 'Cross-Origin-Opener-Policy': 'same-origin'})
            return
        body = None
        if self.command == 'POST':
            if self.headers.get('Origin') != origin or self.headers.get('Sec-Fetch-Site') != 'same-origin':
                self.refusal = 'owner-origin'
                self.reply(403, b'Cross-site requests are not allowed.\n')
                return
            if not self.server.auth.valid_owner_csrf(session, self.headers.get('X-AWB-CSRF', '')):
                self.refusal = 'owner-csrf'
                self.reply(403, b'The owner page expired. Reload it.\n')
                return
            if not (path == '/api/projects' or is_moved(path, 'POST') or owner_route_of('POST', path) is not None
                    or path in OWNER_REQUEST_POSTS):
                self.reply(405, b'Method not allowed.\n')
                return
            upload = bool(UPLOAD_PATH.fullmatch(path))
            body = (self.read_body('application/octet-stream', MAX_UPLOAD) if upload
                    else self.read_body('application/json', OWNER_LONG_BODIES.get(path, MAX_BODY)))
            if body is None:
                return
            if path == '/api/owner/publish' and not self.fresh_code(body):
                self.refusal = 'owner-code'
                self.reply(403, b'{"error":"The code is missing or not current."}',
                           {'Content-Type': 'application/json; charset=utf-8'})
                return
        if path == OWNER_REQUESTS or path in OWNER_REQUEST_POSTS:
            self.owner_requests(path, body)
            return
        route = owner_route_of(self.command, path)
        if route is not None:
            sock, query = route
            extra = None
            if path == '/api/owner/state':
                extra = {'csrf': self.server.auth.owner_csrf(session),
                         'shared_password_active': not self.server.auth.accounts()[0]}
            self.forward(('unix', getattr(self.server, sock)), self.path if query else path, body, extra)
            return
        if path.startswith('/api/owner/'):
            self.reply(404, b'Not found.\n')
            return
        backend = self.backend(path)
        if backend is None or not path.startswith('/api/'):
            self.reply(404, b'Not found.\n')
            return
        self.forward(backend, self.path, body)

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = dispatch

    def log_error(self, fmt, *args):
        # the request line or the headers did not arrive within the timeout (handle_one_request closes the
        # connection): counted in the sign-in log by address key, one access line with 408 and no answer
        if fmt.startswith('Request timed out'):
            self.timed_out(reply=False)
            args = ('-', 408)
        self.log_message(fmt, *args)

    def log_message(self, fmt, *args):
        # No question text, credentials, query strings, addresses, user names or backend data in access logs: the
        # method, the status, the host (main or owner), the level and one word on a refusal.
        status = str(args[1]) if len(args) > 1 else '-'
        print(getattr(self, 'command', None) or '-', status, getattr(self, 'host_label', 'main'),
              getattr(self, 'level', '-'), getattr(self, 'refusal', '') or '-', flush=True)


def _configure(server, auth, index, ask_port, projects_port, tenants_port, domain):
    server.domain = domain.lower()
    server.daemon_threads = True
    server.auth = auth
    server.index = Path(index)
    server.ask_port = ask_port
    server.projects_port = projects_port
    server.tenants_port = tenants_port
    server.customer_socket = '/run/awb-customers.sock'
    server.project_socket = '/run/awb-project-create.sock'
    server.materials_socket = '/run/awb-materials.sock'
    server.v1_marker = None
    server.owner_host = None
    server.owner_socket = '/run/awb-owner.sock'
    server.owner_tenants_socket = '/run/awb-owner-tenants.sock'
    server.owner_page = owner_page()
    server.owner_docs_page = owner_page(Path(__file__).with_name('owner-docs.html'))
    server.owner_facts_page = owner_page(Path(__file__).with_name('owner-facts.html'))
    # the requests of the readers, next to the sign-in log in the state folder (none without a log: the tests)
    server.requests = ProjectRequests(auth.log_path.parent / REQUESTS_NAME) if auth.log_path else None
    server.passwords = PasswordRequests(auth.log_path.parent / FORGOT_NAME if auth.log_path else None)
    server.reports = ProjectRequests(None)      # the tries of the fact reports, in memory; the reports are desk asks
    return server


def owner_page(path=None):
    """(bytes, CSP) of the owner page of this release, the script hashes computed once at start; None without it."""
    try:
        data = Path(path or Path(__file__).with_name('owner.html')).read_bytes()
    except OSError:
        return None
    return data, document_csp(data)


class TCPServer(ThreadingHTTPServer):
    """A TCP listener on 127.0.0.1. With `peer` set, a connection whose local process is not of that uid is closed
    before a byte of it is used (what it sends is thrown away, `refuse`), as on the front socket (finding 12 of the review of 2026-10-10); without it every local
    client is served, and none of them chooses its address key."""
    peer = None

    def verify_request(self, request, client_address):
        if self.peer is None or loopback_peer_uid(request) == self.peer:
            return True
        print('-', '-', 'main', '-', 'peer', flush=True)
        refuse(request)
        return False


def make_server(port, auth, index, ask_port, projects_port=8182, tenants_port=8183, *, domain,
                peer=None):
    """A TCP listener on 127.0.0.1, for the tests only: the installed unit takes the site on the front socket."""
    server = TCPServer(('127.0.0.1', port), Gateway)
    server.peer = peer
    return _configure(server, auth, index, ask_port, projects_port, tenants_port, domain)


def peer_uid(sock):
    """The uid of the process at the other end of a Unix socket (SO_PEERCRED)."""
    cred = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i'))
    return struct.unpack('3i', cred)[1]


def _proc_address(address):
    """An (ip, port) in the form of /proc/net/tcp and tcp6: each 32-bit word of the address in host order, hex."""
    ip, port = address[0], address[1]
    packed = socket.inet_pton(socket.AF_INET6 if ':' in ip else socket.AF_INET, ip)
    words = ''.join('%08X' % int.from_bytes(packed[i:i+4], sys.byteorder) for i in range(0, len(packed), 4))
    return '%s:%04X' % (words, port)


def loopback_peer_uid(sock, tables=('/proc/net/tcp', '/proc/net/tcp6')):
    """The uid of the local process at the other end of a loopback TCP connection: the owner of the socket whose
    local address is our peer and whose remote address is us, from the kernel's table; None when it is not found."""
    try:
        want = (_proc_address(sock.getpeername()), _proc_address(sock.getsockname()))
    except (OSError, ValueError, IndexError):
        return None
    for table in tables:
        try:
            with open(table, encoding='ascii', errors='replace') as fh:
                lines = fh.read().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            fields = line.split()
            if len(fields) > 7 and (fields[1], fields[2]) == want:
                try:
                    return int(fields[7])
                except ValueError:
                    return None
    return None


def unix_listener(path, mode=0o660):
    """A Unix stream socket bound at `path` (a stale socket file replaced), for a run without socket activation."""
    if os.path.exists(path) and stat.S_ISSOCK(os.lstat(path).st_mode):
        os.unlink(path)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o777 & ~mode)
    try:
        sock.bind(path)
    finally:
        os.umask(old)
    os.chmod(path, mode)
    sock.listen(64)
    return sock


class UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """An HTTP server on a listening Unix socket. With `peer` set, a connection from any other uid is closed before
    a byte of it is used: what it sends is thrown away (`refuse`) (D-FRONT: only cloudflared's own user reaches the gateway)."""
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, sock, handler, peer=None):
        socketserver.BaseServer.__init__(self, sock.getsockname(), handler)
        self.socket = sock
        self.peer = peer

    def verify_request(self, request, client_address):
        if self.peer is None:
            return True
        try:
            if peer_uid(request) == self.peer:
                return True
        except OSError:
            pass
        print('-', '-', 'main', '-', 'peer', flush=True)
        refuse(request)
        return False


def make_front_server(sock, auth, index, ask_port, projects_port=8182, tenants_port=8183, *, domain,
                      peer):
    """The front door: the site on a Unix socket that only the uid `peer` (cloudflared's user) may use."""
    if peer is None:
        raise TypeError('the front socket needs the uid of its one peer')
    server = UnixServer(sock, Gateway, peer)
    return _configure(server, auth, index, ask_port, projects_port, tenants_port, domain)


class StatusHandler(BaseHTTPRequestHandler):
    """The status socket: GET /health and nothing else, for awb web status, the publish code and the deploy."""
    server_version = 'AWB'
    sys_version = ''
    timeout = 3   # the socket is 0666: an idle client must not hold a thread of the gateway (K5)

    def answer(self):
        body = b'{"status":"ok"}\n' if self.path == '/health' and self.command in ('GET', 'HEAD') else b'Not found.\n'
        self.send_response(200 if body.startswith(b'{') else 404)
        self.send_header('Content-Type', 'application/json' if body.startswith(b'{') else 'text/plain')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    do_GET = do_HEAD = do_POST = answer

    def log_message(self, fmt, *args):
        pass


def make_status_server(sock):
    return UnixServer(sock, StatusHandler)


def inherited_sockets(environ=os.environ):
    """{path: socket} of the listening Unix sockets systemd handed over (LISTEN_FDS), empty without activation."""
    if environ.get('LISTEN_PID') != str(os.getpid()):
        return {}
    out = {}
    for fd in range(3, 3 + int(environ.get('LISTEN_FDS', '0') or 0)):
        sock = socket.socket(fileno=fd)
        out[sock.getsockname()] = sock
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--auth', required=True, help='the single login used until the users file exists')
    ap.add_argument('--users', help='the users file of awb web user (default: users.json next to --auth)')
    ap.add_argument('--signin-log', help='where every sign-in attempt is logged (time, login, result)')
    ap.add_argument('--domain', required=True, help='the host name of the site, without scheme')
    ap.add_argument('--index', required=True)
    ap.add_argument('--owner-host', help='the host name of the owner level, one level under the zone of the site')
    ap.add_argument('--front-socket', help='the Unix socket of the site (from systemd, else bound here)')
    ap.add_argument('--front-peer', help='the one user whose processes may connect to the front socket')
    ap.add_argument('--status-socket', help='a Unix socket that answers GET /health only')
    ap.add_argument('--ports', nargs='*', type=int, default=[],
                    help='TCP listeners on 127.0.0.1 that answer the --front-peer user alone (for the tests; no '
                         'installed unit uses them, the site comes in on the front socket)')
    ap.add_argument('--v1-marker', help=argparse.SUPPRESS)
    ap.add_argument('--ask-port', type=int, default=8181)
    ap.add_argument('--projects-port', type=int, default=8182)
    ap.add_argument('--tenants-port', type=int, default=8183)
    args = ap.parse_args()
    if not args.front_socket and not args.ports:
        ap.error('give --front-socket (--ports is for the tests)')
    peer = None
    if (args.front_socket or args.ports) and not args.front_peer:
        ap.error('--front-socket and --ports need --front-peer, the one user that may connect')
    if args.front_peer:
        try:
            peer = pwd.getpwnam(args.front_peer).pw_uid
        except KeyError:
            print('AWB gateway: the user %s of --front-peer does not exist' % args.front_peer, flush=True)
            sys.exit(2)
    auth = Auth(args.auth, args.users, args.signin_log)
    rest = (args.ask_port, args.projects_port, args.tenants_port)
    handed = inherited_sockets()
    servers = []
    if args.front_socket:
        sock = handed.get(args.front_socket) or unix_listener(args.front_socket)
        servers.append(make_front_server(sock, auth, args.index, *rest, domain=args.domain, peer=peer))
    if args.status_socket:
        servers.append(make_status_server(handed.get(args.status_socket) or unix_listener(args.status_socket, 0o666)))
    servers += [make_server(port, auth, args.index, *rest, domain=args.domain, peer=peer) for port in args.ports]
    for server in servers:
        server.v1_marker = args.v1_marker
        server.owner_host = (args.owner_host or '').lower() or None
    for server in servers[1:]:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    print('AWB authenticated gateway ready', flush=True)
    servers[0].serve_forever()


if __name__ == '__main__':
    main()
