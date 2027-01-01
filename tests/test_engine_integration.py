"""Integration tests for aak.engine.Engine orchestration.

These tests drive the engine end-to-end with a scripted fake agent (reusing the
selftest FAKE pattern) to cover the orchestration paths that unit tests with
mocked agents cannot reach: build_ticket, plan, build, verify_ticket_done,
review, split, audit, postmortem, and report.

The fake agent runs as a subprocess (so it's a real agent call), but the engine
runs in-process (so coverage.py measures the orchestration logic).
"""

import json
import os
import subprocess
import sys

import pytest

from aak.engine import Engine

# ---------- fake agent script ----------
# Dispatches on the "# YOUR STEP" text in the prompt. Writes files that pass
# all gates for the happy path. Supports modes for targeted branch coverage.
FAKE_AGENT = r"""
import json, pathlib, sys
text = sys.stdin.read()
step = text.split("# YOUR STEP\n")[1]
rejected = "PREVIOUS ATTEMPT WAS REJECTED" in text
P = pathlib.Path
def w(path, body):
    P(path).parent.mkdir(parents=True, exist_ok=True)
    P(path).write_text(body)
mode = sys.argv[1] if len(sys.argv) > 1 else "happy"

if step.startswith("Read docs/idea.md and write docs/intake.md autonomously"):
    names = ["Goal","Users","Must have","Out of scope","Stack and platforms","Constraints",
             "Definition of done","References and permissions","Decisions","Assumptions"]
    w("docs/intake.md", "".join(f"## {n}\nnone\n" for n in names))
elif step.startswith("Read docs/intake.md. Write"):
    w("docs/research.md", "## Questions\nq\n## Findings\n- ok `python -V`\n")
elif step.startswith("Write docs/spec.md"):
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
    w("docs/tickets.json", json.dumps([{"id":"T-001","title":"add","goal":"add two numbers","requirements":["R-001"],
        "files":["src/calc.py"],"tests":["tests/test_calc.py"],
        "test_cmd":f'{sys.executable} -B -m unittest -q tests.test_calc',"depends":[]}]))
elif step.startswith("Read docs/tickets.json"):
    w("docs/escalations.json", json.dumps([{"id":"T-001","mode":"leap","target":"make it 100x faster",
        "invariant":"every locked test and gate still passes",
        "proof":"the benchmark command reports 10x the baseline"}]))
elif step.startswith("Read the ticket brief below"):
    w("docs/think/T-001.md",
      "## Understanding\nThis ticket asks me to implement an add function that returns the sum of two numbers.\n"
      "## Approach\nI will write a simple function that adds a and b and returns the result.\n"
      "## Risks\nThe main risk is integer overflow for very large numbers, but the tests do not cover that.\n"
      "## Test strategy\nI will test add(2,3) equals 5 and add(0,0) equals 0 to cover boundary cases.\n"
      "## Done when\nThe test command passes and add(2,3) returns 5.\n")
elif step.startswith("Write ONLY"):
    w("tests/test_calc.py", "import unittest\nfrom src.calc import add\nclass T(unittest.TestCase):\n    def test_add(self): self.assertEqual(add(2,3),5)\n")
elif step.startswith("Make the locked"):
    w("src/calc.py", "def add(a, b):\n    return a + b\n")
elif step.startswith("Review"):
    w("docs/reviews/T-001.md", "ok\nVERDICT: PASS\n")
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

    (project / "AGENTS.md").write_text("# Contract\nDo one step.\n")
    for skill in skills:
        (project / "skills" / skill / "SKILL.md").write_text(f"# {skill}\n")

    # Write the fake agent script
    fake_path = tmp_path / "fake_agent.py"
    fake_path.write_text(FAKE_AGENT)

    # Write aak.toml pointing at the fake agent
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

    # Initialize as git repo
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


# ---------- happy path integration ----------
def test_engine_full_happy_path(integration_project):
    """Drive the engine through the full happy path: grill → plan → build → report."""
    engine = Engine(integration_project)
    engine.init_repo()
    engine.grill()
    engine.plan()
    engine.build()
    engine.audit()
    engine.reflect()
    engine.postmortem()
    engine.report()

    # The ticket should be done
    assert engine.state["tickets"]["T-001"]["status"] == "done"
    # The report should be written
    assert (integration_project / "REPORT.md").exists()
    # The implementation should exist
    assert (integration_project / "src" / "calc.py").exists()
    assert "def add" in (integration_project / "src" / "calc.py").read_text()


def test_engine_postmortem_and_report(integration_project):
    """Test postmortem and report generation after a full build."""
    engine = Engine(integration_project)
    engine.init_repo()
    engine.grill()
    engine.plan()
    engine.build()
    engine.audit()
    engine.reflect()
    engine.postmortem()

    # Report should be generated
    result = engine.report()
    assert (integration_project / "REPORT.md").exists()
    assert result is True  # happy path should pass


def test_engine_state_persistence(integration_project):
    """Test that engine state persists across instances."""
    engine1 = Engine(integration_project)
    engine1.init_repo()
    engine1.grill()
    engine1.plan()

    # State should have planning stages done
    assert "grill" in engine1.state["done"]
    assert "research" in engine1.state["done"]
    assert "spec" in engine1.state["done"]

    # Create a new engine instance - it should load the persisted state
    engine2 = Engine(integration_project)
    assert engine2.state["done"] == engine1.state["done"]
