"""Unreadable is never green (the security review of 2026-12-22, C1, C3, C5 to C8, C10, C11, C13 to C17): a list the
owner's timer could not read has its name in the status field `unread` and the pages say so instead of "none". The
scripts of both pages run under node. Codes and invented names only."""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from awb import channels, config, events, importfail, intake_counts, labruns, redolog, status_shape, wipelearn, winlab
from awb.tcp import owner, ownerextra
from awb.tcp.web import contract, holds, nowhealth, owner_actions, reader_api, wipe_review
from tests import fixtures as fx
from tests.test_owner_page_running_ended import HARNESS, PAGE

CODE = "tcp-q7m4"
RUN = "run-20261223-091500-ab2c"
PORTAL = Path(PAGE).with_name("portal.html")


def record(**kw) -> dict:
    return {"id": RUN, "project": CODE, "tenant": fx.TENANT_ONE_NEW, "started": "2026-12-23T09:15:00Z",
            "state": "open", "calls": 0, "resources": [], **kw}


@pytest.fixture
def status(home, monkeypatch, tmp_path):
    """collect() of the owner's timer on a clean home, with one alert channel that is alive."""
    monkeypatch.setenv("AWB_WINLAB_REGISTRY", str(tmp_path / "winlab.json"))
    monkeypatch.setattr(winlab, "load", lambda path=None: {})
    monkeypatch.setattr(channels, "read", lambda *a, **kw: {"rows": [
        {"channel": "mail", "state": "ok", "last": None, "why": "sent"}], "bad": 0}, raising=False)
    monkeypatch.setattr(owner, "channels", lambda: {"rows": [
        {"channel": "mail", "state": "ok", "last": None, "why": "sent"}], "bad": 0})

    def run() -> dict:
        got = owner.collect(home)
        status_shape.validate_extras(got)
        return got
    return run


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def as_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- the owner's timer


def test_a_missing_file_is_an_empty_list_that_was_read(status):
    assert status()["unread"] == []


BREAK = {
    "a lab run record that is no JSON": (lambda p: put(labruns.runs_dir(p) / (RUN + ".json"), "{"), {"lab_runs"}),
    "an open lab run the list leaves out": (
        lambda p: put(labruns.runs_dir(p) / (RUN + ".json"), json.dumps(record(project="?"))), {"lab_runs"}),
    "a kept list that is no JSON": (lambda p: put(labruns.kept_dir(p) / (CODE + ".json"), "["), {"kept"}),
    "an import log that is a folder": (
        lambda p: as_folder(importfail.log_path(p, fx.CUSTOMER_CODE)), {"import_failed", "import_held"}),
    "the state of the redo": (lambda p: put(redolog.state_path(p), "[]"), {"import_redone"}),
    "the events file": (lambda p: as_folder(events.folder(p) / events.FILE), {"running", "ended"}),
    "an ask of another shape": (
        lambda p: put(p.shared / "notices" / "dev" / "2026-12-23-tcp-q7m4-1.md", "no header\n"), {"dev_asks"}),
    "the intake counts": (lambda p: put(intake_counts.counts_path(p), "{"), {"intake"}),
    "the review queue": (lambda p: as_folder(wipelearn.review_file(p)), {"wipe_learn"}),
}


@pytest.mark.parametrize("what", sorted(BREAK))
def test_what_cannot_be_read_is_named(status, home, what):
    make, names = BREAK[what]
    make(home)
    assert names <= set(status()["unread"]), what


def test_a_channel_check_that_raises_or_knows_nothing_is_not_read(home, monkeypatch, status):
    unknown = {"rows": [{"channel": "mail", "state": "unknown", "last": None, "why": "no answer"}], "bad": 0}
    for answer in ({"rows": [], "bad": 0}, unknown):
        monkeypatch.setattr(owner, "channels", lambda answer=answer: answer)
        assert "channels" in status()["unread"]


def test_a_lab_registry_that_cannot_be_read_is_named(status, monkeypatch):
    def refuse(path=None):
        raise winlab.WinlabError("the lab registry cannot be read")
    monkeypatch.setattr(winlab, "load", refuse)
    assert "winlab_rules" in status()["unread"]


def test_the_oldest_asks_stay_when_the_list_is_cut(home, monkeypatch):
    from awb import devask

    folder = home.shared / devask.FOLDER
    folder.mkdir(parents=True)
    names = ["%s-%04d" % (CODE, n) for n in range(201)]
    monkeypatch.setattr(devask, "FILE_RE", re.compile(r"tcp-q7m4-\d{4}"))
    for n in names:
        (folder / n).write_text("")
    start = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(devask, "read", lambda path: {
        "state": "open", "project": CODE, "title": "t", "blocks": False,
        "created": (start + dt.timedelta(minutes=int(path.name[-4:]))).isoformat()})
    rows = nowhealth.ask_rows(home, lambda text: (text, None))
    assert len(rows) == 200 and rows[0]["file"] == names[0]


def test_the_summary_of_the_project_pages_is_no_measurement_when_a_record_was_not_read(tmp_path):
    p = SimpleNamespace(shared=tmp_path)
    now = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
    ownerextra_holds = ownerextra.holds({"readable": True, "bucket": []}, [], [], now, readable=False)
    put(holds.path(p), json.dumps(ownerextra_holds))
    assert holds.read(p, now) is None


def test_a_summary_written_by_the_work_user_is_refused(tmp_path, monkeypatch):
    import pwd

    p = SimpleNamespace(shared=tmp_path)
    now = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
    put(holds.path(p), json.dumps(ownerextra.holds({"readable": True, "bucket": []}, [], [], now)))
    monkeypatch.setattr(config, "work_user", lambda: None)
    assert holds.read(p, now) == {}
    monkeypatch.setattr(config, "work_user", lambda: pwd.getpwuid(os.getuid()).pw_name)
    assert holds.read(p, now) is None


# --------------------------------------------------------------------------- the answers


def test_the_owner_state_names_the_unread_and_the_left_out_fields(status):
    got = status()
    del got["import_failed"]                       # the writer left it out: its shape was refused
    got["unread"] = ["lab_runs"]
    now = dt.datetime.now().timestamp()
    code, body = owner_actions.answer("/api/owner/state", got, now)
    assert code == 200 and body["import_failed"] == [] and body["unread"] == ["import_failed", "lab_runs"]
    got["unread"] = ["intake"]
    assert owner_actions.answer("/api/owner/intake", got, now)[1]["unread"] is True


def test_the_unread_field_takes_known_names_only():
    status_shape.validate_extras({"unread": ["channels", "intake"]})
    for bad in ("channels", ["elsewhere"], ["kept", "kept"], [1], [["kept"]]):
        with pytest.raises(status_shape.StatusError):
            status_shape.validate_extras({"unread": bad})


def test_no_record_of_calls_is_no_measurement(home):
    answer = reader_api.usage_answer(home, {})[1]
    assert answer["recorded"] is False and answer["total"]["calls"] == 0


def test_the_health_says_when_the_events_cannot_be_read(home, tmp_path):
    from tests.test_console_now_health import write_state

    write_state(home, ["queue\tok\t-", "live\t1111111", "main\t1111111", "not_deployed\t0"])
    kw = dict(opt=tmp_path, proc=tmp_path, disk=tmp_path, vault_ping=lambda: {"state": "unlocked"},
              keys_ping=lambda: "unlocked")
    fine = nowhealth.health(home, **kw)
    assert fine["now_readable"] is True and fine["health"][2]["state"] == "ok"
    as_folder(events.folder(home) / events.FILE)
    got = nowhealth.health(home, **kw)
    assert got["now_readable"] is False and got["health"][2]["state"] == "unknown"


def test_a_review_queue_that_cannot_be_read_is_a_503(home):
    review = wipe_review.Review(home)
    assert review.rows()["rows"] == []
    as_folder(wipelearn.review_file(home))
    with pytest.raises(wipe_review.Refused) as err:
        review.rows()
    assert err.value.status == 503


def test_the_contract_check_reads_the_bounds_the_formats_and_the_state():
    doc = contract.build()
    number = {"type": "integer", "minimum": 1, "maximum": 5}
    assert contract.validate(doc, 3, number) == []
    assert contract.validate(doc, 0, number) and contract.validate(doc, 6, number)
    day, moment = {"type": "string", "format": "date"}, {"type": "string", "format": "date-time"}
    assert contract.validate(doc, "2026-12-23", day) == [] and contract.validate(doc, "23.12.2026", day)
    assert contract.validate(doc, "2026-12-23T09:15:00Z", moment) == []
    assert contract.validate(doc, "2026-12-23", moment) and contract.validate(doc, "2026-12-23T09:15:00", moment)
    new = copy.deepcopy(doc)
    new["paths"]["/api/new"] = {"get": contract.operation("newRoute", "reference", "New.", {
        "200": {"description": "Yes."}})}
    assert any("no x-awb-state" in x for x in contract.check(new))


# --------------------------------------------------------------------------- the owner page

ALL = HARNESS[:HARNESS.index(' for (const id of ["running","ended"])')] + r'''
 const tiles=n=>n.children.map(d=>({label:text(d.children[0]),value:text(d.children[1]),cls:d.children[1].className||""}));
 out.tiles=Object.assign({},...Object.values(nodes).map(n=>Object.fromEntries(n.children.filter(d=>d.className&&/^tile/.test(d.className)).map(d=>[d.children[0].textContent,[d.children[1].textContent,d.children[1].className||""]]))));
 out.counts=Object.fromEntries(nodes["home-tiles"].children.map(a=>[a.children[0].textContent,[text(a.children[2]),a.className]]));
 for (const id of ["asks","labruns","running","ended","sent-rules"]) out[id]=text(nodes[id]);
 console.log(JSON.stringify(out));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


def owner_page(state: dict) -> dict:
    html = PAGE.read_text()
    script = re.search(r"<script>(.*?)</script>", html, re.S)[1]
    got = subprocess.run(["node", "-"], input="const INPUT=" + json.dumps(
        {"state": state, "html": html, "script": script}) + ";\n" + ALL, capture_output=True, text=True, timeout=15)
    assert got.returncode == 0, got.stderr
    return json.loads(got.stdout)


OK_CHANNEL = {"rows": [{"channel": "mail", "state": "ok", "last": None, "why": "sent"}], "bad": 0}


def test_the_alert_channels_are_alive_only_when_one_says_so():
    assert owner_page({"channels": OK_CHANNEL})["tiles"]["Alert channels"] == ["alive", "ok"]
    unknown = {"rows": [{"channel": "mail", "state": "unknown", "last": None, "why": "no answer"}], "bad": 0}
    for channels_field in ({"rows": [], "bad": 0}, unknown):
        for names in ([], ["channels"]):
            value, cls = owner_page({"channels": channels_field, "unread": names})["tiles"]["Alert channels"]
            assert cls == "warn" and "alive" not in value


def test_an_unread_list_is_never_none_nor_green():
    names = ["lab_runs", "import_failed", "import_held", "import_redone", "wipe_learn", "running", "ended",
             "dev_asks", "winlab_rules"]
    page = owner_page({"channels": OK_CHANNEL, "unread": names})
    for tile in ("Failed imports", "Imports held", "Copies rebuilt", "Wipe learning"):
        assert page["tiles"][tile] == ["not read", "warn"], tile
    assert "failed imports" in page["tiles"]["Not read"][0] and page["tiles"]["Not read"][1] == "warn"
    assert "could be read" in page["labruns"] and "No open lab run" not in page["labruns"]
    assert "could not be read" in page["sent-rules"]
    assert page["running"] == "Not read." or "Not read" in page["running"]
    assert "Not read" in page["ended"] and "Not read" in page["asks"]
    assert "warn" in page["counts"]["Name review"][1] and "warn" in page["counts"]["Asks that block"][1]
    clean = owner_page({"channels": OK_CHANNEL, "unread": []})
    assert clean["tiles"]["Failed imports"] == ["none", "ok"] and "Not read" not in clean["tiles"]


# --------------------------------------------------------------------------- the portal


def portal(call: str, board: dict | None = None):
    """The value of CALL in the functions pultPlatform and pultSummary of the portal, cut from its own script."""
    text = PORTAL.read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if re.match(r"function pult(Platform|Summary|Build|Waiting|Age|Cap)\(", ln)]
    assert len(lines) >= 5
    script = "const pultTime=String,boardLive={data:%s};\n%s\nconsole.log(JSON.stringify(%s));" % (
        json.dumps(board), "\n".join(lines), call)
    got = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, timeout=15)
    assert got.returncode == 0, got.stderr
    return json.loads(got.stdout)


def test_the_platform_is_green_only_after_a_fresh_pull():
    fresh = {"events": [], "pulled": "2026-12-23T09:00:00Z", "result": "ok", "stale": False}
    assert portal("pultPlatform(%s)" % json.dumps(fresh))["state"] == "ok"
    for other in (dict(fresh, stale=True), dict(fresh, pulled=None, result="none", stale=True)):
        got = portal("pultPlatform(%s)" % json.dumps(other))
        assert got["state"] != "ok" and "no open incident" not in got["line"]


def test_an_unknown_count_of_a_project_is_said():
    row = {"code": CODE, "open_items": 2, "live_resources": 0, "waiting_on": {"items": [], "total": 0},
           "waiting": [], "status": {"summary": "x", "behind": 0}}
    board = {"projects": [row, dict(row, open_items=None, live_resources=None)], "parked": [], "steps": [],
             "summary": {"projects": 2, "current": 2, "lagging": 0, "without_status": 0}, "build": "",
             "platform": {"events": [], "pulled": None}}
    got = portal("pultSummary()", board)
    assert got["open"] == 2 and got["openPart"] is True and got["livePart"] is True
    text = PORTAL.read_text(encoding="utf-8")
    assert "p.status.behind===null?['idle'" in text
