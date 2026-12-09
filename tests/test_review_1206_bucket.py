"""Findings G2, G3, G5, G6 and G7 of the attacker review of 2026-12-06 (bucket layout and key service).

- G2: a put deleted and put again under the same key is fetched again, since its INDEX.md row says fetched "no";
  so is a put whose fetched mark failed (awb/tcp/fetch.py, awb/tcp/keys_exchange.py PUTS).
- G3: a take into in/ looks first and never replaces an original of the same name (serve_take_lab,
  serve_take_owner).
- G5: a project row without a created date never gets a folder that moves with the month (lab_folder).
- G6: an XML body is built only for the root of its own call (obs.request_body, cloud.Client.request).
- G7: a bucket PUT that answers 409 BucketAlreadyOwnedByYou is no "not created" row (awb cloud call).

Key services, buckets and projects are the stand-ins of the other test files; every name is an invented fixture name.
"""
from __future__ import annotations

import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from awb import obs
from awb.tcp import cloud, keys_exchange, xchg
from tests import fixtures as fx
from tests.test_bk1_put_keys import MemBucket, folder, index, put, rows, write
from tests.test_bk1_put_keys import clock, lab, owner_terminal, svc  # noqa: F401 (fixtures)
from tests.test_refused_write_not_made import _answer, _rows
from tests.test_refused_write_not_made import project as res_project  # noqa: F401 (fixture)
from tests.test_xchg import cust_project, lab_project, run  # noqa: F401 (fixtures)

CODE = "tcp-q7m4"
NOW = datetime.datetime(2026, 12, 6, 14, 32, 10, tzinfo=ZoneInfo("Europe/Berlin"))


# --------------------------------------------------------------------------- G2


def test_g2_a_put_deleted_and_put_again_under_the_same_key_is_fetched_again(svc, lab, cust_project, capsys, clock,
                                                                         tmp_path, owner_terminal):
    c = cust_project.code
    put([str(write(cust_project, "sizes.csv", "first,1\n")), "--kind", "sizing"], capsys)
    key = folder(c) + "src/sizing.csv"         # a csv lies in src/ (2026-12-09), which fetch takes with --all
    into = tmp_path / "fetched"
    code, out, err = run(["fetch", c, "--all", "--into", str(into)], capsys)
    assert code == 0 and "1 new file(s)" in out, err
    code, out, err = run(["xchg", "clean", c, "--go"], capsys)
    assert code == 0 and key not in lab.objects, err
    put([str(write(cust_project, "sizes.csv", "second,2\n")), "--kind", "sizing"], capsys)
    assert key in lab.objects and rows(lab, c)[0][2] == key and rows(lab, c)[0][-1] == "no"
    code, out, err = run(["fetch", c, "--all", "--into", str(into)], capsys)
    assert code == 0 and "1 new file(s)" in out, err
    assert any(f.read_text(encoding="utf-8") == "second,2\n" for f in into.iterdir()), "the new version is here"
    assert rows(lab, c)[0][-1] != "no"
    code, out, _ = run(["fetch", c, "--all", "--into", str(into)], capsys)
    assert code == 0 and "0 new file(s)" in out, "a row marked fetched is not taken again"


def test_g2_a_put_whose_fetched_mark_failed_is_fetched_once_more(svc, lab, cust_project, capsys, clock, tmp_path,
                                                                 owner_terminal):
    c = cust_project.code
    put([str(write(cust_project, "sizes.csv", "a,b\n")), "--kind", "sizing"], capsys)
    into = tmp_path / "fetched"
    assert run(["fetch", c, "--all", "--into", str(into)], capsys)[0] == 0
    # the mark did not arrive: the row says "no" although the local record knows the key
    text = lab.objects[index(c)].decode("utf-8")
    lab.objects[index(c)] = text.replace("| none | %s |" % rows(lab, c)[0][-1], "| none | no |").encode("utf-8")
    assert rows(lab, c)[0][-1] == "no"
    code, out, err = run(["fetch", c, "--all", "--into", str(into)], capsys)
    assert code == 0 and "1 new file(s)" in out, err


def test_g2_an_old_put_without_a_row_is_still_fetched_once(svc, lab, cust_project, capsys, clock, tmp_path,
                                                           owner_terminal):
    c = cust_project.code
    lab.objects["%s/from-session/2026-10-14/put-0123456789ab.md" % c] = b"An old put.\n"
    into = tmp_path / "fetched"
    assert "1 new file(s)" in run(["fetch", c, "--into", str(into)], capsys)[1]
    assert "0 new file(s)" in run(["fetch", c, "--into", str(into)], capsys)[1]


# --------------------------------------------------------------------------- G3


class FolderBucket(MemBucket):
    """MemBucket with the common prefixes of a listing by delimiter, as OBS gives them."""

    def list(self, prefix: str = "", delimiter: str = "", page: int = 1000) -> obs.Listing:
        found = sorted(k for k in self.objects if k.startswith(prefix))
        if not delimiter:
            return super().list(prefix)
        keys, prefixes = [], []
        for k in found:
            rest = k[len(prefix):]
            if delimiter in rest:
                p = prefix + rest[:rest.index(delimiter) + 1]
                if p not in prefixes:
                    prefixes.append(p)
            else:
                keys.append((k, len(self.objects[k]), "etag"))
        return obs.Listing(keys, prefixes, {k: "2026-12-06T14:00:00.000Z" for k, _, _ in keys})


def context(home, c, created: str = ""):
    settings = dict(xchg.DEFAULTS, bucket_tenant="test-1", max_mb="1")
    return keys_exchange.Context(
        settings, lambda alias: object(), lambda bucket, keys_: c, lambda: home,
        lambda code: SimpleNamespace(code=code, customer="", created=created) if code == CODE else None,
        lambda subject, message: None)


@pytest.fixture
def now(monkeypatch):
    t = {"t": NOW}
    monkeypatch.setattr(keys_exchange, "_now", lambda: t["t"])
    return t


def _take(ctx, c, body: bytes) -> dict:
    c.objects[xchg.INBOX + "sizing.txt"] = body
    found = keys_exchange._inbox_files(ctx, "lab")
    ident = keys_exchange._file_id("lab", found[0]["key"], found[0]["etag"])
    answer, out = keys_exchange.serve_take_lab(ctx, {"project": CODE, "id": ident})
    assert answer["state"] == "taken" and out is not None
    out.unlink()
    return answer


def test_g3_a_lab_take_of_a_name_taken_before_keeps_the_first_original(home, now):
    c = MemBucket("awb-lab-eu-de")
    ctx = context(home, c, created="2026-11-02")
    first = _take(ctx, c, b"Two clusters and one load balancer.\n")
    second = _take(ctx, c, b"Three clusters and two load balancers.\n")
    taken = "2026-11/%s/in/" % CODE
    assert first["stored"] == "sizing.txt" and second["stored"] != "sizing.txt"
    assert c.objects[taken + "sizing.txt"] == b"Two clusters and one load balancer.\n", "never replaced in silence"
    assert c.objects[taken + second["stored"]] == b"Three clusters and two load balancers.\n"
    assert second["name"] == "sizing.txt", "the session keeps its file name"


def test_g3_an_owner_take_of_a_name_taken_before_keeps_the_first_original(svc, cust_project, capsys):
    from tests.test_xchg import _grant

    own = svc._obs_client("awb", None)
    _grant(capsys, cust_project.code)
    first = ("Kick-off with %s: migrate the database cluster.\n" % fx.CUSTOMER_FORMS[0]).encode()
    second = ("Kick-off with %s: migrate the file servers.\n" % fx.CUSTOMER_FORMS[0]).encode()
    own.objects["inbox/kickoff.txt"] = first
    code, out, err = run(["inbox", "take", "the text"], capsys)
    assert code == 0, err
    own.objects["inbox/kickoff.txt"] = second
    code, out, err = run(["inbox", "take", "the text"], capsys)
    if code != 0:                       # the first original in in/ matches the words too: take the inbox file by id
        ident = next(w for w in err.split() if w.startswith("own-"))
        code, out, err = run(["inbox", "take", "--id", ident], capsys)
    assert code == 0, err
    kept = {k: v for k, v in own.objects.items() if "/%s/in/kickoff" % cust_project.code in k}
    assert len(kept) == 2 and first in kept.values() and second in kept.values()
    assert own.objects[next(k for k in kept if k.endswith("/in/kickoff.txt"))] == first


def test_g3_free_in_key_gives_the_name_then_the_stamped_one(now):
    c = MemBucket("awb-lab-eu-de")
    assert keys_exchange.free_in_key(c, "2026-11/%s/in/" % CODE, "a.pdf") == "2026-11/%s/in/a.pdf" % CODE
    c.objects["2026-11/%s/in/a.pdf" % CODE] = b"x"
    c.objects["2026-11/%s/in/a.html" % CODE] = b"x"
    got = keys_exchange.free_in_key(c, "2026-11/%s/in/" % CODE, "a.pdf")
    assert got == "2026-11/%s/in/a-2026-12-06-1432.pdf" % CODE


# --------------------------------------------------------------------------- G5


def test_g5_a_row_without_created_keeps_the_folder_the_bucket_holds(home, now):
    c = FolderBucket("awb-lab-eu-de")
    c.objects["2026-10/%s/in/a.md" % CODE] = b"x"
    assert keys_exchange.lab_folder(context(home, c), CODE) == "2026-10/%s/" % CODE


def test_g5_a_row_without_created_never_moves_to_the_next_month(home, now):
    c = FolderBucket("awb-lab-eu-de")
    ctx = context(home, c)
    first = keys_exchange.lab_folder(ctx, CODE)
    assert first == "2026-12/%s/" % CODE
    c.objects[first + "doc.md"] = b"x"
    now["t"] = NOW + datetime.timedelta(days=40)
    assert keys_exchange.lab_folder(ctx, CODE) == first


def test_g5_a_row_with_created_takes_its_month(home, now):
    c = FolderBucket("awb-lab-eu-de")
    c.objects["2026-10/%s/in/a.md" % CODE] = b"x"
    assert keys_exchange.lab_folder(context(home, c, "2026-09-30"), CODE) == "2026-09/%s/" % CODE


def test_g5_folders_under_two_months_are_refused(home, now):
    c = FolderBucket("awb-lab-eu-de")
    c.objects["2026-10/%s/a.md" % CODE] = b"x"
    c.objects["2026-11/%s/b.md" % CODE] = b"x"
    with pytest.raises(xchg.XchgError):
        keys_exchange.lab_folder(context(home, c), CODE)


# --------------------------------------------------------------------------- G6

ACL = {"AccessControlPolicy": {"AccessControlList": {"Grant": [{"Permission": "READ"}]}}}
DELETE = {"Delete": {"Object": [{"Key": "a"}, {"Key": "b"}]}}


@pytest.mark.parametrize("body,method,query", [
    (ACL, "PUT", {"tagging": [""]}),
    (ACL, "PUT", {}),
    (ACL, "POST", {"delete": [""]}),
    (DELETE, "PUT", {"acl": [""]}),
    (DELETE, "POST", {}),
    (DELETE, "PUT", {}),
    ({"Tagging": {"TagSet": {"Tag": [{"Key": "a", "Value": "b"}]}}}, "PUT", {"acl": [""]}),
])
def test_g6_an_xml_body_of_another_call_is_refused(body, method, query):
    with pytest.raises(obs.OBSError):
        obs.request_body(body, method, query)


@pytest.mark.parametrize("body,method,query", [
    (ACL, "PUT", {"acl": [""]}),
    (DELETE, "POST", {"delete": [""]}),
    (DELETE, "POST", [("delete", "")]),
    ({"Tagging": {"TagSet": {}}}, "PUT", {"tagging": [""]}),
    ({"LifecycleConfiguration": {"Rule": []}}, "PUT", {"lifecycle": [""]}),
    ({"CreateBucketConfiguration": {"Location": "eu-de"}}, "PUT", {}),
])
def test_g6_an_xml_body_of_its_own_call_is_built(body, method, query):
    data, kind = obs.request_body(body, method, query)
    assert kind == "application/xml" and data.startswith(b"<" + next(iter(body)).encode())


def test_g6_a_policy_stays_json_for_its_call():
    data, kind = obs.request_body({"Statement": [{"Effect": "Deny"}]}, "PUT", {"policy": [""]})
    assert kind == "application/json"


def test_g6_a_cloud_call_never_sends_an_acl_body_on_another_call():
    c = cloud.Client(obs.Keys("AKFAKE", "sk-fake"), endpoint="http://127.0.0.1:9", timeout=1)
    with pytest.raises(cloud.CloudError) as err:
        c.request("PUT", "obs", "/%s-data" % CODE, query={"tagging": [""]}, body=ACL)
    assert "AccessControlPolicy" in str(err.value)
    with pytest.raises(cloud.CloudError) as err:
        c.request("PUT", "obs", "/%s-data" % CODE, body=DELETE)
    assert "Delete" in str(err.value)


# --------------------------------------------------------------------------- G7

OWNED = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?><Error><Code>BucketAlreadyOwnedByYou</Code>"
         "<Message>Your previous request to create the named bucket succeeded.</Message></Error>")
EXISTS = OWNED.replace("BucketAlreadyOwnedByYou", "BucketAlreadyExists")


def test_g7_a_bucket_put_that_finds_our_own_bucket_is_no_not_created_row(res_project, monkeypatch, capsys):
    _answer(monkeypatch, {"ok": True, "status": 409, "text": OWNED})
    code = cloud.main(["call", "PUT", "obs", "/%s-data" % CODE, "--tenant", "tcp-10503", "--role", "lab"])
    err = capsys.readouterr().err
    assert code == 1
    assert "exists already and is ours" in err and "nothing was made" not in err
    assert _rows(res_project) == [], "no row: the bucket is there, and this run did not make it"


def test_g7_the_owned_code_in_a_json_answer_reads_the_same(res_project, monkeypatch, capsys):
    _answer(monkeypatch, {"ok": True, "status": 409, "data": {"code": "BucketAlreadyOwnedByYou"}})
    cloud.main(["call", "PUT", "obs", "/%s-data" % CODE, "--tenant", "tcp-10503", "--role", "lab"])
    assert "exists already and is ours" in capsys.readouterr().err and _rows(res_project) == []


def test_g7_a_bucket_of_someone_else_stays_a_failure(res_project, monkeypatch, capsys):
    _answer(monkeypatch, {"ok": True, "status": 409, "text": EXISTS})
    code = cloud.main(["call", "PUT", "obs", "/%s-data" % CODE, "--tenant", "tcp-10503", "--role", "lab"])
    err = capsys.readouterr().err
    assert code == 1 and "nothing was made" in err and "is ours" not in err
    cells = [x.strip() for x in _rows(res_project)[0].strip("|").split("|")]
    assert cells[6] == "not created" and "BucketAlreadyExists" in cells[7]
