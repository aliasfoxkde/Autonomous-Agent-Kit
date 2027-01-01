"""Tests for the MCP submit_request/inbox tools and the CLI request/inbox commands."""

import json

import pytest

from aak import cli, mcp
from aak.engine import Engine


@pytest.fixture
def mcp_project(git_project, state_home):
    """A git project with aak.toml and isolated state home."""
    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    return Engine(git_project)


def _call(engine, name, arguments=None, req_id=1):
    return mcp.handle_request(
        {
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
            "id": req_id,
        },
        engine,
    )


# ---------- MCP tools ----------
def test_mcp_tools_list_includes_inbox_tools(mcp_project):
    """tools/list advertises submit_request and inbox."""
    resp = mcp.handle_request({"method": "tools/list", "id": 1}, mcp_project)
    names = [t["name"] for t in resp["result"]["tools"]]
    assert "submit_request" in names
    assert "inbox" in names


def test_mcp_submit_request_tool(mcp_project):
    """submit_request tool captures the request and returns the record."""
    resp = _call(mcp_project, "submit_request", {"text": "MCP captured request", "source": "mcp"})
    record = json.loads(resp["result"]["content"][0]["text"])
    assert record["text"] == "MCP captured request"
    assert record["source"] == "mcp"
    assert record["status"] == "pending"
    # The request must be visible in the inbox afterwards.
    pending = mcp_project.get_inbox()
    assert len(pending) == 1
    assert pending[0]["id"] == record["id"]


def test_mcp_submit_request_requires_text(mcp_project):
    """submit_request without text returns a JSON-RPC error."""
    resp = _call(mcp_project, "submit_request", {})
    assert resp["error"]["code"] == -32602


def test_mcp_inbox_tool(mcp_project):
    """inbox tool returns pending requests as JSON."""
    mcp_project.submit_request("First request")
    mcp_project.submit_request("Second request")
    resp = _call(mcp_project, "inbox")
    pending = json.loads(resp["result"]["content"][0]["text"])
    assert [p["text"] for p in pending] == ["First request", "Second request"]


def test_mcp_inbox_tool_empty(mcp_project):
    """inbox tool returns an empty list when nothing is pending."""
    resp = _call(mcp_project, "inbox")
    assert json.loads(resp["result"]["content"][0]["text"]) == []


# ---------- CLI commands ----------
@pytest.fixture
def cli_project(git_project, state_home):
    """A git project with aak.toml for CLI tests."""
    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    return git_project


def test_cli_request_captures(cli_project, capsys):
    """`aak request <text>` writes the request to the inbox."""
    rc = cli.main(["request", "CLI captured request", "--path", str(cli_project)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Request captured: REQ-" in out
    assert "CLI captured request" in out

    engine = Engine(cli_project)
    pending = engine.get_inbox()
    assert len(pending) == 1
    assert pending[0]["text"] == "CLI captured request"


def test_cli_request_source_flag(cli_project):
    """`aak request --source` records the source."""
    rc = cli.main(["request", "Sourced request", "--source", "ci", "--path", str(cli_project)])
    assert rc == 0
    engine = Engine(cli_project)
    pending = engine.get_inbox()
    assert pending[0]["source"] == "ci"


def test_cli_inbox_lists_pending(cli_project, capsys):
    """`aak inbox` prints pending requests."""
    engine = Engine(cli_project)
    engine.submit_request("Pending CLI request")
    rc = cli.main(["inbox", "--path", str(cli_project)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "1 pending request" in out
    assert "Pending CLI request" in out


def test_cli_inbox_empty(cli_project, capsys):
    """`aak inbox` reports an empty inbox."""
    rc = cli.main(["inbox", "--path", str(cli_project)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "empty" in out.lower()
