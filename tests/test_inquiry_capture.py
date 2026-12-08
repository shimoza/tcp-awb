"""Inquiry capture (the owner's wish of 2026-12-08): the Workbench learns from the questions customers and partners
ask in the projects. A ledger entry of kind inquiry carries the question type, the services, the facts that answered
it and the gap; the prompt hook leaves one line for a new task the facts did not cover; `awb kb questions` reports
both and names the candidates for the TCP Facts MCP server; the owner console shows the report.

Every code, id and text here is invented; nothing leaves the process.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path

import pytest

from awb import inquiries, kb, kbfirst, ledger, projects, rulesync, status_shape
from awb.tcp import owner
from awb.tcp.web import owner_actions
from tests import fixtures as fx
from tests.test_lifecycle import spawn
from tests.test_rulesync import old_project

DAY = datetime.date(2026, 12, 2)            # a Wednesday of 2026-W49
CODE = "tcp-q7m4"
OTHER = "tcp-kx2a"
GAP = "no fact on a backup of one database to a bucket"


def ask(home, qtype="how-to", services=("rds",), facts=(), gap="", day=DAY, project=CODE, **kw):
    return ledger.add("inquiry", "the customer asked an invented question", project=project,
                      customer=fx.CUSTOMER_CODE, tags=["rds"], day=day, p=home, qtype=qtype, services=list(services),
                      facts=list(facts), gap=gap, **kw)


# --------------------------------------------------------------------------- the ledger


def test_an_inquiry_keeps_its_type_services_facts_and_gap_and_an_old_entry_stays_valid(home):
    ledger.add("inquiry", "an older inquiry without the fields", project=CODE, day=DAY, p=home)
    e = ask(home, facts=["KB-Q7M4", "KB-KX2A", "KB-Q7M4"], services=["rds", "obs", "rds"])
    assert (e.qtype, e.services, e.facts, e.gap) == ("how-to", ["rds", "obs"], ["KB-Q7M4", "KB-KX2A"], "")
    ask(home, qtype="limit", gap=GAP)
    ask(home, qtype="price", gap="none")
    old, first, second, third = ledger.load(home)
    assert old.qtype == "" and set(old.as_dict()) == set(ledger.FIELDS)
    assert first.as_dict()["facts"] == ["KB-Q7M4", "KB-KX2A"] and first.as_dict()["services"] == ["rds", "obs"]
    assert second.gap == GAP and third.gap == ""
    raw = [json.loads(l) for l in ledger.week_file(home, DAY).read_text(encoding="utf-8").splitlines()]
    assert "qtype" not in raw[0] and raw[2]["qtype"] == "limit"


@pytest.mark.parametrize("kw", [
    dict(qtype="who-knows"),                             # no such type
    dict(services=["RDS"]),                              # not a service key
    dict(services=["migration"]),                        # a topic tag, not a service
    dict(facts=["KB-1"]),                                # not a fact id
    dict(facts=["tcp-q7m4"]),
    dict(gap="two\nlines"),
    dict(gap="x" * (ledger.MAX_ITEM + 1)),
    dict(services=["ecs"] * 0 + ["s%d" % n for n in range(ledger.MAX_SERVICES + 1)]),
])
def test_a_wrong_question_field_is_refused_and_nothing_is_written(home, kw):
    with pytest.raises(ledger.LedgerError) as err:
        ask(home, **kw)
    assert "two" not in str(err.value) and "who-knows" not in str(err.value)
    assert ledger.load(home) == []


def test_the_question_fields_belong_to_an_inquiry_with_a_type(home):
    with pytest.raises(ledger.LedgerError):
        ledger.add("proof", "a proof", day=DAY, p=home, qtype="limit")
    for kw in (dict(services=["rds"]), dict(facts=["KB-Q7M4"]), dict(gap=GAP)):
        with pytest.raises(ledger.LedgerError):
            ledger.add("inquiry", "an inquiry", day=DAY, p=home, **kw)
    assert ledger.load(home) == []


def test_the_command_takes_the_fields_and_the_list_shows_them(home, monkeypatch, capsys):
    monkeypatch.setattr(ledger, "today", lambda: DAY)
    args = ["add", "--kind", "inquiry", "--done", "the partner asked for the flavors of a database", "--project", CODE,
            "--qtype", "flavor-sizing", "--services", "rds,ecs", "--facts", "KB-Q7M4", "--facts", "KB-KX2A",
            "--gap", "none"]
    assert ledger.main(args) == 0
    out = capsys.readouterr().out
    assert "question of type flavor-sizing, 2 service(s), 2 fact(s), no gap" in out
    assert ledger.main(["add", "--kind", "inquiry", "--done", "a question", "--qtype", "how-to", "--gap", GAP]) == 0
    assert "a gap" in capsys.readouterr().out
    assert ledger.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "question: flavor-sizing, services rds,ecs, facts KB-Q7M4,KB-KX2A" in out and "gap: " + GAP in out
    assert ledger.main(["add", "--kind", "inquiry", "--done", "a question", "--qtype", "nonsense"]) == 2
    assert ledger.main(["add", "--kind", "code", "--done", "a change", "--qtype", "limit"]) != 0


# --------------------------------------------------------------------------- the project rules


def test_the_template_and_the_sync_carry_the_inquiry_rule_once(home, register_path, tmp_path):
    pr = spawn(home, register_path)
    text = (Path(pr.path) / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.count(projects.INQUIRY_RULE) == 1 and text.count("\n") <= projects.MAX_CLAUDE_LINES
    assert "--qtype" in projects.INQUIRY_RULE and "--gap" in projects.INQUIRY_RULE
    assert rulesync.sync_project(Path(pr.path)) == []
    root = old_project(tmp_path)
    rulesync.sync_project(root)
    rulesync.sync_project(root)
    synced = (root / "CLAUDE.md").read_text(encoding="utf-8")
    assert synced.count(projects.INQUIRY_RULE) == 1


# --------------------------------------------------------------------------- the misses of the prompt hook


ODD_WORDS = "Wolkenkuckucksheim zebrafarm"
PROMPT = ("the customer asks: can RDS take a backup of one database to OBS, they said %s" % ODD_WORDS)


def miss_lines(home) -> list[dict]:
    out = []
    for f in sorted(inquiries.miss_dir(home).glob("*.jsonl")):
        out += [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines()]
    return out


def test_a_new_task_with_fewer_than_two_facts_leaves_one_line_without_a_word_of_the_prompt(home, register_path):
    pr = spawn(home, register_path)
    root = Path(pr.path)
    assert kbfirst.block(home, "iq-miss", root, PROMPT, now=1000.0) is None
    (row,) = miss_lines(home)
    assert set(row) == {"date", "project", "services", "found"}
    assert row["project"] == root.name and row["found"] == 0 and row["date"] == datetime.date.today().isoformat()
    assert row["services"][:2] == ["rds", "obs"]
    text = "".join(f.read_text(encoding="utf-8") for f in inquiries.miss_dir(home).glob("*.jsonl"))
    for word in ("Wolkenkuckucksheim", "zebrafarm", "customer", "backup", "database"):
        assert word not in text
    # an ordinary prompt inside the same task: no new line
    assert kbfirst.block(home, "iq-miss", root, "fine, go on", now=1060.0) is None
    assert len(miss_lines(home)) == 1


def test_a_task_the_facts_cover_and_another_scope_leave_no_line(home, register_path):
    today = datetime.date.today()
    for n in range(3):
        kb.add("RDS backup of one database to an OBS bucket worked in the invented lab run number %d." % n,
               scope="tcp", tags=["rds"], grade="live", cls="stable", source="an invented lab run",
               checked=(today - datetime.timedelta(days=20)).isoformat(), force_new=True, where=home,
               register_path=home.register, today=today)
    root = Path(spawn(home, register_path).path)
    assert kbfirst.block(home, "iq-hit", root, "customer question: RDS backup of one database to an OBS bucket")
    assert miss_lines(home) == []
    assert kbfirst.block(home, "iq-hcs", root, PROMPT, scope="hcs") is None
    assert miss_lines(home) == []


def test_a_miss_is_bounded_and_never_stops_the_prompt(home, register_path, monkeypatch):
    assert inquiries.record_miss(home, "not a code", ["rds", "not a key", "migration"], 1, DAY) is True
    (row,) = miss_lines(home)
    assert row == {"date": DAY.isoformat(), "project": "none", "services": ["rds"], "found": 1}
    monkeypatch.setattr(inquiries, "MISS_FILE_MAX", 10)
    assert inquiries.record_miss(home, CODE, ["rds"], 0, DAY) is False
    assert len(miss_lines(home)) == 1

    def broken(*a, **kw):
        raise OSError("no room")

    monkeypatch.setattr(ledger, "append_line", broken)
    monkeypatch.setattr(inquiries, "MISS_FILE_MAX", 10 ** 6)
    assert inquiries.record_miss(home, CODE, ["rds"], 0, DAY) is False
    root = Path(spawn(home, register_path).path)
    assert kbfirst.block(home, "iq-broken", root, PROMPT) is None


# --------------------------------------------------------------------------- the report


def fill(home):
    ask(home, facts=["KB-Q7M4"])                                         # answered
    ask(home, gap=GAP)                                                   # a gap
    ask(home, gap="no fact on the login with a directory account", facts=["KB-KX2A"])
    ask(home, qtype="limit", services=["obs"], gap="no fact on the size of one object in a backup",
        day=DAY - datetime.timedelta(days=7), project=OTHER)
    ask(home, qtype="price", services=[], facts=["KB-Q7M4"])
    ledger.add("inquiry", "an older inquiry without the fields", project=CODE, day=DAY, p=home)
    ledger.add("code", "not a question", project=CODE, day=DAY, p=home)
    for services in (["rds"], ["rds", "drs"], []):
        inquiries.record_miss(home, CODE, services, 0, DAY)
    inquiries.record_miss(home, CODE, ["rds"], 1, DAY - datetime.timedelta(weeks=30))    # too old


def test_the_report_counts_by_type_and_service_lists_the_gaps_and_names_the_candidates(home):
    fill(home)
    v = inquiries.gather(DAY, 8, home)
    assert (v["inquiries"], v["answered"], v["share"], v["misses"]) == (5, 2, 0.4, 3)
    assert v["cells"][0] == {"qtype": "how-to", "service": "rds", "asked": 3, "answered": 1, "gaps": 2}
    assert {"qtype": "price", "service": "none", "asked": 1, "answered": 1, "gaps": 0} in v["cells"]
    assert [g["gap"] for g in v["gaps"]][-1].startswith("no fact on the size") and len(v["gaps"]) == 3
    assert v["gaps"][0]["project"] == CODE and v["gaps"][-1]["project"] == OTHER
    assert v["miss_services"] == [{"service": "rds", "count": 2}, {"service": "drs", "count": 1},
                                  {"service": "none", "count": 1}]
    assert v["candidates"] == [{"kind": "service", "key": "rds", "gaps": 2, "misses": 2}]
    assert v["unreadable"] == {"ledger": 0, "misses": 0}
    how = next(b for b in v["by_qtype"] if b["qtype"] == "how-to")
    assert how == {"qtype": "how-to", "asked": 3, "answered": 1, "gaps": 2}
    # one more gap of the same type makes the type a candidate too
    ask(home, services=["dms"], gap="no fact on a queue between two databases")
    v = inquiries.gather(DAY, 8, home)
    assert {"kind": "qtype", "key": "how-to", "gaps": 3, "misses": 0} in v["candidates"]
    # a shorter window leaves the older week out
    assert inquiries.gather(DAY, 1, home)["inquiries"] == 5


def test_the_command_prints_the_report_and_its_json_and_writes_nothing(home, monkeypatch, capsys):
    fill(home)
    before = sorted((p.name, p.stat().st_mtime_ns) for p in Path(home.shared).rglob("*") if p.is_file())
    assert kb.main(["questions", "--weeks", "60"]) == 0
    out = capsys.readouterr().out
    assert "5 recorded, 2 answered by facts (40%)" in out and GAP in out
    assert "how-to" in out and "candidates for the MCP server" in out and "service rds: 2 gaps, 3 misses" in out
    assert kb.main(["questions", "--weeks", "60", "--json"]) == 0
    v = json.loads(capsys.readouterr().out)
    assert v["inquiries"] == 5 and v["misses"] == 4
    assert kb.main(["questions", "--weeks", "0"]) == 2
    capsys.readouterr()
    assert before == sorted((p.name, p.stat().st_mtime_ns) for p in Path(home.shared).rglob("*") if p.is_file())


def test_an_empty_host_and_a_broken_miss_file_give_a_report(home, capsys):
    v = inquiries.gather(DAY, 8, home)
    assert v["inquiries"] == 0 and v["share"] == 0.0 and v["candidates"] == [] and v["gaps"] == []
    assert "none yet" in "\n".join(inquiries.lines(v))
    inquiries.record_miss(home, CODE, ["rds"], 0, DAY)
    f = next(inquiries.miss_dir(home).glob("*.jsonl"))
    with open(f, "a", encoding="utf-8") as fh:
        fh.write("{broken\n" + json.dumps({"date": DAY.isoformat(), "project": "A Name", "services": [],
                                           "found": 0}) + "\n")
    v = inquiries.gather(DAY, 8, home)
    assert v["misses"] == 1 and v["unreadable"]["misses"] == 2
    assert "unreadable: misses 2" in "\n".join(inquiries.lines(v))


# --------------------------------------------------------------------------- the console


def test_the_status_carries_the_questions_in_a_checked_field(home):
    fill(home)
    view = owner.questions(home, DAY)
    assert view["readable"] is True and (view["inquiries"], view["answered"], view["misses"]) == (5, 2, 3)
    assert view["candidates"] == [{"kind": "service", "key": "rds", "gaps": 2, "misses": 2}]
    assert view["gaps"][0]["gap"] and set(view) == status_shape.QUESTIONS_KEYS
    status_shape.validate_extras({"questions": view})
    assert "questions" in status_shape.OPTIONAL_FIELDS and "questions" in status_shape.EXTRA_FIELDS
    assert status_shape.QUESTION_TYPES == ledger.QTYPES == inquiries.QTYPES
    status = {"written": "2026-12-08T15:00:00Z", "vault": {}, "keys": {}, "deployed": {}, "page": {},
              "questions": view}
    assert owner_actions.answer("/api/owner/state", status, 0.0)[1]["questions"] == view
    del status["questions"]
    assert owner_actions.answer("/api/owner/state", status, 0.0)[1]["questions"] == {"readable": False}
    for broken in (dict(view, cells=[dict(view["cells"][0], service="A Name")]),
                   dict(view, cells=[dict(view["cells"][0], qtype="else")]),
                   dict(view, gaps=[dict(view["gaps"][0], project="A Name")]),
                   dict(view, gaps=[dict(view["gaps"][0], gap="two\nlines")]),
                   dict(view, candidates=[{"kind": "service", "key": "A Name", "gaps": 1, "misses": 1}]),
                   dict(view, extra=1)):
        with pytest.raises(status_shape.StatusError):
            status_shape.validate_extras({"questions": broken})


def test_a_ledger_that_cannot_be_read_gives_an_unreadable_field(home):
    assert owner.questions(home, DAY)["readable"] is True
    f = ledger.week_file(home, DAY)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("{broken\n", encoding="utf-8")
    assert owner.questions(home, DAY) == {"readable": False}
    status_shape.validate_extras({"questions": {"readable": False}})


def test_the_page_draws_the_questions_and_the_contract_names_the_field():
    from awb.tcp.web import contract

    page = (Path(owner_actions.__file__).parent / "owner.html").read_text(encoding="utf-8")
    assert "showQuestions(s.questions" in page and 'id="questions"' in page and 'id="question-gaps"' in page
    assert "Customer questions" in page and "awb kb questions" in page
    doc = contract.build()
    assert "OwnerQuestions" in doc["components"]["schemas"]
    assert (contract.REPO / "docs" / "api" / "openapi.yaml").read_text(encoding="utf-8") == contract.to_yaml(doc)
