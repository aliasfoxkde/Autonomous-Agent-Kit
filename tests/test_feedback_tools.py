"""Tests for the feedback capture loop: Engine.add_feedback/get_feedback,
the MCP submit_feedback/feedback tools, and the CLI feedback --add/--list."""

import json

import pytest

from aak import cli, mcp
from aak.engine import Engine


@pytest.fixture
def fb_project(git_project, state_home):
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


# ---------- Engine.add_feedback / get_feedback ----------
def test_add_feedback_appends_jsonl(fb_project):
    """add_feedback writes one JSONL item with the documented fields."""
    item = fb_project.add_feedback("Error handling is too generic", category="quality")
    assert item["id"].startswith("FB-")
    assert item["category"] == "quality"
    assert item["severity"] == "medium"
    assert item["description"] == "Error handling is too generic"
    assert item["resolution"] == ""

    path = fb_project.root / "docs" / "feedback.jsonl"
    lines = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    assert len(lines) == 1
    assert lines[0]["id"] == item["id"]


def test_add_feedback_is_idempotent(fb_project):
    """Submitting the same description twice does not create a duplicate."""
    first = fb_project.add_feedback("Same problem twice")
    second = fb_project.add_feedback("Same problem twice")
    assert first["id"] == second["id"]
    path = fb_project.root / "docs" / "feedback.jsonl"
    lines = [line for line in path.read_text().splitlines() if line.strip()]
    assert len(lines) == 1


def test_add_feedback_requires_description(fb_project):
    """add_feedback rejects an empty description."""
    with pytest.raises(ValueError):
        fb_project.add_feedback("   ")


def test_add_feedback_records_scope_metadata(fb_project):
    """metadata.files/tests are stored so process_feedback can ticket them."""
    item = fb_project.add_feedback(
        "Login crashes on empty password",
        metadata={"files": ["src/login.py"], "tests": ["tests/test_login.py"]},
    )
    assert item["metadata"]["files"] == ["src/login.py"]
    assert item["metadata"]["tests"] == ["tests/test_login.py"]


def test_get_feedback_skips_resolved(fb_project):
    """get_feedback returns only unresolved items by default."""
    fb_project.add_feedback("Unresolved item")
    resolved = fb_project.add_feedback("Resolved item")
    # Mark the second one resolved by rewriting the file.
    path = fb_project.root / "docs" / "feedback.jsonl"
    items = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    for item in items:
        if item["id"] == resolved["id"]:
            item["resolution"] = "converted to ticket T-001"
    path.write_text("\n".join(json.dumps(i) for i in items) + "\n")

    unresolved = fb_project.get_feedback()
    assert [i["description"] for i in unresolved] == ["Unresolved item"]
    everything = fb_project.get_feedback(unresolved_only=False)
    assert len(everything) == 2


def test_get_feedback_skips_malformed_lines(fb_project):
    """Malformed JSONL lines are skipped, not fatal."""
    fb_project.add_feedback("Good item")
    path = fb_project.root / "docs" / "feedback.jsonl"
    path.write_text(path.read_text() + "not json at all\n")
    items = fb_project.get_feedback()
    assert [i["description"] for i in items] == ["Good item"]


def test_add_feedback_emits_event(fb_project):
    """add_feedback records a feedback_submitted event."""
    fb_project.add_feedback("Evented feedback")
    kinds = [e["kind"] for e in fb_project.read_events()]
    assert "feedback_submitted" in kinds


# ---------- MCP tools ----------
def test_mcp_tools_list_includes_feedback_tools(fb_project):
    """tools/list advertises submit_feedback and feedback."""
    resp = mcp.handle_request({"method": "tools/list", "id": 1}, fb_project)
    names = [t["name"] for t in resp["result"]["tools"]]
    assert "submit_feedback" in names
    assert "feedback" in names


def test_mcp_submit_feedback_tool(fb_project):
    """submit_feedback captures the feedback and returns the item."""
    resp = _call(
        fb_project,
        "submit_feedback",
        {"description": "MCP captured feedback", "category": "performance", "severity": "high"},
    )
    item = json.loads(resp["result"]["content"][0]["text"])
    assert item["description"] == "MCP captured feedback"
    assert item["category"] == "performance"
    assert item["severity"] == "high"
    unresolved = fb_project.get_feedback()
    assert len(unresolved) == 1


def test_mcp_submit_feedback_requires_description(fb_project):
    """submit_feedback without description returns a JSON-RPC error."""
    resp = _call(fb_project, "submit_feedback", {})
    assert resp["error"]["code"] == -32602


def test_mcp_feedback_tool(fb_project):
    """feedback tool returns unresolved items as JSON."""
    fb_project.add_feedback("First feedback")
    fb_project.add_feedback("Second feedback")
    resp = _call(fb_project, "feedback")
    items = json.loads(resp["result"]["content"][0]["text"])
    assert [i["description"] for i in items] == ["First feedback", "Second feedback"]


def test_mcp_feedback_tool_empty(fb_project):
    """feedback tool returns an empty list when nothing is unresolved."""
    resp = _call(fb_project, "feedback")
    assert json.loads(resp["result"]["content"][0]["text"]) == []


# ---------- CLI commands ----------
@pytest.fixture
def cli_project(git_project, state_home):
    """A git project with aak.toml for CLI tests."""
    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    return git_project


def test_cli_feedback_add_captures(cli_project, capsys):
    """`aak feedback --add <text>` appends feedback."""
    rc = cli.main(["feedback", "--add", "CLI captured feedback", "--path", str(cli_project)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Feedback captured: FB-" in out
    assert "CLI captured feedback" in out

    engine = Engine(cli_project)
    unresolved = engine.get_feedback()
    assert len(unresolved) == 1
    assert unresolved[0]["description"] == "CLI captured feedback"


def test_cli_feedback_add_with_scope(cli_project, capsys):
    """`aak feedback --add --files --tests` records scope."""
    rc = cli.main(
        [
            "feedback",
            "--add",
            "Scoped CLI feedback",
            "--files",
            "src/a.py",
            "--tests",
            "tests/test_a.py",
            "--path",
            str(cli_project),
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "Scope recorded" in out

    engine = Engine(cli_project)
    item = engine.get_feedback()[0]
    assert item["metadata"]["files"] == ["src/a.py"]
    assert item["metadata"]["tests"] == ["tests/test_a.py"]


def test_cli_feedback_add_unscoped_says_so(cli_project, capsys):
    """Unscoped feedback tells the user it stays unresolved."""
    rc = cli.main(["feedback", "--add", "Unscoped CLI feedback", "--path", str(cli_project)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "stays unresolved" in out


def test_cli_feedback_list(cli_project, capsys):
    """`aak feedback --list` prints unresolved items."""
    engine = Engine(cli_project)
    engine.add_feedback("Listed feedback")
    rc = cli.main(["feedback", "--list", "--path", str(cli_project)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "1 unresolved feedback item" in out
    assert "Listed feedback" in out


def test_cli_feedback_list_empty(cli_project, capsys):
    """`aak feedback --list` reports when there is nothing unresolved."""
    rc = cli.main(["feedback", "--list", "--path", str(cli_project)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "No unresolved feedback" in out
