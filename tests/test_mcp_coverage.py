"""Coverage tests for aak/mcp.py: tool branches, climb/knowledge tools,
main() edge cases (blank lines, handler exceptions, __main__ entry)."""

import io
import json
import runpy

import pytest

from aak import mcp
from aak.core import state_dir


@pytest.fixture
def mcp_project(git_project, state_home):
    """A git project with aak.toml and isolated state home."""
    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    from aak.engine import Engine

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


def test_mcp_tickets_tool(mcp_project):
    mcp_project.state["tickets"]["T-1"] = {"status": "open"}
    resp = _call(mcp_project, "tickets")
    text = resp["result"]["content"][0]["text"]
    assert "T-1" in text


def test_mcp_climb_status_no_state(mcp_project):
    resp = _call(mcp_project, "climb_status")
    data = json.loads(resp["result"]["content"][0]["text"])
    assert data == {
        "baseline": 0.0,
        "current": 0.0,
        "best": 0.0,
        "iteration": 0,
        "stage": None,
        "plateau_count": 0,
        "moves": [],
    }


def test_mcp_climb_status_with_state(mcp_project):
    home = state_dir(mcp_project.project)
    home.mkdir(parents=True, exist_ok=True)
    (home / "climb-state.json").write_text(
        json.dumps(
            {
                "baseline": 1.0,
                "current": 2.0,
                "best": 3.0,
                "iteration": 5,
                "stage": "fix",
                "plateau_count": 1,
                "moves": [],
            }
        ),
        encoding="utf-8",
    )
    (home / "climb-memory.jsonl").write_text(
        json.dumps(
            {
                "stage": "fix",
                "dimension": "tests",
                "description": "d",
                "metric_before": 1.0,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    resp = _call(mcp_project, "climb_status")
    data = json.loads(resp["result"]["content"][0]["text"])
    assert data["baseline"] == 1.0
    assert data["iteration"] == 5
    assert len(data["moves"]) == 1


def test_mcp_climb_start(mcp_project, monkeypatch):
    from aak import climb

    monkeypatch.setattr(
        climb,
        "climb",
        lambda root, max_iterations=20, stage=None, dry_run=False, engine=None: {
            "baseline": 0.5,
            "current": 0.6,
            "best": 0.6,
            "iterations": max_iterations,
            "moves": [],
            "summary": "ok",
        },
    )
    resp = _call(
        mcp_project,
        "climb_start",
        {"max_iterations": 3, "stage": "fix", "dry_run": True},
    )
    data = json.loads(resp["result"]["content"][0]["text"])
    assert data["iterations"] == 3
    assert data["summary"] == "ok"


def test_mcp_climb_start_defaults(mcp_project, monkeypatch):
    from aak import climb

    seen = {}

    def fake_climb(root, max_iterations=20, stage=None, dry_run=False, engine=None):
        seen.update(max_iterations=max_iterations, stage=stage, dry_run=dry_run)
        return {"baseline": 0.0}

    monkeypatch.setattr(climb, "climb", fake_climb)
    resp = _call(mcp_project, "climb_start")
    assert resp["result"]["content"][0]["text"]
    assert seen == {"max_iterations": 10, "stage": None, "dry_run": False}


def test_mcp_knowledge_tool(mcp_project, state_home):
    shared = state_home / "shared"
    shared.mkdir(parents=True, exist_ok=True)
    (shared / "knowledge.jsonl").write_text(
        json.dumps(
            {
                "kind": "lesson",
                "category": "test-fail",
                "instruction": "run tests first",
                "evidence": "saw failures",
                "projects": ["p1"],
                "occurrences": 2,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    resp = _call(mcp_project, "knowledge")
    entries = json.loads(resp["result"]["content"][0]["text"])
    assert len(entries) == 1
    assert entries[0]["category"] == "test-fail"
    assert entries[0]["occurrences"] == 2


def test_mcp_knowledge_suggest(mcp_project, state_home):
    shared = state_home / "shared"
    shared.mkdir(parents=True, exist_ok=True)
    (shared / "knowledge.jsonl").write_text(
        json.dumps(
            {
                "kind": "pattern",
                "category": "io-thrash",
                "instruction": "read once",
                "evidence": "repeated reads",
                "projects": ["p1", "p2", "p3"],
                "occurrences": 3,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    resp = _call(mcp_project, "knowledge_suggest")
    suggestions = json.loads(resp["result"]["content"][0]["text"])
    assert len(suggestions) == 1
    assert "io-thrash" in suggestions[0]


def test_mcp_main_blank_line_skipped(monkeypatch, git_project):
    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["mcp", str(git_project)])
    monkeypatch.setattr("sys.stdin", ["", "   ", json.dumps({"method": "initialize", "id": 1})])
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    mcp.main()
    lines = [json.loads(line) for line in out.getvalue().strip().splitlines()]
    assert len(lines) == 1
    assert lines[0]["result"]["serverInfo"]["name"] == "aak"


def test_mcp_main_internal_error(monkeypatch, git_project):
    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["mcp", str(git_project)])
    monkeypatch.setattr("sys.stdin", [json.dumps({"method": "initialize", "id": 1})])

    def boom(request, engine):
        raise ValueError("kaboom")

    monkeypatch.setattr(mcp, "handle_request", boom)
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    mcp.main()
    lines = [json.loads(line) for line in out.getvalue().strip().splitlines()]
    assert lines[0]["error"]["code"] == -32603
    assert "kaboom" in lines[0]["error"]["message"]


@pytest.mark.filterwarnings("ignore::RuntimeWarning")
def test_mcp_main_module_entry(monkeypatch, git_project):
    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["mcp", str(git_project)])
    monkeypatch.setattr("sys.stdin", [json.dumps({"method": "initialize", "id": 1})])
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    runpy.run_module("aak.mcp", run_name="__main__")
    lines = [json.loads(line) for line in out.getvalue().strip().splitlines()]
    assert lines[0]["result"]["serverInfo"]["name"] == "aak"
