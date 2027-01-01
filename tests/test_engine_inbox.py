"""Integration tests for the request inbox in the engine."""

import json

import pytest

from aak.engine import Engine


@pytest.fixture
def eng(git_project, state_home):
    """Create an engine with minimal config for inbox testing."""
    (git_project / "aak.toml").write_text(
        """
[agent]
cmd = ["echo", "test"]

[worktree]
enabled = false
"""
    )
    (git_project / "AGENTS.md").write_text("# Test\n")
    (git_project / "skills").mkdir(exist_ok=True)
    (git_project / "skills" / "standards").mkdir(exist_ok=True)
    (git_project / "skills" / "standards" / "SKILL.md").write_text("# Standards\n")
    (git_project / "skills" / "implement").mkdir(exist_ok=True)
    (git_project / "skills" / "implement" / "SKILL.md").write_text("# Implement\n")
    (git_project / "skills" / "tdd").mkdir(exist_ok=True)
    (git_project / "skills" / "tdd" / "SKILL.md").write_text("# TDD\n")
    engine = Engine(git_project)
    engine.home.mkdir(parents=True, exist_ok=True)
    return engine


def test_submit_request_creates_record(eng):
    """Engine.submit_request() writes to docs/requests.jsonl."""
    record = eng.submit_request("Add a new feature", source="test")

    assert record["id"].startswith("REQ-")
    assert record["text"] == "Add a new feature"
    assert record["source"] == "test"
    assert record["status"] == "pending"

    requests_path = eng.root / "docs" / "requests.jsonl"
    assert requests_path.exists()


def test_get_inbox_returns_pending(eng):
    """Engine.get_inbox() returns pending requests."""
    eng.submit_request("Request 1")
    eng.submit_request("Request 2")

    pending = eng.get_inbox()
    assert len(pending) == 2
    assert pending[0]["text"] == "Request 1"
    assert pending[1]["text"] == "Request 2"


def test_drain_inbox_creates_tickets_with_scope(eng):
    """Engine.drain_inbox() converts scoped requests to tickets."""
    tickets_path = eng.root / "docs" / "tickets.json"
    tickets_path.write_text(json.dumps([]))

    eng.submit_request(
        "New feature request",
        metadata={"files": ["src/feature.py"], "tests": ["tests/test_feature.py"]},
    )
    eng.submit_request(
        "Another request",
        metadata={"files": ["src/other.py"], "tests": ["tests/test_other.py"]},
    )

    created = eng.drain_inbox()

    assert len(created) == 2
    assert all(tid.startswith("T-") for tid in created)

    # Verify tickets were written with the scope they carry.
    tickets = json.loads(tickets_path.read_text())
    assert len(tickets) == 2
    assert tickets[0]["files"] == ["src/feature.py"]
    assert tickets[0]["tests"] == ["tests/test_feature.py"]
    assert tickets[0]["source_request"].startswith("REQ-")
    assert tickets[1]["files"] == ["src/other.py"]


def test_drain_inbox_keeps_unscoped_requests_pending(eng):
    """Requests without metadata.files/tests stay pending; scope is never fabricated."""
    tickets_path = eng.root / "docs" / "tickets.json"
    tickets_path.write_text(json.dumps([]))

    eng.submit_request("Vague request with no scope")

    created = eng.drain_inbox()

    # No ticket created, request stays pending.
    assert created == []
    assert len(eng.get_inbox()) == 1
    # tickets.json untouched.
    assert json.loads(tickets_path.read_text()) == []
    # The event trail records why.
    kinds = [e["kind"] for e in eng.read_events()]
    assert "request_needs_scope" in kinds


def test_drain_inbox_partial_drain_mixed(eng):
    """Scoped requests convert; unscoped ones stay pending in the same drain."""
    tickets_path = eng.root / "docs" / "tickets.json"
    tickets_path.write_text(json.dumps([]))

    eng.submit_request("Scoped request", metadata={"files": ["a.py"], "tests": ["ta.py"]})
    eng.submit_request("Unscoped request")

    created = eng.drain_inbox()

    assert len(created) == 1
    assert len(eng.get_inbox()) == 1  # the unscoped one remains
    assert eng.get_inbox()[0]["text"] == "Unscoped request"


def test_drain_inbox_marks_requests_processed(eng):
    """Engine.drain_inbox() marks scoped requests as processed."""
    tickets_path = eng.root / "docs" / "tickets.json"
    tickets_path.write_text(json.dumps([]))

    eng.submit_request("Some request", metadata={"files": ["a.py"], "tests": ["ta.py"]})
    eng.drain_inbox()

    # Inbox should now be empty.
    pending = eng.get_inbox()
    assert len(pending) == 0


def test_drain_inbox_returns_empty_when_no_requests(eng):
    """Engine.drain_inbox() returns empty list when no pending requests."""
    created = eng.drain_inbox()
    assert created == []


def test_process_feedback_creates_tickets(eng):
    """Engine.process_feedback() converts scoped feedback to tickets."""
    feedback_path = eng.root / "docs" / "feedback.jsonl"
    feedback_path.write_text(
        json.dumps(
            {
                "id": "FB-001",
                "category": "bug",
                "description": "Fix the broken login",
                "metadata": {"files": ["src/login.py"], "tests": ["tests/test_login.py"]},
            }
        )
        + "\n"
    )

    tickets_path = eng.root / "docs" / "tickets.json"
    tickets_path.write_text(json.dumps([]))

    eng.process_feedback()

    # Verify ticket was created.
    tickets = json.loads(tickets_path.read_text())
    assert len(tickets) == 1
    assert tickets[0]["id"] == "T-001"
    assert tickets[0]["source_feedback"] == "FB-001"
    assert tickets[0]["category"] == "bug"
    assert tickets[0]["files"] == ["src/login.py"]

    # Verify feedback was marked as resolved.
    feedback = json.loads(feedback_path.read_text().strip())
    assert "resolution" in feedback
    assert "T-001" in feedback["resolution"]


def test_process_feedback_keeps_unscoped_feedback_unresolved(eng):
    """Feedback without scope stays unresolved; scope is never fabricated."""
    feedback_path = eng.root / "docs" / "feedback.jsonl"
    feedback_path.write_text(
        json.dumps(
            {
                "id": "FB-001",
                "category": "bug",
                "description": "Something is broken somewhere",
            }
        )
        + "\n"
    )

    tickets_path = eng.root / "docs" / "tickets.json"
    tickets_path.write_text(json.dumps([]))

    eng.process_feedback()

    # No ticket created; feedback stays unresolved.
    assert json.loads(tickets_path.read_text()) == []
    feedback = json.loads(feedback_path.read_text().strip())
    assert "resolution" not in feedback
    kinds = [e["kind"] for e in eng.read_events()]
    assert "feedback_needs_scope" in kinds


def test_process_feedback_skips_resolved(eng):
    """Engine.process_feedback() skips already-resolved feedback."""
    feedback_path = eng.root / "docs" / "feedback.jsonl"
    feedback_path.write_text(
        json.dumps(
            {
                "id": "FB-001",
                "category": "bug",
                "description": "Already fixed",
                "resolution": "converted to ticket T-001",
            }
        )
        + "\n"
    )

    tickets_path = eng.root / "docs" / "tickets.json"
    tickets_path.write_text(json.dumps([]))

    eng.process_feedback()

    # No ticket should be created.
    tickets = json.loads(tickets_path.read_text())
    assert len(tickets) == 0


def test_process_feedback_handles_empty_file(eng):
    """Engine.process_feedback() handles empty feedback file."""
    feedback_path = eng.root / "docs" / "feedback.jsonl"
    feedback_path.write_text("")

    # Should not raise.
    eng.process_feedback()


def test_process_feedback_handles_missing_file(eng):
    """Engine.process_feedback() handles missing feedback file."""
    # Should not raise.
    eng.process_feedback()
