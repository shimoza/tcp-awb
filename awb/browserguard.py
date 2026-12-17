"""The browser part of the pre-tool hook: Claude in Chrome for a project session, every other connector refused.

The work user's settings no longer deny every connector tool (`mcp__*`): the pre-tool hook sees every `mcp__` tool
(its matcher ends in `mcp__.*`) and `check` answers for it. It fails closed:

- a connector other than Claude in Chrome is refused, whatever its tool;
- a Chrome tool not on ALLOWED is refused, and so are REFUSED_ALWAYS (they run code on a page or move files);
- with no `browser_device` in the host file every Chrome tool is refused with one line for the owner;
- `select_browser` passes only for that device and records it for the session (<shared>/sessions/browser-<sid>.json);
  every other Chrome tool but `list_connected_browsers` waits for that record. `switch_browser` is refused: the
  browser it connects is the one somebody clicks, which the guard cannot tie to the owner's choice;
- a web address is read the way Chrome reads it (`browser_url`: backslashes, encoded and fullwidth hosts, dot
  segments, number forms of IPv4); it must be http or https, its host must not be on rules/browser-deny-hosts.txt,
  an address that is not global, localhost or a single-label name (an intranet host of the laptop's network);
- a web address (also decoded and with its host in Unicode) and every string field of every Chrome tool, the same
  inside `browser_batch`, go through the one text screen of the doors (check.screen: the
  registered names, the structured data but web and IP addresses, secrets, private keys, tokens, home paths), the
  owner's blocklist, and the code shapes (a register code such as CUST-Q7M4, a project code, a tenant alias). The
  typed texts (`form_input` values, `computer` type and key text) are also read joined, across the items of a batch
  and with the last TAIL characters the session typed before, so a code split over two inputs is read whole. A
  check that cannot run refuses.

What the guard cannot hold (attacker review 2026-12-02): a session that means to leak can still spell or encode a
name in a way no screen reads, a click on a link or a redirect reaches a page of the deny list without `navigate`,
and the browser the extension acts in is its own choice, not the record's. The real limits are the separate Chrome
profile without the owner's sign-ins and the owner's account settings.

The answer is a class (a fixed string); the caller (awb/toolguard.py) logs it and prints its refusal line.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote, unquote_plus

from awb import rulesdir
from awb import codes, config

SERVER = "mcp__claude-in-chrome__"
ALLOWED = frozenset((
    "list_connected_browsers", "select_browser", "tabs_context_mcp", "tabs_create_mcp", "tabs_close_mcp",
    "navigate", "read_page", "get_page_text", "find", "form_input", "computer", "resize_window",
    "read_console_messages", "read_network_requests", "gif_creator", "browser_batch",
))
"""The Chrome tools a project session may call (each still meets the checks below)."""
REFUSED_ALWAYS = ("javascript_tool", "file_upload", "upload_image")
"""Chrome tools that run code on a page or move a file into it; also in the work user's deny list."""
NOT_IN_BATCH = ("browser_batch", "select_browser", "switch_browser", "list_connected_browsers")
CONF_KEY = "browser_device"
"""The host file key (/etc/awb/paths.conf) that names the one browser a session may use: its deviceId as
list_connected_browsers shows it."""
DENY_HOSTS = rulesdir.RULES_DIR / "browser-deny-hosts.txt"
TEXT_LIMIT = 64 * 1024
_DEVICE_RE = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_SID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")

OTHER_CONNECTOR = "a connector other than Claude in Chrome"
APP_LOCAL = frozenset({"mcp__ccd_turn__update_plan"})
"""Tools of the desktop app that only change its own view of the session (the task list) and reach nothing outside:
they pass by their exact name (dev ask 2026-12-17-tcp-bqxi-6). Every other connector stays refused."""
BROWSER_TOOL = "a browser tool that runs code on a page or moves a file"
NO_BROWSER = "a browser the owner has not named"
NOT_SELECTED = "a browser this session has not selected"
WRONG_BROWSER = "a browser other than the one the owner named"
DENIED_PAGE = "a page the browser may not open"
PROJECT_TEXT = "project content in a text for a page"
UNCHECKED_TEXT = "a text for a page the name check could not read"
CLASSES = (OTHER_CONNECTOR, BROWSER_TOOL, NO_BROWSER, NOT_SELECTED, WRONG_BROWSER, DENIED_PAGE, PROJECT_TEXT,
           UNCHECKED_TEXT)


def is_connector(tool) -> bool:
    return isinstance(tool, str) and tool.startswith("mcp__")


def is_browser(tool) -> bool:
    return isinstance(tool, str) and tool.startswith(SERVER)


def device(conf: dict | None = None) -> str | None:
    """The deviceId the owner named in the host file, None when none or not of the shape of an id."""
    conf = config.host_conf() if conf is None else conf
    value = (conf.get(CONF_KEY) or "").strip()
    return value if _DEVICE_RE.fullmatch(value) else None


# --------------------------------------------------------------------------- the selected browser of a session

def state_path(p: config.Paths, sid: str) -> Path:
    return p.shared / "sessions" / ("browser-%s.json" % sid)


def _sid(data: dict) -> str | None:
    sid = data.get("session_id")
    return sid if isinstance(sid, str) and _SID_RE.fullmatch(sid) else None


def selected(p: config.Paths, sid: str | None) -> str | None:
    if sid is None:
        return None
    path = state_path(p, sid)
    try:
        if path.is_symlink():
            return None
        value = json.loads(path.read_text(encoding="utf-8")).get("device")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) else None


def _record(p: config.Paths, sid: str, dev: str, tail: str = "") -> None:
    path = state_path(p, sid)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise OSError("the browser record is a link")
    tmp = path.with_name(".%s.tmp" % path.name)
    if tmp.is_symlink():
        tmp.unlink()
    tmp.write_text(json.dumps({"device": dev, "tail": tail} if tail else {"device": dev}) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------- pages

def deny_entries(path: Path | None = None) -> list[tuple[str, str]]:
    """(host, path prefix) of each line of the deny file; the prefix is "" for a whole host."""
    out = []
    text = (path or DENY_HOSTS).read_text(encoding="utf-8")
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip().lower()
        if not line:
            continue
        host, _, rest = line.partition("/")
        out.append((host.rstrip("."), "/" + rest if rest else ""))
    return out


_DOTS = str.maketrans({"\u3002": ".", "\uff0e": ".", "\uff61": "."})
_SCHEME_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*)://")


def _ipv4(host: str):
    """The IPv4 address a browser reads from `host` (a number, hex, octal or a short form such as 127.1), None for a
    domain name, False for a host that ends in a number but is no address (the browser refuses it)."""
    parts = host.split(".")
    if len(parts) > 1 and parts[-1] == "":
        parts = parts[:-1]
    if not re.fullmatch(r"[0-9]+|0[xX][0-9A-Fa-f]*", parts[-1]):
        return None
    if len(parts) > 4:
        return False
    nums = []
    for part in parts:
        if re.fullmatch(r"0[xX][0-9A-Fa-f]*", part):
            nums.append(int(part[2:] or "0", 16))
        elif re.fullmatch(r"0[0-7]+", part):
            nums.append(int(part, 8))
        elif re.fullmatch(r"[0-9]+", part):
            nums.append(int(part, 10))
        else:
            return False
    if any(n > 255 for n in nums[:-1]) or nums[-1] >= 256 ** (5 - len(nums)):
        return False
    value = nums[-1]
    for i, n in enumerate(nums[:-1]):
        value += n << (8 * (3 - i))
    return ipaddress.IPv4Address(value)


def _not_public(ip) -> bool:
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    return not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified


def _host_forms(host: str) -> tuple[str, str]:
    """(the host as the browser compares it, the same with each punycode label decoded) for a host already folded."""
    labels = []
    for label in host.split("."):
        if label.startswith("xn--"):
            try:
                label = label[4:].encode("ascii").decode("punycode")
            except (UnicodeError, ValueError):
                pass
        labels.append(label)
    return host, ".".join(labels)


def browser_url(url: str):
    """(host, path, unicode host) of a web address the way Chrome reads it, None for one it refuses or the guard
    cannot read. Chrome drops tabs and line breaks, reads a backslash as a slash, skips extra slashes after the
    scheme, takes the userinfo up to the last @ of the authority, decodes percent signs in the host, folds the
    host by NFKC (fullwidth letters, the ideographic full stop) and reads a number, hex or octal host as IPv4."""
    url = re.sub(r"[\t\n\r]", "", url).strip("\x00\x01\x02\x03\x04\x05\x06\x07\x08\x0b\x0c\x0e\x0f"
                                                "\x10\x11\x12\x13\x14\x15\x16\x17\x18\x19\x1a\x1b\x1c"
                                                "\x1d\x1e\x1f ")
    m = _SCHEME_RE.match(url)
    if m is None or m.group(1).lower() not in ("http", "https"):
        return None
    rest = url[m.end():].lstrip("/\\")
    cut = re.search(r"[/\\?#]", rest)
    authority, tail = (rest[:cut.start()], rest[cut.start():]) if cut else (rest, "")
    hostport = authority.rpartition("@")[2]
    if hostport.startswith("["):
        close = hostport.find("]")
        if close < 0:
            return None
        inner = unquote(hostport[1:close]).split("%", 1)[0]
        try:
            ip = ipaddress.IPv6Address(inner)
        except ValueError:
            return None
        if _not_public(ip):
            return None
        host = str(ip)
        uhost = host
    else:
        host = unquote(hostport.rpartition(":")[0] if ":" in hostport else hostport)
        host = unicodedata.normalize("NFKC", host).translate(_DOTS).lower()
        host = unicodedata.normalize("NFKC", host).rstrip(".")
        if not host or not re.fullmatch(r"[\w.-]+", host) or ".." in host:
            return None
        ip = _ipv4(host)
        if ip is False or (ip is not None and _not_public(ip)):
            return None
        if ip is not None:
            host = str(ip)
        elif "." not in host or host == "localhost" or host.endswith(".localhost"):
            return None             # a name of the laptop or of the network it sits in (a VPN search domain)
        host, uhost = _host_forms(host)
    path = re.split(r"[?#]", tail, maxsplit=1)[0].replace("\\", "/")
    out = []
    for seg in _unquote_all(path).lower().replace("\\", "/").split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if out:
                out.pop()
            continue
        out.append(seg)
    return host, "/" + "/".join(out), uhost


def _unquote_all(text: str) -> str:
    for _ in range(5):
        new = unquote(text)
        if new == text:
            break
        text = new
    return text


def page_class(url, deny: list[tuple[str, str]] | None = None) -> str | None:
    """DENIED_PAGE for a web address the browser may not open, None for one it may."""
    if not isinstance(url, str) or not url.strip() or len(url) > TEXT_LIMIT:
        return DENIED_PAGE
    url = url.strip()
    if url in ("back", "forward"):
        return None
    if "://" not in url and not re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", url):
        url = "https://" + url
    elif "://" not in url:
        return DENIED_PAGE          # javascript:, data:, file: without slashes, about:, chrome: and the like
    read = browser_url(url)
    if read is None:
        return DENIED_PAGE
    host, path, uhost = read
    for d_host, d_path in (deny_entries() if deny is None else deny):
        for h in (host, uhost):
            if h == d_host or h.endswith("." + d_host):
                if not d_path or path == d_path or path.startswith(d_path.rstrip("/") + "/"):
                    return DENIED_PAGE
    return None


def _own_hosts(conf: dict | None) -> list[tuple[str, str]]:
    """The Workbench's own web side, from the host file: the domain of `owner_host` (the owner console and the
    portal live under it). Kept out of the repository file, which names no host of this installation."""
    conf = config.host_conf() if conf is None else conf
    host = (conf.get("owner_host") or "").strip().rstrip(".").lower()
    if not host:
        return []
    labels = host.split(".")
    return [(".".join(labels[1:]) if len(labels) > 2 else host, "")]


# --------------------------------------------------------------------------- texts

_CODE_RES = (codes.PLACEHOLDER_RE, codes.PROJECT_RE, codes.TENANT_RE)


def _code_hit(text: str) -> bool:
    folded = codes.fold_for_codes(text)
    return any(r.search(t) for r in _CODE_RES for t in (text, folded))


def text_class(texts: list[str], p: config.Paths) -> str | None:
    """PROJECT_TEXT when one of `texts` carries a code, a registered name, structured data other than a web or IP
    address, a secret or a home path; UNCHECKED_TEXT when the check cannot run; None when all are clean."""
    texts = [t for t in texts if t]
    if not texts:
        return None
    if any(len(t) > TEXT_LIMIT for t in texts):
        return UNCHECKED_TEXT
    if any(_code_hit(t) for t in texts):
        return PROJECT_TEXT
    try:
        from awb import check, gate, hooks

        block = gate.DETECTORS.get("blocklist")
        if block is not None and any(block(t) for t in texts):
            return PROJECT_TEXT
        hooks._require_register(check, p.register)
        names = check.checker(p.register, rate_wait=hooks.HOOK_RATE_WAIT)
        for t in texts:
            if check.screen(t, names, allow=("ip", "url")).found:
                return PROJECT_TEXT
    except Exception:
        return UNCHECKED_TEXT
    return None


def _strings(value, depth: int = 0) -> list[str]:
    """Every text inside a tool input: the guard reads every field, not only the ones it knows to be typed, since
    a field the extension reads otherwise (or adds later) would carry project content past a narrower list."""
    if depth > 8:
        return ["\x00" * (TEXT_LIMIT + 1)]       # too deep to read: refused as unchecked
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [t for k, v in value.items() for t in _strings(k, depth + 1) + _strings(v, depth + 1)]
    if isinstance(value, (list, tuple)):
        return [t for v in value for t in _strings(v, depth + 1)]
    return []


def _typed(name: str, tool_input: dict) -> list[str]:
    """The texts a Chrome tool would type into a page: they are joined across the calls of a session, so a code
    split over two inputs is read whole."""
    if name == "form_input":
        return _strings(tool_input.get("value"))
    if name == "computer" and tool_input.get("action") in ("type", "key"):
        return _strings(tool_input.get("text"))
    return []


def _texts(name: str, tool_input: dict) -> list[str]:
    """Every text of one Chrome tool call to screen: each string value but the address of `navigate`, which is
    screened as written, decoded until it no longer changes and with its host in Unicode."""
    out = []
    for key, value in tool_input.items():
        if name == "navigate" and key == "url" and isinstance(value, str):
            out += [value, _unquote_all(value), unquote_plus(_unquote_all(value))]
            read = browser_url(value if "://" in value else "https://" + value)
            if read is not None:
                out.append(read[2])
            continue
        out += _strings(value)
    return list(dict.fromkeys(out))


def _one(name: str, tool_input, deny) -> str | None:
    """The checks of one Chrome tool call that need no session state and no name check: the tool and the page."""
    if not isinstance(tool_input, dict):
        return UNCHECKED_TEXT
    if name in REFUSED_ALWAYS or name == "switch_browser":
        return BROWSER_TOOL if name in REFUSED_ALWAYS else WRONG_BROWSER
    if name not in ALLOWED:
        return BROWSER_TOOL
    if name == "gif_creator" and tool_input.get("action") == "export" and tool_input.get("coordinate") is not None:
        return BROWSER_TOOL         # an export onto a page element is an upload
    if name == "navigate":
        return page_class(tool_input.get("url"), deny)
    return None


TAIL = 64
"""The characters of a session's last typed texts kept with its browser record, joined before the next text."""


def _tail(p: config.Paths, sid: str) -> str:
    try:
        value = json.loads(state_path(p, sid).read_text(encoding="utf-8")).get("tail")
    except (OSError, ValueError, AttributeError):
        return ""
    return value[-TAIL:] if isinstance(value, str) else ""


def _keep_tail(p: config.Paths, sid: str, dev: str, tail: str) -> None:
    try:
        _record(p, sid, dev, tail[-TAIL:])
    except OSError:
        pass


def check(data: dict, p: config.Paths, conf: dict | None = None) -> str | None:
    """The class of a refused connector call, None when it may run. Called for every `mcp__` tool on a sealed host."""
    tool = data.get("tool_name")
    if tool in APP_LOCAL:
        return None
    if not is_browser(tool):
        return OTHER_CONNECTOR
    name = tool[len(SERVER):]
    if name in REFUSED_ALWAYS:
        return BROWSER_TOOL
    want = device(conf)
    if want is None:
        return NO_BROWSER
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return UNCHECKED_TEXT
    sid = _sid(data)
    if name == "select_browser":
        if tool_input.get("deviceId") != want or sid is None or set(tool_input) - {"deviceId"}:
            return WRONG_BROWSER
        _record(p, sid, want)
        return None
    if name == "list_connected_browsers":
        return None
    if name == "switch_browser":
        return WRONG_BROWSER
    if selected(p, sid) != want:
        return NOT_SELECTED
    deny = deny_entries() + _own_hosts(conf)
    if name == "browser_batch":
        actions = tool_input.get("actions")
        if not isinstance(actions, list) or not actions or set(tool_input) - {"actions"}:
            return UNCHECKED_TEXT
        calls = []
        for item in actions:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or set(item) - {"name", "input"}:
                return UNCHECKED_TEXT
            inner = item["name"][len(SERVER):] if item["name"].startswith(SERVER) else item["name"]
            if inner in NOT_IN_BATCH:
                return BROWSER_TOOL
            calls.append((inner, item.get("input")))
    else:
        calls = [(name, tool_input)]
    texts, typed = [], []
    for inner, inner_input in calls:
        cls = _one(inner, inner_input, deny)
        if cls:
            return cls
        texts += _texts(inner, inner_input)
        typed += _typed(inner, inner_input)
    if typed:
        tail = _tail(p, sid)
        joined = tail + "".join(typed)
        texts += [joined, tail + " ".join(typed)]
    cls = text_class(texts, p)
    if cls is None and typed:
        _keep_tail(p, sid, want, joined)
    return cls


def refusal(cls: str) -> str:
    if cls == OTHER_CONNECTOR:
        return "refused: a project session uses no connector but Claude in Chrome."
    if cls == NO_BROWSER:
        return ("refused: the owner has not named a browser for project sessions. Owner: run "
                "list_connected_browsers in your own session and set `%s = <deviceId>` in /etc/awb/paths.conf "
                "(a separate Chrome profile without your own sign-ins)." % CONF_KEY)
    if cls == NOT_SELECTED:
        return ("refused: select the owner's browser first: list_connected_browsers, then select_browser with the "
                "deviceId the owner named.")
    if cls == WRONG_BROWSER:
        return ("refused: a project session uses only the browser the owner named, by select_browser with its "
                "deviceId; switch_browser is never used.")
    if cls == BROWSER_TOOL:
        return ("refused: this browser tool can run code on a page or move a file (javascript_tool, file_upload, "
                "upload_image, a GIF export onto a page), or is not one the Workbench knows.")
    if cls == DENIED_PAGE:
        return ("refused: this page is on the Workbench's browser deny list (consoles, sign-in, mail and account "
                "pages, private addresses) or is not an http or https address.")
    if cls == PROJECT_TEXT:
        return ("refused: the text for the page carries project content (a name, a code, a secret or a home path). "
                "Never type project content, customer data or codes into a page.")
    return "refused: the name check could not read the text for the page, so nothing is typed. Try again later."
