"""UX review 2026-12-21: fix 2 (his yes U2: a failed awb unit mails him at once, mail only) and U5 (owner items
older than 21 days are parked, back when touched).

The names here are the invented ones of tests/fixtures.py; the journal, systemctl and the mail are fakes."""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from awb import config, ownerwait, ownerwaits
from awb.ownerwait import Item, WHERE_SESSION
from awb.tcp import dataset, owner
from awb.tcp.web import owner_actions
from tests import fixtures as fx
from tests.test_seal import SETUP, VERIFY, USER, dropin_lines, fakebin, run_script  # noqa: F401
from tests.test_web_owner_api import status_doc

REPO = Path(__file__).resolve().parents[1]


def _unitfail():
    """awb.unitfail, imported in the test: the old code has no such module, so each test fails there on its own."""
    from awb import unitfail

    return unitfail
NOW = dt.datetime(2026, 12, 21, 6, 4, tzinfo=dt.timezone.utc)
UNIT = "awb-dataset-weekly.service"
A = "tcp-q7m4"
B = "tcp-kx2a"


# --------------------------------------------------------------------------- U2 (a): the seal


def test_u2_every_awb_unit_gets_the_mail_template_in_on_failure_and_verify_proves_it(fakebin):
    """One drop-in of the prefix awb- per kind gives every awb-* unit OnFailure=awb_unit_failed@%n.service; the
    template runs `awb owner failed %i` as the owner, reads the journal through its group, keeps its state folder
    and names no OnFailure= itself (its name starts with awb_, so no drop-in of the prefix reaches it)."""
    unitfail = _unitfail()
    for args in (["--dry-run"], ["--update", "--dry-run"]):
        res = run_script(SETUP, args, fakebin)
        assert res.returncode == 0, res.stderr
        for kind in ("service", "timer"):
            drop = dropin_lines(res.stdout, "/etc/systemd/system/awb-.%s.d/10-awb-on-failure.conf" % kind)
            assert "[Unit]" in drop and "OnFailure=awb_unit_failed@%n.service" in drop
        tpl = dropin_lines(res.stdout, "/etc/systemd/system/awb_unit_failed@.service")
        for want in ("Type=oneshot", "User=%s" % USER, "Group=awb", "SupplementaryGroups=systemd-journal",
                     "ExecStart=/usr/local/bin/awb owner failed %i", "StateDirectory=awb-unit-failed",
                     "StateDirectoryMode=0700", "Environment=AWB_UNIT_FAILED=/var/lib/awb-unit-failed",
                     "RestrictAddressFamilies=AF_UNIX", "NoNewPrivileges=yes"):
            assert want in tpl, want
        assert not [x for x in tpl if x.startswith("OnFailure=")]
        assert unitfail.TEMPLATE == "awb_unit_failed@.service" and not unitfail.TEMPLATE.startswith("awb-")
    res = run_script(VERIFY, ["--dry-run"], fakebin)
    assert res.returncode == 0, res.stderr
    checks = [x[6:] for x in res.stdout.splitlines() if x.startswith("CHECK ")]
    assert "every awb unit names OnFailure=awb_unit_failed@%n.service and the template mails the owner as the " \
           "owner" in checks
    verify = VERIFY.read_text(encoding="utf-8")
    assert 'systemctl show -p OnFailure --value "$u"' in verify


# --------------------------------------------------------------------------- U2 (a): the mail


def _journal(lines, rc=0):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "journalctl":
            return SimpleNamespace(returncode=rc, stdout="\n".join(lines) + "\n", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="")
    return run, calls


INVOCATION = "0123456789abcdef" * 2
SECRET = "db_pass" + 'word = "' + "t7Kq2Zp9" + "Lw4Rx8Vn3Bm6Yc" + '"'


def test_u2_a_failed_unit_mails_the_unit_the_german_time_and_the_journal_without_a_secret(monkeypatch, tmp_path):
    """The mail goes to the owner: the lines take the check of the owner status (owner.push_check, no name check
    since B-089) and the secret check of our own output; a line with a secret is [withheld]."""
    unitfail = _unitfail()
    monkeypatch.setenv(unitfail.STATE_ENV, str(tmp_path))
    run, calls = _journal(["Starting the weekly publish", "awb dataset: build: refused, nothing was built: "
                           "CHANGES.jsonl: name at line 3 (KB-WROX)", "the config said " + SECRET])
    sent, checked = [], []
    word = unitfail.handle(UNIT, env={"MONITOR_SERVICE_RESULT": "exit-code", "MONITOR_INVOCATION_ID": INVOCATION},
                           send=lambda s, b: sent.append((s, b)) or "sent", run=run,
                           check=lambda text: checked.append(text) or "passed", now=NOW)
    assert word == "sent" and len(sent) == 1
    subject, body = sent[0]
    assert subject == "Workbench: FAILED %s" % UNIT
    assert "%s failed at 2026-12-21 07:04 MEZ (exit-code)." % UNIT in body
    assert "    awb dataset: build: refused, nothing was built: CHANGES.jsonl: name at line 3 (KB-WROX)" in body
    assert "    [withheld]" in body and "t7Kq2Zp9" not in body and "t7Kq2Zp9" not in checked[0]
    assert "1 journal line(s) withheld: a secret, a key, a token or a home path." in body
    assert "journalctl -u %s -n 50" % UNIT in body
    assert ["journalctl", "--no-pager", "--quiet", "-o", "cat", "-n", "15",
            "_SYSTEMD_INVOCATION_ID=" + INVOCATION] in calls
    assert unitfail.load() == {UNIT: {"result": "exit-code", "since": "2026-12-21T06:04:00Z", "mail": "sent"}}
    raw = (tmp_path / unitfail.STATE_FILE).read_text(encoding="utf-8")
    assert "KB-WROX" not in raw and "t7Kq2Zp9" not in raw
    # the default check is the one of the owner status
    assert unitfail.screened(["a plain line"]) == (["a plain line"], "")


def test_u2_a_check_that_finds_sends_no_line_and_a_task_unit_is_skipped(monkeypatch, tmp_path):
    unitfail = _unitfail()
    monkeypatch.setenv(unitfail.STATE_ENV, str(tmp_path))
    run, _ = _journal(["a line of the run"])
    sent = []
    word = unitfail.handle("awb-refresh-weekly.service", env={}, send=lambda s, b: sent.append(b) or "sent", run=run,
                           check=lambda text: "found", now=NOW)
    assert word == "sent" and "a line of the run" not in sent[0]
    assert "1 journal line(s) left out by the check of the owner status." in sent[0]
    assert "(failed)" in sent[0]
    unread, _ = _journal([], rc=1)
    unitfail.handle("awb-refresh-weekly.service", env={}, send=lambda s, b: sent.append(b) or "sent", run=unread,
                    now=NOW)
    assert "The journal of the run could not be read." in sent[1]
    assert unitfail.handle("awb-task-b-012.service", env={}, send=lambda s, b: sent.append(b), run=run,
                           now=NOW) == "skipped"
    assert len(sent) == 2 and "awb-task-b-012.service" not in unitfail.load()
    with pytest.raises(ValueError):
        unitfail.handle("sshd.service; rm", env={}, send=lambda s, b: "sent", run=run, now=NOW)


# --------------------------------------------------------------------------- U2 (b), (d): owner status and console


def _failed_state(tmp_path, monkeypatch):
    unitfail = _unitfail()
    monkeypatch.setenv(unitfail.STATE_ENV, str(tmp_path))
    unitfail.save({UNIT: {"result": "exit-code", "since": "2026-12-21T06:04:00Z", "mail": "sent"}})


def _systemctl(result):
    def run(cmd, **kw):
        assert cmd[:2] == ["systemctl", "show"]
        return SimpleNamespace(returncode=0, stdout="Id=%s\nResult=%s\n" % (UNIT, result), stderr="")
    return run


def test_u2_a_failed_unit_is_the_first_line_of_owner_status_and_on_the_dev_view(home, monkeypatch, tmp_path):
    unitfail = _unitfail()
    _failed_state(tmp_path, monkeypatch)
    real = unitfail.last_results
    monkeypatch.setattr(unitfail, "last_results", lambda units, run=None: real(units, run)
                        if run not in (None, subprocess.run) else {UNIT: "exit-code"})
    monkeypatch.setattr(ownerwait, "open_items", lambda p: ([Item(A, "decide the flavor", WHERE_SESSION,
                                                                  kind="owner", source="decide the flavor")], 0))
    items, _ = ownerwait.collect(home)
    assert items[0].label == "unit" and items[0].kind == "failed"
    assert items[0].text.startswith("%s FAILED (exit-code) at 2026-12-21 07:04 MEZ" % UNIT)
    lines = ownerwait.render(items, 0)
    assert lines[1].startswith("unit: %s FAILED" % UNIT)
    dev, _ = ownerwait.collect(home, view="dev")
    assert [it.text for it in dev if it.label == "unit"] == [
        "%s failed (exit-code) at 2026-12-21 07:04 MEZ: development reads the journal" % UNIT]
    # a unit that ran again with success leaves the list
    assert unitfail.current(run=_systemctl("success")) == []
    assert unitfail.current(run=_systemctl("exit-code")) == [{"unit": UNIT, "result": "exit-code",
                                                              "since": "2026-12-21T06:04:00Z"}]


def test_u2_the_console_shows_the_failed_unit_first_and_red(monkeypatch, tmp_path):
    unitfail = _unitfail()
    _failed_state(tmp_path, monkeypatch)
    monkeypatch.setattr(unitfail, "last_results", lambda units, run=None: {UNIT: "exit-code"})
    view = owner.host()
    assert view["state"] == "bad" and view["units"][0] == {"unit": UNIT, "result": "exit-code",
                                                           "since": "2026-12-21T06:04:00Z"}
    doc = status_doc(host=view)
    ownerwait.validate_status(doc)
    assert owner_actions.answer("/api/owner/state", doc, time.time())[1]["host"]["units"][0]["unit"] == UNIT
    page = (REPO / "awb" / "tcp" / "web" / "owner.html").read_text(encoding="utf-8")
    assert 'tile(box,"Failed units",' in page
    assert page.index('tile(box,"Failed units",') < page.index('tile(box,"Vault",v[0],v[1]);')
    assert '" FAILED: "' in page and "failedUnits.length||bad?\"crit\"" in page


# --------------------------------------------------------------------------- U2 (c): the dataset refusal


def test_u2_the_dataset_refusal_names_file_line_and_fact_never_the_value(home, tmp_path):
    changes = tmp_path / "CHANGES.jsonl"
    rows = [{"dataset": "tcp-facts", "since": "2026-12-14"},
            {"id": "KB-Q7M4", "change": "added", "statement": "ECS offers flavors in eu-de"},
            {"id": "KB-WROX", "change": "amended", "old": "a note of %s on ECS" % fx.PERSON_FORMS[0],
             "statement": "ECS offers flavors in eu-nl"}]
    changes.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    topic = tmp_path / "topics" / "ecs.md"
    topic.parent.mkdir()
    topic.write_text("# ECS\n- the flavors were checked by %s (KB-Q7M4, docs, checked 2026-12-01)\n"
                     % fx.PERSON_FORMS[0], encoding="utf-8")
    problems = dataset.scan_people([changes, topic], [], home.register)
    assert "CHANGES.jsonl: name at line 3 (KB-WROX)" in problems
    assert "topics/ file: name at line 2 (KB-Q7M4)" in problems
    text = " ".join(problems)
    assert fx.PERSON_FORMS[1] not in text and "ecs.md" not in text
    assert dataset.fact_of_line("x (KB-Q7M4, docs)\nmore of it\n", 2) == "KB-Q7M4"
    assert dataset.fact_of_line("no id here\n", 1) is None


# --------------------------------------------------------------------------- U5: parking


T0 = dt.datetime(2026, 11, 23, 17, 48, tzinfo=dt.timezone.utc)


@pytest.fixture
def waits(monkeypatch, tmp_path):
    ownerwait.report_dir().mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("AWB_WORK_QUEUE", str(tmp_path / "no-queue.tsv"))
    folder = Path(config.paths().shared) / ownerwaits.SHARED_DIR
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _items(*texts, code=A):
    return [Item(code, t, WHERE_SESSION, kind="owner", source=t + " (full)", item=i, app="app: destination unavailable.")
            for i, t in enumerate(texts)]


def test_u5_an_item_older_than_21_days_is_parked_out_of_the_list_and_the_count(waits, monkeypatch):
    p = config.paths()
    old, fresh = _items("the old decision"), _items("a new one", code=B)
    ownerwaits.record(old, T0)
    monkeypatch.setattr(ownerwait, "open_items", lambda p: (_items("the old decision") + _items("a new one", code=B), 0))
    later = T0 + dt.timedelta(days=22)
    items, _ = ownerwait.collect(p, record=True, now=later)
    assert [it.text for it in items] == ["a new one"]
    assert [(it.label, it.text) for it in ownerwait.LAST_PARKED] == [(A, "the old decision")]
    lines = ownerwait.render(items, 0)
    assert lines[0] == "1 item wait on you"
    assert "parked: 1 item older than 21 days, back when touched (awb owner status --unpark CODE)" in lines
    assert "    %s: the old decision  waits 528 h" % A in lines
    # the summary of the shared side counts it as parked and not as open; the board reads that
    text = (waits / ownerwaits.SUMMARY).read_text(encoding="utf-8")
    assert "%s\t1\t" % B in text and "# parked\n%s\t1\n" % A in text and "%s\t1\t" % A not in text
    view = ownerwaits.read_summary(p, later)
    assert set(view["hours"]) == {B} and view["parked"] == {A: 1}
    assert "open, parked" in "\n".join(ownerwaits.history_lines(A, ownerwaits.load(), later))
    # touched: back on the list, its wait counts from the touch
    assert ownerwaits.touch(A, later) == 1
    items, _ = ownerwait.collect(p, record=True, now=later + dt.timedelta(hours=1))
    assert sorted(it.text for it in items) == ["a new one", "the old decision"] and ownerwait.LAST_PARKED == []
    # a failure or a system item is never parked
    sysitem = Item("unit", "x FAILED", "", kind="failed", waited=24 * 40.0)
    assert ownerwait.park([sysitem], later) == ([sysitem], [])


def test_u5_the_console_gets_the_parked_items_marked_and_counts_them_apart(waits, monkeypatch):
    p = config.paths()
    ownerwaits.record(_items("the old decision"), T0)
    monkeypatch.setattr(ownerwait, "open_items", lambda p: (_items("the old decision") + _items("a new one", code=B), 0))
    real = ownerwaits._now
    monkeypatch.setattr(ownerwaits, "_now", lambda now=None: real(now or T0 + dt.timedelta(days=22)))
    rows = ownerwait.page_items(p)
    assert [(r["code"], r.get("parked")) for r in rows] == [(B, None), (A, 528)]
    doc = status_doc(decisions=rows, decisions_built=1)
    ownerwait._validate_decisions(doc)
    with pytest.raises(Exception):
        ownerwait._validate_decisions(status_doc(decisions=[dict(rows[1], parked="old")], decisions_built=1))
    page = (REPO / "awb" / "tcp" / "web" / "owner.html").read_text(encoding="utf-8")
    assert 'id="parked"' in page and 'parkedN+" parked"' in page
    assert 'd.items.filter(function(i){return i.parked==null;})' in page
