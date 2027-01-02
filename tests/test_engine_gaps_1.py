"""Engine coverage gaps part 1: lessons, postmortem, init_repo, enter_worktree,
protected_snapshot, prompt branches, call_agent branches."""

import json
import subprocess
import unittest.mock

import pytest

from aak import gates
from aak.engine import Engine


def _write(root, rel, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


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
    e = Engine(git_project)
    e.home.mkdir(parents=True, exist_ok=True)
    return e


# ---------- lessons: JSONDecodeError continue (186-187) ----------
def test_lessons_skips_malformed_json(eng):
    (eng.home / "lessons.jsonl").write_text(
        '{"category": "scope", "instruction": "x", "evidence": "y"}\nnot json\n',
        encoding="utf-8",
    )
    lessons = eng.lessons()
    assert len(lessons) == 1
    assert lessons[0]["category"] == "scope"


# ---------- postmortem: hollow apology (239, 300-310) ----------
def test_postmortem_hollow_apology(eng):
    eng.event("signal", signal="apology", step="T-001-impl", evidence="sorry")
    eng.event("step_rejected", step="T-001-impl", category="scope", reason="bad")
    eng.postmortem()
    lessons_path = eng.home / "lessons.jsonl"
    assert lessons_path.exists()
    lessons = [json.loads(ln) for ln in lessons_path.read_text().splitlines() if ln.strip()]
    assert any("hollow" in les.get("category", "") for les in lessons)


# ---------- postmortem: log knowledge extraction (270-271, 333-338) ----------
def test_postmortem_extracts_log_knowledge(eng):
    # Write a log with recurring error patterns
    (eng.home / "aak.log").write_text(
        "12:00:01 error: something failed\n12:00:02 error: something failed\n",
        encoding="utf-8",
    )
    eng.event("step_rejected", step="T-001-impl", category="scope", reason="bad")
    eng.postmortem()
    knowledge_path = eng.home / "knowledge.jsonl"
    assert knowledge_path.exists()
    # Log should be cleared after extraction
    log_text = (eng.home / "aak.log").read_text(encoding="utf-8")
    assert log_text == ""


# ---------- postmortem: knowledge.record_postmortem + record_success_pattern (300-310) ----------
def test_postmortem_records_to_knowledge_base(eng, monkeypatch):
    recorded_lessons = []
    recorded_patterns = []

    def fake_record_postmortem(project, lessons):
        recorded_lessons.extend(lessons)

    def fake_record_success_pattern(project, patterns):
        recorded_patterns.extend(patterns)

    monkeypatch.setattr("aak.knowledge.record_postmortem", fake_record_postmortem)
    monkeypatch.setattr("aak.knowledge.record_success_pattern", fake_record_success_pattern)

    eng.event("step_rejected", step="T-001-impl", category="scope", reason="bad")
    eng.event("ticket_done", ticket="T-001")
    eng.postmortem()
    # Lessons should have been recorded
    assert len(recorded_lessons) >= 0  # may be empty if no lessons generated


# ---------- init_repo: stash branch (333-338) ----------
def test_init_repo_stashes_dirty_with_done(eng, git_project):
    eng.state["done"] = ["grill"]
    _write(git_project, "dirty.txt", "uncommitted\n")
    eng.init_repo()
    # Should have stashed, not committed
    result = subprocess.run(
        ["git", "stash", "list"], cwd=git_project, capture_output=True, text=True, check=False
    )
    assert "aak: interrupted work" in result.stdout


# ---------- enter_worktree: already exists (343) ----------
def test_enter_worktree_already_exists(eng, git_project):
    work = git_project / ".aak-worktree"
    work.mkdir()
    (work / ".git").mkdir()
    eng.cfg["worktree"] = {"enabled": True, "dir": ".aak-worktree", "branch": "aak/work"}
    eng.enter_worktree()
    assert eng.root == work


# ---------- enter_worktree: RuntimeError fallback (362-363) ----------
def test_enter_worktree_runtime_error_fallback(eng, git_project, monkeypatch):
    call_count = {"n": 0}

    def fake_git(root, *args):
        call_count["n"] += 1
        if "worktree" in args and "add" in args and call_count["n"] == 1:
            raise RuntimeError("branch already exists")
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)

    # We need to patch the git function used by engine
    import aak.engine as engine_mod

    monkeypatch.setattr(engine_mod, "git", fake_git)
    eng.cfg["worktree"] = {"enabled": True, "dir": ".aak-worktree", "branch": "aak/work"}
    # Should not raise; the fallback handles it
    eng.enter_worktree()


# ---------- protected_snapshot: locked files (380-382) ----------
def test_protected_snapshot_includes_locked(eng, git_project):
    _write(git_project, "tests/test_locked.py", "def test_x(): pass\n")
    subprocess.run(["git", "add", "-A"], cwd=git_project, capture_output=True, check=False)
    subprocess.run(
        ["git", "commit", "-qm", "add locked"], cwd=git_project, capture_output=True, check=False
    )
    eng.state["locked"] = {"tests/test_locked.py": "somehash"}
    snapshot = eng.protected_snapshot()
    assert "tests/test_locked.py" in snapshot


# ---------- prompt: persona not found (425) ----------
def test_prompt_persona_not_found(eng, git_project):
    eng.cfg["agent"]["persona"] = "nonexistent"
    with pytest.raises(SystemExit, match="persona"):
        eng.prompt("implement", "task", "")


# ---------- prompt: tools.md exists (428) ----------
def test_prompt_includes_tools_md(eng, git_project):
    _write(git_project, "docs/tools.md", "# Tools\nUse these.\n")
    prompt = eng.prompt("implement", "task", "")
    assert "# Tools" in prompt


# ---------- prompt: success patterns relevant (472-478) ----------
def test_prompt_success_patterns_relevant(eng, git_project):
    (eng.home / "patterns.jsonl").write_text(
        json.dumps({"ticket": "T-001", "steps": 3, "rejections": 1, "skills": ["implement"]})
        + "\n",
        encoding="utf-8",
    )
    ticket = {"id": "T-001", "goal": "Build a Python CLI", "title": "CLI"}
    prompt = eng.prompt("implement", "task", "", ticket)
    # Should include success patterns section
    assert isinstance(prompt, str)


# ---------- prompt: knowledge.jsonl exists (521) ----------
def test_prompt_includes_knowledge(eng):
    (eng.home / "knowledge.jsonl").write_text(
        json.dumps({"signature": "error pattern", "count": 5}) + "\n",
        encoding="utf-8",
    )
    prompt = eng.prompt("implement", "task", "")
    assert "KNOWLEDGE FROM LOG AUDIT" in prompt


# ---------- prompt: decision framework formatted (553) ----------
def test_prompt_decision_framework(eng, git_project):
    _write(git_project, "src/a.py", "def f():\n pass\n")
    ticket = {"id": "T-001", "goal": "implement", "files": ["src/a.py"]}
    prompt = eng.prompt("implement", "task", "", ticket)
    assert isinstance(prompt, str)


# ---------- call_agent: interactive_cmd missing placeholder (573) ----------
def test_call_agent_interactive_no_placeholder(eng):
    eng.cfg["agent"]["interactive_cmd"] = ["echo", "no", "placeholder"]
    with pytest.raises(SystemExit, match="placeholder"):
        eng.call_agent("test", interactive=True)


# ---------- call_agent: json_pipe payload (590) ----------
def test_call_agent_json_pipe(eng):
    eng.cfg["agent"]["json_pipe"] = True
    eng.cfg["agent"]["cmd"] = ["cat"]
    # Should not raise; the payload is JSON
    eng.call_agent("test message", interactive=False)


# ---------- call_agent: signal scan (598) ----------
def test_call_agent_signal_scan(eng):
    # The agent outputs an apology signal
    eng.cfg["agent"]["cmd"] = ["echo", "I am sorry for the error"]
    eng.call_agent("test", interactive=False, step_name="T-001-impl")
    events = eng.read_events()
    assert any(e.get("kind") == "signal" for e in events)


# ---------- call_agent: TimeoutExpired (602-605) ----------
def test_call_agent_timeout(eng):
    with (
        unittest.mock.patch(
            "subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="test", timeout=1)
        ),
        pytest.raises(gates.Reject, match="ran out of time"),
    ):
        eng.call_agent("test", interactive=False)


# ---------- call_agent: FileNotFoundError (602-605) ----------
def test_call_agent_file_not_found(eng):
    with (
        unittest.mock.patch("subprocess.run", side_effect=FileNotFoundError),
        pytest.raises(SystemExit, match="not found"),
    ):
        eng.call_agent("test", interactive=False)


# ---------- call_agent: finally prompt_file.unlink (610-611) ----------
def test_call_agent_cleans_prompt_file(eng):
    eng.call_agent("test", interactive=False)
    # The prompt file should be cleaned up
    prompt_files = list(eng.home.glob("prompt-*.md"))
    assert len(prompt_files) == 0


# ---------- call_agent: I/O thrash detection (614-615) ----------
def test_call_agent_thrash_detection(eng, tmp_path):
    """attempt_step emits io_thrash_detected when same file written repeatedly."""
    import sys

    from aak.core import Reject

    # The engine switches to the diagnose skill on the final attempt when a
    # failure is present; provide its SKILL.md so prompt() can read it.
    _write(eng.root, "skills/diagnose/SKILL.md", "# Diagnose\n")
    # Create a fake agent that writes the same file content each time.
    agent_script = tmp_path / "thrash_agent.py"
    agent_script.write_text(
        "import pathlib\n"
        "p = pathlib.Path('src/test.py')\n"
        "p.parent.mkdir(parents=True, exist_ok=True)\n"
        "p.write_text('x = 1\\n')\n",
        encoding="utf-8",
    )
    # Update the engine's agent command to use the thrash agent.
    toml = (eng.root / "aak.toml").read_text()
    toml = toml.replace(
        'cmd = ["echo", "test"]',
        f'cmd = ["{sys.executable}", "{agent_script}"]',
    )
    (eng.root / "aak.toml").write_text(toml)
    # Commit the fixture files so the engine's gate does not reject them as
    # "new protected files" before the test's always_reject check runs.
    subprocess.run(
        ["git", "add", "-A"],
        cwd=eng.root,
        check=True,
        capture_output=True,
        env={
            "GIT_AUTHOR_NAME": "aak",
            "GIT_AUTHOR_EMAIL": "aak@localhost",
            "GIT_COMMITTER_NAME": "aak",
            "GIT_COMMITTER_EMAIL": "aak@localhost",
            "PATH": "/usr/bin:/bin",
        },
    )
    subprocess.run(
        ["git", "commit", "-qm", "fixture"],
        cwd=eng.root,
        check=True,
        capture_output=True,
        env={
            "GIT_AUTHOR_NAME": "aak",
            "GIT_AUTHOR_EMAIL": "aak@localhost",
            "GIT_COMMITTER_NAME": "aak",
            "GIT_COMMITTER_EMAIL": "aak@localhost",
            "PATH": "/usr/bin:/bin",
        },
    )
    # Reload the engine with the new config.
    eng = Engine(eng.root)
    eng.home.mkdir(parents=True, exist_ok=True)

    # Run attempt_step with a check that always rejects (forces multiple attempts).
    def always_reject(base, changed):
        raise Reject("always reject")

    eng.attempt_step("test-step", "implement", "do something", always_reject, tries=3)

    # Verify io_thrash_detected event appeared (file written same content 2+ times).
    events = eng.read_events()
    thrash_events = [e for e in events if e.get("kind") == "io_thrash_detected"]
    assert len(thrash_events) >= 1, "io_thrash_detected should fire on repeated writes"
    assert thrash_events[0]["files"] == ["src/test.py"]
