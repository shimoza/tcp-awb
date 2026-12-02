"""Request items of the ledger: "Запиши в отчет" in a project session (awb ledger request, awb ledger fix-request).

A side task the owner does inside a running project session is its own item of the report: its own customer or
partner code, technology and minutes, the host project only as "done inside", never merged with the host project's
work or with another request. Every name here is an invented fixture name; the ledger lives in the `home` fixture.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from awb import cli, hooks, ledger, lessons, period, status_shape
from awb.tcp import ownerextra
from awb.tcp.web import owner_actions, projects_api
from tests import fixtures

HOST = "tcp-j5sy"
OTHER_HOST = "tcp-b3np"
ROOT = Path(__file__).resolve().parent.parent


def run(argv, capsys):
    code = cli.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def rows(home) -> list[dict]:
    out = []
    for f in sorted(home.ledger.glob("*.jsonl")):
        out += [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
    return out


@pytest.fixture
def host_folder(home, monkeypatch, tmp_path):
    """The session runs in the folder of the host project; its own home holds the transcripts."""
    folder = Path(home.projects_root) / HOST
    folder.mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# Scope\n", encoding="utf-8")
    user_home = tmp_path / "work-home"
    user_home.mkdir()
    monkeypatch.setenv("HOME", str(user_home))
    monkeypatch.chdir(folder)
    return folder


def transcript(user_home: Path, folder: Path, prompts: list[tuple[datetime, str]]) -> Path:
    d = user_home / ".claude" / "projects" / lessons.encoded(folder)
    d.mkdir(parents=True, exist_ok=True)
    f = d / "session-1.jsonl"
    lines = []
    for t, text in prompts:
        stamp = t.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        lines.append(json.dumps({"type": "user", "timestamp": stamp, "message": {"role": "user", "content": text}}))
        lines.append(json.dumps({"type": "user", "timestamp": stamp, "message": {"role": "user", "content": [
            {"type": "tool_result", "content": "a tool answer that holds the start words too"}]}}))
        lines.append(json.dumps({"type": "assistant", "timestamp": stamp, "message": {"content": "ok"}}))
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f


# --------------------------------------------------------------------------- the entry


def test_a_request_is_its_own_item_with_the_host_project_as_done_inside(home, host_folder, capsys):
    code, out, err = run(["ledger", "request", "--done", "Fixed the sizing table of a partner document",
                          "--partner", fixtures.PARTNER_CODE, "--tag", "rds-mssql", "--minutes", "35"], capsys)
    assert code == 0, err
    [row] = rows(home)
    assert row["request"] is True and row["inside"] == HOST and row["minutes"] == 35
    assert row["project"] == "none", "a request never counts as work of the host project"
    assert row["partner"] == fixtures.PARTNER_CODE and row["customer"] == "none"
    assert row["kind"] == ledger.REQUEST_KIND and row["tags"] == ["rds-mssql"]
    assert "inside %s, 35 min" % HOST in out and "awb ledger fix-request --minutes N" in out
    assert "Fixed the sizing" not in out + err, "a message never repeats a text"


def test_two_requests_stay_two_items(home, host_folder, capsys):
    for done in ("Looked at a partner diagram", "Fixed a partner document"):
        assert run(["ledger", "request", "--done", done, "--partner", fixtures.PARTNER_CODE, "--minutes", "10"],
                   capsys)[0] == 0
    assert [r["done"] for r in rows(home)] == ["Looked at a partner diagram", "Fixed a partner document"]


def test_a_request_without_a_code_says_how_the_owner_registers_one(home, host_folder, capsys):
    code, out, _ = run(["ledger", "request", "--done", "Checked a bucket policy", "--minutes", "5"], capsys)
    assert code == 0
    assert "awb register" in out and "his own shell" in out


def test_inside_can_be_given_and_a_name_in_a_code_field_is_refused(home, host_folder, capsys):
    assert run(["ledger", "request", "--done", "x", "--minutes", "5", "--inside", OTHER_HOST], capsys)[0] == 0
    assert rows(home)[-1]["inside"] == OTHER_HOST
    name = fixtures.CUSTOMER_FORMS[1]
    code, out, err = run(["ledger", "request", "--done", "x", "--minutes", "5", "--customer", name], capsys)
    assert code == 2 and name not in out + err
    code, _, err = run(["ledger", "request", "--done", "x", "--minutes", "5", "--inside", name], capsys)
    assert code == 2 and name not in err


@pytest.mark.parametrize("args", [[], ["--minutes", "5", "--started", "10:00"], ["--minutes", "0"],
                                  ["--minutes", "6001"]])
def test_the_time_is_given_exactly_once_and_in_range(home, host_folder, capsys, args):
    code, _, err = run(["ledger", "request", "--done", "x"] + args, capsys)
    assert code == 2, err
    assert rows(home) == []


def test_an_ordinary_entry_keeps_its_ten_fields_and_old_week_files_stay_valid(home, host_folder, capsys):
    e = ledger.add("proof", "first lab built", project=HOST, p=home)
    assert list(e.as_dict()) == list(ledger.FIELDS)
    ledger.add("inquiry", "a partner question", inside=HOST, minutes=20, request=True, p=home)
    loaded = ledger.load(home)
    assert [x.request for x in loaded] == [False, True]
    assert loaded[1].inside == HOST and loaded[1].minutes == 20


@pytest.mark.parametrize("change", [{"request": False}, {"minutes": "35"}, {"minutes": True}, {"inside": 7},
                                    {"project": HOST}, {"minutes": 0}])
def test_a_request_line_of_a_wrong_shape_is_refused_on_load(home, change):
    good = ledger.make_entry(kind="inquiry", done="x", request=True, inside=HOST, minutes=5).as_dict()
    week = ledger.week_file(home, good["date"])
    ledger.append_line(week, dict(good, **change))
    with pytest.raises(ledger.LedgerError):
        ledger.load(home)


def test_an_ordinary_line_with_only_part_of_the_request_fields_is_refused(home):
    good = ledger.make_entry(kind="inquiry", done="x").as_dict()
    ledger.append_line(ledger.week_file(home, good["date"]), dict(good, minutes=5))
    with pytest.raises(ledger.LedgerError):
        ledger.load(home)


def test_inside_and_minutes_belong_to_a_request_only():
    with pytest.raises(ledger.LedgerError):
        ledger.make_entry(kind="inquiry", done="x", minutes=5)
    with pytest.raises(ledger.LedgerError):
        ledger.make_entry(kind="inquiry", done="x", inside=HOST)


# --------------------------------------------------------------------------- the minutes


def test_the_minutes_are_estimated_from_the_session_history(home, host_folder, capsys):
    now = datetime.now(timezone.utc)
    transcript(Path.home(), host_folder, [
        (now - timedelta(minutes=90), "plan the backup of the database"),
        (now - timedelta(minutes=42), "A partner asks: please check the SIZING table of their document"),
        (now - timedelta(minutes=1), "Запиши в отчет"),
    ])
    code, out, err = run(["ledger", "request", "--done", "Fixed the sizing table", "--partner",
                          fixtures.PARTNER_CODE, "--start-words", "check the  sizing table"], capsys)
    assert code == 0, err
    assert rows(home)[0]["minutes"] in (42, 43)
    assert "estimated from the session history" in out


def test_session_minutes_takes_the_newest_match_and_skips_tool_results(tmp_path):
    folder = tmp_path / "projects" / HOST
    folder.mkdir(parents=True)
    now = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)
    transcript(tmp_path / "home", folder, [
        (now - timedelta(minutes=120), "look at the partner document"),
        (now - timedelta(minutes=25), "now look at the partner document again"),
    ])
    assert ledger.session_minutes("partner document", folder, tmp_path / "home", now) == 25
    with pytest.raises(ledger.LedgerError) as err:
        ledger.session_minutes("tool answer", folder, tmp_path / "home", now)
    assert "tool answer" not in str(err.value)


def test_no_transcript_or_no_match_asks_for_the_minutes(home, host_folder, capsys):
    code, _, err = run(["ledger", "request", "--done", "x", "--start-words", "never said"], capsys)
    assert code == 2 and "--minutes" in err and "never said" not in err
    transcript(Path.home(), host_folder, [(datetime.now(timezone.utc), "something else")])
    code, _, err = run(["ledger", "request", "--done", "x", "--start-words", "never said"], capsys)
    assert code == 2 and "--minutes" in err and "never said" not in err


def test_started_counts_from_a_german_time_of_today():
    from awb import when

    now = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)          # 16:00 MEZ
    assert when.local(now).hour == 16
    assert ledger.started_minutes("15:20", now) == 40
    for bad in ("16:30", "25:00", "3pm"):
        with pytest.raises(ledger.LedgerError):
            ledger.started_minutes(bad, now)


def test_the_owner_corrects_the_minutes_of_the_newest_request(home, host_folder, capsys):
    ledger.add("inquiry", "first", request=True, inside=HOST, minutes=10, p=home)
    ledger.add("proof", "host work", project=HOST, p=home)
    ledger.add("inquiry", "second", request=True, inside=OTHER_HOST, minutes=10, p=home)
    code, out, err = run(["ledger", "fix-request", "--minutes", "45", "--inside", HOST], capsys)
    assert code == 0, err
    got = rows(home)
    assert [r.get("minutes") for r in got] == [45, None, 10]
    assert got[1] == ledger.make_entry(kind="proof", done="host work", project=HOST).as_dict()
    assert run(["ledger", "fix-request", "--minutes", "50"], capsys)[0] == 0
    assert [r.get("minutes") for r in rows(home)] == [45, None, 50]
    assert len(ledger.load(home)) == 3


def test_a_fix_without_a_request_is_refused(home, capsys):
    ledger.add("proof", "host work", project=HOST, p=home)
    code, _, err = run(["ledger", "fix-request", "--minutes", "45"], capsys)
    assert code == 2 and "no request" in err


# --------------------------------------------------------------------------- the reports


@pytest.fixture
def requests_planted(home):
    day = "2026-11-20"
    ledger.add("proof", "host lab built", project=HOST, customer=fixtures.CUSTOMER_CODE, tags=["ecs"], day=day,
               p=home)
    ledger.add("inquiry", "Fixed the sizing table", request=True, inside=HOST, partner=fixtures.PARTNER_CODE,
               tags=["rds-mssql"], minutes=35, day=day, p=home)
    ledger.add("inquiry", "Looked at a partner diagram", request=True, inside=HOST, partner=fixtures.PARTNER_CODE,
               tags=["rds-mssql", "obs"], minutes=20, day="2026-11-21", p=home)
    ledger.add("pricing", "Priced a backup target", request=True, inside=OTHER_HOST,
               customer=fixtures.CUSTOMER_CODE, tags=["cbr"], minutes=15, day="2026-11-22", p=home)
    return home


def test_the_period_report_lists_each_request_on_its_own_line(requests_planted, capsys):
    code, out, err = run(["report", "--period", "--from", "2026-11-01", "--to", "2026-11-30"], capsys)
    assert code == 0, err
    block = out.split("## Requests (3)\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in block.splitlines() if line.startswith("- 2026-")]
    assert lines == [
        "- 2026-11-20 %s, inquiry, rds-mssql, 35 min, inside %s: Fixed the sizing table" % (fixtures.PARTNER_CODE, HOST),
        "- 2026-11-21 %s, inquiry, rds-mssql/obs, 20 min, inside %s: Looked at a partner diagram"
        % (fixtures.PARTNER_CODE, HOST),
        "- 2026-11-22 %s, pricing, cbr, 15 min, inside %s: Priced a backup target"
        % (fixtures.CUSTOMER_CODE, OTHER_HOST)]
    assert "- by customer or partner: %s 2 (55 min), %s 1 (15 min)" % (
        fixtures.PARTNER_CODE, fixtures.CUSTOMER_CODE) in block
    assert "- by technology: rds-mssql 2 (55 min), obs 1 (20 min), cbr 1 (15 min)" in block
    assert "- requests: 3, 70 min" in out


def test_a_request_is_not_activity_of_the_project_it_was_done_inside(requests_planted, capsys):
    _, out, _ = run(["report", "--period", "--from", "2026-11-01", "--to", "2026-11-30"], capsys)
    host = out.split("### %s\n" % HOST, 1)[1].split("\n## ", 1)[0]
    assert "- ledger kinds: proof 1" in host and "- technologies: ecs 1" in host
    assert "### %s" % OTHER_HOST not in out, "a request alone makes no project active"


def test_the_period_report_says_none_without_requests_and_carries_them_in_html(home, requests_planted, capsys):
    _, out, _ = run(["report", "--period", "--from", "2026-10-01", "--to", "2026-10-31"], capsys)
    assert "## Requests (0)\n\nnone" in out
    _, page, _ = run(["report", "--period", "--from", "2026-11-01", "--to", "2026-11-30", "--format", "html"], capsys)
    assert "<h2>Requests (3)</h2>" in page and "Looked at a partner diagram" in page


def test_the_reports_by_key_and_the_list_mark_a_request(requests_planted, capsys):
    _, out, _ = run(["report", "--by", "customer"], capsys)
    assert "inquiry (request inside %s, 35 min)" % HOST in out
    _, out, _ = run(["ledger", "list"], capsys)
    assert "    request inside %s, 20 min" % HOST in out


# --------------------------------------------------------------------------- the console


def test_the_owner_status_carries_the_requests_and_its_shape_is_checked(requests_planted):
    view = ownerextra.requests(requests_planted, date(2026, 11, 30))
    assert view["readable"] is True and view["since"] == "2026-11-01"
    assert [r["minutes"] for r in view["rows"]] == [15, 20, 35], "newest first"
    assert view["rows"][0] == {"date": "2026-11-22", "inside": OTHER_HOST, "customer": fixtures.CUSTOMER_CODE,
                               "partner": "none", "kind": "pricing", "tags": ["cbr"], "minutes": 15,
                               "done": "Priced a backup target"}
    status_shape.validate_extras({"requests": view})
    assert "requests" in status_shape.OPTIONAL_FIELDS
    for bad in (dict(view, rows=[dict(view["rows"][0], minutes=0)]),
                dict(view, rows=[dict(view["rows"][0], customer=fixtures.CUSTOMER_FORMS[1])]),
                dict(view, rows=[dict(view["rows"][0], done="two\nlines")]),
                dict(view, extra=1)):
        with pytest.raises(status_shape.StatusError):
            status_shape.validate_extras({"requests": bad})


def test_an_unreadable_ledger_gives_no_rows(home):
    week = home.ledger / "2026-W48.jsonl"
    week.write_text("not json\n", encoding="utf-8")
    view = ownerextra.requests(home, date(2026, 11, 30))
    assert view == {"readable": False, "since": "2026-11-01", "rows": []}


def test_owner_state_answers_the_requests_and_a_default_for_an_old_status(requests_planted):
    base = {"written": "2026-11-30T10:00:00Z", "vault": {"state": "unlocked", "since": None},
            "keys": {"state": "unlocked", "since": None}, "deployed": {"release": None, "journal": None},
            "page": {"size": None, "time": None, "backup_time": None, "backups": 0}}
    _, old = owner_actions.answer("/api/owner/state", base, 0)
    assert old["requests"] == {"readable": True, "since": None, "rows": []}
    view = ownerextra.requests(requests_planted, date(2026, 11, 30))
    _, new = owner_actions.answer("/api/owner/state", dict(base, requests=view), 0)
    assert new["requests"] == view


def test_the_project_page_lists_the_requests_done_inside_it(requests_planted):
    got = projects_api.requests_inside(HOST, requests_planted, date(2026, 11, 30))
    assert got["status"] == "available" and got["minutes"] == 55
    assert [i["done"] for i in got["items"]] == ["Looked at a partner diagram", "Fixed the sizing table"]
    assert set(got["items"][0]) == {"date", "customer", "partner", "kind", "tags", "minutes", "done"}
    assert projects_api.requests_inside(OTHER_HOST, requests_planted, date(2026, 11, 30))["minutes"] == 15


def test_the_pages_and_the_contract_show_the_requests():
    owner = (ROOT / "awb/tcp/web/owner.html").read_text(encoding="utf-8")
    assert 'id="requests"' in owner and "showRequests(s)" in owner and "s.requests" in owner
    portal = (ROOT / "awb/tcp/web/portal.html").read_text(encoding="utf-8")
    assert "['requests','Requests']" in portal and "p.requests" in portal
    from awb.tcp.web import contract
    schemas = contract.build()["components"]["schemas"]
    assert "requests" in schemas["OwnerState"]["properties"]
    assert "requests" in schemas["ProjectDetail"]["properties"]


# --------------------------------------------------------------------------- the rules and the prompt hook


@pytest.mark.parametrize("text", ["Запиши в отчет", "запиши это в отчёт", "Ок, запиши в отчет пожалуйста",
                                  "Write it to the report", "please put this into the report"])
def test_the_phrase_gives_the_session_the_order(text):
    line = hooks.report_line(text)
    assert line and "awb ledger request" in line and "awb register" in line and "never write or repeat a name" in line


@pytest.mark.parametrize("text", ["отчет готов?", "write the report", "запиши в OPEN.md", None])
def test_other_prompts_get_no_order(text):
    assert hooks.report_line(text) is None


def test_the_work_rules_name_the_phrase_the_command_and_the_question():
    rules = (ROOT / "seal/work-claude/CLAUDE.md").read_text(encoding="utf-8")
    assert '"Запиши в отчет"' in rules and "awb ledger request" in rules and "awb ledger fix-request" in rules
    assert "whom it belongs to" in rules and "`awb register` in his own shell" in rules
    assert "never write or repeat a name" in rules


def test_the_prompt_hook_gives_the_order_as_context(home, monkeypatch, capsys):
    import io
    import sys

    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"hook_event_name": "UserPromptSubmit",
                                                              "prompt": "Запиши в отчет"})))
    code = hooks.main(["prompt"])
    out = capsys.readouterr().out
    assert code == 0
    context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert hooks.REPORT_LINE in context
