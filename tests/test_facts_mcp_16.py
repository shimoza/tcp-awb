"""TCP Facts MCP server 1.6 (the steering decision of 2026-12-09, candidate S1 of the questions of 2026-12-08): the
pin of the version and of the eleven tools, which the build names in the README, the bundle manifest and the docs.
What the conflict links do is in tests/test_facts_mcp_conflicts.py."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest

from awb.tcp import dataset
from tests.test_dataset import S_ECS, S_OBS, TODAY, new

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ["tcp_facts_search", "tcp_fact_get", "tcp_service_check", "tcp_facts_changes", "tcp_flavor_find",
         "tcp_flavor_compare", "tcp_availability", "tcp_service_map", "tcp_conflicts", "tcp_price_find",
         "tcp_calculate"]


def _server():
    flag = sys.dont_write_bytecode
    try:
        from awb.tcp import tcp_facts_mcp as server
    finally:
        sys.dont_write_bytecode = flag
    return server


@pytest.fixture
def built(home, tmp_path):
    new(S_ECS, grade="live", source="live API call, eu-de")
    new(S_OBS, grade="docs", tags=["obs", "storage"])
    return dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)


def test_the_server_is_version_1_6_with_eleven_tools_and_the_build_names_them(built):
    server = _server()
    assert server.VERSION == "1.6"
    assert [t["name"] for t in server.TOOLS] == TOOLS
    assert [n for n, _ in dataset.MCPB_TOOLS] == TOOLS
    assert all(t["annotations"]["readOnlyHint"] and not t["annotations"]["openWorldHint"] for t in server.TOOLS)
    assert "eleven read-only tools" in server.__doc__
    text = (built.folder / "README.md").read_text(encoding="utf-8")
    assert "It has eleven tools" in text and "ten tools" not in text and "its eleven tools" in text
    for name in TOOLS:
        assert name in text, name
    with zipfile.ZipFile(built.folder.parent / (built.folder.name + ".mcpb")) as z:
        m = json.loads(z.read("manifest.json"))
    assert [t["name"] for t in m["tools"]] == TOOLS and "Eleven read-only tools" in m["long_description"]


def test_the_readme_and_the_docs_say_eleven_tools():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    docs = (ROOT / "docs" / "dataset.md").read_text(encoding="utf-8")
    assert "ten tools" not in readme and "eleven tools" in readme
    assert "ten tools" not in docs and "It has eleven tools (server 1.6)" in docs and "tcp_conflicts" in docs
