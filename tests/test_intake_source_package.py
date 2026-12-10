"""Source packages as a normal intake case (dev asks of 2026-12-10): the ZIP of a Terraform
repository with a .git folder, a nested tree, every kind of text source, a binary and a large lock file. Tool folders
are skipped before any limit counts, binaries are listed and not copied, every text member gets its own wiped copy
below <file id>/ with the folder tree of the package, the owner's terminal shows the progress, and a take that fails
leaves the file new so the next take runs it again.

Every name is an invented fixture name (tests/fixtures.py); the package is tests/source_package.py.
"""
from __future__ import annotations

import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from awb import intake, projects, rulesync
from awb.extract import archive, extract
from awb.tcp import keys_exchange, xchg
from tests import fixtures as fx
from tests import source_package as sp

GOAL = "move two app clusters to managed k8s"
TEXT_KINDS = (".tf", ".tfvars", ".hcl", ".md", ".yaml", ".yml", ".json", ".py", ".sh", ".ps1", ".txt", ".cfg",
              ".ini", ".toml", ".tpl", ".j2")


def _run(home, files, progress=None, redo=None):
    return intake.run(files, fx.CUSTOMER_CODE, home, progress=progress, redo=redo)


def _tree(home, fid: str, folder: str = fx.CUSTOMER_CODE) -> dict[str, str]:
    top = home.outbox / folder / fid
    return {str(f.relative_to(top)): f.read_text(encoding="utf-8") for f in sorted(top.rglob("*")) if f.is_file()}


NAMES = fx.PERSON_FORMS + fx.CUSTOMER_FORMS + [fx.SECOND_FIRST, fx.SECOND_LAST, fx.SECOND_COMPANY.split()[0]]
"""The invented person and company of the package: registered (they become codes) and unregistered (tokens)."""


def _no_name(text: str) -> bool:
    return all(form not in text for form in NAMES)


# --------------------------------------------------------------------------- the walk


def test_tool_folders_are_skipped_before_the_limit_counts_and_binaries_are_listed_not_unpacked(tmp_path,
                                                                                              monkeypatch):
    monkeypatch.setattr(archive, "MAX_MEMBERS", 70)
    path = sp.make_zip(tmp_path / "package.zip", 60)
    ex = extract(path)
    assert ex.state == "ok" and not ex.meta.get("incomplete"), ex.notes
    assert ex.meta["skipped"] == {".git": 42, ".terraform": 1, "__pycache__": 1, "node_modules": 1}
    assert ex.meta["listed_only"] == {"binary": 1, "lock file": 1}
    assert "tool folders skipped: .git 42 member(s), .terraform 1 member(s), __pycache__ 1 member(s), " \
           "node_modules 1 member(s)" in ex.notes
    members = [c.meta["member"] for c in ex.children]
    assert not any("/.git/" in m or "node_modules" in m for m in members)
    assert "repo/docs/diagram.png" in ex.text and "repo/docs/diagram.png" not in members
    assert "repo/package-lock.json" in ex.text and "repo/package-lock.json" not in members
    assert "repo/.terraform.lock.hcl" in members, "a small lock file is source"
    assert len(members) == 60 + 3
    assert ".git/objects" not in ex.detect_text


def test_the_limits_fit_a_repository_and_the_bomb_guard_still_stops(tmp_path, monkeypatch):
    assert archive.MAX_MEMBERS >= 10000 and archive.MAX_TOTAL_BYTES >= 256 * 1024 * 1024
    monkeypatch.setattr(archive, "MAX_TOTAL_BYTES", 2000)
    path = tmp_path / "bomb.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for i in range(5):
            zf.writestr("repo/f%d.tf" % i, "#" * 900)
    ex = extract(path)
    assert any("size limit" in n for n in ex.notes) and ex.meta["incomplete"]
    assert len(ex.children) == 2


def test_the_walk_reports_progress_of_the_outer_archive(tmp_path):
    seen = []
    with archive.walk_progress(lambda done, total: seen.append((done, total))):
        extract(sp.make_zip(tmp_path / "package.zip", 20))
    assert seen[0] == (0, len(sp.members(20))) and seen[-1] == (len(sp.members(20)),) * 2


# --------------------------------------------------------------------------- the intake


@pytest.fixture
def package_run(home, tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "PROGRESS_EVERY", 0.0)
    lines: list[str] = []
    res = _run(home, [sp.make_zip(tmp_path / "package.zip", 60)], progress=lines.append)
    (fid,) = res.states
    return res, fid, lines


def test_every_text_member_gets_its_own_wiped_copy_with_the_tree_kept(home, package_run):
    res, fid, _ = package_run
    tree = _tree(home, fid)
    assert res.trees == {fid: home.outbox / fx.CUSTOMER_CODE / fid}
    assert res.members["copied"] == len(tree) and not res.members["withheld"]
    for suffix in TEXT_KINDS:
        assert any(p.endswith(suffix) for p in tree), suffix
    assert "repo/modules/vpc/owner.tf" in tree and "repo/docs/CONTACTS.md" in tree
    assert "repo/.terraform.lock.hcl" in tree
    assert not any(".git" in p.split("/") or "node_modules" in p or p.endswith((".png", ".pyc")) for p in tree)
    assert "repo/package-lock.json" not in tree
    for text in tree.values():
        assert _no_name(text)
    owner = tree["repo/modules/vpc/owner.tf"]
    assert fx.CUSTOMER_CODE in owner and fx.PERSON_CODE in owner, "registered forms become their codes"
    assert ("[person" in owner or "[name" in owner) and "[company" in owner, "the unregistered ones become tokens"
    assert 'resource "opentelekomcloud_vpc_v1" "main" {\n  name = "main"\n  cidr = "10.0.0.0/16"\n}\n' in owner
    contacts = tree["repo/docs/CONTACTS.md"]
    assert fx.CUSTOMER_CODE in contacts and ("[person" in contacts or "[name" in contacts) and "[company" in contacts
    # a member without a name arrives byte for byte
    plain = sp.members(60)
    for rel in ("repo/modules/vpc/network/v0/main.tf", "repo/modules/rds/tunnel/v0/README.md"):
        assert tree[rel] == plain[rel].decode("utf-8"), rel


def test_the_markdown_copy_lists_the_members_and_the_skipped_folders_without_repeating_them(home, package_run):
    res, fid, _ = package_run
    (out,) = res.outputs
    text = out.read_text(encoding="utf-8")
    assert "## Member copies" in text and "repo/modules/vpc/owner.tf" in text
    assert "tool folders skipped: .git 42 member(s)" in text
    assert "listed, not copied: 1 binary, 1 lock file" in text
    assert "opentelekomcloud_vpc_v1" not in text, "the body of a member copy is not repeated"
    assert _no_name(text)
    report = res.public_report.read_text(encoding="utf-8")
    assert "tool folders skipped: .git 42 member(s)" in report


def test_the_progress_names_stage_and_members_and_never_a_name(home, package_run):
    _, fid, lines = package_run
    stages = {line.split(":")[0] for line in lines}
    assert {"%s reading" % fid, "%s checking" % fid, "%s wiping" % fid, "%s checking copies" % fid} <= stages
    assert any(" of %d members" % len(sp.members(60)) in line for line in lines if "reading" in line)
    assert all("repo" not in line and _no_name(line) for line in lines)


def test_the_progress_waits_a_second_between_two_lines(monkeypatch):
    clock = iter([0.0, 0.2, 0.9, 1.3, 1.5, 2.4])
    monkeypatch.setattr(intake.time, "monotonic", lambda: next(clock))
    lines = []
    tick = intake._Ticker(lines.append)
    for n in range(5):
        tick("F-AAAA reading", n, 5)
    assert lines == ["F-AAAA reading: 2 of 5 members", "F-AAAA reading: 4 of 5 members"]


def test_a_redo_replaces_the_tree(home, package_run):
    res, fid, _ = package_run
    stale = home.outbox / fx.CUSTOMER_CODE / fid / "stale.txt"
    stale.write_text("left over\n", encoding="utf-8")
    original = next(f for f in res.private_report.parent.parent.parent.joinpath("originals", fx.CUSTOMER_CODE).iterdir()
                    if f.name.startswith(fid))
    copy = original.parent.parent.parent / "redo-copy.zip"
    copy.write_bytes(original.read_bytes())
    again = _run(home, [copy], redo={copy: (fid, original)})
    assert again.trees == {fid: home.outbox / fx.CUSTOMER_CODE / fid}
    assert not stale.exists() and "repo/modules/vpc/owner.tf" in _tree(home, fid)
    assert not [d for d in (home.outbox / fx.CUSTOMER_CODE).iterdir() if ".tree-" in d.name]


def test_a_tar_gz_package_and_a_member_outside_the_tree(home, tmp_path):
    path = tmp_path / "package.tar.gz"
    with tarfile.open(path, "w:gz") as tf:
        for name, data in list(sp.members(15).items()) + [("../escape.tf", b'variable "x" {}\n')]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    res = _run(home, [path])
    (fid,) = res.states
    tree = _tree(home, fid)
    assert "repo/modules/vpc/owner.tf" in tree and _no_name(tree["repo/modules/vpc/owner.tf"])
    assert not any("escape" in p for p in tree), "a member outside the tree keeps its text in the Markdown copy"
    assert not (home.outbox / fx.CUSTOMER_CODE / "escape.tf").exists()
    assert 'variable "x"' in res.outputs[0].read_text(encoding="utf-8")


def test_a_name_in_a_folder_name_is_wiped_in_the_tree(home, tmp_path):
    path = tmp_path / "package.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("repo/%s/main.tf" % fx.CUSTOMER_FORMS[0], 'variable "zone" {}\n')
        zf.writestr("repo/net/main.tf", 'variable "cidr" {}\n')
    res = _run(home, [path])
    (fid,) = res.states
    tree = _tree(home, fid)
    assert "repo/net/main.tf" in tree and len(tree) == 2
    assert all(_no_name(p) for p in tree)


# --------------------------------------------------------------------------- the take of the project


@pytest.fixture
def mine(home, register_path, monkeypatch):
    pr = projects.spawn(home, "engagement", GOAL, fx.CUSTOMER_CODE, register_path)
    monkeypatch.chdir(pr.path)
    return pr


def test_the_take_of_the_outbox_brings_the_tree_into_input(home, mine, tmp_path, capsys):
    res = _run(home, [sp.make_zip(tmp_path / "package.zip", 30)])
    (fid,) = res.states
    expected = _tree(home, fid)
    rulesync.post_input(home, fx.CUSTOMER_CODE, mine.code, [fid])
    text, ok = xchg.take_outbox()
    assert ok, text
    assert "%s/ (%d member copies) taken into input/%s/" % (fid, len(expected), fid) in text
    top = Path(mine.path) / "input" / fid
    got = {str(f.relative_to(top)): f.read_text(encoding="utf-8") for f in sorted(top.rglob("*")) if f.is_file()}
    assert got == expected
    assert (Path(mine.path) / "input" / ("%s.md" % fid)).is_file()
    assert not (home.outbox / fx.CUSTOMER_CODE / fid).exists()


# --------------------------------------------------------------------------- a failed take (-18)


class _Owner:
    """The owner bucket of a take of in/: one listing, one get."""

    def __init__(self, data: bytes):
        self.data = data

    def get(self, key, dst, if_match=None):
        Path(dst).write_bytes(self.data)


def _ctx(home, data):
    class Ctx:
        def paths_fn(self):
            return home

        def client(self, which):
            return _Owner(data)

        def max_bytes(self):
            return 1 << 30

        def notify(self, *a, **k):
            pass
    return Ctx()


def test_a_failed_take_leaves_the_file_new_and_a_retry_takes_it(home, mine, monkeypatch, tmp_path):
    from awb import bucket

    data = sp.zip_bytes(10)
    f = {"key": "2026-12/%s/in/package.zip" % mine.code, "rel": "package.zip", "size": len(data), "etag": "e1"}
    monkeypatch.setattr(keys_exchange, "_project_files", lambda ctx, code, skipped=None: (
        [] if (f["key"], f["etag"]) in bucket.pulled(home) else [f]))
    monkeypatch.setattr(keys_exchange, "_input_direct", lambda ctx: __import__("contextlib").nullcontext())
    ident = keys_exchange._file_id("project", f["key"], f["etag"])
    ctx = _ctx(home, data)
    real = intake.run

    def broken(*a, **k):
        raise intake.IntakeError("the intake stopped")
    monkeypatch.setattr(intake, "run", broken)
    answer = keys_exchange._take_project(ctx, mine.code, mine, ident, None)
    assert answer["state"] == "held" and answer["why"] == "the intake stopped"
    assert (f["key"], f["etag"]) not in bucket.pulled(home), "a failed take marks nothing taken"
    assert intake.inbox_files(home) == [], "its download left the vault inbox"

    def cut(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(intake, "run", cut)
    with pytest.raises(KeyboardInterrupt):
        keys_exchange._take_project(ctx, mine.code, mine, ident, None)
    assert (f["key"], f["etag"]) not in bucket.pulled(home) and intake.inbox_files(home) == []

    monkeypatch.setattr(intake, "run", real)
    answer = keys_exchange._take_project(ctx, mine.code, mine, ident, None)
    assert answer["state"] == "taken", answer
    assert (f["key"], f["etag"]) in bucket.pulled(home)
    fid = answer["outputs"][0][:-3]
    assert "repo/modules/vpc/owner.tf" in _tree(home, fid, answer["customer"])
    assert keys_exchange._take_project(ctx, mine.code, mine, ident, None) == {"ok": True, "state": "absent"}


def test_a_second_take_while_the_first_runs_is_busy_and_the_session_is_told_the_intake_runs(home, mine,
                                                                                           monkeypatch):
    f = {"key": "2026-12/%s/in/package.zip" % mine.code, "rel": "package.zip", "size": 3, "etag": "e2"}
    monkeypatch.setattr(keys_exchange, "_project_files", lambda ctx, code, skipped=None: [f])
    keys_exchange._TAKING.add((f["key"], f["etag"]))
    try:
        ident = keys_exchange._file_id("project", f["key"], f["etag"])
        assert keys_exchange._take_project(_ctx(home, b"x"), mine.code, mine, ident, None) == \
            {"ok": True, "state": "busy"}
    finally:
        keys_exchange._TAKING.discard((f["key"], f["etag"]))
    monkeypatch.setattr(xchg, "_call", lambda *a, **k: {"ok": True, "state": "busy"})
    with pytest.raises(xchg.XchgError, match="still runs on the owner's side"):
        xchg._take_owner_call({"op": "take_owner"})
    from awb.tcp import keys

    def slow(*a, **k):
        assert k["timeout"] == xchg.TAKE_TIMEOUT
        raise keys.KeysError("no answer from the key service (TimeoutError)")
    monkeypatch.setattr(xchg, "_call", slow)
    with pytest.raises(xchg.XchgError, match="awb inbox take --outbox"):
        xchg._take_owner_call({"op": "take_owner"})


def test_a_registered_name_in_a_copy_of_the_folder_holds_the_folder_in_the_outbox(home, mine, tmp_path):
    res = _run(home, [sp.make_zip(tmp_path / "package.zip", 12)])
    (fid,) = res.states
    planted = home.outbox / fx.CUSTOMER_CODE / fid / "repo" / "late.md"
    planted.write_text("call %s\n" % fx.PERSON_FORMS[0], encoding="utf-8")
    rulesync.post_input(home, fx.CUSTOMER_CODE, mine.code, [fid])
    text, ok = xchg.take_outbox()
    assert not ok and "%s/ (" % fid in text and "held in the outbox" in text
    assert not (Path(mine.path) / "input" / fid).exists() and planted.exists()


def test_the_copies_are_checked_in_pieces_the_name_check_takes(tmp_path, monkeypatch):
    monkeypatch.setattr(xchg, "CHECK_PIECE", 100)
    a, b = tmp_path / "a.tf", tmp_path / "b.md"
    a.write_text("x = 1\n" * 30, encoding="utf-8")
    b.write_text("y" * 250 + "\n", encoding="utf-8")
    pieces = list(xchg._check_pieces([("repo/a.tf", a), ("repo/b.md", b)]))
    assert all(len(p) <= 100 for p in pieces) and len(pieces) >= 5
    assert "".join(pieces) == "\n## repo/a.tf\n\n" + "x = 1\n" * 30 + "\n## repo/b.md\n\n" + "y" * 250 + "\n"
