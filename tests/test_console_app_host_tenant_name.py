"""Console gaps 4 and 10 of 2026-11-28. Gap 4: `awb start` prints the app line with `work_ssh_host`, else
`work_host`, while the project API and the owner items read `work_host` only: once he sets `work_ssh_host` the
console named the old host. Gap 10: a tenant is tcp-NNNNN and test-NNNNN its old name (B-097); the tenant tables
showed the alias as the register holds it with no mapping. Temporary folders and invented codes only."""
from __future__ import annotations

import json
import re
from pathlib import Path

from awb import config, ownerwait, start
from awb.tcp.web import contract, projects_api, tenant_api

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / "awb" / "tcp" / "web"
CODE = "tcp-q7m4"


def conf_file(home, monkeypatch, tmp_path, text: str) -> None:
    conf = tmp_path / "paths.conf"
    conf.write_text(text + "projects = %s\n" % home.projects_root)
    monkeypatch.setenv("AWB_CONF", str(conf))


def test_the_project_api_and_the_owner_items_name_the_host_awb_start_prints(home, monkeypatch, tmp_path):
    root = home.projects_root / CODE
    root.mkdir(parents=True)
    conf_file(home, monkeypatch, tmp_path, "work_host = old-host\nwork_ssh_host = lab-host\n")
    assert start.app_ssh_host() == "lab-host"
    assert projects_api.app_for(root, home) == {"host": "lab-host", "folder": str(root)}
    assert ownerwait.project_app(home, CODE, root) == "app: SSH host lab-host, folder %s" % root
    # without work_ssh_host every one of them names work_host, as before
    conf_file(home, monkeypatch, tmp_path, "work_host = old-host\n")
    assert start.app_ssh_host() == "old-host"
    assert projects_api.app_for(root, home)["host"] == "old-host"
    assert ownerwait.project_app(home, CODE, root) == "app: SSH host old-host, folder %s" % root
    # no key at all: no destination is guessed on the console side
    conf_file(home, monkeypatch, tmp_path, "")
    assert config.app_ssh_host() == "" and projects_api.app_for(root, home) is None
    assert ownerwait.project_app(home, CODE, root) == "app: destination unavailable."
    text = contract.build()["components"]["schemas"]
    assert "work_ssh_host, else work_host" in json.dumps(text)


def test_the_tenant_answers_carry_the_name_and_the_old_alias():
    data = {"tenants": [{"alias": "test-10491", "domain_name": "OTC-EU-DE-00000000001000010491"},
                        {"alias": "tcp-10503", "domain_name": None}, {"alias": "lab-a", "domain_name": None}],
            "collected_at": None}
    rows = tenant_api.named(data)["tenants"]
    assert [(t["alias"], t["name"], t["old_alias"]) for t in rows] == [
        ("test-10491", "tcp-10491", "test-10491"), ("tcp-10503", "tcp-10503", None), ("lab-a", "lab-a", None)]
    assert data["tenants"][0].keys() == {"alias", "domain_name"}                 # the cached data stays as it is
    reader = tenant_api.reader_view(tenant_api.named(data))["tenants"][0]
    assert reader["name"] == "tcp-10491" and "domain_name" not in reader
    doc = contract.build()
    tenant = doc["components"]["schemas"]["Tenant"]
    assert {"name", "old_alias"} <= set(tenant["properties"]) and "name" not in tenant["required"]
    assert contract.check(doc) == []
    assert (REPO / "docs" / "api" / "openapi.yaml").read_text(encoding="utf-8") == contract.to_yaml(doc)


def test_the_service_answers_with_the_names(tmp_path):
    import http.client
    import threading

    class Inventory:
        def get(self, refresh=False):
            return {"tenants": [{"alias": "test-10491", "domain_name": None}], "collected_at": None}

    server = tenant_api.make_server(0, Inventory())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        c.request("GET", "/api/tenants")
        body = json.loads(c.getresponse().read())
        c.close()
    finally:
        server.shutdown()
        server.server_close()
    assert body["tenants"][0]["name"] == "tcp-10491" and body["tenants"][0]["old_alias"] == "test-10491"


def test_both_pages_show_the_name_with_the_old_alias():
    import subprocess

    portal = (WEB / "portal.html").read_text(encoding="utf-8")
    fn = re.search(r"function tname\(t\)\{.*\}\n", portal)[0]
    script = fn + """
    console.log(JSON.stringify([tname('test-10491'),tname('tcp-10503'),tname({alias:'test-10497',name:'tcp-10497'}),
      tname({alias:'tcp-10503',name:'tcp-10503'}),tname('lab-a')]));"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=15)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["tcp-10491 (was test-10491)", "tcp-10503", "tcp-10497 (was test-10497)",
                                      "tcp-10503", "lab-a"]
    assert "esc(t.alias)" not in portal and "esc(tname(t))" in portal and "esc(tname(i.tenant))" in portal
    owner = (WEB / "owner.html").read_text(encoding="utf-8")
    assert 't.name+" (was "+t.old_alias+")"' in owner
    console = " ".join((REPO / "docs" / "console.md").read_text(encoding="utf-8").split())
    assert "tcp-NNNNN (was test-NNNNN)" in console and "`work_ssh_host`, else `work_host`" in console
