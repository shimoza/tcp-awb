"""awb/harvest.py and the stop hook: a session that called the TCP API adds what it learned to the knowledge base
by itself. The stop hook asks once per batch of calls, never in a loop and never when nothing was called."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

from awb import harvest, hooks
from tests.test_lifecycle import spawn


def tool(cmd: str) -> str:
    return json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}})


def say(text: str) -> str:
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})


def transcript(path: Path, *lines: str) -> Path:
    with open(path, "a", encoding="utf-8") as f:
        for line in lines:
            f.write(line + "\n")
    return path


def test_no_live_call_no_question(home, tmp_path):
    t = transcript(tmp_path / "t.jsonl", tool("awb kb find ecs flavor"), tool("awb price find ecs"), say("done"))
    assert harvest.due(home, t, "s1") is None


def test_live_calls_without_a_knowledge_entry_ask_once(home, tmp_path):
    t = transcript(tmp_path / "t.jsonl", tool('awb cloud call GET vpc "/v1/{project_id}/vpcs" --tenant test-1'),
                   tool("awb cloud call POST ims /v2/cloudimages/action --tenant test-1 --role lab --body b.json"))
    msg = harvest.due(home, t, "s1")
    assert msg and "2 time(s)" in msg and "awb kb add --grade live" in msg
    assert harvest.due(home, t, "s1") is None                      # the same calls never ask twice
    transcript(t, say("nothing new"))
    assert harvest.due(home, t, "s1") is None
    transcript(t, tool("awb cloud call GET ecs /v1/{project_id}/cloudservers --tenant test-1"))
    assert "1 time(s)" in harvest.due(home, t, "s1")              # a new batch asks again


def test_a_knowledge_entry_after_the_last_call_counts_as_harvested(home, tmp_path):
    t = transcript(tmp_path / "t.jsonl", tool("awb cloud call GET vpc /v1/x --tenant test-1"),
                   tool('awb kb add --scope tcp --tag ims --grade live --class api --source "live call" "..."'))
    assert harvest.due(home, t, "s2") is None
    t2 = transcript(tmp_path / "t2.jsonl", tool('awb kb add --scope tcp --tag ims --grade live "..."'),
                    tool("awb cloud call GET vpc /v1/x --tenant test-1"))
    assert harvest.due(home, t2, "s3") is not None                # an entry before the call does not count


def test_sessions_are_kept_apart_and_odd_ids_are_safe(home, tmp_path):
    t = transcript(tmp_path / "t.jsonl", tool("awb cloud call GET vpc /v1/x --tenant test-1"))
    assert harvest.due(home, t, "../../etc/x") is not None
    assert harvest.due(home, t, "other") is not None
    assert all(f.parent == home.shared / "sessions" for f in (home.shared / "sessions").glob("harvest-*"))


def run_stop(payload, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    code = hooks.main(["stop"])
    return code, capsys.readouterr().err


def test_the_stop_hook_asks_the_session_to_harvest_in_a_project(home, register_path, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(hooks, "for_this_user", lambda *a, **k: True, raising=False)
    pr = spawn(home, register_path)
    t = transcript(tmp_path / "t.jsonl", tool("awb cloud call GET vpc /v1/x --tenant test-1"))
    payload = {"cwd": pr.path, "transcript_path": str(t), "session_id": "s9"}
    code, err = run_stop(payload, monkeypatch, capsys)
    assert code == hooks.BLOCK and "Harvest before you stop" in err
    code, err = run_stop(payload, monkeypatch, capsys)
    assert code == hooks.OK and "Harvest" not in err
    # never while the client already continues because of a stop hook
    transcript(t, tool("awb cloud call GET vpc /v1/y --tenant test-1"))
    code, _ = run_stop(dict(payload, stop_hook_active=True), monkeypatch, capsys)
    assert code == hooks.OK


def test_outside_a_project_the_stop_hook_never_asks(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(hooks, "for_this_user", lambda *a, **k: True, raising=False)
    t = transcript(tmp_path / "t.jsonl", tool("awb cloud call GET vpc /v1/x --tenant test-1"))
    code, err = run_stop({"cwd": str(tmp_path), "transcript_path": str(t), "session_id": "s8"}, monkeypatch, capsys)
    assert code == hooks.OK and "Harvest" not in err


@pytest.mark.parametrize("cmd,live", [
    ("terraform apply -auto-approve", True),
    ("terraform -chdir=terraform/https-vm plan -out tf.plan", True),
    ("tofu destroy", True),
    ("terraform import opentelekomcloud_vpc_v1.this 1234", True),
    ("openstack server list", True),
    ("curl -s https://ecs.eu-de.otc.t-systems.com/v1/x", True),
    ("terraform init -upgrade", False),
    ("terraform fmt -recursive", False),
    ("terraform validate", False),
    ("curl -s https://example.org/x | grep otc.t-systems.com", False),
])
def test_terraform_and_plain_api_calls_count_as_live_work(home, tmp_path, cmd, live):
    """2026-10-06: a Terraform demo built a load balancer, a NAT gateway and a DNS record and the harvest never
    asked, because only the Workbench's own calls counted."""
    t = transcript(tmp_path / "t.jsonl", tool(cmd), say("done"))
    msg = harvest.due(home, t, "tf-%d" % abs(hash(cmd)))
    assert (msg is not None) is live, cmd
    if live:
        assert "1 time(s)" in msg and "awb kb add --grade live" in msg


def test_the_harvest_message_asks_for_a_source_kb_add_takes(home, register_path):
    """TM0 item 8: the source the message asks for (a tenant alias and a date) passes kb add; the planted source
    with a project code, the one the message asked for before, is refused."""
    import re

    from awb import kb

    assert "<project code>" not in harvest.MESSAGE
    source = re.search(r'--source "([^"]+)"', harvest.MESSAGE.replace('\\"', '"')).group(1)
    filled = source.replace("<tenant alias>", "test-1").replace("<date>", "2026-10-08")
    kb.add("The invented image service imports a qcow2 image in four minutes.", scope="tcp", tags=["ims"],
           grade="live", cls="api", source=filled, where=home, register_path=register_path)
    with pytest.raises(kb.KBError):
        kb.add("The invented image service imports a vmdk image in six minutes.", scope="tcp", tags=["ims"],
               grade="live", cls="api", source="live call on test-1, project tcp-q7m4, 2026-10-08", where=home,
               register_path=register_path)


def test_the_rule_against_real_names_reads_the_same_in_every_rule_text():
    """F5 of the leak analysis of 2026-12-22: one wording, in the harvest message and the three rule texts."""
    root = Path(__file__).resolve().parent.parent
    assert "NAME-WITH-HYPHENS" in harvest.NAME_RULE and "ecs-example" in harvest.NAME_RULE
    assert harvest.NAME_RULE in harvest.MESSAGE % 1
    for rel in ("seal/work-claude/CLAUDE.md", "plugin/skills/tcp-facts/SKILL.md", "plugin/skills/test-tenant/SKILL.md"):
        assert harvest.NAME_RULE in " ".join((root / rel).read_text(encoding="utf-8").split()), rel
