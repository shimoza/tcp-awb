"""An answer about the platform never misses a release note that is newer than the fact it rests on (blind exam of
2026-12-23): `awb kb find|show|add|amend`, `awb service check`, `awb migrate map` and `awb mirror status` read the
notes of `awb mirror rn`. Small invented notes in a temporary mirror, nothing touches the network."""
from __future__ import annotations

import datetime
import json
from decimal import Decimal
from pathlib import Path

import pytest

from awb import cli, kb, projects, rulesync
from awb.tcp import migrate, mirror, relnotes
from tests.test_seal import SETUP, USER, VERIFY, commands, dropin_lines, fakebin, run_script  # noqa: F401

SITE = "https://www.t-cloud-public.com/en/support/release-notes/"
TODAY = datetime.date.today()
ROOT = Path(__file__).resolve().parent.parent


def day(ago: int) -> str:
    return (TODAY - datetime.timedelta(days=ago)).isoformat()


NOTES = [
    (day(6), "er-ipv6", "IPv6 Support for Enterprise Router", "Enterprise Router now takes IPv6 routes in EU-DE.",
     ["Enterprise Router"], ["Announcements"]),
    (day(7), "patches", "Monthly image security patches available", "New images for the router team with IPv6.",
     ["Image Management Service", "Enterprise Router"], ["Announcements"]),
    (day(8), "nodes", "Worker node images update BM#6", "IPv6 fixes in the worker node images.",
     ["Cloud Container Engine", "Enterprise Router"], ["Announcements"]),
    (day(16), "dc-ipv6", "IPv6 für Direct Connect", "Direct Connect carries IPv6.", ["Direct Connect"],
     ["Announcements"]),
    ("2025-01-23", "ecs-18", "ECS - General purpose 1:8 End-of-Life", "The s2 and s3 General Purpose flavors with a "
     "1:8 ratio will reach End-of-Life (EOL) on June 30, 2025, in EU-DE and EU-NL.", ["Elastic Cloud Server"],
     ["Retirements"]),
    ("2025-07-08", "ecs-e6", "ECS End-of-Life (EOL) e6 flavors in EU-DE", "The ECS e6 flavors in EU-DE will be "
     "End-of-Life (EOL) on 15th July 2025.", ["Elastic Cloud Server"], ["Retirements"]),
    ("2026-05-06", "ecs-c3", "ECS c3/c3n End-of-Sale (EOS) on 12/31/2099", "The compute families c3 and c3n will reach "
     "their End-of-Sale (EOS) in all regions on 31st December 2099.", ["Elastic Cloud Server"], ["Retirements"]),
    ("2025-08-01", "ecs-s7n", "ECS s7n launched in AZ-1", "The general purpose s7n family is now available in AZ-1.",
     ["Elastic Cloud Server"], ["Retirements"]),
    ("2025-02-14", "vbs", "Volume Backup Service - End of Life on 01.08.25", "The VBS service will be shut down on "
     "August 1, 2025.", ["Volume Backup Service"], ["Retirements"]),
]


def write_mirror(base: Path, notes=NOTES, last_run: str | None = None) -> Path:
    folder = base / mirror.RN
    (folder / "notes").mkdir(parents=True, exist_ok=True)
    index = {}
    for date, slug, title, text, services, types in notes:
        nid = "%s-%s" % (date, slug)
        (folder / "notes" / (nid + ".json")).write_text(json.dumps(
            {"id": nid, "date": date, "title": title, "text": text, "link": SITE + slug, "services": services,
             "types": types}), encoding="utf-8")
        index[nid] = {"date": date, "title": title, "services": services, "file": "notes/%s.json" % nid,
                      "seen": date + "T17:00:00Z"}
    (folder / "INDEX.json").write_text(json.dumps({"complete": True, "last_run": last_run or mirror._now(),
                                                   "notes": index}), encoding="utf-8")
    return base


@pytest.fixture
def notes(home, tmp_path, monkeypatch):
    base = tmp_path / "mirrors"
    monkeypatch.setenv("AWB_MIRRORS", str(base))
    return write_mirror(base)


def fact(statement, tag="er", checked=None, **kw):
    args = dict(scope="tcp", tags=[tag], grade="docs", cls="api", source="docs mirror, user guide",
                checked=checked or day(30))
    args.update(kw)
    return kb.add(statement, **args)


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


# --------------------------------------------------------------------------- 1: under a fact


def test_find_and_show_name_a_newer_note_on_the_subject_of_the_fact(notes, capsys):
    e = fact("The attachment field of the enterprise router for IPv6 is reserved")
    fact("An enterprise router belongs to one account", force_new=True)
    code, out, _ = run(capsys, "kb", "find", "router", "attachment", "IPv6")
    assert code == 0
    lines = out.splitlines()
    at = next(i for i, x in enumerate(lines) if x.startswith(e.id))
    assert lines[at + 1].strip() == ("newer release note %s: IPv6 Support for Enterprise Router (EU-DE) %ser-ipv6"
                                     % (day(6), SITE))
    assert out.count("newer release note") == 1       # not under the fact on accounts, no monthly image update
    code, out, _ = run(capsys, "kb", "show", e.id)
    assert out.count("newer release note") == 1 and "IPv6 Support for Enterprise Router" in out


def test_a_fact_checked_after_the_note_says_nothing(notes, capsys):
    e = fact("The attachment field of the enterprise router for IPv6 is reserved", checked=day(1), grade="live",
             source="live call, eu-de")
    assert "newer release note" not in run(capsys, "kb", "show", e.id)[1]


def test_a_page_read_again_after_the_note_is_as_old_as_the_state_it_names(notes, capsys):
    e = fact("The attachment field of the enterprise router for IPv6 is reserved", checked=day(0),
             source="https://docs.example.com/er.html (docs mirror of %s: er.rst)" % day(18))
    assert "newer release note" in run(capsys, "kb", "show", e.id)[1]
    assert relnotes.carried(e) == day(18)


def test_a_fact_amended_with_the_note_as_source_no_longer_warns(notes, capsys):
    e = fact("The attachment field of the enterprise router for IPv6 is reserved")
    kb.amend(e.id, "An enterprise router takes IPv6 routes", source=SITE + "er-ipv6")
    assert "newer release note" not in run(capsys, "kb", "show", e.id)[1]


def test_at_most_three_newest_first_and_a_note_is_written_out_once(home, tmp_path, monkeypatch, capsys):
    base = tmp_path / "mirrors"
    monkeypatch.setenv("AWB_MIRRORS", str(base))
    write_mirror(base, [(day(n), "m%d" % n, "Multicast step %d for Enterprise Router" % n, "Multicast.",
                         ["Enterprise Router"], ["Announcements"]) for n in (5, 9, 2, 7)])
    e = fact("An enterprise router drops multicast packets")
    out = run(capsys, "kb", "show", e.id)[1]
    assert [x.split()[3].rstrip(":") for x in out.splitlines() if "newer release note" in x] == [day(2), day(5), day(7)]
    fact("Multicast groups of an enterprise router are listed in the console", force_new=True)
    out = run(capsys, "kb", "find", "router", "multicast", "groups")[1]
    under = out.split("release notes (")[0]
    assert under.count(SITE) == 3 and under.count("named above") == 1


def test_a_new_version_touches_a_fact_on_the_versions_before_it(home, tmp_path, monkeypatch):
    base = write_mirror(tmp_path / "mirrors", [(day(3), "cce-136", "Release of CCE/CCE Turbo v1.36", "A new release.",
                                                ["Cloud Container Engine"], ["Announcements"])])
    e = fact("The newest version of a CCE cluster is v1.35", tag="cce")
    other = fact("A CCE cluster of v1.35 pulls an image through the NAT gateway", tag="cce")
    assert [n.title for n in relnotes.newer(e, relnotes.load(base))] == ["Release of CCE/CCE Turbo v1.36"]
    assert relnotes.newer(other, relnotes.load(base)) == []


def test_a_fact_of_another_scope_and_a_missing_mirror_say_nothing(notes, capsys, monkeypatch, tmp_path):
    e = fact("An enterprise router has no IPv6", scope="hcs", tried=["call one", "page two"])
    assert "release note" not in run(capsys, "kb", "show", e.id)[1]
    f = fact("The attachment field of the enterprise router for IPv6 is reserved")
    monkeypatch.setenv("AWB_MIRRORS", str(tmp_path / "nothing"))
    for argv in (("kb", "show", f.id), ("kb", "find", "router", "IPv6"), ("service", "check", "ER")):
        code, out, err = run(capsys, *argv)
        assert code == 0 and "release note" not in out + err


def test_broken_notes_are_left_out(notes, capsys):
    folder = notes / mirror.RN
    (folder / "notes" / ("%s-er-ipv6.json" % day(6))).write_text("{", encoding="utf-8")
    e = fact("The attachment field of the enterprise router for IPv6 is reserved")
    assert run(capsys, "kb", "show", e.id)[0] == 0
    (folder / "INDEX.json").write_text("[1]", encoding="utf-8")
    code, out, err = run(capsys, "kb", "find", "router")
    assert code == 0 and "release note" not in out + err


# --------------------------------------------------------------------------- 2: the notes themselves


def block(out: str) -> list[str]:
    head = "release notes (announcements of TCP, not checked facts):"
    assert head in out.splitlines()
    return out.split(head + "\n")[1].splitlines()


def test_find_searches_the_notes_in_a_block_of_their_own(notes, capsys):
    code, out, _ = run(capsys, "kb", "find", "does", "Direct", "Connect", "support", "IPv6")
    assert code == 0 and "no entry matches" in out
    assert block(out) == ["  %s  IPv6 für Direct Connect  %sdc-ipv6" % (day(16), SITE)]
    assert "IPv6 Support for Enterprise Router" in block(run(capsys, "kb", "find", "ER IPv6")[1])[0]
    assert "release notes (" not in run(capsys, "kb", "find", "--scope", "hcs", "ER IPv6")[1]


def test_an_end_of_life_comes_first_when_the_question_names_a_flavor_or_the_service(notes, capsys):
    for question in ("can I order s3.large.8 in eu-nl", "s3 flavor with 1:8"):
        assert block(run(capsys, "kb", "find", question)[1])[0].startswith(
            "  2025-01-23  END OF LIFE 2025-06-30: ECS - General purpose 1:8 End-of-Life (EU-DE, EU-NL)  " + SITE)
    assert "2025-01-23" not in run(capsys, "kb", "find", "s3.large.2")[1]
    assert "END OF LIFE 2025-08-01" in block(run(capsys, "kb", "find", "backup policy with VBS")[1])[0]


# --------------------------------------------------------------------------- 3: what is no longer sold


def test_the_end_of_a_flavor_comes_from_the_note(notes):
    rn = relnotes.load()
    end = relnotes.flavor_end("s3.medium.8", rn)
    assert (end.kind, end.date, end.note.date, end.regions) == ("end of life", "2025-06-30", "2025-01-23",
                                                                ("EU-DE", "EU-NL"))
    assert relnotes.flavor_end("s3.medium.4", rn) is None and relnotes.flavor_end("s7n.large.2", rn) is None
    assert relnotes.flavor_end("e6.large.8", rn, region="eu-nl") is None
    assert relnotes.flavor_end("e6.large.8", rn, region="eu-de").date == "2025-07-15"
    assert relnotes.flavor_end("c3n.large.2", rn).kind == "end of sale"


@pytest.mark.parametrize("text,date", [
    ("on 12/31/2026", "2026-12-31"), ("on 01.08.25", "2025-08-01"), ("on 1st of June 2026", "2026-06-01"),
    ("from July 1st, 2025", "2025-07-01"), ("on 31st December 2026", "2026-12-31"), ("to 30/11/2025", "2025-11-30"),
    ("soon", "")])
def test_the_dates_as_the_notes_write_them(text, date):
    assert relnotes.first_date(text) == date


def test_service_check_names_the_end_with_its_date(notes, capsys):
    code, out, _ = run(capsys, "service", "check", "s3.large.8")
    assert code == 1
    assert "s3.large.8: end of life 2025-06-30" in out and "release note of 2025-01-23" in out
    code, out, _ = run(capsys, "service", "check", "c3.large.2")
    assert code == 0 and "end of sale 2099-12-31" in out
    code, out, _ = run(capsys, "service", "check", "Volume Backup Service")
    assert code == 1 and "END OF LIFE 2025-08-01" in out
    assert "END OF" not in run(capsys, "service", "check", "Enterprise Router")[1]


def flavor(name, vcpu, ram, payg):
    return migrate.Flavor(name, "ecs", Decimal(vcpu), Decimal(ram), "cat", Decimal(payg), "T_" + name)


def test_migrate_map_never_proposes_an_ended_flavor_without_the_word(notes):
    inv = {"rows": [{"row": "R-1", "family": "B", "vcpu": "2", "memory_gib": "16", "size": "B2", "count": "1",
                     "notes": []}]}
    ends = relnotes.ends_for("eu-de")
    old, new = flavor("s3.large.8", 2, 16, "0.1"), flavor("s9.xlarge.4", 4, 16, "0.2")
    row = migrate.map_rows(inv, {"general": [old, new]}, ends)[0]
    assert row["flavor"] == "s9.xlarge.4"
    assert "s3.large.8 is nearer: end of life 2025-06-30 (release note of 2025-01-23)" in row["note"]
    row = migrate.map_rows(inv, {"general": [old]}, ends)[0]
    assert row["flavor"] == "s3.large.8" and row["status"] == migrate.FLAG
    assert "s3.large.8: end of life 2025-06-30 (release note of 2025-01-23)" in row["note"]
    # a flavor whose sale ends later stays the nearest one, with the word, and gives way to an equal one
    c3, c4 = flavor("c3.large.8", 2, 16, "0.1"), flavor("c4.large.8", 2, 16, "0.2")
    assert "end of sale 2099-12-31" in migrate.map_rows(inv, {"general": [c3, new]}, ends)[0]["note"]
    assert migrate.map_rows(inv, {"general": [c3, c4]}, ends)[0]["flavor"] == "c4.large.8"
    assert migrate.map_rows(inv, {"general": [old, new]})[0]["flavor"] == "s3.large.8"


# --------------------------------------------------------------------------- 4: the hint for the writer


def test_add_and_amend_of_a_negative_or_availability_name_the_newer_notes(notes, capsys):
    argv = ["kb", "add", "--scope", "tcp", "--tag", "er", "--grade", "docs", "--source", "user guide, read today"]
    tried = ["--tried", "user guide page", "--tried", "API reference page"]
    code, out, err = run(capsys, *argv, "--class", "api", *tried, "An enterprise router does not support IPv6")
    assert code == 0 and "added KB-" in out
    assert "look at the newer release notes" in err and SITE + "er-ipv6" in err and "patches" not in err
    kid = next(w for w in out.split() if w.startswith("KB-"))
    code, _, err = run(capsys, "kb", "amend", "--source", SITE + "er-ipv6", kid,
                       "An enterprise router does not support multicast")
    assert code == 0 and "release notes" not in err
    code, _, err = run(capsys, *argv, "--class", "availability", "--force-new", "Enterprise routers come in two sizes")
    assert code == 0 and "look at the newer release notes" in err
    code, _, err = run(capsys, *argv, "--class", "stable", "--force-new", "The console lists the routers by name")
    assert code == 0 and "release notes" not in err


# --------------------------------------------------------------------------- 5 and 6: the texts and the age


def test_the_skills_and_the_template_tell_to_read_the_notes():
    for name in ("tcp-facts", "review"):
        assert "release note" in (ROOT / "plugin" / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    text = projects._claude("tcp-q7m4", "project", projects.NO_CUSTOMER)
    assert text.count(projects.RELEASE_NOTE_RULE) == 1
    assert text.count("\n") <= projects.MAX_CLAUDE_LINES
    assert any("release note" in x for x in projects.ASK_LINES)


def test_the_sync_brings_the_line_to_an_older_project(tmp_path):
    text = projects._claude("tcp-q7m4", "project", projects.NO_CUSTOMER)
    (tmp_path / "CLAUDE.md").write_text(text.replace(" " + projects.RELEASE_NOTE_RULE, ""), encoding="utf-8")
    assert rulesync.sync_project(tmp_path) == ["CLAUDE.md"]
    assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8").count(projects.RELEASE_NOTE_RULE) == 1


def test_the_age_of_the_notes_shows_in_status_and_an_old_mirror_in_find(notes, capsys):
    assert ", read today" in run(capsys, "mirror", "status")[1]
    assert "days old" not in run(capsys, "kb", "find", "router")[1]
    write_mirror(notes, last_run=day(9) + "T00:00:00Z")
    assert ", read 9 days ago" in run(capsys, "mirror", "status")[1]
    assert "the release notes here are 9 days old: a newer note may be missing" in run(capsys, "kb", "find", "router")[1]


def test_the_notes_timer_runs_every_day_as_the_owner(fakebin):  # noqa: F811
    from awb import channels

    res = run_script(SETUP, ["--update", "--dry-run"], fakebin)
    assert res.returncode == 0, res.stderr
    unit = dropin_lines(res.stdout, "/etc/systemd/system/awb-mirror-notes.service")
    for want in ("Type=oneshot", "User=%s" % USER, "ExecStart=/usr/local/bin/awb mirror rn", "NoNewPrivileges=yes",
                 "Restart=on-failure"):
        assert want in unit, want
    timer = dropin_lines(res.stdout, "/etc/systemd/system/awb-mirror-notes.timer")
    assert [x for x in timer if x.startswith("OnCalendar=")] == ["OnCalendar=*-*-* 05:00:00 UTC"]
    assert "Persistent=true" in timer
    assert "+ systemctl enable --now awb-mirror-notes.timer" in commands(res.stdout)
    res = run_script(VERIFY, ["--dry-run"], fakebin)
    assert "CHECK the timer awb-mirror-notes.timer is enabled, fires every day 05:00 UTC and runs awb mirror rn as " \
        "the owner" in res.stdout.splitlines()
    assert channels.RHYTHMS["awb-mirror-notes"] == 24 * 60
