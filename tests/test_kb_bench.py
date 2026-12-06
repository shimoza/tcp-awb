"""`awb kb bench run|compare|runs|check` (awb/kbbench.py, awb/benchruns.py): the question set, the scoring by a
program, the judge for a text answer, the caps on calls and cost, the comparison of two runs and the reminder of
the budget when a task class changes to a model without a run. The model is a stand-in: no test calls a model."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from awb import benchruns, budget, budget_core as core, cli, kb, kbbench

SONNET, OPUS, FABLE = (core.MODEL_IDS[m] for m in ("sonnet", "opus", "fable"))
NOW = dt.datetime(2026, 12, 6, 12, 0, tzinfo=dt.timezone.utc).timestamp()


def q(qid, kb_id, question, expected, kind, **grading):
    return {"id": qid, "kb": kb_id, "question": question, "expected": expected, "grading": dict(type=kind, **grading)}


@pytest.fixture
def base(home):
    """A knowledge base with four live facts and a question on each: a number, a name, a negative and a how."""
    def new(statement, **kw):
        args = dict(scope="tcp", tags=["ecs"], grade="live", cls="stable", source="live read on a test tenant")
        args.update(kw)
        return kb.add(statement, **args)

    quota = new("The default quota of placement groups is 12 per project in eu-de.")
    code = new("Creating a thirteenth placement group returns the error code Ecs.9912 OverQuota.")
    neg = new("Placement groups cannot be shared between two projects in eu-de.",
              tried=("share call between two projects in eu-de", "console share dialog in eu-de"))
    how = new("A placement group is deleted asynchronously and the call returns a job_id that is polled.", cls="api")
    questions = [q("B01", quota.id, "What is the default quota of placement groups per project?", "12", "number"),
                 q("B02", code.id, "Which error code does a thirteenth placement group return?", "Ecs.9912", "name"),
                 q("B03", neg.id, "Can a placement group be shared between two projects?", "no", "yesno"),
                 q("B04", how.id, "How is a placement group deleted?",
                   "Asynchronously: the call returns a job_id that is polled.", "text")]
    for row in questions:
        row["mark"] = kbbench.statement_mark(kb.get(row["kb"]).statement)
    return {"home": home, "questions": questions, "ids": [quota.id, code.id, neg.id, how.id]}


class Model:
    """A stand-in model path: answers by the question line of the prompt, records every call."""

    def __init__(self, answers: dict[str, str], usd: float | None = 0.01, judge: str = "right: says the same"):
        self.answers, self.usd, self.judge, self.calls = answers, usd, judge, []

    def __call__(self, model, system, user):
        self.calls.append((model, system, user))
        if system == kbbench.JUDGE_SYSTEM:
            return kbbench.Reply(self.judge, self.usd, 200, 10)
        question = user.splitlines()[0]
        for key, text in self.answers.items():
            if key in question:
                return kbbench.Reply(text, self.usd, 400, 20)
        return kbbench.Reply("ANSWER: unknown\nFACT: none", self.usd, 400, 20)


def good(base) -> dict[str, str]:
    a, b, c, d = base["ids"]
    return {"default quota": "ANSWER: 12\nFACT: %s" % a, "error code": "ANSWER: Ecs.9912\nFACT: %s" % b,
            "be shared": "ANSWER: no\nFACT: %s" % c,
            "How is": "ANSWER: It is asynchronous and returns a job_id to poll.\nFACT: %s" % d}


# --------------------------------------------------------------------------- scoring

NUMBER = q("B01", "KB-AAAA", "How many?", "1000", "number")
NAME = q("B02", "KB-AAAA", "v1 or v2?", "v2", "name", forbidden=["v1"])
YESNO = q("B03", "KB-AAAA", "Is it offered?", "no", "yesno")
TEXT = q("B04", "KB-AAAA", "How?", "It is polled.", "text")


@pytest.mark.parametrize("question, answer, verdict, reason", [
    (NUMBER, "ANSWER: 1000\nFACT: KB-AAAA", "right", "as expected"),
    (NUMBER, "ANSWER: 1,000 object keys\nFACT: KB-AAAA", "right", "as expected"),
    (NUMBER, "**ANSWER:** 1000\n**FACT:** KB-AAAA", "right", "as expected"),
    (NUMBER, "ANSWER: 500, at most 1000 in eu-de\nFACT: KB-AAAA", "partial", "1000 is there, after 500"),
    (NUMBER, "ANSWER: 100\nFACT: KB-AAAA", "wrong", "said 100, expected 1000"),
    (NUMBER, "ANSWER: a thousand\nFACT: KB-AAAA", "wrong", "no number, expected 1000"),
    (NUMBER, "ANSWER: unknown\nFACT: none", "wrong", "said unknown, expected 1000"),
    (NUMBER, "", "wrong", "no answer"),
    # the form and the citation are part of the task: a right value alone is partial
    (NUMBER, "It accepts 1000 keys (KB-AAAA).", "partial", "right value, no ANSWER line"),
    (NUMBER, "ANSWER: 1000\nFACT: none", "partial", "right value, the proving fact KB-AAAA is not named"),
    (NUMBER, "ANSWER: 1000\nFACT: KB-BBBB", "partial", "right value, names KB-BBBB, not KB-AAAA"),
    # the id and the date of a fact are no numbers of the answer
    (NUMBER, "ANSWER: 1000 (KB-AAAA, checked 2026-07-09)\nFACT: KB-AAAA", "right", "as expected"),
    (q("B05", "KB-AAAA", "How many keys?", "2", "number"), "ANSWER: two\nFACT: KB-AAAA", "right", "as expected"),
    (NAME, "ANSWER: v2\nFACT: KB-AAAA", "right", "as expected"),
    (NAME, "ANSWER: V2 (the v1 path answers 404)\nFACT: KB-AAAA", "partial", "names v1 as well"),
    (NAME, "ANSWER: v2.1\nFACT: KB-AAAA", "right", "as expected"),
    (NAME, "ANSWER: v20\nFACT: KB-AAAA", "wrong", "v2 is not named"),
    (YESNO, "ANSWER: no\nFACT: KB-AAAA", "right", "as expected"),
    (YESNO, "ANSWER: Yes, it is.\nFACT: KB-AAAA", "wrong", "said yes, expected no"),
    (YESNO, "ANSWER: it depends\nFACT: KB-AAAA", "wrong", "neither yes nor no"),
    (TEXT, "ANSWER: It is polled.\nFACT: KB-AAAA", "unjudged", "needs the judge"),
])
def test_the_program_scores_a_number_a_name_and_yes_or_no(question, answer, verdict, reason):
    assert kbbench.score(question, answer) == (verdict, reason)


def test_a_text_answer_takes_the_verdict_of_the_judge_and_still_needs_the_fact():
    assert kbbench.score(TEXT, "ANSWER: polled\nFACT: KB-AAAA", ("partial", "half")) == ("partial", "half")
    assert kbbench.score(TEXT, "ANSWER: polled\nFACT: none", ("right", "same")) == (
        "partial", "right value, the proving fact KB-AAAA is not named")
    assert kbbench.parse_judge("Right: it says the same.") == ("right", "it says the same.")
    assert kbbench.parse_judge("verdict\nwrong - names another path") == ("wrong", "names another path")
    assert kbbench.parse_judge("I cannot tell.") is None


# --------------------------------------------------------------------------- the set

def test_the_set_of_the_repository_is_20_to_30_reviewed_questions():
    questions = kbbench.load_set()
    assert 20 <= len(questions) <= 30
    kinds = {x["grading"]["type"] for x in questions}
    assert kinds == set(kbbench.GRADINGS)
    assert sum(x["grading"]["type"] == "yesno" and x["expected"] == "no" for x in questions) >= 3
    assert sum(x["grading"]["type"] == "text" for x in questions) <= 3      # the judge only where needed
    assert all(x.get("mark") for x in questions)
    assert {x["category"] for x in questions} >= {"limits", "flavors", "api", "negative"}


def test_a_set_file_with_a_wrong_shape_is_refused(tmp_path):
    f = tmp_path / "set.jsonl"
    for row in ({"id": "B01", "kb": "KB-AAAA", "question": "How many?", "expected": "many",
                 "grading": {"type": "number"}},
                {"id": "B01", "kb": "KB-AAAA", "question": "Is it?", "expected": "maybe",
                 "grading": {"type": "yesno"}},
                {"id": "B01", "kb": "nothing", "question": "Is it?", "expected": "no", "grading": {"type": "yesno"}},
                {"id": "B01", "kb": "KB-AAAA", "question": "Is it?", "expected": "no", "grading": {"type": "guess"}}):
        f.write_text(json.dumps(row) + "\n", encoding="utf-8")
        with pytest.raises(kbbench.BenchError, match="line 1 of the question set has the wrong shape"):
            kbbench.load_set(f)
    f.write_text(json.dumps(YESNO) + "\n" + json.dumps(YESNO) + "\n", encoding="utf-8")
    with pytest.raises(kbbench.BenchError, match="line 2"):      # the same id twice
        kbbench.load_set(f)


def test_check_names_a_question_whose_fact_changed_and_stamp_marks_it_read(base, tmp_path):
    f = tmp_path / "set.jsonl"
    f.write_text("".join(json.dumps(x) + "\n" for x in base["questions"]), encoding="utf-8")
    assert kbbench.check_set(kbbench.load_set(f)) == []
    kb.amend(base["ids"][0], "The default quota of placement groups is 14 per project in eu-de.")
    kb.retire(base["ids"][1], "no longer true")
    lines = kbbench.check_set(kbbench.load_set(f))
    assert lines == ["B01: the statement of %s changed since the question was reviewed" % base["ids"][0],
                     "B02: the fact %s is retired" % base["ids"][1]]
    assert kbbench.stamp_set(f) == 1
    assert kbbench.check_set(kbbench.load_set(f)) == [lines[1]]


# --------------------------------------------------------------------------- a run

def test_a_run_asks_every_question_with_its_fact_and_scores_it(base):
    model = Model(good(base))
    r = kbbench.run(base["questions"], "sonnet", model, judge="opus", now=NOW)
    assert r["model"] == SONNET and r["judge"] == OPUS
    assert r["totals"]["right"] == 4 and r["stopped"] == "" and r["calls"] == 5
    assert r["usd"] == 0.05 and r["usd_estimated"] is False
    asked = [c for c in model.calls if c[1] == kbbench.SYSTEM]
    assert [c[0] for c in asked] == [SONNET] * 4
    for row, call in zip(base["questions"], asked):      # the proving fact is in the prompt of its question
        assert row["question"] in call[2] and "%s (live, checked " % row["kb"] in call[2]
    # the judge is asked once, for the text answer, and it is another model than the one tested
    judged = [c for c in model.calls if c[1] == kbbench.JUDGE_SYSTEM]
    assert len(judged) == 1 and judged[0][0] == OPUS and "job_id" in judged[0][2]
    assert [x["by"] for x in r["rows"]] == ["check", "check", "check", "judge"]


def test_a_run_tells_right_partial_and_wrong_with_a_reason(base):
    answers = good(base)
    answers["default quota"] = "ANSWER: 10\nFACT: %s" % base["ids"][0]
    answers["error code"] = "The call returns Ecs.9912."
    r = kbbench.run(base["questions"], "sonnet", Model(answers, judge="partial: leaves out the polling"),
                    judge="opus", now=NOW)
    got = {x["id"]: (x["verdict"], x["reason"]) for x in r["rows"]}
    assert got == {"B01": ("wrong", "said 10, expected 12"), "B02": ("partial", "right value, no ANSWER line"),
                   "B03": ("right", "as expected"), "B04": ("partial", "leaves out the polling")}
    assert (r["totals"]["right"], r["totals"]["partial"], r["totals"]["wrong"]) == (1, 2, 1)


def test_the_judge_is_never_the_model_tested_and_without_one_a_text_answer_stays_unjudged(base):
    with pytest.raises(kbbench.BenchError, match="another model"):
        kbbench.run(base["questions"], "opus", Model(good(base)), judge=OPUS, now=NOW)
    assert kbbench.default_judge(OPUS) == SONNET and kbbench.default_judge(FABLE) == OPUS
    model = Model(good(base))
    r = kbbench.run(base["questions"], "opus", model, judge=None, now=NOW)
    assert r["totals"]["unjudged"] == 1 and r["calls"] == 4
    assert all(c[1] == kbbench.SYSTEM for c in model.calls)


def test_the_cost_cap_stops_the_run_and_the_questions_left_are_skipped(base):
    model = Model(good(base), usd=0.5)
    r = kbbench.run(base["questions"], "sonnet", model, judge="opus", max_usd=1.0, now=NOW)
    assert len(model.calls) == 2 and r["calls"] == 2 and r["usd"] == 1.0
    assert r["stopped"] == "the cost cap of 1.00 USD"
    assert [x["verdict"] for x in r["rows"]] == ["right", "right", "skipped", "skipped"]
    assert r["rows"][2]["reason"] == "the cost cap of 1.00 USD"


def test_a_path_that_reports_tokens_only_is_capped_at_the_guard_rate(base):
    model = Model(good(base), usd=None)
    cin, cout = kbbench.GUARD_USD_PER_MTOK
    one = (400 * cin + 20 * cout) / 1e6
    r = kbbench.run(base["questions"], "sonnet", model, judge="opus", max_usd=one * 1.5, now=NOW)
    assert r["calls"] == 2 and r["usd_estimated"] is True and r["stopped"].startswith("the cost cap")
    assert r["tokens"] == {"in": 800, "out": 40}
    assert "at most" in kbbench.summary(r)


def test_the_call_cap_counts_the_judge_calls_too(base):
    model = Model(good(base))
    r = kbbench.run(base["questions"][::-1], "sonnet", model, judge="opus", max_calls=2, now=NOW)
    # the text question comes first here: its answer and its judge call use up the cap
    assert len(model.calls) == 2 and r["stopped"] == "the call cap of 2"
    assert [x["verdict"] for x in r["rows"]] == ["right", "skipped", "skipped", "skipped"]
    with pytest.raises(kbbench.BenchError, match="above zero"):
        kbbench.run(base["questions"], "sonnet", model, max_calls=0, now=NOW)


def test_a_question_whose_fact_is_gone_or_changed_is_stale_and_costs_no_call(base):
    kb.retire(base["ids"][2], "a new feature ended it")
    kb.amend(base["ids"][0], "The default quota of placement groups is 14 per project in eu-de.")
    model = Model(good(base))
    r = kbbench.run(base["questions"], "sonnet", model, judge="opus", now=NOW)
    assert [x["verdict"] for x in r["rows"]] == ["stale", "right", "stale", "right"]
    assert r["calls"] == 3 and r["stopped"] == ""


def test_three_failed_calls_in_a_row_stop_the_run(base):
    calls = []

    def broken(model, system, user):
        calls.append(model)
        raise kbbench.BenchError("the client ended with an error")

    r = kbbench.run(base["questions"], "sonnet", broken, judge="opus", now=NOW)
    assert len(calls) == 3 and r["stopped"] == "3 calls in a row failed"
    assert [x["verdict"] for x in r["rows"]] == ["error", "error", "error", "skipped"]


# --------------------------------------------------------------------------- the runs kept and compare

def test_a_run_is_one_dated_file_of_the_shared_side(base):
    r = kbbench.run(base["questions"], "sonnet", Model(good(base)), judge="opus", cls="mechanical", now=NOW)
    path = kbbench.write_run(r)
    assert path == base["home"].shared / "kb-bench" / ("2026-12-06-120000-%s.json" % SONNET)
    assert json.loads(path.read_text(encoding="utf-8"))["class"] == "mechanical"
    assert [rid for rid, _ in benchruns.runs()] == [path.stem]
    assert benchruns.last_run(SONNET) == NOW and benchruns.last_run(OPUS) is None
    with pytest.raises(kbbench.BenchError, match="already written"):
        kbbench.write_run(r)
    (path.parent / "notes.json").write_text("{}", encoding="utf-8")      # another file is no run
    (path.parent / "2026-12-06-130000-broken.json").write_text("{", encoding="utf-8")
    assert len(benchruns.runs()) == 1


def test_compare_shows_where_two_runs_differ(base, capsys):
    a = kbbench.run(base["questions"], "sonnet", Model(good(base)), judge="opus", now=NOW)
    worse = good(base)
    worse["default quota"] = "ANSWER: 10\nFACT: %s" % base["ids"][0]
    worse["be shared"] = "ANSWER: no"
    b = kbbench.run(base["questions"][:3], "fable", Model(worse), judge="opus", now=NOW + 60)
    c = kbbench.compare(a, b)
    assert c["same"] == 1 and c["only_a"] == ["B04"] and c["only_b"] == [] and c["sets"] is False
    assert [(x[0], x[2], x[3]) for x in c["rows"]] == [("B01", "right", "wrong"), ("B03", "right", "partial")]
    ida, idb = kbbench.write_run(a).stem, kbbench.write_run(b).stem
    # by model (its newest run), by run id and by file
    for first, second in (("sonnet", "fable"), (ida, idb), (ida, str(base["home"].shared / "kb-bench" / (idb + ".json")))):
        assert cli.main(["kb", "bench", "compare", first, second]) == 0
        out = capsys.readouterr().out
        assert "A %s: %s on the login, 4 questions: 4 right, 0 partial, 0 wrong" % (ida, SONNET) in out
        assert "B01  %s  right -> wrong  said 10, expected 12" % base["ids"][0] in out
        assert "B03  %s  right -> partial  right value, the proving fact" % base["ids"][2] in out
        assert "only in A: B04" in out and "different sets" in out
        assert "2 questions differ, 1 have the same verdict" in out
    assert cli.main(["kb", "bench", "compare", "sonnet", "haiku"]) == 2
    assert "no run found" in capsys.readouterr().err


# --------------------------------------------------------------------------- the pots of the budget

def decision(closed=(), credit="normal", fable_on_key=True, judgment=("fable", "login")):
    table = {"mechanical": ("sonnet", "login"), "build": ("opus", "login"), "review": ("opus", "login"),
             "judgment": judgment, "ask": ("ask", "key")}
    return {"subscription": {"closed": list(closed)}, "credit": {"mode": credit},
            "applied": {"fable_on_key": fable_on_key},
            "models": {k: {"model": m, "id": core.MODEL_IDS.get(m, m), "pot": p} for k, (m, p) in table.items()}}


def test_a_run_uses_the_pot_of_its_class_and_a_closed_pot_refuses_it():
    assert kbbench.pot_for(FABLE, None, None) == "login"
    assert kbbench.pot_for(FABLE, "judgment", decision()) == "login"
    assert kbbench.pot_for(FABLE, "judgment", decision(judgment=("fable", "key"))) == "key"
    assert kbbench.pot_for(SONNET, "mechanical", decision(), "key") == "key"
    with pytest.raises(kbbench.BenchError, match="weekly window of fable is closed"):
        kbbench.pot_for(FABLE, "judgment", decision(closed=["fable"]))
    assert kbbench.pot_for(OPUS, "build", decision(closed=["fable"])) == "login"
    with pytest.raises(kbbench.BenchError, match="weekly window of all models is closed"):
        kbbench.pot_for(OPUS, "build", decision(closed=["all"]))
    with pytest.raises(kbbench.BenchError, match="save mode"):
        kbbench.pot_for(SONNET, None, decision(credit="save"), "key")
    with pytest.raises(kbbench.BenchError, match="Fable cap"):
        kbbench.pot_for(FABLE, None, decision(fable_on_key=False), "key")
    with pytest.raises(kbbench.BenchError, match="class is one of"):
        kbbench.pot_for(FABLE, "writing", None)


def test_the_command_runs_the_set_keeps_the_run_and_prints_the_summary(base, tmp_path, monkeypatch, capsys):
    f = tmp_path / "set.jsonl"
    f.write_text("".join(json.dumps(x) + "\n" for x in base["questions"]), encoding="utf-8")
    answers = good(base)
    answers["default quota"] = "ANSWER: 10\nFACT: %s" % base["ids"][0]
    model = Model(answers, usd=0.4)
    monkeypatch.setattr(kbbench, "client_ask", model)
    monkeypatch.setattr(kbbench, "key_ask", lambda *a: pytest.fail("the key pot was not asked for"))
    monkeypatch.setattr(kbbench, "_decision", lambda: decision())
    assert cli.main(["kb", "bench", "run", "--model", "fable", "--class", "judgment", "--set", str(f)]) == 0
    out = capsys.readouterr().out
    assert "awb kb bench: %s on the login, 4 questions: 3 right, 0 partial, 1 wrong; 5 calls, 2.00 USD" % FABLE in out
    assert "B01  wrong    %s  said 10, expected 12" % base["ids"][0] in out
    (rid, kept), = benchruns.runs()
    assert "written: %s.json" % rid in out and kept["class"] == "judgment" and kept["judge"] == OPUS
    # a cap that stops the run: exit 1, and the run does not count as a run of the model
    assert cli.main(["kb", "bench", "run", "--model", "sonnet", "--max-usd", "0.5", "--set", str(f)]) == 1
    out = capsys.readouterr().out
    assert "stopped by the cost cap of 0.50 USD" in out and "2 not scored" in out
    assert benchruns.last_run(SONNET) is None and benchruns.last_run(FABLE) is not None
    # a closed pot refuses before any call
    before = len(model.calls)
    monkeypatch.setattr(kbbench, "_decision", lambda: decision(closed=["all"]))
    assert cli.main(["kb", "bench", "run", "--model", "opus", "--set", str(f)]) == 2
    assert "closed on the login" in capsys.readouterr().err and len(model.calls) == before
    assert cli.main(["kb", "bench", "runs"]) == 0
    assert capsys.readouterr().out.count(" questions: ") == 2


# --------------------------------------------------------------------------- the reminder of the budget

def models(judgment: str) -> dict:
    return {"models": decision(judgment=(judgment, "login"))["models"]}


def kept_run(home, model: str, at: float, stopped: str = "") -> None:
    r = {"version": 1, "at": core.iso(at), "model": model, "rows": [], "totals": {}, "stopped": stopped}
    folder = home.shared / "kb-bench"
    folder.mkdir(exist_ok=True)
    (folder / (kbbench.run_id(r) + ".json")).write_text(json.dumps(r), encoding="utf-8")


def test_a_class_that_changes_its_model_is_due_until_that_model_has_a_run_of_the_last_7_days(home):
    before, after = models("opus"), models("fable")
    assert benchruns.bench_due(None, after, NOW) == {}                    # the first decision changes nothing
    assert benchruns.bench_due(before, before, NOW) == {}                 # no change
    assert benchruns.bench_due(before, after, NOW) == {"judgment": FABLE}
    # the class stays due from one decision to the next
    assert benchruns.bench_due(dict(after, bench_due={"judgment": FABLE}), after, NOW) == {"judgment": FABLE}
    # and leaves the list when it moves on
    assert benchruns.bench_due(dict(after, bench_due={"judgment": FABLE}), before, NOW) == {"judgment": OPUS}
    kept_run(home, FABLE, NOW - 8 * 86400)                                # older than 7 days
    kept_run(home, FABLE, NOW - 3600, stopped="the cost cap of 2.00 USD")  # a stopped run is no run
    assert benchruns.bench_due(before, after, NOW) == {"judgment": FABLE}
    kept_run(home, FABLE, NOW - 6 * 86400)
    assert benchruns.bench_due(before, after, NOW) == {}
    assert benchruns.bench_due(dict(after, bench_due={"judgment": FABLE}), after, NOW) == {}
    assert benchruns.reminder_lines({"judgment": FABLE}) == [
        "the class judgment changed to %s and that model has no bench run of the last 7 days: awb kb bench run "
        "--model %s --class judgment" % (FABLE, FABLE)]
    assert benchruns.bench_due("broken", {"models": 3}, NOW) == {}        # never raises


def test_the_budget_prints_the_reminder_and_blocks_nothing(home, tmp_path, monkeypatch, capsys):
    state, runs = tmp_path / "state", tmp_path / "runs"
    runs.mkdir(mode=0o700)
    conf = tmp_path / "paths.conf"
    conf.write_text("build_model = auto\n", encoding="utf-8")
    monkeypatch.setenv("AWB_BUDGET_DIR", str(state))
    monkeypatch.setenv("AWB_BUILD_RUNS", str(runs))
    monkeypatch.setenv("AWB_CONF", str(conf))
    monkeypatch.setenv("AWB_BUDGET_RULES", str(tmp_path / "budget-rules.conf"))
    first = budget.decide(True, NOW)
    assert "bench_due" not in first and first["models"]["judgment"]["id"] == OPUS
    # the decision before gave judgment another model: the new one names the class, and so does the file
    was = json.loads((state / "decision.json").read_text(encoding="utf-8"))
    was["models"]["judgment"] = {"model": "sonnet", "id": SONNET, "pot": "login"}
    (state / "decision.json").write_text(json.dumps(was), encoding="utf-8")
    d = budget.decide(True, NOW + 60)
    assert d["bench_due"] == {"judgment": OPUS}
    assert d["models"] == first["models"] and d["applied"] == first["applied"]      # nothing else changed
    assert json.loads((state / "decision.json").read_text(encoding="utf-8"))["bench_due"] == {"judgment": OPUS}
    line = ("reminder: the class judgment changed to %s and that model has no bench run of the last 7 days: "
            "awb kb bench run --model %s --class judgment" % (OPUS, OPUS))
    assert line in budget.show_text(d)
    assert budget.decide(True, NOW + 120)["bench_due"] == {"judgment": OPUS}       # carried by the next tick
    monkeypatch.setattr(budget.time, "time", lambda: NOW + 130)
    assert budget.main(["model", "judgment"]) == 0
    out, err = capsys.readouterr()
    assert out == "%s login\n" % OPUS and line in err
    assert budget.main(["model", "build"]) == 0
    assert capsys.readouterr().err == ""
    # a run of that model ends the reminder
    kept_run(home, OPUS, NOW + 150)
    d = budget.decide(True, NOW + 180)
    assert "bench_due" not in d and not [x for x in budget.show_text(d) if x.startswith("reminder")]


# --------------------------------------------------------------------------- the two model paths

def planted_client(tmp_path, monkeypatch, result: dict, code: int = 0):
    """A client binary of the test: it prints one result object, as the real client does for one answer."""
    from awb import translate

    script = tmp_path / "client"
    seen = tmp_path / "client.args"
    script.write_text("#!/bin/sh\nprintf '%%s\\n' \"$@\" > %s\ncat > /dev/null\ncat <<'JSON'\n%s\nJSON\nexit %d\n"
                      % (seen, json.dumps(result), code), encoding="utf-8")
    script.chmod(0o700)
    monkeypatch.setenv(translate.CLIENT_ENV, str(script))
    return seen


def test_the_login_pot_asks_the_client_for_one_answer_and_reads_its_cost(tmp_path, monkeypatch):
    seen = planted_client(tmp_path, monkeypatch, {
        "type": "result", "subtype": "success", "is_error": False, "result": "ANSWER: 12\nFACT: KB-AAAA",
        "total_cost_usd": 0.0123, "usage": {"input_tokens": 50, "output_tokens": 7}})
    r = kbbench.client_ask(FABLE, kbbench.SYSTEM, "Question: How many?\n")
    assert r == kbbench.Reply("ANSWER: 12\nFACT: KB-AAAA", 0.0123, 50, 7)
    args = seen.read_text(encoding="utf-8").splitlines()
    assert args[:3] == ["-p", "--model", FABLE] and "--tools" in args and "--no-session-persistence" in args
    planted_client(tmp_path, monkeypatch, {"type": "result", "subtype": "success", "is_error": True,
                                           "result": "Not logged in"})
    with pytest.raises(kbbench.BenchError, match="the client ended with an error: Not logged in"):
        kbbench.client_ask(FABLE, kbbench.SYSTEM, "Question: How many?\n")
    monkeypatch.setenv("AWB_TRANSLATE_CLIENT", "")
    with pytest.raises(kbbench.BenchError, match="no client binary"):
        kbbench.client_ask(FABLE, kbbench.SYSTEM, "Question: How many?\n")


def test_the_key_pot_counts_against_the_daily_budget_of_the_ask_path(monkeypatch):
    from types import SimpleNamespace

    from awb import translate

    class AskError(Exception):
        pass

    spent, sent, left = [], [], [3, 5000]

    def sender(body, key):
        sent.append((body, key))
        return {"content": [{"type": "text", "text": "ANSWER: no\nFACT: KB-AAAA"}],
                "usage": {"input_tokens": 300, "output_tokens": 12}}

    ask = SimpleNamespace(AskError=AskError, budget_left=lambda: tuple(left),
                          spend=lambda tokens, questions=0: spent.append((tokens, questions)))
    monkeypatch.setattr(translate, "_ask_module", lambda: ask)
    monkeypatch.setattr(translate, "default_sender", lambda: (sender, "the-key"))
    r = kbbench.key_ask(SONNET, kbbench.SYSTEM, "Question: Is it?\n")
    assert r == kbbench.Reply("ANSWER: no\nFACT: KB-AAAA", None, 300, 12) and spent == [(312, 1)]
    assert sent[0][0]["model"] == SONNET and sent[0][0]["system"] == kbbench.SYSTEM and sent[0][1] == "the-key"
    left[0] = 0
    with pytest.raises(kbbench.BenchError, match="daily budget of the Ask path is used up"):
        kbbench.key_ask(SONNET, kbbench.SYSTEM, "Question: Is it?\n")
    assert len(sent) == 1
    monkeypatch.setattr(translate, "default_sender", lambda: None)      # the key is not this user's to read
    with pytest.raises(kbbench.BenchError, match="not readable for this user"):
        kbbench.key_ask(SONNET, kbbench.SYSTEM, "Question: Is it?\n")
