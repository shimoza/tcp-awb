"""Fix 4 of the UX review of 2026-12-21: a lab run says where it stands and mails its verdict once.

The owner asked "done?" and "all stopped?" nine times in three days because a run that waits says nothing. A session
now reports `awb lab run progress STEP OF [--next MINUTES]`; the key service keeps it in the run record on the
owner's side (never in STATE.md, which a session may be editing), `awb owner status`, the console page and the
project page read it from there in German time, and the first end of a run sends one mail with its verdict.

The platform is the fake of tests/test_lr_lab_runs.py and the mail is a stand-in: no socket leaves the host."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest

from awb import config, labclient, labruns, ownerwait, status_shape
from awb.tcp import labadmin, ownerextra
from awb.tcp.web import contract, holds
from tests import fixtures as fx
from tests.test_console_grants_runs import node, owner_page
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import LAB, LAB2, OTHER, PROJECT, fake, run_op, session, svc  # noqa: F401

WEB = Path(__file__).resolve().parents[1] / "awb" / "tcp" / "web"
T0 = dt.datetime(2026, 12, 22, 13, 0, 0, tzinfo=dt.timezone.utc).timestamp()      # 14:00 MEZ


@pytest.fixture
def mails(session, monkeypatch):
    svc, uid = session
    sent = []
    monkeypatch.setattr(svc, "_notify", lambda subject, message: sent.append((subject, message)) or True)
    return svc, uid, sent


def _record(svc, run: str) -> dict:
    return next(r for r in labruns.load_runs(svc.paths_fn()) if r["id"] == run)


def _user(svc, uid, run, name="lr-progress"):
    from tests.test_lr_lab_runs import lab_call

    return lab_call(svc, uid, "POST", "iam", "/v3/users", run,
                    body={"user": {"name": name, "password": "Pw-" + "x" * 12}})


def test_the_progress_line_is_in_german_time():
    pr = labruns.new_progress(3, 7, 20, now=T0)
    assert pr == {"step": 3, "of": 7, "at": "2026-12-22T13:00:00Z", "next": "2026-12-22T13:20:00Z"}
    assert labruns.progress_text(pr, now=T0) == "step 3 of 7, next check 14:20 MEZ"
    assert labruns.progress_text(pr, now=T0 + 1800) == "step 3 of 7, check was due 14:20 MEZ"
    assert labruns.progress_text(labruns.new_progress(7, 7, now=T0), now=T0) == "step 7 of 7, reported 14:00 MEZ"
    summer = dt.datetime(2026, 7, 1, 10, 0, 0, tzinfo=dt.timezone.utc).timestamp()
    assert labruns.progress_text(labruns.new_progress(1, 2, 30, now=summer), now=summer) \
        == "step 1 of 2, next check 12:30 MESZ"
    late = labruns.new_progress(1, 2, 20 * 60, now=T0)                           # the check is on the next day
    assert labruns.progress_text(late, now=T0) == "step 1 of 2, next check 12-23 10:00 MEZ"


@pytest.mark.parametrize("step, of, nxt", [(0, 7, None), (8, 7, None), (1, 100, None), (True, 7, None),
                                             ("3", 7, None), (3, 7, 0), (3, 7, 1441), (3, 7, "20"), (3, 7, 2.5)])
def test_a_progress_is_whole_numbers_in_their_range(step, of, nxt):
    with pytest.raises(ValueError):
        labruns.new_progress(step, of, nxt, now=T0)


def test_a_record_with_a_progress_of_another_form_shows_none():
    good = {"step": 3, "of": 7, "at": "2026-12-22T13:00:00Z", "next": None}
    assert labruns.progress_of({"progress": good}) == good
    for bad in (None, "step 3", dict(good, step=9), dict(good, at="today"), dict(good, next="soon"),
                dict(good, of="7")):
        assert labruns.progress_of({"progress": bad}) is None
    assert labruns.progress_of({"progress": dict(good, text="a word of the session")}) == good


def test_the_key_service_keeps_the_progress_in_the_run_record(session):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    answer = run_op(svc, uid, "progress", step=3, of=7, next_minutes=20)
    assert answer["ok"] and answer["run"] == run and answer["progress"]["step"] == 3
    kept = _record(svc, run)["progress"]
    assert (kept["step"], kept["of"]) == (3, 7) and kept["next"] is not None
    assert labruns.progress_of({"progress": kept}) == kept
    row = run_op(svc, uid, "status")["runs"][0]
    assert row["progress"] == kept
    answer = run_op(svc, uid, "progress", step=4, of=7)                              # the next step, no wait
    assert _record(svc, run)["progress"]["step"] == 4 and _record(svc, run)["progress"]["next"] is None


def test_the_key_service_refuses_a_progress_without_its_open_run_or_of_another_form(session):
    svc, uid = session
    answer = run_op(svc, uid, "progress", step=1, of=2)
    assert not answer["ok"] and "no open lab run" in answer["error"]
    run = run_op(svc, uid, "start")["run"]
    for bad in ({"step": 0, "of": 2}, {"step": 3, "of": 2}, {"step": 1, "of": 2, "next_minutes": 99999},
                {"step": "1", "of": 2}, {"of": 2}):
        answer = run_op(svc, uid, "progress", **bad)
        assert not answer["ok"] and "refused" in answer["error"]
    answer = run_op(svc, uid, "progress", step=1, of=2, run="run-20261201-010203-zzzz")
    assert not answer["ok"] and "not the open lab run" in answer["error"]
    assert "progress" not in _record(svc, run)
    other = run_op(svc, uid, "progress", step=1, of=2, project=OTHER)               # another project has no run
    assert not other["ok"]
    assert "progress" not in _record(svc, run)


def test_the_progress_carries_no_text_of_the_session(session, tmp_path):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    answer = run_op(svc, uid, "progress", step=1, of=2, text=fx.CUSTOMER_FORMS[0] + " cluster",
                    note=fx.CUSTOMER_FORMS[0])
    assert answer["ok"]
    assert set(_record(svc, run)["progress"]) == {"step", "of", "at", "next"}
    fx.assert_no_fixture_name(json.dumps(_record(svc, run)))


def day_of(minutes: int) -> str:
    """The day the text carries when the time in so many minutes is on another German day than now, else nothing."""
    from awb import when

    then = when.now() + dt.timedelta(minutes=minutes)
    return "" if then.date() == when.now().date() else then.strftime("%m-%d ")


def test_the_command_reports_the_progress_at_any_hour_and_leaves_state_md_alone(svc, fake, tmp_path, monkeypatch, capsys):
    """Replaces test_the_command_reports_the_progress_and_leaves_state_md_alone (2026-12-24: in the last 20 minutes of
    a day the next check is tomorrow and its text carries the day; the old test failed then)."""
    folder = tmp_path / "projects" / PROJECT
    folder.mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n" % (PROJECT, PROJECT), encoding="utf-8")
    state = folder / "STATE.md"
    state.write_text("Status: a session is writing this line\n", encoding="utf-8")
    before = (state.read_bytes(), state.stat().st_mtime_ns)
    monkeypatch.chdir(folder)
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    assert labclient.run_main(["start", "--tenant", LAB, "--note", "wait for the cluster"]) == 0
    run = (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).read_text().strip()
    capsys.readouterr()
    day = day_of(20)
    assert labclient.run_main(["progress", "3", "7", "--next", "20"]) == 0
    out = capsys.readouterr().out
    assert re.search(r"run %s on \S+: step 3 of 7, next check %s\d\d:\d\d ME(S)?Z" % (run, day), out)
    assert _record(svc, run)["progress"]["step"] == 3
    line = labclient.progress(4, 7)                                               # the same from a script of the run
    assert re.fullmatch(r"step 4 of 7, reported \d\d:\d\d ME(S)?Z", line)
    assert _record(svc, run)["progress"]["step"] == 4
    log = (folder / "notes" / "lab-runs" / ("%s.log" % run)).read_text()
    assert "progress: step 3 of 7, next check" in log and "progress: step 4 of 7" in log
    assert labclient.run_main(["status"]) == 0
    assert "    step 4 of 7, reported" in capsys.readouterr().out
    assert (state.read_bytes(), state.stat().st_mtime_ns) == before
    assert labclient.run_main(["progress", "8", "7"]) == 2
    assert "STEP OF" in capsys.readouterr().err
    with pytest.raises(labclient.LabClientError):
        labclient.progress(0, 7)
    assert labclient.run_main(["end"]) == 0


def test_owner_status_says_where_each_open_run_stands(session):
    svc, uid = session
    home = svc.paths_fn()
    run = run_op(svc, uid, "start")["run"]
    assert labruns.progress_lines(home, T0) == []                                  # no progress reported: no line
    record = _record(svc, run)
    record["progress"] = labruns.new_progress(3, 7, 20, now=T0)
    labruns.save(home, record)
    want = "%s  lab run on %s: step 3 of 7, next check 14:20 MEZ" % (PROJECT, LAB)
    assert labruns.progress_lines(home, T0) == [want]
    now = dt.datetime.fromtimestamp(T0, dt.timezone.utc)
    assert want in ownerwait.notes(path=home.vault / "none", now=now, p=home, view="decisions")
    assert want in ownerwait.render([], 0, ownerwait.notes(path=home.vault / "none", now=now, p=home))
    assert run_op(svc, uid, "end")["ok"]
    assert labruns.progress_lines(home, T0) == []                                  # an ended run stands nowhere


def test_the_console_data_and_the_project_summary_carry_the_progress(session):
    svc, uid = session
    home = svc.paths_fn()
    run = run_op(svc, uid, "start")["run"]
    assert "progress" not in ownerextra.lab_runs(home, [])[0]
    run_op(svc, uid, "progress", step=3, of=7, next_minutes=20)
    row = ownerextra.lab_runs(home, [])[0]
    assert row["id"] == run and row["progress"] == _record(svc, run)["progress"]
    assert status_shape.lab_progress_ok(row["progress"])
    status_shape.validate_extras({"lab_runs": [row]})
    for bad in ({"step": 3}, dict(row["progress"], text="a word"), dict(row["progress"], step=8),
                dict(row["progress"], next="soon")):
        with pytest.raises(status_shape.StatusError):
            status_shape.validate_extras({"lab_runs": [dict(row, progress=bad)]})
    hold = ownerextra.holds({"readable": True, "bucket": []}, [], [row])["projects"][PROJECT]
    assert hold["lab_run"]["progress"] == row["progress"] and holds.hold_ok(hold)
    assert not holds.hold_ok(dict(hold, lab_run=dict(hold["lab_run"], progress={"step": 3, "of": 7,
                                                                                 "at": "now", "next": None})))
    assert not holds.hold_ok(dict(hold, lab_run=dict(hold["lab_run"],
                                                     progress=dict(row["progress"], text="a word"))))


def test_the_api_contract_names_the_progress():
    doc = contract.build()
    schemas = doc["components"]["schemas"]
    assert set(schemas["LabRunProgress"]["properties"]) == {"step", "of", "at", "next"}
    for name in ("OwnerLabRun", "ProjectLabRun"):
        assert schemas[name]["properties"]["progress"] == {"$ref": "#/components/schemas/LabRunProgress"}
        assert "progress" not in schemas[name]["required"]
    good = {"step": 3, "of": 7, "at": "2026-12-22T13:00:00Z", "next": None}
    assert contract.validate(doc, good, contract.ref("LabRunProgress")) == []
    assert contract.validate(doc, {"step": 3}, contract.ref("LabRunProgress")) != []
    assert contract.check(doc) == []


def test_the_owner_page_shows_the_progress_under_its_run_at_any_hour():
    """Replaces test_the_owner_page_shows_the_progress_under_its_run (2026-12-24: in the last 20 minutes of a day the
    next check is tomorrow and the page writes its date; the old test failed then)."""
    from tests.test_console_grants_runs import CODE, GOOD, RUN

    state = json.loads(json.dumps(GOOD))
    plain = owner_page(state)["runs"]
    assert len(plain) == 1                                                        # no progress: the row alone
    soon = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    state["lab_runs"][0]["progress"] = {"step": 3, "of": 7, "at": "2026-11-28T09:00:00Z", "next": soon}
    day = r"\d{4}-\d\d-\d\d " if day_of(20) else ""
    rows = owner_page(state)["runs"]
    assert len(rows) == 2 and rows[0][:2] == [CODE, RUN]
    assert re.fullmatch(r"step 3 of 7, next check %s\d\d:\d\d ME(S)?Z" % day, rows[1][0])
    state["lab_runs"][0]["progress"]["next"] = "2026-11-28T09:20:00Z"
    assert owner_page(state)["runs"][1][0] == "step 3 of 7, check was due 2026-11-28 10:20 MEZ"
    state["lab_runs"][0]["progress"]["next"] = None
    assert owner_page(state)["runs"][1][0] == "step 3 of 7, reported 2026-11-28 10:00 MEZ"


def test_the_project_page_shows_the_progress_of_the_open_run():
    portal = (WEB / "portal.html").read_text(encoding="utf-8")
    fn = re.search(r"function holdsBlock\(p\)\{.*\}\n", portal)[0]
    helpers = "const esc=s=>String(s);const pultTime=t=>'T('+t+')';"
    run = {"id": "run-20261128-071500-ab2c", "tenant": LAB, "started": "2026-11-28T07:15:00Z",
           "last_call": "2026-11-28T09:00:00Z", "calls": 12, "live_creates": 2, "kept": 0}
    late = dict(run, progress={"step": 3, "of": 7, "at": "2026-11-28T09:00:00Z", "next": "2026-11-28T09:20:00Z"})
    soon = dict(run, progress={"step": 3, "of": 7, "at": "2026-11-28T09:00:00Z", "next": "2999-01-01T00:00:00Z"})
    done = dict(run, progress={"step": 7, "of": 7, "at": "2026-11-28T09:00:00Z", "next": None})
    hold = lambda r: json.dumps({"code": PROJECT, "holds": {"bucket_grants": [], "kept_buckets": [],  # noqa: E731
                                                            "lab_run": r}})
    out = node(helpers + fn + "console.log(JSON.stringify([%s].map(holdsBlock)));"
               % ",".join(hold(r) for r in (run, late, soon, done)))
    assert "Progress" not in out[0]
    assert "Progress: step 3 of 7, check was due T(2026-11-28T09:20:00Z)." in out[1]
    assert "Progress: step 3 of 7, next check T(2999-01-01T00:00:00Z)." in out[2]
    assert "Progress: step 7 of 7, reported T(2026-11-28T09:00:00Z)." in out[3]


# --------------------------------------------------------------------------- one mail with the verdict

def test_a_run_that_reported_progress_mails_its_verdict_once(mails):
    svc, uid, sent = mails
    run = run_op(svc, uid, "start")["run"]
    assert _user(svc, uid, run)["ok"]
    run_op(svc, uid, "progress", step=2, of=2)
    assert sent == []                                                             # a progress is no mail
    assert run_op(svc, uid, "end")["ok"]
    assert len(sent) == 1
    subject, message = sent[0]
    assert subject == "Workbench: lab run of %s on %s ended clean" % (PROJECT, LAB)
    assert "Lab run %s of %s on %s ended clean." % (run, PROJECT, LAB) in message
    assert "Created 1, removed 1, failed 0, kept 0" in message and "Last progress: step 2 of 2." in message
    assert re.search(r"until \d{4}-\d\d-\d\d \d\d:\d\d ME(S)?Z", message)
    assert "lr-progress" not in message                                           # kinds and counts, no name
    assert _record(svc, run)["verdict_mailed"] not in (None, "not sent")


def test_a_short_clean_run_without_progress_mails_nothing(mails):
    svc, uid, sent = mails
    run = run_op(svc, uid, "start")["run"]
    assert _user(svc, uid, run)["ok"]
    assert not labruns.mail_wanted(_record(svc, run))
    assert run_op(svc, uid, "end")["ok"]
    assert sent == [] and "verdict_mailed" not in _record(svc, run)


def test_a_long_run_mails_its_verdict_without_a_progress(mails):
    svc, uid, sent = mails
    run = run_op(svc, uid, "start")["run"]
    record = _record(svc, run)
    record["started_ts"] -= labruns.MAIL_MIN_SECONDS + 60
    labruns.save(svc.paths_fn(), record)
    with svc.lab.lock:
        svc.lab.forget(run)
    assert run_op(svc, uid, "end")["ok"]
    assert len(sent) == 1 and "ended clean" in sent[0][0] and "Open 0 h 16 min" in sent[0][1]


def test_a_red_end_mails_what_is_left_and_the_second_end_stays_silent(mails, fake):
    svc, uid, sent = mails
    run = run_op(svc, uid, "start")["run"]
    made = _user(svc, uid, run, "lr-stuck")
    fake.fail.add("/v3/users/" + made["data"]["user"]["id"])
    first = run_op(svc, uid, "end")
    assert first["failed"]
    assert len(sent) == 1
    subject, message = sent[0]
    assert subject == "Workbench: lab run of %s on %s ended red, 1 left" % (PROJECT, LAB)
    assert "failed 1" in message and "Left: " in message
    assert "awb lab run end --tenant %s" % LAB in message and "lr-stuck" not in message
    fake.fail.clear()
    second = run_op(svc, uid, "end")
    assert second["ok"] and not second["failed"]
    assert len(sent) == 1                                                         # one mail per run


def test_a_mail_that_cannot_be_sent_never_fails_the_end(session, monkeypatch):
    svc, uid = session

    def broken(subject, message):
        raise OSError("the topic is away")

    monkeypatch.setattr(svc, "_notify", broken)
    run = run_op(svc, uid, "start")["run"]
    assert run_op(svc, uid, "progress", step=1, of=1)["ok"]
    answer = run_op(svc, uid, "end")
    assert answer["ok"] and answer["run"] == run and _record(svc, run)["state"] == "ended"


def test_the_verdict_counts_by_state_and_names_kinds_only():
    run = {"id": "run-20261222-130000-ab2c", "project": PROJECT, "tenant": LAB2, "started_ts": T0 - 3 * 3600 - 300,
           "calls": 41, "changed": [{}],
           "created": [{"label": "ecs servers", "name": "lr-secret-name", "state": "removed"},
                       {"label": "eip", "name": "lr-eip", "state": "recycled"},
                       {"label": "obs bucket", "name": "lr-bucket", "state": "kept"},
                       {"label": "evs volumes", "name": "lr-vol", "state": "failed"},
                       {"label": "cce clusters", "name": "lr-cce", "state": "unrecorded"}],
           "progress": labruns.new_progress(6, 7, now=T0)}
    subject, message = labruns.verdict(run, now=T0)
    assert subject == "Workbench: lab run of %s on %s ended red, 2 left" % (PROJECT, LAB2)
    assert "Open 3 h 05 min, until 2026-12-22 14:00 MEZ." in message
    assert "Created 5, removed 2, failed 2, kept 1, changed 1, calls 41." in message
    assert "Left: cce clusters, evs volumes." in message and "Last progress: step 6 of 7." in message
    assert "lr-" not in message and len(subject) <= 100
    assert labruns.mail_wanted(run, now=T0) and not labruns.mail_wanted(dict(run, verdict_mailed="x"), now=T0)


def test_every_action_of_awb_lab_run_reaches_the_client(monkeypatch):
    """`awb lab run ACTION` as it is typed: an action the dispatcher does not know falls to the recipe parser."""
    from awb import labclient
    from awb.tcp import lab

    seen = []
    monkeypatch.setattr(labclient, "run_main", lambda argv: seen.append(argv[0]) or 0)
    for action in (*labclient.RUN_ACTIONS, "terraform"):
        assert lab.main(["run", action, "3", "7"]) == 0
    assert seen == [*labclient.RUN_ACTIONS, "terraform"] and "progress" in seen
