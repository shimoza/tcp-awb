"""The career project's answer of 2026-12-05 on the weekly feed (awb/career.py): claims from the state file and
never from commit subjects, sector and size class only as recorded, verify a command except for customer and
partner work, one tool record a week, no engagement target on internal work and a tighter exit check.

Every name is an invented fixture name; the ids, hashes and package names are put into the ledger on purpose, so
that the test sees them leave the file.
"""
from __future__ import annotations

import json
import subprocess
from datetime import date

import pytest

from awb import career, cli, hooks, ledger, projects
from tests import fixtures
from tests.test_career_feed import by_claim, records

DAY = date(2026, 12, 4)
DRAFTED = "tcp-b4cd"
STATED = "tcp-e5fg"
SCOPED = "tcp-h6jk"
PLAIN = "tcp-m7np"


def _vendor() -> str:
    """The first name of rules/vendor-names.txt, read so that no test file spells it."""
    from awb import patterns

    return next(ln.strip() for ln in (patterns.RULES_DIR / career.VENDOR_FILE).read_text().splitlines()
                if ln.strip() and not ln.startswith("#"))


VENDOR = _vendor()


def project(home, code: str, state: str | None, scope: str = "") -> None:
    folder = home.projects_root / code
    folder.mkdir(parents=True)
    if state is not None:
        (folder / "STATE.md").write_text("# State of %s\n\n%s\nNext: the next step.\n" % (code, state),
                                         encoding="utf-8")
    (folder / "SCOPE.md").write_text("# Scope of %s\n\n- code: %s\n- goal: a goal\n%s" % (code, code, scope),
                                     encoding="utf-8")
    rows = projects.load(home) if (home.shared / "projects.tsv").exists() else []
    projects._save(home, rows + [projects.Project(code, "project", fixtures.CUSTOMER_CODE, "tcp", str(folder),
                                                  projects.memory_key(folder), "active", "2026-11-02")])


def draft(home, code: str, day: str, subjects: str) -> None:
    ledger.add("other", "%s: 2 commit(s): %s" % (code, subjects), project=code, customer=fixtures.CUSTOMER_CODE,
               outcome=career.DRAFT_OUTCOME, day=day, p=home)


@pytest.fixture
def answered(home):
    project(home, DRAFTED, None)
    draft(home, DRAFTED, "2026-11-20", "STATE: shorter Next line; OPEN: two items")
    project(home, STATED, "Status: PoC done, the backup design for two sites was handed over and accepted.")
    draft(home, STATED, "2026-11-21", "Mail: the backup design")
    ledger.add("other", "Started %s (%s): a backup design" % (STATED, STATED), project=STATED,
               customer=fixtures.CUSTOMER_CODE, day="2026-11-19", p=home)
    project(home, SCOPED, "Status: The project has started.", "- sector: public sector\n- size class: 1000 or more "
                                                              "employees\n")
    ledger.add("proof", "Built a VPN proof with a dual stack gateway", project=SCOPED, customer=fixtures.CUSTOMER_CODE,
               tags=["vpn", "security"], day="2026-11-24", p=home)
    draft(home, SCOPED, "2026-11-25", "STATE: proof done")
    ledger.add("other", "Parked %s: waits on the customer" % PLAIN, project=PLAIN, day="2026-11-26", p=home)
    ledger.add("tooling", "Fixed the import step in 1efa06f for F-ABCD", tags=["api"], day="2026-11-27", p=home)
    ledger.add("training", "Gave a workshop on IAM and KMS to five colleagues", tags=["iam", "kms"],
               day="2026-11-28", p=home)
    return home


def feed_text(home, **kw) -> str:
    return career.feed(home, day=DAY, repo=None, **kw).path.read_text(encoding="utf-8")


def test_a_claim_is_the_status_line_or_a_hand_written_entry_and_never_commit_subjects(answered):
    text = feed_text(answered)
    recs = records(text)
    claims = [dict(f)["claim"] for f in recs.values()]
    assert "commit(s)" not in text and "shorter Next line" not in text and "Mail: the backup design" not in text
    assert not [c for c in claims if c.lower().startswith(("started", "parked", "deleted", "closed"))]
    _, stated = by_claim(recs, "backup design for two sites")
    assert stated["claim"] == "PoC done, the backup design for two sites was handed over and accepted."
    assert stated["note"] == "none" and stated["status"] == "PoC"
    _, scoped = by_claim(recs, "VPN proof")
    assert scoped["claim"] == "Built a VPN proof with a dual stack gateway"
    assert len(recs) == 3            # the drafted project and the parked one have no claim and are left out


def test_sector_and_size_come_from_the_project_and_are_left_out_when_not_recorded(answered):
    text = feed_text(answered)
    recs = records(text)
    stated_id, stated = by_claim(recs, "backup design for two sites")
    scoped_id, scoped = by_claim(recs, "VPN proof")
    _, training = by_claim(recs, "workshop")
    assert scoped["sector"] == "public sector" and scoped["size"] == "1000 or more employees"
    assert "sector" not in stated and "size" not in stated
    assert "sector" not in training and "size" not in training
    assert "not recorded" not in "\n".join(v for f in recs.values() for _, v in f)
    needs = text.split("## Needs the owner\n", 1)[1].split("\n## ev-", 1)[0]
    assert needs.strip() == "- sector and size class not recorded: %s" % stated_id
    assert scoped_id not in needs and text.count("## Needs the owner") == 1


def test_only_customer_and_partner_records_keep_ask_and_internal_ones_have_no_engagement_target(answered):
    recs = records(feed_text(answered))
    for fields in recs.values():
        d = dict(fields)
        if d["scope"] in ("customer", "partner"):
            assert d["verify"] == "ask"
        else:
            assert d["verify"] != "ask" and d["verify"].startswith("awb ledger list --from ")
    _, training = by_claim(recs, "workshop")
    assert training["target"] == "1" and training["scope"] == "internal"
    _, scoped = by_claim(recs, "VPN proof")
    assert scoped["target"] == "4"


def git(repo, *args, day="2026-12-02T10:00:00Z"):
    env = {"GIT_AUTHOR_DATE": day, "GIT_COMMITTER_DATE": day, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x.invalid", "PATH": "/usr/bin:/bin", "HOME": str(repo)}
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    (r / "tests").mkdir(parents=True)
    git(r, "init", "-q", "-b", "main")
    (r / "tests" / "test_a.py").write_text("def test_one():\n    pass\n\n\nasync def test_two():\n    pass\n")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "last week", day="2026-11-25T10:00:00Z")
    git(r, "checkout", "-q", "-b", "side")
    (r / "tests" / "test_b.py").write_text("    def test_three(self):\n        pass\n")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "side work")
    git(r, "checkout", "-q", "main")
    (r / "README.md").write_text("x\n")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "main work")
    git(r, "merge", "-q", "--no-ff", "-m", "Merge branch 'side'", "side")
    return r


def test_the_tool_is_one_record_a_week_with_commits_merged_tasks_and_tests_each_with_its_command(answered, repo):
    """Replaces test_the_build_queue_gives_one_record_with_done_and_not_done_apart (the career project's answer of
    2026-12-05, point 4): the build work is one record a week from the git history; the build queue record and the
    tool's step-by-step ledger lines are gone."""
    text = career.feed(answered, day=DAY, repo=repo).path.read_text(encoding="utf-8")
    recs = records(text)
    assert "import step" not in text and "a commit" not in text
    tools = [dict(f) for f in recs.values() if dict(f)["scope"] == "tool"]
    assert len(tools) == 1
    week = tools[0]
    assert week["numbers"] == "commits 2; tasks merged 1; test definitions 3"
    assert week["period"] == "2026-11-30 to 2026-12-04" and "2026-W49" in week["claim"]
    assert week["target"] == "none" and week["verify"] != "ask" and "sector" not in week
    window = "--since=2026-11-30T00:00:00Z --until=2026-12-06T23:59:59Z HEAD"
    assert "git rev-list --count --no-merges %s, expected 2" % window in week["verify"]
    assert "git rev-list --count --merges %s, expected 1" % window in week["verify"]
    assert week["verify"].endswith("| wc -l, expected 3")
    assert "commits: commits of the week that are not merges (git rev-list" in week["counted-by"]
    for check in week["verify"].split(": ", 1)[1].split("; "):
        command, expected = check.rsplit(", expected ", 1)
        out = subprocess.run(command, shell=True, cwd=repo, capture_output=True, text=True, check=True).stdout
        assert out.strip() == expected, command

    later = records(career.feed(answered, day=date(2026, 12, 11), repo=repo).path.read_text(encoding="utf-8"))
    weeks = [dict(f) for f in later.values() if dict(f)["scope"] == "tool"]
    assert len(weeks) == 1 and weeks[0]["id"] != week["id"] and weeks[0]["numbers"].startswith("commits 0; ")


def test_ids_hashes_packages_and_the_vendor_become_words_and_another_customers_material_never_leaves(home):
    vendor = VENDOR
    ledger.add("inquiry", "Checked %s in KB-QW2E and F-ABCD.2 after 9be38ec, B-115 and note 2026-12-05-tcp-qg4v-1.md "
                          "with python-docx" % vendor, day="2026-11-20", p=home)
    ledger.add("inquiry", "Found that a file carried another customer's code", day="2026-11-21", p=home)
    ledger.add("inquiry", "Answered a storage question", outcome="the copy held the material of a different customer",
               day="2026-11-22", p=home)
    text = feed_text(home)
    for left in (vendor, "KB-QW2E", "F-ABCD", "9be38ec", "B-115", "qg4v", "python-docx", "another customer",
                 "different customer"):
        assert left not in text, left
    recs = records(text)
    _, checked = by_claim(recs, "Checked the vendor")
    assert checked["claim"] == "Checked the vendor in a fact and a file after a commit, a task and note a note with a " \
                               "package"
    _, storage = by_claim(recs, "storage question")
    assert storage["note"] == "none"
    assert len(recs) == 2




@pytest.mark.parametrize("text, cls", [
    ("the %s SDK" % VENDOR, "vendor"), ("see KB-QW2E", "internal-id"), ("file F-ABCD", "internal-id"),
    ("note-20261205T101010Z-0a1b2c3d.json", "internal-id"), ("task C-524", "internal-id"),
    ("fixed in 1efa06f", "commit"), ("needs huaweicloudsdkcore", "package"), ("pinned requests==2.31", "package"),
    ("a file carried another customer's code", "other-material")])
def test_the_exit_check_stops_the_file_on_each_class_and_names_it(home, text, cls):
    with pytest.raises(career.FeedStopped) as err:
        career.exit_check([("record ev-001", "claim", text)], ledger.register_path(home))
    assert cls in str(err.value) and "record ev-001, field claim" in str(err.value)
    assert text not in str(err.value)


@pytest.mark.parametrize("text", ["TLS 1.3 on ECS with 2665 facts", "an S3 bucket and ISO 27001",
                                  "the customer's own backup", "a deadbeef value"])
def test_the_exit_check_lets_plain_work_lines_pass(home, text):
    career.exit_check([("record ev-001", "claim", text)], ledger.register_path(home))


def test_the_dry_run_writes_nothing_and_prints_the_counts(answered, capsys, monkeypatch):
    feed_text(answered)
    state = (answered.shared / "career-state.json").read_text(encoding="utf-8")
    files = sorted((answered.shared / "career-feed").iterdir())
    monkeypatch.setattr(career, "today", lambda: date(2026, 12, 11))
    monkeypatch.setattr(career, "REPO_ROOT", None)
    code = cli.main(["career", "feed", "--dry-run"])
    stdout, stderr = capsys.readouterr()
    assert code == 0, stderr
    assert stdout.strip() == ("career: dry run, nothing written: records 3, usable 2, empty sectors 1, verify ask 2, "
                              "1 lines of changes")
    assert (answered.shared / "career-state.json").read_text(encoding="utf-8") == state
    assert sorted((answered.shared / "career-feed").iterdir()) == files
    res = career.feed(answered, day=DAY, repo=None, dry=True)
    assert res.path is None and res.counts == {"records": 3, "usable": 2, "empty sectors": 1, "verify ask": 2}


def test_the_draft_outcome_is_the_one_the_stop_hook_writes():
    assert career.DRAFT_OUTCOME == hooks.DRAFT_OUTCOME
    assert json.dumps(career.counts([])) == '{"records": 0, "usable": 0, "empty sectors": 0, "verify ask": 0}'
