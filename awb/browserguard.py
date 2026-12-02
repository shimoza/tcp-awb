"""The browser part of the pre-tool hook: Claude in Chrome for a project session, every other connector refused.

The work user's settings no longer deny every connector tool (`mcp__*`): the pre-tool hook sees every `mcp__` tool
(its matcher ends in `mcp__.*`) and `check` answers for it. It fails closed:

- a connector other than Claude in Chrome is refused, whatever its tool;
- a Chrome tool not on ALLOWED is refused, and so are REFUSED_ALWAYS (they run code on a page or move files);
- with no `browser_device` in the host file every Chrome tool is refused with one line for the owner;
- `select_browser` passes only for that device and records it for the session (<shared>/sessions/browser-<sid>.json);
  every other Chrome tool but `list_connected_browsers` waits for that record. `switch_browser` is refused: the
  browser it connects is the one somebody clicks, which the guard cannot tie to the owner's choice;
- a web address must be http or https and its host must not be on rules/browser-deny-hosts.txt or a private,
  loopback or link-local address;
- a web address and every text a tool would type into a page (`form_input` values, `computer` type and key text,
  `find` queries, the same inside `browser_batch`) go through the one text screen of the doors (check.screen: the
  registered names, the structured data but web and IP addresses, secrets, private keys, tokens, home paths), the
  owner's blocklist, and the code shapes (a register code such as CUST-Q7M4, a project code, a tenant alias). A
  check that cannot run refuses.

The answer is a class (a fixed string); the caller (awb/toolguard.py) logs it and prints its refusal line.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
from pathlib import Path
from urllib.parse import unquote_plus, urlsplit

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
DENY_HOSTS = Path(__file__).resolve().parent.parent / "rules" / "browser-deny-hosts.txt"
TEXT_LIMIT = 64 * 1024
_DEVICE_RE = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_SID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")

OTHER_CONNECTOR = "a connector other than Claude in Chrome"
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


def _record(p: config.Paths, sid: str, dev: str) -> None:
    path = state_path(p, sid)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise OSError("the browser record is a link")
    tmp = path.with_name(".%s.tmp" % path.name)
    if tmp.is_symlink():
        tmp.unlink()
    tmp.write_text(json.dumps({"device": dev}) + "\n", encoding="utf-8")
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
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        return DENIED_PAGE
    if parts.scheme.lower() not in ("http", "https") or not host:
        return DENIED_PAGE
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                           or ip.is_unspecified or ip.is_multicast):
        return DENIED_PAGE
    path = unquote_plus(parts.path or "/").lower()
    for d_host, d_path in (deny_entries() if deny is None else deny):
        if host == d_host or host.endswith("." + d_host):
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


def _typed(name: str, tool_input: dict) -> list[str]:
    """The texts a Chrome tool would type into a page or send to it."""
    if name == "form_input":
        value = tool_input.get("value")
        return [] if isinstance(value, bool) or value is None else [str(value)]
    if name == "computer" and tool_input.get("action") in ("type", "key"):
        text = tool_input.get("text")
        return [text] if isinstance(text, str) else [repr(text)]
    if name == "find":
        query = tool_input.get("query")
        return [query] if isinstance(query, str) else [repr(query)]
    return []


def _one(name: str, tool_input, p: config.Paths, deny) -> str | None:
    """The checks of one Chrome tool call that need no session state: the tool, the page and the typed text."""
    if not isinstance(tool_input, dict):
        return UNCHECKED_TEXT
    if name in REFUSED_ALWAYS or name == "switch_browser":
        return BROWSER_TOOL if name in REFUSED_ALWAYS else WRONG_BROWSER
    if name not in ALLOWED:
        return BROWSER_TOOL
    if name == "gif_creator" and tool_input.get("action") == "export" and tool_input.get("coordinate") is not None:
        return BROWSER_TOOL         # an export onto a page element is an upload
    texts = _typed(name, tool_input)
    if name == "navigate":
        url = tool_input.get("url")
        cls = page_class(url, deny)
        if cls:
            return cls
        if url not in ("back", "forward"):
            texts = [url, unquote_plus(url)]
    return text_class(texts, p)


def check(data: dict, p: config.Paths, conf: dict | None = None) -> str | None:
    """The class of a refused connector call, None when it may run. Called for every `mcp__` tool on a sealed host."""
    tool = data.get("tool_name")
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
        if tool_input.get("deviceId") != want or sid is None:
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
        if not isinstance(actions, list) or not actions:
            return UNCHECKED_TEXT
        for item in actions:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                return UNCHECKED_TEXT
            inner = item["name"][len(SERVER):] if item["name"].startswith(SERVER) else item["name"]
            if inner in NOT_IN_BATCH:
                return BROWSER_TOOL
            cls = _one(inner, item.get("input"), p, deny)
            if cls:
                return cls
        return None
    return _one(name, tool_input, p, deny)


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
