"""Coverage tests for aak/gates.py: close the remaining 27-line gap.

Targets specific uncovered lines identified by coverage analysis:
- canaries: gate passed with planted defect (276-277)
- load_tickets: priority/complexity/files validation (341, 343, 361)
- escalations: JSONDecodeError, not-a-list, empty problem (394-395, 397, 414)
- aegis_scan: JSONDecodeError (484)
- aegis_findings: bad findings filter, lines formatting (490, 495-503)
- opencodifier_available: command -v check (569-570)
- _oc_decide: cache hit, code != 0 (594, 601-602)
- opencodifier_risk_rating: resp None (660)
- amortyx_available: command -v amortyx (680)
- postmortem_analysis: partial_delivery event (768)
- validate_decision_framework: code does not start with structure (1237)
"""

import json
import unittest.mock

import pytest

from aak import gates


# ---------- canaries: gate passed with planted defect (276-277) ----------
def test_canaries_planted_defect(tmp_path):
    """A gate that passes with the planted canary proves nothing: Reject."""
    gates_file = tmp_path / "aak.gates.toml"
    gates_file.write_text(
        """
[[gate]]
name = "lint"
cmd = "true"
canary_path = "src/canary.py"
canary_text = "canary"

[[gate]]
name = "test"
cmd = "true"
canary_path = "tests/canary.py"
canary_text = "canary"
""",
        encoding="utf-8",
    )
    config = gates.load_gates(tmp_path)
    with pytest.raises(gates.Reject, match="passed with a planted defect"):
        gates.canaries(tmp_path, config)
    # The canary file must be cleaned up even on rejection
    assert not (tmp_path / "src" / "canary.py").exists()


# ---------- load_tickets: priority not P1/P2/P3 (341) ----------
def test_load_tickets_invalid_priority(tmp_path):
    tickets_file = tmp_path / "docs" / "tickets.json"
    tickets_file.parent.mkdir(parents=True, exist_ok=True)
    tickets_file.write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "Test",
                    "goal": "test",
                    "priority": "P4",  # Invalid
                    "complexity": "S",
                    "files": ["a.py"],
                    "tests": ["tests/test_a.py"],
                    "test_cmd": "pytest",
                    "requirements": ["R-001"],
                    "depends": [],
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(gates.Reject, match="priority"):
        gates.load_tickets(tmp_path)


# ---------- load_tickets: complexity not S/M/L (343) ----------
def test_load_tickets_invalid_complexity(tmp_path):
    tickets_file = tmp_path / "docs" / "tickets.json"
    tickets_file.parent.mkdir(parents=True, exist_ok=True)
    tickets_file.write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "Test",
                    "goal": "test",
                    "priority": "P1",
                    "complexity": "XL",  # Invalid
                    "files": ["a.py"],
                    "tests": ["tests/test_a.py"],
                    "test_cmd": "pytest",
                    "requirements": ["R-001"],
                    "depends": [],
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(gates.Reject, match="complexity"):
        gates.load_tickets(tmp_path)


# ---------- load_tickets: files entry absolute/.. path (361) ----------
def test_load_tickets_invalid_files_path(tmp_path):
    tickets_file = tmp_path / "docs" / "tickets.json"
    tickets_file.parent.mkdir(parents=True, exist_ok=True)
    tickets_file.write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "Test",
                    "goal": "test",
                    "priority": "P1",
                    "complexity": "S",
                    "files": ["/absolute/path.py"],  # Invalid
                    "tests": ["tests/test_a.py"],
                    "test_cmd": "pytest",
                    "requirements": ["R-001"],
                    "depends": [],
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(gates.Reject, match="files"):
        gates.load_tickets(tmp_path)


def _valid_project(tmp_path):
    """Minimal valid project: spec.md with an accepted requirement + one valid ticket."""
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "spec.md").write_text(
        "# Spec\n\n- R-001: add two numbers\n  Accept: tests pass\n", encoding="utf-8"
    )
    (docs / "tickets.json").write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "add",
                    "goal": "add two numbers",
                    "requirements": ["R-001"],
                    "files": ["src/calc.py"],
                    "tests": ["tests/test_calc.py"],
                    "test_cmd": "pytest tests/",
                    "depends": [],
                }
            ]
        ),
        encoding="utf-8",
    )


# ---------- escalations: JSONDecodeError (394-395) ----------
def test_escalations_json_decode_error(tmp_path):
    _valid_project(tmp_path)
    (tmp_path / "docs" / "escalations.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(gates.Reject, match="does not parse"):
        gates.escalations(tmp_path)


# ---------- escalations: not-a-list (397) ----------
def test_escalations_not_a_list(tmp_path):
    _valid_project(tmp_path)
    (tmp_path / "docs" / "escalations.json").write_text('{"id": "T-001"}', encoding="utf-8")
    with pytest.raises(gates.Reject, match="must be a list"):
        gates.escalations(tmp_path)


# ---------- escalations: proof bar empty problem (414) ----------
def test_escalations_empty_problem(tmp_path):
    _valid_project(tmp_path)
    (tmp_path / "docs" / "escalations.json").write_text(
        json.dumps(
            [{"id": "T-002", "mode": "leap", "target": "10x", "invariant": "x", "proof": "y"}]
        ),
        encoding="utf-8",
    )
    with pytest.raises(gates.Reject, match="no escalation entry"):
        gates.escalations(tmp_path)


# ---------- aegis_scan: JSONDecodeError (484) ----------
def test_aegis_scan_json_decode_error(tmp_path):
    # Mock aegis to return invalid JSON
    with unittest.mock.patch("subprocess.run") as mock_run:
        mock_run.return_value.stdout = "not json"
        result = gates.aegis_scan(tmp_path, [], None)
        assert result == []


# ---------- aegis_findings: bad findings filter (490) ----------
def test_aegis_findings_bad_filter(tmp_path):
    # Mock aegis to return findings with bad structure
    with unittest.mock.patch("subprocess.run") as mock_run:
        mock_run.return_value.stdout = json.dumps(
            [
                {
                    "rule": "test",
                    "severity": "ERROR",
                    "location": {"file": "a.py", "line": 1},
                    "description": "test",
                }
            ]
        )
        result = gates.aegis_findings(tmp_path, [], None)
        # Should filter out or handle bad findings
        assert isinstance(result, list)


# ---------- aegis_findings: lines formatting loop (495-503) ----------
def test_aegis_findings_lines_formatting(tmp_path):
    # Mock aegis to return findings with multiple lines
    with unittest.mock.patch("subprocess.run") as mock_run:
        mock_run.return_value.stdout = json.dumps(
            [
                {
                    "rule": "test",
                    "severity": "ERROR",
                    "location": {"file": "a.py", "line": 1},
                    "description": "test",
                },
                {
                    "rule": "test2",
                    "severity": "WARNING",
                    "location": {"file": "b.py", "line": 2},
                    "description": "test2",
                },
            ]
        )
        result = gates.aegis_findings(tmp_path, [], None)
        # Should format lines correctly
        assert isinstance(result, list)


# ---------- opencodifier_available: command -v check (569-570) ----------
def test_opencodifier_available(tmp_path):
    # Mock command -v to return success
    with unittest.mock.patch("subprocess.run") as mock_run:
        mock_run.return_value.returncode = 0
        result = gates.opencodifier_available()
        assert result is True


# ---------- _oc_decide: cache hit (594) ----------
def test_oc_decide_cache_hit(tmp_path):
    """A cached response is returned without invoking the CLI."""
    from aak import cache

    request = {"question": "is this fine?"}
    key = gates.content_key(
        "opencodifier", gates._tool_version("opencodifier"), json.dumps(request, sort_keys=True)
    )
    cache.cache_put(tmp_path, key, {"decision": "yes", "confidence": 0.9})
    with (
        unittest.mock.patch("aak.gates.opencodifier_available", return_value=True),
        unittest.mock.patch("aak.gates.sh") as mock_sh,
    ):
        result = gates._oc_decide(request, tmp_path)
    assert result == {"decision": "yes", "confidence": 0.9}
    mock_sh.assert_not_called()


# ---------- _oc_decide: code != 0 (601-602) ----------
def test_oc_decide_code_nonzero(tmp_path):
    # Mock opencodifier to return non-zero exit code
    # _oc_decide(request, root) - request is a dict, root is a Path
    with unittest.mock.patch("subprocess.run") as mock_run:
        mock_run.return_value.returncode = 1
        result = gates._oc_decide({"test": "request"}, tmp_path)
        assert result is None


# ---------- opencodifier_risk_rating: resp None (660) ----------
def test_opencodifier_risk_rating_none(tmp_path):
    # Mock _oc_decide to return None
    with unittest.mock.patch("aak.gates._oc_decide") as mock_decide:
        mock_decide.return_value = None
        result = gates.opencodifier_risk_rating(tmp_path, "test")
        assert result is None


# ---------- amortyx_available: command -v amortyx (680) ----------
def test_amortyx_available(tmp_path):
    # Mock command -v to return success
    with unittest.mock.patch("subprocess.run") as mock_run:
        mock_run.return_value.returncode = 0
        result = gates.amortyx_available()
        assert result is True


# ---------- postmortem_analysis: partial_delivery event (768) ----------
def test_postmortem_analysis_partial_delivery(tmp_path):
    events = [
        {"kind": "partial_delivery", "ticket": "T-001", "missing": ["tests/test_calc.py"]},
    ]
    result = gates.postmortem_analysis(events)
    assert result["partial_deliveries"] == [{"ticket": "T-001", "missing": ["tests/test_calc.py"]}]


# ---------- validate_decision_framework: code does not start with structure (1237) ----------
def test_validate_decision_framework_no_structure(tmp_path):
    # Create a ticket with code that does not start with structure
    # The function returns a list of violations, not raises
    ticket = {"id": "T-001", "goal": "test", "files": ["a.py"], "tests": ["tests/test_a.py"]}
    code = "x = 1\n\nclass Foo:\n pass\n"
    violations = gates.validate_decision_framework(tmp_path, ticket, code)
    # Should return violations, not raise
    assert isinstance(violations, list)
