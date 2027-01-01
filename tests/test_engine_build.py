"""Unit tests for aak.engine.Engine build orchestration: stage, docs_stage,
grill, plan, build_ticket, build, _build_one_sequential, verify_ticket_done,
review, split, audit.

The agent CLI, gates, and test-command execution are mocked so the
orchestration logic (retry, split, spiral, phase scheduling) is exercised
without a real model or external tools.
"""

import json

import pytest

from aak import engine, gates
from aak.engine import Engine


# ---------- helpers ----------
def _write(root, rel, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _git(root, *args):
    import subprocess

    env = {
        "GIT_AUTHOR_NAME": "aak",
        "GIT_AUTHOR_EMAIL": "aak@localhost",
        "GIT_COMMITTER_NAME": "aak",
        "GIT_COMMITTER_EMAIL": "aak@localhost",
    }
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, env=env, check=False
    )


@pytest.fixture
def build_project(git_project):
    """A git project with aak.toml and committed agent contract + skills."""
    _write(
        git_project,
        "aak.toml",
        """
attempts = 2
review_rounds = 1
audit_rounds = 1

[agent]
cmd = ["echo"]
timeout_seconds = 60

[worktree]
enabled = false

[planning]
escalate = false

[enforcement]
think = false
atomicity = true
aegis = false
opencodifier = false
amortyx = false
blocker_retries = 0
""",
    )
    _write(git_project, "AGENTS.md", "# Contract\n")
    _write(git_project, "skills/standards/SKILL.md", "# Standards\n")
    _write(git_project, "skills/implement/SKILL.md", "# Implement\n")
    _write(git_project, "skills/diagnose/SKILL.md", "# Diagnose\n")
    _write(git_project, "skills/grill/SKILL.md", "# Grill\n")
    _write(git_project, "skills/research/SKILL.md", "# Research\n")
    _write(git_project, "skills/spec/SKILL.md", "# Spec\n")
    _write(git_project, "skills/codebase-design/SKILL.md", "# Design\n")
    _write(git_project, "skills/scaffold/SKILL.md", "# Scaffold\n")
    _write(git_project, "skills/tickets/SKILL.md", "# Tickets\n")
    _git(git_project, "add", "-A")
    _git(git_project, "commit", "-qm", "setup")
    return git_project


@pytest.fixture
def beng(build_project):
    e = Engine(build_project)
    e.home.mkdir(parents=True, exist_ok=True)
    return e


# ---------- stage / docs_stage ----------
def test_stage_skips_when_done(beng):
    beng.state["done"].append("grill")
    called = []

    def fake_attempt(*a, **k):
        called.append(1)
        return True

    beng.attempt_step = fake_attempt
    beng.stage("grill", "grill", "task", lambda b, c: None)
    assert called == []  # skipped because already done


def test_stage_runs_and_commits(beng, monkeypatch):
    beng.attempt_step = lambda *a, **k: True
    committed = []

    def _commit(msg):
        committed.append(msg)

    beng.commit = _commit
    beng.stage("grill", "grill", "task", lambda b, c: None)
    assert "grill" in beng.state["done"]
    assert committed == ["aak: grill"]


def test_stage_raises_on_failure(beng, monkeypatch):
    beng.attempt_step = lambda *a, **k: False
    with pytest.raises(SystemExit, match="failed every attempt"):
        beng.stage("grill", "grill", "task", lambda b, c: None)


def test_docs_stage_checks_only_changed(beng, monkeypatch):
    # docs_stage wraps the check to enforce only_changed + the gate.
    gate_called = []

    def fake_gate(root):
        gate_called.append(root)

    def fake_attempt(name, skill, task, check, **kw):
        # Invoke the wrapped check so the gate runs.
        check(beng.head(), [])
        return True

    beng.attempt_step = fake_attempt
    beng.commit = lambda msg: None
    # only_changed passes when nothing changed.
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    beng.docs_stage("research", "research", "task", ["docs/research.md"], fake_gate)
    assert gate_called  # the gate ran


# ---------- grill / plan ----------
def test_grill_autonomous(beng, monkeypatch):
    # Mock attempt_step to succeed and the intake gate to pass.
    beng.attempt_step = lambda *a, **k: True
    beng.commit = lambda msg: None
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    monkeypatch.setattr(gates, "intake", lambda root: None)
    beng.grill(interview=False)
    assert "grill" in beng.state["done"]


def test_grill_interview(beng, monkeypatch):
    beng.attempt_step = lambda *a, **k: True
    beng.commit = lambda msg: None
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    monkeypatch.setattr(gates, "intake", lambda root: None)
    beng.grill(interview=True)
    assert "grill" in beng.state["done"]


def test_plan_runs_all_stages(beng, monkeypatch):
    # Mock every gate and attempt_step so plan() completes.
    beng.attempt_step = lambda *a, **k: True
    beng.commit = lambda msg: None
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    monkeypatch.setattr(gates, "intake", lambda root: None)
    monkeypatch.setattr(gates, "research", lambda root: None)
    monkeypatch.setattr(gates, "requirement_ids", lambda root: None)
    monkeypatch.setattr(gates, "sections", lambda root, path, spec: None)
    monkeypatch.setattr(gates, "load_gates", lambda root: {"gate": [], "protected": []})
    monkeypatch.setattr(gates, "run_gates", lambda root, config: None)
    monkeypatch.setattr(gates, "canaries", lambda root, config: None)
    monkeypatch.setattr(gates, "load_tickets", lambda root: [])
    beng.plan()
    for stage in ("research", "spec", "design", "scaffold", "tickets"):
        assert stage in beng.state["done"]


# ---------- verify_ticket_done ----------
def test_verify_ticket_done_tests_fail(beng, monkeypatch):
    ticket = {
        "id": "T-001",
        "files": ["src/a.py"],
        "tests": ["tests/test_a.py"],
        "test_cmd": "pytest",
    }
    monkeypatch.setattr(engine, "sh", lambda cmd, cwd: (1, "fail"))
    assert beng.verify_ticket_done(ticket, beng.head()) is False


def test_verify_ticket_done_no_files_touched(beng, monkeypatch):
    ticket = {
        "id": "T-001",
        "files": ["src/a.py"],
        "tests": ["tests/test_a.py"],
        "test_cmd": "pytest",
    }
    monkeypatch.setattr(engine, "sh", lambda cmd, cwd: (0, "pass"))
    monkeypatch.setattr(beng, "changed", lambda base: [])
    assert beng.verify_ticket_done(ticket, beng.head()) is False


def test_verify_ticket_done_partial_delivery(beng, monkeypatch):
    ticket = {
        "id": "T-001",
        "files": ["src/a.py", "src/b.py"],
        "tests": ["tests/test_a.py"],
        "test_cmd": "pytest",
    }
    monkeypatch.setattr(engine, "sh", lambda cmd, cwd: (0, "pass"))
    # Only one of two named files touched.
    monkeypatch.setattr(beng, "changed", lambda base: ["src/a.py"])
    assert beng.verify_ticket_done(ticket, beng.head()) is False


def test_verify_ticket_done_success(beng, monkeypatch):
    ticket = {
        "id": "T-001",
        "files": ["src/a.py"],
        "tests": ["tests/test_a.py"],
        "test_cmd": "pytest",
    }
    monkeypatch.setattr(engine, "sh", lambda cmd, cwd: (0, "pass"))
    monkeypatch.setattr(beng, "changed", lambda base: ["src/a.py"])
    assert beng.verify_ticket_done(ticket, beng.head()) is True


# ---------- review ----------
def test_review_pass(beng, monkeypatch):
    ticket = {"id": "T-001", "goal": "do it"}

    def fake_attempt(name, skill, task, check, **kw):
        # Simulate the agent writing a PASS verdict, then run the check.
        _write(beng.work_root, "docs/reviews/T-001.md", "Looks good.\nVERDICT: PASS\n")
        check(beng.head(), ["docs/reviews/T-001.md"])
        return True

    beng.attempt_step = fake_attempt
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    monkeypatch.setattr(gates, "text_of", lambda root, rel: "Looks good.\nVERDICT: PASS\n")
    result = beng.review(ticket, beng.head())
    assert result is None  # PASS returns None


def test_review_changes(beng, monkeypatch):
    ticket = {"id": "T-001", "goal": "do it"}

    def fake_attempt(name, skill, task, check, **kw):
        _write(beng.work_root, "docs/reviews/T-001.md", "Fix this.\nVERDICT: CHANGES\n")
        check(beng.head(), ["docs/reviews/T-001.md"])
        return True

    beng.attempt_step = fake_attempt
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    monkeypatch.setattr(gates, "text_of", lambda root, rel: "Fix this.\nVERDICT: CHANGES\n")
    result = beng.review(ticket, beng.head())
    assert result is not None
    assert "Fix this" in result


def test_review_no_verdict(beng, monkeypatch):
    ticket = {"id": "T-001", "goal": "do it"}
    beng.attempt_step = lambda *a, **k: False
    beng.cfg["allow_unreviewed"] = False
    result = beng.review(ticket, beng.head())
    assert result == "The reviewer produced no verdict."


# ---------- split ----------
def test_split_non_numeric_id(beng):
    # T-00X does not end in a digit; split refuses.
    assert beng.split({"id": "T-00X"}, []) is False


def test_split_success(beng, monkeypatch):
    ticket = {"id": "T-001"}
    tickets = [ticket]

    def fake_attempt(name, skill, task, check, **kw):
        # Simulate the agent replacing T-001 with T-001a and T-001b.
        _write(
            beng.work_root,
            "docs/tickets.json",
            json.dumps(
                [
                    {
                        "id": "T-001a",
                        "title": "a",
                        "goal": "g",
                        "requirements": [],
                        "files": [],
                        "tests": [],
                        "test_cmd": "pytest",
                        "depends": [],
                    },
                    {
                        "id": "T-001b",
                        "title": "b",
                        "goal": "g",
                        "requirements": [],
                        "files": [],
                        "tests": [],
                        "test_cmd": "pytest",
                        "depends": [],
                    },
                ]
            ),
        )
        return True

    beng.attempt_step = fake_attempt
    beng.commit = lambda msg: None
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    monkeypatch.setattr(
        gates,
        "load_tickets",
        lambda root: [
            {
                "id": "T-001a",
                "title": "a",
                "goal": "g",
                "requirements": [],
                "files": [],
                "tests": [],
                "test_cmd": "pytest",
            },
            {
                "id": "T-001b",
                "title": "b",
                "goal": "g",
                "requirements": [],
                "files": [],
                "tests": [],
                "test_cmd": "pytest",
            },
        ],
    )
    assert beng.split(ticket, tickets) is True


def test_split_failure(beng, monkeypatch):
    beng.attempt_step = lambda *a, **k: False
    assert beng.split({"id": "T-001"}, [{"id": "T-001"}]) is False


# ---------- _build_one_sequential ----------
def test_build_one_sequential_success(beng, monkeypatch):
    ticket = {"id": "T-001"}
    monkeypatch.setattr(beng, "build_ticket", lambda t: True)
    status = {}
    assert beng._build_one_sequential(ticket, [ticket], status, 0) is True


def test_build_one_sequential_split(beng, monkeypatch):
    ticket = {"id": "T-001"}
    monkeypatch.setattr(beng, "build_ticket", lambda t: False)
    monkeypatch.setattr(beng, "split", lambda t, tickets: True)
    status = {}
    assert beng._build_one_sequential(ticket, [ticket], status, 0) is False


def test_build_one_sequential_retry(beng, monkeypatch):
    ticket = {"id": "T-001"}
    monkeypatch.setattr(beng, "build_ticket", lambda t: False)
    monkeypatch.setattr(beng, "split", lambda t, tickets: False)
    monkeypatch.setattr(gates, "detect_spirals", lambda events, threshold=2: [])
    monkeypatch.setattr(beng, "postmortem", lambda: None)
    status = {}
    # blocker_retries = 1 in the fixture config.
    assert beng._build_one_sequential(ticket, [ticket], status, 1) is False
    assert status["T-001"]["retries"] == 1


def test_build_one_sequential_blocked(beng, monkeypatch):
    ticket = {"id": "T-001"}
    monkeypatch.setattr(beng, "build_ticket", lambda t: False)
    monkeypatch.setattr(beng, "split", lambda t, tickets: False)
    monkeypatch.setattr(gates, "detect_spirals", lambda events, threshold=2: [])
    monkeypatch.setattr(beng, "postmortem", lambda: None)
    status = {"T-001": {"retries": 1}}
    assert beng._build_one_sequential(ticket, [ticket], status, 1) is False
    assert status["T-001"]["status"] == "blocked"


# ---------- _build_one ----------
def test_build_one_marks_done(beng, monkeypatch):
    ticket = {"id": "T-001"}
    monkeypatch.setattr(beng, "_build_one_sequential", lambda t, tickets, status, r: True)
    status = {}
    beng._build_one(ticket, [ticket], status, 0)
    assert status["T-001"]["status"] == "done"


# ---------- build ----------
def test_build_invalid_plan(beng, monkeypatch):
    monkeypatch.setattr(gates, "load_tickets", lambda root: [{"id": "T-001"}])
    monkeypatch.setattr(engine.validate, "validate_plan", lambda tickets, root: ["cycle detected"])
    with pytest.raises(SystemExit, match="plan problems"):
        beng.build()


def test_build_all_done(beng, monkeypatch):
    # One ticket already done: build returns immediately.
    tickets = [
        {
            "id": "T-001",
            "title": "t",
            "goal": "g",
            "requirements": [],
            "files": [],
            "tests": [],
            "test_cmd": "pytest",
            "depends": [],
        }
    ]
    monkeypatch.setattr(gates, "load_tickets", lambda root: tickets)
    monkeypatch.setattr(engine.validate, "validate_plan", lambda tickets, root: [])
    monkeypatch.setattr(engine.scheduler, "split_phase_files", lambda tickets, home: [])
    beng.state["tickets"]["T-001"] = {"status": "done"}
    beng.build()  # returns without building


def test_build_sequential(beng, monkeypatch):
    tickets = [
        {
            "id": "T-001",
            "title": "t",
            "goal": "g",
            "requirements": [],
            "files": [],
            "tests": [],
            "test_cmd": "pytest",
            "depends": [],
        }
    ]
    monkeypatch.setattr(gates, "load_tickets", lambda root: tickets)
    monkeypatch.setattr(engine.validate, "validate_plan", lambda tickets, root: [])
    monkeypatch.setattr(engine.scheduler, "split_phase_files", lambda tickets, home: [])
    built = []

    def fake_build_one(ticket, tickets, status, max_retries):
        built.append(ticket["id"])
        status.setdefault(ticket["id"], {})["status"] = "done"

    monkeypatch.setattr(beng, "_build_one", fake_build_one)
    monkeypatch.setattr(beng, "_merge_wave_results", lambda wave: None)
    beng.build()
    assert built == ["T-001"]


# ---------- build loop feedback integration ----------
def test_build_loop_processes_feedback(beng, monkeypatch):
    """build() calls process_feedback at the wave boundary: scoped feedback becomes a ticket."""
    tickets = [
        {
            "id": "T-001",
            "title": "t",
            "goal": "g",
            "requirements": [],
            "files": [],
            "tests": [],
            "test_cmd": "pytest",
            "depends": [],
        }
    ]
    monkeypatch.setattr(gates, "load_tickets", lambda root: tickets)
    monkeypatch.setattr(engine.validate, "validate_plan", lambda tickets, root: [])
    monkeypatch.setattr(engine.scheduler, "split_phase_files", lambda tickets, home: [])
    beng.state["tickets"]["T-001"] = {"status": "done"}

    # Scoped feedback captured before the build starts.
    beng.add_feedback(
        "Fix the login crash",
        metadata={"files": ["src/login.py"], "tests": ["tests/test_login.py"]},
    )

    # Stop the loop after the first iteration: the feedback ticket is new and
    # would otherwise be built (the fixture has no aak.gates.toml).
    # build() loads tickets three times: pre-build validation, process_feedback
    # inside the first loop iteration, then the loop's own load (which must
    # escape). Allow the first two; raise on the third.
    iterations = {"n": 0}
    original_load = gates.load_tickets

    def load_once(root):
        iterations["n"] += 1
        if iterations["n"] > 2:
            raise SystemExit  # escape the while loop after one iteration
        return original_load(root)

    monkeypatch.setattr(gates, "load_tickets", load_once)

    with pytest.raises(SystemExit):
        beng.build()

    # The feedback was converted to a ticket during the build loop: the
    # pre-existing T-001 plus the new feedback ticket.
    tickets_path = beng.root / "docs" / "tickets.json"
    written = json.loads(tickets_path.read_text())
    assert len(written) == 2
    assert written[1]["source_feedback"].startswith("FB-")
    assert written[1]["files"] == ["src/login.py"]
    # The feedback item is marked resolved.
    feedback = json.loads((beng.root / "docs" / "feedback.jsonl").read_text().strip())
    assert feedback["resolution"]


# ---------- audit ----------
def test_audit_no_tickets_added(beng, monkeypatch):
    # audit_rounds = 1; the audit step adds no tickets, so it stops after one round.
    beng.attempt_step = lambda *a, **k: True
    beng.commit = lambda msg: None
    monkeypatch.setattr(gates, "load_tickets", lambda root: [])
    beng.audit()
    assert beng.state["audits"] == 1


def test_audit_tickets_added_then_stop(beng, monkeypatch):
    # First round adds a ticket (triggers build), second round adds none.
    calls = {"n": 0}

    def fake_attempt(name, skill, task, check, **kw):
        calls["n"] += 1
        return True

    beng.attempt_step = fake_attempt
    beng.commit = lambda msg: None
    beng.build = lambda: None

    def fake_load(root):
        # After the first audit round, a ticket exists; the second round adds none.
        if calls["n"] >= 1:
            return [
                {
                    "id": "T-001",
                    "title": "t",
                    "goal": "g",
                    "requirements": [],
                    "files": [],
                    "tests": [],
                    "test_cmd": "pytest",
                }
            ]
        return []

    monkeypatch.setattr(gates, "load_tickets", fake_load)
    beng.audit()
    # audit_rounds = 1, so it runs once.
    assert beng.state["audits"] == 1


# ---------- build_ticket: full happy path ----------
def test_build_ticket_happy_path(beng, monkeypatch):
    """Drive build_ticket through think-off, red, green, review-pass, verify."""
    ticket = {
        "id": "T-001",
        "title": "do it",
        "goal": "implement",
        "requirements": ["R-001"],
        "files": ["src/a.py"],
        "tests": ["tests/test_a.py"],
        "test_cmd": "pytest",
    }
    # Mock gates so the checks pass.
    monkeypatch.setattr(gates, "load_gates", lambda root: {"gate": [], "protected": []})
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    monkeypatch.setattr(gates, "hygiene", lambda root, base: None)
    monkeypatch.setattr(gates, "enforce_decision_framework", lambda root, ticket, code: None)
    monkeypatch.setattr(gates, "run_gates", lambda root, config: None)
    monkeypatch.setattr(gates, "text_of", lambda root, rel: "Looks good.\nVERDICT: PASS\n")
    # The test command fails first (red), then passes (green).
    sh_calls = {"n": 0}

    def fake_sh(cmd, cwd):
        sh_calls["n"] += 1
        if sh_calls["n"] == 1:
            return (1, "test failed")  # red: tests fail before implementation
        return (0, "test passed")  # green and verify

    monkeypatch.setattr(engine, "sh", fake_sh)
    monkeypatch.setattr(engine.triage, "verify_success", lambda code, out: (True, ""))

    # attempt_step: invoke the check so gates run, then succeed.
    def fake_attempt(name, skill, task, check, **kw):
        check(beng.head(), ["src/a.py", "tests/test_a.py"])
        return True

    beng.attempt_step = fake_attempt
    beng.commit = lambda msg: None
    # review returns None (PASS).
    monkeypatch.setattr(beng, "review", lambda ticket, start: None)
    # verify_ticket_done passes.
    monkeypatch.setattr(beng, "verify_ticket_done", lambda ticket, start: True)
    monkeypatch.setattr(beng, "changed", lambda base: ["src/a.py", "tests/test_a.py"])

    assert beng.build_ticket(ticket) is True


def test_build_ticket_test_step_fails(beng, monkeypatch):
    """The red (test) step fails every attempt: build_ticket returns False."""
    ticket = {
        "id": "T-001",
        "title": "do it",
        "goal": "implement",
        "requirements": ["R-001"],
        "files": ["src/a.py"],
        "tests": ["tests/test_a.py"],
        "test_cmd": "pytest",
    }
    monkeypatch.setattr(gates, "load_gates", lambda root: {"gate": [], "protected": []})
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    monkeypatch.setattr(gates, "hygiene", lambda root, base: None)
    monkeypatch.setattr(engine, "sh", lambda cmd, cwd: (1, "fail"))
    beng.attempt_step = lambda *a, **k: False
    beng.commit = lambda msg: None
    assert beng.build_ticket(ticket) is False


def test_build_ticket_with_escalation(beng, monkeypatch):
    """An escalation file adds target/invariant/proof to the brief."""
    ticket = {
        "id": "T-001",
        "title": "do it",
        "goal": "implement",
        "requirements": ["R-001"],
        "files": ["src/a.py"],
        "tests": ["tests/test_a.py"],
        "test_cmd": "pytest",
    }
    _write(
        beng.work_root,
        "docs/escalations.json",
        json.dumps(
            [
                {
                    "id": "T-001",
                    "mode": "leap",
                    "target": "10x",
                    "invariant": "safe",
                    "proof": "tests",
                }
            ]
        ),
    )
    monkeypatch.setattr(gates, "load_gates", lambda root: {"gate": [], "protected": []})
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    monkeypatch.setattr(gates, "hygiene", lambda root, base: None)
    monkeypatch.setattr(gates, "enforce_decision_framework", lambda root, ticket, code: None)
    monkeypatch.setattr(gates, "run_gates", lambda root, config: None)
    monkeypatch.setattr(gates, "text_of", lambda root, rel: "ok\nVERDICT: PASS\n")

    # Counter-based sh mock: first call (red step) returns failure, subsequent calls (green step) return success.
    sh_calls = {"count": 0}

    def fake_sh(cmd, cwd):
        sh_calls["count"] += 1
        if sh_calls["count"] == 1:
            return (1, "fail")  # Red step: tests must fail
        return (0, "pass")  # Green step: tests must pass

    monkeypatch.setattr(engine, "sh", fake_sh)
    monkeypatch.setattr(engine.triage, "verify_success", lambda code, out: (True, ""))

    def fake_attempt(name, skill, task, check, **kw):
        check(beng.head(), ["src/a.py", "tests/test_a.py"])
        return True

    beng.attempt_step = fake_attempt
    beng.commit = lambda msg: None
    monkeypatch.setattr(beng, "review", lambda ticket, start: None)
    monkeypatch.setattr(beng, "verify_ticket_done", lambda ticket, start: True)
    monkeypatch.setattr(beng, "changed", lambda base: ["src/a.py", "tests/test_a.py"])
    assert beng.build_ticket(ticket) is True


def test_build_ticket_premature_done(beng, monkeypatch):
    """verify_ticket_done fails: the ticket is reverted and build_ticket returns False."""
    ticket = {
        "id": "T-001",
        "title": "do it",
        "goal": "implement",
        "requirements": ["R-001"],
        "files": ["src/a.py"],
        "tests": ["tests/test_a.py"],
        "test_cmd": "pytest",
    }
    monkeypatch.setattr(gates, "load_gates", lambda root: {"gate": [], "protected": []})
    monkeypatch.setattr(gates, "only_changed", lambda changed, rel, msg: None)
    monkeypatch.setattr(gates, "hygiene", lambda root, base: None)
    monkeypatch.setattr(gates, "enforce_decision_framework", lambda root, ticket, code: None)
    monkeypatch.setattr(gates, "run_gates", lambda root, config: None)
    monkeypatch.setattr(gates, "text_of", lambda root, rel: "ok\nVERDICT: PASS\n")

    # Counter-based sh mock: first call (red step) returns failure, subsequent calls (green step) return success.
    sh_calls = {"count": 0}

    def fake_sh(cmd, cwd):
        sh_calls["count"] += 1
        if sh_calls["count"] == 1:
            return (1, "fail")  # Red step: tests must fail
        return (0, "pass")  # Green step: tests must pass

    monkeypatch.setattr(engine, "sh", fake_sh)
    monkeypatch.setattr(engine.triage, "verify_success", lambda code, out: (True, ""))

    def fake_attempt(name, skill, task, check, **kw):
        check(beng.head(), ["src/a.py", "tests/test_a.py"])
        return True

    beng.attempt_step = fake_attempt
    beng.commit = lambda msg: None
    monkeypatch.setattr(beng, "review", lambda ticket, start: None)
    monkeypatch.setattr(beng, "verify_ticket_done", lambda ticket, start: False)
    monkeypatch.setattr(beng, "changed", lambda base: ["src/a.py", "tests/test_a.py"])
    assert beng.build_ticket(ticket) is False


# ---------- _build_wave_parallel ----------
def test_build_wave_parallel_dirty_worktree(beng, monkeypatch):
    """A dirty main worktree refuses the parallel wave."""
    _write(beng.root, "dirty.txt", "uncommitted\n")
    wave = [{"id": "T-001"}, {"id": "T-002"}]
    groups = [["T-001"], ["T-002"]]
    assert beng._build_wave_parallel(wave, groups, [], {}, 0) is False


def test_build_wave_parallel_success(beng, monkeypatch):
    """Two tickets build in parallel worktrees and are marked done."""
    built = []

    def fake_sequential(ticket, tickets, status, max_retries):
        built.append(ticket["id"])
        return True

    monkeypatch.setattr(beng, "_build_one_sequential", fake_sequential)
    wave = [{"id": "T-001"}, {"id": "T-002"}]
    groups = [[{"id": "T-001"}], [{"id": "T-002"}]]  # Groups contain ticket dicts, not string IDs
    status = {}
    result = beng._build_wave_parallel(wave, groups, wave, status, 0)
    assert result is None  # returns None (falsy) only on refusal; success path returns None too
    assert sorted(built) == ["T-001", "T-002"]
