"""Coverage tests for aak/gates.py: target 99% coverage.

Covers the missing lines: hygiene file size cap, canaries gate passed with
planted defect, load_tickets atomicity score, escalations validation,
think_plan thin sections, aegis_scan JSON decode error, _oc_decide cache hit
and JSON decode error, opencodifier_stub_check empty code,
amortyx_audit_summary JSON decode error, postmortem_analysis partial_delivery,
enforce_decision_framework violations.
"""

import json
import subprocess

import pytest

from aak import gates
from aak.gates import Reject


def _write(root, rel, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _git(root, *args):
    env = {
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "PATH": "/usr/bin:/bin",
    }
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, env=env, check=True
    )


@pytest.fixture
def gates_project(git_project):
    """A git project with gates config for testing."""
    _write(
        git_project,
        "aak.gates.toml",
        """
[[gate]]
name = "tests"
cmd = "python3 -m pytest tests/ -q"

[[gate]]
name = "lint"
cmd = "python3 -m ruff check ."
""",
    )
    _write(git_project, "tests/test_dummy.py", "def test_dummy():\n    assert True\n")
    _git(git_project, "add", "-A")
    _git(git_project, "commit", "-qm", "add gates config")
    return git_project


class TestHygieneCoverage:
    def test_file_exceeds_size_cap(self, gates_project):
        # Create a file that exceeds 5MB
        big_file = gates_project / "big.txt"
        big_file.write_text("x" * (5 * 1024 * 1024 + 1))
        _git(gates_project, "add", "-A")
        _git(gates_project, "commit", "-qm", "add big file")

        base = _git(gates_project, "rev-parse", "HEAD~1").stdout.strip()
        with pytest.raises(Reject, match="file exceeds 5MB size cap"):
            gates.hygiene(gates_project, base)

    def test_stub_in_evidence(self, gates_project):
        _write(gates_project, "docs/evidence/test.md", "TODO: implement this\n")
        _git(gates_project, "add", "-A")
        _git(gates_project, "commit", "-qm", "add evidence with stub")

        base = _git(gates_project, "rev-parse", "HEAD~1").stdout.strip()
        with pytest.raises(Reject, match="stub in evidence"):
            gates.hygiene(gates_project, base)


class TestCanariesCoverage:
    def test_gate_passed_with_planted_defect(self, gates_project):
        # Create a gate config with canaries that will be planted during the test
        _write(
            gates_project,
            "aak.gates.toml",
            """
[[gate]]
name = "test"
cmd = "python3 -m pytest tests/ -q"
canary_path = "tests/test_canary_planted.py"
canary_text = "def test_canary():\\n    assert False\\n"

[[gate]]
name = "lint"
cmd = "python3 -m ruff check ."
canary_path = "tests/test_lint_canary_planted.py"
canary_text = "# lint canary\\n"
""",
        )
        _git(gates_project, "add", "-A")
        _git(gates_project, "commit", "-qm", "add gates config with canary")

        # The canary files should NOT exist before load_gates
        config = gates.load_gates(gates_project)

        # Now plant the canary files (simulating what canaries() does)
        _write(
            gates_project, "tests/test_canary_planted.py", "def test_canary():\n    assert False\n"
        )
        _write(gates_project, "tests/test_lint_canary_planted.py", "# lint canary\n")

        # canaries() should detect that the gate passed with the planted defect
        with pytest.raises(Reject, match="passed with a planted defect"):
            gates.canaries(gates_project, config)


class TestLoadTicketsCoverage:
    def test_atomicity_score_exceeds_max(self, gates_project):
        # Create a ticket with too many requirements (atomicity score is based on
        # files, requirements, goal_words, and complexity)
        _write(
            gates_project,
            "docs/tickets.json",
            json.dumps(
                [
                    {
                        "id": "T-001",
                        "title": "Giant ticket",
                        "goal": "Do everything at once in one giant ticket that spans many requirements",
                        "requirements": ["R-001", "R-002", "R-003", "R-004", "R-005"],
                        "files": ["src/file1.py", "src/file2.py", "src/file3.py"],
                        "tests": ["tests/test_giant.py"],
                        "test_cmd": "pytest",
                        "depends": [],
                    }
                ]
            ),
        )
        _write(
            gates_project,
            "docs/spec.md",
            "# Spec\n\n## R-001\nRequirement 1\n\n## R-002\nRequirement 2\n\n## R-003\nRequirement 3\n\n## R-004\nRequirement 4\n\n## R-005\nRequirement 5\n",
        )
        _git(gates_project, "add", "-A")
        _git(gates_project, "commit", "-qm", "add giant ticket")

        with pytest.raises(Reject, match="atomicity score"):
            gates.load_tickets(gates_project)


class TestEscalationsCoverage:
    def test_target_not_concrete(self, gates_project):
        _write(
            gates_project,
            "docs/tickets.json",
            json.dumps(
                [
                    {
                        "id": "T-001",
                        "title": "Test",
                        "goal": "Test goal",
                        "requirements": ["R-001"],
                        "files": ["src/test.py"],
                        "tests": ["tests/test_test.py"],
                        "test_cmd": "pytest",
                        "depends": [],
                    }
                ]
            ),
        )
        _write(
            gates_project,
            "docs/escalations.json",
            json.dumps(
                [
                    {
                        "id": "T-001",
                        "target": "make it better",  # Not concrete
                        "invariant": "tests pass",
                        "proof": "pytest passes",
                    }
                ]
            ),
        )
        _write(
            gates_project,
            "docs/spec.md",
            "# Spec\n\n- R-001: Requirement 1\n  Accept: Tests pass\n",
        )
        _git(gates_project, "add", "-A")
        _git(gates_project, "commit", "-qm", "add escalations")

        with pytest.raises(Reject, match="target must be concrete"):
            gates.escalations(gates_project)

    def test_invariant_empty(self, gates_project):
        _write(
            gates_project,
            "docs/tickets.json",
            json.dumps(
                [
                    {
                        "id": "T-001",
                        "title": "Test",
                        "goal": "Test goal",
                        "requirements": ["R-001"],
                        "files": ["src/test.py"],
                        "tests": ["tests/test_test.py"],
                        "test_cmd": "pytest",
                        "depends": [],
                    }
                ]
            ),
        )
        _write(
            gates_project,
            "docs/escalations.json",
            json.dumps(
                [
                    {
                        "id": "T-001",
                        "target": "10x faster",
                        "invariant": "",  # Empty
                        "proof": "pytest passes",
                    }
                ]
            ),
        )
        _write(
            gates_project,
            "docs/spec.md",
            "# Spec\n\n- R-001: Requirement 1\n  Accept: Tests pass\n",
        )
        _git(gates_project, "add", "-A")
        _git(gates_project, "commit", "-qm", "add escalations")

        with pytest.raises(Reject, match="invariant must be non-empty"):
            gates.escalations(gates_project)


class TestThinkPlanCoverage:
    def test_thin_sections(self, gates_project):
        # Create a think plan with all sections but some are thin (< 8 words)
        _write(
            gates_project,
            "docs/think/T-001.md",
            """# Think

## Understanding
This is a long enough understanding section with more than eight words in it.

## Approach
Short

## Risks
This is a long enough risks section with more than eight words in it.

## Test strategy
This is a long enough test strategy section with more than eight words in it.

## Done when
This is a long enough done when section with more than eight words in it.
""",
        )
        _git(gates_project, "add", "-A")
        _git(gates_project, "commit", "-qm", "add thin think plan")

        with pytest.raises(Reject, match="sections are too thin"):
            gates.think_plan(gates_project, "T-001")

    def test_missing_think_plan(self, gates_project):
        with pytest.raises(Reject, match="is missing"):
            gates.think_plan(gates_project, "T-999")


class TestAegisScanCoverage:
    def test_json_decode_error(self, gates_project, monkeypatch):
        # Mock aegis to return invalid JSON
        def mock_sh(cmd, cwd="."):
            if "aegis" in cmd:
                return 0, "invalid json {"
            return 0, ""

        monkeypatch.setattr(gates, "sh", mock_sh)
        monkeypatch.setattr(gates, "_AEGIS_CACHE", {"available": True})

        result = gates.aegis_scan(gates_project, ["src/test.py"])
        assert result == []


class TestOcDecideCoverage:
    def test_cache_hit(self, gates_project, monkeypatch):
        # Mock opencodifier to be available
        monkeypatch.setattr(gates, "opencodifier_available", lambda: True)

        # Pre-populate the cache
        request = {"test": "request"}
        key = gates.content_key(
            "opencodifier", gates._tool_version("opencodifier"), json.dumps(request, sort_keys=True)
        )
        gates.cache_put(gates_project, key, {"cached": True})

        result = gates._oc_decide(request, gates_project)
        assert result == {"cached": True}

    def test_json_decode_error(self, gates_project, monkeypatch):
        # Mock opencodifier to return invalid JSON
        monkeypatch.setattr(gates, "opencodifier_available", lambda: True)

        def mock_sh(cmd, cwd="."):
            if "opencodifier" in cmd:
                return 0, "invalid json {"
            return 0, ""

        monkeypatch.setattr(gates, "sh", mock_sh)

        result = gates._oc_decide({"test": "request"}, gates_project)
        assert result is None


class TestOpencodifierStubCheckCoverage:
    def test_empty_code_text(self, gates_project):
        result = gates.opencodifier_stub_check(gates_project, "")
        assert result is None

    def test_whitespace_only(self, gates_project):
        result = gates.opencodifier_stub_check(gates_project, "   \n  \n")
        assert result is None


class TestAmortyxAuditSummaryCoverage:
    def test_json_decode_error(self, gates_project, monkeypatch):
        # Mock amortyx to return invalid JSON
        monkeypatch.setattr(gates, "amortyx_available", lambda: True)

        def mock_sh(cmd, cwd="."):
            if "amortyx" in cmd:
                return 0, "invalid json {"
            return 0, ""

        monkeypatch.setattr(gates, "sh", mock_sh)

        result = gates.amortyx_audit_summary(gates_project)
        assert result is None


class TestPostmortemAnalysisCoverage:
    def test_partial_delivery_event(self):
        events = [
            {
                "kind": "partial_delivery",
                "ticket": "T-001",
                "missing": ["src/file1.py", "src/file2.py"],
            },
        ]
        result = gates.postmortem_analysis(events)
        assert len(result["partial_deliveries"]) == 1
        assert result["partial_deliveries"][0]["ticket"] == "T-001"


class TestEnforceDecisionFrameworkCoverage:
    def test_violations_found(self, gates_project):
        ticket = {"id": "T-001", "goal": "Test goal", "files": ["src/test.py"]}
        code = "def test():\n    pass\n"  # No imports/definitions at start

        with pytest.raises(Reject, match="Decision framework violations"):
            gates.enforce_decision_framework(gates_project, ticket, code)
