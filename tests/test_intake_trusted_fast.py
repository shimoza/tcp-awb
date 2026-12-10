"""The trusted fast path of the intake (B-123, the owner's word of 2026-12-10): with `awb import --trusted` every member
of a package, text and code alike, gets the registered forms, the blocklist words, secrets, mail addresses, phone
numbers and home paths wiped and nothing guessed; the final check reads the registered forms, the blocklist and the
secret classes and withholds a member alone. A run without --trusted is unchanged (the wipe tests of wipe mode).

Every name is an invented fixture name (tests/fixtures.py).
"""
from __future__ import annotations

import json
import random
import re
import time
import zipfile

import pytest

from awb import gate, intake
from awb.intake import fastpath
from tests import fixtures as fx
from tests import source_package as sp

BLOCKED = fx.HEADING_BLOCKED
"""A plain form of the owner's blocklist (a temporary blocklist of the test)."""
SECRET_VALUE = "Hq7#vR2m" + "Xz9!pLw4"
"""A password of the test, joined here so that no file holds it whole."""
MAIL = "ulvrad.qesmotz@grvetz-systemhaus.example"
REGISTERED = fx.CUSTOMER_FORMS[0]


@pytest.fixture(autouse=True)
def blocklist(monkeypatch, tmp_path):
    path = tmp_path / "temporary-blocklist.txt"
    path.write_text("(?<![A-Za-z0-9])%s(?![A-Za-z0-9])\n" % BLOCKED.replace(" ", "[ ]"), encoding="utf-8")
    monkeypatch.setattr(gate, "blocklist_files", lambda: [path])
    return path


def _zip(path, members: dict[str, str]):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in members.items():
            zf.writestr(name, text)
    return path


def _tree(home, fid: str) -> dict[str, str]:
    top = home.outbox / fx.CUSTOMER_CODE / fid
    return {str(f.relative_to(top)): f.read_text(encoding="utf-8") for f in sorted(top.rglob("*")) if f.is_file()}


def _planted() -> dict[str, str]:
    return {
        "repo/modules/vpc/main.tf": (
            "# Owner: %s of %s, ask %s before a change\n" % (fx.SECOND_PERSON, REGISTERED, BLOCKED)
            + 'resource "opentelekomcloud_vpc_v1" "main" {\n  name = "main"\n  cidr = "10.0.0.0/16"\n'
            + '  description = "run by %s"\n}\n' % REGISTERED),
        "repo/config/settings.json": json.dumps(
            {"owner": REGISTERED, "partner": BLOCKED.lower(), "contact": fx.SECOND_PERSON, "mail": MAIL,
             "nested": {"deeper": {"note": "agreed with %s" % REGISTERED}}}, indent=2) + "\n",
        "repo/docs/CONTACTS.md": (
            "# Contacts\n\nThe landing zone was agreed with %s of %s in %s.\n\n" % (
                fx.SECOND_PERSON, REGISTERED, fx.PLACE_FORMS[0])
            + "Escalation goes to %s, phone +49 30 1234 5678, mail %s.\n" % (BLOCKED.upper(), MAIL)),
        "repo/docs/access.md": "# Access\n\nThe admin login of the test stage:\n\npassword: %s\n" % SECRET_VALUE,
    }


@pytest.fixture
def trusted_run(home, tmp_path):
    path = _zip(tmp_path / "package.zip", _planted())
    res = intake.run([path], fx.CUSTOMER_CODE, home, trusted=True)
    (fid,) = res.trees
    return res, fid, _tree(home, fid)


def test_a_registered_form_and_a_blocklist_word_are_wiped_in_tf_json_and_md(trusted_run):
    res, fid, tree = trusted_run
    for rel in ("repo/modules/vpc/main.tf", "repo/config/settings.json", "repo/docs/CONTACTS.md"):
        text = tree[rel]
        assert REGISTERED not in text and BLOCKED.casefold() not in text.casefold(), rel
        assert fx.CUSTOMER_CODE in text, rel
    assert "[withheld]" in tree["repo/modules/vpc/main.tf"] and "[withheld]" in tree["repo/docs/CONTACTS.md"]
    assert fx.PLACE_FORMS[0] not in tree["repo/docs/CONTACTS.md"]
    assert json.loads(tree["repo/config/settings.json"])["nested"]["deeper"]["note"] == "agreed with %s" \
        % fx.CUSTOMER_CODE, "a JSON copy still parses"


def test_a_secret_a_mail_address_and_a_phone_number_are_wiped(trusted_run):
    _, _, tree = trusted_run
    joined = "\n".join(tree.values())
    assert SECRET_VALUE not in joined
    assert "[secret]" in tree["repo/docs/access.md"] or "line removed" in tree["repo/docs/access.md"]
    assert MAIL not in joined and "1234 5678" not in joined


def test_an_unregistered_name_stays_trusted_guesses_nothing(trusted_run):
    res, _, tree = trusted_run
    assert fx.SECOND_PERSON in tree["repo/modules/vpc/main.tf"]
    assert fx.SECOND_PERSON in tree["repo/docs/CONTACTS.md"]
    assert json.loads(tree["repo/config/settings.json"])["contact"] == fx.SECOND_PERSON
    assert res.candidates == 0 and "[person" not in "\n".join(tree.values())


def test_the_report_says_the_trusted_fast_path_in_its_head(home, trusted_run):
    res, _, _ = trusted_run
    head = res.public_report.read_text(encoding="utf-8").split("\n|", 1)[0]
    assert "trusted fast path: no names guessed" in head
    assert fx.SECOND_PERSON not in res.public_report.read_text(encoding="utf-8")


def test_the_final_check_withholds_the_member_where_a_registered_form_survives(home, tmp_path):
    # glued into an identifier the form is no word of its own: the wipe leaves it, the final check reads it
    members = _planted()
    members["repo/modules/obs/bucket.tf"] = 'resource "x" "y" {\n  name = "%sbackup"\n}\n' % fx.CUSTOMER_FORMS[1].lower()
    path = _zip(tmp_path / "package.zip", members)
    res = intake.run([path], fx.CUSTOMER_CODE, home, trusted=True)
    (fid,) = res.trees
    tree = _tree(home, fid)
    assert "repo/modules/obs/bucket.tf" not in tree, "the member is withheld"
    assert "repo/modules/vpc/main.tf" in tree and "repo/docs/CONTACTS.md" in tree, "the others are copied"
    assert res.members["withheld"] == 1
    md = (home.outbox / fx.CUSTOMER_CODE / ("%s.md" % fid)).read_text(encoding="utf-8")
    assert "final check failed (name 1), member copy withheld" in md
    assert fx.CUSTOMER_FORMS[1].lower() not in md


def test_the_final_check_withholds_a_member_with_a_secret_left(home, tmp_path, monkeypatch):
    monkeypatch.setattr(fastpath.cleanlogs, "drop_lines", lambda text, found, counts, comment="": text)
    path = _zip(tmp_path / "package.zip", {"repo/a.md": "# A\n\nplain text\n",
                                          "repo/b.md": "# B\n\npass" + "word: %s\n" % SECRET_VALUE})
    monkeypatch.setattr(intake.cleanlogs, "wipe_secrets", lambda text, counts, guard=None: text)
    res = intake.run([path], fx.CUSTOMER_CODE, home, trusted=True)
    (fid,) = res.trees
    tree = _tree(home, fid)
    assert "repo/a.md" in tree and "repo/b.md" not in tree


def test_one_compiled_search_for_every_form_and_no_guessing_rule_runs(home, monkeypatch, tmp_path):
    from awb import register
    fast = fastpath.FastWipe(intake._Engine(register.load(home.register), entry=True),
                             register.load(home.register))
    assert isinstance(fast.rx, re.Pattern)
    text, counts = fast.wipe("%s and %s met %s" % (REGISTERED, BLOCKED.lower(), fx.SECOND_PERSON), "test")
    assert text == "%s and [withheld] met %s" % (fx.CUSTOMER_CODE, fx.SECOND_PERSON)
    assert counts == {"name": 1, "blocklist": 1}

    def refuse(*a, **k):
        raise AssertionError("a guessing rule ran on the trusted fast path")
    monkeypatch.setattr(intake, "selftest", lambda: [])     # the self-test runs every rule before any run
    for name in ("detect", "sanitize", "data_spans"):
        monkeypatch.setattr(intake._Engine, name, refuse)
    monkeypatch.setattr(intake.wipe, "wipe_spans", refuse)
    monkeypatch.setattr(intake, "_body_hits", refuse)
    monkeypatch.setattr(intake, "_sanitize_code", refuse)
    path = _zip(tmp_path / "package.zip", _planted())
    res = intake.run([path], fx.CUSTOMER_CODE, home, trusted=True)
    assert res.members["copied"] == 4


def test_the_line_start_of_the_gate_is_the_one_a_search_back_finds():
    rnd = random.Random(5)
    for size in (200, gate._LINES_FROM + 5000):
        text = "".join(rnd.choice("ab \n") for _ in range(size))
        for pos in [0, 1, size - 1, size] + [rnd.randrange(size) for _ in range(300)]:
            assert gate._line_start(text, pos) == text.rfind("\n", 0, pos) + 1
    line = "x" * (gate._LINES_FROM + 10)
    assert gate._line_start(line, len(line) - 1) == 0


def test_without_trusted_the_wipe_still_guesses(home, tmp_path):
    path = _zip(tmp_path / "package.zip", _planted())
    res = intake.run([path], fx.CUSTOMER_CODE, home)
    (fid,) = res.trees
    tree = _tree(home, fid)
    assert fx.SECOND_PERSON not in tree["repo/docs/CONTACTS.md"]
    assert "trusted fast path" not in res.public_report.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- the timing


def _nested(rnd: random.Random, i: int, depth: int = 4) -> dict:
    if depth == 0:
        return {"zone": "eu-de-0%d" % (1 + i % 3), "size": rnd.randint(10, 900), "tag": rnd.choice(sp.WORDS)}
    return {"level%d" % depth: _nested(rnd, i, depth - 1), "items": [rnd.choice(sp.WORDS) for _ in range(3)]}


KINDS = (
    (".tf", sp._tf),
    (".json", lambda r, i: json.dumps(_nested(r, i), indent=2) + "\n"),
    (".json", lambda r, i: json.dumps({"policy": i, "rules": [_nested(r, i, 2) for _ in range(6)]},
                                     separators=(",", ":"))),
    (".md", sp._md),
    (".py", sp._py),
)


def _big(rnd: random.Random, kind: str, size: int) -> str:
    out: list[str] = []
    total = 0
    i = 0
    while total < size:
        if kind == "mini":
            piece = json.dumps({"id": i, "rule": _nested(rnd, i, 2)}, separators=(",", ":")) + ","
        elif kind == "json":
            piece = json.dumps({"id": i, "rule": _nested(rnd, i, 3)}, indent=2) + ",\n"
        elif kind == "tf":
            piece = sp._tf(rnd, i)
        else:
            piece = sp._md(rnd, i)
        out.append(piece)
        total += len(piece)
        i += 1
    body = "".join(out)
    if kind in ("mini", "json"):
        return "[" + body.rstrip(",\n") + "]\n"
    return body


def timing_members(count: int = 1500, seed: int = 29) -> dict[str, str]:
    """`count` text members: .tf, nested and minified JSON, .md and .py in a nested tree, four of them of 1 to 2 MB,
    a registered form, a blocklist word and an unregistered name planted in some."""
    rnd = random.Random(seed)
    out: dict[str, str] = {}
    for i in range(count - 4):
        suffix, make = KINDS[i % len(KINDS)]
        folder = "repo/modules/%s/%s/v%d" % (sp.MODULES[i % len(sp.MODULES)], sp.WORDS[i % len(sp.WORDS)], i // 60)
        text = make(rnd, i)
        if i % 97 == 0:
            text += "\n# owner %s of %s, ask %s\n" % (fx.SECOND_PERSON, REGISTERED, BLOCKED)
        out["%s/f%04d%s" % (folder, i, suffix)] = text
    out["repo/data/rules.min.json"] = _big(rnd, "mini", 2_000_000)
    out["repo/data/rules.json"] = _big(rnd, "json", 1_500_000)
    out["repo/generated/all.tf"] = _big(rnd, "tf", 1_000_000)
    out["repo/docs/handbook.md"] = _big(rnd, "md", 1_200_000)
    return out


@pytest.mark.wallclock
@pytest.mark.long   # 1500 members and four of 1 to 2 MB: the size of the owner's package is the proof
@pytest.mark.timeout(300)   # the import takes up to a minute; the zip and the reading of the tree come on top
def test_a_package_of_1500_text_members_imports_trusted_in_under_a_minute(home, tmp_path, capsys):
    members = timing_members()
    path = _zip(tmp_path / "package.zip", members)
    started = time.monotonic()
    res = intake.run([path], fx.CUSTOMER_CODE, home, trusted=True)
    took = time.monotonic() - started
    with capsys.disabled():
        print("\ntrusted fast path: %d text members (%.1f MB) in %.1f s" % (
            len(members), sum(len(t) for t in members.values()) / 1e6, took))
    assert res.members["copied"] == len(members), res.members
    (fid,) = res.trees
    planted = (home.outbox / fx.CUSTOMER_CODE / fid / "repo/modules/vpc/network/v0/f0000.tf").read_text(encoding="utf-8")
    assert REGISTERED not in planted and BLOCKED not in planted and fx.SECOND_PERSON in planted
    assert took < 60, "the trusted import of 1500 members took %.1f s" % took


def test_the_worker_processes_give_the_copies_this_process_gives(home, tmp_path, monkeypatch):
    if fastpath._workers() < 2:
        pytest.skip("one CPU: the steps run in this process")
    members = _planted()
    members["repo/docs/more.md"] = "# More\n\n" + "plain words of the handbook. " * 2000
    res = intake.run([_zip(tmp_path / "package.zip", members)], fx.CUSTOMER_CODE, home, trusted=True)
    (alone,) = res.trees
    started = []

    class Pool(fastpath.ProcessPoolExecutor):
        def __init__(self, *a, **k):
            started.append(1)
            super().__init__(*a, **k)
    monkeypatch.setattr(fastpath, "ProcessPoolExecutor", Pool)
    monkeypatch.setattr(fastpath, "PARALLEL_FROM", 0)
    monkeypatch.setattr(fastpath, "BATCH", 100)
    res = intake.run([_zip(tmp_path / "package-2.zip", members)], fx.CUSTOMER_CODE, home, trusted=True)
    (workers,) = res.trees
    assert started, "the steps ran in worker processes"
    assert _tree(home, workers) == _tree(home, alone)
    assert MAIL not in "\n".join(_tree(home, workers).values())
