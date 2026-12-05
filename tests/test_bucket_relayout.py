"""The one layout of both buckets (the owner's yes of 2026-12-05, docs/bucket-layout.md): the names of
awb/bucket_layout.py and the move of tools/bucket_relayout.py (awb/relayout.py) against the local OBS stand-in."""
from __future__ import annotations

import datetime as dt
import hashlib

import pytest

from awb import bucket_layout as layout
from awb import relayout
from tests.obs_fake import FakeOBS

CODE = "tcp-q7m4"
OTHER = "tcp-b3np"


# --------------------------------------------------------------------------- names


def test_a_name_is_lowercase_words_joined_by_hyphens_with_its_extension():
    assert layout.layout_name("Load Balancer (final).MD") == "load-balancer-final.md"
    assert layout.layout_name("Übergabe_Größe.docx", "de") == "uebergabe-groesse-de.docx"
    assert layout.layout_name("notes-ru.txt", "ru") == "notes-ru.txt"           # the suffix once
    assert layout.layout_name("readme.md", "en") == "readme.md"                 # English carries none
    assert layout.layout_name("---.pdf") == "file.pdf"


def test_the_stamp_is_german_time_not_utc():
    winter = dt.datetime(2026, 12, 5, 17, 15, tzinfo=dt.timezone.utc)
    summer = dt.datetime(2026, 7, 1, 10, 0, tzinfo=dt.timezone.utc)
    assert layout.stamp(winter) == "2026-12-05-1815"
    assert layout.stamp(summer) == "2026-07-01-1200"
    assert layout.stamped("migration-plan-de.md", winter) == "migration-plan-de-2026-12-05-1815.md"


def test_a_result_is_the_top_of_the_folder_or_old_out_and_never_in():
    folder = layout.folder_of("2026-12", CODE)
    assert layout.is_result(folder, folder + "offer-de.md")
    assert layout.is_result(folder, folder + "out/offer.md")
    for key in (folder + "in/brief.pdf", folder + "_archive/x/offer.md", folder + "in/.keep", folder + "out/.keep",
                folder + "INDEX.md", folder, "2026-11/%s/offer.md" % CODE):
        assert not layout.is_result(folder, key), key


def test_both_inboxes_are_read():
    assert layout.inbox_rel("shared/inbox/CUST-Q7M4/a.pdf") == "CUST-Q7M4/a.pdf"
    assert layout.inbox_rel("inbox/a.pdf") == "a.pdf"
    assert layout.inbox_rel("2026-12/%s/in/a.pdf" % CODE) is None


# --------------------------------------------------------------------------- the plan


def _row(key, size=3, etag="e", modified="2026-12-03T17:41:00.000Z"):
    return (key, size, etag, modified)


def test_the_lab_plan_flattens_puts_into_the_month_folder_and_stamps_a_second_issue():
    lab = [_row("%s/from-session/2026-11-11/intro/%s-intro-de-1210.md" % (CODE, CODE)),
           _row("%s/from-session/2026-11-11/intro/%s-intro-de-1210.html" % (CODE, CODE)),
           _row("%s/from-session/2026-11-12/intro/%s-intro-de-0611.md" % (CODE, CODE)),
           _row("%s/from-session/2026-12-04/plan/%s-plan-en-0930.md" % (CODE, CODE)),
           _row("%s/from-session/2026-12-04/guide/%s-guide-veeam-setup.md" % (CODE, CODE)),
           _row("%s/from-session/2026-10-01/put-0123456789ab.md" % CODE),
           _row("%s/from-session/2026-10-02/Key Vault.md" % CODE),
           _row("%s/from-session/INDEX.md" % CODE),
           _row("%s/in/brief.md" % CODE),
           _row("inbox/vendor.iso"), _row("images/meraki/disk.qcow2"), _row("stray.txt")]
    plan = relayout.make_plan(lab, [], {CODE: "2026-11"})
    got = {m.old: m.new for m in plan.moves}
    f = "2026-11/%s/" % CODE
    assert got["%s/from-session/2026-11-11/intro/%s-intro-de-1210.md" % (CODE, CODE)] == f + "intro-de.md"
    assert got["%s/from-session/2026-11-11/intro/%s-intro-de-1210.html" % (CODE, CODE)] == f + "intro-de.html"
    # the second issue: the key's own minute, UTC before 2026-12-02, written in German time
    assert got["%s/from-session/2026-11-12/intro/%s-intro-de-0611.md" % (CODE, CODE)] == \
        f + "intro-de-2026-11-12-0711.md"
    assert got["%s/from-session/2026-12-04/plan/%s-plan-en-0930.md" % (CODE, CODE)] == f + "plan.md"
    assert got["%s/from-session/2026-12-04/guide/%s-guide-veeam-setup.md" % (CODE, CODE)] == f + "veeam-setup.md"
    assert got["%s/from-session/2026-10-01/put-0123456789ab.md" % CODE] == f + "put-0123456789ab.md"
    assert got["%s/from-session/2026-10-02/Key Vault.md" % CODE] == f + "key-vault.md"
    assert got["%s/in/brief.md" % CODE] == f + "in/brief.md"
    assert got["inbox/vendor.iso"] == "shared/inbox/vendor.iso"
    assert got["images/meraki/disk.qcow2"] == "shared/images/meraki/disk.qcow2"
    assert plan.indexes == [(CODE, "%s/from-session/INDEX.md" % CODE, f + "INDEX.md")]
    assert "stray.txt" not in got and plan.left[relayout.LAB_BUCKET] == 1
    assert len(set(got.values())) == len(got), "no two keys meet"


def test_the_month_comes_from_the_register_then_the_owner_folder_then_the_oldest_put():
    lab = [_row("%s/from-session/2026-10-05/a.md" % CODE), _row("%s/from-session/2026-11-01/b.md" % OTHER)]
    owner = [_row("2026-09/%s/in/.keep" % OTHER)]
    assert relayout.lab_months(lab, owner, {CODE: "2026-08"}) == {CODE: "2026-08", OTHER: "2026-09"}
    assert relayout.lab_months(lab, [], {}) == {CODE: "2026-10", OTHER: "2026-11"}


def test_the_owner_plan_moves_out_up_drops_its_marks_and_leaves_in_and_the_rest():
    f = "2026-10/%s/" % CODE
    owner = [_row(f + "out/"), _row(f + "out/.keep"), _row(f + "out/offer.md"), _row(f + "offer.md"),
             _row(f + "in/brief.pdf"), _row(f + "in/.keep"), _row(f + "_archive/20261101-100000/old.md"),
             _row("inbox/CUST-Q7M4/a.pdf"), _row("reports/projects.csv"), _row("datasets/tcp-facts/LATEST")]
    plan = relayout.plan_owner(owner)
    got = {m.old: m.new for m in plan.moves}
    assert got[f + "out/"] is None and got[f + "out/.keep"] is None
    assert got[f + "out/offer.md"] == f + "offer-2026-12-03-1841.md"          # the name is taken: the stamp
    assert got["inbox/CUST-Q7M4/a.pdf"] == "shared/inbox/CUST-Q7M4/a.pdf"
    assert not any(k.startswith(f + "in/") or "_archive" in k or k.startswith(("reports", "datasets"))
                   for k in got)
    assert plan.left[relayout.OWNER_BUCKET] == 6


def test_an_index_keeps_its_rows_and_fetched_marks_with_the_new_keys():
    old = "%s/from-session/2026-11-11/intro/%s-intro-de-1210.md" % (CODE, CODE)
    text = ("| date | time | key | kind | lang | size | review | fetched |\n|---|\n"
            "| 2026-11-11 | 12:10 | %s | intro | de | 3 | none | 2026-11-20 |\n" % old)
    out = relayout.rewrite_index(text, {old: "2026-11/%s/intro-de.md" % CODE})
    assert "| 2026-11/%s/intro-de.md | intro | de | 3 | none | 2026-11-20 |" % CODE in out and old not in out


# --------------------------------------------------------------------------- the run


@pytest.fixture
def lab_fake():
    with FakeOBS(relayout.LAB_BUCKET) as f:
        yield f


def test_the_run_copies_verifies_maps_and_only_then_deletes(lab_fake, tmp_path):
    put = "%s/from-session/2026-12-04/plan/%s-plan-en-0930.md" % (CODE, CODE)
    index = "%s/from-session/INDEX.md" % CODE
    lab_fake.objects[put] = b"plan\n"
    lab_fake.objects[index] = ("| date | time | key | kind | lang | size | review | fetched |\n|---|\n"
                               "| 2026-12-04 | 09:30 | %s | plan | en | 5 | none | no |\n" % put).encode()
    c = lab_fake.client()
    plan = relayout.make_plan(relayout._listing(c), [], {CODE: "2026-12"})
    lines = []
    r = relayout.run({relayout.LAB_BUCKET: c}, plan, tmp_path, say=lines.append)
    new = "2026-12/%s/plan.md" % CODE
    assert r == {"moved": 1, "indexes": 1, "deleted": 2, "failed": 0}
    assert lab_fake.objects[new] == b"plan\n" and put not in lab_fake.objects and index not in lab_fake.objects
    assert new.encode() in lab_fake.objects["2026-12/%s/INDEX.md" % CODE]
    mapping = list(tmp_path.glob("mapping-*.tsv"))
    assert len(mapping) == 1 and "%s\t%s" % (put, new) in mapping[0].read_text()


def test_a_copy_that_differs_keeps_its_source(lab_fake, tmp_path, monkeypatch):
    put = "%s/from-session/2026-12-04/plan/%s-plan-en-0930.md" % (CODE, CODE)
    lab_fake.objects[put] = b"plan\n"
    c = lab_fake.client()
    plan = relayout.make_plan(relayout._listing(c), [], {CODE: "2026-12"})
    monkeypatch.setattr(type(c), "copy", lambda self, source, target: self.put_bytes(target, b"x"))
    r = relayout.run({relayout.LAB_BUCKET: c}, plan, tmp_path, say=lambda line: None)
    assert r["failed"] == 1 and r["deleted"] == 0 and lab_fake.objects[put] == b"plan\n"


def test_a_dry_run_changes_nothing_and_a_refused_bucket_stops_with_its_name(lab_fake, monkeypatch, capsys):
    lab_fake.objects["%s/from-session/2026-12-04/plan/%s-plan-en-0930.md" % (CODE, CODE)] = b"plan\n"
    before = dict(lab_fake.objects)
    with FakeOBS(relayout.OWNER_BUCKET) as owner:
        clients = {relayout.LAB_BUCKET: lab_fake.client(), relayout.OWNER_BUCKET: owner.client()}
        monkeypatch.setattr(relayout.obs, "keys_from_reference", lambda ref: lab_fake.keys())
        monkeypatch.setattr(relayout.obs, "Client", lambda bucket, keys: clients[bucket])
        monkeypatch.setattr(relayout, "registered_months", lambda: {CODE: "2026-12"})
        assert relayout.main(["--dry-run"]) == 0
        out = capsys.readouterr().out
        assert "-> 2026-12/%s/plan.md" % CODE in out and "dry run: nothing changed" in out
        assert "awb-lab-eu-de: 1 objects, 1 to move" in out
        assert lab_fake.objects == before
        owner.sk = "another-secret"                     # the owner bucket refuses the pair
        assert relayout.main(["--dry-run"]) == 2
        assert "the bucket awb refuses the lab key pair" in capsys.readouterr().err


def test_a_multipart_source_is_checked_by_size_and_samples_never_by_its_etag(lab_fake, tmp_path, monkeypatch):
    """2026-12-05: a qcow2 and an ISO uploaded in parts failed the move, their etag "<md5>-<N>" can never be the plain
    md5 of the copy. Size and three ranged samples decide; a copy that differs inside fails and keeps its source."""
    monkeypatch.setattr(relayout, "SAMPLE", 4)
    good, bad = "images/a.qcow2", "inbox/b.iso"
    for key in (good, bad):
        lab_fake.objects[key] = bytes(range(64))
        lab_fake.etags[key] = hashlib.md5(b"three parts").hexdigest() + "-3"
    c = lab_fake.client()
    plan = relayout.make_plan(relayout._listing(c), [], {})
    assert {m.old: m.etag for m in plan.moves}[good].endswith("-3")
    real_copy = type(c).copy

    def copy(self, source, target):
        real_copy(self, source, target)
        if source == bad:                                   # the same size, one byte changed in the middle
            data = bytearray(lab_fake.objects[target])
            data[32] ^= 0xFF
            lab_fake.objects[target] = bytes(data)

    monkeypatch.setattr(type(c), "copy", copy)
    lines = []
    r = relayout.run({relayout.LAB_BUCKET: c}, plan, tmp_path, say=lines.append)
    assert r["moved"] == 1 and r["failed"] == 1 and r["deleted"] == 1
    assert "shared/" + good in lab_fake.objects and good not in lab_fake.objects
    assert lab_fake.objects[bad] == bytes(range(64)), "the source of a differing copy stays"
    assert any(("not moved (RelayoutError): " + bad) in line for line in lines)
    assert relayout.is_multipart('"abc-12"') and not relayout.is_multipart("0123456789abcdef")


def test_a_ranged_read_gives_exactly_the_bytes_asked(lab_fake):
    lab_fake.objects["k"] = b"0123456789"
    c = lab_fake.client()
    assert c.read_range("k", 3, 4) == b"3456"
    with pytest.raises(relayout.obs.OBSError):
        c.read_range("k", 8, 4)                             # past the end: fewer bytes than asked
