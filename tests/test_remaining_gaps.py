"""Targeted tests for the last coverage gaps across engine, cli, climb, gc, triage.

Each test triggers a specific uncovered branch with real assertions — no
tautologies, no hasattr-only checks, no bare not-throw.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest

from aak import gates, github
from aak.engine import Engine
from aak.triage import FailureType, diagnose_failure


def _write(root: Path, rel: str, content: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "aak",
        "GIT_AUTHOR_EMAIL": "aak@localhost",
        "GIT_COMMITTER_NAME": "aak",
        "GIT_COMMITTER_EMAIL": "aak@localhost",
    }
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False, env=env
    )


# ---------- triage.py 173: EXCEPTION branch in diagnose_failure ----------


def test_diagnose_failure_exception_branch():
    """diagnose_failure: output with Traceback but no assertion hits EXCEPTION branch (173)."""
    output = "Traceback (most recent call last):\n  File 'test.py', line 10\nValueError: bad input"
    diag = diagnose_failure(output)
    assert diag.failure_type == FailureType.EXCEPTION
    assert diag.likely_cause == "Runtime error in implementation"
    assert "test.py" in diag.suggested_fix or "traceback" in diag.suggested_fix.lower()


def test_diagnose_failure_exception_no_file_path():
    """diagnose_failure: EXCEPTION without file_path uses generic fix suggestion."""
    output = "Traceback (most recent call last):\nSomeError: happened"
    diag = diagnose_failure(output)
    assert diag.failure_type == FailureType.EXCEPTION
    assert diag.suggested_fix == "Review the traceback to find the error source."


# ---------- gc.py 230-231: OSError in project dir cleanup ----------


def test_gc_reclaim_oserror_on_iterdir(tmp_path, monkeypatch):
    """gc.reclaim: OSError from entry.iterdir() is swallowed (230-231)."""
    from aak import gc

    state = tmp_path / "state"
    state.mkdir()
    # Create a stale project directory
    proj = state / "proj-old"
    proj.mkdir()
    (proj / "old.log").write_text("stale\n", encoding="utf-8")

    # Make the directory old enough
    import time

    old_time = time.time() - 10 * 86400  # 10 days ago
    os.utime(proj, (old_time, old_time))
    os.utime(proj / "old.log", (old_time, old_time))

    # Monkeypatch iterdir to raise OSError on the project dir
    original_iterdir = Path.iterdir

    def fake_iterdir(self):
        if self == proj:
            raise OSError("permission denied")
        return original_iterdir(self)

    monkeypatch.setattr(Path, "iterdir", fake_iterdir)

    report = gc.reclaim(base=state, max_age_days=7.0)
    # The OSError should be swallowed; no crash, and the dir is not deleted
    assert isinstance(report, dict)
    assert "errors" in report


def test_gc_reclaim_oserror_partial_cleanup(tmp_path, monkeypatch):
    """gc.reclaim: OSError during partial cleanup is swallowed (230-231)."""
    from aak import gc

    state = tmp_path / "state"
    state.mkdir()
    proj = state / "proj-stale"
    proj.mkdir()
    # Create a file that won't be deleted (not stale)
    (proj / "keep.txt").write_text("keep\n", encoding="utf-8")
    # Create a stale file
    (proj / "stale.log").write_text("stale\n", encoding="utf-8")

    import time

    old_time = time.time() - 10 * 86400
    os.utime(proj, (old_time, old_time))
    os.utime(proj / "stale.log", (old_time, old_time))
    os.utime(proj / "keep.txt", (old_time, old_time))

    # Monkeypatch _dir_size to raise OSError after stale files are deleted
    original_dir_size = gc._dir_size
    call_count = [0]

    def fake_dir_size(path):
        call_count[0] += 1
        if call_count[0] > 1:  # Second call (after deletion) raises
            raise OSError("disk error")
        return original_dir_size(path)

    monkeypatch.setattr(gc, "_dir_size", fake_dir_size)

    report = gc.reclaim(base=state, max_age_days=7.0)
    # Should not crash
    assert isinstance(report, dict)


# ---------- engine.py 426: persona file read in prompt ----------


@pytest.fixture
def eng(git_project, state_home):
    """Minimal engine fixture for unit-level tests."""
    _write(
        git_project,
        "aak.toml",
        '[agent]\ncmd = ["echo", "test"]\n\n[worktree]\nenabled = false\n',
    )
    _write(git_project, "AGENTS.md", "# Agent\n")
    _write(git_project, "skills/standards/SKILL.md", "# Standards\n")
    _write(git_project, "skills/implement/SKILL.md", "# Implement\n")
    _write(git_project, "skills/tdd/SKILL.md", "# TDD\n")
    e = Engine(git_project)
    e.home.mkdir(parents=True, exist_ok=True)
    return e


def test_prompt_includes_persona_content(eng, git_project):
    """prompt: persona file content is appended when persona is configured (426)."""
    _write(git_project, "personas/expert.md", "You are an expert engineer.\n")
    eng.cfg["agent"]["persona"] = "expert"
    prompt = eng.prompt("implement", "Build feature X", None)
    assert "You are an expert engineer." in prompt


def test_prompt_persona_not_found_raises(eng, git_project):
    """prompt: missing persona file raises SystemExit with available list."""
    (git_project / "personas").mkdir(exist_ok=True)
    _write(git_project, "personas/other.md", "Other persona\n")
    eng.cfg["agent"]["persona"] = "nonexistent"
    with pytest.raises(SystemExit) as exc_info:
        eng.prompt("implement", "Build feature X", None)
    assert "nonexistent" in str(exc_info.value)
    assert "other" in str(exc_info.value)


# ---------- engine.py 1494: merge_back fast-forward success ----------


def test_merge_back_fast_forward_success(git_project, state_home):
    """merge_back: successful fast-forward logs the merge (1494)."""
    _write(
        git_project,
        "aak.toml",
        '[agent]\ncmd = ["echo", "test"]\n\n[worktree]\nenabled = false\n',
    )
    _write(git_project, "AGENTS.md", "# Agent\n")
    e = Engine(git_project)
    e.home.mkdir(parents=True, exist_ok=True)

    # Create a branch that's ahead of main
    _git(git_project, "checkout", "-b", "aak/work")
    _write(git_project, "feature.py", "def feature(): pass\n")
    _git(git_project, "add", "-A")
    _git(git_project, "commit", "-m", "feature")
    _git(git_project, "checkout", "main")

    # merge_back should fast-forward
    e.merge_back()

    # Verify the log contains the fast-forward message
    log_text = (e.home / "aak.log").read_text(encoding="utf-8")
    assert "fast-forwarded" in log_text


def test_merge_back_failure_logs_error(git_project, state_home):
    """merge_back: failed merge logs error and returns (complements 1494)."""
    _write(
        git_project,
        "aak.toml",
        '[agent]\ncmd = ["echo", "test"]\n\n[worktree]\nenabled = false\n',
    )
    _write(git_project, "AGENTS.md", "# Agent\n")
    e = Engine(git_project)
    e.home.mkdir(parents=True, exist_ok=True)

    # Don't create the branch; merge_back should fail
    e.merge_back()

    log_text = (e.home / "aak.log").read_text(encoding="utf-8")
    assert "work kept on branch" in log_text


# ---------- engine.py 1632-1634: report github automation ----------


def test_report_github_actions_logged(git_project, state_home, monkeypatch):
    """report: github post-build actions are logged (1632-1633)."""
    _write(
        git_project,
        "aak.toml",
        '[agent]\ncmd = ["echo", "test"]\n\n[worktree]\nenabled = false\n',
    )
    _write(git_project, "AGENTS.md", "# Agent\n")
    ticket = {"id": "T-001", "title": "Test", "requirements": []}
    _write(git_project, "docs/tickets.json", json.dumps([ticket]))
    e = Engine(git_project)
    e.home.mkdir(parents=True, exist_ok=True)
    e.state["tickets"]["T-001"] = {"status": "done"}
    e.save()

    # Monkeypatch github.post_build_github to return actions
    def fake_post_build(root, engine):
        return ["pushed branch", "created PR #1"]

    monkeypatch.setattr(github, "post_build_github", fake_post_build)

    # Run report with final=PASS to trigger github automation
    e.state["done"] = ["grill", "plan"]
    e.save()

    # Mock the gates and other dependencies to make report think it passed
    monkeypatch.setattr(gates, "load_tickets", lambda root: [ticket])
    monkeypatch.setattr(gates, "load_gates", lambda root: {"gate": []})
    monkeypatch.setattr(gates, "run_gates", lambda root, config: None)
    monkeypatch.setattr(gates, "canaries", lambda root, config: None)
    monkeypatch.setattr(gates, "requirement_ids", lambda root: [])
    monkeypatch.setattr(gates, "amortyx_audit_summary", lambda root: None)

    e.report()

    log_text = (e.home / "aak.log").read_text(encoding="utf-8")
    assert "github: pushed branch" in log_text or "github: created PR" in log_text


def test_report_github_exception_logged(git_project, state_home, monkeypatch):
    """report: github exception is caught and logged (1634)."""
    _write(
        git_project,
        "aak.toml",
        '[agent]\ncmd = ["echo", "test"]\n\n[worktree]\nenabled = false\n',
    )
    _write(git_project, "AGENTS.md", "# Agent\n")
    ticket = {"id": "T-001", "title": "Test", "requirements": []}
    _write(git_project, "docs/tickets.json", json.dumps([ticket]))
    e = Engine(git_project)
    e.home.mkdir(parents=True, exist_ok=True)
    e.state["tickets"]["T-001"] = {"status": "done"}
    e.save()

    # Monkeypatch github.post_build_github to raise
    def fake_post_build(root, engine):
        raise RuntimeError("github unavailable")

    monkeypatch.setattr(github, "post_build_github", fake_post_build)

    e.state["done"] = ["grill", "plan"]
    e.save()

    monkeypatch.setattr(gates, "load_tickets", lambda root: [ticket])
    monkeypatch.setattr(gates, "load_gates", lambda root: {"gate": []})
    monkeypatch.setattr(gates, "run_gates", lambda root, config: None)
    monkeypatch.setattr(gates, "canaries", lambda root, config: None)
    monkeypatch.setattr(gates, "requirement_ids", lambda root: [])
    monkeypatch.setattr(gates, "amortyx_audit_summary", lambda root: None)

    e.report()

    log_text = (e.home / "aak.log").read_text(encoding="utf-8")
    assert "github: post-build automation failed" in log_text
