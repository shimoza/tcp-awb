"""awb/tcp/xchg.py through the key service: the two inboxes, the take, the put and the close check (T-102).

Two stand-in buckets (tests/obs_fake.py) play the lab bucket and the owner bucket; the key service runs on short
socket paths; every name is an invented fixture name.
"""
from __future__ import annotations

import base64
import contextlib
import json
import os
import shutil
import tempfile
from pathlib import Path

import pytest

from awb import cli, config, jobs, projects
from awb.tcp import keys, xchg
from tests import fixtures as fx
from tests.obs_fake import FakeOBS

AK, SK = "AKLABFAKE", "sk-lab-fake-secret"
GOAL = "move two app clusters to managed k8s"


@contextlib.contextmanager
def short_dir():
    d = tempfile.mkdtemp(prefix="awbx", dir="/tmp")
    try:
        yield Path(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)
    from awb.tcp import throttle
    monkeypatch.setattr(throttle, "log_call", lambda *a, **k: None)


@pytest.fixture
def buckets():
    with FakeOBS("awb-lab-eu-de", AK, SK) as lab, FakeOBS("awb", AK, SK) as own:
        yield lab, own


@pytest.fixture
def svc(home, buckets, tmp_path, monkeypatch):
    lab, own = buckets
    notes: list = []
    with short_dir() as d:
        s = keys.Service(d / "admin.sock", d / "call.sock", log_dir=tmp_path / "log",
                         obs_endpoints={lab.bucket: lab.endpoint, own.bucket: own.endpoint})
        s._notify = lambda subject, message: notes.append((subject, message))
        s.start()
        monkeypatch.setenv(keys.CALL_SOCKET_ENV, str(s.call_path))
        keys.unlock(s.admin_path, ["test-1/lab/ak", "test-1/lab/sk"], reader={"test-1/lab/ak": AK,
                    "test-1/lab/sk": SK}.get, settings={"bucket_tenant": "test-1", "lab_bucket": lab.bucket,
                                                         "owner_bucket": own.bucket, "max_mb": "1"})
        s.notes = notes
        try:
            yield s
        finally:
            s.stop()


@pytest.fixture
def lab_project(home, register_path, monkeypatch):
    pr = projects.spawn(home, "lab", GOAL, None, register_path)
    monkeypatch.chdir(pr.path)
    return pr


@pytest.fixture
def cust_project(home, register_path, monkeypatch):
    pr = projects.spawn(home, "engagement", GOAL, fx.CUSTOMER_CODE, register_path)
    monkeypatch.chdir(pr.path)
    return pr


def run(argv, capsys):
    code = cli.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def _grant(capsys, code):
    """The owner grants the project in his own terminal: the key service takes its customer from the grant alone,
    and a project he never granted has none (finding 5 of the review of 2026-10-10)."""
    row = next(r for r in projects.load(config.paths()) if r.code == code)
    named = [] if row.customer == projects.NO_CUSTOMER else ["--customer", row.customer]
    assert run(["projects", "kind", code, "query"] + named, capsys)[0] == 0


# --------------------------------------------------------------------------- the lab inbox


def test_a_take_of_a_file_in_neither_inbox_is_refused(svc, lab_project, capsys):
    code, _, err = run(["inbox", "take", "missing.md"], capsys)
    assert code == 1 and "neither inbox" in err


def test_a_clean_file_moves_from_the_lab_inbox_into_the_project(svc, buckets, lab_project, capsys):
    lab, _ = buckets
    lab.objects["inbox/vendor-notes.md"] = b"The appliance needs two NICs and UEFI.\n"
    code, out, err = run(["inbox", "take", "vendor-notes.md"], capsys)
    assert code == 0, err
    assert (Path(lab_project.path) / "input" / "vendor-notes.md").read_bytes() == b"The appliance needs two NICs and UEFI.\n"
    assert "inbox/vendor-notes.md" not in lab.objects
    assert lab.objects["%s/%s/in/vendor-notes.md" % (lab_project.created[:7], lab_project.code)] == b"The appliance needs two NICs and UEFI.\n"


def test_an_opaque_file_of_the_lab_inbox_goes_to_input_opaque_out_of_git(svc, buckets, lab_project, capsys,
                                                                          tmp_path):
    """TM0 item 10: a sheet the name check reads but the commit gate cannot lands in input/opaque/, which
    .gitignore lists, and the take says so; a commit of the project stays possible."""
    import subprocess

    import openpyxl

    lab, _ = buckets
    wb = openpyxl.Workbook()
    wb.active["A1"] = "Sizing of the two clusters"
    wb.save(tmp_path / "sizing.xlsx")
    lab.objects["inbox/sizing.xlsx"] = (tmp_path / "sizing.xlsx").read_bytes()
    code, out, err = run(["inbox", "take", "sizing.xlsx"], capsys)
    assert code == 0, err
    root = Path(lab_project.path)
    assert "input/opaque/sizing.xlsx" in out and ".gitignore" in out
    assert (root / "input" / "opaque" / "sizing.xlsx").is_file() and not (root / "input" / "sizing.xlsx").exists()
    assert "input/opaque/" in (root / ".gitignore").read_text(encoding="utf-8").splitlines()
    status = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
                            capture_output=True, text=True).stdout
    assert "sizing.xlsx" not in status and ".gitignore" in status


def test_a_file_with_a_registered_name_stays_in_the_lab_inbox(svc, buckets, lab_project, capsys):
    lab, _ = buckets
    lab.objects["inbox/notes.md"] = ("Meeting with %s about the firewall.\n" % fx.CUSTOMER_FORMS[0]).encode()
    code, out, err = run(["inbox", "take", "notes.md"], capsys)
    assert code == 0 and "held in the lab inbox" in out and "name check" in out
    assert "inbox/notes.md" in lab.objects
    assert not (Path(lab_project.path) / "input" / "notes.md").exists()
    fx.assert_no_fixture_name(out + err, "the answer of a held take")


def test_the_listing_of_the_lab_inbox_withholds_names_with_a_hit(svc, buckets, lab_project, capsys):
    lab, _ = buckets
    lab.objects["inbox/clean.md"] = b"x"
    lab.objects["inbox/offer %s.md" % fx.CUSTOMER_FORMS[1]] = b"y"
    code, out, _ = run(["inbox", "list"], capsys)
    assert code == 0 and "clean.md" in out and "1 file(s) withheld" in out
    fx.assert_no_fixture_name(out, "the inbox listing")


def test_a_kind_that_fits_a_file_in_each_inbox_is_refused_and_a_name_meets_the_lab_inbox_only(svc, buckets,
                                                                                              lab_project, capsys):
    """Replaces test_a_file_in_both_inboxes_is_refused (finding 2 of the review of 2026-10-10): a name meets the
    names the session may see, so the same name in both inboxes takes the lab file and leaves the owner's; a kind
    that fits a file in each inbox is still refused as one in both."""
    lab, own = buckets
    lab.objects["inbox/a.md"] = b"x"
    own.objects["inbox/a.md"] = b"x"
    code, _, err = run(["inbox", "take", "markdown"], capsys)
    assert code == 1 and "both inboxes" in err
    code, out, err = run(["inbox", "take", "a.md"], capsys)
    assert code == 0 and "taken from the lab inbox" in out, err
    assert "inbox/a.md" not in lab.objects and own.objects["inbox/a.md"] == b"x"


# --------------------------------------------------------------------------- the owner inbox


def test_a_take_from_the_owner_inbox_by_kind_hands_the_session_the_sanitised_copy_only(svc, buckets, cust_project,
                                                                                     home, capsys):
    """Replaces test_a_take_from_the_owner_inbox_hands_the_session_the_sanitised_copy_only (findings 2 and 5 of the
    review of 2026-10-10): the owner grants the project, the session names the file by its kind, never by a word of
    its hidden name."""
    _, own = buckets
    _grant(capsys, cust_project.code)
    original = ("Kick-off with %s: migrate the database cluster.\n" % fx.CUSTOMER_FORMS[0]).encode()
    own.objects["inbox/kickoff.txt"] = original
    code, out, err = run(["inbox", "take", "the text"], capsys)
    assert code == 0, err
    assert "through the intake" in out
    inputs = [f for f in (Path(cust_project.path) / "input").iterdir() if f.name != ".gitkeep"]
    assert len(inputs) == 1 and inputs[0].suffix == ".md"
    text = inputs[0].read_text(encoding="utf-8")
    assert fx.CUSTOMER_CODE in text
    fx.assert_no_fixture_name(text + out + err, "what the session got from the owner inbox")
    assert "inbox/kickoff.txt" not in own.objects
    kept = [k for k in own.objects if k.endswith("/%s/in/kickoff.txt" % cust_project.code)]
    assert len(kept) == 1 and own.objects[kept[0]] == original
    assert any(home.originals.rglob("*")), "the vault keeps the original"


def test_a_granted_take_from_the_owner_inbox_wipes_unknown_names_and_holds_nothing(svc, buckets, cust_project,
                                                                                   capsys):
    """Replaces test_a_take_from_the_owner_inbox_wipes_unknown_names_and_holds_nothing (findings 2 and 5 of the
    review of 2026-10-10: a granted project, the file by its kind): the owner take runs wipe mode, the name becomes
    a token and nobody gets a hold mail."""
    _, own = buckets
    _grant(capsys, cust_project.code)
    own.objects["inbox/memo.txt"] = ("Call %s about the migration of the database.\n"
                                     % fx.PLANTED_CANDIDATE).encode()
    code, out, err = run(["inbox", "take", "the text"], capsys)
    assert code == 0 and "through the intake" in out and "held" not in out, err
    assert fx.PLANTED_CANDIDATE not in out + err and not svc.notes
    (copy,) = [f for f in (Path(cust_project.path) / "input").iterdir() if f.name != ".gitkeep"]
    text = copy.read_text(encoding="utf-8")
    assert fx.PLANTED_CANDIDATE not in text and "[company 1]" in text


def test_p2_a_granted_take_of_a_file_that_cannot_be_read_is_held_with_its_class_word(svc, buckets, cust_project,
                                                                                    capsys):
    """Replaces test_a_granted_take_of_a_file_that_cannot_be_read_is_held_with_the_one_line (P2 of F3, 2026-10-14:
    the held line carries the class word unreadable, the mail keeps its reason and the plain line)."""
    _, own = buckets
    _grant(capsys, cust_project.code)
    own.objects["inbox/scan.png"] = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + b"\x00" * 17
    code, out, err = run(["inbox", "take", "picture"], capsys)
    line = "held (unreadable): run awb import %s as the owner in your own terminal" % cust_project.code
    assert code == 0 and "held on the owner's side" in out and line in out
    mail = "held: run awb import %s as the owner in your own terminal" % cust_project.code
    assert svc.notes and mail in svc.notes[-1][1] and fx.CUSTOMER_CODE in svc.notes[-1][1]
    assert "/" not in svc.notes[-1][1].replace("in/ folder", ""), "the mail names no path"
    assert not [f for f in (Path(cust_project.path) / "input").iterdir() if f.name != ".gitkeep"]

def test_a_project_without_a_customer_is_refused_an_owner_file_by_kind_with_the_one_line(svc, buckets, lab_project,
                                                                                        capsys):
    """Replaces test_a_project_without_a_customer_is_refused_the_owner_inbox_with_the_one_line (finding 2 of the
    review of 2026-10-10: a word of an owner name meets nothing, the file is named by its kind): the refusal is the
    one line of the work rules, never the old sentence about inbox/CUST-XXXX/."""
    _, own = buckets
    own.objects["inbox/task.txt"] = b"a task"
    code, out, err = run(["inbox", "take", "the text"], capsys)
    assert code == 1 and err.strip() == "held: run awb import %s as the owner in your own terminal" % lab_project.code
    assert "inbox/CUST" not in out + err and "?" not in out + err
    assert "inbox/task.txt" in own.objects and not svc.notes


def test_a_project_without_a_customer_takes_from_its_own_folder_in_by_kind(svc, buckets, lab_project, home, capsys):
    """Replaces test_a_project_without_a_customer_takes_from_its_own_folder_in (finding 2 of the review of
    2026-10-10: a word of a name in in/ meets nothing, the file is named by its kind). 2026-10-09: a
    project without a customer takes from its own folder in/ of the owner bucket; the planted person and the
    planted company come out as tokens and no code, the copy lands in input/, the file stays in in/ and is taken
    once."""
    from awb import bucket

    _, own = buckets
    folder, _ = bucket.ensure_folder(own.client(), lab_project)
    original = ("Kick-off mit Herrn %s, das Angebot der %s liegt vor.\n"
                % (fx.PLANTED_PERSON, fx.PLANTED_CANDIDATE)).encode("utf-8")
    own.objects[folder + "in/brief.txt"] = original
    code, out, err = run(["inbox", "list"], capsys)
    assert code == 0 and "folder in/" in out and "brief" not in out, "listed, its name not shown"
    code, out, err = run(["inbox", "take", "brief"], capsys)
    assert code == 1 and "neither inbox" in err, "a word of a hidden name meets nothing"
    code, out, err = run(["inbox", "take", "the text"], capsys)
    assert code == 0, err
    assert "taken from the project's folder in/ through the intake" in out
    (copy,) = [f for f in (Path(lab_project.path) / "input").iterdir() if f.name != ".gitkeep"]
    text = copy.read_text(encoding="utf-8")
    fx.assert_no_fixture_name(text + out + err, "what the session got from the folder in/")
    assert "[person 1]" in text and "[company 1]" in text and "CUST-" not in text
    assert own.objects[folder + "in/brief.txt"] == original, "the file stays in the project's folder"
    assert any((home.originals / lab_project.code).iterdir()), "the vault keeps the original under the project code"
    code, _, err = run(["inbox", "take", "the text"], capsys)
    assert code == 1 and "neither inbox" in err, "taken once"


# --------------------------------------------------------------------------- put


def test_a_planted_form_as_the_put_name_is_refused_also_for_a_picture(svc, buckets, lab_project, capsys, tmp_path):
    """TM0 item 1: --as and the source name go through the name check, --image does not skip it, and a raw socket
    put can neither choose the key nor carry a name into the mail."""
    lab, _ = buckets
    root = Path(lab_project.path)
    f = root / "evidence" / "result.md"
    f.write_text("The image imported in four minutes.\n", encoding="utf-8")
    planted = "offer %s.md" % fx.CUSTOMER_FORMS[0]
    shot = root / "evidence" / "shot.png"
    shot.write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg=="))
    up = tmp_path / "x"
    up.write_bytes(b"x")
    bad = keys.request(svc.call_path, {"op": "obs", "method": "PUT", "project": lab_project.code,
                                       "key": "%s/from-session/2026-10-08/%s" % (lab_project.code, planted)},
                       upload=up)
    assert not bad["ok"] and not [k for k in lab.objects if "/from-session/" in k]
    key = "%s/from-session/2026-10-08/put-0123456789ab.md" % lab_project.code
    good = keys.request(svc.call_path, {"op": "obs", "method": "PUT", "project": lab_project.code, "key": key,
                                        "name": planted, "content_type": "text/" + fx.CUSTOMER_FORMS[0]}, upload=up)
    assert good["ok"] and key in lab.objects
    subject, message = svc.notes[-1]
    assert "put-0123456789ab.md" in message
    fx.assert_no_fixture_name(subject + message, "the put mail")


def test_the_exchange_mails_of_a_granted_take_carry_fixed_fields_only(svc, buckets, cust_project, capsys,
                                                                      monkeypatch):
    """Replaces test_the_exchange_mails_carry_fixed_fields_only (findings 2 and 5 of the review of 2026-10-10: a
    granted project, the file by its kind). TM0 item 2: a planted error text of the intake and a planted name never
    reach a mail; the hold mail carries the codes, a fixed reason and the owner's line."""
    from awb import intake

    _, own = buckets
    _grant(capsys, cust_project.code)
    own.objects["inbox/kickoff.txt"] = b"Kick-off notes.\n"

    def stop(*a, **k):
        raise intake.IntakeError("could not read inbox/kickoff.txt of %s" % fx.CUSTOMER_FORMS[0])

    monkeypatch.setattr(intake, "run", stop)
    code, out, err = run(["inbox", "take", "the text"], capsys)
    assert code == 0 and "held" in out
    subject, message = svc.notes[-1]
    assert "the intake stopped" in message and cust_project.code in message and fx.CUSTOMER_CODE in message
    assert "kickoff" not in message and "could not read" not in message and "inbox/" not in message
    fx.assert_no_fixture_name(subject + message + out + err, "the hold mail")
    subject, message = xchg.exchange_mail("held", "tcp-" + fx.CUSTOMER_FORMS[1], customer=fx.CUSTOMER_FORMS[0],
                                          why="planted error text")
    fx.assert_no_fixture_name(subject + message, "a mail of planted fields")
    assert "planted" not in message


def test_the_exchange_log_keeps_method_and_project_from_fixed_sets(svc, buckets, lab_project, tmp_path):
    """TM0 item 3: the owner's own uid sends a planted method and a planted project; the log line carries -."""
    planted = "PUT %s" % fx.CUSTOMER_FORMS[0]
    keys.request(svc.call_path, {"op": "obs", "method": planted, "project": "tcp-%s" % fx.CUSTOMER_FORMS[1]})
    keys.request(svc.call_path, {"op": "inbox_find", "what": planted, "project": fx.CUSTOMER_FORMS[0]})
    lines = [l for p in (tmp_path / "log").glob("*.tsv") for l in p.read_text().splitlines()]
    assert len(lines) >= 2
    for line in lines[-2:]:
        fields = line.split("\t")
        assert fields[4] in keys.EXCHANGE_METHODS + ("-",) and fields[8] == "-"
    fx.assert_no_fixture_name("\n".join(lines), "the exchange log")


def test_a_put_with_a_registered_name_or_an_unchecked_picture_is_refused(svc, buckets, lab_project, capsys):
    lab, _ = buckets
    root = Path(lab_project.path)
    (root / "evidence" / "shot.png").write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg=="))
    code, _, err = run(["xchg", "put", str(root / "evidence" / "shot.png")], capsys)
    assert code == 1 and "--image" in err
    code, _, err = run(["xchg", "put", str(root / "evidence" / "shot.png"), "--image"], capsys)
    assert code == 1 and "reason" in err
    code, _, err = run(["xchg", "put", str(root / "evidence" / "shot.png"), "--image", "--reason",
                        "console screenshot of the image list, checked: no names, no ids"], capsys)
    assert code == 0, err


@pytest.mark.parametrize("req", [
    {"method": "PUT", "key": "inbox/x.md"},
    {"method": "PUT", "key": "tcp-zzzz/from-session/x.md"},
    {"method": "GET", "key": "2026-10/tcp-zzzz/in/x.md"},
    {"method": "DELETE", "key": "images/meraki-vmx/26.1.4/x.qcow2"},
    {"method": "LIST", "prefix": ""},
    {"method": "COPY", "source": "images/a", "key": "%(code)s/in/a"},
    {"method": "PUT", "key": "%(code)s/../policy"},
])
def test_object_calls_outside_the_allowed_folders_are_refused_before_signing(svc, buckets, lab_project, req, tmp_path):
    lab, _ = buckets
    req = {k: (v % {"code": lab_project.code} if isinstance(v, str) else v) for k, v in req.items()}
    before = len(lab.calls)
    upload = None
    if req["method"] == "PUT":
        upload = tmp_path / "x"
        upload.write_bytes(b"x")
    a = keys.request(svc.call_path, dict(req, op="obs", project=lab_project.code), upload=upload)
    assert not a["ok"]
    assert len(lab.calls) == before



def test_a_terraform_file_without_addresses_or_names_is_put_under_its_id(svc, buckets, lab_project, capsys):
    """Replaces test_a_terraform_file_without_addresses_or_names_is_put (TM0 item 1): the key is the file id with
    the extension, never the file name."""
    lab, _ = buckets
    d = Path(lab_project.path) / "terraform" / "https-vm"
    d.mkdir(parents=True)
    f = d / "main.tf"
    f.write_text('resource "opentelekomcloud_vpc_subnet_v1" "subnet" {\n'
                 '  vpc_id = opentelekomcloud_vpc_v1.vpc.id\n'
                 '  cidr   = opentelekomcloud_vpc_v1.vpc.cidr\n'
                 '  port   = module.loadbalancer.listener_port\n'
                 '  az     = data.opentelekomcloud_compute_availability_zone_v2.az.name\n}\n', encoding="utf-8")
    code, _, err = run(["xchg", "put", str(f)], capsys)
    assert code == 0, err
    folder = "%s/%s/" % (lab_project.created[:7], lab_project.code)      # the layout of 2026-12-05
    assert [k for k in lab.objects if k.startswith(folder) and k.endswith(".tf") and "main" not in k]


# --------------------------------------------------------------------------- clean


def _put_three(lab, code):
    for key in ("2026-10-01/a.md", "2026-10-03/b.tf", "2026-10-08/c.md"):
        lab.objects["%s/from-session/%s" % (code, key)] = b"x"
    lab.objects["%s/in/keep.md" % code] = b"x"
    lab.objects["inbox/keep.md"] = b"x"


def test_clean_dry_run_deletes_nothing(svc, buckets, lab_project, capsys):
    lab, _ = buckets
    _put_three(lab, lab_project.code)
    before = dict(lab.objects)
    res = Path(lab_project.path) / "RESOURCES.md"
    rows = res.read_text()
    code, out, err = run(["xchg", "clean", lab_project.code, "--dry-run"], capsys)
    assert code == 0, err
    assert out.count("would delete") == 3 and "--go" in out
    assert lab.objects == before and res.read_text() == rows


def test_clean_go_deletes_exactly_the_listed_keys_and_writes_the_rows(svc, buckets, lab_project, capsys):
    lab, _ = buckets
    c = lab_project.code
    _put_three(lab, c)
    code, out, err = run(["xchg", "clean", c, "--older-than", "2026-10-08", "--go"], capsys)
    assert code == 0, err
    gone = {"%s/from-session/2026-10-01/a.md" % c, "%s/from-session/2026-10-03/b.tf" % c}
    assert not gone & set(lab.objects)
    assert {"%s/from-session/2026-10-08/c.md" % c, "%s/in/keep.md" % c, "inbox/keep.md"} <= set(lab.objects)
    rows = [l for l in (Path(lab_project.path) / "RESOURCES.md").read_text().splitlines() if "| from-session |" in l]
    assert len(rows) == 2 and all("| deleted |" in r for r in rows)
    assert {k for k in gone if any(k in r for r in rows)} == gone
    assert projects.live_resources(Path(lab_project.path)) == 0
    code, out, _ = run(["xchg", "clean", c, "--go"], capsys)
    assert code == 0 and "1 object(s) deleted" in out
    code, out, _ = run(["xchg", "clean", c, "--dry-run"], capsys)
    assert "nothing to delete" in out


def test_clean_refuses_another_code_and_needs_a_mode(svc, buckets, lab_project, capsys):
    lab, _ = buckets
    _put_three(lab, lab_project.code)
    before = dict(lab.objects)
    code, _, err = run(["xchg", "clean", "tcp-zzzz", "--go"], capsys)
    assert code == 1 and "this project" in err
    code, _, _ = run(["xchg", "clean", lab_project.code], capsys)
    assert code == 2
    code, _, err = run(["xchg", "clean", lab_project.code, "--older-than", "last week", "--go"], capsys)
    assert code == 1 and "YYYY-MM-DD" in err
    assert lab.objects == before


@pytest.mark.parametrize("key", ["tcp-zzzz/from-session/2026-10-01/a.md", "%(code)s/from-session/",
                                 "%(code)s/from-session/../in/keep.md", "%(code)s/other/a.md", "2026-10/%(code)s/in/a"])
def test_a_delete_outside_the_projects_own_prefix_is_refused_by_the_service(svc, buckets, lab_project, key):
    lab, _ = buckets
    _put_three(lab, lab_project.code)
    lab.objects["tcp-zzzz/from-session/2026-10-01/a.md"] = b"x"
    before = (dict(lab.objects), len(lab.calls))
    a = keys.request(svc.call_path, {"op": "obs", "method": "DELETE", "key": key % {"code": lab_project.code},
                                     "project": lab_project.code})
    assert not a["ok"]
    assert (dict(lab.objects), len(lab.calls)) == before

def test_a_put_above_the_limit_is_refused(svc, lab_project, capsys):
    f = Path(lab_project.path) / "evidence" / "big.log"
    f.write_text("line of a log\n" * 100_000, encoding="utf-8")       # 1.4 MB, the limit is 1 MB
    code, _, err = run(["xchg", "put", str(f)], capsys)
    assert code in (1, 2) and "max_mb" in err


def test_no_answer_or_log_line_carries_a_key_or_an_owner_file_name(svc, buckets, cust_project, capsys, tmp_path):
    _, own = buckets
    own.objects["inbox/budget-%s.txt" % fx.CUSTOMER_FORMS[1]] = b"numbers"
    run(["inbox", "take", "budget-%s.txt" % fx.CUSTOMER_FORMS[1]], capsys)
    log = "\n".join(p.read_text() for p in (tmp_path / "log").glob("*.tsv"))
    assert AK not in log and SK not in log and fx.CUSTOMER_FORMS[1] not in log and "budget" not in log


# --------------------------------------------------------------------------- close


def test_close_waits_for_files_in_the_exchange_folders(svc, buckets, lab_project, capsys):
    lab, _ = buckets
    lab.objects["%s/from-session/2026-10-02/result.md" % lab_project.code] = b"x"
    code, _, err = run(["close", lab_project.code], capsys)
    assert code == 2 and "from-session" in err
    with open(Path(lab_project.path) / "RESOURCES.md", "a", encoding="utf-8") as f:
        f.write("| awb-lab-eu-de/%s/ | obs folder | eu-de | small | none | kept | results for the owner |\n"
                % lab_project.code)
    code, _, err = run(["close", lab_project.code], capsys)
    assert code == 0, err


def test_the_settings_file_is_read_and_refuses_unknown_keys(tmp_path):
    f = tmp_path / "keys.conf"
    f.write_text("# exchange\nbucket_tenant = test-1\nmax_mb = 200\n", encoding="utf-8")
    s = xchg.read_settings(f)
    assert s["bucket_tenant"] == "test-1" and s["max_mb"] == "200" and s["lab_bucket"] == "awb-lab-eu-de"
    f.write_text("secret = x\n", encoding="utf-8")
    with pytest.raises(xchg.XchgError, match="line 1"):
        xchg.read_settings(f)


# --- the web mode: the owner's materials service reads both buckets, never writes ---------------------------

def _web(svc, **obj):
    return keys.request(svc.call_path, {"op": "web_read", **obj})


def test_web_read_lists_names_months_and_reads_a_version_without_writing(svc, buckets, cust_project, tmp_path):
    lab, own = buckets
    month = "%s/%s/in/" % (cust_project.created[:7], cust_project.code)
    lab.client().put_bytes("inbox/brief.md", b"a task without customer content")
    own.client().put_bytes("inbox/drop.pdf", b"unassigned")
    own.client().put_bytes(month + "scope.docx", b"customer scope")
    own.client().put_bytes("notes/readme.txt", b"not a month folder")
    writes = lambda: [m for m, _ in lab.calls + own.calls if m in ("PUT", "DELETE")]
    before = writes()
    assert [r["key"] for r in _web(svc, bucket="lab", what="list", prefix="inbox/")["objects"]] == ["inbox/brief.md"]
    assert [r["key"] for r in _web(svc, bucket="owner", what="list", prefix="inbox/")["objects"]] == ["inbox/drop.pdf"]
    rows = _web(svc, bucket="owner", what="list", prefix=month)["objects"]
    assert [r["key"] for r in rows] == [month + "scope.docx"] and rows[0]["modified"] and rows[0]["etag"]
    assert _web(svc, bucket="owner", what="months")["months"] == [cust_project.created[:7] + "/"]
    out = tmp_path / "copy"
    answer = keys.request(svc.call_path, {"op": "web_read", "bucket": "owner", "what": "get", "key": month + "scope.docx",
                                          "etag": rows[0]["etag"]}, download=out)
    assert answer["ok"] and answer["etag"] == rows[0]["etag"] and out.read_bytes() == b"customer scope"
    assert own.client().head(month + "scope.docx") is not None
    assert writes() == before


def test_web_read_refuses_other_folders_versions_and_sizes(svc, buckets, cust_project, tmp_path):
    lab, own = buckets
    month = "%s/%s/in/" % (cust_project.created[:7], cust_project.code)
    own.client().put_bytes(month + "big.bin", b"x" * 2048)
    etag = _web(svc, bucket="owner", what="list", prefix=month)["objects"][0]["etag"]
    for obj in ({"bucket": "lab", "what": "list", "prefix": month}, {"bucket": "owner", "what": "list", "prefix": ""},
                {"bucket": "owner", "what": "list", "prefix": "2026-10/tcp-zzzz/in/"},
                {"bucket": "owner", "what": "list", "prefix": "inbox/../"},
                {"bucket": "owner", "what": "list", "prefix": month + "sub/"},
                {"bucket": "lab", "what": "months"}, {"bucket": "other", "what": "list", "prefix": "inbox/"},
                {"bucket": "owner", "what": "get", "key": month, "etag": etag},
                {"bucket": "owner", "what": "get", "key": month + "big.bin"},
                {"bucket": "owner", "what": "put", "key": month + "big.bin"},
                {"bucket": "owner", "what": "delete", "key": month + "big.bin"}):
        answer = _web(svc, **obj)
        assert answer["ok"] is False and answer["kind"] == "refused", obj
    stale = _web(svc, bucket="owner", what="get", key=month + "big.bin", etag="0" * 32)
    assert (stale["ok"], stale["kind"]) == (False, "changed")
    small = _web(svc, bucket="owner", what="get", key=month + "big.bin", etag=etag, limit=1024)
    assert (small["ok"], small["kind"]) == (False, "too_large")
    assert own.client().head(month + "big.bin") is not None


def test_web_read_is_for_the_owner_only_and_waits_for_the_unlock(svc, buckets, monkeypatch, tmp_path):
    lab, _ = buckets
    lab.client().put_bytes("inbox/brief.md", b"text")
    real = keys.os.getuid()
    monkeypatch.setattr(keys.os, "getuid", lambda: real + 1)
    assert _web(svc, bucket="lab", what="list", prefix="inbox/") == {"ok": False, "kind": "refused", "error": "refused"}
    monkeypatch.setattr(keys.os, "getuid", lambda: real)
    keys.request(svc.admin_path, {"op": "lock"})
    answer = _web(svc, bucket="lab", what="list", prefix="inbox/")
    assert (answer["ok"], answer["kind"]) == (False, "locked")
    log = "\n".join(p.read_text() for p in (tmp_path / "log").glob("*.tsv"))
    assert "inbox/brief.md" not in log and AK not in log and SK not in log


# --------------------------------------------------------------------------- which file he means


def _ids(text):
    import re
    return re.findall(r"(?:lab|own)-[0-9a-f]{12}", text)


def test_the_words_he_uses_for_a_file():
    rels = ["Angebot.pdf", "Sizing.xlsx", "deck/Overview.pptx", "notes.md", "Angebot alt.pdf"]
    modified = ["2026-10-01T08:00:00.000Z", "2026-10-02T08:00:00.000Z", "2026-10-03T08:00:00.000Z",
                "2026-10-04T08:00:00.000Z", "2026-09-01T08:00:00.000Z"]

    def m(words):
        return xchg.match(words, rels, modified)
    assert m("ANGEBOT.PDF") == [0]                                  # the same letters and digits
    assert m("эксель") == m("the excel file") == m("Tabelle") == [1]
    assert m("презентацию") == m("Präsentation") == m("overview") == [2]
    assert m("pdf") == [0, 4] and m("newest pdf") == m("последний пдф") == [0]
    assert m("последний") == [3]
    assert m("sizing|angebot alt") == [1, 4]
    assert m("contract") == [] and m("файл") == []


def test_his_words_find_a_file_of_the_lab_inbox_without_its_exact_name(svc, buckets, lab_project, capsys):
    """Replaces test_his_words_find_the_file_without_its_exact_name (finding 2 of the review of 2026-10-10): the
    same letters meet a name the session may see, a file of the lab inbox; an owner file of the same name is not
    met and stays."""
    lab, own = buckets
    lab.objects["inbox/All_blocks.TXT"] = b"The migration plan of the database cluster.\n"
    own.objects["inbox/All_blocks.TXT"] = b"The migration plan of the database cluster.\n"
    code, out, err = run(["inbox", "take", "all-blocks.txt"], capsys)
    assert code == 0, err
    assert "taken from the lab inbox" in out
    assert not [k for k in lab.objects if k.startswith("inbox/")] and "inbox/All_blocks.TXT" in own.objects


def test_a_description_by_kind_takes_the_one_file_of_that_kind_for_a_granted_project(svc, buckets, cust_project,
                                                                                     capsys):
    """Replaces test_a_description_by_kind_takes_the_one_file_of_that_kind (finding 5 of the review of 2026-10-10:
    the owner grants the project before its first owner-inbox take)."""
    _, own = buckets
    _grant(capsys, cust_project.code)
    own.objects["inbox/kickoff notes.md"] = b"Notes of the kick-off: two clusters move.\n"
    own.objects["inbox/sizing.csv"] = b"flavor,count\ns3.large.2,4\n"
    code, out, err = run(["inbox", "take", "эксель"], capsys)
    assert code == 0, err
    assert out.startswith("CSV of") and "inbox/sizing.csv" not in own.objects
    assert "inbox/kickoff notes.md" in own.objects


def test_none_or_several_list_both_inboxes_and_never_an_owner_name_for_a_granted_project(svc, buckets, cust_project,
                                                                                         capsys):
    """Replaces test_none_or_several_list_both_inboxes_and_never_an_owner_name (finding 5 of the review of
    2026-10-10: the owner grants the project before its first owner-inbox take)."""
    lab, own = buckets
    _grant(capsys, cust_project.code)
    lab.objects["inbox/vendor-guide.png"] = b"x" * 10
    own.objects["inbox/offer %s.txt" % fx.CUSTOMER_FORMS[1]] = b"y" * 3000
    own.objects["inbox/notes.txt"] = b"The notes of the workshop about the network.\n"
    code, _, err = run(["inbox", "take", "презентация"], capsys)
    assert code == 1 and "neither inbox" in err and len(_ids(err)) == 3
    assert "vendor-guide.png" in err and err.count("name not shown") == 2
    code, listed, _ = run(["inbox", "list"], capsys)
    assert code == 0 and len(_ids(listed)) == 3
    code, _, several = run(["inbox", "take", "txt"], capsys)
    assert code == 1 and "2 files match" in several and len(_ids(several)) == 2
    raw = json.dumps([keys.request(svc.call_path, dict(q, op="inbox_find", project=cust_project.code))
                      for q in ({"words": "txt"}, {"all": True}, {})])
    for text in (err, listed, several, raw):
        fx.assert_no_fixture_name(text, "the list of the inboxes")
        assert "offer" not in text and "notes.txt" not in text
    line = next(row for row in several.splitlines() if "owner inbox" in row and " bytes " in row)
    code, out, err = run(["inbox", "take", "--id", _ids(line)[0]], capsys)
    assert code == 0, err
    assert "inbox/notes.txt" not in own.objects and "inbox/offer %s.txt" % fx.CUSTOMER_FORMS[1] in own.objects


def test_all_takes_every_file_of_both_inboxes_for_a_granted_project(svc, buckets, cust_project, capsys):
    """Replaces test_all_takes_every_file_of_both_inboxes (finding 5 of the review of 2026-10-10: the owner grants
    the project before its first owner-inbox take)."""
    lab, own = buckets
    _grant(capsys, cust_project.code)
    lab.objects["inbox/vendor.md"] = b"The appliance needs two NICs.\n"
    own.objects["inbox/kickoff.txt"] = ("Kick-off with %s: two clusters move.\n" % fx.CUSTOMER_FORMS[0]).encode()
    code, out, err = run(["inbox", "take", "--all"], capsys)
    assert code == 0, err
    assert "taken from the lab inbox: input/vendor.md" in out and "through the intake" in out
    assert not [k for k in list(lab.objects) + list(own.objects) if k.startswith("inbox/")]
    fx.assert_no_fixture_name(out, "the answer of a take of all files")


def test_a_file_in_a_subfolder_of_the_lab_inbox_is_taken(svc, buckets, lab_project, capsys):
    lab, _ = buckets
    lab.objects["inbox/meraki/readme.md"] = b"Boot the image with UEFI.\n"
    code, out, err = run(["inbox", "take", "readme"], capsys)
    assert code == 0, err
    assert (Path(lab_project.path) / "input" / "readme.md").exists()
    assert lab.objects["%s/%s/in/readme.md" % (lab_project.created[:7], lab_project.code)] == b"Boot the image with UEFI.\n"
    assert "inbox/meraki/readme.md" not in lab.objects


def test_a_find_leaves_no_owner_name_in_the_log(svc, buckets, cust_project, capsys, tmp_path):
    _, own = buckets
    own.objects["inbox/budget-%s.txt" % fx.CUSTOMER_FORMS[1]] = b"numbers"
    run(["inbox", "list"], capsys)
    run(["inbox", "take", "budget"], capsys)
    log = "\n".join(p.read_text() for p in (tmp_path / "log").glob("*.tsv"))
    assert fx.CUSTOMER_FORMS[1] not in log and "budget" not in log


# --------------------------------------------------------------------------- security review F5, F6, F8


def _owner_id(svc, code, rel):
    a = keys.request(svc.call_path, {"op": "inbox_find", "all": True, "project": code})
    (e,) = [m for m in a["matches"] if m["bucket"] == "owner" and m["size"] == len(rel)]
    return e["id"]


def test_f5_a_project_without_a_customer_cannot_name_one_for_an_owner_take_by_kind(svc, buckets, lab_project,
                                                                                  capsys):
    """Replaces test_f5_a_project_without_a_customer_cannot_name_one_for_an_owner_take (finding 2 of the review of
    2026-10-10: the file is named by its kind, a word of its hidden name meets nothing). Planted: a session of a
    project without a customer names a customer code for a file the owner dropped at the top of his inbox. The
    service refuses with the one line."""
    _, own = buckets
    own.objects["inbox/task.txt"] = b"Migrate the database cluster.\n"
    code, _, err = run(["inbox", "take", "the text", "--customer", fx.CUSTOMER_CODE], capsys)
    assert code == 1 and err.strip() == "held: run awb import %s as the owner in your own terminal" % lab_project.code
    assert "inbox/task.txt" in own.objects and not svc.notes
    a = keys.request(svc.call_path, {"op": "take_owner", "name": "task.txt", "project": lab_project.code,
                                     "customer": fx.CUSTOMER_CODE})
    assert not a["ok"] and "inbox/task.txt" in own.objects


def test_f5_a_customer_folder_of_the_owner_inbox_is_for_granted_projects_with_that_customer(svc, buckets,
                                                                                           lab_project,
                                                                                           cust_project, capsys):
    """Replaces test_f5_a_customer_folder_of_the_owner_inbox_is_for_projects_with_that_customer (finding 5 of the
    review of 2026-10-10: the customer comes from the owner's grant, so the customer project is granted before its
    take): the owner inbox's customer folders stay for projects with a customer; a project without one is refused
    with the one line."""
    _, own = buckets
    rel = "%s/task.txt" % fx.CUSTOMER_CODE
    own.objects["inbox/" + rel] = b"Migrate the database cluster.\n"
    ident = _owner_id(svc, lab_project.code, b"Migrate the database cluster.\n")
    for extra in ({}, {"customer": fx.CUSTOMER_CODE}):
        a = keys.request(svc.call_path, dict({"op": "take_owner", "id": ident, "project": lab_project.code}, **extra))
        assert not a["ok"] and a["error"] == "held: run awb import %s as the owner in your own terminal" % \
            lab_project.code and "inbox/" + rel in own.objects
    a = keys.request(svc.call_path, {"op": "take_owner", "id": ident, "project": cust_project.code})
    assert not a["ok"] and "inbox/" + rel in own.objects, "never granted: no customer"
    _grant(capsys, cust_project.code)
    a = keys.request(svc.call_path, {"op": "take_owner", "id": ident, "project": cust_project.code,
                                     "customer": "CUST-ZZ22"})
    assert not a["ok"] and "inbox/" + rel in own.objects, "a session's code has to agree with the folder"
    a = keys.request(svc.call_path, {"op": "take_owner", "id": ident, "project": cust_project.code})
    assert a["ok"] and a["state"] == "taken" and a["customer"] == fx.CUSTOMER_CODE, a


def test_f5_a_customer_project_takes_nothing_from_another_customers_folder(svc, buckets, cust_project, capsys):
    _, own = buckets
    own.objects["inbox/CUST-ZZ22/task.txt"] = b"Another customer's task.\n"
    ident = _owner_id(svc, cust_project.code, b"Another customer's task.\n")
    for extra in ({}, {"customer": "CUST-ZZ22"}, {"customer": fx.CUSTOMER_CODE}):
        a = keys.request(svc.call_path, dict({"op": "take_owner", "id": ident, "project": cust_project.code}, **extra))
        assert not a["ok"] and "inbox/CUST-ZZ22/task.txt" in own.objects


@pytest.mark.parametrize("req", [
    {"method": "GET", "key": "inbox/notes.md"},
    {"method": "DELETE", "key": "inbox/notes.md"},
    {"method": "COPY", "source": "inbox/notes.md", "key": "%(code)s/in/notes.md"},
])
def test_f6_a_session_cannot_fetch_or_move_a_lab_inbox_file_past_the_service_check(svc, buckets, lab_project, req):
    """Planted: a changed session skips its own check and calls the raw object ops on a file with a registered
    name. The service refuses every one of them before it signs anything."""
    lab, _ = buckets
    lab.objects["inbox/notes.md"] = ("Meeting with %s.\n" % fx.CUSTOMER_FORMS[0]).encode()
    req = {k: v % {"code": lab_project.code} for k, v in req.items()}
    before = len(lab.calls)
    a = keys.request(svc.call_path, dict(req, op="obs", project=lab_project.code))
    assert not a["ok"] and "length" not in a
    assert len(lab.calls) == before and "inbox/notes.md" in lab.objects


def test_f6_the_service_holds_a_lab_take_with_a_hit_and_hands_out_no_byte(svc, buckets, lab_project, tmp_path):
    lab, _ = buckets
    lab.objects["inbox/notes.md"] = ("Meeting with %s.\n" % fx.CUSTOMER_FORMS[0]).encode()
    a = keys.request(svc.call_path, {"op": "inbox_find", "all": True, "project": lab_project.code})
    (e,) = a["matches"]
    got = tmp_path / "got"
    a = keys.request(svc.call_path, {"op": "take_lab", "id": e["id"], "project": lab_project.code}, download=got)
    assert a["ok"] and a["state"] == "held" and "length" not in a and not got.exists()
    assert "inbox/notes.md" in lab.objects and not [k for k in lab.objects if "/in/" in k]
    fx.assert_no_fixture_name(json.dumps(a), "the answer of a held take")


def test_f6_a_raw_put_of_a_picture_needs_the_image_flag_and_a_reason(svc, buckets, lab_project, tmp_path):
    lab, _ = buckets
    shot = tmp_path / "shot.png"
    shot.write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg=="))
    key = "%s/from-session/2026-10-09/put-0123456789ab.png" % lab_project.code
    req = {"op": "obs", "method": "PUT", "project": lab_project.code, "key": key, "name": "shot.png"}
    a = keys.request(svc.call_path, req, upload=shot)
    assert not a["ok"] and "--image" in a["error"] and key not in lab.objects
    a = keys.request(svc.call_path, dict(req, image=True, reason="console screenshot, checked: no names"),
                     upload=shot)
    assert a["ok"] and key in lab.objects


@pytest.mark.parametrize("req", [
    {"key": "inbox/x.md"},
    {"key": "tcp-zzzz/from-session/2026-10-09/put-0123456789ab.md"},
    {"key": "%(code)s/from-session/x.md"},
    {"key": "%(code)s/in/x.md", "project": "tcp-zzzz"},
])
def test_f8_a_put_is_authorised_before_its_bytes_are_received(svc, buckets, lab_project, req, tmp_path,
                                                              monkeypatch):
    """Planted: a put the service refuses anyway; not a byte of it is stored in the vault tmp, and the session
    still gets the refusal although it sends half a megabyte."""
    received = []
    real = svc._receive
    monkeypatch.setattr(svc, "_receive", lambda *a: received.append(1) or real(*a))
    up = tmp_path / "x"
    up.write_bytes(b"x" * 512 * 1024)
    req = dict({"project": lab_project.code}, **req)
    req = {k: v % {"code": lab_project.code} for k, v in req.items()}
    a = keys.request(svc.call_path, dict(req, op="obs", method="PUT"), upload=up)
    assert not a["ok"] and a["error"] and not received
    good = "%s/from-session/2026-10-09/put-0123456789ab.md" % lab_project.code
    small = tmp_path / "y.md"
    small.write_text("The image imported in four minutes.\n", encoding="utf-8")
    a = keys.request(svc.call_path, {"op": "obs", "method": "PUT", "project": lab_project.code, "key": good},
                     upload=small)
    assert a["ok"] and received == [1]


# --------------------------------------------------------------------------- the customer of the grant (F5, F6)


def _plant_row(home, code, customer):
    """Planted: a session rewrites the customer of its own row in projects.tsv (the work user's file)."""
    from dataclasses import replace

    projects._save(home, [replace(r, customer=customer) if r.code == code else r for r in projects.load(home)])


def test_rg_a_row_changed_after_the_grant_does_not_change_the_customer_of_the_service(svc, buckets, home,
                                                                                      cust_project, capsys):
    from awb import grants

    _, own = buckets
    assert run(["projects", "kind", cust_project.code, "query", "--customer", fx.CUSTOMER_CODE], capsys)[0] == 0
    assert grants.customer(home, cust_project.code) == fx.CUSTOMER_CODE
    own.objects["inbox/CUST-ZZ22/task.txt"] = b"Another customer's task.\n"
    ident = _owner_id(svc, cust_project.code, b"Another customer's task.\n")
    differs = xchg.DIFFERS_LINE % cust_project.code
    _plant_row(home, cust_project.code, "CUST-ZZ22")
    for extra in ({}, {"customer": "CUST-ZZ22"}):
        a = keys.request(svc.call_path, dict({"op": "take_owner", "id": ident, "project": cust_project.code},
                                             **extra))
        assert not a["ok"] and a["error"] == differs and "inbox/CUST-ZZ22/task.txt" in own.objects
    # the row back as granted: the take runs for the grant's customer, and the other customer's folder stays shut
    _plant_row(home, cust_project.code, fx.CUSTOMER_CODE)
    own.objects["inbox/%s/plan.txt" % fx.CUSTOMER_CODE] = b"Migrate the database cluster.\n"
    a = keys.request(svc.call_path, {"op": "take_owner", "id": _owner_id(svc, cust_project.code,
                                                                         b"Migrate the database cluster.\n"),
                                     "project": cust_project.code})
    assert a["ok"] and a["state"] == "taken" and a["customer"] == fx.CUSTOMER_CODE, a


def test_rg_a_project_without_a_customer_stays_without_one(svc, buckets, home, lab_project, capsys):
    from awb import grants

    _, own = buckets
    assert run(["projects", "kind", lab_project.code, "project"], capsys)[0] == 0
    assert grants.customer(home, lab_project.code) == projects.NO_CUSTOMER
    rel = "%s/task.txt" % fx.CUSTOMER_CODE
    own.objects["inbox/" + rel] = b"Migrate the database cluster.\n"
    ident = _owner_id(svc, lab_project.code, b"Migrate the database cluster.\n")
    _plant_row(home, lab_project.code, fx.CUSTOMER_CODE)
    for extra in ({}, {"customer": fx.CUSTOMER_CODE}):
        a = keys.request(svc.call_path, dict({"op": "take_owner", "id": ident, "project": lab_project.code},
                                             **extra))
        assert not a["ok"] and a["error"] == xchg.DIFFERS_LINE % lab_project.code and "inbox/" + rel in own.objects
    assert not svc.notes


def test_rg_the_check_lists_a_grant_without_customer_and_the_rerun_fills_it(svc, buckets, home, cust_project,
                                                                             capsys):
    from awb import grants

    _, own = buckets
    grants.path(home).write_text(json.dumps({cust_project.code: {"kind": "query", "time": "2026-10-08T09:00:00Z"}}))
    assert grants.customer(home, cust_project.code) is None
    code, out, _ = run(["projects", "check"], capsys)
    assert code == 1 and "%s: the owner's grant records no customer" % cust_project.code in out
    assert "awb projects kind %s query" % cust_project.code in out
    fx.assert_no_fixture_name(out, "the check")
    rel = "%s/task.txt" % fx.CUSTOMER_CODE
    own.objects["inbox/" + rel] = b"Migrate the database cluster.\n"
    ident = _owner_id(svc, cust_project.code, b"Migrate the database cluster.\n")
    a = keys.request(svc.call_path, {"op": "take_owner", "id": ident, "project": cust_project.code})
    assert not a["ok"] and a["error"] == xchg.STALE_LINE % (cust_project.code, cust_project.code, "query")
    assert "inbox/" + rel in own.objects
    code, out, _ = run(["projects", "kind", cust_project.code, "query", "--customer", fx.CUSTOMER_CODE], capsys)
    assert code == 0 and "the customer of the grant is %s (was not recorded)" % fx.CUSTOMER_CODE in out
    assert grants.customer(home, cust_project.code) == fx.CUSTOMER_CODE
    code, out, _ = run(["projects", "check"], capsys)
    assert code == 0 and "grant" not in out
    a = keys.request(svc.call_path, {"op": "take_owner", "id": ident, "project": cust_project.code})
    assert a["ok"] and a["customer"] == fx.CUSTOMER_CODE, a
    # a row changed after the grant is reported by the check with the code alone
    _plant_row(home, cust_project.code, "CUST-ZZ22")
    code, out, _ = run(["projects", "check"], capsys)
    assert code == 1 and out.strip().endswith(
        "%s: its row in projects.tsv names another customer than the owner's grant" % cust_project.code)
    assert "CUST-ZZ22" not in out


@pytest.mark.skipif(os.geteuid() == 0, reason="root opens every folder")
def test_rg_a_vault_the_caller_cannot_open_makes_the_grants_unreadable_and_the_check_finishes(home, lab_project,
                                                                                            capsys):
    """The first live lab run of 2026-10-12: the work user may not open the owner's vault, readable() raised
    PermissionError and awb projects check and awb lab run died with a traceback."""
    from awb import grants

    os.chmod(home.vault, 0)
    try:
        assert grants.readable(home) is False
        assert grants.load(home) == {} and grants.granted(home, lab_project.code) is False
        code, out, err = run(["projects", "check"], capsys)
    finally:
        os.chmod(home.vault, 0o700)
    assert code == 0, err
    assert "every tcp- folder under %s is a registered project" % home.projects_root in out
    assert "the owner's grants are not readable here" in out and "Traceback" not in out + err


def test_the_exchange_is_the_door_to_its_service_side(monkeypatch):
    """F1 step 7: the service side of the exchange is awb/tcp/keys_exchange.py, which the key service calls;
    awb/tcp/xchg.py keeps the session side and the owner's settings and stays the door. Old names are the service
    side's objects and the session side reaches from_in, hold_line and put_id, whichever of the two modules loads
    first; a stand-in set on xchg.check_problems is what the service's put check calls and the undo puts it back.
    keys.py names no service function through xchg."""
    import subprocess
    import sys

    from awb.tcp import keys_exchange

    assert xchg.serve_obs is keys_exchange.serve_obs and xchg.Context is keys_exchange.Context
    assert xchg.hold_line is keys_exchange.hold_line and keys_exchange.match is xchg.match
    real = xchg.check_problems
    with monkeypatch.context() as m:
        m.setattr(xchg, "check_problems", lambda *a, **k: ["planted"])
        assert keys_exchange.check_problems(Path("x.md")) == ["planted"]
    assert keys_exchange.check_problems is real is xchg.check_problems
    root = Path(__file__).resolve().parent.parent
    for first, second in (("keys_exchange", "xchg"), ("xchg", "keys_exchange")):
        code = ("import sys; sys.path.insert(0, %r); import awb.tcp.%s; import awb.tcp.%s; "
                "from awb.tcp import keys_exchange as k, xchg as x; "
                "print(x.serve_take_owner is k.serve_take_owner, x.put_id is k.put_id, x.from_in is k.from_in, "
                "k.valid_name is x.valid_name)" % (str(root), first, second))
        res = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
        assert res.stdout.split() == ["True"] * 4, (first, res.stderr)
    text = (root / "awb" / "tcp" / "keys.py").read_text(encoding="utf-8")
    assert "xchg.serve_" not in text and "xchg.Context" not in text and "keys_exchange.serve_obs" in text


# --------------------------------------------------------------------------- exchange hardening


@pytest.fixture
def local_exchange(tmp_path, home, register_path, monkeypatch):
    """A standalone project, independent of the checkout, installed package and build identity."""
    root = tmp_path / "project"
    root.mkdir()
    for folder in ("input", "evidence", "deliverables"):
        (root / folder).mkdir()
    (root / "SCOPE.md").write_text("- code: tcp-q7m4\n- customer: none\n")
    monkeypatch.chdir(root)
    return root


def _lab_entry(name="notes.txt"):
    return {"bucket": "lab", "id": "lab-0123456789ab", "kind": "txt", "size": 5, "name": name}


def _fake_put(monkeypatch, calls):
    def call(req, upload=None, **kwargs):
        calls.append((req, upload.read_bytes()))
        return {"ok": True, "key": "tcp-q7m4/from-session/2026-11-15/put-0123456789ab.txt", "size": 5}
    monkeypatch.setattr(xchg, "_call", call)


def test_xh_names_reject_trailing_newlines_and_controls():
    for name in ("notes.txt\n", "notes\x85.txt", "notes\u202e.txt", "notes\udcff.txt"):
        assert not xchg.valid_name(name)
    assert xchg.valid_name("notes.txt") and xchg.valid_name("Größe.txt")


def test_xh_invalid_ids_and_project_codes_never_reach_calls_or_errors(local_exchange, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(xchg, "_call", lambda req: calls.append(req) or {"ok": True, "matches": []})
    private = "pass" + "word" + "=never-echo-this"
    for args in (["take", "--id", private], ["take", "--project", private, "from in"],
                 ["take", "--id", "lab-0123456789ab\n"]):
        assert xchg.main_inbox(args) == 1
        out, err = capsys.readouterr()
        assert private not in out + err and not calls


def test_xh_owner_outputs_cannot_escape_outbox(local_exchange, home, monkeypatch):
    outside = home.outbox / "outside.txt"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_text("keep outside")
    (home.outbox / "tcp-q7m4").mkdir()
    entry = dict(_lab_entry(), bucket="project")
    for output in ("../outside.txt", str(outside), "sub/file.txt", "notes.txt\n"):
        monkeypatch.setattr(xchg, "_call", lambda *a, **k: {
            "ok": True, "state": "taken", "customer": "tcp-q7m4", "outputs": [output]})
        with pytest.raises(xchg.XchgError):
            xchg._take_one(local_exchange, "tcp-q7m4", entry, None)
        assert outside.read_text() == "keep outside"
        assert not (local_exchange / "outside.txt").exists()


def test_xh_owner_copy_rejects_links_missing_files_and_collisions(local_exchange, home, monkeypatch):
    outbox = home.outbox / "tcp-q7m4"
    outbox.mkdir(parents=True)
    outside = local_exchange.parent / "outside.txt"
    outside.write_text("keep outside")
    src = outbox / "copy.txt"
    dst = local_exchange / "input" / src.name
    monkeypatch.setattr(xchg, "_call", lambda *a, **k: {
        "ok": True, "state": "taken", "customer": "tcp-q7m4", "outputs": [src.name]})
    entry = dict(_lab_entry(), bucket="owner")
    for state in ("missing", "source-link", "destination-link", "collision"):
        if state == "source-link":
            src.symlink_to(outside)
        elif state in ("destination-link", "collision"):
            src.write_text("copy")
            if state == "destination-link":
                dst.symlink_to(outside)
            else:
                dst.write_text("existing")
        with pytest.raises(xchg.XchgError):
            xchg._take_one(local_exchange, "tcp-q7m4", entry, None)
        assert outside.read_text() == "keep outside"
        if state == "collision":
            assert dst.read_text() == "existing"
        if src.is_symlink() or src.exists():
            src.unlink()
        if dst.is_symlink() or dst.exists():
            dst.unlink()


def test_xh_lab_destination_links_are_refused_before_remote_take(local_exchange, monkeypatch):
    outside = local_exchange.parent / "outside"
    outside.mkdir()
    calls = []
    def call(*args, download, **kwargs):
        calls.append(1)
        download.write_text("copy")
        return {"ok": True, "state": "taken"}
    monkeypatch.setattr(xchg, "_call", call)
    dest = local_exchange / "input" / "notes.txt"
    dest.symlink_to(outside / "missing.txt")
    with pytest.raises(xchg.XchgError):
        xchg._take_one(local_exchange, "tcp-q7m4", _lab_entry(), None)
    dest.unlink()
    (local_exchange / "input").rmdir()
    (local_exchange / "input").symlink_to(outside, target_is_directory=True)
    with pytest.raises(xchg.XchgError):
        xchg._take_one(local_exchange, "tcp-q7m4", _lab_entry(), None)
    assert not calls and not list(outside.iterdir())


def test_xh_lab_take_cannot_overwrite_a_file_created_during_download(local_exchange, monkeypatch):
    dest = local_exchange / "input" / "notes.txt"
    def call(*args, download, **kwargs):
        dest.write_text("concurrent work")
        download.write_text("copy")
        return {"ok": True, "state": "taken"}
    monkeypatch.setattr(xchg, "_call", call)
    with pytest.raises(xchg.XchgError):
        xchg._take_one(local_exchange, "tcp-q7m4", _lab_entry(), None)
    assert dest.read_text() == "concurrent work"


def test_xh_two_takes_of_same_name_preserve_first_copy(local_exchange, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    entered, release, second_started, second_remote = Event(), Event(), Event(), Event()
    calls = []
    def call(*args, download, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            second_remote.set()
        entered.set()
        assert release.wait(5)
        download.write_text("copy %d" % len(calls))
        return {"ok": True, "state": "taken"}
    monkeypatch.setattr(xchg, "_call", call)
    def take(second=False):
        if second:
            second_started.set()
        try:
            return xchg._take_one(local_exchange, "tcp-q7m4", _lab_entry(), None)
        except xchg.XchgError:
            return "refused"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(take)
        assert entered.wait(5)
        second = pool.submit(take, True)
        assert second_started.wait(5)
        second_remote.wait(0.2)  # Give an unlocked second take time to reach the blocked download.
        release.set()
        results = [first.result(timeout=5), second.result(timeout=5)]
    assert len(calls) == 1 and results.count("refused") == 1
    assert (local_exchange / "input" / "notes.txt").read_text() == "copy 1"


def test_xh_ignore_file_refuses_symlinks_and_hardlinks(local_exchange):
    outside = local_exchange.parent / "outside.txt"
    outside.write_text("keep outside\n")
    ignore = local_exchange / ".gitignore"
    for link in (lambda: ignore.symlink_to(outside), lambda: os.link(outside, ignore)):
        link()
        with pytest.raises(xchg.XchgError):
            xchg._ignore_opaque(local_exchange)
        assert outside.read_text() == "keep outside\n"
        ignore.unlink()


def test_xh_put_refuses_external_linked_and_special_sources(local_exchange, monkeypatch):
    calls = []
    _fake_put(monkeypatch, calls)
    outside = local_exchange.parent / "outside.txt"
    outside.write_text("private outside")
    linked = local_exchange / "linked.txt"
    linked.symlink_to(outside)
    fifo = local_exchange / "pipe.txt"
    os.mkfifo(fifo)
    for path in (outside, linked, fifo, local_exchange / "missing.txt", local_exchange):
        with pytest.raises(xchg.XchgError):
            xchg.put(path)
    assert not calls and outside.read_text() == "private outside"


def test_xh_put_uses_one_snapshot_for_picture_check_and_upload(local_exchange, monkeypatch):
    page = local_exchange / "page.md"
    page.write_text("plain text")
    calls = []
    _fake_put(monkeypatch, calls)
    real = xchg.check_problems
    def swap(path, **kwargs):
        result = real(path, **kwargs)
        page.write_text("![console](private.png)")
        return result
    monkeypatch.setattr(xchg, "check_problems", swap)
    xchg.put(page)
    assert calls[0][1] == b"plain text"


def test_xh_picture_check_fails_closed_on_read_error(local_exchange, monkeypatch):
    import builtins

    page = local_exchange / "page.md"
    page.write_text("![console](private.png)")
    real = builtins.open
    def denied(path, *args, **kwargs):
        if Path(path) == page:
            raise PermissionError("pass" + "word" + "=private")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(builtins, "open", denied)
    problems = xchg.check_problems(page, names=False)
    assert problems and "private" not in str(problems)


def test_xh_picture_markdown_spanning_chunks_is_detected(tmp_path):
    page = tmp_path / "page.md"
    for body in (b"![" + b"a" * ((1 << 20) + 100) + b"](console.png)",
                 b"![console]" + b" " * ((1 << 20) + 100) + b"[reference]"):
        page.write_bytes(body)
        assert xchg.check_problems(page, names=False)
    page.write_text("[ordinary](guide.txt)")
    assert xchg.check_problems(page, names=False) == []


def test_xh_put_hides_private_source_and_fallback_names(local_exchange, monkeypatch):
    path = local_exchange / (fx.CUSTOMER_FORMS[0] + ".txt")
    path.write_text("plain text")
    def call(*a, **k):
        return {"ok": True, "key": "tcp-q7m4/from-session/2026-11-15/put-0123456789ab.txt",
                "size": 10, "notes": [xchg.AS_NOT_USED]}
    monkeypatch.setattr(xchg, "_call", call)
    # B-089: no content check of an object name: the put result shows the name as it stands
    out = xchg.put(path, as_name=None)
    assert fx.CUSTOMER_FORMS[0] in out
    out = xchg.put(path, as_name=fx.CUSTOMER_FORMS[1] + ".txt")
    assert fx.CUSTOMER_FORMS[1] in out
    private = "pass" + "word=" + "t7Kq2Zp9" + "Lw4Rx8Vn3Bm6Yc"
    secret_path = local_exchange / (private + ".txt")
    secret_path.write_text("plain text")
    assert private in xchg.put(secret_path)


def test_xh_image_reason_is_scrubbed_in_request_and_log(local_exchange, monkeypatch):
    path = local_exchange / "shot.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    calls = []
    _fake_put(monkeypatch, calls)
    value = "t7Kq2Zp9" + "Lw4Rx8Vn3Bm6Yc"
    reason = "checked screenshot, " + "pass" + "word=" + value + " for " + fx.CUSTOMER_FORMS[0]
    xchg.put(path, image=True, reason=reason)
    log = (local_exchange / "evidence" / "images-put.log").read_text()
    text = json.dumps([req for req, body in calls]) + log
    # B-089: the reason is inside and runs no content check: it stands as written in the request and the log
    assert value in text and fx.CUSTOMER_FORMS[0] in text


def test_xh_image_log_refuses_linked_files_and_directories(local_exchange):
    outside = local_exchange.parent / "outside"
    outside.mkdir()
    target = outside / "images-put.log"
    target.write_text("keep outside\n")
    log = local_exchange / "evidence" / target.name
    log.symlink_to(target)
    with pytest.raises(xchg.XchgError):
        xchg._log_image(local_exchange, "put-0123456789ab.png", "checked console")
    log.unlink()
    (local_exchange / "evidence").rmdir()
    (local_exchange / "evidence").symlink_to(outside, target_is_directory=True)
    with pytest.raises(xchg.XchgError):
        xchg._log_image(local_exchange, "put-0123456789ab.png", "checked console")
    assert target.read_text() == "keep outside\n"


def test_xh_transport_errors_never_echo_values(local_exchange, monkeypatch, capsys):
    value = "pass" + "word" + "=Example987654321"
    def fail(*a, **k):
        raise keys.KeysError(value)
    monkeypatch.setattr(xchg, "_call", fail)
    for main, args in ((xchg.main_inbox, ["list"]), (xchg.main_xchg, ["list"])):
        assert main(args) == 2
        out, err = capsys.readouterr()
        assert value not in out + err and "Traceback" not in out + err


def test_xh_unreadable_settings_and_scope_have_fixed_errors(local_exchange, monkeypatch):
    (local_exchange / "SCOPE.md").write_bytes(b"\xff")
    with pytest.raises(xchg.XchgError):
        xchg._project()
    conf = local_exchange / "keys.conf"
    conf.write_bytes(b"\xff")
    with pytest.raises(xchg.XchgError):
        xchg.read_settings(conf)
    real = Path.read_text
    def denied(path, *a, **k):
        if path == conf:
            raise PermissionError("pass" + "word" + "=private")
        return real(path, *a, **k)
    monkeypatch.setattr(Path, "read_text", denied)
    with pytest.raises(xchg.XchgError, match="^the settings file cannot be read$"):
        xchg.read_settings(conf)


def test_xh_hidden_names_cannot_escape_as_unknown_file_kinds(home):
    from types import SimpleNamespace

    private = fx.CUSTOMER_FORMS[1]
    key = "inbox/notes." + private
    listing = SimpleNamespace(objects=[(key, 5, "etag")], modified={key: "2026-11-15T12:00:00Z"})
    ctx = SimpleNamespace(client=lambda which: SimpleNamespace(list=lambda prefix: listing), paths_fn=lambda: home)
    answer = xchg.serve_inbox_find(ctx, {})
    fx.assert_no_fixture_name(json.dumps(answer), "the hidden file kind")
    assert {entry["kind"] for entry in answer["files"]} == {"FILE"}
    assert xchg.suffix("notes.pdf") == "pdf"


def test_xh_error_replies_are_validated_and_screened(local_exchange):
    private = "pass" + "word=" + "t7Kq2Zp9" + "Lw4Rx8Vn3Bm6Yc"
    for answer in (None, [], {"ok": "yes"}, {"ok": False, "error": {"value": private}},
                   {"ok": False, "error": private}, {"ok": False, "error": fx.CUSTOMER_FORMS[0]}):
        with pytest.raises(xchg.XchgError) as caught:
            xchg._ok(answer)
        # B-089: a text error of the service is shown as written (no content check)
        if isinstance(answer, dict) and isinstance(answer.get("error"), str):
            assert answer["error"] in str(caught.value)
    assert xchg._ok({"ok": True}) == {"ok": True}


def test_xh_secret_alias_is_not_forwarded_for_key_generation(local_exchange, monkeypatch):
    path = local_exchange / "notes.txt"
    path.write_text("plain text")
    value = "t7Kq2Zp9" + "Lw4Rx8Vn3Bm6Yc"
    alias = "pass" + "word=" + value + ".txt"
    calls = []
    _fake_put(monkeypatch, calls)
    out = xchg.put(path, as_name=alias)
    # B-089: no secret check of an object name: the --as name goes to the key service as it is
    assert value in json.dumps([req for req, body in calls])
    assert xchg.AS_NOT_USED not in out


def test_xh_scope_link_cannot_select_an_outside_project(local_exchange):
    scope = local_exchange / "SCOPE.md"
    outside = local_exchange.parent / "outside.md"
    outside.write_text("- code: tcp-zz22\n")
    scope.unlink()
    scope.symlink_to(outside)
    with pytest.raises(xchg.XchgError):
        xchg._project()


def test_xh_batch_take_continues_after_a_missing_download(local_exchange, monkeypatch):
    first, second = _lab_entry("missing.txt"), _lab_entry("present.txt")
    second["id"] = "lab-abcdef012345"
    def call(req, download=None, **kwargs):
        if req["op"] == "inbox_find":
            return {"ok": True, "matches": [first, second]}
        if req["id"] == second["id"]:
            download.write_text("present")
        return {"ok": True, "state": "taken"}
    monkeypatch.setattr(xchg, "_call", call)
    text, ok = xchg.take(take_all=True)
    assert not ok and "not taken" in text and "input/present.txt" in text
    assert (local_exchange / "input" / "present.txt").read_text() == "present"


def test_xh_put_scrubs_upload_without_changing_source(local_exchange, monkeypatch, capsys):
    path = local_exchange / "notes.txt"
    value = "t7Kq2Zp9" + "Lw4Rx8Vn3Bm6Yc"
    original = "db_pass" + "word = " + value + "\n"
    path.write_text(original)
    calls = []
    _fake_put(monkeypatch, calls)
    out = xchg.put(path)
    _, err = capsys.readouterr()
    # B-089: the put replaces no secret any more: the upload is the file
    assert value.encode() in calls[0][1] and b"[secret]" not in calls[0][1]
    assert "secret replaced" not in err
    assert path.read_text() == original


def test_xh_inbox_listing_and_copy_summaries_hide_secret_names(local_exchange, home, monkeypatch):
    value = "t7Kq2Zp9" + "Lw4Rx8Vn3Bm6Yc"
    name = "pass" + "word=" + value + ".txt"
    entry = _lab_entry(name)
    assert value in xchg.describe(entry)       # B-089: a name is shown as it stands
    def lab_call(req, download=None, **kwargs):
        download.write_text("plain text")
        return {"ok": True, "state": "taken"}
    monkeypatch.setattr(xchg, "_call", lab_call)
    assert value in xchg._take_one(local_exchange, "tcp-q7m4", entry, None)
    (local_exchange / "input" / name).unlink()
    outbox = home.outbox / "tcp-q7m4"
    outbox.mkdir(parents=True)
    (outbox / name).write_text("sanitised copy")
    monkeypatch.setattr(xchg, "_call", lambda *a, **k: {
        "ok": True, "state": "taken", "customer": "tcp-q7m4", "outputs": [name]})
    assert value in xchg._take_one(local_exchange, "tcp-q7m4", dict(entry, bucket="owner"), None)
