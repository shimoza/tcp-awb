"""Asks 2026-12-14-tcp-bqxi-3, -4, -6 and -7: a customer's own order of commands runs in a lab run. The state moves into
a bucket and out again (`awb lab run terraform init DIR -- -migrate-state`), a script reads the outputs of a stack
(`output DIR`), a rebuild imports the enterprise project the same run disabled, and the backend of a load balancer is a
type the end deletes. The real Terraform runs here against a stand-in for the bucket on this host; names invented."""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from awb import labclient, labterraform, labtfexec
from awb.tcp import labtf
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import PROJECT, _plan, _resource, project  # noqa: F401
from tests.test_lr_lab_runs import LAB, fake, svc  # noqa: F401

REPO = str(Path(__file__).resolve().parents[1])
KEY = {"OS_ACCESS_KEY": "TMPAKINVENTED", "AWS_ACCESS_KEY_ID": "TMPAKINVENTED", "AWS_SECRET_ACCESS_KEY": "invented-sk",
       "AWS_REQUEST_CHECKSUM_CALCULATION": "when_required", "AWS_RESPONSE_CHECKSUM_VALIDATION": "when_required"}
MAIN = 'resource "terraform_data" "a" {\n  input = "invented"\n}\noutput "er" {\n  value = terraform_data.a.output\n}\n'
BACKEND = '''terraform {
  backend "s3" {
    bucket = "%s-state"
    key    = "hub/terraform.tfstate"
    region = "eu-de"
    endpoints = { s3 = "%s" }
    use_path_style              = true
    skip_credentials_validation = true
    skip_region_validation      = true
    skip_requesting_account_id  = true
    skip_metadata_api_check     = true
    skip_s3_checksum            = true
  }
}
'''


@pytest.fixture
def bucket():
    held: dict[str, bytes] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def _answer(self, code, body=b"", **head):
            self.send_response(code)
            for k, v in head.items():
                self.send_header(k.replace("_", "-"), v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path.strip("/").count("/") == 0:
                return self._answer(200, b"<ListBucketResult><IsTruncated>false</IsTruncated></ListBucketResult>",
                                    Content_Type="application/xml")
            if path in held:
                return self._answer(200, held[path], ETag='"%s"' % hashlib.md5(held[path]).hexdigest())
            return self._answer(404, b"<Error><Code>NoSuchKey</Code></Error>", Content_Type="application/xml")

        do_HEAD = do_GET

        def do_PUT(self):
            held[self.path.split("?")[0]] = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self._answer(200, ETag='"x"')

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_port, held
    server.shutdown()


@pytest.mark.skipif(not Path(labtfexec.TERRAFORM).is_file(), reason="no terraform on this host")
def test_state_moves_into_the_bucket_is_read_there_and_comes_back(tmp_path, bucket):
    url, held = bucket
    root = tmp_path / "proj"
    folder = root / "terraform" / "hub"
    folder.mkdir(parents=True)
    (folder / "main.tf").write_text(MAIN, encoding="utf-8")
    (tmp_path / "mirror").mkdir()
    code = "import sys; from awb import labtfexec as m; m.MIRROR = %r; sys.exit(m.main())" % str(tmp_path / "mirror")

    def unit(args, env=KEY):
        def run(argv, input, **kw):
            return subprocess.run([sys.executable, "-c", code], input=input, capture_output=True, timeout=100,
                                  env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "PYTHONPATH": REPO})
        rc, out, err = labtfexec.run_unit("awb-tf", root, folder, [root / "terraform"], args, env, 600, run=run)
        assert rc == 0, out + err
        return out.decode()

    subprocess.run([labtfexec.TERRAFORM, "-chdir=%s" % folder, "apply", "-auto-approve"], check=True,
                   capture_output=True, env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)})
    assert json.loads(unit(["output", "-json", "-no-color"], {}))["er"]["value"] == "invented"
    (folder / "backend.tf").write_text(BACKEND % (PROJECT, url), encoding="utf-8")
    move = ["init", "-input=false", "-no-color", "-migrate-state", "-force-copy"]
    unit(move)
    assert list(held) == ["/%s-state/hub/terraform.tfstate" % PROJECT] and b"invented" in list(held.values())[0]
    assert (folder / "terraform.tfstate").read_bytes() == b""           # the local state is empty now
    assert labtfexec.record(labtfexec.record_of(folder))["type"] == "s3"
    assert json.loads(unit(["output", "-json", "-no-color"]))["er"]["value"] == "invented"
    (folder / "backend.tf").unlink()
    unit(move)
    assert b"invented" in (folder / "terraform.tfstate").read_bytes()
    assert (labtfexec.record(labtfexec.record_of(folder)) or {}).get("type") != "s3"
    assert json.loads(unit(["output", "-json", "-no-color"], {}))["er"]["value"] == "invented"


@pytest.mark.parametrize("over", [
    {"args": ["init", "-input=false", "-no-color", "-backend-config=x"]},
    {"args": ["init", "-input=false", "-no-color", "-get=false"]},
    {"args": ["output", "-json"]},
    {"args": ["output", "-json", "-no-color", "-state=/etc/x"]},
    {"args": ["plan", "-no-color"], "backend": "e30="},
    {"args": ["init", "-input=false", "-no-color"], "backend": base64.b64encode(b"no json").decode()},
    {"args": ["init", "-input=false", "-no-color"],
     "backend": base64.b64encode(b'{"backend": {"type": "s3", "config": {"access_key": "x"}}}').decode()},
])
def test_the_unit_refuses_any_other_init_output_or_record(over):
    from tests.test_lab_tf_unit import _req
    with pytest.raises(labtfexec.ExecError):
        labtfexec.execute(_req(**over), terraform="/bin/false", mirror="/nonexistent")


def _unit(monkeypatch, out=""):
    calls = []

    def run(cred, folder, args, home, root=None):
        calls.append((cred is not None, args))
        return 0, out, ""
    monkeypatch.setattr(labterraform, "_run", run)
    return calls


def test_init_moves_only_into_a_bucket_of_the_project_with_the_state_rights_alone(project, fake, monkeypatch, capsys):
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    calls = _unit(monkeypatch)
    asked = []
    real = labterraform._credential
    monkeypatch.setattr(labterraform, "_credential", lambda *a: asked.append(a[4]) or real(*a))
    (tf / "backend.tf").write_text(BACKEND % (PROJECT, "https://obs.example.invalid"), encoding="utf-8")
    assert labclient.run_main(["terraform", "init", "terraform/landing-zone", "--", "-migrate-state"]) == 0
    assert calls == [(True, ["init", "-input=false", "-no-color", "-migrate-state", "-force-copy"])]
    assert asked == [([], [labterraform.BACKEND_S3_TYPE])]
    (tf / "backend.tf").write_text(BACKEND % ("tcp-zzzz", "https://obs.example.invalid"), encoding="utf-8")
    assert labclient.run_main(["terraform", "init", "terraform/landing-zone"]) == 2
    assert "the state bucket of a lab run starts with" in capsys.readouterr().err
    (tf / "backend.tf").unlink()
    assert labclient.run_main(["terraform", "init", "terraform/landing-zone", "--", "-get=false"]) == 2
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone", "--", "-migrate-state"]) == 2
    assert len(calls) == 1


def test_output_is_json_alone_and_a_sensitive_value_stays_out(project, fake, monkeypatch, capsys):
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    capsys.readouterr()
    calls = _unit(monkeypatch, json.dumps({"er_instance_id": {"sensitive": False, "type": "string", "value": "a" * 32},
                                           "key": {"sensitive": True, "type": "string", "value": "invented-value"}}))
    before = len(fake.creds)
    monkeypatch.chdir(tf)                                               # a script calls it in the folder of the stack
    assert labclient.run_main(["terraform", "output", "."]) == 0
    out = capsys.readouterr().out
    data = json.loads(out)
    assert data["er_instance_id"]["value"] == "a" * 32 and data["key"]["value"] == "[sensitive]"
    assert "invented-value" not in out and calls == [(False, ["output", "-json", "-no-color"])]
    assert len(fake.creds) == before                                    # a local state needs no credential


def test_a_rebuild_imports_the_enterprise_project_of_the_same_run_only():
    ep = "opentelekomcloud_enterprise_project_v1"
    own, types = "0" * 8 + "-1111-4222-8333-" + "4" * 12, sorted(labtf.TF_DELETES)

    def check(rtype, rid, have):
        change = _resource(rtype, "%s-hub" % PROJECT, rid, actions=("update",))
        change["change"]["importing"] = {"id": rid}
        return labterraform.plan_check(_plan(change), PROJECT, have, types)
    assert check(ep, own, [own]) == []
    assert "an import adopts" in " ".join(check(ep, own, []))
    assert "an import adopts" in " ".join(check("opentelekomcloud_vpc_v1", own, [own]))


@pytest.mark.parametrize("rtype, rid, attrs, path", [
    ("opentelekomcloud_lb_member_v3", "pool-1/member-1", {"pool_id": "pool-1"}, "/pools/pool-1/members/member-1"),
    ("opentelekomcloud_lb_member_v3", "member-1", {"pool_id": "pool-1"}, "/pools/pool-1/members/member-1"),
    ("opentelekomcloud_lb_monitor_v3", "mon-1", {"pool_id": "pool-1"}, "/healthmonitors/mon-1"),
    ("opentelekomcloud_lb_policy_v3", "pol-1", {}, "/l7policies/pol-1"),
    ("opentelekomcloud_lb_rule_v3", "pol-1/rule-1", {"policy_id": "pol-1"}, "/l7policies/pol-1/rules/rule-1"),
])
def test_the_backend_of_a_load_balancer_gets_its_delete(rtype, rid, attrs, path):
    assert set(attrs) <= set(labterraform.STATE_ATTRS)
    row = labtf._rows({"resources": [{"type": rtype, "id": rid, "address": "%s.a" % rtype, "attrs": attrs}]})[0]
    e = labtf.entry(row, "eu-de", "terraform/net")
    assert e["state"] == "live" and e["delete"]["method"] == "DELETE" and e["delete"]["service"] == "elb"
    assert e["delete"]["path"] == "/v3/{project_id}/elb" + path


def test_the_end_destroys_the_folder_built_last_first(project, monkeypatch):
    folder, _tf = project
    for rel in ("terraform/first", "terraform/second"):
        labterraform._remember(folder, "run-20261214-000000-aaaa", rel)
    order = []
    monkeypatch.setattr(labterraform, "run_command", lambda a, d, **kw: order.append(Path(d).name) or 0)
    labterraform.destroy_for_end(folder, PROJECT, LAB, "run-20261214-000000-aaaa")
    assert order == ["second", "first"]
