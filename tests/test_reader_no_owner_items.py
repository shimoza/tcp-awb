"""The reader portal shows no item that waits on the owner and no decision of the owner (brief of 2026-12-23): not in
the board, the project list, one project or the page; every owner route refuses a reader before a backend."""
from __future__ import annotations

import http.client
import json
import re
import subprocess
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from awb import ownerwaits
from awb.tcp.web import contract, gateway, projects_api as api, readerview
from tests.test_board_api_where import world  # noqa: F401
from tests.test_web_owner_api import DOMAIN, site  # noqa: F401

PORTAL = Path(api.__file__).parent / "portal.html"
MARK = "SECRET-OF-THE-OWNER"
STATE = """# State of the project
Status: the image boots.
Next: measure the disk.

## Now
- The image is imported.

## Waiting on
- The ticket to the operator.
- Owner: choose the flavor %s
  and its size %s

  a second paragraph of the item %s
- A yes of the owner on the price %s

## Decisions of the owner
- the small flavor %s
```
# a comment %s
```
- one more %s

## Log
- Measured, owner's word: "yes", %s
- Copied the image.
""".replace("%s", MARK)
OPEN = """# Open items
- Which region?
- owner: delete the server? Default: yes. %s
- [x] 2026-12-01 Owner: the flavor, owner's word: "default" %s
- [ ] ask the Owner for a date %s

## For the owner
- the invoice %s
### More
- the second invoice %s

## Closed
- Owner: an old one %s
- The disk type.
""".replace("%s", MARK)
SCOPE = "# Scope\n- goal: Check the deployment\n- owner's word: \"small\", %s\n" % MARK


@pytest.fixture
def server(world, monkeypatch):  # noqa: F811
    _, folder, _ = world
    for name, text in (("STATE.md", STATE), ("OPEN.md", OPEN), ("SCOPE.md", SCOPE)):
        (folder / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(ownerwaits, "read_summary", lambda p: {"hours": {"tcp-q7m4": 51.3}})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_port
    srv.shutdown()
    srv.server_close()


def get(port, path, level=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    c.request("GET", path, headers={"X-AWB-Level": level} if level else {})
    r = c.getresponse()
    raw = r.read().decode()
    c.close()
    assert r.status == 200, raw
    return raw


@pytest.mark.parametrize("level", ["reader", "-", None, "Owner"])
def test_no_answer_to_a_reader_carries_an_owner_item_or_a_decision(server, level):
    for path in ("/api/board", "/api/projects", "/api/projects/tcp-q7m4"):
        assert MARK not in get(server, path, level), path
    board = json.loads(get(server, "/api/board", level))
    row = board["projects"][0]
    assert board["view"] == "reader" and row["wait_hours"] is None
    assert row["waiting_on"] == {"items": ["The ticket to the operator."], "total": 1}
    assert row["open"] == {"items": ["Which region?"], "total": 1} and row["open_items"] == 1
    assert row["status"]["summary"] == "the image boots." and row["status"]["next"] == "measure the disk."
    assert row["goal"] == "Check the deployment"
    assert contract.validate(contract.build(), board, contract.ref("Board")) == []
    docs = json.loads(get(server, "/api/projects/tcp-q7m4", level))["documents"]
    for kept in ("- The image is imported.", "## Log", "- Copied the image."):
        assert kept in docs["STATE.md"]["text"]
    assert "- The disk type." in docs["OPEN.md"]["text"]


def test_the_owner_still_gets_them(server):
    board = json.loads(get(server, "/api/board", "owner"))
    row = board["projects"][0]
    assert "view" not in board and row["wait_hours"] == 51.3
    assert row["waiting_on"]["total"] == 3 and row["open_items"] == 5
    assert get(server, "/api/projects/tcp-q7m4", "owner").count(MARK) >= 10


def test_the_step_of_the_owners_terminal_is_not_for_a_reader():
    steps = [{"about": "build", "who": "development", "what": "a"},
             {"about": "build", "who": "your terminal", "what": "b"}]
    assert readerview.steps_of(steps) == steps[:1]


def test_every_owner_route_refuses_a_reader_before_any_backend(site):  # noqa: F811
    token = site.reader_session()
    head = {"Cookie": "__Host-awb-session=" + token, "Origin": "https://" + DOMAIN, "Sec-Fetch-Site": "same-origin",
            "Content-Type": "application/json", "X-AWB-CSRF": "x", "X-AWB-Level": "owner"}
    assert {"/api/owner/open-decisions", "/api/owner/open-decisions/take-default", "/api/owner/items"} \
        <= gateway.OWNER_PATHS
    for path in sorted(gateway.OWNER_PATHS):
        for method in ("GET", "POST"):
            status = site.request(path, method, DOMAIN, head, "{}" if method == "POST" else None)[0]
            assert status == 404 or (status == 403 and not path.startswith("/api/owner/")), path
    assert site.tcp.calls == [] and all(s.calls == [] for s in site.unix.values())
    # the level a reader claims in a header never reaches the read API
    assert site.request("/api/board", host=DOMAIN, headers=head)[0] == 200
    assert site.tcp.calls[-1][2]["X-AWB-Level"] == "reader"


def test_the_page_says_waiting_on_you_to_the_owner_alone():
    html = PORTAL.read_text(encoding="utf-8")
    assert "open-decisions" not in html and "/api/owner/items" not in html
    script = re.search(r"function pultBoard\(\)\{.*?\n(?=function costData)", html, re.S)[0]
    names = sorted(set(re.findall(r"\b(pult[A-Z]\w*|esc|link|costHome|tenantHome)\(", html)) - {"pultBoard"})
    body = """
const row={code:"tcp-q7m4",customer:"none",goal:"g",open_items:1,live_resources:0,updated:null,wait_hours:null,
 status:{summary:"s",behind:0},waiting_on:{items:["The ticket"],total:1}};
let boardLive={data:{view:process.argv[1]||undefined,projects:[row],parked:[],summary:{projects:1,lagging:0}}};
const tenants=[],tenantLive={};
const stubs={pultPlatform:()=>({state:"ok",line:""}),pultBuild:()=>({}),pultWaiting:d=>[{code:"tcp-q7m4",text:"The ticket"}],
 pultSummary:()=>({waiting:1,active:1,parked:0,open:1,live:0,lagging:0}),esc:String,pultCap:String,pultWhere:()=>"here"};
""" + "".join("var %s=stubs.%s||(()=>'');\n" % (n, n) for n in names) + script + "\nconsole.log(pultBoard());"
    seen = {}
    for view in ("reader", ""):
        r = subprocess.run(["node", "-e", body, "--", view] if view else ["node", "-e", body],
                           capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr
        seen[view] = r.stdout.lower()
    assert "on you" not in seen["reader"] and "what the projects wait on" in seen["reader"]
    assert "waiting on you" in seen[""] and "waits on you" in seen[""]
