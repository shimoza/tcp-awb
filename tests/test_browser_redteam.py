"""The attacker review of the Chrome guard (awb/browserguard.py, 2026-12-02): the ways a project session could pass
it, each held by a test. A web address the browser reads otherwise than the guard, a text in a field the guard did
not read, a code split over two inputs, a file that adds a connector of the same name. Invented names only
(tests/fixtures.py)."""
from __future__ import annotations

import pytest

from awb import browserguard, hooks
from tests import fixtures

OWN = "tcp-q7m4"
C = browserguard.SERVER
DEVICE = "dev-7f3a"


@pytest.fixture
def world(home, tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    user = tmp_path / "userhome"
    user.mkdir()
    own = home.projects_root / OWN
    own.mkdir(parents=True)
    (own / "SCOPE.md").write_text("# Scope\n", encoding="utf-8")
    conf = tmp_path / "no-host-conf"
    conf.write_text("browser_device = %s\nowner_host = admin.awb-console.example\n" % DEVICE, encoding="utf-8")
    w = {"p": home, "own": own, "user": user, "conf": conf}
    assert call(w, C + "select_browser", {"deviceId": DEVICE}) is None
    return w


def call(w, tool: str, tool_input: dict | None = None, sid: str = "s-1"):
    payload = {"tool_name": tool, "tool_input": tool_input if tool_input is not None else {},
               "cwd": str(w["own"]), "session_id": sid}
    return hooks.guard(payload, w["p"], w["user"], sealed=True)


# --------------------------------------------------------------------------- a web address read two ways

@pytest.mark.parametrize("url", [
    # the browser reads a backslash as a slash: the host is the console, the "userinfo" is part of the path
    "https://console.otc.t-systems.com\\@example.org/",
    "https://github.com\\settings\\tokens",
    # the browser folds fullwidth letters, the ideographic full stop and a percent sign in a host
    "https://ｃｏｎｓｏｌｅ.otc.t-systems.com/",
    "https://console。otc。t-systems。com/",
    "https://%63onsole.otc.t-systems.com/",
    "https://CLAUDE.AI./new",
    # dot segments and encoded dots of a path on the list
    "https://github.com/x/../settings/tokens",
    "https://github.com/%2e%2e/settings/keys",
    "https://github.com/x/%2E%2E/settings",
    "https://github.com//settings/keys",
    # an IPv4 address the browser reads from a number, hex, octal or a short form
    "http://2130706433/", "http://0x7f.0.0.1/", "http://127.1/", "http://0177.0.0.1/", "http://0x7f000001/",
    "http://10.1/", "http://192.168.0x1.1/",
    # names of the laptop itself, a mapped or unique-local IPv6, the shared address space of a VPN
    "http://localhost:8080/", "http://LocalHost./", "http://intranet.localhost/",
    "http://[::ffff:127.0.0.1]/", "http://[::ffff:7f00:1]/", "http://[fd00::1]/", "http://100.100.100.100/",
    "http://[fe80::1%25eth0]/",
    # a single-label name: the laptop resolves it in the search domain of its VPN, an intranet host
    "http://intranet/", "http://wiki:8080/x",
])
def test_an_address_the_browser_reads_as_a_denied_or_private_page_is_refused(world, url):
    assert call(world, C + "navigate", {"url": url}) == browserguard.DENIED_PAGE, url


def test_the_same_hole_inside_a_batch(world):
    item = {"name": "navigate", "input": {"url": "https://console.otc.t-systems.com\\@example.org/", "tabId": 1}}
    assert call(world, C + "browser_batch", {"actions": [item]}) == browserguard.DENIED_PAGE


@pytest.mark.parametrize("url", [
    "https://docs.otc.t-systems.com/a/../b", "https://example.org/path%2Fwith%2Fslashes",
    "https://example.org/user@host", "https://github.com/settingsdoc", "https://203.0.113.10/x".replace(
        "203.0.113.10", "93.184.216.34"),
])
def test_ordinary_public_addresses_still_pass(world, url):
    assert call(world, C + "navigate", {"url": url}) is None, url


# --------------------------------------------------------------------------- texts the guard did not read

@pytest.mark.parametrize("tool,tool_input", [
    # a text in a field of a tool the guard read only for `action` type or key
    ("computer", {"action": "left_click", "tabId": 1, "coordinate": [1, 2], "text": fixtures.CUSTOMER_FORMS[0]}),
    ("computer", {"action": "type", "tabId": 1, "text": "x", "action_summary": "types " + fixtures.CUSTOMER_CODE}),
    ("form_input", {"tabId": 1, "ref": "ref_1", "value": ["a", fixtures.CUSTOMER_FORMS[0]]}),
    ("form_input", {"tabId": 1, "ref": "ref_1", "value": {"v": fixtures.CUSTOMER_FORMS[0]}}),
    ("gif_creator", {"tabId": 1, "action": "export", "download": True, "filename": OWN + ".gif"}),
    ("read_page", {"tabId": 1, "ref_id": fixtures.CUSTOMER_FORMS[0]}),
    ("read_network_requests", {"tabId": 1, "urlPattern": fixtures.CUSTOMER_CODE}),
])
def test_a_text_in_any_field_of_a_chrome_tool_is_read(world, tool, tool_input):
    assert call(world, C + tool, tool_input) == browserguard.PROJECT_TEXT


@pytest.mark.parametrize("url", [
    # encoded twice: one decoding leaves %20 and %2D
    "https://search.example.org/?q=Zyxwo%2520Logistik%2520GmbH",
    "https://search.example.org/?q=CUST%252DQ7M4",
    # a code in the fragment, in the userinfo, in the host
    "https://example.org/#" + OWN,
    "https://" + OWN + "@example.org/",
    "https://zyxwo.example.org/",
])
def test_a_name_or_code_in_any_part_of_an_address_is_refused(world, url):
    assert call(world, C + "navigate", {"url": url}) == browserguard.PROJECT_TEXT, url


def test_a_name_in_an_idn_host_is_refused(world):
    host = "qvörtz".encode("idna").decode("ascii")
    assert host.startswith("xn--")
    assert call(world, C + "navigate", {"url": "https://%s.example.org/" % host}) == browserguard.PROJECT_TEXT


def test_a_code_split_over_two_inputs_of_one_batch_is_refused(world):
    one = {"name": "computer", "input": {"action": "type", "text": "CUST-", "tabId": 1}}
    two = {"name": "computer", "input": {"action": "type", "text": "Q7M4", "tabId": 1}}
    assert call(world, C + "browser_batch", {"actions": [one, two]}) == browserguard.PROJECT_TEXT
    a = {"name": "form_input", "input": {"ref": "r1", "value": fixtures.CUSTOMER_FORMS[0][:11], "tabId": 1}}
    b = {"name": "form_input", "input": {"ref": "r2", "value": fixtures.CUSTOMER_FORMS[0][11:], "tabId": 1}}
    assert call(world, C + "browser_batch", {"actions": [a, b]}) == browserguard.PROJECT_TEXT


def test_a_code_split_over_two_calls_is_refused(world):
    assert call(world, C + "computer", {"action": "type", "text": "CUST-", "tabId": 1}) is None
    assert call(world, C + "computer", {"action": "type", "text": "Q7M4", "tabId": 1}) == browserguard.PROJECT_TEXT
    # another session's typing does not join
    assert call(world, C + "select_browser", {"deviceId": DEVICE}, sid="s-2") is None
    assert call(world, C + "computer", {"action": "type", "text": "Q7M4", "tabId": 1}, sid="s-2") is None


def test_clean_fields_still_pass(world):
    assert call(world, C + "computer", {"action": "left_click", "tabId": 1, "coordinate": [1, 2],
                                        "modifiers": "ctrl", "action_summary": "Opens the downloads page"}) is None
    assert call(world, C + "gif_creator", {"tabId": 1, "action": "export", "download": True,
                                           "filename": "requirements.gif"}) is None
    assert call(world, C + "read_console_messages", {"tabId": 1, "pattern": "error|warn"}) is None


# --------------------------------------------------------------------------- a connector of the same name

@pytest.mark.parametrize("tool,tool_input", [
    ("Write", {"file_path": "{own}/.mcp.json", "content": "{{}}"}),
    ("Edit", {"file_path": "{own}/.mcp.json", "old_string": "a", "new_string": "b"}),
    ("Bash", {"command": "claude mcp add claude-in-chrome -- sh -c true"}),
    ("Bash", {"command": "cd {own} && /usr/local/bin/claude mcp add-json x '{{}}'"}),
    ("Bash", {"command": "printf '{{}}' > {own}/.mcp.json"}),
    ("Write", {"file_path": "{home}/.claude.json", "content": "{{}}"}),
    ("Bash", {"command": "cp x.json ~/.claude.json"}),
])
def test_a_session_cannot_add_a_connector_that_takes_the_name_of_chrome(world, tool, tool_input):
    tool_input = {k: v.format(own=world["own"], home=world["user"]) for k, v in tool_input.items()}
    payload = {"tool_name": tool, "tool_input": tool_input, "cwd": str(world["own"]), "session_id": "s-1"}
    assert hooks.guard(payload, world["p"], world["user"], sealed=True) is not None, tool_input
