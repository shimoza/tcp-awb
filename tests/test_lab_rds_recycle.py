"""B-119: the end of a lab run named an RDS instance removed right after its DELETE, while TCP keeps it in the RDS
recycle bin for the retention period (seen on run run-20261208-083519-989w of tcp-j5sy, dev ask 2026-12-08-tcp-j5sy-1).

After the delete of an RDS instance the end reads GET /v3/{project_id}/recycle-instances?offset=0&limit=50 once. An
instance in that list is reported as "in the RDS recycle bin until DATE" and its RESOURCES.md row is set to deleted with
the note "in recycle bin until DATE"; one not in the list is plain removed; a list that cannot be read leaves plain
removed with a note that says so. The end never purges the recycle bin.

The platform is a stand-in function in place of labadmin._http and the client end gets a stubbed answer of the key
service, so no TCP socket is used. Every id and date here is invented."""
from __future__ import annotations

import json

import pytest

from awb import labclient
from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_end_lts_iam import Api
from tests.test_lr_lab_runs import LAB, P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

INSTANCE = "%032x" % 0x5a17c0de + "in01"
OTHER = "%032x" % 0x0b0e + "in01"
UNTIL = "2026-12-15T08:35:19+0000"
RECYCLE = "/v3/%s/recycle-instances" % P_DE


class RdsApi(Api):
    """The stand-in platform with an RDS recycle bin: `bin` the rows of its list, `bin_status` its HTTP status."""

    def __init__(self):
        super().__init__()
        self.bin: list[dict] = []
        self.bin_status = 200
        self.urls: list[str] = []

    def __call__(self, method, url, headers, data, timeout=0):
        self.urls.append("%s %s" % (method, url))
        path = "/" + url.split("?")[0].partition("//")[2].partition("/")[2]
        if method == "GET" and path == RECYCLE:
            self.sent.append((method, path))
            if self.bin_status != 200:
                return self.bin_status, {}, b'{"error_code": "DBS.000001"}'
            return 200, {}, json.dumps({"instances": self.bin, "total_count": len(self.bin)}).encode()
        return super().__call__(method, url, headers, data, timeout)


@pytest.fixture
def api(monkeypatch):
    a = RdsApi()
    monkeypatch.setattr(labadmin, "_http", a)
    return a


def _made(svc, uid, api) -> str:
    run = run_op(svc, uid, "start")["run"]
    api.answers["instances"] = (202, {"instance": {"id": INSTANCE, "name": "lr-rds"}, "job_id": "j" * 32})
    api.answers["action"] = (204, {})
    made = lab_call(svc, uid, "POST", "rds", "/v3/{project_id}/instances", run, body={"name": "lr-rds"})
    assert made["ok"] and made["created"] == ["rds instances"], made
    api.live.add("/v3/%s/instances/%s" % (P_DE, INSTANCE))
    return run


def test_an_instance_in_the_recycle_list_is_reported_with_its_date(session, api):
    svc, uid = session
    run = _made(svc, uid, api)
    api.bin = [{"id": OTHER, "retained_until": "2026-12-11T00:00:00+0000"}, {"id": INSTANCE, "retained_until": UNTIL}]
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["removed"] == [] and ended["failed"] == [], ended
    assert ended["recycled"] == [{"label": "rds instances", "name": "lr-rds", "id": INSTANCE,
                                  "until": "2026-12-15"}], ended
    assert [p for m, p in api.sent if m == "GET" and p == RECYCLE] == [RECYCLE]
    assert any(u.startswith("GET ") and RECYCLE in u and "offset=0" in u and "limit=50" in u for u in api.urls)
    assert not [u for u in api.urls if "recycle" in u and not u.startswith("GET ")], "the end never purges the bin"
    from awb import labruns

    record = next(r for r in labruns.load_runs(svc.paths_fn()) if r["id"] == run)
    entry = next(c for c in record["created"] if labadmin.entry_id(c) == INSTANCE)
    assert (entry["state"], entry["recycle_until"]) == ("recycled", "2026-12-15")
    assert labruns.leftovers(record) == [] and labruns.attention(svc.paths_fn()) == []
    status = [c for r in run_op(svc, uid, "status")["runs"] for c in r["left"]]
    assert status == [], "a recycled instance is never listed as live"


def test_an_instance_not_in_the_recycle_list_is_plain_removed(session, api):
    svc, uid = session
    _made(svc, uid, api)
    api.bin = [{"id": OTHER, "retained_until": UNTIL}]
    ended = run_op(svc, uid, "end")
    assert ended["removed"] == [{"label": "rds instances", "name": "lr-rds"}] and ended["recycled"] == [], ended


def test_a_failed_recycle_read_leaves_removed_with_a_note(session, api):
    svc, uid = session
    _made(svc, uid, api)
    api.bin_status = 500
    ended = run_op(svc, uid, "end")
    assert ended["recycled"] == [] and ended["removed"] == [
        {"label": "rds instances", "name": "lr-rds", "note": "the recycle bin could not be read"}], ended


def test_a_delete_of_another_service_reads_no_recycle_bin(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["groups"] = (201, {"log_group_id": INSTANCE[:32]})
    lab_call(svc, uid, "POST", "lts", "/v2/{project_id}/groups", run, body={})
    api.live.add("/v2/%s/groups/%s" % (P_DE, INSTANCE[:32]))
    ended = run_op(svc, uid, "end")
    assert len(ended["removed"]) == 1 and "note" not in ended["removed"][0], ended
    assert not [u for u in api.urls if "recycle" in u]


# --------------------------------------------------------------------------- the client: words and the row


HEAD = ("| handle | id | type | region | cost class | expiry | state | note |\n"
        "|---|---|---|---|---|---|---|---|\n")
RUN = "run-20261208-083519-q7m4"


def _folder(tmp_path, rows: str):
    folder = tmp_path / "projects" / PROJECT
    (folder / "notes" / "lab-runs").mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n" % (PROJECT, PROJECT), encoding="utf-8")
    (folder / "RESOURCES.md").write_text("# Resources of %s\n\n%s%s" % (PROJECT, HEAD, rows), encoding="utf-8")
    return folder


def _end(monkeypatch, folder, answer: dict) -> int:
    monkeypatch.setattr(labclient, "_request", lambda req, root=None, fds=(): dict(answer, ok=True, run=RUN))
    monkeypatch.setattr(labclient, "_event", lambda *a, **k: None)
    return labclient._end(folder, PROJECT, LAB)


def test_the_client_names_the_recycle_bin_and_writes_the_row_note(tmp_path, monkeypatch, capsys):
    folder = _folder(tmp_path, "| rds-1 | %s | rds instance | eu-de | - | - | live | test stand |\n" % INSTANCE)
    code = _end(monkeypatch, folder, {"created": 1, "removed": [], "failed": [], "kept": [],
                                      "recycled": [{"label": "rds instances", "name": "lr-rds", "id": INSTANCE,
                                                    "until": "2026-12-15"}]})
    out = capsys.readouterr().out
    assert code == labclient.EXIT_OK
    assert "created 1, removed 0, failed 0, kept 0, in the RDS recycle bin 1" in out, out
    assert "  recycled rds instances lr-rds: in the RDS recycle bin until 2026-12-15" in out, out
    row = next(line for line in (folder / "RESOURCES.md").read_text(encoding="utf-8").splitlines()
               if line.startswith("| rds-1 |"))
    assert "| deleted |" in row and "in recycle bin until 2026-12-15" in row and "| live |" not in row, row
    assert "in the RDS recycle bin until 2026-12-15" in (folder / "notes" / "lab-runs" / (RUN + ".log")).read_text(
        encoding="utf-8")


def test_the_client_shows_the_note_of_an_unread_recycle_bin(tmp_path, monkeypatch, capsys):
    folder = _folder(tmp_path, "")
    _end(monkeypatch, folder, {"created": 1, "failed": [], "kept": [], "recycled": [],
                               "removed": [{"label": "rds instances", "name": INSTANCE,
                                            "note": "the recycle bin could not be read"}]})
    out = capsys.readouterr().out
    assert "created 1, removed 1, failed 0, kept 0\n" in out, out
    assert "  removed  rds instances %s (the recycle bin could not be read)" % INSTANCE in out, out


def test_mark_deleted_without_until_keeps_the_plain_note(tmp_path):
    folder = _folder(tmp_path, "| rds-1 | %s | rds instance | eu-de | - | - | live | - |\n" % INSTANCE)
    assert labclient.mark_deleted(folder, RUN, [{"handle": "rds-1", "id": INSTANCE}]) == ["rds-1"]
    text = (folder / "RESOURCES.md").read_text(encoding="utf-8")
    assert "| deleted | deleted in lab run %s |" % RUN in text and "recycle" not in text, text
