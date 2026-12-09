"""The sanitised copies of every intake land in input/ of the project's folder of the lab bucket (the owner's yes of
2026-12-09): `<YYYY-MM>/<code>/input/<German date>-<words>.md`, the words from the content, a row in INDEX.md. Each
route of the intake puts them (the timer `awb import --auto`, the owner's `awb import CODE`, the take of the key
service); a held file puts nothing; a redo moves the earlier copy to _archive/; in/ of the owner bucket is not touched.
The backfill (tools/bucket_input_backfill.py, awb/inputfill.py) puts the copies of earlier intakes. A real key service
in threads and the stand-in buckets of tests/obs_fake.py; invented names only."""
from __future__ import annotations

import datetime
import os
import re
from collections import Counter

import pytest

from awb import bucket_layout, config, importauto, importcmd, inputfill, intake, jobs, projects, when
from awb.tcp import keys, keys_exchange
from tests import fixtures as fx
from tests.obs_fake import FakeOBS
from tests.test_bucket_keys import GOAL, ROOT, STORE, short_dir  # noqa: F401

AK, SK = "AKLABFAKE", "sk-lab-fake-secret"
CALL = "# Call notes\n\nThe pilot moves two app clusters to managed k8s.\n"
PRICES = "Price overview\n\nTwo nodes, one load balancer, one bucket.\n"


@pytest.fixture(autouse=True)
def owner_terminal(monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    monkeypatch.setattr(config, "work_user", lambda: None)
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)
    from awb.tcp import throttle
    monkeypatch.setattr(throttle, "log_call", lambda *a, **k: None)


@pytest.fixture
def own():
    with FakeOBS("awb", AK, SK) as o:
        yield o


@pytest.fixture
def lab():
    with FakeOBS("awb-lab", AK, SK) as o:
        yield o


@pytest.fixture
def svc(home, own, lab, tmp_path, monkeypatch):
    with short_dir() as d:
        s = keys.Service(d / "admin.sock", d / "call.sock", log_dir=tmp_path / "log",
                         obs_endpoints={own.bucket: own.endpoint, lab.bucket: lab.endpoint})
        s.start()
        monkeypatch.setenv(keys.ADMIN_SOCKET_ENV, str(s.admin_path))
        monkeypatch.setenv(keys.CALL_SOCKET_ENV, str(s.call_path))
        keys.unlock(s.admin_path, sorted(STORE), reader=STORE.get,
                    settings={"bucket_tenant": "test-1", "lab_bucket": lab.bucket, "owner_bucket": own.bucket,
                              "max_mb": "1"})
        try:
            yield s
        finally:
            s.stop()


@pytest.fixture
def project(home, register_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    return projects.spawn(home, "engagement", GOAL, fx.CUSTOMER_CODE, register_path)


def _base(project) -> str:
    return "%s/%s/" % (project.created[:7], project.code)


def _today() -> str:
    return when.local(datetime.datetime.now(datetime.timezone.utc)).date().isoformat()


def _inputs(lab, project) -> dict[str, bytes]:
    pre = _base(project) + bucket_layout.INPUT
    return {k: v for k, v in lab.objects.items() if k.startswith(pre)}


def _index(lab, project) -> str:
    return lab.objects.get(_base(project) + bucket_layout.LAB_INDEX, b"").decode("utf-8")


def _outbox_copies(home, cust) -> dict[str, str]:
    return {f.stem: f.read_text(encoding="utf-8") for f in (home.outbox / cust).glob("F-*.md")}


# --------------------------------------------------------------------------- names from the content


@pytest.mark.parametrize("body, kind, words", [
    ("# Call notes\n\nWe talked.\n", "text", "call-notes"),
    ("Requirements sheet\n\n| a | b |\n", "text", "requirements-sheet"),
    ("From: [person 1]\nSubject: Re: Price overview for [company 2]\n\nHello.\n", "eml", "price-overview"),
    ("## Sheet1\n\n| a | b |\n", "xlsx", "sheet"),
    ("We talked about the move of everything, then about the cost.\n", "text", "notes"),
    ("## Slide 1\n\nAgenda\n", "pptx", "slides"),
    ("Besprechung über Größen\n\nZwei Knoten.\n", "docx", "besprechung-ueber-groessen"),
    ("", "pdf", "document"),
])
def test_names_come_from_the_content_never_the_file_name(body, kind, words):
    text = "# F-AB2C\n\n- file id: F-AB2C\n- kind: %s\n- path: text1.txt\n- state: ok\n- notes: none\n\n%s" % (kind, body)
    assert bucket_layout.input_words(text) == words
    name = bucket_layout.input_name("2026-12-09", text)
    assert name == "2026-12-09-%s.md" % words and "text1" not in name
    assert re.fullmatch(bucket_layout.NAME_RE, name)


def test_the_words_are_plain_and_at_most_40_characters():
    text = "# F-AB2C\n\n- file id: F-AB2C\n- kind: text\n- state: ok\n- notes: none\n\n# " + "Sizing " * 20 + "\n"
    words = bucket_layout.input_words(text)
    assert len(words) <= bucket_layout.INPUT_WORDS_MAX and words.startswith("sizing-sizing")
    assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", words)


def test_input_is_no_result_of_a_project_folder():
    folder = "2026-12/tcp-q7m4/"
    assert not bucket_layout.is_result(folder, folder + "input/2026-12-09-call-notes.md")
    assert not bucket_layout.is_result(folder, folder + "in/text1.txt")
    assert bucket_layout.is_result(folder, folder + "offer.pdf")


def test_a_session_reads_input_and_never_deletes_or_puts_there():
    folder = "2026-12/tcp-q7m4/"
    key = folder + "input/2026-12-09-call-notes.md"
    assert keys_exchange.allowed_key(key, "GET", "tcp-q7m4", folder)
    assert not keys_exchange.allowed_key(key, "DELETE", "tcp-q7m4", folder)
    assert not keys_exchange.allowed_key(key, "PUT", "tcp-q7m4", folder)
    assert keys_exchange.allowed_prefix(folder + "input/", "tcp-q7m4", folder)
    assert not keys_exchange.put_key_ok(key, "tcp-q7m4"), "an input copy is no put: fetch and clean leave it"


# --------------------------------------------------------------------------- each route


def test_the_timer_puts_the_copy_named_by_its_content(svc, own, lab, home, project):
    base = _base(project)
    own.objects[base + "in/text1.txt"] = CALL.encode()
    assert importauto.run(home) == 0
    (fid, copy), = _outbox_copies(home, project.customer).items()
    key = base + "input/%s-call-notes.md" % _today()
    assert _inputs(lab, project) == {key: copy.encode()}, "the sanitised copy as the outbox holds it"
    row = "| %s | %s | " % (fid, _today())
    assert row in _index(lab, project) and "| %s | %d |" % (key, len(copy.encode())) in _index(lab, project)
    assert "text1" not in key


def test_the_owner_import_puts_the_copy_and_says_so(svc, own, lab, home, project, tmp_path, capsys):
    f = tmp_path / "call.txt"
    f.write_text(PRICES, encoding="utf-8")
    assert importcmd.run(home, project.code, [f], tty=True) == 0
    assert "lab bucket input/: 1 put, 0 failed" in capsys.readouterr().out
    assert list(_inputs(lab, project)) == [_base(project) + "input/%s-price-overview.md" % _today()]


def test_the_take_of_the_key_service_puts_the_copy_and_leaves_in_alone(svc, own, lab, home, project):
    base = _base(project)
    own.objects[base + "in/"] = b""
    own.objects[base + "in/call.txt"] = CALL.encode()
    before = {k: v for k, v in own.objects.items()}
    ctx = svc._xchg()
    f = keys_exchange._project_files(ctx, project.code)[0]
    answer = keys_exchange.serve_take_owner(ctx, {"project": project.code,
                                                  "id": keys_exchange._file_id("project", f["key"], f["etag"])})
    assert answer["state"] == "taken", answer
    assert list(_inputs(lab, project)) == [base + "input/%s-call-notes.md" % _today()]
    assert own.objects == before, "in/ of the owner bucket and every other owner key as they were"
    assert not [k for k in lab.objects if "/in/" in k]


def test_a_held_file_puts_nothing(svc, lab, home, project, monkeypatch):
    held = home.inbox / "note.txt"
    held.write_text("Termin mit Herrn %s.\n" % fx.PLANTED_PERSON, encoding="utf-8")
    monkeypatch.setattr(intake, "selftest", lambda: [])
    monkeypatch.setattr(intake._Engine, "sanitize", lambda self, text, where: (text, Counter()))
    res = intake.run([held], project.customer, home, project=project.code)
    assert res.held and res.outputs == []
    assert _inputs(lab, project) == {} and res.lab_input == {}


def test_a_redo_moves_the_earlier_copy_to_archive(svc, lab, home, project, tmp_path):
    f = tmp_path / "call.txt"
    f.write_text(CALL, encoding="utf-8")
    assert importcmd.run(home, project.code, [f], tty=True) == 0
    (key,) = _inputs(lab, project)
    first = lab.objects[key]
    (fid,) = _outbox_copies(home, project.customer)
    assert importcmd.run(home, project.code, [], redo=True) == 0
    archived = _base(project) + "_archive/" + key.rsplit("/", 1)[-1]
    assert lab.objects[archived] == first
    assert list(_inputs(lab, project)) == [key], "the new copy under the name, now free again"
    text = _index(lab, project)
    assert text.count("| %s |" % fid) == 1, "one row per file id"
    assert "| %s | %s |" % (key, archived) in text, "the move recorded"


def test_without_the_key_service_the_intake_stands_and_counts_the_copy_failed(home, project, tmp_path, monkeypatch):
    monkeypatch.setenv(keys.ADMIN_SOCKET_ENV, str(tmp_path / "no.sock"))
    f = home.inbox / "call.txt"
    f.write_text(CALL, encoding="utf-8")
    res = intake.run([f], project.customer, home, project=project.code)
    assert len(res.outputs) == 1 and res.lab_input == {"put": 0, "archived": 0, "failed": 1}


def test_the_admin_op_reads_the_outbox_alone(svc, lab, home, project):
    ask = lambda **r: keys.request(svc.admin_path, r)           # noqa: E731
    assert ask(op="lab_input_put", project=project.code, customer=project.customer, fid="F-AAAA")["state"] == "absent"
    for bad in ({"fid": "../vault"}, {"fid": "F-AAAA", "customer": "../x"}, {"fid": "F-AAAA", "project": "tcp-zzzz"}):
        req = dict({"op": "lab_input_put", "project": project.code, "customer": project.customer}, **bad)
        a = ask(**req)
        assert not a.get("ok") or a.get("state") == "absent", bad
    assert _inputs(lab, project) == {}


# --------------------------------------------------------------------------- the backfill


def test_the_backfill_dry_run_changes_nothing_then_go_puts_each_copy_once(svc, lab, home, project, tmp_path, capsys):
    monkey_env = os.environ.pop(keys.ADMIN_SOCKET_ENV)          # the copies of before the change: none put
    try:
        for name, text in (("a.txt", CALL), ("b.txt", PRICES)):
            (home.inbox / name).write_text(text, encoding="utf-8")
        assert importcmd.run(home, project.code, []) == 0
    finally:
        os.environ[keys.ADMIN_SOCKET_ENV] = monkey_env
    assert _inputs(lab, project) == {}
    c = lab.client()
    capsys.readouterr()
    assert inputfill.main(["--dry-run"], client=c, paths=home) == 0
    out = capsys.readouterr().out
    assert "2 to put" in out and "dry run: nothing changed" in out
    assert "input/%s-call-notes.md" % _today() in out and "input/%s-price-overview.md" % _today() in out
    assert _inputs(lab, project) == {}
    assert inputfill.main(["--go"], client=c, paths=home) == 0
    assert sorted(k.rsplit("/", 1)[-1] for k in _inputs(lab, project)) == sorted(
        ["%s-call-notes.md" % _today(), "%s-price-overview.md" % _today()])
    assert _index(lab, project).count("| F-") >= 2
    capsys.readouterr()
    assert inputfill.main(["--dry-run"], client=c, paths=home) == 0
    assert "0 to put, 2 in input/ before" in capsys.readouterr().out


def test_the_backfill_leaves_a_withheld_file_out(home, project):
    from awb import importfail

    importfail.append(home, project.customer, "2026-12-01-101010", project.code,
                      [("F-AB2C", "text", "ok", "yes", "vault"), ("F-CD3E", "text", "failed", "withheld", "vault")])
    assert inputfill.file_ids(home, project) == ["F-AB2C"]
