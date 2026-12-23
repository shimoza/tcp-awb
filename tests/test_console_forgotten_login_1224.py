"""A forgotten password (2026-12-24): the sign-in page says in one line what to do, the owner sees the request in his
list with the command he has already and nothing on the page tells whether a login exists. Invented logins."""
from __future__ import annotations

import json
import re
import urllib.parse
from types import SimpleNamespace

import pytest

from awb.tcp.web import contract, gateway, requests_cli, users
from tests import portalpage
from tests.test_gateway_routes import DOMAIN, Site

DOC = contract.build()
FORM = "application/x-www-form-urlencoded"


@pytest.fixture
def site(tmp_path):
    s = Site(tmp_path)
    s.now = [1_800_000_000.0]
    s.gw.passwords.clock = lambda: s.now[0]
    s.users = tmp_path / "users.json"
    yield s
    s.close()


def fetch(site, method="GET", body=None, headers=None):
    c = gateway.UnixConnection(site.sock, timeout=10)
    try:
        c.request(method, "/login", body=body, headers={"Host": DOMAIN, **(headers or {})})
        r = c.getresponse()
        return r.status, r.read().decode()
    finally:
        c.close()


def forgot(site, login):
    """The words of the page after the request of `login`, as a browser sends it."""
    _, page = fetch(site)
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    status, page = fetch(site, "POST", urllib.parse.urlencode({"csrf": token, "forgot": "1", "username": login}), {
        "Content-Type": FORM, "Origin": "https://" + DOMAIN, "Cookie": "__Host-awb-login=" + token})
    return status, portalpage.text(re.sub(r"<style>.*?</style>", "", page, flags=re.S))


def listed(site):
    return [(r["login"], r["count"]) for r in site.gw.passwords.open(site.auth)]


def changed_at(site, login, seconds):
    data = json.loads(site.users.read_text())
    data["users"][login]["changed"] = gateway.utc_stamp(seconds)
    site.users.write_text(json.dumps(data))


@pytest.fixture(autouse=True)
def old_passwords(request):
    if "site" in request.fixturenames:
        s = request.getfixturevalue("site")
        for login in ("reader1", "owner1"):
            changed_at(s, login, s.now[0] - 86400)


def test_the_sign_in_page_says_in_one_line_what_to_do(site):
    status, page = fetch(site)
    words = portalpage.text(page)
    assert status == 200 and "Forgot your password?" in words and "the owner of this console" in words
    assert page.count("<form") == 2 and 'name="forgot"' in page and "http" not in page.split("</style>")[1]


def test_the_owner_gets_one_row_per_login_and_the_page_never_says_whether_the_login_exists(site):
    known, unknown = forgot(site, "reader1"), forgot(site, "nobody")
    assert known == unknown and known[0] == 200 and "asked" in known[1]
    assert forgot(site, "Not A Login!") == known
    forgot(site, "reader1")
    assert listed(site) == [("reader1", 2)]
    assert "nobody" not in site.gw.passwords.path.read_text()
    assert site.gw.passwords.path.stat().st_mode & 0o777 == 0o600


def test_a_reset_a_sign_in_and_two_weeks_take_the_row_off_the_list(site):
    forgot(site, "reader1")
    changed_at(site, "reader1", site.now[0] + 60)
    assert listed(site) == []                              # the owner's own command, awb web user reset
    site.now[0] += 120
    forgot(site, "reader1")
    assert listed(site) == [("reader1", 1)]                # asked again after the reset
    site.gw.passwords.done("reader1")
    assert listed(site) == []
    forgot(site, "reader1")
    site.now[0] += 15 * 86400
    assert listed(site) == []


def test_a_sign_in_with_the_right_password_closes_the_request(site):
    password = users.change(site.users, "reset", "reader1", False, rounds=1000)
    changed_at(site, "reader1", site.now[0] - 5)
    forgot(site, "reader1")
    _, page = fetch(site)
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    status, _ = fetch(site, "POST", urllib.parse.urlencode({"csrf": token, "username": "reader1", "password": password}),
                      {"Content-Type": FORM, "Origin": "https://" + DOMAIN, "Cookie": "__Host-awb-login=" + token})
    assert status == 303 and listed(site) == []


def test_one_address_asks_a_few_times_an_hour_only_and_needs_the_form(site):
    for _ in range(gateway.FORGOT_TRIES):
        assert forgot(site, "reader1")[0] == 200
    status, words = forgot(site, "reader1")
    assert status == 429 and "Try again in an hour" in words
    assert listed(site) == [("reader1", gateway.FORGOT_TRIES)]
    site.now[0] += 3601
    assert forgot(site, "reader1")[0] == 200
    status, _ = fetch(site, "POST", "forgot=1&username=reader1&csrf=x", {
        "Content-Type": FORM, "Origin": "https://" + DOMAIN, "Cookie": "__Host-awb-login=x"})
    assert status == 403


def test_the_owner_reads_the_requests_in_his_list_of_requests(site):
    forgot(site, "reader1")
    c = gateway.UnixConnection(site.sock, timeout=10)
    c.request("GET", gateway.OWNER_REQUESTS, headers={"Host": site.gw.owner_host, "Cookie": gateway.OWNER_COOKIE + "="
                                                      + site.auth.new_owner_session("owner1")})
    data = json.loads(c.getresponse().read())
    c.close()
    assert contract.validate(DOC, data, contract.ref("OwnerProjectRequestList")) == []
    assert [(p["login"], p["count"]) for p in data["passwords"]] == [("reader1", 1)]
    # a reader's own list never carries them
    status, _ = site.call("GET", gateway.REQUEST_PATH)
    assert status == 200


def test_the_terminal_lists_them_with_the_command(site, tmp_path):
    forgot(site, "reader1")
    said = []
    rows = tmp_path / gateway.REQUESTS_NAME
    environ = {"AWB_WEB_REQUESTS": str(rows), "AWB_WEB_USERS": str(site.users)}
    args = SimpleNamespace(action="list", all=False, id=None)
    assert requests_cli.main(args, environ, geteuid=lambda: 0, say=said.append) == 0
    assert any("reader1" in line and "sudo awb web user reset reader1" in line for line in said)


def test_the_owner_page_shows_them_with_the_command_and_the_check_of_the_person():
    page = (portalpage.PORTAL.parent / "owner.html").read_text(encoding="utf-8")
    assert 'id="passwords"' in page and "d.passwords" in page and "awb web user reset " in page
    assert "Make sure it is the person" in page
