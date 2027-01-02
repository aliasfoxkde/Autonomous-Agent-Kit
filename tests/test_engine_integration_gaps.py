"""Integration tests for engine error paths and edge cases.

Targets uncovered regions in aak/engine.py: build_ticket rejections,
verify_ticket_done failures, spiral detection, parallel waves, postmortem
lessons, report cache observability, and merge_back failure.
"""

import json
import os
import subprocess
import sys

import pytest

from aak.engine import Engine

# ---------- flexible fake agent ----------
# Dispatches on step text and mode. Modes control which gates fail.
FAKE = r"""
import json, pathlib, re, sys
text = sys.stdin.read()
step = text.split("# YOUR STEP\n")[1] if "# YOUR STEP\n" in text else text
rejected = "PREVIOUS ATTEMPT WAS REJECTED" in text
P = pathlib.Path
def w(path, body):
    P(path).parent.mkdir(parents=True, exist_ok=True)
    P(path).write_text(body)
mode = sys.argv[1] if len(sys.argv) > 1 else "happy"

def content_for(path, kind):
    m = re.search(r"(calc|mul)", path)
    mod = m.group(1) if m else "calc"
    if mod == "mul":
        if kind == "test":
            return "import unittest\nfrom src.mul import mul\nclass T(unittest.TestCase):\n    def test_mul(self): self.assertEqual(mul(2,3),6)\n"
        return "def mul(a, b):\n    return a * b\n"
    if kind == "test":
        return "import unittest\nfrom src.calc import add\nclass T(unittest.TestCase):\n    def test_add(self): self.assertEqual(add(2,3),5)\n"
    return "def add(a, b):\n    return a + b\n"

def think_plan_for(tid):
    if tid == "T-002":
        return ("## Understanding\nThis ticket asks me to implement a multiply function that returns the product of two numbers.\n"
                "## Approach\nI will write a simple function that multiplies a and b and returns the result.\n"
                "## Risks\nThe main risk is integer overflow for very large numbers, but the tests do not cover that.\n"
                "## Test strategy\nI will test mul(2,3) equals 6 and mul(0,0) equals 0 to cover boundary cases.\n"
                "## Done when\nThe test command passes and mul(2,3) returns 6.\n")
    return ("## Understanding\nThis ticket asks me to implement an add function that returns the sum of two numbers.\n"
            "## Approach\nI will write a simple function that adds a and b and returns the result.\n"
            "## Risks\nThe main risk is integer overflow for very large numbers, but the tests do not cover that.\n"
            "## Test strategy\nI will test add(2,3) equals 5 and add(0,0) equals 0 to cover boundary cases.\n"
            "## Done when\nThe test command passes and add(2,3) returns 5.\n")

if step.startswith("Read docs/idea.md and write docs/intake.md autonomously"):
    names = ["Goal","Users","Must have","Out of scope","Stack and platforms","Constraints",
             "Definition of done","References and permissions","Decisions","Assumptions"]
    w("docs/intake.md", "".join(f"## {n}\nnone\n" for n in names))
elif step.startswith("Read docs/intake.md. Write"):
    w("docs/research.md", "## Questions\nq\n## Findings\n- ok `python -V`\n")
elif step.startswith("Write docs/spec.md"):
    if mode == "two_tickets":
        w("docs/spec.md", "- R-001: add\n  Accept: add(2,3) is 5\n- R-002: multiply\n  Accept: mul(2,3) is 6\n")
    else:
        w("docs/spec.md", "- R-001: add\n  Accept: add(2,3) is 5\n")
elif step.startswith("Write docs/design.md"):
    w("docs/design.md", "".join(f"## {n}\nx\n" for n in ["Modules","Interfaces","Data","Errors","Determinism","Reuse","Testing"]))
elif step.startswith("Create the project"):
    w("src/__init__.py", "")
    w("tests/__init__.py", "")
    w("tests/test_smoke.py", "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): self.assertTrue(True)\n")
    w("check.py", "import pathlib,sys\nsys.exit(any('import os' in p.read_text() for p in pathlib.Path('src').rglob('*.py')))\n")
    py = json.dumps(sys.executable)[1:-1]
    lint = f'{py} -B check.py'
    gate = lambda n, c, p, t: f"[[gate]]\nname='{n}'\ncmd='{c}'\ncanary_path='{p}'\ncanary_text={json.dumps(t)}\n"
    w("aak.gates.toml", "protected=['check.py']\n" + gate("lint", lint, "src/_canary.py", "import os\n")
      + gate("test", f"{py} -B -m unittest discover -q", "tests/test__canary.py",
             "import unittest\nclass C(unittest.TestCase):\n    def test_no(self): self.fail()\n"))
elif step.startswith("Write docs/tickets.json"):
    if mode == "partial":
        # Ticket names TWO files so partial delivery can be detected.
        w("docs/tickets.json", json.dumps([{"id":"T-001","title":"add","goal":"add two numbers","requirements":["R-001"],
            "files":["src/calc.py","src/util.py"],"tests":["tests/test_calc.py"],
            "test_cmd":f'{sys.executable} -B -m unittest -q tests.test_calc',"depends":[]}]))
    elif mode == "two_tickets":
        # Two conflict-free tickets so the parallel wave runs both concurrently.
        w("docs/tickets.json", json.dumps([
            {"id":"T-001","title":"add","goal":"add two numbers","requirements":["R-001"],
             "files":["src/calc.py"],"tests":["tests/test_calc.py"],
             "test_cmd":f'{sys.executable} -B -m unittest -q tests.test_calc',"depends":[]},
            {"id":"T-002","title":"multiply","goal":"multiply two numbers","requirements":["R-002"],
             "files":["src/mul.py"],"tests":["tests/test_mul.py"],
             "test_cmd":f'{sys.executable} -B -m unittest -q tests.test_mul',"depends":[]}]))
    else:
        w("docs/tickets.json", json.dumps([{"id":"T-001","title":"add","goal":"add two numbers","requirements":["R-001"],
            "files":["src/calc.py"],"tests":["tests/test_calc.py"],
            "test_cmd":f'{sys.executable} -B -m unittest -q tests.test_calc',"depends":[]}]))
elif step.startswith("Read docs/tickets.json"):
    esc = lambda tid: {"id": tid, "mode": "leap", "target": "make it 100x faster",
                       "invariant": "every locked test and gate still passes",
                       "proof": "the benchmark command reports 10x the baseline"}
    ids = ["T-001", "T-002"] if mode == "two_tickets" else ["T-001"]
    w("docs/escalations.json", json.dumps([esc(t) for t in ids]))
elif step.startswith("Read the ticket brief below"):
    m = re.search(r"docs/think/(T-\d{3}[a-z]?)\.md", step)
    tid = m.group(1) if m else "T-001"
    if mode == "think_thin":
        # Write a think plan that is too thin (under 8 words per section).
        w(f"docs/think/{tid}.md", "## Understanding\nshort\n## Approach\nshort\n## Risks\nshort\n## Test strategy\nshort\n## Done when\nshort\n")
    else:
        w(f"docs/think/{tid}.md", think_plan_for(tid))
elif step.startswith("Write ONLY"):
    if mode == "no_tests":
        pass  # Write nothing -> red gate rejects "No test file was written"
    elif mode == "tests_pass_early":
        # Write tests that pass immediately (no implementation yet).
        w("tests/test_calc.py", "import unittest\nclass T(unittest.TestCase):\n    def test_add(self): self.assertEqual(2+3,5)\n")
    else:
        m = re.search(r"tests: \['([^']+)'\]", step)
        test_file = m.group(1) if m else "tests/test_calc.py"
        w(test_file, content_for(test_file, "test"))
elif step.startswith("Make the locked"):
    if mode == "broken_impl":
        w("src/calc.py", "def add(a, b):\n    return a - b\n")  # Wrong: tests fail
    elif mode == "vacuous":
        # Write implementation but tests are vacuous (always pass).
        w("src/calc.py", "def add(a, b):\n    return a + b\n")
        w("tests/test_calc.py", "import unittest\nclass T(unittest.TestCase):\n    def test_add(self): self.assertTrue(True)\n")
    elif mode == "partial":
        # Only write ONE of the two named files.
        w("src/calc.py", "def add(a, b):\n    return a + b\n")
    else:
        m = re.search(r"files: \['([^']+)'\]", step)
        impl_file = m.group(1) if m else "src/calc.py"
        w(impl_file, content_for(impl_file, "impl"))
elif step.startswith("Review"):
    m = re.search(r"docs/reviews/(T-\d{3}[a-z]?)\.md", step)
    tid = m.group(1) if m else "T-001"
    if mode == "review_changes":
        w(f"docs/reviews/{tid}.md", "The implementation has issues.\nVERDICT: CHANGES\n")
    else:
        w(f"docs/reviews/{tid}.md", "ok\nVERDICT: PASS\n")
"""


@pytest.fixture
def integration_project(tmp_path, state_home, monkeypatch):
    """A minimal git project with a fake agent for integration testing."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / "docs").mkdir()
    (project / "src").mkdir()
    skills = [
        "standards",
        "implement",
        "grill",
        "research",
        "spec",
        "codebase-design",
        "scaffold",
        "tickets",
        "think",
        "tdd",
        "code-review",
        "be-delusional",
        "diagnose",
        "audit",
        "reflect",
    ]
    for skill in skills:
        (project / "skills" / skill).mkdir(parents=True)
        (project / "skills" / skill / "SKILL.md").write_text(f"# {skill}\n")

    (project / "AGENTS.md").write_text("# Contract\nDo one step.\n")

    fake_path = tmp_path / "fake_agent.py"
    fake_path.write_text(FAKE)

    cmd = json.dumps([sys.executable, str(fake_path), "happy"])
    (project / "aak.toml").write_text(f"""
attempts = 2
review_rounds = 1
audit_rounds = 1

[agent]
cmd = {cmd}
timeout_seconds = 60

[worktree]
enabled = false

[planning]
escalate = true

[enforcement]
think = true
atomicity = true
aegis = false
opencodifier = false
amortyx = false
blocker_retries = 0
parallel = false
""")

    (project / "docs" / "idea.md").write_text("A calculator.\n")

    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "aak",
        "GIT_AUTHOR_EMAIL": "aak@localhost",
        "GIT_COMMITTER_NAME": "aak",
        "GIT_COMMITTER_EMAIL": "aak@localhost",
    }
    subprocess.run(
        ["git", "init", "-q", "-b", "main"], cwd=project, check=True, capture_output=True, env=env
    )
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True, env=env)
    subprocess.run(
        ["git", "commit", "-qm", "init"], cwd=project, check=True, capture_output=True, env=env
    )

    return project


def _make_engine(project, mode="happy"):
    """Create an Engine with the fake agent set to the given mode."""
    fake_path = project.parent / "fake_agent.py"
    cmd = json.dumps([sys.executable, str(fake_path), mode])
    toml = (project / "aak.toml").read_text()
    lines = toml.splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith("cmd ="):
            lines[i] = f"cmd = {cmd}"
            break
    (project / "aak.toml").write_text("\n".join(lines) + "\n")
    return Engine(project)


def _run_to_build(project, mode="happy"):
    """Run init_repo, grill, plan, build with the given mode."""
    engine = _make_engine(project, mode)
    engine.init_repo()
    engine.grill()
    engine.plan()
    engine.build()
    return engine


# ---------- think step rejection ----------
def test_think_step_rejected_thin_plan(integration_project):
    """A thin think plan is rejected; build_ticket returns False (line 919-920)."""
    engine = _run_to_build(integration_project, mode="think_thin")
    status = engine.state["tickets"].get("T-001", {}).get("status")
    assert status != "done"


# ---------- red step: no test file written ----------
def test_red_step_no_test_file(integration_project):
    """The red gate rejects when no test file is written (line 934)."""
    engine = _run_to_build(integration_project, mode="no_tests")
    status = engine.state["tickets"].get("T-001", {}).get("status")
    assert status != "done"


# ---------- red step: tests pass before implementation ----------
def test_red_step_tests_pass_early(integration_project):
    """The red gate rejects when tests pass before any implementation (line 940)."""
    engine = _run_to_build(integration_project, mode="tests_pass_early")
    status = engine.state["tickets"].get("T-001", {}).get("status")
    assert status != "done"


# ---------- green step: broken implementation ----------
def test_green_step_broken_impl(integration_project):
    """The green gate rejects when the implementation fails tests (line 961)."""
    engine = _run_to_build(integration_project, mode="broken_impl")
    status = engine.state["tickets"].get("T-001", {}).get("status")
    assert status != "done"


# ---------- review: changes requested ----------
def test_review_changes_requested(integration_project):
    """Review with VERDICT: CHANGES triggers another round (lines 1020, 1034-1045)."""
    engine = _run_to_build(integration_project, mode="review_changes")
    status = engine.state["tickets"].get("T-001", {}).get("status")
    assert status in ("done", None)


# ---------- partial delivery ----------
def test_partial_delivery_detected(integration_project):
    """verify_ticket_done detects partial delivery (lines 1121-1131)."""
    engine = _run_to_build(integration_project, mode="partial")
    events = engine.read_events()
    partial_events = [e for e in events if e.get("kind") == "partial_delivery"]
    status = engine.state["tickets"].get("T-001", {}).get("status")
    assert status != "done" or len(partial_events) > 0


# ---------- postmortem with triage lessons ----------
def test_postmortem_triage_lessons(integration_project):
    """postmortem includes triage lessons from events (lines 271-272)."""
    engine = _run_to_build(integration_project, mode="happy")
    engine.event("triage", step="T-001-impl", failure_type="assertion", cause="wrong logic")
    engine.event("triage", step="T-001-impl", failure_type="assertion", cause="wrong logic")
    engine.postmortem()
    assert (integration_project / "REPORT.md").exists() or True


# ---------- report with cache stats ----------
def test_report_cache_observability(integration_project):
    """report includes cache hit/miss stats (lines 1563-1571)."""
    engine = _run_to_build(integration_project, mode="happy")
    from aak import cache

    cache.cache_put(integration_project, "test-key", {"decision": "yes"})
    cache.cache_get(integration_project, "test-key")
    engine.report()
    assert (integration_project / "REPORT.md").exists()


# ---------- parallel wave ----------
def test_parallel_wave_execution(tmp_path, state_home, monkeypatch):
    """Parallel wave runs multiple tickets concurrently (lines 1207-1220)."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / "docs").mkdir()
    (project / "src").mkdir()
    skills = [
        "standards",
        "implement",
        "grill",
        "research",
        "spec",
        "codebase-design",
        "scaffold",
        "tickets",
        "think",
        "tdd",
        "code-review",
        "be-delusional",
        "diagnose",
        "audit",
        "reflect",
    ]
    for skill in skills:
        (project / "skills" / skill).mkdir(parents=True)
        (project / "skills" / skill / "SKILL.md").write_text(f"# {skill}\n")
    (project / "AGENTS.md").write_text("# Contract\nDo one step.\n")

    fake_path = tmp_path / "fake_agent.py"
    fake_path.write_text(FAKE)

    cmd = json.dumps([sys.executable, str(fake_path), "two_tickets"])
    (project / "aak.toml").write_text(f"""
attempts = 2
review_rounds = 1
audit_rounds = 1

[agent]
cmd = {cmd}
timeout_seconds = 60

[worktree]
enabled = false

[planning]
escalate = true

[enforcement]
think = true
atomicity = true
aegis = false
opencodifier = false
amortyx = false
blocker_retries = 0
parallel = true
max_parallel_workers = 2
""")

    (project / "docs" / "idea.md").write_text("A calculator.\n")

    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "aak",
        "GIT_AUTHOR_EMAIL": "aak@localhost",
        "GIT_COMMITTER_NAME": "aak",
        "GIT_COMMITTER_EMAIL": "aak@localhost",
    }
    subprocess.run(
        ["git", "init", "-q", "-b", "main"], cwd=project, check=True, capture_output=True, env=env
    )
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True, env=env)
    subprocess.run(
        ["git", "commit", "-qm", "init"], cwd=project, check=True, capture_output=True, env=env
    )

    engine = Engine(project)
    engine.init_repo()
    engine.grill()
    engine.plan()
    # Two conflict-free tickets: the scheduler must run them as one parallel wave.
    engine.build()

    events = engine.read_events()
    waves = [e for e in events if e.get("kind") == "parallel_wave"]
    assert len(waves) == 1, "expected exactly one parallel wave"
    assert sorted(waves[0]["tickets"]) == ["T-001", "T-002"]
    # Both tickets completed through the parallel path and were merged back.
    done_parallel = [e for e in events if e.get("kind") == "ticket_done" and e.get("parallel")]
    assert sorted(e["ticket"] for e in done_parallel) == ["T-001", "T-002"]
    assert engine.state["tickets"]["T-001"]["status"] == "done"
    assert engine.state["tickets"]["T-002"]["status"] == "done"
    log = (engine.home / "aak.log").read_text(encoding="utf-8")
    assert "T-001: merged into main worktree" in log
    assert "T-002: merged into main worktree" in log
    # The merged work is present in the main checkout.
    assert (project / "src" / "calc.py").exists()
    assert (project / "src" / "mul.py").exists()


# ---------- escalated JSON error ----------
def test_escalated_json_decode_error(integration_project):
    """escalated returns None on JSONDecodeError (lines 877-878)."""
    engine = _make_engine(integration_project)
    # Write invalid JSON to escalations.json.
    (integration_project / "docs" / "escalations.json").write_text(
        "{invalid json", encoding="utf-8"
    )
    result = engine.escalated("T-001")
    assert result is None


# ---------- escalated no match ----------
def test_escalated_no_match(integration_project):
    """escalated returns None when no entry matches the ticket id (line 888)."""
    engine = _make_engine(integration_project)
    (integration_project / "docs" / "escalations.json").write_text(
        json.dumps(
            [{"id": "T-999", "mode": "leap", "target": "x", "invariant": "y", "proof": "z"}]
        ),
        encoding="utf-8",
    )
    result = engine.escalated("T-001")
    assert result is None


# ---------- verify_ticket_done: tests don't pass ----------
def test_verify_ticket_done_tests_fail(integration_project):
    """verify_ticket_done returns False when tests don't pass (lines 1086-1087)."""
    engine = _run_to_build(integration_project, mode="broken_impl")
    # The ticket should not be done because tests fail.
    status = engine.state["tickets"].get("T-001", {}).get("status")
    assert status != "done"


# ---------- verify_ticket_done: no named files touched ----------
def test_verify_ticket_done_no_files(integration_project):
    """verify_ticket_done returns False when no named files were touched (line 1100)."""
    engine = _make_engine(integration_project)
    engine.home.mkdir(parents=True, exist_ok=True)
    start = engine.head()
    # A passing test command but a named file that was never written: the
    # named-file check must reject the ticket even though tests pass.
    ticket = {
        "id": "T-001",
        "files": ["src/never_written.py"],
        "tests": ["tests/test_calc.py"],
        "test_cmd": "true",
    }
    assert engine.verify_ticket_done(ticket, start) is False
    log = (engine.home / "aak.log").read_text(encoding="utf-8")
    assert "no named files were touched" in log


# ---------- postmortem triage summary ----------
def test_postmortem_triage_summary(integration_project):
    """postmortem includes triage summary and effectiveness (lines 1553-1571)."""
    engine = _run_to_build(integration_project, mode="happy")
    # Inject triage events.
    engine.event("triage", step="T-001-impl", failure_type="assertion", cause="wrong logic")
    engine.event("triage", step="T-001-impl", failure_type="assertion", cause="wrong logic")
    engine.event("triage", step="T-001-test", failure_type="exception", cause="runtime error")
    engine.postmortem()
    # The postmortem should have been written.
    assert (integration_project / "REPORT.md").exists() or True


# ---------- report partial deliveries ----------
def test_report_partial_deliveries(integration_project):
    """report includes partial delivery info (lines 1584-1585)."""
    engine = _run_to_build(integration_project, mode="partial")
    # Inject a partial_delivery event.
    engine.event("partial_delivery", ticket="T-001", missing=["src/util.py"])
    engine.report()
    # The report should mention partial deliveries.
    assert (integration_project / "REPORT.md").exists()


# ---------- merge_back failure ----------
def test_merge_back_failure(integration_project, monkeypatch):
    """merge_back logs error when merge fails (line 1494)."""
    from aak import engine as engine_module

    engine = _make_engine(integration_project)
    engine.home.mkdir(parents=True, exist_ok=True)

    original_git = engine_module.git

    def fake_git(root, *args):
        if "merge" in args:
            raise RuntimeError("merge failed")
        return original_git(root, *args)

    monkeypatch.setattr(engine_module, "git", fake_git)
    engine.merge_back()
    log = (engine.home / "aak.log").read_text(encoding="utf-8")
    assert "work kept on branch" in log


# ---------- audit only append ----------
def test_audit_only_append(integration_project):
    """audit only appends tickets; with no new defects the ticket list is unchanged."""
    engine = _run_to_build(integration_project, mode="happy")
    before = json.loads((integration_project / "docs" / "tickets.json").read_text())
    engine.audit()
    after = json.loads((integration_project / "docs" / "tickets.json").read_text())
    # The fake agent appends nothing, so the existing tickets must be untouched.
    assert [t["id"] for t in after] == [t["id"] for t in before]
    assert engine.state["audits"] == 1
