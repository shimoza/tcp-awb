"""Request items of the ledger: "Запиши в отчет" in a project session (awb ledger request, awb ledger fix-request).

A side task the owner does inside a running project session is its own item of the report: a plain description
without a code (he finds who asked in his work mail), its technology, start and end in German time, the session it
was done inside, never counted as the host project's work and never merged with another request (the owner's word of
2026-12-02 and his correction of about 19:50 MEZ). Every name here is an invented fixture name; the ledger lives in
the `home` fixture.
"""
from __future__ import annotations

import io
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from awb import career, cli, hooks, ledger, lessons, status_shape, when
from awb.tcp import ownerextra
from awb.tcp.web import owner_actions, projects_api
from tests import fixtures

HOST = "tcp-j5sy"
OTHER_HOST = "tcp-b3np"
ROOT = Path(__file__).resolve().parent.parent
BERLIN = when.zone()


def run(argv, capsys):
    code = cli.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def rows(home) -> list[dict]:
    out = []
    for f in sorted(home.ledger.glob("*.jsonl")):
        out += [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
    return out


def berlin(day: str, hhmm: str) -> datetime:
    return datetime.fromisoformat("%sT%s" % (day, hhmm)).replace(tzinfo=BERLIN)


def request(done, day, a, b, inside=HOST, tags=(), kind="inquiry", p=None):
    return ledger.add(kind, done, request=True, inside=inside, start=berlin(day, a), end=berlin(day, b), tags=tags,
                      p=p)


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
        stamp = t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        lines.append(json.dumps({"type": "user", "timestamp": stamp, "message": {"role": "user", "content": text}}))
        lines.append(json.dumps({"type": "user", "timestamp": stamp, "message": {"role": "user", "content": [
            {"type": "tool_result", "content": "a tool answer that holds the start words too"}]}}))
        lines.append(json.dumps({"type": "assistant", "timestamp": stamp, "message": {"content": "ok"}}))
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f


# --------------------------------------------------------------------------- the entry


def test_a_request_is_a_plain_item_with_start_end_and_the_session_it_was_done_inside(home, host_folder, capsys):
    code, out, err = run(["ledger", "request", "--done", "task about the sizing table of a partner document",
                          "--tag", "rds-mssql", "--started", "18:10", "--ended", "18:45", "--date", "2026-12-02"],
                         capsys)
    assert code == 0, err
    [row] = rows(home)
    assert row["request"] is True and row["inside"] == HOST and row["minutes"] == 35
    assert row["start"] == "2026-12-02T18:10+01:00" and row["end"] == "2026-12-02T18:45+01:00"
    assert row["date"] == "2026-12-02"
    assert row["project"] == row["customer"] == row["partner"] == "none", "never the host project's work, no code"
    assert row["kind"] == ledger.REQUEST_KIND and row["tags"] == ["rds-mssql"]
    assert "inside %s, 2026-12-02 18:10 to 18:45 MEZ" % HOST in out and "35 min" in out
    assert "awb ledger fix-request --started HH:MM --ended HH:MM" in out
    assert "sizing table" not in out + err, "a message never repeats a text"
    assert "register" not in out + err and "customer" not in out + err, "no code is asked for"


def test_summer_time_is_written_with_its_offset(home, host_folder, capsys):
    assert run(["ledger", "request", "--done", "x", "--started", "09:00", "--ended", "09:20", "--date",
                "2026-07-01"], capsys)[0] == 0
    assert rows(home)[0]["start"] == "2026-07-01T09:00+02:00"
    assert "09:00 to 09:20 MESZ" in ledger.span_text(ledger.load(home)[0])


def test_two_requests_stay_two_items(home, host_folder, capsys):
    for done in ("task about a partner diagram", "task about a partner document"):
        assert run(["ledger", "request", "--done", done, "--minutes", "10"], capsys)[0] == 0
    assert [r["done"] for r in rows(home)] == ["task about a partner diagram", "task about a partner document"]


def test_the_end_is_now_by_default(home, host_folder, capsys):
    before = when.now().replace(second=0, microsecond=0)
    assert run(["ledger", "request", "--done", "x", "--minutes", "25"], capsys)[0] == 0
    [e] = ledger.load(home)
    end = ledger.moment(e.end)
    assert before <= end <= before + timedelta(minutes=1)
    assert e.minutes == 25 and ledger.moment(e.start) == end - timedelta(minutes=25)


def test_a_request_carries_no_code_and_inside_is_a_project_code(home, host_folder, capsys):
    assert run(["ledger", "request", "--done", "x", "--minutes", "5", "--inside", OTHER_HOST], capsys)[0] == 0
    assert rows(home)[-1]["inside"] == OTHER_HOST
    name = fixtures.CUSTOMER_FORMS[1]
    code, out, err = run(["ledger", "request", "--done", "x", "--minutes", "5", "--inside", name], capsys)
    assert code == 2 and name not in out + err
    code, _, _ = run(["ledger", "request", "--done", "x", "--minutes", "5", "--customer", fixtures.CUSTOMER_CODE],
                     capsys)
    assert code == 2, "the command takes no customer code"
    with pytest.raises(ledger.LedgerError):
        ledger.make_entry(kind="inquiry", done="x", request=True, inside=HOST, partner=fixtures.PARTNER_CODE,
                          start=berlin("2026-12-02", "10:00"), end=berlin("2026-12-02", "10:05"))


@pytest.mark.parametrize("args", [[], ["--minutes", "5", "--started", "10:00"], ["--minutes", "0"],
                                  ["--minutes", "6001"], ["--started", "11:00", "--ended", "10:00"],
                                  ["--started", "25:00"], ["--minutes", "5", "--date", "2026-12-01"],
                                  ["--start-words", "x", "--ended", "10:00", "--date", "2026-12-01"]])
def test_the_time_is_given_once_in_range_and_in_order(home, host_folder, capsys, args):
    code, _, err = run(["ledger", "request", "--done", "x"] + args, capsys)
    assert code == 2, err
    assert rows(home) == []


def test_an_ordinary_entry_keeps_its_ten_fields_and_old_week_files_stay_valid(home):
    e = ledger.add("proof", "first lab built", project=HOST, day="2026-12-02", p=home)
    assert list(e.as_dict()) == list(ledger.FIELDS)
    request("task about a partner question", "2026-12-02", "10:00", "10:20", p=home)
    loaded = ledger.load(home)
    assert [x.request for x in loaded] == [False, True]
    assert loaded[1].inside == HOST and loaded[1].minutes == 20


def _good() -> dict:
    return ledger.make_entry(kind="inquiry", done="x", request=True, inside=HOST, start=berlin("2026-12-02", "10:00"),
                             end=berlin("2026-12-02", "10:35")).as_dict()


@pytest.mark.parametrize("change", [{"request": False}, {"minutes": "35"}, {"minutes": True}, {"minutes": 30},
                                    {"inside": 7}, {"project": HOST}, {"customer": fixtures.CUSTOMER_CODE},
                                    {"start": "2026-12-02T10:00"}, {"start": "10:00"},
                                    {"end": "2026-12-02T09:00+01:00"}, {"date": "2026-12-01"}])
def test_a_request_line_of_a_wrong_shape_is_refused_on_load(home, change):
    good = _good()
    ledger.append_line(ledger.week_file(home, good["date"]), dict(good, **change))
    with pytest.raises(ledger.LedgerError):
        ledger.load(home)


def test_a_good_request_line_loads(home):
    good = _good()
    ledger.append_line(ledger.week_file(home, good["date"]), good)
    assert ledger.load(home)[0].as_dict() == good


def test_an_ordinary_line_with_only_part_of_the_request_fields_is_refused(home):
    good = ledger.make_entry(kind="inquiry", done="x").as_dict()
    ledger.append_line(ledger.week_file(home, good["date"]), dict(good, minutes=5))
    with pytest.raises(ledger.LedgerError):
        ledger.load(home)


def test_inside_start_end_and_minutes_belong_to_a_request_only():
    for kw in ({"minutes": 5}, {"inside": HOST}, {"start": berlin("2026-12-02", "10:00")}):
        with pytest.raises(ledger.LedgerError):
            ledger.make_entry(kind="inquiry", done="x", **kw)


# --------------------------------------------------------------------------- the start from the session history


def test_the_start_is_taken_from_the_session_history(home, host_folder, capsys):
    now = datetime.now(timezone.utc)
    transcript(Path.home(), host_folder, [
        (now - timedelta(minutes=90), "plan the backup of the database"),
        (now - timedelta(minutes=42), "A partner asks: please check the SIZING table of their document"),
        (now - timedelta(minutes=1), "Запиши в отчет"),
    ])
    code, out, err = run(["ledger", "request", "--done", "task about the sizing table", "--start-words",
                          "check the  sizing table"], capsys)
    assert code == 0, err
    assert rows(home)[0]["minutes"] in (41, 42, 43)
    assert "from the session history" in out


def test_session_start_takes_the_newest_match_and_skips_tool_results(tmp_path):
    folder = tmp_path / "projects" / HOST
    folder.mkdir(parents=True)
    t = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)
    transcript(tmp_path / "home", folder, [
        (t - timedelta(minutes=120), "look at the partner document"),
        (t - timedelta(minutes=25), "now look at the partner document again"),
    ])
    assert ledger.session_start("partner document", folder, tmp_path / "home") == berlin("2026-12-02", "15:35")
    with pytest.raises(ledger.LedgerError) as err:
        ledger.session_start("tool answer", folder, tmp_path / "home")
    assert "tool answer" not in str(err.value)


def test_no_transcript_or_no_match_asks_for_the_start(home, host_folder, capsys):
    code, _, err = run(["ledger", "request", "--done", "x", "--start-words", "never said"], capsys)
    assert code == 2 and "--started" in err and "never said" not in err
    transcript(Path.home(), host_folder, [(datetime.now(timezone.utc), "something else")])
    code, _, err = run(["ledger", "request", "--done", "x", "--start-words", "never said"], capsys)
    assert code == 2 and "--started" in err and "never said" not in err


def test_at_is_german_time():
    t = ledger.at("15:20", "2026-12-02")
    assert t.utcoffset() == timedelta(hours=1) and t.astimezone(timezone.utc).hour == 14
    for bad in ("25:00", "3pm", ""):
        with pytest.raises(ledger.LedgerError):
            ledger.at(bad, "2026-12-02")


# --------------------------------------------------------------------------- the owner's correction


def test_the_owner_corrects_start_and_end_of_the_newest_request(home, capsys, monkeypatch):
    monkeypatch.setattr(ledger, "today", lambda: date(2026, 12, 2))
    request("first", "2026-12-02", "10:00", "10:10", p=home)
    ledger.add("proof", "host work", project=HOST, day="2026-12-02", p=home)
    request("second", "2026-12-02", "11:00", "11:10", inside=OTHER_HOST, p=home)
    code, out, err = run(["ledger", "fix-request", "--started", "09:15", "--ended", "10:00", "--inside", HOST],
                         capsys)
    assert code == 0, err
    got = rows(home)
    assert (got[0]["start"], got[0]["end"], got[0]["minutes"]) == ("2026-12-02T09:15+01:00",
                                                                    "2026-12-02T10:00+01:00", 45)
    assert got[1] == ledger.make_entry(kind="proof", done="host work", project=HOST, day="2026-12-02").as_dict()
    assert "09:15 to 10:00 MEZ, 45 min" in out
    assert run(["ledger", "fix-request", "--minutes", "50"], capsys)[0] == 0
    assert (rows(home)[2]["start"], rows(home)[2]["minutes"]) == ("2026-12-02T10:20+01:00", 50)
    assert len(ledger.load(home)) == 3


def test_a_fix_is_refused_without_a_request_or_with_an_end_before_the_start(home, capsys, monkeypatch):
    monkeypatch.setattr(ledger, "today", lambda: date(2026, 12, 2))
    ledger.add("proof", "host work", project=HOST, day="2026-12-02", p=home)
    code, _, err = run(["ledger", "fix-request", "--minutes", "45"], capsys)
    assert code == 2 and "no request" in err
    request("first", "2026-12-02", "10:00", "10:10", p=home)
    assert run(["ledger", "fix-request", "--ended", "09:00"], capsys)[0] == 2
    assert run(["ledger", "fix-request"], capsys)[0] == 2
    assert rows(home)[1]["end"] == "2026-12-02T10:10+01:00"


# --------------------------------------------------------------------------- the reports


@pytest.fixture
def requests_planted(home):
    ledger.add("proof", "host lab built", project=HOST, customer=fixtures.CUSTOMER_CODE, tags=["ecs"],
               day="2026-11-20", p=home)
    request("task about the sizing table", "2026-11-20", "14:00", "14:35", tags=["rds-mssql"], p=home)
    request("task about a partner diagram", "2026-11-21", "09:10", "09:30", tags=["rds-mssql", "obs"], p=home)
    request("task about a backup target price", "2026-11-22", "16:00", "16:15", inside=OTHER_HOST, tags=["cbr"],
            kind="pricing", p=home)
    return home


def test_the_period_report_lists_each_request_on_its_own_line(requests_planted, capsys):
    code, out, err = run(["report", "--period", "--from", "2026-11-01", "--to", "2026-11-30"], capsys)
    assert code == 0, err
    block = out.split("## Requests (3)\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in block.splitlines() if line.startswith("- 2026-")]
    assert lines == [
        "- 2026-11-20 14:00 to 14:35 MEZ (35 min), inquiry, rds-mssql, inside %s: task about the sizing table" % HOST,
        "- 2026-11-21 09:10 to 09:30 MEZ (20 min), inquiry, rds-mssql/obs, inside %s: task about a partner diagram"
        % HOST,
        "- 2026-11-22 16:00 to 16:15 MEZ (15 min), pricing, cbr, inside %s: task about a backup target price"
        % OTHER_HOST]
    assert "- by technology: rds-mssql 2 (55 min), obs 1 (20 min), cbr 1 (15 min)" in block
    assert "- by session done inside: %s 2 (55 min), %s 1 (15 min)" % (HOST, OTHER_HOST) in block
    assert "- requests: 3, 70 min" in out


def test_a_request_is_not_activity_of_the_project_it_was_done_inside(requests_planted, capsys):
    _, out, _ = run(["report", "--period", "--from", "2026-11-01", "--to", "2026-11-30"], capsys)
    host = out.split("### %s\n" % HOST, 1)[1].split("\n## ", 1)[0]
    assert "- ledger kinds: proof 1" in host and "- technologies: ecs 1" in host
    assert "### %s" % OTHER_HOST not in out, "a request alone makes no project active"


def test_the_period_report_says_none_without_requests_and_carries_them_in_html(requests_planted, capsys):
    _, out, _ = run(["report", "--period", "--from", "2026-10-01", "--to", "2026-10-31"], capsys)
    assert "## Requests (0)\n\nnone" in out
    _, page, _ = run(["report", "--period", "--from", "2026-11-01", "--to", "2026-11-30", "--format", "html"], capsys)
    assert "<h2>Requests (3)</h2>" in page and "task about a partner diagram" in page


def test_the_reports_by_key_and_the_list_mark_a_request(requests_planted, capsys):
    _, out, _ = run(["report", "--by", "tech"], capsys)
    assert "inquiry (request inside %s, 14:00 to 14:35 MEZ, 35 min)" % HOST in out
    _, out, _ = run(["ledger", "list"], capsys)
    assert "    request inside %s, 09:10 to 09:30 MEZ, 20 min" % HOST in out


def test_the_career_feed_makes_each_request_a_record_with_its_minutes(requests_planted):
    recs = career.ledger_records(requests_planted, None, date(2026, 11, 30))
    reqs = [r for r in recs if r.key.startswith("request:")]
    assert len(reqs) == 3, "each request its own record, never merged with the host project"
    host = [r for r in recs if r.key == "project:" + HOST]
    assert len(host) == 1 and [n.value for n in host[0].numbers if n.name == "ledger entries"] == [1]
    sizing = next(r for r in reqs if "sizing" in r.claim)
    assert [(n.name, n.value) for n in sizing.numbers if n.name == "minutes"] == [("minutes", 35)]
    assert "a request done inside a project session, 2026-11-20 14:00 to 14:35 MEZ" in sizing.evidence
    assert HOST not in sizing.evidence + sizing.claim


def test_the_weekly_feed_file_carries_the_requests(requests_planted):
    res = career.feed(requests_planted, day=date(2026, 12, 4), repo=None)
    text = res.path.read_text(encoding="utf-8")
    assert "task about a partner diagram" in text and "14:00 to 14:35 MEZ" in text
    assert HOST not in text and OTHER_HOST not in text


# --------------------------------------------------------------------------- the console


def test_the_owner_status_carries_the_requests_and_its_shape_is_checked(requests_planted):
    view = ownerextra.requests(requests_planted, date(2026, 11, 30))
    assert view["readable"] is True and view["since"] == "2026-11-01"
    assert [r["minutes"] for r in view["rows"]] == [15, 20, 35], "newest first"
    assert view["rows"][0] == {"date": "2026-11-22", "start": "2026-11-22T16:00+01:00",
                               "end": "2026-11-22T16:15+01:00", "inside": OTHER_HOST, "kind": "pricing",
                               "tags": ["cbr"], "minutes": 15, "done": "task about a backup target price"}
    status_shape.validate_extras({"requests": view})
    assert "requests" in status_shape.OPTIONAL_FIELDS
    row = view["rows"][0]
    for bad in (dict(view, rows=[dict(row, minutes=0)]), dict(view, rows=[dict(row, start="16:00")]),
                dict(view, rows=[dict(row, start="2026-11-21T16:00+01:00")]),
                dict(view, rows=[dict(row, customer=fixtures.CUSTOMER_CODE)]),
                dict(view, rows=[dict(row, done="two\nlines")]), dict(view, extra=1)):
        with pytest.raises(status_shape.StatusError):
            status_shape.validate_extras({"requests": bad})


def test_an_unreadable_ledger_gives_no_rows(home):
    (home.ledger / "2026-W48.jsonl").write_text("not json\n", encoding="utf-8")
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
    assert [i["done"] for i in got["items"]] == ["task about a partner diagram", "task about the sizing table"]
    assert set(got["items"][0]) == {"date", "start", "end", "kind", "tags", "minutes", "done"}
    assert projects_api.requests_inside(OTHER_HOST, requests_planted, date(2026, 11, 30))["minutes"] == 15


def test_the_pages_and_the_contract_show_the_requests():
    owner = (ROOT / "awb/tcp/web/owner.html").read_text(encoding="utf-8")
    assert 'id="requests"' in owner and "showRequests(s)" in owner and "s.requests" in owner
    assert "German time" in owner and "x.start" in owner
    portal = (ROOT / "awb/tcp/web/portal.html").read_text(encoding="utf-8")
    assert "['requests','Requests']" in portal and "p.requests" in portal and "x.start" in portal
    from awb.tcp.web import contract
    schemas = contract.build()["components"]["schemas"]
    assert "requests" in schemas["OwnerState"]["properties"]
    assert "requests" in schemas["ProjectDetail"]["properties"]
    assert {"start", "end"} <= set(schemas["RequestItem"]["properties"])


# --------------------------------------------------------------------------- the rules and the prompt hook


@pytest.mark.parametrize("text", ["Запиши в отчет", "запиши это в отчёт", "Ок, запиши в отчет пожалуйста",
                                  "Write it to the report", "please put this into the report"])
def test_the_phrase_gives_the_session_the_order(text):
    line = hooks.report_line(text)
    assert line and "awb ledger request" in line and "never a person or company name" in line
    assert "no code is needed and none is asked for" in line and "register" not in line


@pytest.mark.parametrize("text", ["отчет готов?", "write the report", "запиши в OPEN.md", None])
def test_other_prompts_get_no_order(text):
    assert hooks.report_line(text) is None


def test_the_work_rules_name_the_phrase_the_command_and_no_code():
    rules = (ROOT / "seal/work-claude/CLAUDE.md").read_text(encoding="utf-8")
    line = next(line for line in rules.splitlines() if '"Запиши в отчет"' in line)
    assert "awb ledger request" in line and "awb ledger fix-request" in line and "German time" in line
    assert "no code is needed and none is asked for" in line and "never a person or company name" in line
    assert "awb register" not in line


def test_the_prompt_hook_gives_the_order_as_context(home, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"hook_event_name": "UserPromptSubmit",
                                                              "prompt": "Запиши в отчет"})))
    code = hooks.main(["prompt"])
    out = capsys.readouterr().out
    assert code == 0
    context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert hooks.REPORT_LINE in context
