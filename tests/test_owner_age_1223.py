"""The owner's word of 2026-12-23: a question he has not answered in 14 days stops waiting on him, an important one
never does, and a resource that costs money is asked about even when nobody asks. Codes and texts are invented."""
from __future__ import annotations

import datetime as dt
import json
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from awb import (config, hooks, hostwatch, opensweep, owneranswer, ownerage, ownerwait, ownerwaits, projects,
                 reportcodes)
from awb.tcp import owner
from awb.tcp.web import contract, open_decisions
from tests import fixtures as fx
from tests.test_web_owner_api import status_doc

NOW = dt.datetime(2026, 12, 28, 7, 0, tzinfo=dt.timezone.utc)      # a Monday, 08:00 in Berlin
OLD = "- 2026-12-06 owner: which wording for the title. Default: the short one."
ACT = "- 2026-12-06 owner: the summary of the week. Default: publish it."
BARE = "- 2026-12-06 owner: which wording for the footer, tell me in the call"
YOUNG = "- 2026-12-27 owner: which colour for the chart. Default: blue."
UNDATED = "- owner: which order for the chapters. Default: as they are."
HEAD = "| handle | id | type | region | cost class | expiry | state | note |\n|---|---|---|---|---|---|---|---|\n"
RID, RID2 = ("-".join((first, "1111", "4222", "8333", "4444" * 3)) for first in ("0a1b2c3d", "1a1b2c3d"))


def row(handle="ecs-1", rid=RID, kind="ecs demo-node-1, s3.large", cost="-", expiry="-", state="live", note="-"):
    return "| %s | %s | %s | eu-de | %s | %s | %s | %s |\n" % (handle, rid, kind, cost, expiry, state, note)


@pytest.fixture
def world(home, monkeypatch, tmp_path):
    """One project and nothing else that waits; the state folder and the shared folder as the seal makes them."""
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    for name in ("unit_items", "export_items", "build_items", "host_items", "client_items", "billed_items",
                 "dataset_items", "refresh_items", "report_items", "tenant_mode_items", "import_failed_items",
                 "winlab_items", "winlab_ending_items", "winlab_egress_items", "winlab_online_items",
                 "winlab_sent_items"):
        monkeypatch.setattr(ownerwait, name, lambda *a, **k: [])
    monkeypatch.setattr(ownerwait, "notes", lambda *a, **k: [])
    monkeypatch.setenv("AWB_WORK_QUEUE", str(tmp_path / "none" / "a" / "queue.tsv"))
    monkeypatch.setenv(ownerwait.BUILD_OPEN_ENV, str(tmp_path / "diary.md"))
    ownerwait.report_dir().mkdir(parents=True, exist_ok=True)
    (Path(home.shared) / ownerwaits.SHARED_DIR).mkdir(parents=True, exist_ok=True)
    proj = projects.spawn(home, "project", "a goal", fx.CUSTOMER_CODE, home.register)
    return home, proj.code, Path(proj.path)


SHOWN = dt.datetime(2025, 12, 1, tzinfo=dt.timezone.utc)


def write(root, *lines, shown=True):
    """The OPEN.md of the project; SHOWN: his list has had these items since long before their date."""
    (root / "OPEN.md").write_text("# Open\n\n## Waiting on the owner\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    if shown:
        see(SHOWN)


def see(at):
    ownerwaits.record(ownerwait.waiting(ownerwait.open_items(config.paths())[0]), at)


def resources(root, *rows_):
    (root / "RESOURCES.md").write_text("# Resources\n\n" + HEAD + "".join(rows_), encoding="utf-8")


def collect(home, now=NOW, record=False, **kw):
    return ownerwait.collect(home, now=now, record=record, **kw)[0]


def sent(home, now=NOW):
    out = []
    ownerwait.mail(home, lambda s, b: out.append((s, b)) or "sent", now=now)
    return out


def test_an_old_item_with_a_default_leaves_the_list_and_every_count(world):
    home, code, root = world
    write(root, OLD, YOUNG, shown=False)
    see(NOW - dt.timedelta(days=20))
    items = collect(home, record=True)
    assert [it.text for it in items] == ["2026-12-27 owner: which colour for the chart. Default: blue."]
    assert [(it.aged, it.since) for it in ownerwait.LAST_AGED] == [("default", dt.date(2026, 12, 22))]   # seen 12-08
    lines = ownerwait.render(items, 0)
    assert lines[0] == "1 item wait on you" and "short one" not in "\n".join(lines)
    assert "aged: 1 default in force, 0 parked until his word matters: awb owner status --aged" in lines
    aged = "\n".join(ownerwait.aged_lines())
    assert "default in force since 2026-12-22: the short one." in aged
    # the board, the console
    view = ownerwaits.read_summary(home, NOW)
    assert view["hours"][code] == 480.0 and "%s\t1\t" % code in ownerwaits.summary_path(home).read_text()
    rows = ownerwait.page_items(home)
    ownerwait._validate_decisions({"decisions": rows})
    built = contract.build()
    data = {"items": rows, "written": "2026-12-28T07:00:00+00:00", "stale": False}
    assert contract.validate(built, data, contract.ref("OwnerItems")) == []
    # the sessions list, the report workbook
    assert projects.waiting(home)[0]["owner"] and reportcodes.whose_move("active", "## owner\n" + OLD) == "owner"


def test_the_days_are_one_setting(world, monkeypatch):
    home, _code, root = world
    write(root, YOUNG)
    assert len(collect(home)) == 1
    monkeypatch.setattr(ownerage, "DAYS", 1)
    assert collect(home) == [] and len(ownerwait.LAST_AGED) == 1


def test_an_act_or_no_default_is_parked_and_its_default_is_never_said_to_be_taken(world):
    home, _code, root = world
    write(root, ACT, BARE)
    assert collect(home) == []
    assert [it.aged for it in ownerwait.LAST_AGED] == ["parked", "parked"]
    text = "\n".join(ownerwait.aged_lines())
    assert text.count("needs his word when it matters: 2026") == 2
    assert "publish it" not in text and "in force" not in text


@pytest.mark.parametrize("said", ["send it", "rotate it", "pay it", "order two", "put it in the bucket", "revoke it",
                                  "wird verschickt", "wir bestellen es", "veröffentlichen", "отправить", "оплатить",
                                  "опубликовать", "stop it", "create one"])
def test_an_irreversible_act_in_any_of_the_three_languages_parks(said):
    assert ownerage.state_of("2026-12-06 owner: x? Default: %s." % said, True) == "parked"


def test_words_that_only_look_like_an_act_do_not_park():
    for said in ("in order to be short, the long one", "the output stays", "the computer model"):
        assert ownerage.state_of("2026-12-06 owner: x? Default: %s." % said, True) == "default", said


def test_an_item_without_a_date_does_not_age(world):
    home, _code, root = world
    write(root, UNDATED, shown=False)
    see(NOW - dt.timedelta(days=20))
    assert len(collect(home)) == 1 and ownerwait.LAST_AGED == []


def test_only_questions_age(world, monkeypatch):
    home, code, _root = world
    old = [ownerwait.Item(code, "lab run on t ended with 1 failed delete: vpc", "project session", source="lab"),
           ownerwait.Item("unit", "x FAILED", "", kind="failed", source="2026-11-01 unit"),
           ownerwait.Item("login", "the login has ended", "his terminal", source="2026-11-01 login")]
    ownerwaits.record(old, NOW - dt.timedelta(days=40))
    monkeypatch.setattr(ownerwait, "lab_run_items", lambda p: old)
    items = collect(home, record=True)
    assert [it.label for it in items if it.kind != "resources"] == [code, "unit", "login"]
    assert ownerwait.LAST_AGED == [] and ownerwait.LAST_PARKED == []
    assert code in ownerwaits.read_summary(home, NOW)["hours"]


def test_a_changed_item_and_one_he_brings_back_start_again(world):
    home, code, root = world
    write(root, OLD, shown=False)
    assert len(collect(home)) == 1                  # his list never showed it: new to him, whatever its date
    see(NOW - dt.timedelta(days=20))
    assert collect(home, record=True) == []
    handle = ownerwait.LAST_AGED[0].handle
    assert ownerwait.unpark(handle, home, NOW) == 1
    assert len(collect(home, now=NOW + dt.timedelta(days=13))) == 1
    assert collect(home, now=NOW + dt.timedelta(days=15), record=True) == []
    # the project rewrites it and keeps the date: a new question, before and after the next record
    later = NOW + dt.timedelta(days=15)
    write(root, OLD.replace("title", "subtitle"), shown=False)
    assert len(collect(home, now=later)) == 1 and len(collect(home, now=later, record=True)) == 1
    assert collect(home, now=later + dt.timedelta(days=14), record=True) == []
    with pytest.raises(ValueError):
        ownerwait.unpark("zzzz-999", home, NOW)


def test_the_command_lists_them_and_brings_one_back(world, capsys):
    home, _code, root = world
    write(root, OLD.replace("2026-12-06", "2026-01-06"))
    assert owner.main(["status", "--aged"]) == 0
    out = capsys.readouterr().out
    assert "default in force since 2026-01-20: the short one." in out and "awb owner status --unpark HANDLE" in out
    handle = ownerwait.LAST_AGED[0].handle
    assert owner.main(["status", "--unpark", handle]) == 0 and "1 open wait of %s" % handle in capsys.readouterr().out
    assert owner.main(["status", "--aged"]) == 0 and capsys.readouterr().out == "no owner item is aged\n"
    assert owner.main(["status", "--unpark", "zzzz-999"]) == 2


def test_his_answer_to_an_aged_item_works_as_on_a_live_one(world):
    home, code, root = world
    write(root, OLD)
    assert collect(home) == []
    item = ownerwait.LAST_AGED[0]
    out = owneranswer.answer(home, [item.handle], default=True, now=NOW)
    assert "answer written to %s" % code in out[0]
    assert collect(home) == [] and ownerwait.LAST_AGED == []            # answered, no longer aged


def test_a_session_reads_its_defaults_in_force_and_is_never_told_a_default_is_taken(world):
    home, code, root = world
    write(root, OLD, ACT, YOUNG, shown=False)
    before = (root / "OPEN.md").read_bytes()
    see(NOW - dt.timedelta(days=20))
    collect(home, record=True)
    text = (root / "OPEN.md").read_text(encoding="utf-8")
    lines = ownerage.session_lines(home, code, text, NOW)
    assert "go on with them and do not ask him again" in lines[0] and "the short one" in lines[0]
    assert "Never carry one out by yourself" in lines[1] and "publish" not in lines[1] and len(lines) == 2
    shared = ownerwaits.aged_path(home).read_text(encoding="utf-8")
    assert "short" not in shared and shared.count(code) == 2
    # a list that is too old says nothing; none at all: the date alone
    assert ownerage.session_lines(home, code, text, NOW + dt.timedelta(hours=4)) == []
    ownerwaits.aged_path(home).unlink()
    assert len(ownerage.session_lines(home, code, text, NOW)) == 2
    assert (root / "OPEN.md").read_bytes() == before


def test_the_session_start_and_the_sweep_carry_it(world, monkeypatch):
    home, code, root = world
    write(root, *[OLD.replace("title", "part %d" % n).replace("2026-12-06", "2026-01-06") for n in range(21)])
    assert hooks._aged_notes(home, root)[0].startswith("defaults in force")
    assert "and 13 more" in hooks._aged_notes(home, root)[0]
    assert "aged, item 1, 2, 3" in opensweep.sweep(root)
    assert opensweep.reminder(root, home) is None


def test_a_decision_of_the_diary_ages_and_the_console_marks_it(world, tmp_path, monkeypatch):
    home, _code, _root = world
    monkeypatch.setattr(ownerage, "DECISIONS_AGE", True)
    diary = tmp_path / "diary.md"
    diary.write_text("- 2026-01-02 The heading: shall it be shorter? Default: it stays as it is.\n", encoding="utf-8")
    ownerwaits.record(ownerwait.decision_items(diary), SHOWN)
    assert collect(home) == [] and ownerwait.LAST_AGED[0].aged == "default"
    d = open_decisions.Decisions(answers=tmp_path / "answers.jsonl", diary=diary).rows()
    assert (d["rows"][0]["aged"], d["rows"][0]["since"]) == ("default", "2026-01-16")
    assert contract.validate(contract.build(), d, contract.ref("OpenDecisions")) == []


def test_the_monday_mail_has_one_line_and_no_other_day_a_word(world):
    home, _code, root = world
    write(root, OLD.replace("12-06", "12-10"), ACT.replace("12-06", "12-10"), YOUNG)
    subject, body = sent(home)[0]
    assert subject == "Workbench: 1 item wait on you"
    assert "the week: 1 closed by default, 1 parked, 1 unanswered for more than 7 days, 0 of them important: " \
           "awb owner status --aged\n" in body
    assert body.splitlines()[1].startswith("the week: ")          # a long mail loses its end, never this line
    tuesday = sent(home, NOW + dt.timedelta(days=1))[0][1]
    assert "the week" not in tuesday and "aged" not in tuesday and "parked" not in tuesday


# --------------------------------------------------------------------------- what is important: facts of today only


@pytest.mark.parametrize("said", ["the answer to the customer on the price", "the password of the stand",
                                  "delete the old notes", "the offer is due soon", "the server stays", "by 2027-02-01",
                                  "the text of 2026-12-20", "the ask 2026-12-30-tcp-q7m4-1"])
def test_no_word_in_an_item_makes_it_important(world, said):
    home, _code, root = world
    write(root, "- 2026-12-06 owner: %s. Default: later." % said)
    assert collect(home) == [] and len(ownerwait.LAST_AGED) == 1


@pytest.mark.parametrize("said, day", [("the text by 2026-12-30", 30), ("bis 28.12.2026", 28), ("by 2027-01-11", 11)])
def test_a_day_that_is_near_keeps_an_old_item_on_the_list(world, said, day):
    home, _code, root = world
    write(root, "- 2026-10-06 owner: %s. Default: later." % said)
    assert [it.important for it in collect(home)] == ["deadline"]
    assert ownerage.near_day("owner: " + said, NOW.date()).day == day
    assert collect(home, now=NOW + dt.timedelta(days=20)) == []


def test_an_answer_to_the_customer_is_a_file_of_the_project_and_counts_for_thirty_days(world):
    home, code, root = world
    (root / "deliverables").mkdir(exist_ok=True)
    (root / "deliverables" / "answer-en.md").write_text("x", encoding="utf-8")
    one = "- 2026-12-06 owner: deliverables/answer-en.md waits for his reading. Default: later."
    write(root, one, one.replace("answer-en", "missing-en"))
    items = collect(home)
    assert [it.important for it in items] == ["customer"] and len(ownerwait.LAST_AGED) == 1
    write(root, one, one.replace("his reading", "the owner"))
    (line,) = collect(home)
    assert line.kind == "answers" and line.text == "2 answers to the customer wait since 2026-12-06"
    rows = [r for r in ownerwait.page_items(home) if "parked" not in r]
    ownerwait._validate_decisions({"decisions": rows})
    assert collect(home, now=NOW + dt.timedelta(days=9)) == []             # older than 30 days


def snapshot(home, items, cost=None, day="2026-12-28"):
    folder = Path(home.shared) / "tenants" / "test-10491"
    (folder / "snapshots").mkdir(parents=True, exist_ok=True)
    (folder / "snapshots" / ("%s.json" % day)).write_text(json.dumps({"items": items}), encoding="utf-8")
    (folder / "handles.json").write_text(json.dumps({"handles": {"ecs-9": RID, "evs-9": RID2}}), encoding="utf-8")
    if cost is not None:
        (folder.parent / "cost.json").write_text(json.dumps({
            "computed": "%sT05:00:00Z" % day, "currency": "EUR",
            "items": [{"tenant": "test-10491", "handle": h, "monthly": m, "status": "priced"}
                      for h, m in cost.items()]}), encoding="utf-8")


def live(home, code="", **kw):
    snapshot(home, [{"handle": "ecs-9", "kind": "ecs", "created": "2026-11-10T08:00:00Z", "project": code},
                    {"handle": "evs-9", "kind": "evs", "created": "2026-11-11T08:00:00Z", "project": "",
                     "attached": "ecs-9"}], **kw)


def money(home, now=NOW):
    return [it.shown for it in collect(home, now=now) if it.kind == "resources"]


def test_a_project_has_one_money_line_and_the_questions_about_it_merge_into_it(world):
    home, code, root = world
    resources(root, row(), row("evs-1", RID2, "evs data disk"), row("ecs-4", "gone", "ecs demo-node-4"))
    write(root, "- 2026-10-06 owner: demo-node-1 for the tests. Default: as it is.",
          "- 2026-12-27 owner: evs-1 is full. Default: later.",
          "- 2026-12-06 owner: demo-node-4 again. Default: later.")
    live(home, cost={"ecs-9": 730.0})
    items = collect(home)
    assert [(it.kind, it.shown) for it in items] == [("resources", "1 machine and 1 disk live since 2026-11-10, about "
                                                      "24.00 EUR per day, cost of 1 not known: keep or stop?")]
    assert items[0].per_day == Decimal("24.00") and "2 open questions name it" in items[0].block
    assert len(ownerwait.LAST_MERGED) == 2 and len(ownerwait.LAST_AGED) == 1      # what does not live is no fact
    rows = ownerwait.page_items(home)
    assert rows[0]["item"] is None and rows[0]["per_day"] == 24.0 and sum("parked" in r for r in rows) == 3
    ownerwait._validate_decisions(status_doc(decisions=json.loads(json.dumps(rows)), decisions_built=1))
    data = {"items": rows, "written": "2026-12-28T07:00:00+00:00", "stale": False}
    assert contract.validate(contract.build(), data, contract.ref("OwnerItems")) == []
    # the command still shows every question of the project
    assert len([it for it in collect(home, view="all", code=code) if it.kind == "owner"]) == 2


def test_only_what_lives_and_bills_in_the_newest_snapshot_counts(world):
    home, code, root = world
    resources(root, row())
    assert money(home) == []                                    # RESOURCES.md alone proves nothing
    live(home, code, cost={"ecs-9": 0, "evs-9": 73.0})           # a stopped server is free, its disk is not
    assert money(home) == ["1 disk live since 2026-11-11, about 2.40 EUR per day: keep or stop?"]
    live(home, code, cost={}, day="2026-12-28")
    assert money(home) == ["1 machine and 1 disk live since 2026-11-10, cost not known: keep or stop?"]
    assert money(home, NOW + dt.timedelta(days=9)) == []        # an old snapshot is no word on what lives
    snapshot(home, [])
    assert money(home) == []


def test_a_day_a_resource_is_wanted_until_leaves_it_out_until_a_question_names_it(world):
    home, _code, root = world
    live(home, cost={"ecs-9": 730.0, "evs-9": 0})
    write(root, YOUNG)
    for wanted in (row(expiry="2026-12-31"), row(note="kept until 2027-01-15 on his word")):
        resources(root, wanted)
        assert money(home) == [], wanted
    write(root, "- 2026-12-27 owner: ecs-1 goes when? Default: later.")
    assert len(money(home)) == 1
    write(root, YOUNG)
    resources(root, row(expiry="2026-12-27"))                    # the day is over
    assert len(money(home)) == 1


def test_a_parked_project_with_a_machine_has_its_line_too(world):
    home, code, _root = world
    live(home, code)
    projects.park(home, code, "waits on the customer")
    assert [it.kind for it in collect(home)] == ["resources"]


def test_an_open_lab_run_counts_and_its_own_line_folds_into_the_money_line(world, monkeypatch):
    home, code, _root = world
    from awb import labruns

    run = {"id": "run-20261220-100000-abcd", "project": code, "tenant": "test-10491", "state": "open",
           "started": "2026-12-20T10:00:00Z", "started_ts": NOW.timestamp() - 8 * 86400,
           "created": [{"label": "ecs cloudservers", "state": "live", "delete": {"path": "/v1/x/" + RID}},
                       {"label": "vpc vpcs", "state": "live", "delete": {"path": "/v1/x/y"}}]}
    monkeypatch.setattr(labruns, "load_runs", lambda p: [run])
    assert money(home) == ["1 machine live since 2026-12-20, cost not known: keep or stop?"]


# --------------------------------------------------------------------------- the list he sees


def many(world, monkeypatch, tmp_path):
    """A long list: 25 young questions of the project, 6 decisions, 2 failed ends of lab runs, 3 late answers."""
    home, code, root = world
    write(root, *["- 2026-12-27 owner: heading %d, long or short. Default: short." % n for n in range(25)],
          "- owner: the thing from before")
    (tmp_path / "diary.md").write_text("".join(
        "- 2026-12-2%d heading %d: shall it be shorter? Default: no.\n" % (n, n) for n in range(6)), encoding="utf-8")
    failed = [ownerwait.Item(code, "lab run on t%d ended with 1 failed delete: vpc" % n, ownerwait.WHERE_SESSION,
                             "awb lab run end --tenant t%d" % n, extra="failed", source="lab %d" % n) for n in (1, 2)]
    other = [ownerwait.Item("Q-%04d" % n, "a row of the queue", ownerwait.WHERE_STEERING, source="q%d" % n)
             for n in range(12)]
    monkeypatch.setattr(ownerwait, "lab_run_items", lambda p: list(failed))
    monkeypatch.setattr(ownerwait, "build_items", lambda *a: list(other))
    from awb import devask

    monkeypatch.setattr(devask, "status_items", lambda p, view: [
        ownerwait.Item("ask-%d" % n, "development is late: ask-%d" % n, "", kind="dev-overdue") for n in range(3)])
    return home, code


def test_a_long_list_folds_into_one_line_per_project_and_kind(world, monkeypatch, tmp_path):
    home, code = many(world, monkeypatch, tmp_path)
    items = collect(home)
    lines = ownerwait.render(items, 0)
    assert lines[0] == "16 items wait on you"
    said = [ln for ln in lines if not ln.startswith(("    ", "Q-"))]
    assert any(ln.startswith("%s  25 open questions  [project session]" % code) for ln in said)
    assert any(ln.startswith("decision  6 open decisions of build/OPEN.md") for ln in said)
    assert any(ln.startswith("%s  2 lab runs ended with failed deletes" % code) for ln in said)
    assert "development: 3 answers of development are late: awb dev status" in said
    assert "    awb lab run end --tenant t2" in lines
    assert "1 unclear item of OPEN.md wait on their projects, not on you: awb owner status --all" in lines
    # the command shows them one by one, the console has its buttons
    assert len([it for it in collect(home, view="all", code=code) if it.kind == "owner"]) == 26
    assert len([r for r in ownerwait.page_items(home) if "parked" not in r]) == ownerwait.PER_PROJECT


def test_the_mail_names_three_important_items_and_counts_the_rest(world, monkeypatch, tmp_path):
    home, code = many(world, monkeypatch, tmp_path)
    live(home, code, cost={"ecs-9": 730.0, "evs-9": 73.0})
    subject, body = sent(home, NOW + dt.timedelta(days=1))[0]
    assert subject == "Workbench: 17 items wait on you"
    assert body.splitlines()[1] == "important, the costliest and the oldest first:"
    assert "1 machine and 1 disk live since 2026-11-10, about 26.40 EUR per day" in body
    assert "and 16 more: 1 with questions of the projects, 1 with decisions, 14 others: awb owner status\n" in body
    assert "heading" not in body and "a row of the queue" not in body


def test_a_monday_asks_once_per_project_about_its_parked_items(world):
    home, code, root = world
    write(root, *[ACT.replace("week", "week %d" % n) for n in range(3)], OLD)
    line = "%s: 3 old questions parked, still relevant? awb owner status --aged %s" % (code, code)
    assert line in sent(home)[0][1].splitlines()
    assert sent(home, NOW + dt.timedelta(days=1)) == []           # nothing waits, no other day has a word
    collect(home)
    monkey = [ownerwait.Item("tcp-%s" % c, "x", "", kind="owner", aged="parked", since=NOW.date())
              for c in ("kx2a", "b3np", "c4rt", "q7m4", "w5dz", "m2hj")]
    ownerwait.LAST_AGED[:] = monkey
    assert len(ownerwait.parked_questions(home)) == ownerwait.WEEK_PROJECTS


def test_the_costliest_and_the_oldest_come_first():
    def item(name, cost=None, waited=0.0):
        return ownerwait.Item("tcp-q7m4", name, "", important="resource", waited=waited, kind="owner",
                              per_day=None if cost is None else Decimal(cost))
    got = ownerwait.important_items([item("young"), item("cheap", "1.00", 900.0), item("old", None, 500.0),
                                     item("dear", "90.00")])
    assert [it.text for it in got] == ["dear", "cheap", "old", "young"]


# --------------------------------------------------------------------------- 8: a transient timer


def test_a_living_transient_timer_is_no_failure():
    def run(cmd, **kw):
        if "list-unit-files" in cmd:
            out = "awb-once.timer transient -\nawb-gone.timer transient -\nawb-off.timer disabled enabled\n"
        else:
            out = ("Id=awb-once.timer\nActiveState=active\nResult=success\n\n"
                   "Id=awb-gone.timer\nActiveState=inactive\nResult=success\n\n"
                   "Id=awb-off.timer\nActiveState=active\nResult=success\n")
        return subprocess.CompletedProcess(cmd, 0, out, "")
    assert hostwatch.units(run) == [{"unit": "awb-gone.timer", "result": "inactive"},
                                    {"unit": "awb-off.timer", "result": "disabled"}]
