"""Deterministic request inbox: capture, clean, and queue user requests.

This module solves the problem of user requests being lost when the AI is
focused on a step/ticket. Requests are captured deterministically (not
relying on AI memory), cleaned (deduplication, normalization), and queued
for processing. The build loop drains the inbox at step boundaries, ensuring
no request is ever dropped.
"""

import hashlib
import json
import re
import time
from pathlib import Path


def _normalize(text: str) -> str:
    """Normalize request text for deduplication: lowercase, strip, collapse whitespace."""
    return re.sub(r"\s+", " ", text.lower().strip())


def _request_id(text: str, timestamp: float) -> str:
    """Generate a deterministic request ID from normalized text and timestamp."""
    normalized = _normalize(text)
    digest = hashlib.sha256(f"{normalized}:{timestamp}".encode()).hexdigest()[:12]
    return f"REQ-{digest}"


def submit(root: Path, text: str, source: str = "user", metadata: dict | None = None) -> dict:
    """Submit a user request to the inbox.

    Args:
        root: Project root directory.
        text: The request text.
        source: Who submitted the request (default: "user").
        metadata: Optional metadata dict.

    Returns:
        The request record that was written.
    """
    requests_path = root / "docs" / "requests.jsonl"
    requests_path.parent.mkdir(parents=True, exist_ok=True)

    timestamp = time.time()
    request_id = _request_id(text, timestamp)
    record = {
        "id": request_id,
        "text": text.strip(),
        "normalized": _normalize(text),
        "source": source,
        "submitted_at": timestamp,
        "status": "pending",
        "metadata": metadata or {},
    }

    # Append to requests.jsonl (append-only log).
    with requests_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

    return record


def pending(root: Path) -> list[dict]:
    """Return all pending requests, deduplicated by normalized text.

    Deduplication: if multiple requests have the same normalized text,
    only the earliest one is returned (the rest are marked as duplicates).
    """
    requests_path = root / "docs" / "requests.jsonl"
    if not requests_path.exists():
        return []

    records = []
    for line in requests_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    # Deduplicate by normalized text: keep earliest, mark rest as duplicates.
    seen: dict[str, dict] = {}
    result = []
    for record in records:
        if record.get("status") != "pending":
            continue
        normalized = record.get("normalized", _normalize(record.get("text", "")))
        if normalized not in seen:
            seen[normalized] = record
            result.append(record)

    return result


def mark_processed(root: Path, request_id: str) -> bool:
    """Mark a request as processed.

    Args:
        root: Project root directory.
        request_id: The request ID to mark.

    Returns:
        True if the request was found and marked, False otherwise.
    """
    requests_path = root / "docs" / "requests.jsonl"
    if not requests_path.exists():
        return False

    lines = requests_path.read_text(encoding="utf-8").splitlines()
    found = False
    new_lines = []
    for line in lines:
        if not line.strip():
            new_lines.append(line)
            continue
        try:
            record = json.loads(line)
            if record.get("id") == request_id and record.get("status") == "pending":
                record["status"] = "processed"
                record["processed_at"] = time.time()
                found = True
            new_lines.append(json.dumps(record))
        except json.JSONDecodeError:
            new_lines.append(line)

    if found:
        requests_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    return found


def cleanup(root: Path) -> dict:
    """Clean up the inbox: deduplicate, normalize, and mark duplicates.

    Returns:
        A dict with cleanup statistics.
    """
    requests_path = root / "docs" / "requests.jsonl"
    if not requests_path.exists():
        return {"total": 0, "duplicates": 0, "pending": 0}

    lines = requests_path.read_text(encoding="utf-8").splitlines()
    records = []
    for line in lines:
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    # Deduplicate by normalized text.
    seen: set[str] = set()
    new_lines = []
    duplicates = 0
    for record in records:
        normalized = record.get("normalized", _normalize(record.get("text", "")))
        if record.get("status") == "pending" and normalized in seen:
            # Mark as duplicate.
            record["status"] = "duplicate"
            record["duplicate_of"] = next(
                (r["id"] for r in records if r.get("normalized") == normalized and r != record),
                None,
            )
            duplicates += 1
        elif record.get("status") == "pending":
            seen.add(normalized)
        new_lines.append(json.dumps(record))

    if duplicates > 0:
        requests_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    pending_count = len(pending(root))
    return {"total": len(records), "duplicates": duplicates, "pending": pending_count}
