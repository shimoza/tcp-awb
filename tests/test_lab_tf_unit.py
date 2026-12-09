"""Terraform of a lab run as a uid of its own (dev ask 2026-12-09-tcp-bqxi-7): the one sudoers form of seal/setup.sh
is the command line of awb/labtfexec.py, the unit side takes only the commands and the credential of a run, the
folder goes in on standard input and the state comes back, and the egress table of that uid allows the eu-de API
hosts on 443 and nothing else. No live call: the unit is a child process with a fake terraform, nft is a stand-in.
Every name and key is invented.
"""
from __future__ import annotations

import base64
import json
import os
import pwd
import re
import subprocess
import sys
from pathlib import Path

import pytest

from awb import egress, labclient, labterraform, labtfexec
from tests.test_egress import EGRESS, FakeNft, _conf, _resolve, world  # noqa: F401
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import project  # noqa: F401
from tests.test_lr_lab_runs import LAB, fake, svc  # noqa: F401

SETUP = Path(__file__).resolve().parents[1] / "seal" / "setup.sh"
REPO = str(Path(__file__).resolve().parents[1])
UNIT_FAKE = r'''#!%s
import json, os, sys
args = sys.argv[1:]
folder = args[0].split("=", 1)[1]
cmd = args[1]
with open(os.path.join(folder, "unit-seen.jsonl"), "a") as fh:
    fh.write(json.dumps({"cmd": cmd, "has_token": bool(os.environ.get("OS_SECURITY_TOKEN")),
                         "home_in_ws": os.path.basename(os.path.commonpath([os.environ.get("HOME", "/"), folder])).startswith("awb-tf-"),
                         "keys": sorted(k for k in os.environ if k.startswith("OS_"))}) + "\n")
if cmd == "init":
    print("Terraform has been successfully initialized!")
elif cmd == "plan":
    open(os.path.join(folder, [a for a in args if a.startswith("-out=")][0].split("=", 1)[1]), "w").write("{}")
    print("Plan: 1 to add, signed with " + os.environ.get("OS_ACCESS_KEY", ""))
sys.exit(0)
''' % sys.executable


def _function(text: str, name: str) -> str:
    return re.search(r"^%s\(\) \{\n.*?^\}\n" % name, text, re.S | re.M).group(0)


def _sudoers(tmp_path) -> str:
    """The sudoers text step_tf_user writes, run in bash with the host commands stubbed."""
    body = SETUP.read_text(encoding="utf-8")
    script = "\n".join([
        "set -u",
        "TF_USER=awb-tf; TF_SUDOERS=%s/sudoers; WORK_USER=awb; BIN_LINK=/usr/local/bin/awb; dry_run=1; update=1"
        % tmp_path,
        "info() { :; }; run() { :; }; skip() { :; }; getent() { return 0; }; id() { echo 1001; }",
        "write_file() { cat; }",
        _function(body, "step_tf_user"),
        _function(body, "tf_prefix"),
        "step_tf_user",
    ])
    res = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return [ln for ln in res.stdout.splitlines() if "NOPASSWD" in ln][0]


def test_tfu_the_sudoers_form_is_the_command_line_of_the_client(tmp_path):
    line = _sudoers(tmp_path)
    assert line.startswith("#1001 ALL=(root) NOPASSWD: ")
    allowed = line.split("NOPASSWD: ", 1)[1]
    argv = labtfexec.argv("awb-tf")
    assert argv[:2] == ["sudo", "-n"] and argv[2] == "systemd-run"
    assert allowed == " ".join(["/usr/bin/systemd-run"] + argv[3:])
    assert allowed.endswith(" -- /usr/local/bin/awb lab tf-exec") and "*" not in allowed
    for prop in ("ProtectHome=yes", "PrivateTmp=yes", "NoNewPrivileges=yes", "ProtectProc=invisible",
                 "--uid=awb-tf", "--gid=awb-tf"):
        assert prop in allowed
    body = SETUP.read_text(encoding="utf-8")
    assert "tf_user = $(kept_conf tf_user \"$TF_USER\")" in body
    assert body.count("    step_tf_user\n") == 2           # the full seal and the deploy
    with pytest.raises(labtfexec.ExecError):
        labtfexec.argv("awb tf")


def _req(**over) -> dict:
    req = {"v": 1, "dir": "terraform/lz", "args": ["plan", "-input=false", "-no-color", "-out=.awb-lab-run-x.tfplan"],
           "seconds": 600, "env": {"OS_ACCESS_KEY": "TMPAKINVENTED", "OS_SECURITY_TOKEN": "tok"},
           "files": {"terraform/lz/main.tf": base64.b64encode(b"# invented\n").decode()}}
    req.update(over)
    return req


@pytest.mark.parametrize("over,word", [
    ({"args": ["init"]}, "args"),
    ({"args": ["plan", "-chdir=/etc"]}, "args"),
    ({"args": ["plan", "-var-file=/etc/x.tfvars"]}, "args"),
    ({"args": ["apply", "-auto-approve", "plan.out"]}, "args"),
    ({"env": {"TF_LOG": "trace"}}, "env"),
    ({"env": {"HTTPS_PROXY": "http://127.0.0.1:9"}}, "env"),
    ({"dir": "../outside"}, "dir"),
    ({"files": {"../x.tf": ""}}, "files"),
    ({"files": {"terraform/lz/.terraform/providers/x": ""}}, "files"),
    ({"seconds": 99999}, "seconds"),
])
def test_tfu_the_unit_takes_only_the_commands_and_the_credential_of_a_run(over, word):
    with pytest.raises(labtfexec.ExecError) as err:
        labtfexec.execute(_req(**over))
    assert word in str(err.value)


def _child(tmp_path) -> list[str]:
    """The unit as a child process: awb lab tf-exec with the fake terraform, outside the test process."""
    fake_tf = tmp_path / "unit-bin" / "terraform"
    fake_tf.parent.mkdir()
    fake_tf.write_text(UNIT_FAKE, encoding="utf-8")
    fake_tf.chmod(0o755)
    code = ("import sys; from awb import labtfexec as m; m.TERRAFORM = %r; m.MIRROR = %r; "
            "from awb.tcp import lab; sys.exit(lab.main(['tf-exec']))" % (str(fake_tf), str(tmp_path / "mirror")))
    return [sys.executable, "-c", code]


def test_tfu_the_folder_goes_in_and_the_plan_comes_back(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    folder = root / "terraform" / "lz"
    (folder / ".terraform" / "providers").mkdir(parents=True)
    (folder / ".terraform" / "providers" / "big").write_bytes(b"x" * 1000)
    (folder / "main.tf").write_text("# invented\n", encoding="utf-8")
    (root / "modules" / "net").mkdir(parents=True)
    (root / "modules" / "net" / "main.tf").write_text("# module\n", encoding="utf-8")
    (root / "secret-elsewhere.txt").write_text("not of the folder\n", encoding="utf-8")
    sent = {}

    def run(argv, input, **kw):
        sent["files"] = sorted(json.loads(input)["files"])
        return subprocess.run(_child(tmp_path), input=input, capture_output=True, timeout=60, cwd=tmp_path,
                              env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "PYTHONPATH": REPO})

    code, out, err = labtfexec.run_unit("awb-tf", root, folder, [root / "modules" / "net"],
                                        ["plan", "-input=false", "-out=.awb-lab-run-x.tfplan"],
                                        {"OS_ACCESS_KEY": "TMPAKINVENTED", "OS_SECURITY_TOKEN": "tok"}, 600, run=run)
    assert code == 0, err
    assert sent["files"] == ["modules/net/main.tf", "terraform/lz/main.tf"]      # no .terraform, nothing else
    assert b"Plan: 1 to add" in out
    assert (folder / ".awb-lab-run-x.tfplan").read_text() == "{}"                # the plan file came back
    seen = [json.loads(x) for x in (folder / "unit-seen.jsonl").read_text().splitlines()]
    assert [s["cmd"] for s in seen] == ["init", "plan"]
    assert not seen[0]["has_token"] and seen[1]["has_token"]                    # init gets no credential
    assert all(s["home_in_ws"] for s in seen)


def test_tfu_an_answer_outside_the_folder_or_behind_a_link_is_refused(tmp_path):
    folder = tmp_path / "f"
    folder.mkdir()
    with pytest.raises(labtfexec.ExecError):
        labtfexec.take_back(folder, {"../x": base64.b64encode(b"x").decode()})
    (folder / "sub").symlink_to(tmp_path)
    with pytest.raises(labtfexec.ExecError):
        labtfexec.take_back(folder, {"sub/x": base64.b64encode(b"x").decode()})
    assert not (tmp_path / "x").exists()


def test_tfu_with_tf_user_the_apply_runs_in_the_unit_and_never_as_the_session(project, fake, capsys,  # noqa: F811
                                                                             monkeypatch, tmp_path):
    folder, tf = project
    monkeypatch.setattr(labterraform, "tf_user", lambda: "awb-tf")
    direct = []
    monkeypatch.setattr(labterraform, "_cli_config", lambda home: direct.append(home) or 1 / 0)
    from tests import test_lab_terraform as t

    unit_tf = Path(t.labterraform.TERRAFORM)
    calls = []

    def run(argv, input, **kw):
        calls.append(argv)
        code = ("import sys; from awb import labtfexec as m; m.TERRAFORM = %r; "
                "from awb.tcp import lab; sys.exit(lab.main(['tf-exec']))" % str(unit_tf))
        return subprocess.run([sys.executable, "-c", code], input=input, capture_output=True, timeout=120,
                              cwd=tmp_path, env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "PYTHONPATH": REPO})

    real = labtfexec.run_unit
    monkeypatch.setattr(labtfexec, "run_unit", lambda *a, **k: real(*a, **dict(k, run=run)))
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 0
    out = capsys.readouterr().out
    assert "Apply complete!" in out and "recorded #1 terraform vpc vpcs" in out
    assert direct == [] and calls and all(c == labtfexec.argv("awb-tf") for c in calls)
    assert (tf / "terraform.tfstate.json").exists()                  # the state came back into the folder
    keys = list(fake.creds)
    secrets = keys + [v for pair in fake.creds.values() for v in pair]
    for path in [p for p in folder.rglob("*") if p.is_file()]:
        assert not any(s.encode() in path.read_bytes() for s in secrets), path


# --------------------------------------------------------------------------- the egress table of the uid


def _tf_rendered(user: str = "awb-tf") -> str:
    entries = egress.read_tf((EGRESS / "ALLOW.md").read_text(encoding="utf-8"))
    cache = {h: {a: 1.0 for a in _resolve(h)} for h in {e.dest for e in entries}}
    return egress.render_tf((EGRESS / egress.TF_TEMPLATE).read_text(encoding="utf-8"), user,
                            egress.tf_elements(entries, cache))


def test_tfu_the_list_of_the_terraform_uid_is_the_eu_de_api_on_443_and_the_work_user_keeps_none():
    text = (EGRESS / "ALLOW.md").read_text(encoding="utf-8")
    tf = egress.read_tf(text)
    hosts = {e.dest for e in tf}
    for svc_name in ("iam", "er", "vpc", "nat", "kms", "cts", "obs", "ecs", "evs", "vpn"):
        assert "%s.eu-de.otc.t-systems.com" % svc_name in hosts
    assert all(e.port == "tcp 443" and e.dest.endswith(".eu-de.otc.t-systems.com") for e in tf)
    work = egress.read_allow(text)
    assert not [e for e in work if e.set == "allow" and e.dest.endswith("t-systems.com")]
    assert not [e for e in work if e.set == "tf"]


def test_tfu_the_chain_of_the_terraform_uid_refuses_all_but_its_list_and_dns():
    text = _tf_rendered()
    assert 'meta skuid "awb-tf" jump tf' in text and "awb_egress_tf" in text
    assert "skuid \"awb\"" not in text
    chain = re.search(r"chain tf \{\n(.*?)\n    \}", text, re.S).group(1)
    rules = [x.strip() for x in chain.splitlines() if x.strip()]
    assert rules[0] == "ct state established,related ct mark 0xa0b005 accept"
    assert rules[1].startswith('oifname "lo"') and "th dport 53" in rules[1]
    assert rules[-2:] == ["meta l4proto tcp reject with tcp reset", "reject with icmpx admin-prohibited"]
    assert not [r for r in rules if r.endswith(" accept") and "443" not in r and "53" not in r and "0xa0b005 accept"
                not in r]
    assert "add element inet awb_egress_tf tf4 { 100.125.40.50" in text or "100.125.40.50" in text
    with pytest.raises(egress.EgressError):
        egress.render_tf_rules((EGRESS / egress.TF_TEMPLATE).read_text(encoding="utf-8"), "awb tf")


class FakeNftTf(FakeNft):
    def __init__(self):
        super().__init__()
        self.tf_loaded = None
        self.tf_refreshes = []

    def __call__(self, argv, input=None, capture_output=True, text=True, timeout=None):
        args = argv[1:]
        if args == ["-j", "list", "table", "inet", egress.TF_TABLE]:
            self.calls.append(args)
            if self.tf_loaded is None:
                return subprocess.CompletedProcess(argv, 1, "", "Error: No such file or directory\n")
            items = [{"counter": {"family": "inet", "table": egress.TF_TABLE, "name": "tf_refused", "packets": 3}}]
            return subprocess.CompletedProcess(argv, 0, json.dumps({"nftables": items}), "")
        if args[:1] == ["-f"] and args[1] == "-" and egress.TF_TABLE in (input or ""):
            self.calls.append(args)
            self.tf_refreshes.append(input)
            return subprocess.CompletedProcess(argv, 0, "", "")
        if args[:1] == ["-f"] and args[1] != "-" and Path(args[1]).name == egress.TF_TEMPLATE:
            self.calls.append(args)
            self.tf_loaded = Path(args[1]).read_text(encoding="utf-8")
            return subprocess.CompletedProcess(argv, 0, "", "")
        return super().__call__(argv, input, capture_output, text, timeout)


def test_tfu_the_load_adds_the_table_only_for_a_terraform_user_that_exists(world):  # noqa: F811
    host, _, clock, conf = world
    nft = host.run = FakeNftTf()
    other = next((p.pw_name for p in pwd.getpwall() if p.pw_uid not in (0, os.getuid())
                  and re.match(r"^[a-z_][a-z0-9_-]{0,31}$", p.pw_name)), None)
    if other is None:
        pytest.skip("no second user on this machine")
    _conf(conf, "tf_user = no-such-user-tf\n")
    egress.load(host)
    assert nft.tf_loaded is None and "tf" not in json.loads((host.state_dir / "status.json").read_text())
    _conf(conf, "tf_user = %s\n" % other)
    egress.load(host)
    assert nft.tf_loaded and 'meta skuid "%s" jump tf' % other in nft.tf_loaded
    st = json.loads((host.state_dir / "status.json").read_text())
    assert st["tf"]["user"] == other and st["tf"]["counters"] == {"tf_refused": 3}
    clock.t += 300
    egress.load(host)
    assert len(nft.tf_refreshes) == 1                       # the second load refreshes the sets in place
    _conf(conf, "tf_user = %s\n" % pwd.getpwuid(os.getuid()).pw_name)
    with pytest.raises(egress.EgressError):
        egress.load(host)                                   # the work user is never the Terraform user


# --------------------------------------------------------------------------- the tunnel target of a lab laptop


def test_tfu_winlab_bootstrap_names_the_host_by_name_never_by_address(tmp_path, monkeypatch, capsys):
    from awb import cli, config, winlab
    from tests.test_wl_scripts import FINGERPRINT, MACHINE, key_line

    monkeypatch.setattr(config, "is_work_user", lambda: False)
    conf = tmp_path / "conf" / "keys.conf"
    conf.parent.mkdir()
    conf.write_text("region = eu-de\n", encoding="utf-8")
    monkeypatch.setenv("AWB_KEYS_CONF", str(conf))
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    host_key, server_key = tmp_path / "h.pub", tmp_path / "s.pub"
    host_key.write_text(key_line(), encoding="ascii")
    server_key.write_text(key_line("ssh-ed25519", "root-at-host"), encoding="ascii")
    winlab.add(MACHINE, 2201, FINGERPRINT, True)
    base = ["winlab", "bootstrap", MACHINE, "--host-key", str(host_key), "--server-key", str(server_key)]
    for address in ("awb-winlab@192.0.2.10", "awb-winlab@2001:db8::1"):
        assert cli.main(base + ["--tunnel", address]) == 1
        out, err = capsys.readouterr()
        assert out == "" and ("names an address" in err or "USER@HOST" in err)
    paths = tmp_path / "paths.conf"
    paths.write_text("owner = someone\n", encoding="utf-8")
    monkeypatch.setenv("AWB_CONF", str(paths))
    assert cli.main(base) == 1
    assert "winlab_host" in capsys.readouterr().err
    paths.write_text("owner = someone\nwinlab_host = awb-host.example\n", encoding="utf-8")
    assert cli.main(base) == 0
    out = capsys.readouterr().out
    assert "$Tunnel = 'awb-winlab@awb-host.example'" in out and "192.0.2" not in out
