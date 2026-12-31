"""Unit tests for aak.engine.Engine: the deterministic build driver.

Covers state bookkeeping, event log, triage queue, lessons/patterns, git
operations, worktree isolation, prompt assembly, and the build orchestration
with a mocked agent. The agent CLI is never invoked; call_agent is patched.
"""

import json
import subprocess

import pytest

from aak import engine
from aak.core import Reject
from aak.engine import Engine


# ---------- helpers ----------
def _write(root, rel, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _git(root, *args):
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
def engine_project(git_project):
    """A git project with a minimal aak.toml so Engine can initialize."""
    _write(
        git_project,
        "aak.toml",
        """
attempts = 2
review_rounds = 1
audit_rounds = 1

[agent]
cmd = ["echo"]
interactive_cmd = ["echo"]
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
    _git(git_project, "add", "-A")
    _git(git_project, "commit", "-qm", "add aak.toml")
    return git_project


@pytest.fixture
def eng(engine_project):
    e = Engine(engine_project)
    # Engine.__init__ does not create the state home; init_repo does. Tests that
    # write to eng.home need it to exist.
    e.home.mkdir(parents=True, exist_ok=True)
    # attempt_step calls prompt(), which reads AGENTS.md and the skill files.
    # They must be committed: a rejected attempt runs `git clean -qfd`, which
    # would delete untracked files.
    _write(e.work_root, "AGENTS.md", "# Contract\n")
    _write(e.work_root, "skills/standards/SKILL.md", "# Standards\n")
    _write(e.work_root, "skills/implement/SKILL.md", "# Implement\n")
    # The final attempt of a rejected implement step switches to the diagnose skill.
    _write(e.work_root, "skills/diagnose/SKILL.md", "# Diagnose\n")
    _git(e.work_root, "add", "-A")
    _git(e.work_root, "commit", "-qm", "add agent contract and skills")
    return e


# ---------- init and state ----------
def test_engine_init(eng):
    assert eng.project == eng.root
    assert eng.state["done"] == []
    assert eng.state["audits"] == 0


def test_engine_init_no_toml(project):
    with pytest.raises(FileNotFoundError):
        Engine(project)


def test_save_and_reload(eng):
    eng.state["done"].append("grill")
    eng.save()
    reloaded = Engine(eng.project)
    assert "grill" in reloaded.state["done"]


def test_work_root_default(eng):
    assert eng.work_root == eng.root
    assert eng.in_parallel is False


def test_set_get_current(eng):
    eng.set_current("T-001", "abc123")
    cur = eng.get_current()
    assert cur["id"] == "T-001"
    assert cur["start"] == "abc123"


def test_set_get_current_parallel(eng):
    eng._local.root = eng.project / "wt"
    eng.set_current("T-002", "def456")
    assert eng.in_parallel is True
    assert eng.get_current()["id"] == "T-002"
    # Main state is untouched in parallel mode.
    assert eng.state.get("current") is None


# ---------- bookkeeping ----------
def test_log_writes_file(eng):
    eng.log("hello world")
    log_text = (eng.home / "aak.log").read_text(encoding="utf-8")
    assert "hello world" in log_text


def test_event_and_read_events(eng):
    eng.event("test_event", foo="bar")
    events = eng.read_events()
    assert len(events) == 1
    assert events[0]["kind"] == "test_event"
    assert events[0]["foo"] == "bar"


def test_read_events_empty(eng):
    assert eng.read_events() == []


def test_read_events_skips_bad_lines(eng):
    (eng.home / "events.jsonl").write_text('{"kind": "a"}\nnot json\n', encoding="utf-8")
    events = eng.read_events()
    assert len(events) == 1


# ---------- triage queue ----------
def test_queue_triage(eng):
    eng.queue_triage("T-001", "it failed")
    queue = eng.get_triage_queue()
    assert len(queue) == 1
    assert queue[0]["ticket_id"] == "T-001"
    assert queue[0]["status"] == "pending"


def test_mark_triage_complete(eng):
    eng.queue_triage("T-001", "it failed")
    eng.mark_triage_complete("T-001", "fixed it")
    assert eng.get_triage_queue() == []
    # The completed item is still in state.
    assert eng.state["triage_queue"][0]["status"] == "complete"


def test_mark_triage_complete_unknown(eng):
    eng.queue_triage("T-001", "x")
    eng.mark_triage_complete("T-999", "nope")
    assert len(eng.get_triage_queue()) == 1


# ---------- lessons and patterns ----------
def test_lessons_empty(eng):
    assert eng.lessons() == []


def test_lessons_reads_jsonl(eng):
    (eng.home / "lessons.jsonl").write_text(
        json.dumps({"category": "scope", "instruction": "x"}) + "\n", encoding="utf-8"
    )
    lessons = eng.lessons()
    assert len(lessons) == 1
    assert lessons[0]["category"] == "scope"


def test_success_patterns_empty(eng):
    assert eng.success_patterns() == []


def test_success_patterns_reads_jsonl(eng):
    (eng.home / "patterns.jsonl").write_text(
        json.dumps({"ticket": "T-001", "steps": 3}) + "\n", encoding="utf-8"
    )
    patterns = eng.success_patterns()
    assert len(patterns) == 1


# ---------- git operations ----------
def test_head(eng):
    sha = eng.head()
    assert len(sha) == 40


def test_commit(eng):
    _write(eng.work_root, "new.txt", "content\n")
    eng.commit("test commit")
    assert "new.txt" in _git(eng.work_root, "show", "--name-only", "--format=").stdout


def test_changed(eng):
    base = eng.head()
    _write(eng.work_root, "changed.txt", "x\n")
    changed = eng.changed(base)
    assert "changed.txt" in changed


def test_reset(eng):
    base = eng.head()
    _write(eng.work_root, "temp.txt", "x\n")
    eng.commit("temp")
    eng.reset(base)
    assert not (eng.work_root / "temp.txt").exists()


def test_protected_snapshot(eng):
    _write(eng.work_root, "aak.toml", "[agent]\n")
    snap = eng.protected_snapshot()
    assert "aak.toml" in snap


# ---------- worktree ----------
def test_enter_worktree_disabled(eng):
    # worktree.enabled = false in the fixture config.
    eng.enter_worktree()
    assert eng.root == eng.project


def test_enter_worktree_enabled(engine_project):
    _write(
        engine_project,
        "aak.toml",
        (engine_project / "aak.toml").read_text(encoding="utf-8").replace(
            "enabled = false", "enabled = true"
        ),
    )
    eng = Engine(engine_project)
    eng.home.mkdir(parents=True, exist_ok=True)
    eng.enter_worktree()
    assert eng.root != eng.project
    assert (eng.root / ".git").exists()


# ---------- prompt ----------
def test_prompt_assembles_sections(eng):
    _write(eng.work_root, "AGENTS.md", "# Contract\n")
    _write(eng.work_root, "skills/standards/SKILL.md", "# Standards\n")
    _write(eng.work_root, "skills/implement/SKILL.md", "# Implement\n")
    prompt = eng.prompt("implement", "do the thing", "")
    assert "# Contract" in prompt
    assert "# Standards" in prompt
    assert "# Implement" in prompt
    assert "# YOUR STEP" in prompt
    assert "do the thing" in prompt


def test_prompt_includes_failure(eng):
    _write(eng.work_root, "AGENTS.md", "# Contract\n")
    _write(eng.work_root, "skills/standards/SKILL.md", "# Standards\n")
    _write(eng.work_root, "skills/implement/SKILL.md", "# Implement\n")
    prompt = eng.prompt("implement", "task", "it was rejected")
    assert "REJECTED" in prompt
    assert "it was rejected" in prompt


def test_prompt_includes_lessons(eng):
    _write(eng.work_root, "AGENTS.md", "# Contract\n")
    _write(eng.work_root, "skills/standards/SKILL.md", "# Standards\n")
    _write(eng.work_root, "skills/implement/SKILL.md", "# Implement\n")
    (eng.home / "lessons.jsonl").write_text(
        json.dumps({"category": "scope", "instruction": "stay in scope"}) + "\n",
        encoding="utf-8",
    )
    prompt = eng.prompt("implement", "task", "")
    assert "LESSONS FROM PAST RUNS" in prompt
    assert "stay in scope" in prompt


def test_prompt_persona_missing(eng):
    _write(eng.work_root, "AGENTS.md", "# Contract\n")
    _write(eng.work_root, "skills/standards/SKILL.md", "# Standards\n")
    _write(eng.work_root, "skills/implement/SKILL.md", "# Implement\n")
    eng.cfg["agent"]["persona"] = "nonexistent"
    with pytest.raises(SystemExit, match="persona"):
        eng.prompt("implement", "task", "")


# ---------- call_agent ----------
def test_call_agent_no_cmd(eng):
    eng.cfg["agent"]["cmd"] = []
    with pytest.raises(SystemExit, match="Set \\[agent\\] cmd"):
        eng.call_agent("hello")


def test_call_agent_runs_command(eng, monkeypatch):
    eng.cfg["agent"]["cmd"] = ["echo", "hi"]
    # call_agent writes a prompt file and runs the command; echo succeeds.
    eng.call_agent("hello")
    # The prompt file is cleaned up after the call.
    assert list(eng.home.glob("prompt-*.md")) == []


def test_call_agent_timeout(eng, monkeypatch):
    eng.cfg["agent"]["cmd"] = ["sleep", "10"]

    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="sleep", timeout=1)

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(Reject, match="ran out of time"):
        eng.call_agent("hello", timeout=1)


def test_call_agent_not_found(eng, monkeypatch):
    eng.cfg["agent"]["cmd"] = ["definitely-not-a-real-command-xyz"]

    def fake_run(*args, **kwargs):
        raise FileNotFoundError()

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(SystemExit, match="not found"):
        eng.call_agent("hello")


# ---------- attempt_step ----------
def test_attempt_step_passes(eng, monkeypatch):
    # The agent makes no changes; the check passes trivially.
    monkeypatch.setattr(eng, "call_agent", lambda *a, **k: None)
    ok = eng.attempt_step("test", "implement", "task", lambda base, changed: None, tries=1)
    assert ok is True


def test_attempt_step_rejects_then_passes(eng, monkeypatch):
    calls = {"n": 0}

    def fake_agent(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise Reject("first attempt fails")

    monkeypatch.setattr(eng, "call_agent", fake_agent)
    ok = eng.attempt_step("test", "implement", "task", lambda base, changed: None, tries=2)
    assert ok is True
    assert calls["n"] == 2


def test_attempt_step_all_rejected(eng, monkeypatch):
    monkeypatch.setattr(
        eng, "call_agent", lambda *a, **k: (_ for _ in ()).throw(Reject("always fails"))
    )
    ok = eng.attempt_step("test", "implement", "task", lambda base, changed: None, tries=2)
    assert ok is False


def test_attempt_step_protected_change(eng, monkeypatch):
    # The agent modifies a protected file; the step must reject.
    def fake_agent(*a, **k):
        _write(eng.work_root, "aak.toml", "[agent]\ncmd = ['hacked']\n")

    monkeypatch.setattr(eng, "call_agent", fake_agent)
    ok = eng.attempt_step("test", "implement", "task", lambda base, changed: None, tries=1)
    assert ok is False


def test_save_partial_copies_changed_files(eng, monkeypatch):
    # The agent writes a file; _save_partial should copy it to the state dir.
    def fake_agent(*a, **k):
        _write(eng.work_root, "docs/notes.md", "# Notes\n- item\n")
        raise Reject("gate failed")

    monkeypatch.setattr(eng, "call_agent", fake_agent)
    ok = eng.attempt_step("test", "implement", "task", lambda base, changed: None, tries=1)
    assert ok is False
    # The partial progress should be saved.
    partial_dir = eng.home / "partial" / "test" / "attempt-1"
    assert partial_dir.exists()
    assert (partial_dir / "docs" / "notes.md").exists()
    content = (partial_dir / "docs" / "notes.md").read_text(encoding="utf-8")
    assert "item" in content


def test_save_partial_skips_protected_files(eng, monkeypatch):
    # The agent writes a protected file; _save_partial should skip it.
    def fake_agent(*a, **k):
        _write(eng.work_root, "aak.toml", "[agent]\ncmd = ['hacked']\n")
        raise Reject("protected file changed")

    monkeypatch.setattr(eng, "call_agent", fake_agent)
    ok = eng.attempt_step("test", "implement", "task", lambda base, changed: None, tries=1)
    assert ok is False
    # The partial dir should not exist because only protected files were changed.
    partial_dir = eng.home / "partial" / "test" / "attempt-1"
    assert not partial_dir.exists()


def test_write_stage_failure_creates_report(eng, monkeypatch):
    # When a stage exhausts attempts, _write_stage_failure should create a report.
    def fake_agent(*a, **k):
        raise Reject("always fails")

    monkeypatch.setattr(eng, "call_agent", fake_agent)
    ok = eng.attempt_step("test", "implement", "task", lambda base, changed: None, tries=2)
    assert ok is False
    eng._write_stage_failure("test")
    report = eng.home / "test-FAILED.md"
    assert report.exists()
    content = report.read_text(encoding="utf-8")
    assert "Planning stage 'test' failed" in content
    assert "Rejections: 2" in content
    assert "attempt 1" in content
    assert "attempt 2" in content


def test_write_stage_failure_includes_partial_progress(eng, monkeypatch):
    # When partial progress exists, the failure report should mention it.
    def fake_agent(*a, **k):
        _write(eng.work_root, "docs/notes.md", "# Notes\n- item\n")
        raise Reject("gate failed")

    monkeypatch.setattr(eng, "call_agent", fake_agent)
    ok = eng.attempt_step("test", "implement", "task", lambda base, changed: None, tries=1)
    assert ok is False
    eng._write_stage_failure("test")
    report = eng.home / "test-FAILED.md"
    assert report.exists()
    content = report.read_text(encoding="utf-8")
    assert "Partial progress" in content
    assert "saved under" in content


# ---------- locked_ok / escalated ----------
def test_locked_ok_clean(eng):
    eng.locked_ok()  # no raise


def test_locked_ok_detects_change(eng):
    _write(eng.work_root, "locked_test.py", "x = 1\n")
    eng.commit("add locked test")
    from aak.core import digest

    eng.state["locked"]["locked_test.py"] = digest(eng.work_root / "locked_test.py")
    _write(eng.work_root, "locked_test.py", "x = 2\n")
    with pytest.raises(Reject, match="Locked tests changed"):
        eng.locked_ok()


def test_escalated_none(eng):
    assert eng.escalated("T-001") is None


def test_escalated_found(eng):
    _write(
        eng.work_root,
        "docs/escalations.json",
        json.dumps([{"id": "T-001", "mode": "leap", "target": "10x"}]),
    )
    esc = eng.escalated("T-001")
    assert esc is not None
    assert esc["mode"] == "leap"


# ---------- postmortem ----------
def test_postmortem_no_events(eng):
    assert eng.postmortem() is None


def test_postmortem_writes_lessons(eng):
    eng.event("step_rejected", step="T-001-impl", category="scope")
    eng.event("step_rejected", step="T-001-impl", category="scope")
    analysis = eng.postmortem()
    assert analysis is not None
    assert analysis["top_category"] == "scope"
    assert (eng.home / "lessons.jsonl").exists()


# ---------- reflect ----------
def test_reflect_no_events(eng):
    eng.reflect()  # no raise, logs "No events found"


def test_reflect_writes_reflections(eng):
    eng.event("step_rejected", step="T-001-impl", category="scope")
    eng.reflect()
    assert (eng.project / "docs" / "reflections.jsonl").exists()


# ---------- process_feedback ----------
def test_process_feedback_no_file(eng):
    eng.process_feedback()  # no raise


def test_process_feedback_empty(eng):
    _write(eng.root, "docs/feedback.jsonl", "")
    eng.process_feedback()  # no raise


def test_process_feedback_items(eng):
    _write(
        eng.root,
        "docs/feedback.jsonl",
        json.dumps({"category": "bug", "description": "x"}) + "\n",
    )
    eng.process_feedback()  # no raise


# ---------- report ----------
def test_report_writes_file(eng, monkeypatch):
    # Minimal setup: tickets and gates so report can run.
    _write(
        eng.root,
        "docs/spec.md",
        "- R-001: req\n  Accept: ok\n",
    )
    _write(
        eng.root,
        "docs/tickets.json",
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "do it",
                    "goal": "implement",
                    "requirements": ["R-001"],
                    "files": ["src/a.py"],
                    "tests": ["tests/test_a.py"],
                    "test_cmd": "pytest",
                    "depends": [],
                }
            ]
        ),
    )
    _write(eng.root, "aak.gates.toml", "")
    _git(eng.root, "add", "-A")
    _git(eng.root, "commit", "-qm", "setup")
    # Mock gates to avoid needing a real gate config.
    monkeypatch.setattr(engine.gates, "load_gates", lambda root: {"gate": []})
    monkeypatch.setattr(engine.gates, "run_gates", lambda root, config: None)
    monkeypatch.setattr(engine.gates, "canaries", lambda root, config: None)
    monkeypatch.setattr(engine.gates, "amortyx_audit_summary", lambda root, window="7d": None)
    result = eng.report()
    assert (eng.root / "REPORT.md").exists()
    assert isinstance(result, bool)
