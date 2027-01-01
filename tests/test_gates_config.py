"""Unit tests for aak.gates config-driven gates and external-tool integrations.

Covers load_gates, run_gates, canaries, load_tickets, escalations, think_plan,
intake, research, and the opencodifier/amortyx/aegis-incremental adapters. The
external CLIs are mocked so the tests are deterministic and dependency-free.
"""

import json

import pytest

from aak import gates
from aak.core import Reject


# ---------- helpers ----------
def _write(project, rel, content):
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _valid_gates_toml():
    return """
[[gate]]
name = "lint"
cmd = "true"
canary_path = "src/canary_lint.py"
canary_text = "def f(:\\n"

[[gate]]
name = "test"
cmd = "true"
canary_path = "src/canary_test.py"
canary_text = "assert False\\n"
"""


# ---------- load_gates ----------
def test_load_gates_valid(project):
    _write(project, "aak.gates.toml", _valid_gates_toml())
    data = gates.load_gates(project)
    assert {g["name"] for g in data["gate"]} == {"lint", "test"}


def test_load_gates_rejects_bad_toml(project):
    _write(project, "aak.gates.toml", "this is not = = toml")
    with pytest.raises(Reject, match="does not parse"):
        gates.load_gates(project)


def test_load_gates_rejects_missing_gate_keys(project):
    _write(
        project,
        "aak.gates.toml",
        '[[gate]]\nname = "lint"\ncmd = "true"\n',
    )
    with pytest.raises(Reject, match="missing"):
        gates.load_gates(project)


def test_load_gates_rejects_canary_that_exists(project):
    _write(project, "src/canary_lint.py", "x = 1\n")
    _write(project, "aak.gates.toml", _valid_gates_toml())
    with pytest.raises(Reject, match="must be a file that does not exist"):
        gates.load_gates(project)


def test_load_gates_rejects_missing_lint_or_test(project):
    _write(
        project,
        "aak.gates.toml",
        '[[gate]]\nname = "lint"\ncmd = "true"\ncanary_path = "src/c.py"\ncanary_text = "x\\n"\n',
    )
    with pytest.raises(Reject, match="needs gates named"):
        gates.load_gates(project)


def test_load_gates_rejects_shadow_stdlib(project):
    _write(project, "json.py", "x = 1\n")
    _write(project, "aak.gates.toml", _valid_gates_toml())
    with pytest.raises(Reject, match="shadows a stdlib"):
        gates.load_gates(project)


def test_load_gates_rejects_import_hook(project):
    _write(project, "sitecustomize.py", "x = 1\n")
    _write(project, "aak.gates.toml", _valid_gates_toml())
    with pytest.raises(Reject, match="hijack imports"):
        gates.load_gates(project)


# ---------- run_gates ----------
def test_run_gates_passes(project):
    config = {"gate": [{"name": "lint", "cmd": "true"}]}
    gates.run_gates(project, config)  # no raise


def test_run_gates_rejects_failure(project):
    config = {"gate": [{"name": "lint", "cmd": "exit 1"}]}
    with pytest.raises(Reject, match="failed"):
        gates.run_gates(project, config)


# ---------- canaries ----------
def test_canaries_pass_when_gate_fails_on_defect(project):
    # A real gate fails when the planted defect is present. Simulate that with
    # a command that exits nonzero while the canary file exists.
    config = {
        "gate": [
            {
                "name": "lint",
                "cmd": "test -f src/canary.py && exit 1 || exit 0",
                "canary_path": "src/canary.py",
                "canary_text": "bad\n",
            }
        ]
    }
    gates.canaries(project, config)  # gate fails on the planted defect -> good


def test_canaries_reject_when_gate_passes_on_defect(project):
    # A gate that passes even with a planted defect checks nothing.
    config = {
        "gate": [
            {
                "name": "lint",
                "cmd": "true",
                "canary_path": "src/canary.py",
                "canary_text": "bad\n",
            }
        ]
    }
    with pytest.raises(Reject, match="checks nothing"):
        gates.canaries(project, config)


def test_canaries_reject_path_outside_project(project):
    config = {
        "gate": [
            {
                "name": "lint",
                "cmd": "true",
                "canary_path": "../escape.py",
                "canary_text": "x\n",
            }
        ]
    }
    with pytest.raises(Reject, match="must stay inside"):
        gates.canaries(project, config)


# ---------- load_tickets ----------
def _ticket_json(**over):
    t = {
        "id": "T-001",
        "title": "do it",
        "goal": "implement the thing",
        "requirements": ["R-001"],
        "files": ["src/a.py"],
        "tests": ["tests/test_a.py"],
        "test_cmd": "pytest",
        "depends": [],
    }
    t.update(over)
    return t


def _setup_tickets(project, tickets, spec="- R-001: req\n  Accept: ok\n"):
    _write(project, "docs/spec.md", spec)
    _write(project, "docs/tickets.json", json.dumps(tickets))


def test_load_tickets_valid(project):
    _setup_tickets(project, [_ticket_json()])
    tickets = gates.load_tickets(project)
    assert len(tickets) == 1


def test_load_tickets_rejects_bad_json(project):
    _write(project, "docs/spec.md", "- R-001: req\n  Accept: ok\n")
    _write(project, "docs/tickets.json", "{not json")
    with pytest.raises(Reject, match="does not parse"):
        gates.load_tickets(project)


def test_load_tickets_rejects_empty_list(project):
    _write(project, "docs/spec.md", "- R-001: req\n  Accept: ok\n")
    _write(project, "docs/tickets.json", "[]")
    with pytest.raises(Reject, match="non-empty list"):
        gates.load_tickets(project)


def test_load_tickets_rejects_missing_field(project):
    t = _ticket_json()
    del t["goal"]
    _setup_tickets(project, [t])
    with pytest.raises(Reject, match="missing"):
        gates.load_tickets(project)


def test_load_tickets_rejects_bad_test_cmd(project):
    _setup_tickets(project, [_ticket_json(test_cmd="make stuff")])
    with pytest.raises(Reject, match="test runner"):
        gates.load_tickets(project)


def test_load_tickets_rejects_bad_priority(project):
    _setup_tickets(project, [_ticket_json(priority="P9")])
    with pytest.raises(Reject, match="priority"):
        gates.load_tickets(project)


def test_load_tickets_rejects_bad_id(project):
    _setup_tickets(project, [_ticket_json(id="X-1")])
    with pytest.raises(Reject, match="Bad or repeated ticket id"):
        gates.load_tickets(project)


def test_load_tickets_rejects_too_many_files(project):
    _setup_tickets(project, [_ticket_json(files=[f"src/f{i}.py" for i in range(6)])])
    with pytest.raises(Reject, match="1-5 'files'"):
        gates.load_tickets(project)


def test_load_tickets_rejects_glob_in_files(project):
    _setup_tickets(project, [_ticket_json(files=["src/*.py"])])
    with pytest.raises(Reject, match="glob metacharacters"):
        gates.load_tickets(project)


def test_load_tickets_rejects_absolute_path(project):
    _setup_tickets(project, [_ticket_json(files=["/etc/passwd"])])
    with pytest.raises(Reject, match="relative path"):
        gates.load_tickets(project)


def test_load_tickets_rejects_depends_on_later(project):
    _setup_tickets(
        project,
        [
            _ticket_json(id="T-001", depends=["T-002"]),
            _ticket_json(id="T-002"),
        ],
        spec="- R-001: a\n  Accept: x\n- R-002: b\n  Accept: y\n",
    )
    with pytest.raises(Reject, match="earlier tickets"):
        gates.load_tickets(project)


def test_load_tickets_rejects_atomicity_overflow(project):
    # Many files + many requirements + long goal blows the atomicity budget.
    _setup_tickets(
        project,
        [
            _ticket_json(
                files=[f"src/f{i}.py" for i in range(5)],
                requirements=[f"R-{i:03d}" for i in range(1, 6)],
                goal="word " * 100,
            )
        ],
        spec="\n".join(f"- R-{i:03d}: req\n  Accept: ok" for i in range(1, 6)),
    )
    with pytest.raises(Reject, match="atomicity score"):
        gates.load_tickets(project)


def test_load_tickets_rejects_coverage_mismatch(project):
    # Ticket covers R-001 but spec also wants R-002.
    _setup_tickets(
        project,
        [_ticket_json(requirements=["R-001"])],
        spec="- R-001: a\n  Accept: x\n- R-002: b\n  Accept: y\n",
    )
    with pytest.raises(Reject, match="coverage wrong"):
        gates.load_tickets(project)


# ---------- escalations ----------
def test_escalations_valid(project):
    _setup_tickets(project, [_ticket_json()])
    _write(
        project,
        "docs/escalations.json",
        json.dumps(
            [
                {
                    "id": "T-001",
                    "mode": "leap",
                    "target": "10x faster",
                    "invariant": "output unchanged",
                    "proof": "benchmark shows 10x",
                }
            ]
        ),
    )
    result = gates.escalations(project)
    assert "T-001" in result


def test_escalations_rejects_missing_entry(project):
    _setup_tickets(project, [_ticket_json()])
    _write(project, "docs/escalations.json", "[]")
    with pytest.raises(Reject, match="no escalation entry"):
        gates.escalations(project)


def test_escalations_rejects_bad_mode(project):
    _setup_tickets(project, [_ticket_json()])
    _write(
        project,
        "docs/escalations.json",
        json.dumps(
            [{"id": "T-001", "mode": "magic", "target": "10x", "invariant": "x", "proof": "y"}]
        ),
    )
    with pytest.raises(Reject, match="mode must be"):
        gates.escalations(project)


def test_escalations_rejects_vague_target(project):
    _setup_tickets(project, [_ticket_json()])
    _write(
        project,
        "docs/escalations.json",
        json.dumps(
            [{"id": "T-001", "mode": "leap", "target": "better", "invariant": "x", "proof": "y"}]
        ),
    )
    with pytest.raises(Reject, match="concrete"):
        gates.escalations(project)


# ---------- think_plan ----------
def _think_md():
    sections = gates.THINK_SECTIONS
    return "\n".join(f"## {s}\n" + "word " * 10 for s in sections)


def test_think_plan_valid(project):
    _write(project, "docs/think/T-001.md", _think_md())
    found = gates.think_plan(project, "T-001")
    assert "Understanding" in found


def test_think_plan_rejects_missing(project):
    with pytest.raises(Reject, match="must run before any code"):
        gates.think_plan(project, "T-001")


def test_think_plan_rejects_thin_sections(project):
    # All sections present, but one is under the 8-word substance floor.
    body = "\n".join(
        f"## {s}\n" + ("word " * 10 if s != "Understanding" else "too short")
        for s in gates.THINK_SECTIONS
    )
    _write(project, "docs/think/T-001.md", body)
    with pytest.raises(Reject, match="too thin"):
        gates.think_plan(project, "T-001")


# ---------- intake / research ----------
def test_intake_valid(project):
    body = "\n".join(f"## {s}\ncontent here\n" for s in gates.INTAKE)
    _write(project, "docs/intake.md", body)
    gates.intake(project)  # no raise


def test_intake_rejects_missing_section(project):
    _write(project, "docs/intake.md", "## Goal\nstuff\n")
    with pytest.raises(Reject, match="non-empty"):
        gates.intake(project)


def test_research_valid(project):
    body = "## Questions\nq\n## Findings\n- https://example.com proves it\n"
    _write(project, "docs/research.md", body)
    gates.research(project)  # no raise


def test_research_rejects_loose_finding(project):
    body = "## Questions\nq\n## Findings\n- this is a vague claim\n"
    _write(project, "docs/research.md", body)
    with pytest.raises(Reject, match="bullet with a URL"):
        gates.research(project)


# ---------- opencodifier (mocked) ----------
def test_opencodifier_stub_check_absent(monkeypatch, project):
    monkeypatch.setattr(gates, "opencodifier_available", lambda: False)
    assert gates.opencodifier_stub_check(project, "def f():\n    return 1\n") is None


def test_opencodifier_stub_check_empty(monkeypatch, project):
    monkeypatch.setattr(gates, "opencodifier_available", lambda: True)
    assert gates.opencodifier_stub_check(project, "   ") is None


def test_opencodifier_stub_check_parses_response(monkeypatch, project):
    monkeypatch.setattr(gates, "opencodifier_available", lambda: True)
    monkeypatch.setattr(
        gates,
        "_oc_decide",
        lambda request, root: {"answers": [{"value": True, "confidence": 0.9}]},
    )
    is_stub, conf = gates.opencodifier_stub_check(project, "def f():\n    return 0\n")
    assert is_stub is True
    assert conf == 0.9


def test_opencodifier_risk_rating_parses_response(monkeypatch, project):
    monkeypatch.setattr(gates, "opencodifier_available", lambda: True)
    monkeypatch.setattr(
        gates,
        "_oc_decide",
        lambda request, root: {"answers": [{"level": "high", "confidence": 0.8}]},
    )
    level, conf = gates.opencodifier_risk_rating(project, "changed the auth path")
    assert level == "high"
    assert conf == 0.8


def test_opencodifier_risk_rating_empty(monkeypatch, project):
    monkeypatch.setattr(gates, "opencodifier_available", lambda: True)
    assert gates.opencodifier_risk_rating(project, "") is None


def test_oc_decide_returns_none_when_absent(monkeypatch, project):
    monkeypatch.setattr(gates, "opencodifier_available", lambda: False)
    assert gates._oc_decide({"x": 1}, project) is None


# ---------- amortyx (mocked) ----------
def test_amortyx_audit_absent(monkeypatch, project):
    monkeypatch.setattr(gates, "amortyx_available", lambda: False)
    assert gates.amortyx_audit_summary(project) is None


def test_amortyx_audit_parses(monkeypatch, project):
    monkeypatch.setattr(gates, "amortyx_available", lambda: True)
    payload = {
        "ranking": {
            "dimension": "tokens",
            "saving_rate": 0.3,
            "total_requests": 100,
            "total_baseline_input_tokens": 5000,
            "sinks": [
                {"key": "model-a", "measured_saved_input_tokens": 200, "requests": 10},
                {"key": "model-b", "measured_saved_input_tokens": 100, "requests": 5},
            ],
        }
    }
    monkeypatch.setattr(gates, "sh", lambda cmd, cwd: (0, json.dumps(payload)))
    summary = gates.amortyx_audit_summary(project)
    assert summary["total_input_tokens_saved"] == 300
    assert len(summary["top_sinks"]) == 2


def test_amortyx_audit_bad_json(monkeypatch, project):
    monkeypatch.setattr(gates, "amortyx_available", lambda: True)
    monkeypatch.setattr(gates, "sh", lambda cmd, cwd: (0, "not json"))
    assert gates.amortyx_audit_summary(project) is None


# ---------- aegis incremental (mocked) ----------
def test_aegis_incremental_no_source_files(monkeypatch, project):
    monkeypatch.setattr(gates, "aegis_available", lambda: True)
    lines, count = gates.aegis_scan_incremental(project, ["docs/x.md"])
    assert lines == []
    assert count == 0


def test_aegis_incremental_absent(monkeypatch, project):
    _write(project, "src/a.py", "x = 1\n")
    monkeypatch.setattr(gates, "aegis_available", lambda: False)
    lines, count = gates.aegis_scan_incremental(project, ["src/a.py"])
    assert lines == []
    assert count == 0


def test_aegis_incremental_uses_cache(monkeypatch, project):
    _write(project, "src/a.py", "x = 1\n")
    monkeypatch.setattr(gates, "aegis_available", lambda: True)
    monkeypatch.setattr(gates, "_tool_version", lambda tool: "1.0")
    calls = {"n": 0}

    def fake_scan(root, paths, baseline=None):
        calls["n"] += 1
        return [
            {
                "pattern": "p",
                "severity": "high",
                "location": {"file": "src/a.py", "line": 1},
                "description": "d",
            }
        ]

    monkeypatch.setattr(gates, "aegis_scan", fake_scan)
    first, count = gates.aegis_scan_incremental(project, ["src/a.py"])
    second, _ = gates.aegis_scan_incremental(project, ["src/a.py"])
    assert count == 1
    assert len(first) == 1
    assert len(second) == 1
    # The second call is a cache hit: aegis_scan invoked only once.
    assert calls["n"] == 1
