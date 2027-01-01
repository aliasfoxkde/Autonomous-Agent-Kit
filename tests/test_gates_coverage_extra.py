"""Coverage tests for aak/gates.py: close the remaining 17-line gap.

Targets specific uncovered lines identified by coverage analysis:
- canaries: folder cleanup after canary removal (276-277)
- load_tickets: phase validation, depends validation (343, 361)
- escalations: empty invariant/proof (394-395, 397, 414)
- aegis_scan: baseline parameter (484)
- aegis_findings: severity filtering (490, 499-500)
- _oc_decide: cache put after successful decide (594, 601-602)
- amortyx_audit_summary: command not available (680)
- postmortem_analysis: ticket_done/ticket_blocked/ticket_split events (771)
"""

import json
import unittest.mock

import pytest

from aak import gates


# ---------- canaries: folder cleanup (276-277) ----------
def test_canaries_folder_cleanup(tmp_path):
    """Canary in a nested folder: folder should be cleaned up after canary removal."""
    gates_file = tmp_path / "aak.gates.toml"
    gates_file.write_text(
        """
[[gate]]
name = "lint"
cmd = "test ! -f src/nested/canary.py"
canary_path = "src/nested/canary.py"
canary_text = "canary"

[[gate]]
name = "test"
cmd = "test ! -f tests/canary.py"
canary_path = "tests/canary.py"
canary_text = "canary"
""",
        encoding="utf-8",
    )
    config = gates.load_gates(tmp_path)
    # canaries() should create the nested folder, plant the canary, run the gate,
    # then remove the canary and clean up empty folders
    gates.canaries(tmp_path, config)
    # The nested folder should have been cleaned up
    assert not (tmp_path / "src" / "nested").exists()


# ---------- load_tickets: phase validation (343) ----------
def test_load_tickets_invalid_phase(tmp_path):
    """Ticket with non-integer phase should be rejected."""
    tickets_file = tmp_path / "docs" / "tickets.json"
    tickets_file.parent.mkdir(parents=True, exist_ok=True)
    tickets_file.write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "test",
                    "goal": "test goal",
                    "requirements": ["R-001"],
                    "files": ["src/test.py"],
                    "tests": ["tests/test_test.py"],
                    "test_cmd": "pytest tests/",
                    "depends": [],
                    "phase": "not-an-integer",
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(gates.Reject, match="phase must be an integer"):
        gates.load_tickets(tmp_path)


# ---------- load_tickets: depends validation (361) ----------
def test_load_tickets_depends_later_ticket(tmp_path):
    """Ticket depending on a later ticket should be rejected."""
    tickets_file = tmp_path / "docs" / "tickets.json"
    tickets_file.parent.mkdir(parents=True, exist_ok=True)
    tickets_file.write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "test",
                    "goal": "test goal",
                    "requirements": ["R-001"],
                    "files": ["src/test.py"],
                    "tests": ["tests/test_test.py"],
                    "test_cmd": "pytest tests/",
                    "depends": ["T-002"],  # depends on later ticket
                },
                {
                    "id": "T-002",
                    "title": "test2",
                    "goal": "test goal 2",
                    "requirements": ["R-002"],
                    "files": ["src/test2.py"],
                    "tests": ["tests/test_test2.py"],
                    "test_cmd": "pytest tests/",
                    "depends": [],
                },
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(gates.Reject, match=r"depends.*may only name earlier tickets"):
        gates.load_tickets(tmp_path)


# ---------- escalations: empty invariant/proof (394-395, 397, 414) ----------
def test_escalations_empty_invariant(tmp_path):
    """Escalation with empty invariant should be rejected."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    # Create spec.md with a requirement
    (docs_dir / "spec.md").write_text(
        "# Spec\n\n- R-001: test requirement\n  Accept: tests pass\n", encoding="utf-8"
    )
    tickets_file = docs_dir / "tickets.json"
    tickets_file.write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "test",
                    "goal": "test goal",
                    "requirements": ["R-001"],
                    "files": ["src/test.py"],
                    "tests": ["tests/test_test.py"],
                    "test_cmd": "pytest tests/",
                    "depends": [],
                }
            ]
        ),
        encoding="utf-8",
    )
    escalations_file = tmp_path / "docs" / "escalations.json"
    escalations_file.write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "mode": "leap",
                    "target": "make it 100x faster",
                    "invariant": "",  # empty
                    "proof": "the benchmark command reports 10x the baseline",
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(gates.Reject, match="invariant must be non-empty"):
        gates.escalations(tmp_path)


def test_escalations_empty_proof(tmp_path):
    """Escalation with empty proof should be rejected."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    # Create spec.md with a requirement
    (docs_dir / "spec.md").write_text(
        "# Spec\n\n- R-001: test requirement\n  Accept: tests pass\n", encoding="utf-8"
    )
    tickets_file = docs_dir / "tickets.json"
    tickets_file.write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "test",
                    "goal": "test goal",
                    "requirements": ["R-001"],
                    "files": ["src/test.py"],
                    "tests": ["tests/test_test.py"],
                    "test_cmd": "pytest tests/",
                    "depends": [],
                }
            ]
        ),
        encoding="utf-8",
    )
    escalations_file = tmp_path / "docs" / "escalations.json"
    escalations_file.write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "mode": "leap",
                    "target": "make it 100x faster",
                    "invariant": "every locked test and gate still passes",
                    "proof": "",  # empty
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(gates.Reject, match="proof bar must be non-empty"):
        gates.escalations(tmp_path)


# ---------- aegis_scan: baseline parameter (484) ----------
def test_aegis_scan_with_baseline(tmp_path):
    """aegis_scan with baseline parameter should include it in the command."""
    # Mock sh to capture the command
    calls = []

    def mock_sh(cmd, cwd, timeout=900):
        calls.append(cmd)
        return (0, '{"findings": []}')

    with (
        unittest.mock.patch("aak.gates.aegis_available", return_value=True),
        unittest.mock.patch("aak.gates.sh", side_effect=mock_sh),
    ):
        gates.aegis_scan(tmp_path, ["src/test.py"], baseline="/path/to/baseline.json")

    # The command should include the baseline
    assert any("--baseline" in call for call in calls)


# ---------- aegis_findings: severity filtering (490, 499-500) ----------
def test_aegis_findings_severity_filter(tmp_path):
    """aegis_findings should filter by severity."""
    findings = [
        {
            "severity": "critical",
            "pattern": "test1",
            "location": {"file": "a.py", "line": 1},
            "description": "desc1",
        },
        {
            "severity": "high",
            "pattern": "test2",
            "location": {"file": "b.py", "line": 2},
            "description": "desc2",
        },
        {
            "severity": "medium",
            "pattern": "test3",
            "location": {"file": "c.py", "line": 3},
            "description": "desc3",
        },
    ]

    with unittest.mock.patch("aak.gates.aegis_scan", return_value=findings):
        result = gates.aegis_findings(tmp_path, ["src/test.py"])

    # Should only include critical and high (default severities)
    assert len(result) == 2
    assert any("test1" in line for line in result)
    assert any("test2" in line for line in result)
    assert not any("test3" in line for line in result)


# ---------- _oc_decide: cache put after successful decide (594, 601-602) ----------
def test_oc_decide_cache_put(tmp_path):
    """_oc_decide should cache the response after a successful decide."""
    # Mock opencodifier_available to return True
    with (
        unittest.mock.patch("aak.gates.opencodifier_available", return_value=True),
        unittest.mock.patch(
            "aak.gates.sh", return_value=(0, '{"decision": "test", "confidence": 0.9}')
        ),
        unittest.mock.patch("aak.gates.cache_put") as mock_cache_put,
    ):
        gates._oc_decide({"test": "request"}, tmp_path)
        # cache_put should have been called
        assert mock_cache_put.called


# ---------- amortyx_audit_summary: command not available (680) ----------
def test_amortyx_audit_summary_not_available(tmp_path):
    """amortyx_audit_summary should return None when amortyx is not available."""
    with unittest.mock.patch("aak.gates.amortyx_available", return_value=False):
        result = gates.amortyx_audit_summary(tmp_path)

    assert result is None


# ---------- postmortem_analysis: ticket events (771) ----------
def test_postmortem_analysis_ticket_events(tmp_path):
    """postmortem_analysis should handle ticket_done/ticket_blocked/ticket_split events."""
    events = [
        {"kind": "ticket_done", "ticket": "T-001"},
        {"kind": "ticket_blocked", "ticket": "T-002"},
        {"kind": "ticket_split", "ticket": "T-003"},
    ]

    result = gates.postmortem_analysis(events)

    # Should have categorized the tickets
    assert "T-001" in result["tickets"]["done"]
    assert "T-002" in result["tickets"]["blocked"]
    assert "T-003" in result["tickets"]["split"]
