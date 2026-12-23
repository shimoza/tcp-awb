"""Lean mode (awb/contextlean.py, docs/lean-mode.md): one switch in the host file for a small subscription.

Off by default. While it is on: a side session starts no heavy model without `--heavy`, each automatic job has a
cap per week, the prompt hook names a fact the session saw before by its id only and tells a session how large its
context has grown and the owner sees the switch and the week's counts in `awb owner status` and in the console.
Invented codes and texts only.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from awb import config, contextlean, crosscheck, ctxprofile, side, status_shape
from awb.tcp import owner
from awb.tcp.web import owner_actions
from tests.test_hooks import CODE, project, run_hook  # noqa: F401
from tests.test_kf_kb_first import OBS_DELAY, OBS_SIGNER, RUN_PROMPT, add_entry, context
from tests.test_lifecycle import spawn
from tests.test_side import _wait, proj  # noqa: F401

NOW = 1798000000.0          # 2026-12-23 UTC, ISO week 2026-W52


def host_file(monkeypatch, tmp_path, text: str) -> Path:
    f = tmp_path / "lean-paths.conf"
    f.write_text(text, encoding="utf-8")
    monkeypatch.setenv("AWB_CONF", str(f))
    return f


@pytest.fixture
def lean(home, tmp_path, monkeypatch) -> config.Paths:
    """A Workbench whose host file says lean = on; the counts of this user go to a folder of the test."""
    host_file(monkeypatch, tmp_path, "owner = someone\nlean = on\n")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return home


# --------------------------------------------------------------------------- the switch

def test_lean_mode_is_off_until_the_host_file_says_on(home, tmp_path, monkeypatch):
    assert contextlean.on() is False                      # no host file at all
    for text, want in (("lean = on\n", True), ("lean = ON \n", True), ("lean = off\n", False),
                       ("lean = yes\n", False), ("lean =\n", False), ("# lean = on\n", False)):
        host_file(monkeypatch, tmp_path, text)
        assert contextlean.on() is want, text
    assert contextlean.on({}) is False and contextlean.on({"lean": "on"}) is True


def test_off_changes_nothing_a_job_asks(home, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert contextlean.check("side") is None and contextlean.room("crosscheck") is None
    assert contextlean.spend("side", 1, "fable") is False and contextlean.used("side") == 0
    assert contextlean.side_model(None, default="sonnet") == "sonnet"
    assert contextlean.side_model("fable", default="sonnet") == "fable"
    block = "head\nKB-Q7M4 live 2026-12-01: a fact"
    assert contextlean.fold_repeats(home, "s1", block) == block == contextlean.fold_repeats(home, "s1", block)
    assert contextlean.context_line(home, {"session_id": "s1", "transcript_path": "/nonexistent"}) == ""
    with pytest.raises(KeyError):
        contextlean.check("a-job-nobody-named")


def test_the_switch_writes_the_host_file_and_the_client_settings(tmp_path):
    conf = tmp_path / "paths.conf"
    conf.write_text("owner = someone\nwork_user = awbwork\nlean = off\ndoc_per_day = 4000\n", encoding="utf-8")
    conf.chmod(0o640)
    managed = tmp_path / "managed.d" / "awb-lean.json"
    said = contextlean.switch("on", conf_path=conf, managed=managed, euid=os.geteuid())
    assert said.startswith("lean = on in the host file")
    assert conf.read_text(encoding="utf-8") == "owner = someone\nwork_user = awbwork\ndoc_per_day = 4000\nlean = on\n"
    assert conf.stat().st_mode & 0o777 == 0o640
    settings = json.loads(managed.read_text(encoding="utf-8"))
    assert settings["model"] == "sonnet" and settings["env"]["CLAUDE_CODE_DISABLE_1M_CONTEXT"] == "1"
    assert settings["env"]["CLAUDE_CODE_SUBAGENT_MODEL"] == "sonnet"
    assert "hooks" not in settings and "permissions" not in settings       # the seal's own file keeps the guards
    assert contextlean.settings_state(managed) == "installed"
    managed.write_text("{}\n", encoding="utf-8")
    assert contextlean.settings_state(managed) == "differs"
    contextlean.switch("off", conf_path=conf, managed=managed, euid=os.geteuid())
    assert conf.read_text(encoding="utf-8").endswith("lean = off\n") and conf.read_text().count("lean") == 1
    assert not managed.exists() and contextlean.settings_state(managed) == "missing"


def test_the_real_host_file_is_switched_by_root_only_and_never_through_a_link(tmp_path):
    with pytest.raises(contextlean.LeanError, match="sudo awb context lean on"):
        contextlean.switch("on", conf_path=Path(config.HOST_CONF), managed=tmp_path / "m.json", euid=1000)
    with pytest.raises(contextlean.LeanError, match="on or off"):
        contextlean.switch("maybe", conf_path=tmp_path / "x", managed=tmp_path / "m.json", euid=1000)
    real = tmp_path / "real.conf"
    real.write_text("owner = someone\n", encoding="utf-8")
    link = tmp_path / "link.conf"
    link.symlink_to(real)
    with pytest.raises(contextlean.LeanError, match="link"):
        contextlean.switch("on", conf_path=link, managed=tmp_path / "m.json", euid=1000)
    assert real.read_text(encoding="utf-8") == "owner = someone\n" and not (tmp_path / "m.json").exists()


# --------------------------------------------------------------------------- the weekly counts

def test_a_job_counts_per_iso_week_and_stops_at_its_cap(lean, tmp_path, monkeypatch):
    assert contextlean.week(NOW) == "2026-W52"
    assert contextlean.cap("side") == 6 and contextlean.check("side", now=NOW) is None
    for _ in range(6):
        assert contextlean.spend("side", 1, "sonnet", now=NOW)
    assert contextlean.used("side", NOW) == 6 and contextlean.used("lessons", NOW) == 0
    line = contextlean.check("side", now=NOW)
    assert line == ("lean mode: the job side used 6 of 6 starts this week and does not start. The owner lifts it "
                    "with a line lean_cap_side = N in the host file or runs it by hand")
    assert contextlean.check("lessons", now=NOW) is None                    # each job has its own count
    assert contextlean.check("side", now=NOW + 8 * 86400) is None           # the next week starts at zero
    host_file(monkeypatch, tmp_path, "lean = on\nlean_cap_side = 9\nlean_cap_crosscheck = many\n")
    assert contextlean.check("side", now=NOW) is None and contextlean.room("side", NOW) == 3
    assert contextlean.cap("crosscheck") == 400_000                         # a value that is no number: the default


def test_the_counts_file_holds_numbers_and_one_fixed_word(lean):
    contextlean.spend("crosscheck", 1234, "claude-sonnet-5-5 (login)\tx\nside\t99", now=NOW)
    f = lean.shared / "lean" / "2026-W52.tsv"
    rows = [line.split("\t") for line in f.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0][1:] == ["crosscheck", "1234", "claude-sonnet-5-5loginxside99"]
    f.write_text(f.read_text(encoding="utf-8") + "not a count\n\tside\tmany\t\n", encoding="utf-8")
    assert contextlean.used("crosscheck", NOW) == 1234 and contextlean.used("side", NOW) == 0


def test_a_link_in_place_of_the_counts_is_never_followed(lean, tmp_path):
    target = tmp_path / "elsewhere.tsv"
    target.write_text("2026-12-23T00:00:00Z\tside\t5\t\n", encoding="utf-8")
    (lean.shared / "lean").mkdir()
    (lean.shared / "lean" / "2026-W52.tsv").symlink_to(target)
    assert contextlean.used("side", NOW) == 0
    assert contextlean.spend("side", 1, now=NOW) is False
    assert target.read_text(encoding="utf-8").count("\n") == 1


# --------------------------------------------------------------------------- side sessions

def test_a_side_session_starts_no_heavy_model_without_the_owners_word(proj, lean):  # noqa: F811
    with pytest.raises(side.SideError, match="--heavy"):
        side.start("big", "notes/brief-mail.md", "fable", "high", cwd=proj)
    with pytest.raises(side.SideError, match="--heavy"):
        side.start("big", "notes/brief-mail.md", "claude-opus-5-5", cwd=proj)
    assert not (proj / ".side").exists() and contextlean.used("side") == 0
    assert "started (sonnet, effort medium)" in side.start("plain", "notes/brief-mail.md", None, cwd=proj)
    assert "started (haiku, effort medium)" in side.start("small", "notes/brief-mail.md", "haiku", cwd=proj)
    assert "started (fable, effort high)" in side.start("big", "notes/brief-mail.md", "fable", "high", cwd=proj,
                                                        heavy=True)
    for name in ("plain", "small", "big"):
        _wait(proj, name)
    assert contextlean.used("side") == 3


def test_a_week_takes_a_capped_number_of_side_starts_and_lessons_count_apart(proj, lean, tmp_path,  # noqa: F811
                                                                             monkeypatch):
    host_file(monkeypatch, tmp_path, "lean = on\nlean_cap_side = 1\n")
    side.start("one", "notes/brief-mail.md", cwd=proj)
    with pytest.raises(side.SideError, match="the job side used 1 of 1 starts this week"):
        side.start("two", "notes/brief-mail.md", cwd=proj)
    assert not (proj / ".side" / "two").exists()
    side.start("lessons", "notes/brief-mail.md", "haiku", cwd=proj)
    assert contextlean.used("side") == 1 and contextlean.used("lessons") == 1
    for name in ("one", "lessons"):
        _wait(proj, name)


def test_the_command_line_passes_heavy_and_says_the_refusal(proj, lean, monkeypatch, capsys):  # noqa: F811
    monkeypatch.chdir(proj)
    assert side.main(["start", "deep", "--brief", "notes/brief-mail.md", "--model", "opus"]) == 2
    assert "lean mode is on" in capsys.readouterr().err
    assert side.main(["start", "deep", "--brief", "notes/brief-mail.md", "--model", "opus", "--heavy"]) == 0
    assert "started (opus, effort medium)" in capsys.readouterr().out
    _wait(proj, "deep")


def test_without_lean_mode_a_side_session_starts_as_before(proj, home, monkeypatch, capsys):  # noqa: F811
    monkeypatch.chdir(proj)
    assert side.main(["start", "deep", "--brief", "notes/brief-mail.md", "--model", "fable"]) == 0
    assert "started (fable, effort medium)" in capsys.readouterr().out
    assert side.main(["start", "plain", "--brief", "notes/brief-mail.md"]) == 0
    assert "started (%s, effort medium)" % side.DEFAULT_MODEL in capsys.readouterr().out
    for name in ("deep", "plain"):
        _wait(proj, name)


# --------------------------------------------------------------------------- the cross check

class _Run(crosscheck.Run):
    pass


def _fake_cross(monkeypatch, calls: list, tokens: int = 150_000, pot: str = "login"):
    monkeypatch.setattr(crosscheck, "model_of", lambda override=None: ("claude-sonnet-5-5", pot))

    def run(p, since=None, model=None, max_tokens=0, max_usd=0.0, sender=None, progress=None, canary=False):
        calls.append(max_tokens)
        res = _Run()
        res.model, res.pot, res.tokens = "claude-sonnet-5-5", pot, min(tokens, max_tokens)
        return res
    monkeypatch.setattr(crosscheck, "run", run)


def test_the_cross_check_shares_a_weekly_token_cap_on_the_login(lean, monkeypatch, capsys):
    calls: list = []
    _fake_cross(monkeypatch, calls)
    assert crosscheck.main(["crosscheck", "--max-tokens", "200000"]) == 0 and calls == [200_000]
    assert contextlean.used("crosscheck") == 150_000
    assert crosscheck.main(["crosscheck", "--max-tokens", "200000"]) == 0 and calls[-1] == 200_000
    assert crosscheck.main(["crosscheck", "--max-tokens", "200000"]) == 0 and calls[-1] == 100_000    # what the week has left
    assert contextlean.used("crosscheck") == 400_000
    capsys.readouterr()
    assert crosscheck.main(["crosscheck", "--max-tokens", "200000"]) == crosscheck.EXIT_STOPPED and len(calls) == 3
    assert "the job crosscheck used 400000 of 400000 tokens this week" in capsys.readouterr().err


def test_the_cross_check_keeps_its_model_and_the_key_pot_has_no_lean_cap(lean, monkeypatch):
    assert crosscheck.CLASS == "mechanical"                 # lean mode names no other model for the privacy check
    calls: list = []
    _fake_cross(monkeypatch, calls, pot="key")
    contextlean.spend("crosscheck", 400_000)
    assert crosscheck.main(["crosscheck", "--max-tokens", "200000"]) == 0 and calls == [200_000]
    assert contextlean.used("crosscheck") == 400_000


def test_without_lean_mode_the_cross_check_runs_with_its_own_cap(home, monkeypatch):
    calls: list = []
    _fake_cross(monkeypatch, calls)
    for _ in range(4):
        assert crosscheck.main(["crosscheck", "--max-tokens", "200000"]) == 0
    assert calls == [200_000] * 4 and contextlean.used("crosscheck") == 0


# --------------------------------------------------------------------------- the prompt hook

def test_a_fact_the_session_saw_goes_out_as_its_id_only(lean):
    a = "KB-Q7M4 live 2026-12-01: rights through an IAM policy took 20 to 30 minutes"
    b = "KB-R8N5 docs 2026-12-02: a bucket policy worked in seconds"
    head = "Known from the knowledge base (2 facts on this topic):"
    first = "\n".join([head, a, b])
    assert contextlean.fold_repeats(lean, "s1", first) == first
    c = "KB-T2V9 live 2026-12-03: the signer needs the security token header"
    again = contextlean.fold_repeats(lean, "s1", "\n".join([head, a, c, b]))
    assert again.splitlines() == [head, c, "2 facts shown earlier in this session, not repeated (awb kb show ID): "
                                           "KB-Q7M4, KB-R8N5"]
    # a fact whose text changed since is shown again and another session starts from nothing
    changed = a.replace("20 to 30", "40")
    assert changed in contextlean.fold_repeats(lean, "s1", "\n".join([head, changed]))
    assert contextlean.fold_repeats(lean, "s2", first) == first
    assert contextlean.fold_repeats(lean, None, first) == first


def test_the_prompt_hook_folds_a_repeated_fact_in_lean_mode_only(lean, register_path, monkeypatch, capsys):
    delay = add_entry(lean, OBS_DELAY)
    pr = spawn(lean, register_path)
    payload = {"cwd": pr.path, "session_id": "lean-kf"}
    run_hook("session-start", payload, monkeypatch, capsys)
    _, out, _ = run_hook("prompt", dict(payload, prompt="the bucket list of OBS answers 403 with temporary AK/SK"),
                         monkeypatch, capsys)
    assert delay in context(out) and "20 to 30" in context(out)
    signer = add_entry(lean, OBS_SIGNER)
    _, out, _ = run_hook("prompt", dict(payload, prompt=RUN_PROMPT), monkeypatch, capsys)
    second = context(out)
    assert signer in second and "security token header" in second
    assert "20 to 30" not in second
    assert "1 fact shown earlier in this session, not repeated (awb kb show ID): %s" % delay in second


def transcript(tmp_path, tokens: int, name: str = "t.jsonl") -> Path:
    f = tmp_path / name
    lines = [{"type": "user", "message": {"content": "an invented prompt"}},
             {"type": "assistant", "message": {"usage": {"input_tokens": 12, "cache_read_input_tokens": tokens - 1012,
                                                         "cache_creation_input_tokens": 1000, "output_tokens": 900}}},
             {"type": "assistant", "isSidechain": True, "message": {"usage": {"input_tokens": 999_999}}},
             {"type": "attachment", "attachment": {"type": "date"}}]
    f.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    return f


def test_a_session_is_told_once_per_step_how_large_its_context_is(lean, tmp_path):
    assert contextlean.context_tokens(transcript(tmp_path, 120_000)) == 120_000
    assert contextlean.context_tokens(tmp_path / "missing.jsonl") is None
    data = {"session_id": "ctx-1", "transcript_path": str(transcript(tmp_path, 60_000))}
    assert contextlean.context_line(lean, data) == ""
    data["transcript_path"] = str(transcript(tmp_path, 120_000))
    line = contextlean.context_line(lean, data)
    assert line.startswith("lean mode: this session carries about 120 thousand tokens of context")
    assert "open a new session" in line
    assert contextlean.context_line(lean, data) == ""                       # the step was said
    data["transcript_path"] = str(transcript(tmp_path, 149_000))
    assert contextlean.context_line(lean, data) == ""
    data["transcript_path"] = str(transcript(tmp_path, 163_000))
    assert "about 163 thousand" in contextlean.context_line(lean, data)
    # after a compaction the context is small and the steps start over
    data["transcript_path"] = str(transcript(tmp_path, 40_000))
    assert contextlean.context_line(lean, data) == ""
    data["transcript_path"] = str(transcript(tmp_path, 101_000))
    assert "about 101 thousand" in contextlean.context_line(lean, data)


def test_the_prompt_hook_carries_the_context_line_in_lean_mode_only(home, project, tmp_path, monkeypatch,  # noqa: F811
                                                                    capsys):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    payload = {"cwd": str(project), "session_id": "ctx-hook", "prompt": "ok, go on with the next step",
               "transcript_path": str(transcript(tmp_path, 210_000))}
    run_hook("session-start", payload, monkeypatch, capsys)
    _, out, _ = run_hook("prompt", payload, monkeypatch, capsys)
    assert "lean mode" not in out
    host_file(monkeypatch, tmp_path, "lean = on\n")
    _, out, _ = run_hook("prompt", payload, monkeypatch, capsys)
    assert "lean mode: this session carries about 210 thousand tokens" in context(out)
    _, out, _ = run_hook("prompt", payload, monkeypatch, capsys)
    assert "lean mode" not in out


# --------------------------------------------------------------------------- what the owner sees

def test_the_owner_status_and_the_console_show_the_switch_and_the_week(lean, tmp_path, monkeypatch):
    contextlean.spend("side", 2, "sonnet")
    v = contextlean.view(managed=tmp_path / "none.json")
    assert v["on"] is True and v["settings"] == "missing" and v["start_model"] == "sonnet"
    assert {j["job"]: (j["used"], j["cap"], j["unit"]) for j in v["jobs"]} == {
        "side": (2, 6, "starts"), "lessons": (0, 3, "starts"), "crosscheck": (0, 400_000, "tokens")}
    line = contextlean.status_line(v)
    assert line.startswith("lean mode: on, new sessions start on sonnet; this week: side 2 of 6 starts, ")
    assert line.endswith("the client settings of lean mode are missing: sudo awb context lean on")
    monkeypatch.setattr(contextlean, "MANAGED_FILE", tmp_path / "none.json")
    assert owner.lean()["on"] is True
    status = {"written": "2026-12-23T12:00:00+00:00", "vault": {}, "keys": {}, "deployed": {}, "page": {},
              "lean": owner.lean()}
    assert status_shape.OPTIONAL_FIELDS[-1] == "lean" and "lean" in status_shape.EXTRA_FIELDS
    assert contextlean.view_ok(status["lean"]) and contextlean.view_ok({"readable": False})
    assert not contextlean.view_ok(dict(status["lean"], note="a text"))
    assert not contextlean.view_ok(dict(status["lean"], jobs=[{"job": "side", "used": "2", "cap": 6,
                                                               "unit": "starts"}]))
    code, body = owner_actions.answer("/api/owner/state", status, NOW)
    assert code == 200 and body["lean"]["jobs"][0] == {"job": "side", "used": 2, "cap": 6, "unit": "starts"}
    code, body = owner_actions.answer("/api/owner/state", {k: x for k, x in status.items() if k != "lean"}, NOW)
    assert body["lean"] == {"readable": False}
    page = (Path(owner.__file__).parent / "web" / "owner.html").read_text(encoding="utf-8")
    assert 's.lean||{readable:false}' in page and '"Lean mode"' in page and "awb context lean shows what to do" in page
    assert "sudo" not in page                          # the console never carries a root command


def test_off_is_one_plain_line(home, tmp_path):
    v = contextlean.view(managed=tmp_path / "none.json")
    assert v["on"] is False and v["start_model"] is None
    assert contextlean.status_line(v) == "lean mode: off"
    left = tmp_path / "left.json"
    left.write_text(contextlean.settings_text(), encoding="utf-8")
    assert contextlean.status_line(contextlean.view(managed=left)) == (
        "lean mode: off; its client settings file is still there: sudo awb context lean off")


def test_awb_context_lean_prints_the_status(lean, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(contextlean, "MANAGED_FILE", tmp_path / "none.json")
    assert ctxprofile.main(["lean"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("lean mode: on") and "crosscheck" in out and "400000 tokens" in out
    assert ctxprofile.main(["lean", "week", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["week"] == contextlean.week()
