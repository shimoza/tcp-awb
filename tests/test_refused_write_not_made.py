"""A refused cloud write never looks made (tcp-ozho 2026-11-28: a bucket create refused with "lab write outside the
lab_writes list" was believed made for a week). `awb cloud call` exits non-zero, says that nothing was made and
records a refused create as a "not created" row of RESOURCES.md; a lab call writes a live row only for what the key
service kept after a 2xx answer. The key service is a stand-in; every code here is invented."""
from __future__ import annotations

import pytest

from awb import labclient, projects
from awb.tcp import cloud, keys

CODE = "tcp-q7m4"
TENANT = "tcp-10503"
REFUSAL = keys.LAB_WRITE_LINE % "obs"


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / CODE
    root.mkdir()
    (root / "SCOPE.md").write_text("# Scope\n\n- code: %s\n" % CODE, encoding="utf-8")
    (root / "RESOURCES.md").write_text(projects._resources(CODE), encoding="utf-8")
    monkeypatch.chdir(root)
    return root


def _answer(monkeypatch, answer):
    sent = []
    monkeypatch.setattr(keys, "call_socket", lambda: "/nonexistent.sock")
    monkeypatch.setattr(keys, "request", lambda sock, req: sent.append(req) or answer)
    return sent


def _rows(root):
    return [line for line in (root / "RESOURCES.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("| ") and not line.startswith("| handle")]


def test_a_refused_bucket_create_exits_2_and_is_recorded_not_created(project, monkeypatch, capsys):
    _answer(monkeypatch, {"ok": False, "error": REFUSAL})
    code = cloud.main(["call", "PUT", "obs", "/%s-data" % CODE, "--tenant", TENANT, "--role", "lab",
                       "--region", "eu-de"])
    err = capsys.readouterr().err
    assert code == 2
    assert REFUSAL in err
    assert "nothing was made" in err and "bucket-1" in err
    rows = _rows(project)
    assert len(rows) == 1
    cells = [c.strip() for c in rows[0].strip("|").split("|")]
    assert cells[:4] == ["bucket-1", "%s-data" % CODE, "obs bucket", "eu-de"]
    assert cells[6] == "not created"
    assert cells[7].startswith("refused on %s, " % TENANT) and "lab_writes" in cells[7]


def test_a_4xx_create_exits_1_and_is_recorded_with_its_code(project, monkeypatch, capsys):
    _answer(monkeypatch, {"ok": True, "status": 400, "data": {"code": "InvalidRequest", "message": "bad"}})
    code = cloud.main(["call", "POST", "vpc", "/v1/{project_id}/vpcs", "--tenant", TENANT, "--role", "lab"])
    err = capsys.readouterr().err
    assert code == 1 and "HTTP 400" in err and "nothing was made" in err
    cells = [c.strip() for c in _rows(project)[0].strip("|").split("|")]
    assert cells[0] == "vpc-1" and cells[2] == "vpc vpcs" and cells[6] == "not created"
    assert "HTTP 400" in cells[7] and "InvalidRequest" in cells[7]


def test_a_2xx_create_and_a_refused_read_or_tag_add_no_row(project, monkeypatch, capsys):
    _answer(monkeypatch, {"ok": True, "status": 200, "data": {}})
    assert cloud.main(["call", "PUT", "obs", "/%s-data" % CODE, "--tenant", TENANT, "--role", "lab"]) == 0
    _answer(monkeypatch, {"ok": True, "status": 400, "data": {"code": "InvalidRequest"}})
    assert cloud.main(["call", "PUT", "obs", "/%s-data" % CODE, "--tenant", TENANT, "--role", "lab",
                       "--query", "tagging="]) == 1
    _answer(monkeypatch, {"ok": False, "error": "refused"})
    assert cloud.main(["call", "GET", "ecs", "/v1/{project_id}/cloudservers/detail", "--tenant", TENANT]) == 2
    assert _rows(project) == []
    assert "nothing was made" not in capsys.readouterr().err


def test_outside_a_project_folder_the_line_still_says_nothing_was_made(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _answer(monkeypatch, {"ok": False, "error": REFUSAL})
    assert cloud.main(["call", "PUT", "obs", "/%s-data" % CODE, "--tenant", TENANT, "--role", "lab"]) == 2
    err = capsys.readouterr().err
    assert "nothing was made" in err and "nothing recorded" in err


def test_create_label_names_only_creates():
    assert cloud.create_label("PUT", "obs", "/tcp-q7m4-a", {}) == ("obs bucket", "tcp-q7m4-a")
    assert cloud.create_label("PUT", "obs", "/tcp-q7m4-a", {"tagging": [""]}) is None
    assert cloud.create_label("PUT", "obs", "/tcp-q7m4-a/key.txt", {}) is None
    assert cloud.create_label("POST", "ecs", "/v1/{project_id}/cloudservers/action", {}) is None
    assert cloud.create_label("POST", "ecs", "/v1/{project_id}/cloudservers", {})[0] == "ecs cloudservers"


# -- item 3: a lab call writes a live row only for a create the key service kept after a 2xx answer

RUN = "run-20261205-090000-ab2c"


def _lab(monkeypatch, answer):
    monkeypatch.setattr(labclient, "_request", lambda req, root=None, fds=(): answer)


def test_a_refused_keep_create_writes_no_live_row(project, monkeypatch):
    _lab(monkeypatch, {"ok": True, "status": 403, "data": {"code": "AccessDenied"}, "kept": []})
    status, _h, _b = labclient.call("PUT", "obs", "/%s-data" % CODE, tenant=TENANT, run=RUN, keep="stays for the PoC")
    assert status == 403
    assert _rows(project) == []
    _lab(monkeypatch, {"ok": False, "error": REFUSAL})
    with pytest.raises(labclient.LabClientError):
        labclient.call("PUT", "obs", "/%s-data" % CODE, tenant=TENANT, run=RUN, keep="stays for the PoC")
    assert _rows(project) == []


def test_a_kept_2xx_create_writes_one_live_row(project, monkeypatch):
    kept = {"label": "obs bucket", "id": "%s-data" % CODE, "region": "eu-de", "reason": "stays for the PoC"}
    _lab(monkeypatch, {"ok": True, "status": 200, "data": None, "kept": [kept]})
    labclient.call("PUT", "obs", "/%s-data" % CODE, tenant=TENANT, run=RUN, keep="stays for the PoC")
    labclient.call("PUT", "obs", "/%s-data" % CODE, tenant=TENANT, run=RUN, keep="stays for the PoC")
    rows = _rows(project)
    assert len(rows) == 1
    cells = [c.strip() for c in rows[0].strip("|").split("|")]
    assert cells[:3] == ["bucket-1", "%s-data" % CODE, "obs bucket"] and cells[6] == "live"


def test_a_not_created_row_never_counts_as_live(project):
    labclient.not_created_row(project, TENANT, "obs bucket", "%s-data" % CODE, "eu-de", "refused", REFUSAL)
    labclient.not_created_row(project, TENANT, "obs bucket", "%s-data" % CODE, "eu-de", "HTTP 409", "exists")
    assert [r.split("|")[1].strip() for r in _rows(project)] == ["bucket-1", "bucket-2"]
    assert projects.live_resources(project) == 0


def test_the_status_of_one_failed_obs_job_exits_2(project, monkeypatch, capsys):
    job = {"id": "job-1", "action": "put", "bucket": "%s-data" % CODE, "key": "k", "state": "failed",
           "size": 10, "done": 0, "error": "HTTP 403 AccessDenied"}
    _lab(monkeypatch, {"ok": True, "jobs": [job]})
    assert labclient.obs_main(["status", "job-1"]) == labclient.EXIT_REFUSED
    assert "was not written" in capsys.readouterr().err
    assert labclient.obs_main(["status"]) == labclient.EXIT_OK      # the list of every job stays a listing
    _lab(monkeypatch, {"ok": True, "jobs": [dict(job, state="done", done=10)]})
    assert labclient.obs_main(["status", "job-1"]) == labclient.EXIT_OK
