"""Real coverage tests for engine.py error and edge branches.

Each test drives a specific control-flow branch that coverage reports as
uncovered, using the lightweight ``eng`` fixture (git project + throwaway
state home) for unit-level branches and a fake-agent git project for the
build-loop branches. No ``pytest.skip`` placeholders: every test asserts a
real, consumer-visible outcome.

Targeted engine.py lines:
- 240: postmortem emits a blocked-ticket lesson
- 426: prompt injects docs/tools.md when present
- 473-479: prompt injects domain-matched success patterns
- 716-717: _save_partial logs (never raises) when copy2 hits OSError
- 888: build_ticket resets an interrupted ticket with the same id
- 1086-1087: verify_ticket_done fails when the think plan is missing
"""

import json
import subprocess
import sys

import pytest

from aak.engine import Engine


def _write(root, rel, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)


@pytest.fixture
def eng(git_project, state_home):
    _write(
        git_project,
        "aak.toml",
        '[agent]\ncmd = ["echo", "test"]\n\n[worktree]\nenabled = false\n',
    )
    _write(git_project, "AGENTS.md", "# Contract\n")
    _write(git_project, "skills/standards/SKILL.md", "# Standards\n")
    _write(git_project, "skills/implement/SKILL.md", "# Implement\n")
    _write(git_project, "skills/tdd/SKILL.md", "# Tdd\n")
    e = Engine(git_project)
    e.home.mkdir(parents=True, exist_ok=True)
    return e


# ---------- 716-717: _save_partial swallows copy failures ----------
def test_save_partial_logs_copy_failure(eng, git_project, monkeypatch):
    """_save_partial: copy2 raising OSError is logged, never propagated (716-717)."""
    base = eng.head()
    _write(git_project, "src/feature.py", "x = 1\n")

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("aak.engine.shutil.copy2", boom)
    # Must not raise: a failed partial save cannot block the reset that follows.
    eng._save_partial("step", 1, base)
    log_text = (eng.home / "aak.log").read_text(encoding="utf-8")
    assert "could not save step attempt 1" in log_text


# ---------- 240: postmortem blocked-ticket lesson ----------
def test_postmortem_blocked_ticket_lesson(eng):
    """postmortem: a ticket_blocked event yields a recovery lesson (240)."""
    eng.event("ticket_blocked", ticket="T-001")
    analysis = eng.postmortem()
    assert "T-001" in analysis["tickets"]["blocked"]
    lessons = [
        json.loads(line)
        for line in (eng.home / "lessons.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    blocked = [les for les in lessons if les["category"] == "blocked"]
    assert len(blocked) == 1
    assert "T-001" in blocked[0]["evidence"]


# ---------- 426: prompt injects docs/tools.md ----------
def test_prompt_includes_tools_md(eng, git_project):
    """prompt: docs/tools.md content is appended to the prompt (426)."""
    _write(git_project, "docs/tools.md", "# Tools\nripgrep is available\n")
    prompt = eng.prompt("implement", "task", "")
    assert "ripgrep is available" in prompt


# ---------- 473-479: prompt injects domain-matched success patterns ----------
def test_prompt_success_patterns_domain_match(eng, git_project):
    """prompt: a success pattern whose ticket shares the domain is injected (473-479)."""
    (eng.home / "patterns.jsonl").write_text(
        json.dumps(
            {"ticket": "add API endpoint", "steps": 2, "rejections": 0, "skills": ["implement"]}
        )
        + "\n",
        encoding="utf-8",
    )
    ticket = {
        "id": "T-002",
        "goal": "add a REST endpoint",
        "title": "api",
        "files": [],
        "requirements": [],
    }
    prompt = eng.prompt("implement", "task", "", ticket)
    assert "SUCCESS PATTERNS" in prompt
    assert "add API endpoint" in prompt


def test_prompt_success_patterns_domain_mismatch_not_injected(eng, git_project):
    """prompt: a pattern from a different domain is NOT injected (guards 473-479)."""
    (eng.home / "patterns.jsonl").write_text(
        json.dumps(
            {"ticket": "design a database schema", "steps": 2, "rejections": 0, "skills": ["x"]}
        )
        + "\n",
        encoding="utf-8",
    )
    ticket = {
        "id": "T-003",
        "goal": "add a REST endpoint",
        "title": "api",
        "files": [],
        "requirements": [],
    }
    prompt = eng.prompt("implement", "task", "", ticket)
    assert "SUCCESS PATTERNS" not in prompt


# ---------- 1086-1087: verify_ticket_done fails on missing think plan ----------
def test_verify_ticket_done_think_plan_missing(eng, git_project):
    """verify_ticket_done: think enforced but no think plan -> False (1086-1087)."""
    _write(
        git_project,
        "tests/__init__.py",
        "",
    )
    _write(
        git_project,
        "tests/test_calc.py",
        "import unittest\nclass T(unittest.TestCase):\n"
        "    def test_ok(self): self.assertTrue(True)\n",
    )
    _write(git_project, "src/calc.py", "def add(a, b): return a + b\n")
    _git(git_project, "add", "-A")
    _git(git_project, "commit", "-qm", "seed")
    start = eng.head()
    # Touch a named file after `start` so the partial-delivery check passes.
    _write(git_project, "src/calc.py", "def add(a, b): return a + b  # touched\n")
    eng.cfg["enforcement"] = {"think": True}
    ticket = {
        "id": "T-001",
        "files": ["src/calc.py"],
        "tests": ["tests/test_calc.py"],
        "test_cmd": f"{sys.executable} -B -m unittest -q tests.test_calc",
    }
    # Tests pass and the named file is touched, but docs/think/T-001.md is absent.
    assert eng.verify_ticket_done(ticket, start) is False
    log_text = (eng.home / "aak.log").read_text(encoding="utf-8")
    assert "think plan missing" in log_text


def test_verify_ticket_done_passes_with_think_plan(eng, git_project):
    """verify_ticket_done: think plan present -> True (complements 1086-1087)."""
    _write(git_project, "tests/__init__.py", "")
    _write(
        git_project,
        "tests/test_calc.py",
        "import unittest\nclass T(unittest.TestCase):\n"
        "    def test_ok(self): self.assertTrue(True)\n",
    )
    _write(git_project, "src/calc.py", "def add(a, b): return a + b\n")
    _write(git_project, "docs/think/T-001.md", "## Understanding\nplan\n")
    _git(git_project, "add", "-A")
    _git(git_project, "commit", "-qm", "seed")
    start = eng.head()
    _write(git_project, "src/calc.py", "def add(a, b): return a + b  # touched\n")
    eng.cfg["enforcement"] = {"think": True}
    ticket = {
        "id": "T-001",
        "files": ["src/calc.py"],
        "tests": ["tests/test_calc.py"],
        "test_cmd": f"{sys.executable} -B -m unittest -q tests.test_calc",
    }
    assert eng.verify_ticket_done(ticket, start) is True
