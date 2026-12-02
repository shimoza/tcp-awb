"""The regular check of the host (awb/hostwatch.py, `awb host watch`, awb-host-watch.timer) and the two faults behind
it (2026-12-02): a file only the full seal writes kept its old form for six weeks (the sudoers line of the pdf
extraction), and the owner status failed on every run for three days because one optional field had a new key, which
froze the owner console. Nobody was told of either.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import time
from pathlib import Path

import pytest

from awb import hostwatch, ownerwait, statusstep
from awb.status_shape import StatusError
from awb.tcp import board, owner
from awb.tcp.web import contract, owner_actions
from tests import fixtures as fx
from tests.test_billed import env, owner_args, row  # noqa: F401
from tests.test_seal import SETUP, fakebin, run_script  # noqa: F401
from tests.test_web_owner_api import status_doc

REPO = Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 12, 2, 14, 0, tzinfo=dt.timezone.utc)


def plan(target: Path, content: str = "one\ntwo\n", mode: str = "644", extra: str = "") -> str:
    me = "%d:%d" % (os.getuid(), os.getgid())
    body = "".join("    | %s\n" % line for line in content.splitlines())
    return "# a step\n+ write %s (mode %s, %s)\n%s+ systemctl daemon-reload\n%s" % (target, mode, me, body, extra)


def state(**over) -> dict:
    base = {"version": 1, "written": "2026-12-02T13:45:00Z", "drift_checked": True, "units_checked": True,
            "access_checked": True, "drift": [], "units": [], "access": []}
    return dict(base, **over)


UNIT = {"unit": "awb-owner-status.service", "result": "exit-code", "since": "2026-11-29T17:30:00Z"}
AREA = {"area": "refresh/2026-11-28", "count": 3}
DRIFT = {"path": "/etc/sudoers.d/awb-extract", "what": "content", "repair": "seal",
         "since": "2026-12-02T13:15:00Z", "seen": 2}


# --------------------------------------------------------------------------- drift

def test_a_file_of_the_seal_that_differs_is_found_with_who_repairs_it(tmp_path):
    """The plan of the full seal names a file with its content, mode and owner. A file with other content, another
    mode or no file at all is a finding; the same file is none. repair is deploy when the plan of the update writes
    the target too, seal when only the full seal does."""
    a, b, c, d = (tmp_path / n for n in "abcd")
    a.write_text("one\ntwo\n")
    os.chmod(a, 0o644)
    b.write_text("one\nold\n")
    c.write_text("one\ntwo\n")
    os.chmod(c, 0o600)
    full = plan(a) + plan(b) + plan(c) + plan(d)
    rows = hostwatch.drift(full, plan(b))
    assert rows == [{"path": str(b), "what": "content", "repair": "deploy"},
                    {"path": str(c), "what": "mode", "repair": "seal"},
                    {"path": str(d), "what": "missing", "repair": "seal"}]


def test_a_copied_file_an_appended_line_and_an_account_of_the_plan_are_compared(tmp_path):
    """`+ install SRC DST` compares the two files (the keys of the work user, the client files), `+ append to FILE:
    LINE` looks for the line, and a `+ useradd` the plan still carries on a sealed host is an account to make. A
    copy with a condition of its own, a swap folder, a folder and /dev/null as a source that is not a file are left
    out; a source that is missing copies nothing."""
    src, dst, deny = tmp_path / "keys", tmp_path / "work-keys", tmp_path / "cron.deny"
    src.write_text("key one\nkey two\n")
    dst.write_text("key one\n")
    deny.write_text("guest\n")
    text = ("+ install -o %d -g %d -m 644 %s %s  # if present\n" % (os.getuid(), os.getgid(), src, dst)
            + "+ install -o root -g root -m 644 %s/none %s/other  # if present\n" % (tmp_path, tmp_path)
            + "+ install -o root -g root -m 755 %s %s/x.partial  # if missing; kept only with sha256 0\n" % (src, tmp_path)
            + "+ install -d -o root -g root -m 755 %s/folder\n" % tmp_path
            + "+ install -o root -g root -m 644 %s /srv/awb-build/.home-template.swap/.gitconfig\n" % src
            + "+ append to %s: awb\n" % deny
            + "+ useradd --system --user-group --no-create-home -d /nonexistent --shell /usr/sbin/nologin awb-extract\n"
            + "= useradd --system awb-ask  # the user exists\n")
    rows = hostwatch.drift(text, "")
    assert rows == [{"path": str(dst), "what": "content", "repair": "seal"},
                    {"path": str(deny), "what": "content", "repair": "seal"},
                    {"path": "useradd awb-extract", "what": "account", "repair": "seal"}]
    dst.write_text("key one\nkey two\n")
    os.chmod(dst, 0o644)
    deny.write_text("guest\nawb\n")
    assert [r["path"] for r in hostwatch.drift(text, "")] == ["useradd awb-extract"]


def test_the_real_plan_of_the_seal_is_read_file_by_file(fakebin):
    """The dry run of the repository's own setup.sh: the parser finds the units, the host file, the keys of the work
    user and cron.deny, and the watch's own timer is installed by the seal and by a deploy."""
    out = {}
    for name, extra in (("full", []), ("update", ["--update"])):
        res = run_script(SETUP, ["--dry-run", *extra], fakebin)
        assert res.returncode == 0, res.stderr
        out[name] = hostwatch.parse_plan(res.stdout)
    full = {t["path"]: t for t in out["full"]}
    update = {t["path"] for t in out["update"]}
    assert full["/etc/systemd/system/awb-host-watch.timer"]["content"].count("OnUnitActiveSec=15min") == 1
    assert "/usr/local/bin/awb host watch --write" in full["/etc/systemd/system/awb-host-watch.service"]["content"]
    assert {"/etc/awb/paths.conf", "/etc/ssh/authorized_keys/awb", "/etc/cron.deny",
            "/etc/systemd/system/awb-vaultd.service"} <= set(full)
    assert {"/etc/systemd/system/awb-host-watch.timer", "/etc/systemd/system/awb-host-watch.service"} <= update
    # the keys of the work user and cron.deny are the seal's alone: the check says so
    assert not {"/etc/ssh/authorized_keys/awb", "/etc/cron.deny"} & update
    assert all(hostwatch.PATH_RE.match(p) or hostwatch.ACCOUNT_RE.match(p) for p in full), sorted(full)


def test_every_step_of_the_seal_is_in_the_update_or_named_as_seal_only():
    """The class of the fault: a step added to steps() and forgotten in update_steps reaches no sealed host. Every
    step of the full seal is a step of the update or one of SEAL_ONLY_STEPS, which names its reason. step_extract_user
    is accepted in either place: the commit that moves it into update_steps is the steering session's (2026-12-02)."""
    text = SETUP.read_text(encoding="utf-8")
    seal = re.search(r"^steps\(\) \{\n(.*?)^\}", text, re.M | re.S).group(1)
    seal = seal[seal.index("update_steps\n        return 0\n    fi\n"):]
    update = re.search(r"^update_steps\(\) \{\n(.*?)^\}", text, re.M | re.S).group(1)
    declared = re.search(r'^SEAL_ONLY_STEPS="([a-z_ ]+)"$', text, re.M).group(1).split()
    full = re.findall(r"^    (step_[a-z_]+)$", seal, re.M)
    updated = set(re.findall(r"^    (step_[a-z_]+)$", update, re.M))
    assert len(full) >= 18 and updated
    assert set(full) - updated - {"step_extract_user"} == set(declared)
    assert not set(declared) & updated
    for step in declared:
        assert re.search(r"^#   %s +\S" % step, text, re.M), "%s has no reason" % step


# --------------------------------------------------------------------------- units

def fake_systemctl(files: str, shown: str):
    def run(argv, **kw):
        out = files if "list-unit-files" in argv else shown
        return subprocess.CompletedProcess(argv, 0, out, "")
    return run


FILES = ("awb-owner-status.service static -\nawb-import-auto.service static -\nawb-web.service enabled enabled\n"
         "awb-task-failed@.service static -\nawb-task-B-079.service transient -\n"
         "awb-owner-status.timer enabled enabled\nawb-dataset-weekly.timer disabled enabled\n"
         "awb-egress.timer enabled enabled\n")


def show(**states) -> str:
    return "\n".join("Id=%s\nActiveState=%s\nResult=%s\n" % (name.replace("_", "-").replace("-service", ".service")
                                                             .replace("-timer", ".timer"), *value)
                     for name, value in states.items())


def test_a_unit_whose_last_run_failed_and_a_timer_that_would_not_fire_are_rows():
    """A oneshot whose last run failed is `failed` until its next start; a timer that is disabled or not active
    never starts its job. A healthy daemon, a oneshot between two good runs, the template of the task units and
    the task units themselves (the build line has those) are no rows."""
    shown = show(awb_owner_status_service=("failed", "exit-code"), awb_import_auto_service=("inactive", "success"),
                 awb_web_service=("active", "success"), awb_owner_status_timer=("active", "success"),
                 awb_dataset_weekly_timer=("inactive", "success"), awb_egress_timer=("inactive", "success"),
                 awb_task_B_079_service=("failed", "exit-code"))
    rows = hostwatch.units(fake_systemctl(FILES, shown))
    assert rows == [{"unit": "awb-owner-status.service", "result": "exit-code"},
                    {"unit": "awb-dataset-weekly.timer", "result": "disabled"},
                    {"unit": "awb-egress.timer", "result": "inactive"}]


def test_a_failed_unit_that_is_starting_again_stays_until_a_run_succeeds():
    """The job of a minute timer is `activating` a quarter of the time: it stays on the list with its first time
    and leaves only after a run that succeeded. systemd without an answer is "not checked", never "no failure"."""
    earlier = state(units=[UNIT])
    starting = show(awb_owner_status_service=("activating", "success"), awb_import_auto_service=("activating", "success"))
    st = hostwatch.collect(earlier, NOW, fake_systemctl(FILES, starting), plans=lambda: ("", ""), access=list)
    assert st["units"] == [UNIT] and st["units_checked"] and st["drift_checked"]
    good = show(awb_owner_status_service=("inactive", "success"))
    assert hostwatch.collect(st, NOW, fake_systemctl(FILES, good), plans=lambda: ("", ""), access=list)["units"] == []

    def gone(argv, **kw):
        raise OSError("no systemctl")
    st = hostwatch.collect(earlier, NOW, gone, plans=lambda: None, access=lambda: None)
    assert st["units"] == [] and not st["units_checked"] and not st["drift_checked"] and not st["access_checked"]


# --------------------------------------------------------------------------- the state and its readers

def write_state(tmp_path, st) -> Path:
    path = tmp_path / "state.json"
    hostwatch.write(st, path)
    return path


def test_the_state_carries_names_paths_words_and_times_only(tmp_path):
    """The file is world readable (644): a unit name, a host path, a fixed word and a time pass, anything else is
    refused by the writer and read as no state by the readers."""
    path = write_state(tmp_path, state(units=[UNIT], drift=[DRIFT]))
    assert oct(path.stat().st_mode & 0o777) == "0o644" and hostwatch.load(path) == state(units=[UNIT], drift=[DRIFT])
    for bad in (state(units=[dict(UNIT, unit="awb-x.service; rm")]), state(units=[dict(UNIT, result="a sentence")]),
                state(drift=[dict(DRIFT, path="/etc/a file")]), state(drift=[dict(DRIFT, what="text of the file")]),
                state(drift=[dict(DRIFT, line="secret")]), state(note="free text"), state(written="yesterday")):
        with pytest.raises(ValueError):
            hostwatch.write(bad, tmp_path / "bad.json")
        (tmp_path / "bad.json").write_text(json.dumps(bad))
        assert hostwatch.load(tmp_path / "bad.json") is None


def test_a_drift_row_counts_from_its_second_check_and_keeps_its_first_time(tmp_path):
    """The check a deploy starts runs before the deploy's later steps: a file that differs in one check alone is not
    shown. From the second check on it is, with the time of the first."""
    target = tmp_path / "sudoers"
    target.write_text("old\n")
    made = lambda: (plan(target), "")                                                     # noqa: E731
    silent = fake_systemctl("", "")
    first = hostwatch.collect(None, NOW, silent, plans=made, access=list)
    assert first["drift"] == [{"path": str(target), "what": "content", "repair": "seal",
                               "since": "2026-12-02T14:00:00Z", "seen": 1}]
    path = write_state(tmp_path, first)
    assert hostwatch.read(path, NOW)["state"] == "ok" and hostwatch.read(path, NOW)["drift"] == []
    second = hostwatch.collect(first, NOW + dt.timedelta(minutes=15), silent, plans=made, access=list)
    assert second["drift"][0]["seen"] == 2 and second["drift"][0]["since"] == "2026-12-02T14:00:00Z"
    view = hostwatch.read(write_state(tmp_path, second), NOW + dt.timedelta(minutes=16))
    assert view["state"] == "bad" and view["drift"] == [{"path": str(target), "what": "content", "repair": "seal",
                                                         "since": "2026-12-02T14:00:00Z"}]
    assert view["access"] == []


def test_a_check_that_stopped_running_is_a_finding_of_its_own(tmp_path):
    """No state on a host with the timer is `missing`, a state older than 45 minutes is `stale`; a host without
    the timer (not sealed, a laptop) says nothing."""
    none = tmp_path / "none.json"
    assert hostwatch.read(none, NOW, installed=False)["state"] == "off"
    assert hostwatch.line(hostwatch.read(none, NOW, installed=False)) == ""
    assert hostwatch.line(hostwatch.read(none, NOW, installed=True)).startswith("host: not checked yet")
    path = write_state(tmp_path, state())
    assert hostwatch.read(path, NOW)["state"] == "ok" and hostwatch.line(hostwatch.read(path, NOW)) == ""
    late = hostwatch.read(path, NOW + dt.timedelta(hours=2))
    assert late["state"] == "stale"
    assert hostwatch.line(late) == "host: the check has not run since 2026-12-02T13:45:00Z"
    unchecked = hostwatch.read(write_state(tmp_path, state(drift_checked=False)), NOW)
    assert unchecked["state"] == "bad" and hostwatch.line(unchecked) == "host: not checked: drift"


def test_the_board_names_the_units_and_files_with_whose_step_it_is_in_mez(tmp_path, monkeypatch):
    """`awb board show` prints the host line first, with the times as the readers in Germany read them, and under it
    the step: the journal of each failed unit and the deploy for development, the full seal for the owner."""
    deploy = dict(DRIFT, path="/etc/needrestart/conf.d/awb.conf", repair="deploy")
    monkeypatch.setenv(hostwatch.STATE_ENV, str(write_state(tmp_path, state(units=[UNIT], drift=[DRIFT, deploy]))))
    line = board.host_line(NOW)
    assert line == ("host: 1 unit(s) failed: awb-owner-status (exit-code since 29.11.2026 18:30 MEZ); "
                    "1 file(s) differ from the release, the next deploy repairs: /etc/needrestart/conf.d/awb.conf "
                    "(content); 1 file(s) differ from the release, only the full seal repairs: "
                    "/etc/sudoers.d/awb-extract (content)")
    steps = statusstep.of(line)
    assert steps == [(statusstep.DEVELOPMENT, "journalctl -u awb-owner-status -n 50"),
                     (statusstep.DEVELOPMENT, "sudo awb deploy"),
                     (statusstep.OWNER, "sudo seal/setup.sh in the repository, then sudo seal/verify.sh")]
    assert statusstep.his(steps)
    text = board.markdown({"summary": {"projects": 0, "current": 0, "lagging": 0, "without_status": 0},
                           "generated_at": "2026-12-02T14:00:00+00:00", "projects": [], "host": line}, steps=True)
    assert text.index(line) < text.index("  step (development): journalctl -u awb-owner-status -n 50")
    # a clean host and a host without the check print no line
    monkeypatch.setenv(hostwatch.STATE_ENV, str(write_state(tmp_path, state())))
    assert board.host_line(NOW) == ""
    monkeypatch.setenv(hostwatch.STATE_ENV, str(tmp_path / "none.json"))
    assert board.host_line(NOW) == ""


def test_the_owner_list_carries_the_host_item(tmp_path, monkeypatch):
    """`awb owner status`, the mail and the items of the console: one item `host`, keyed by the units and files and
    not by the times; none on a clean host."""
    path = write_state(tmp_path, state(units=[UNIT], drift=[DRIFT]))
    (item,) = ownerwait.host_items(path, NOW)
    assert item.label == "host" and item.text.startswith("1 unit(s) failed: awb-owner-status (exit-code since ")
    assert item.source == "host bad awb-owner-status.service /etc/sudoers.d/awb-extract "
    assert ownerwait.host_items(write_state(tmp_path, state()), NOW) == []


def test_the_owner_console_shows_the_host_check_and_a_status_that_stopped(tmp_path, monkeypatch):
    """The owner's timer reads the view of the check into the status (`host`, checked field by field) and GET
    /api/owner/state hands it on; a status file without it answers off. owner-actions still opens its status file
    alone. When the owner's timer itself stops, the page turns the stale status into a red tile."""
    fresh = hostwatch._z(dt.datetime.now(dt.timezone.utc))
    monkeypatch.setenv(hostwatch.STATE_ENV, str(write_state(tmp_path, state(units=[UNIT], drift=[DRIFT],
                                                                            access=[AREA], written=fresh))))
    old = status_doc()
    assert owner_actions.answer("/api/owner/state", old, time.time())[1]["host"]["state"] == "off"
    view = owner.host()
    assert view == {"state": "bad", "written": fresh, "units": [UNIT], "unchecked": [],
                    "access": [AREA], "drift": [{k: DRIFT[k] for k in ("path", "what", "repair", "since")}]}
    new = status_doc(host=view)
    ownerwait.validate_status(new)
    assert owner_actions.answer("/api/owner/state", new, time.time())[1]["host"] == view
    for bad in (dict(view, state="fine"), dict(view, units=[dict(UNIT, unit="a unit")]),
                dict(view, access=[{"area": "a b", "count": 1}]), dict(view, note="text"),
                dict(view, drift=[dict(view["drift"][0], path="relative")])):
        with pytest.raises(StatusError):
            ownerwait.validate_status(status_doc(host=bad))
    doc = contract.build()
    assert contract.check(doc) == []
    assert "host" in doc["components"]["schemas"]["OwnerState"]["properties"]
    assert (REPO / "docs" / "api" / "openapi.yaml").read_text(encoding="utf-8") == contract.to_yaml(doc)
    page = (REPO / "awb" / "tcp" / "web" / "owner.html").read_text(encoding="utf-8")
    for piece in ('tile(box,"Host check"', 'tile(box,"Owner status","not written since "+when(s.written),"bad")',
                  '" failed ("+u.result+") since "', "only the full seal repairs it."):
        assert piece in page


# --------------------------------------------------------------------------- the owner status that froze

def test_the_import_of_the_last_redo_carries_its_token_totals_in_a_valid_status():
    """9787e4e (2026-11-29) put redo_tokens on the import of the last redo and the shape check refused the key: every
    write of the owner status failed from the first redo on. The key is part of the shape now, in its form alone."""
    row = {"n": 1, "stamp": "2026-11-27-101500", "files": 3, "folder": True}
    good = {fx.CUSTOMER_CODE: [dict(row, redo_tokens={"before": 41250, "after": 39800}), dict(row, n=2)]}
    ownerwait.validate_status(status_doc(imports=good))
    for tokens in ({"before": 1}, {"before": 1, "after": "2"}, {"before": -1, "after": 2}, {"before": 1, "after": 2,
                   "name": "x"}, [1, 2], None):
        with pytest.raises(StatusError):
            ownerwait.validate_status(status_doc(imports={fx.CUSTOMER_CODE: [dict(row, redo_tokens=tokens)]}))


def test_an_optional_field_of_a_refused_shape_is_left_out_and_the_rest_is_written(tmp_path, capsys, monkeypatch):
    """One optional field of a wrong shape no longer stops the write: the status goes out without it, the file
    is fresh and valid for owner-actions, and `awb owner status --write` exits 1 with the field's name so that the
    unit fails and the host check names it. A field that is not optional still stops the write."""
    bad = status_doc(imports={fx.CUSTOMER_CODE: [{"n": 1, "stamp": "2026-11-27-101500", "files": 3, "folder": True,
                                                   "tokens": 5}]}, browser={"set": "yes"})
    path = tmp_path / "status.json"
    assert owner.write(bad, path) == "passed"
    assert sorted(owner.DROPPED) == ["browser", "imports"]
    written = owner_actions.read_status(path)
    assert written is not None and "imports" not in written and "browser" not in written
    assert written["vault"] == bad["vault"]
    owner.write(status_doc(), path)
    assert owner.DROPPED == []
    with pytest.raises(StatusError):
        owner.write(status_doc(vault={"state": "open"}), path)
    monkeypatch.setattr(owner, "collect", lambda p=None: bad)
    assert owner.main(["status", "--write", "--out", str(path)]) == 1
    out = capsys.readouterr()
    assert "written: " in out.out
    assert "awb owner: written without browser, imports (the status field has an unexpected shape)" in out.err \
        or "awb owner: written without imports, browser (the status field has an unexpected shape)" in out.err
    monkeypatch.setattr(owner, "collect", lambda p=None: status_doc())
    assert owner.main(["status", "--write", "--out", str(path)]) == 0


# --------------------------------------------------------------------------- the billed pull of the owner's cron

def test_a_billed_pull_that_fails_reaches_the_owner_list(env, capsys):  # noqa: F811
    """The hourly `awb tenant billed` of the owner's crontab spoke to its log alone: the token of one tenant was
    refused 302 times in twelve days. Each pull leaves its outcome beside the cache; a refused token is an item of
    his at once, with the day of the first refusal, and goes with the next pull that works."""
    import urllib.error

    from awb.tcp import billed, tenants

    tenants.folder(env.p, "test-1").mkdir(parents=True)
    state = tenants.folder(env.p, "test-1") / billed.PULL_STATE
    env.error = urllib.error.HTTPError("https://invalid/", 401, "no", {}, None)
    assert billed.owner_command(env.p, owner_args()) == 2
    first = json.loads(state.read_text())
    assert first == {"state": "failed", "word": "token", "since": "2026-11-18T10:00:00Z",
                     "written": "2026-11-18T10:00:00Z"}
    (item,) = ownerwait.billed_items(env.p, NOW)
    assert (item.label, item.where, item.source) == ("billed", ownerwait.WHERE_TERMINAL, "billed token test-1")
    assert item.text == ("the dashboard token of test-1 is refused since 2026-11-18, no billed cost is pulled: "
                         "make a new token")
    assert env.secret not in state.read_text() + item.text
    env.error = None
    env.rows = [row()]
    assert billed.owner_command(env.p, owner_args()) == 0
    assert json.loads(state.read_text())["state"] == "ok" and ownerwait.billed_items(env.p, NOW) == []
    capsys.readouterr()


def test_a_pull_that_fails_once_is_no_item_and_one_that_keeps_failing_is(env, capsys, monkeypatch):  # noqa: F811
    """One timeout of the dashboard is no item; the same failure three hours on is one for development, with the
    first time kept across the runs."""
    from awb.tcp import billed, tenants

    tenants.folder(env.p, "test-1").mkdir(parents=True)
    env.error = TimeoutError()
    start = dt.datetime(2026, 11, 18, 10, tzinfo=dt.timezone.utc)
    assert billed.owner_command(env.p, owner_args()) == 2
    assert ownerwait.billed_items(env.p, start + dt.timedelta(hours=1)) == []
    monkeypatch.setattr(billed, "now", lambda: start + dt.timedelta(hours=4))
    assert billed.owner_command(env.p, owner_args()) == 2
    state = json.loads((tenants.folder(env.p, "test-1") / billed.PULL_STATE).read_text())
    assert state["since"] == "2026-11-18T10:00:00Z" and state["written"] == "2026-11-18T14:00:00Z"
    (item,) = ownerwait.billed_items(env.p, start + dt.timedelta(hours=4))
    assert item.kind == "dev" and item.text == "the dashboard pull of test-1 fails since 2026-11-18"
    capsys.readouterr()


# --------------------------------------------------------------------------- one side writes, the other reads

def test_what_the_owner_wrote_and_the_work_user_cannot_read_is_counted_per_area(tmp_path, monkeypatch):
    """The sweep of 2026-12-02: the weekly refresh left wipe.tsv, its day folders and the price snapshots mode 600,
    a release of pictures made a folder of the owner's own group, and three deliverables of the work user were closed
    to the owner's put. Seen from a work user with another uid and gid: an entry of another user without the group
    read bit (or of another group and closed to others) is counted under its area, a closed folder once; hidden
    entries and handles.json are private on purpose; a readable file is no row."""
    import pwd as pwd_module
    from types import SimpleNamespace

    me = os.getuid()
    monkeypatch.setattr(hostwatch.pwd, "getpwnam", lambda name: SimpleNamespace(pw_uid=me + 1, pw_gid=os.getgid()))
    shared, projects = tmp_path / "shared", tmp_path / "home"
    for folder in (shared / "refresh" / "2026-11-28", shared / "refresh" / "2026-11-14", shared / "prices" / "tcp" / "eu-de",
                   shared / "tenants" / "test-1", shared / "notices" / "dev" / ".seen-0a", projects / "tcp-q7m4" / "input",
                   projects / "tcp-q7m4" / "notes", projects / "other" / "input"):
        folder.mkdir(parents=True)

    def put(path, mode):
        path.write_text("x")
        os.chmod(path, mode)

    put(shared / "refresh" / "wipe.tsv", 0o600)
    put(shared / "refresh" / "2026-11-14" / "report.md", 0o644)
    put(shared / "refresh" / "2026-11-28" / "report.md", 0o600)
    os.chmod(shared / "refresh" / "2026-11-28", 0o700)
    put(shared / "prices" / "tcp" / "eu-de" / "2026-11-21.json", 0o600)
    put(shared / "prices" / "tcp" / "eu-de" / "2026-11-28.json", 0o600)
    put(shared / "prices" / "tcp" / "eu-de" / "2026-11-16.json", 0o640)
    put(shared / "tenants" / "test-1" / "handles.json", 0o600)
    put(shared / "refresh" / ".run.lock", 0o600)
    put(shared / "notices" / "dev" / ".seen-0a" / "mark", 0o600)
    put(projects / "tcp-q7m4" / "input" / "copy.md", 0o600)
    put(projects / "tcp-q7m4" / "notes" / "private.md", 0o600)
    put(projects / "other" / "input" / "copy.md", 0o600)
    conf = {"work_user": "awb", "shared": str(shared), "projects": str(projects)}
    assert hostwatch.access(conf) == [{"area": "prices/tcp", "count": 2}, {"area": "refresh/2026-11-28", "count": 1},
                                      {"area": "refresh/wipe.tsv", "count": 1}, {"area": "tcp-q7m4/input", "count": 1}]
    assert hostwatch.access({"shared": str(shared)}) is None
    # the other way round: a deliverable of the work user itself that its group cannot read
    monkeypatch.setattr(hostwatch.pwd, "getpwnam", lambda name: SimpleNamespace(pw_uid=me, pw_gid=os.getgid()))
    (projects / "tcp-q7m4" / "deliverables").mkdir()
    put(projects / "tcp-q7m4" / "deliverables" / "tcp-q7m4-answer-en.pdf", 0o600)
    put(projects / "tcp-q7m4" / "deliverables" / "tcp-q7m4-answer-de.pdf", 0o640)
    assert hostwatch.access(conf) == [{"area": "tcp-q7m4/deliverables", "count": 1}]
    view = hostwatch.read(write_state(tmp_path, state(access=hostwatch.access(conf))), NOW)
    line = hostwatch.line(view)
    assert view["state"] == "bad"
    assert line == "host: 1 file(s) one side wrote and the other cannot read: tcp-q7m4/deliverables (1)"
    assert statusstep.of(line)[0][0] == statusstep.DEVELOPMENT and not statusstep.his(statusstep.of(line))
    assert pwd_module.getpwnam is hostwatch.pwd.getpwnam


def test_the_refresh_writes_what_the_group_of_the_shared_side_can_read(tmp_path):
    """d2c345e (2026-11-19) made every write of the refresh private: 600 files in 700 folders under <shared>/refresh
    and <shared>/prices, which the work user reads (the wipe line of the board said "not measured yet" from
    2026-11-21 on). A new file under a folder its group may enter is 640 with that folder's group, a new folder 750
    (with the setgid bit of its parent); under a private folder both stay private."""
    from awb.tcp import refresh

    shared = tmp_path / "shared" / "refresh"
    shared.mkdir(parents=True)
    os.chmod(shared, 0o2775)
    refresh._write(shared / "wipe.tsv", "date\n")
    refresh._write(shared / "2026-12-05" / "report.md", "text\n")
    assert oct((shared / "wipe.tsv").stat().st_mode & 0o7777) == "0o640"
    assert (shared / "wipe.tsv").stat().st_gid == shared.stat().st_gid
    assert oct((shared / "2026-12-05").stat().st_mode & 0o7777) == "0o2750"
    assert oct((shared / "2026-12-05" / "report.md").stat().st_mode & 0o7777) == "0o640"
    refresh._write(shared / "wipe.tsv", "date\nrow\n")
    assert (shared / "wipe.tsv").read_text() == "date\nrow\n"
    private = tmp_path / "state"
    private.mkdir(mode=0o700)
    os.chmod(private, 0o700)
    refresh._write(private / "day" / "last.json", "{}\n")
    assert oct((private / "day").stat().st_mode & 0o7777) == "0o700"
    assert oct((private / "day" / "last.json").stat().st_mode & 0o7777) == "0o600"


# --------------------------------------------------------------------------- the host file keeps every key

def conf_plan(fakebin, tmp_path, text: str, *args) -> list[str]:
    """The lines of paths.conf in the plan of a dry run that reads a host file with TEXT."""
    (fakebin[0].parent / "host-paths.conf").write_text(text)
    res = run_script(SETUP, ["--dry-run", *args], fakebin)
    assert res.returncode == 0, res.stderr
    lines = res.stdout.splitlines()
    at = lines.index("+ write /etc/awb/paths.conf (mode 640, root:awb)")
    out = []
    for line in lines[at + 1:]:
        if not line.startswith("    | "):
            break
        out.append(line[6:])
    return out


def test_a_rewrite_of_the_host_file_keeps_every_key_it_does_not_name(fakebin, tmp_path):  # noqa: F811
    """step_conf wrote the keys it names and dropped the rest: doc_hosts went on 2026-11-24, and work_ssh_host,
    mode, build_push_url and admin_socket were never named. Every other `key = value` line of the host file is kept
    as it is, after the named ones, in the seal and in a deploy; a named key is written once; a comment is not a key."""
    old = ("owner = someone\negress = enforce\nwork_ssh_host = awb-9\n# a comment = no key\nmode = sealed\n"
           "build_push_url = https://git.invalid/x.git\nadmin_socket = /run/awb/admin.sock\nfuture_key=1\n"
           "doc_hosts = /etc/awb/doc-hosts.txt\n")
    for args in ((), ("--update",)):
        lines = conf_plan(fakebin, tmp_path, old, *args)
        assert lines[-5:] == ["work_ssh_host = awb-9", "mode = sealed", "build_push_url = https://git.invalid/x.git",
                              "admin_socket = /run/awb/admin.sock", "future_key=1"]
        assert lines.count("egress = enforce") == 1 and lines.count("doc_hosts = /etc/awb/doc-hosts.txt") == 1
        assert len([x for x in lines if x.startswith("owner")]) == 1 and "owner = someone" not in lines
        assert not [x for x in lines[1:] if x.startswith("#")]
    # a host file without other keys is written as before
    plain = conf_plan(fakebin, tmp_path, "egress = count\n")
    assert plain[-2:] == ["front_socket = /run/awb-web/front.sock", "cloudflared_user = cloudflared"]


def test_every_host_file_key_the_code_reads_survives_a_rewrite(fakebin, tmp_path):  # noqa: F811
    """The keys the package reads from the host file (`conf.get("key")` on a host_conf, the mode line) are each kept
    by a rewrite: none of them depends on step_conf naming it."""
    import ast

    read = {"mode"}
    for path in sorted((REPO / "awb").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "host_conf" not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get"
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
                    and isinstance(node.func.value, (ast.Name, ast.Call))
                    and re.fullmatch(r"conf|host|host_conf|cfg", getattr(node.func.value, "id", "")
                                     or getattr(getattr(node.func.value, "func", None), "id", "")
                                     or getattr(getattr(node.func.value, "func", None), "attr", ""))):
                read.add(node.args[0].value)
    assert {"work_ssh_host", "work_host", "build_push_url", "admin_socket", "doc_hosts", "owner_host"} <= read
    keys = sorted(k for k in read if re.fullmatch(r"[a-z][a-z0-9_]*", k))
    lines = conf_plan(fakebin, tmp_path, "".join("%s = %s\n" % (k, "login" if k == "build_model" else "v-" + k)
                                                 for k in keys))
    written = {line.split("=", 1)[0].strip() for line in lines if "=" in line}
    assert set(keys) <= written, sorted(set(keys) - written)
