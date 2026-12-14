"""The rules of `awb clean --kind logs` and the secret wipe of both kinds (task lc-laptop-clean).

A dump of a technical problem (logs, configs, tickets) is full of capitalised technical words that the candidate
rules of the intake would take for names. Here no name is guessed from the shape of a word: a value is wiped only
when its place says what it is.

    secret    [secret]    a private key block, the value of a key-like field (password, secret, token, api_key,
                          access_key, client_secret, passphrase, Passwort, Kennwort ...), an Authorization or token
                          header, a credential with a known prefix (ghp_, glpat-, xox, AKIA, sk-, a JWT) and the
                          password in the userinfo of a URL, a password in prose after a password word ("the
                          admin password is X", the gate's rule); a line the commit gate still finds a secret in after
                          that is removed as a whole
    user      [user 1]    the value of a user field (user=, login:, owner=, upn=, author: ...), the user of sshd and
                          PAM lines ("Failed password for X", "session opened for user X", "logged in as X"),
                          DOMAIN\\user and the folder of a home path
    host      [host 1]    a host name under an internal suffix (.local, .lan, .internal, .corp, .intra ...), the
                          value of a host field (host=, hostname:, server=, node= ...), the host column of a syslog
                          line and the host after "host" in a sentence
    ip        [ip 1]      every IPv4 and IPv6 address except loopback, unspecified, broadcast, netmask, link local,
                          multicast and the service range of the platform (100.125.0.0/16)

The tokens are numbered per run, one number per value, so two lines about one host still read as one host. Mail
addresses, phone numbers, public host names that are not public product or service hosts (rules/allow-domains.txt)
and the registered forms are the engine's (awb/intake/engine.py) and run after these rules. Standard library only.
Nothing here prints, logs or raises with a value.
"""
from __future__ import annotations

import contextlib
import contextvars
import ipaddress
import re
from collections import Counter

SECRET = "[secret]"
PRIVATE_KEY = "[private key]"
DROPPED_LINE = "[line removed: secret]"

SYSTEM_USERS = frozenset((
    "root", "admin", "administrator", "system", "nobody", "daemon", "www-data", "nginx", "apache", "postgres",
    "mysql", "redis", "ubuntu", "ec2-user", "centos", "debian", "fedora", "linux", "guest", "anonymous", "service",
    "jenkins", "git", "docker", "kube", "kubelet", "operator", "sshd", "cron", "bin", "sys", "sync", "mail",
    "systemd-network", "systemd-resolve", "systemd-timesync", "messagebus", "syslog", "polkitd", "chrony", "ntp",
    "local", "localhost", "null", "none", "true", "false", "unknown", "n/a", "na", "-", "*", "default", "user",
    "users", "everyone", "authenticated", "local service", "network service", "trustedinstaller", "sa", "dbo",
    "public", "paas", "cce", "obs", "ecs", "iam", "tomcat", "oracle", "grid", "elasticsearch", "kibana", "grafana",
    "prometheus", "node", "app", "web", "test", "demo", "backup", "monitor", "monitoring", "deploy", "ansible",
    "terraform", "admin1", "readonly", "read", "write", "owner", "id", "name", "uid", "gid", "pid", "self",
))
"""Accounts every system has: never a person and never a customer, kept as they are."""

INTERNAL_SUFFIXES = ("local", "lan", "internal", "intern", "corp", "intra", "intranet", "home", "localdomain",
                     "priv", "private", "ad", "domain", "office", "site", "loc", "int")
"""The last label of a host name that only an internal network resolves."""

_PLACEHOLDER = re.compile(r"(?i)^(?:\*+|x+|<[^<>]*>|\$\{[^}]*\}|\{\{[^}]*\}\}|%[A-Za-z_]+%|\$[A-Za-z_]\w*|null|none|"
                          r"nil|true|false|redacted|\[redacted\]|\[secret\]|changeme|password|secret|\?+|-|\.+|"
                          r"\$\([^)]*\)|\$env:[A-Za-z_]\w*|\[[a-z ]+\d*\])$")
"""A value that names no secret: a mask, a variable or a reference of a script ({{token}}, ${TOKEN}, $(call), $env:TOKEN)."""

_SECRET_LONG = r"pass(?:word|wd|wort|phrase)|kennwort|secret|token|api_?key|credentials?"
"""Key words that end a field name with or without a separator before them (dbpassword, db_password)."""
_SECRET_SHORT = (r"pass|pwd|pw|access_?key(?:_?id)?|private_?key|auth_?token|bearer|sk|ak|x-auth-token|"
                 r"x-subject-token|x-api-key|connection_?string|conn_?str|dsn")
"""Key words that are a secret only as a whole word or after a separator (task=... is no sk)."""
_SECRET_FIELD_RE = re.compile(
    r"""(?ix)(?P<key>(?<![\w-])(?:[\w.-]*(?:%s)|(?:[\w.-]*[_.-])?(?:%s))) (?P<sep>\\?["']?\s*(?:=|:|=>)\s*)"""
    r"""(?P<q>\\?["'])?(?P<value>(?(q)[^"'\n\\]+|(?:\{\{[^}\n]*\}\}|\$\{[^}\n]*\}|\$\([^)\n]*\)|[^\s,;&"'<>\]\)}]+)))"""
    % (_SECRET_LONG, _SECRET_SHORT))
_SET_CALL_RE = re.compile(
    r"""(?ix)(?P<key>\.(?:set|setnx|upsert|add)\(\s*\\?["'](?:[\w.-]*(?:%s)|(?:[\w.-]*[_.-])?(?:%s))\\?["'])"""
    r"""(?P<sep>\s*,\s*)(?P<q>\\?["'])(?P<value>[^"'\\\n]+)""" % (_SECRET_LONG, _SECRET_SHORT))
"""A script call that sets a variable of a secret name to a literal: pm.environment.set("password", "..."). A call that
sets it to another variable or to a response (pm.response.json().access_token) has no quote after the comma and no
match: it reads and sets a variable and holds no secret."""
_SECRET_FLAG_RE = re.compile(r"""(?i)(?<![\w-])(?P<key>-p|--password|--passwd|--pass|--secret|--token|--api-key|"""
                             r"""--access-key|--secret-key|--sk|--ak)(?P<sep>[ \t=]+)(?P<q>["'])?"""
                             r"""(?P<value>(?(q)[^"'\n]+|[^\s"']+))""")
_AUTH_HEADER_RE = re.compile(r"(?i)(?P<key>\b(?:authorization|proxy-authorization)\s*[:=]\s*[\"']?"
                             r"(?:bearer|basic|token|digest|negotiate|obs|aws4-hmac-sha256|sdk-hmac-sha256)?\s*)"
                             r"(?P<value>[^\s\"',;]+(?:[ ,]+(?:credential|signature|signedheaders)=[^\s\"',;]+)*)")
_TOKEN_RE = re.compile(
    r"(?<![\w-])(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_-]{20,}|"
    r"xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{20,}|"
    r"hf_[A-Za-z0-9]{20,}|npm_[A-Za-z0-9]{30,}|pypi-[A-Za-z0-9_-]{30,}|"
    r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|MII[A-Za-z0-9+/]{60,}={0,2})(?![\w-])")
_USERINFO_RE = re.compile(r"(?i)(?P<scheme>\b[a-z][a-z0-9+.-]{1,15}://)(?P<user>[^\s:/@\[\]]{1,64}):"
                          r"(?P<pw>[^\s/@]{1,128})@")
_PRIVATE_BLOCK_RE = re.compile(r"-----BEGIN ((?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?)-----.*?-----END \1-----", re.S)
_PRIVATE_OPEN_RE = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----[\s\S]*\Z")

_USER_FIELD_RE = re.compile(
    r"""(?ix)(?<![\w-])(?P<key>(?:[\w.-]*[_.-])?(?:user(?:_?name)?|login(?:_?name)?|logon(?:_?name)?|uid|cn|"""
    r"""user_?id|account(?:_?name)?|"""
    r"""owner|principal|author|actor|initiator|requester|requestor|reporter|assignee|(?:created|updated|modified|"""
    r"""changed|approved)_?by|samaccountname|upn|userprincipalname|benutzer(?:name)?|bearbeiter|ersteller|"""
    r"""remote_?user|db_?user|os_?user|ssh_?user|admin_?user|iam_?user))"""
    r"""(?P<sep>["']?\s*(?:=|:|=>)\s*)(?P<q>["']?)(?P<value>[^\s,;"'<>\[\]\(\){}|]{1,128})""")
_USER_FLAG_RE = re.compile(r"(?<![\w-])(?:-u|--user|--username|--login)(?:[ \t]+|=)(?P<value>[A-Za-z][\w.@$-]{0,63})")
_PASSWORD_P_COMMANDS = ("mysql", "mysqldump", "mysqladmin", "mariadb", "mariadb-dump", "sshpass", "mongo", "mongosh",
                        "mongodump", "mongorestore", "mongoexport", "mongoimport", "useradd", "usermod")
"""Commands whose -p takes a password: their value is a secret whatever it looks like."""
_GLUED_PASSWORD_RE = re.compile(r"(?i)\b(?P<key>(?:mysql|mysqldump|mysqladmin|mariadb|sshpass)\b[^\n]*?\s-p)"
                                r"(?P<value>[^\s'\"]{4,})")
_GLUED_QUOTED_PASSWORD_RE = re.compile(r"(?i)\b(?P<key>(?:mysql|mysqldump|mysqladmin|mariadb|sshpass)\b[^\n]*?\s-p)"
                                       r"(?P<q>[\"'])(?P<value>[^\"'\n]{3,})(?P=q)")
"""The glued forms -pVALUE and -p'VALUE' of the password commands (a flag with no space after it)."""
_NO_PASSWORD_P_COMMANDS = frozenset((
    "mkdir", "install", "cp", "scp", "sftp", "rsync", "tar", "ssh", "autossh", "ssh-copy-id", "ssh-keyscan", "mosh",
    "docker", "podman", "nerdctl", "kubectl", "oc", "nc", "ncat", "netcat", "nmap", "telnet", "iperf", "iperf3",
    "psql", "pg_dump", "pg_dumpall", "pg_restore", "pg_isready", "redis-cli", "ps", "top", "htop", "kill", "pgrep",
    "pkill", "pidstat", "strace", "ltrace", "gdb", "lsof", "netstat", "ss", "patch", "read", "chage", "jq"))
"""Commands where -p means parents, port, pid, preserve or prompt: their -p value is no secret."""
_SEGMENT_CUT_RE = re.compile(r"(?:\|\||&&|[|;`]|\$\()")
_PATH_VALUE_RE = re.compile(r"(?:/|\./|\.\./|~/|~$|\$\{?HOME\b)|[A-Za-z_][\w.-]*(?:/[\w.-]*)+$")
"""A -p value that is a path (/var/tmp/x, ./out, ~/x, logs/app): no password."""


def _p_flag_no_secret(m) -> bool:
    """True when the -p VALUE of a flag match is no password: the command of its line takes -p as parents, port,
    pid or prompt (mkdir -p, ssh -p 22, docker run -p 8080:80), or the value is a path. The command nearest before
    the flag decides, so a password command (mysql, sshpass) keeps its value a secret even when it looks like a
    path."""
    if m.group("key").lower() != "-p":
        return False
    text = m.string
    start = text.rfind("\n", 0, m.start()) + 1
    segment = _SEGMENT_CUT_RE.split(text[start:m.start()])[-1]
    for word in reversed(segment.split()):
        word = word.rsplit("/", 1)[-1].lower()
        if word in _PASSWORD_P_COMMANDS:
            return False
        if word in _NO_PASSWORD_P_COMMANDS:
            return True
    return bool(_PATH_VALUE_RE.match(m.group("value")))
_NAME_MAIL_RE = re.compile(r"(?P<value>(?<![\w.-])[A-ZÄÖÜ][\w'’.-]+(?:[ \t]+[A-ZÄÖÜ][\w'’.-]+){1,3})(?=[ \t]*<\[mail \d+\]>)")
_USER_PHRASE_RES = (
    re.compile(r"(?i)\b(?:accepted|failed)\s+(?:password|publickey|keyboard-interactive(?:/pam)?|none|hostbased)"
               r"\s+for\s+(?:invalid\s+user\s+)?(?P<value>[^\s'\",;()\[\]<>]{1,64})"),
    re.compile(r"(?i)\b(?:invalid|illegal|unknown)\s+user\s+(?P<value>[^\s'\",;()\[\]<>]{1,64})"),
    re.compile(r"(?i)\bsession\s+(?:opened|closed)\s+for\s+user\s+(?P<value>[^\s'\",;()\[\]<>]{1,64})"),
    re.compile(r"(?i)\blogged\s+(?:in|on|off|out)\s+as\s+(?:user\s+)?(?P<value>[^\s'\",;()\[\]<>]{1,64})"),
    re.compile(r"(?i)\blog(?:in|on)\s+(?:of|for|by|as)\s+(?:user\s+)?(?P<value>[^\s'\",;()\[\]<>]{1,64})"),
    re.compile(r"(?i)\b(?:for|by|of)\s+user\s+['\"]?(?P<value>[^\s'\",;()\[\]<>]{1,64})"),
    re.compile(r"(?i)\buser\s+['\"](?P<value>[^\s'\"]{1,64})['\"]"),
    re.compile(r"(?i)\bBenutzer\s+['\"]?(?P<value>[^\s'\",;()\[\]<>]{1,64})"),
)
_DOMAIN_USER_RE = re.compile(r"(?<![\w\\:])(?P<value>[A-Z][A-Z0-9-]{1,14}\\{1,2}[A-Za-z][\w.$-]{1,63})(?![\w\\])")
_HOME_RE = re.compile(r"(?i)(?P<head>(?:[a-z]:)?[\\/]{1,2}(?:users|home|dokumente und einstellungen|documents and "
                      r"settings)[\\/]{1,2})(?P<value>[^\\/\s\"':*?<>|]{1,64})")

_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_MAIL_RE = re.compile(r"(?<![\w.%%+-])(?P<value>[A-Za-z0-9][\w.%%+-]{0,63}@(?:%s\.)+[A-Za-z]{2,24})(?![\w-])" % _LABEL)
_URL_USER_RE = re.compile(r"(?i)\b[a-z][a-z0-9+.-]{1,15}://(?P<value>[^\s:/@\[\]]{1,64})(?=:\[secret\]@|@)")
_INTERNAL_HOST_RE = re.compile(r"(?<![\w.-])(?P<value>(?:%s\.)+(?:%s))(?![\w-]|\.[A-Za-z0-9])"
                               % (_LABEL, "|".join(INTERNAL_SUFFIXES)), re.I)
_HOST_FIELD_RE = re.compile(
    r"""(?ix)(?<![\w-])(?P<key>host(?:_?name)?|server_?name|node_?name|instance_?name|"""
    r"""computer(?:_?name)?|machine(?:_?name)?|fqdn|dns_?name|vm(?:_?name)?|remote_?host|client_?host|src_?host|"""
    r"""dst_?host|source_?host|dest(?:ination)?_?host|workstation(?:_?name)?|rechner(?:name)?)"""
    r"""(?P<sep>["']?\s*(?:=|:|=>)\s*)(?P<q>["']?)(?P<value>[A-Za-z0-9][\w.-]{0,253})""")
_HOST_PHRASE_RE = re.compile(r"(?i)\b(?:on|from|to|at|for)\s+(?:the\s+)?(?:host|server|node|machine)\s+['\"]?"
                             r"(?P<value>[A-Za-z0-9][\w.-]{1,253})")
_SYSLOG_RE = re.compile(r"(?m)^(?P<head>(?:<\d{1,3}>\d?\s*)?(?:[A-Z][a-z]{2}\s{1,2}\d{1,2}\s\d\d:\d\d:\d\d|"
                        r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:[.,]\d+)?(?:Z|[+-]\d\d:?\d\d)?)\s+)"
                        r"(?P<value>[A-Za-z0-9][\w.-]{0,253})(?=\s+[\w./()-]+(?:\[\d+\])?:\s)")
_IPV4_RE = re.compile(r"(?<![\w.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)"
                      r"(?:/(?:3[0-2]|[12]?\d))?(?![\w]|\.\d)")
_IPV6_RE = re.compile(r"(?<![\w:.])(?:[0-9A-Fa-f]{1,4}:){2,7}(?::?[0-9A-Fa-f]{1,4}|:)(?:/\d{1,3})?(?![\w:])|"
                      r"(?<![\w:.])::(?:[0-9A-Fa-f]{1,4}:){0,6}[0-9A-Fa-f]{1,4}(?![\w:])")
_VERSION_BEFORE = re.compile(r"(?i)(?:\bv|version|ver\.?|release|build|firmware|fw|rev)[\s:=]*$")
_TOKEN_VALUE = re.compile(r"^\[(?:user|host|ip|secret|person|company|place|name|owner)(?: \d+)?\]$")


_PLAIN: frozenset[str] | None = None


def _plain_word(value: str) -> bool:
    """A word of the public lists (rules/common-words.txt, rules/tech-terms.txt, the intake-seed of
    rules/allowed-terms.txt): Get, nginx, worker are no user and no host."""
    global _PLAIN
    if _PLAIN is None:
        from awb import patterns, words
        from awb.intake import wipe

        _PLAIN = frozenset(words.load_plain(patterns.RULES_DIR / "common-words.txt")
                           | words.load_plain(patterns.RULES_DIR / "tech-terms.txt")
                           | wipe._list("allowed-terms.txt", section="intake-seed"))
    return value.casefold() in _PLAIN


def _keep_user(value: str) -> bool:
    v = value.strip("'\"").rstrip(".:")
    if not v or _PLACEHOLDER.match(v) or _TOKEN_VALUE.match(v) or v.casefold() in SYSTEM_USERS:
        return True
    if _plain_word(v):
        return True
    if re.fullmatch(r"[\d.:-]+", v):           # a number (uid=1000), not a name
        return True
    if re.fullmatch(r"[A-Z]+-[A-Z2-7]{4}(?:-[A-Z]+-\d{1,3})?", v):   # a code of the Workbench
        return True
    if v.startswith(("$", "%", "{", "[")):
        return True
    return False


def _keep_host(value: str) -> bool:
    v = value.strip("'\".").casefold()
    if not v or v in ("localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback", "*", "none", "null",
                      "true", "false", "default", "any", "all", "unknown", "-"):
        return True
    if _TOKEN_VALUE.match(v) or re.fullmatch(r"[\d.:/]+", v):   # an address is the ip rule's
        return True
    if not re.search(r"[a-z]", v):
        return True
    if "." not in v and _plain_word(v):
        return True
    from awb import patterns

    return patterns._allowed_host(v)


def _ip_kept(value: str, text: str, start: int) -> bool:
    if _VERSION_BEFORE.search(text[max(0, start - 12):start]):
        return True
    try:
        addr = ipaddress.ip_interface(value).ip
    except ValueError:
        return True
    if addr.version == 4:
        if str(addr).startswith(("255.", "0.")) or addr.is_loopback or addr.is_link_local or addr.is_multicast:
            return True
        if addr in ipaddress.ip_network("100.125.0.0/16"):
            return True
        return False
    return addr.is_loopback or addr.is_unspecified or addr.is_link_local or addr.is_multicast


class Tokens:
    """One number per value and class for one run, and the rows of the mapping (never written by this module)."""

    def __init__(self):
        self.map: dict[tuple[str, str], str] = {}
        self.numbers: Counter = Counter()
        self.rows: list[tuple[str, str, str]] = []

    def token(self, cls: str, value: str) -> str:
        key = (cls, value.casefold() if cls != "ip" else value)
        tok = self.map.get(key)
        if tok is None:
            self.numbers[cls] += 1
            tok = self.map[key] = "[%s %d]" % (cls, self.numbers[cls])
            self.rows.append((tok, cls, value))
        return tok


_FORMAT_PLACEHOLDER_RE = re.compile(r"%(?:\([\w.]+\))?[sdrif]|\{[\w.!:]*\}")
_SENTENCE_AFTER_RE = re.compile(r"[ \t]+[a-z]+[ \t]+[a-z/(]")


def _message_value(m) -> bool:
    """In a code copy: the value after a secret word and a colon inside a string or a comment that is a message
    about a secret and holds none ("has no write credential: store/%s/key and ...", "no login in pass: pass rm one
    of them first"): it carries a format placeholder (%s, %(name)s, {}), it is the name inside a template
    reference ({{secret:NAME}}, ${secret:NAME}), or it is one lower-case word and the sentence goes on with two
    more words. A value in quotes of its own, a value after `=` and a value at the end of
    its line (# password: X) are judged as before."""
    if ":" not in m.group("sep"):
        return False
    value = m.group("value")
    if m.string[max(0, m.start("key") - 2):m.start("key")] in ("{{", "${") and m.string[m.end():m.end() + 1] == "}":
        return True     # {{secret:NAME}}, ${secret:NAME}: a template names a secret and holds none
    if _FORMAT_PLACEHOLDER_RE.search(value):
        return True
    return bool(re.fullmatch(r"[a-z]{2,12}", value)) and _SENTENCE_AFTER_RE.match(m.string, m.end()) is not None


def message_value_starts(text: str) -> set[int]:
    """Where the values of `_message_value` start in `text`: what the secret wipe of a code copy left as written,
    so that the check after it does not remove the line (intake.code_only_secret_lines)."""
    return {m.start("value") for m in _SECRET_FIELD_RE.finditer(text) if not m.group("q") and _message_value(m)}


_CODE_TYPE_WORDS = frozenset(("str", "int", "float", "bool", "bytes", "dict", "list", "tuple", "set", "none",
                               "optional", "any", "object", "callable", "string", "number", "boolean", "array"))
"""Type names a docstring or a comment gives after a parameter (token: str)."""
_CODE_GLUE_RE = re.compile(r"(?i)(?:base|sha|md|utf|ipv|crc|aes|rsa|x|v|ec|s)\d{1,4}")
"""A technical word glued to its number (Base64, SHA256, UTF8, IPv4, v3, ec2): no secret."""
_CAMEL_RE = re.compile(r"[A-Z]{2,}(?![a-z])|[A-Z]?[a-z]+")


def _code_word(piece: str) -> bool:
    """A piece of a value between - _ . / that reads as code prose: a word of the dictionary or of the public lists
    in camel case or not, an acronym of two to five capitals or a technical word glued to its number."""
    from awb.patterns import _dictionary

    if _CODE_GLUE_RE.fullmatch(piece):
        return True
    if not piece.isalpha():
        return False
    words = _CAMEL_RE.findall(piece)
    if "".join(words) != piece:
        return False
    return all((w.isupper() and 2 <= len(w) <= 5) or (len(w) >= 2 and (w.casefold() in _dictionary()
                                                                       or _plain_word(w))) for w in words)


def code_prose_value(value: str) -> bool:
    """In a comment or a docstring of a code copy, the value after a secret word that is a word of the code, not a
    secret (ask 2026-12-10-8): a type name (token: str), an identifier or a dotted, hyphened or slashed name with no
    secret shape (secret_key, os.environ, X-Auth-Token) or a value whose every piece is a word, an acronym or a
    technical word with its number (AK/SK, SecretString, Base64-encoded). Summer2026, Qx7v-Lm2T and a random run of
    mixed case keep their secret shape and go."""
    v = value.strip().rstrip(".,;:")
    if not v:
        return False
    if v.casefold() in _CODE_TYPE_WORDS:
        return True
    pieces = [p for p in re.split(r"[-_./]+", v) if p]
    if not pieces:
        return False
    if len(pieces) > 1 and not secret_shape(v):
        return True
    return all(_code_word(p) for p in pieces)


def code_prose_starts(text: str, guard) -> set[int]:
    """Where the values the secret wipe of a code copy kept as words of the code (`code_prose_value` in a comment or
    a docstring) start in `text`, so that the check after it does not remove their line (intake.code_only_secret_lines,
    ask 2026-12-10-8)."""
    from awb import gate

    prose = getattr(guard, "prose", None)
    if prose is None:
        return set()
    out = {m.start("value") for m in _SECRET_FIELD_RE.finditer(text)
           if not m.group("q") and prose(text, *m.span("value")) and code_prose_value(m.group("value"))}
    out |= {a for a, b in gate.prose_password_spans(text) if prose(text, a, b) and code_prose_value(text[a:b])}
    return out


def script_read(value: str) -> bool:
    """The rule of the gate (gate.script_read): a call or a member of an API test script as the value."""
    from awb import gate

    return gate.script_read(value)


def prose_field(text: str, pos: int) -> bool:
    from awb import gate

    return gate.prose_field(text, pos)


def secret_shape(value: str) -> bool:
    from awb import gate

    return gate.secret_shape(value)


_IAM_SERVICE_RE = re.compile(r"(?:^|[\s\"'\[,])[a-z][a-z0-9-]*:\Z")
_IAM_ACTION_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*\*?")
_OBJECT_NAME_RE = re.compile(r"[a-z][a-z0-9]*(?:[-.][a-z][a-z0-9]*)+")


def reference_field(m) -> bool:
    """A match of a secret field whose value names something and holds no secret (dev ask 2026-12-10-tcp-bqxi-24):
    a reference (gate.reference_value: ${VAR}, $(cmd), {{ .Values.x }}, lookup(...), var.x, a key name alone), an
    IAM action name after its service prefix ("iam:credentials:listCredentials" of a JSON policy) or the name of
    a Kubernetes secret under a key that ends in secret (existingSecret: app-db-secret). A literal of secret shape
    and a password, token or key value of words stay secrets."""
    from awb import gate

    value = m.group("value")
    if gate.reference_value(value):
        return True
    if m.re is not _SECRET_FIELD_RE:
        return False
    key = m.group("key")
    if (m.group("sep") == ":" and _IAM_ACTION_RE.fullmatch(value)
            and _IAM_SERVICE_RE.search(m.string, max(0, m.start("key") - 64), m.start("key"))):
        return True
    return (key.casefold().endswith("secret") and bool(_OBJECT_NAME_RE.fullmatch(value))
            and not secret_shape(value))


def name_shaped(value: str) -> bool:
    """`value` (quotes and blanks around it taken off) has the shape of a setting's name the gate never calls a
    secret (gate._is_name_shape): asks 2026-12-10-tcp-bqxi-24 and 2026-12-11-tcp-bqxi-8."""
    from awb import gate

    v = value.strip().strip("\"'").strip()
    return bool(v) and gate._is_name_shape(v)


KEEP_NAME_SHAPES: contextvars.ContextVar[bool] = contextvars.ContextVar("keep_name_shapes", default=False)
"""Set by the trusted import (awb/intake/fastpath.py, `keeping_name_shapes`): `wipe_secrets` keeps a name-shaped value
under a key word and counts it as "secret-shape" (B-122)."""


@contextlib.contextmanager
def keeping_name_shapes():
    token = KEEP_NAME_SHAPES.set(True)
    try:
        yield
    finally:
        KEEP_NAME_SHAPES.reset(token)


def wipe_secrets(text: str, counts: Counter, guard=None) -> str:
    """Every secret of the rules above replaced; the counts per class go into `counts` (never a value). With `guard`
    (a code copy of the intake) a value is replaced only where guard(text, start, end) allows it: in a string or a
    comment, never over a call, a variable or the syntax around it (tcp-7c7b 2026-11-29). Under `keeping_name_shapes`
    (the trusted import, B-122) a value under a key word that has the shape of a name (a snake, kebab, dotted or env
    name without a digit, which the gate never calls a secret) stays as it is and is counted as "secret-shape": a
    heuristic finding warns, it is never wiped silently."""
    keep_names = KEEP_NAME_SHAPES.get()
    from awb import labsecrets

    def ok(m, group=0) -> bool:
        return guard is None or guard(m.string, *m.span(group))

    def private(m):
        if not ok(m):
            return m.group(0)
        counts["private key"] += 1
        return PRIVATE_KEY

    text = _PRIVATE_BLOCK_RE.sub(private, text)
    text = _PRIVATE_OPEN_RE.sub(private, text)

    def field(m):
        value = m.group("value")
        if _PLACEHOLDER.match(value.strip()) or len(value.strip()) < 3:
            return m.group(0)
        if reference_field(m):
            return m.group(0)      # ${VAR}, lookup(...), var.x, an IAM action, a key name alone (bqxi-24)
        if m.re is _SECRET_FLAG_RE and _p_flag_no_secret(m):
            return m.group(0)      # mkdir -p /var/tmp/x, ssh -p 22, docker run -p 8080:80: parents or port
        if not m.group("q") and re.match(r"\(|\$(?:env:)?[A-Za-z_]\w*$", value):
            return m.group(0)      # $pw = $env:ADMIN_PW, $pw = (Get-Secret ...): a variable or a call (tcp-renz)
        if labsecrets.code_value(m.group("sep"), bool(m.group("q")), value, m.string[m.end():m.end() + 1],
                                  variables=False):
            return m.group(0)      # code: getpass.getpass(...), os.environ["X"], password=args.password (T7)
        if not m.group("q") and script_read(value):
            return m.group(0)      # const ak = pm.environment.get(\"ak\") in a JSON string: a read (tcp-x7k2)
        if prose_field(m.string, m.start()) and not secret_shape(value):
            return m.group(0)      # a description field is prose: a plain word after the key word stays (tcp-x7k2)
        if re.fullmatch(r"\[[a-z ]+\d*", value.strip()):
            return m.group(0)      # a token of a wipe before ("[secret]" of a clean copy), cut at its "]"
        if re.fullmatch(r"[^\W\d_]+", value.strip()) and _plain_word(value.strip()):
            return m.group(0)      # "Password: must have 12 characters", "token: expired" carry no secret
        if guard is not None and not m.group("q") and _message_value(m):
            return m.group(0)      # a message of the code about a secret, not a secret (the sweep of 2026-12-05)
        if (guard is not None and not m.group("q") and getattr(guard, "prose", None) is not None
                and guard.prose(m.string, *m.span("value")) and code_prose_value(value)):
            return m.group(0)      # sk: secret_key from the response, token: str in a docstring (ask 2026-12-10-8)
        if keep_names and name_shaped(value):
            counts["secret-shape"] += 1
            return m.group(0)      # secret = "kms_master_key_name": a key name, kept with a warning (B-122)
        if not ok(m, "value"):
            return m.group(0)
        counts["secret"] += 1
        return m.group("key") + m.group("sep") + (m.group("q") or "") + SECRET

    def header(m):
        if _PLACEHOLDER.match(m.group("value")) or not ok(m, "value"):
            return m.group(0)      # Authorization: Bearer {{token}}, $TOKEN: the header names a variable
        counts["secret"] += 1
        return m.group("key") + SECRET

    def userinfo(m):
        if not ok(m, "pw"):
            return m.group(0)
        counts["secret"] += 1
        return m.group("scheme") + m.group("user") + ":" + SECRET + "@"

    def glued(m):
        if not ok(m, "value"):
            return m.group(0)
        counts["secret"] += 1
        return m.group("key") + (m.group("q") if "q" in m.re.groupindex else "") + SECRET + (
            m.group("q") if "q" in m.re.groupindex else "")

    def token(m):
        if not ok(m):
            return m.group(0)
        counts["secret"] += 1
        return SECRET

    text = _AUTH_HEADER_RE.sub(header, text)
    text = _USERINFO_RE.sub(userinfo, text)
    text = _SECRET_FIELD_RE.sub(field, text)
    text = _SET_CALL_RE.sub(field, text)
    text = _SECRET_FLAG_RE.sub(field, text)
    text = _GLUED_PASSWORD_RE.sub(glued, text)
    text = _GLUED_QUOTED_PASSWORD_RE.sub(glued, text)
    text = labsecrets.ps_password_sub(text, counts)
    text = _TOKEN_RE.sub(token, text)
    return wipe_prose_passwords(text, counts, guard)


def wipe_prose_passwords(text: str, counts: Counter, guard=None) -> str:
    """A password given in prose after a password word ("the admin password is X", "Passwort lautet X") replaced
    by [secret], the words around it kept. The rule is the gate's (gate.prose_password_spans), so the commit gate,
    the paste door, awb clean and the intake find the same."""
    from awb import gate

    spans = gate.prose_password_spans(text)
    if guard is not None:
        spans = [(a, b) for a, b in spans if guard(text, a, b)]
        prose = getattr(guard, "prose", None)
        if prose is not None:
            # a word of the code in a comment or a docstring (Base64-encoded password) is no password (ask 2026-12-10-8)
            spans = [(a, b) for a, b in spans if not (prose(text, a, b) and code_prose_value(text[a:b]))]
    for start, end in reversed(spans):
        text = text[:start] + SECRET + text[end:]
        counts["secret"] += 1
    return text


def drop_secret_lines(text: str, counts: Counter, comment: str = "", exempt=frozenset()) -> str:
    """The lines the commit gate still finds a secret, a private key or a token in, removed as a whole. With
    `comment` (the line comment of a code copy: #, REM, --) the line keeps its indentation and becomes that comment,
    so the code around it still parses (tcp-7c7b 2026-11-29). A line of `exempt` (numbers from 1) stays."""
    return drop_lines(text, secret_lines(text) - set(exempt), counts, comment)


def secret_lines(text: str) -> set[int]:
    """The numbers (from 1) of the lines the commit gate finds a secret, a private key or a token in. Only the
    detectors of those classes run: the other classes of the gate were never looked at here."""
    from awb import gate, hooks

    classes = frozenset(hooks.SECRET_CLASSES)
    return {f.line for f in gate._scan_text("clean", text, None, classes=classes)
            if f.cls in classes and f.line > 0}


def drop_lines(text: str, found: set[int], counts: Counter, comment: str = "") -> str:
    """`text` with the lines `found` (numbers from 1) removed as `drop_secret_lines` removes them."""
    if not found:
        return text
    lines = text.split("\n")
    for n in sorted(found):
        if 0 < n <= len(lines):
            line = lines[n - 1]
            indent = line[:len(line) - len(line.lstrip(" \t"))] if comment else ""
            lines[n - 1] = indent + (comment + " " if comment else "") + DROPPED_LINE
            counts["secret line"] += 1
    return "\n".join(lines)


def wipe_log(text: str, tokens: Tokens, counts: Counter) -> str:
    """The users, hosts and addresses of a log, config or ticket replaced by their tokens (the module text)."""
    def sub_value(rx: re.Pattern, cls: str, keep, text: str) -> str:
        def repl(m):
            value = m.group("value")
            a, b = m.span("value")
            trail = len(value) - len(value.rstrip(".,:;!?"))
            if trail and trail < len(value):
                value, b = value[:-trail], b - trail
            if keep(value):
                return m.group(0)
            counts[cls] += 1
            return m.group(0)[:a - m.start()] + tokens.token(cls, value) + m.group(0)[b - m.start():]
        return rx.sub(repl, text)

    text = sub_value(_MAIL_RE, "mail", lambda v: False, text)
    text = sub_value(_URL_USER_RE, "user", _keep_user, text)
    text = _HOME_RE.sub(lambda m: m.group(0) if _keep_user(m.group("value"))
                        else (counts.update(["user"]), m.group("head") + tokens.token("user", m.group("value")))[1],
                        text)
    text = sub_value(_DOMAIN_USER_RE, "user", lambda v: _keep_user(v.split("\\")[-1]) and
                     v.split("\\")[0].casefold() in ("nt authority", "builtin", "nt service", "window manager"), text)
    text = sub_value(_USER_FIELD_RE, "user", _keep_user, text)
    text = sub_value(_USER_FLAG_RE, "user", _keep_user, text)
    for rx in _USER_PHRASE_RES:
        text = sub_value(rx, "user", _keep_user, text)
    text = sub_value(_SYSLOG_RE, "host", _keep_host, text)
    text = sub_value(_HOST_FIELD_RE, "host", lambda v: _keep_host(v) or bool(_IPV4_RE.fullmatch(v)), text)
    text = sub_value(_HOST_PHRASE_RE, "host", lambda v: _keep_host(v) or bool(_IPV4_RE.fullmatch(v)), text)
    text = sub_value(_INTERNAL_HOST_RE, "host", _keep_host, text)

    def ip(m):
        value = m.group(0)
        if _ip_kept(value, m.string, m.start()):
            return value
        counts["ip"] += 1
        return tokens.token("ip", value)

    text = _IPV4_RE.sub(ip, text)
    text = _IPV6_RE.sub(ip, text)
    # the display name in front of a wiped mail address ("Name <[mail 1]>") is that person's
    text = sub_value(_NAME_MAIL_RE, "person", lambda v: False, text)
    return text


_CODE_FIRST = frozenset("com org net io de eu ch at nl fr uk be it es se dk no fi pl cz java javax jakarta sun "
                        "android androidx kotlin kotlinx scala groovy akka".split())
_CODE_LAST = frozenset("java class kt scala groovy py pyc js ts go rb php cs cpp h hpp c rs sh ps1 bat cmd yaml yml "
                       "json xml conf cfg ini toml properties log txt md sql jar war ear so dll exe run main "
                       "init start stop call invoke apply execute handle process".split())


def _code_identifier(value: str) -> bool:
    """A dotted name of code, not a host: a reverse domain package path (com.vendor.app.Main.run, three labels or
    more after com, org, java ...), or a dotted name that ends in a file suffix or a method word."""
    if "://" in value or "/" in value or "@" in value:
        return False
    labels = value.strip(".").split(".")
    if any("_" in label for label in labels):        # no host label holds an underscore: a resource address
        return True
    if len(labels) >= 3 and labels[0].casefold() in _CODE_FIRST:
        return True
    return len(labels) >= 2 and (labels[-1].casefold() in _CODE_LAST
                                 or any(re.search(r"[a-z][A-Z]", label) for label in labels))


def log_view(engine) -> None:
    """The engine of a log run: the url hits that are names of code and the address hits that stand after a version
    word are left out (rpm 4.18.1.1, com.vendor.app.Main.run); every other class of the engine stays."""
    original = engine.spans

    def spans(text, candidates=True):
        names, structured = original(text, candidates)
        kept = []
        for s in structured:
            value = text[s.start:s.end]
            if s.cls == "url" and (_code_identifier(value) or re.match(r"\.[A-Za-z_$]", text[s.end:s.end + 2])
                                   or (s.start and text[s.start - 1] == ".")):
                continue      # a dotted name of code goes on after the hit: java.net.ConnectException
            if s.cls == "ip" and _VERSION_BEFORE.search(text[max(0, s.start - 12):s.start]):
                continue
            kept.append(s)
        return names, kept

    engine.spans = spans
