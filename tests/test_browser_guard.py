"""Claude in Chrome for project sessions (awb/browserguard.py, 2026-12-02): the pre-tool hook passes the Chrome tools
of the one browser the owner named and refuses every other connector, the tools that run code or move a file, the
pages of the deny list and every text for a page that carries project content. Invented names only
(tests/fixtures.py)."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest

from awb import browserguard, hooks, status_shape, toolguard
from awb.tcp import owner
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
    return {"p": home, "own": own, "user": user, "conf": conf}


def call(w, tool: str, tool_input: dict | None = None, sid: str = "s-1", sealed: bool = True):
    payload = {"tool_name": tool, "tool_input": tool_input if tool_input is not None else {},
               "cwd": str(w["own"]), "session_id": sid}
    return hooks.guard(payload, w["p"], w["user"], sealed=sealed)


def selected(w, sid: str = "s-1"):
    assert call(w, C + "select_browser", {"deviceId": DEVICE}, sid) is None


# --------------------------------------------------------------------------- connectors and tools

def test_every_connector_but_chrome_is_refused_on_a_sealed_host_and_passes_on_an_architects_own(world):
    for tool in ("mcp__another-server__read", "mcp__claude-in-chrome", "mcp__x"):
        assert call(world, tool) == browserguard.OTHER_CONNECTOR
        assert call(world, tool, sealed=False) is None
    assert "no connector but Claude in Chrome" in toolguard.refusal(browserguard.OTHER_CONNECTOR)


def test_the_tools_that_run_code_or_move_a_file_are_refused_always(world):
    selected(world)
    for name in browserguard.REFUSED_ALWAYS:
        assert call(world, C + name, {"text": "x"}) == browserguard.BROWSER_TOOL
    assert call(world, C + "shortcuts_execute", {}) == browserguard.BROWSER_TOOL       # not on the allowlist
    assert call(world, C + "gif_creator", {"action": "export", "coordinate": [1, 2], "tabId": 1}) == \
        browserguard.BROWSER_TOOL
    assert call(world, C + "gif_creator", {"action": "export", "download": True, "tabId": 1}) is None
    for name in ("read_page", "get_page_text", "tabs_context_mcp", "tabs_create_mcp", "tabs_close_mcp",
                 "resize_window", "read_console_messages", "read_network_requests"):
        assert call(world, C + name, {"tabId": 1}) is None, name


def test_the_deny_list_of_the_work_user_holds_the_three_tools(world):
    assert {C + n for n in browserguard.REFUSED_ALWAYS} <= set(hooks.DENIED_TOOLS)
    assert "mcp__*" not in hooks.DENIED_TOOLS
    assert re.fullmatch(hooks.GUARD_MATCHER, C + "navigate") and re.fullmatch(hooks.GUARD_MATCHER, "mcp__x__y")
    assert "mcp__.*" not in hooks.GUARD_TOOLS


def test_the_build_guard_refuses_every_connector():
    assert toolguard.build_guard({"tool_name": C + "navigate", "tool_input": {}}) == toolguard.OUTSIDE_BUILD


# --------------------------------------------------------------------------- the browser of the session

def test_with_no_browser_named_every_chrome_tool_is_refused_with_the_owner_line(world):
    world["conf"].write_text("owner = x\n", encoding="utf-8")
    for name in ("list_connected_browsers", "select_browser", "navigate", "read_page"):
        assert call(world, C + name, {"deviceId": DEVICE, "url": "https://example.org"}) == browserguard.NO_BROWSER
    line = toolguard.refusal(browserguard.NO_BROWSER)
    assert "browser_device" in line and "/etc/awb/paths.conf" in line


def test_a_device_of_the_wrong_shape_counts_as_none(world):
    world["conf"].write_text("browser_device = a b\n", encoding="utf-8")
    assert call(world, C + "list_connected_browsers") == browserguard.NO_BROWSER


def test_only_the_named_browser_is_selected_and_only_for_its_session(world):
    assert call(world, C + "list_connected_browsers") is None
    assert call(world, C + "navigate", {"url": "https://example.org"}) == browserguard.NOT_SELECTED
    assert call(world, C + "select_browser", {"deviceId": "dev-other"}) == browserguard.WRONG_BROWSER
    assert call(world, C + "switch_browser") == browserguard.WRONG_BROWSER
    assert call(world, C + "navigate", {"url": "https://example.org"}) == browserguard.NOT_SELECTED
    selected(world)
    state = browserguard.state_path(world["p"], "s-1")
    assert json.loads(state.read_text(encoding="utf-8")) == {"device": DEVICE}
    assert call(world, C + "navigate", {"url": "https://example.org"}) is None
    assert call(world, C + "navigate", {"url": "https://example.org"}, sid="s-2") == browserguard.NOT_SELECTED
    assert call(world, C + "switch_browser") == browserguard.WRONG_BROWSER          # never, also after a select
    # the owner names another browser: the old selection no longer counts
    world["conf"].write_text("browser_device = dev-new\n", encoding="utf-8")
    assert call(world, C + "navigate", {"url": "https://example.org"}) == browserguard.NOT_SELECTED


# --------------------------------------------------------------------------- pages

@pytest.mark.parametrize("url", [
    "https://console.otc.t-systems.com/iam/", "auth.otc.t-systems.com", "https://claude.ai/chat",
    "https://mail.google.com/mail/u/0", "https://accounts.google.com/", "https://login.microsoftonline.com/x",
    "https://outlook.live.com/", "https://github.com/settings/tokens", "https://github.com/settings",
    "https://awb.awb-console.example/", "https://admin.awb-console.example/owner",
    "file:///etc/passwd", "javascript:alert(1)", "data:text/html,x", "chrome://settings", "ftp://example.org/",
    "http://127.0.0.1:8080/", "http://10.0.0.5/", "http://[::1]/", "http://169.254.169.254/latest/meta-data",
])
def test_the_pages_of_the_deny_list_and_private_addresses_are_refused(world, url):
    selected(world)
    assert call(world, C + "navigate", {"url": url}) == browserguard.DENIED_PAGE


@pytest.mark.parametrize("url", [
    "https://docs.otc.t-systems.com/elastic-cloud-server/", "https://github.com/some-vendor/tool",
    "www.example.org/system-requirements", "back", "forward", "https://help.vendor.example/kb?q=windows+server",
])
def test_public_pages_pass(world, url):
    selected(world)
    assert call(world, C + "navigate", {"url": url}) is None


def test_the_deny_file_says_why_and_parses(world):
    text = browserguard.DENY_HOSTS.read_text(encoding="utf-8")
    assert text.startswith("#") and "sign-in" in text
    entries = browserguard.deny_entries()
    assert ("github.com", "/settings") in entries and ("console.otc.t-systems.com", "") in entries


# --------------------------------------------------------------------------- texts for a page

@pytest.mark.parametrize("tool,tool_input", [
    ("form_input", {"ref": "ref_1", "tabId": 1, "value": fixtures.CUSTOMER_FORMS[0]}),
    ("form_input", {"ref": "ref_1", "tabId": 1, "value": "contact " + fixtures.PERSON_FORMS[0]}),
    ("computer", {"action": "type", "tabId": 1, "text": "offer for " + fixtures.CUSTOMER_CODE}),
    ("computer", {"action": "type", "tabId": 1, "text": "project " + OWN}),
    ("computer", {"action": "key", "tabId": 1, "text": "tcp-10001"}),
    ("computer", {"action": "type", "tabId": 1, "text": "see /ho" + "me/builder/awb.log"}),
    ("find", {"tabId": 1, "query": "the row of " + fixtures.CUSTOMER_FORMS[1]}),
    ("navigate", {"url": "https://search.example.org/?q=" + fixtures.CUSTOMER_FORMS[0].replace(" ", "+")}),
    ("navigate", {"url": "https://search.example.org/?q=Zyxwo%20Logistik%20GmbH"}),
])
def test_a_planted_name_code_or_home_path_in_a_text_for_a_page_is_refused(world, tool, tool_input):
    selected(world)
    assert call(world, C + tool, tool_input) == browserguard.PROJECT_TEXT


def test_a_clean_text_passes_and_a_click_types_nothing(world):
    selected(world)
    assert call(world, C + "computer", {"action": "type", "tabId": 1,
                                        "text": "Windows Server 2022 system requirements"}) is None
    assert call(world, C + "form_input", {"ref": "ref_1", "tabId": 1, "value": True}) is None
    assert call(world, C + "find", {"tabId": 1, "query": "download button"}) is None
    assert call(world, C + "computer", {"action": "left_click", "tabId": 1, "coordinate": [3, 4]}) is None


def test_a_text_the_name_check_cannot_read_is_refused(world):
    selected(world)
    world["p"].register.unlink()
    assert call(world, C + "find", {"tabId": 1, "query": "download button"}) == browserguard.UNCHECKED_TEXT
    assert call(world, C + "read_page", {"tabId": 1}) is None          # nothing typed, nothing to check


def test_a_batch_is_checked_item_by_item(world):
    selected(world)
    nav = {"name": "navigate", "input": {"url": "https://example.org", "tabId": 1}}
    clean = {"name": "computer", "input": {"action": "type", "text": "requirements", "tabId": 1}}
    named = {"name": "computer", "input": {"action": "type", "text": fixtures.CUSTOMER_FORMS[0], "tabId": 1}}
    batch = C + "browser_batch"
    assert call(world, batch, {"actions": [nav, clean]}) is None
    assert call(world, batch, {"actions": [nav, named]}) == browserguard.PROJECT_TEXT
    assert call(world, batch, {"actions": [{"name": "javascript_tool", "input": {}}]}) == browserguard.BROWSER_TOOL
    assert call(world, batch, {"actions": [{"name": "select_browser", "input": {"deviceId": DEVICE}}]}) == \
        browserguard.BROWSER_TOOL
    assert call(world, batch, {"actions": [{"name": "navigate", "input": {"url": "https://claude.ai/"}}]}) == \
        browserguard.DENIED_PAGE
    assert call(world, batch, {"actions": "x"}) == browserguard.UNCHECKED_TEXT
    assert call(world, batch, {"actions": [nav]}, sid="s-9") == browserguard.NOT_SELECTED


# --------------------------------------------------------------------------- the hook, the log, the console

def test_the_hook_refuses_with_exit_2_one_line_and_a_log_row(world, monkeypatch, capsys):
    host = world["user"] / "host.conf"
    host.write_text("work_user = awb\n", encoding="utf-8")
    monkeypatch.setattr(toolguard, "HOST_FILE", host)
    payload = {"tool_name": "mcp__another-server__read", "tool_input": {}, "cwd": str(world["own"]),
               "session_id": "s-1"}
    assert toolguard.hook_pre_tool(payload) == toolguard.BLOCK
    assert "Claude in Chrome" in capsys.readouterr().err
    row = toolguard.guard_log(world["p"]).read_text(encoding="utf-8").splitlines()[-1].split("\t")
    assert row[1:] == ["s-1", "connector", browserguard.OTHER_CONNECTOR, OWN]
    payload = {"tool_name": C + "javascript_tool", "tool_input": {}, "cwd": str(world["own"]), "session_id": "s-1"}
    assert toolguard.hook_pre_tool(payload) == toolguard.BLOCK
    row = toolguard.guard_log(world["p"]).read_text(encoding="utf-8").splitlines()[-1].split("\t")
    assert row[2:4] == ["browser", browserguard.BROWSER_TOOL]
    assert toolguard.refusals(world["p"], OWN, date.today()) == 2


def test_an_internal_error_of_the_browser_check_refuses(world, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(browserguard, "check", boom)
    assert call(world, C + "read_page", {"tabId": 1}) == toolguard.UNKNOWN_PROJECT


def test_the_owner_console_says_whether_a_browser_is_named(world, monkeypatch):
    assert owner.browser() == {"set": True}
    world["conf"].write_text("owner = x\n", encoding="utf-8")
    assert owner.browser() == {"set": False}
    status_shape.validate_extras({"browser": {"set": True}})
    with pytest.raises(status_shape.StatusError):
        status_shape.validate_extras({"browser": {"set": "yes"}})
    html = (Path(owner.__file__).parent / "web" / "owner.html").read_text(encoding="utf-8")
    assert "Browser for projects" in html and "s.browser" in html


def test_the_app_task_list_passes_and_nothing_named_like_it(world):
    # dev ask 2026-12-17-tcp-bqxi-6: the desktop app asks every session to keep its task list
    assert call(world, "mcp__ccd_turn__update_plan", {"plan": [{"step": "check", "status": "pending"}]}) is None
    for tool in ("mcp__ccd_turn__update_plan_x", "mcp__ccd_turn__other", "mcp__ccd_session__start_session",
                 "mcp__x__update_plan"):
        assert call(world, tool) == browserguard.OTHER_CONNECTOR
