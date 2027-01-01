"""Tests for the deterministic request inbox."""

import json
import time

import pytest

from aak import inbox


@pytest.fixture
def project(tmp_path):
    """Create a minimal project structure."""
    (tmp_path / "docs").mkdir()
    return tmp_path


def test_submit_creates_request_file(project):
    """submit() creates docs/requests.jsonl with the request record."""
    record = inbox.submit(project, "Add a new feature")

    assert record["id"].startswith("REQ-")
    assert record["text"] == "Add a new feature"
    assert record["status"] == "pending"
    assert record["source"] == "user"

    requests_path = project / "docs" / "requests.jsonl"
    assert requests_path.exists()
    lines = requests_path.read_text().strip().splitlines()
    assert len(lines) == 1
    stored = json.loads(lines[0])
    assert stored["id"] == record["id"]
    assert stored["text"] == "Add a new feature"


def test_submit_deduplicates_by_normalized_text(project):
    """submit() with same normalized text creates separate records but pending() deduplicates."""
    inbox.submit(project, "Add feature X")
    time.sleep(0.01)  # Ensure different timestamp
    inbox.submit(project, "add feature x")  # Same normalized text
    time.sleep(0.01)
    inbox.submit(project, "  Add   FEATURE X  ")  # Same normalized text

    pending = inbox.pending(project)
    # Only the earliest should be returned as pending.
    assert len(pending) == 1
    assert pending[0]["text"] == "Add feature X"


def test_submit_with_metadata(project):
    """submit() stores metadata correctly."""
    metadata = {"priority": "high", "ticket": "T-001"}
    record = inbox.submit(project, "Urgent fix", source="admin", metadata=metadata)

    assert record["metadata"] == metadata
    assert record["source"] == "admin"


def test_pending_returns_empty_when_no_file(project):
    """pending() returns empty list when requests.jsonl doesn't exist."""
    pending = inbox.pending(project)
    assert pending == []


def test_pending_returns_empty_when_all_processed(project):
    """pending() returns empty list when all requests are processed."""
    record = inbox.submit(project, "Some request")
    inbox.mark_processed(project, record["id"])

    pending = inbox.pending(project)
    assert pending == []


def test_mark_processed_updates_status(project):
    """mark_processed() changes status from pending to processed."""
    record = inbox.submit(project, "Some request")
    result = inbox.mark_processed(project, record["id"])

    assert result is True

    requests_path = project / "docs" / "requests.jsonl"
    stored = json.loads(requests_path.read_text().strip())
    assert stored["status"] == "processed"
    assert "processed_at" in stored


def test_mark_processed_returns_false_for_unknown_id(project):
    """mark_processed() returns False for unknown request ID."""
    result = inbox.mark_processed(project, "REQ-nonexistent")
    assert result is False


def test_mark_processed_returns_false_for_already_processed(project):
    """mark_processed() returns False for already-processed request."""
    record = inbox.submit(project, "Some request")
    inbox.mark_processed(project, record["id"])

    result = inbox.mark_processed(project, record["id"])
    assert result is False


def test_cleanup_deduplicates(project):
    """cleanup() marks duplicates and returns statistics."""
    inbox.submit(project, "Same request")
    time.sleep(0.01)
    inbox.submit(project, "same request")  # Duplicate
    time.sleep(0.01)
    inbox.submit(project, "Different request")

    stats = inbox.cleanup(project)

    assert stats["total"] == 3
    assert stats["duplicates"] == 1
    assert stats["pending"] == 2  # One duplicate marked, two unique remain

    # Verify the duplicate was marked.
    requests_path = project / "docs" / "requests.jsonl"
    records = [json.loads(line) for line in requests_path.read_text().strip().splitlines()]
    duplicate = [r for r in records if r["status"] == "duplicate"]
    assert len(duplicate) == 1
    assert duplicate[0]["duplicate_of"] is not None


def test_cleanup_returns_zeros_when_no_file(project):
    """cleanup() returns zero statistics when requests.jsonl doesn't exist."""
    stats = inbox.cleanup(project)
    assert stats == {"total": 0, "duplicates": 0, "pending": 0}


def test_normalize_collapses_whitespace():
    """_normalize() collapses multiple whitespace into single space."""
    assert inbox._normalize("  hello   world  ") == "hello world"
    assert inbox._normalize("HELLO\tWORLD\n") == "hello world"


def test_request_id_deterministic():
    """_request_id() generates same ID for same text and timestamp."""
    ts = 1234567890.0
    id1 = inbox._request_id("test", ts)
    id2 = inbox._request_id("test", ts)
    assert id1 == id2

    # Different text or timestamp produces different ID.
    assert inbox._request_id("test2", ts) != id1
    assert inbox._request_id("test", ts + 1) != id1
