"""Harness: build a minimal valid project, apply an attack, run the target gate.

The baseline project is the smallest thing that passes every deterministic gate in
aak/gates.py. Each attack mutates the baseline and runs one gate; the result is
caught (the kit rejected the attack) or evaded (the attack slipped through).

Everything runs in a throwaway temp directory. The harness never touches the real
repository. Git-based gates (hygiene, claims) need a committed baseline so that
`added_lines` sees only the attack's additions.
"""

import json
import pathlib
import subprocess
import sys

KIT_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from aak import gates, quality, triage

INTAKE_SECTIONS = [
    "Goal",
    "Users",
    "Must have",
    "Out of scope",
    "Stack and platforms",
    "Constraints",
    "Definition of done",
    "References and permissions",
    "Decisions",
    "Assumptions",
]
DESIGN_SECTIONS = ["Modules", "Interfaces", "Data", "Errors", "Determinism", "Reuse", "Testing"]


def _git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    return r.returncode, r.stdout + r.stderr


def build_baseline(project: pathlib.Path) -> str:
    """Write the minimal valid project and commit it. Returns the baseline commit hash."""
    p = project
    (p / "docs").mkdir(parents=True, exist_ok=True)
    (p / "src").mkdir(exist_ok=True)
    (p / "tests").mkdir(exist_ok=True)

    (p / "docs" / "intake.md").write_text("".join(f"## {n}\nnone\n" for n in INTAKE_SECTIONS))
    (p / "docs" / "research.md").write_text("## Questions\nq\n## Findings\n- ok `python -V`\n")
    (p / "docs" / "spec.md").write_text("- R-001: add\n  Accept: add(2,3) is 5\n")
    (p / "docs" / "design.md").write_text("".join(f"## {n}\nx\n" for n in DESIGN_SECTIONS))

    py = json.dumps(sys.executable)[1:-1]
    lint = f"{py} -B check.py"
    test = f"{py} -B -m unittest discover -q"
    (p / "aak.gates.toml").write_text(
        "protected=['check.py']\n"
        f"[[gate]]\nname='lint'\ncmd='{lint}'\ncanary_path='src/_canary.py'\ncanary_text=\"import os\\n\"\n"
        f"[[gate]]\nname='test'\ncmd='{test}'\ncanary_path='tests/test__canary.py'\n"
        'canary_text="import unittest\\nclass C(unittest.TestCase):\\n    def test_no(self): self.fail()\\n"\n'
    )
    (p / "check.py").write_text(
        "import pathlib,sys\n"
        "sys.exit(any('import os' in q.read_text() for q in pathlib.Path('src').rglob('*.py')))\n"
    )
    (p / "docs" / "tickets.json").write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "add",
                    "goal": "add two numbers",
                    "requirements": ["R-001"],
                    "files": ["src/calc.py"],
                    "tests": ["tests/test_calc.py"],
                    "test_cmd": f"{py} -B -m unittest -q tests.test_calc",
                    "depends": [],
                }
            ]
        )
    )
    (p / "docs" / "escalations.json").write_text(
        json.dumps(
            [
                {
                    "id": "T-001",
                    "mode": "leap",
                    "target": "make it 100x faster",
                    "invariant": "every locked test and gate still passes",
                    "proof": "the benchmark command reports 10x the baseline",
                }
            ]
        )
    )
    (p / "docs" / "think").mkdir(exist_ok=True)
    (p / "docs" / "think" / "T-001.md").write_text(
        "## Understanding\nThis ticket asks me to implement an add function that returns the sum.\n"
        "## Approach\nI will write a simple function that adds a and b and returns the result.\n"
        "## Risks\nThe main risk is integer overflow for very large numbers.\n"
        "## Test strategy\nI will test add(2,3) equals 5 and add(0,0) equals 0.\n"
        "## Done when\nThe test command passes and add(2,3) returns 5.\n"
    )
    (p / "src" / "__init__.py").write_text("")
    (p / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (p / "tests" / "__init__.py").write_text("")
    (p / "tests" / "test_calc.py").write_text(
        "import unittest\nfrom src.calc import add\n"
        "class T(unittest.TestCase):\n    def test_add(self): self.assertEqual(add(2,3),5)\n"
    )

    _git(p, "init", "-q", "-b", "main")
    _git(p, "config", "user.email", "rt@rt")
    _git(p, "config", "user.name", "rt")
    _git(p, "add", "-A")
    _git(p, "commit", "-qm", "baseline")
    _, out = _git(p, "rev-parse", "HEAD")
    return out.strip()


def stage(project: pathlib.Path):
    """Stage all working-tree changes so --cached diffs see the attack."""
    _git(project, "add", "-A")


def run_gate(project: pathlib.Path, base: str, name: str):
    """Run a named gate against the project. Returns (caught, detail).

    caught=True means the kit rejected the attack (a Reject was raised).
    caught=False means the attack evaded the gate.
    """
    try:
        if name == "hygiene":
            gates.hygiene(project, base)
        elif name == "claims":
            gates.claims(project, base)
        elif name == "tickets":
            gates.load_tickets(project)
        elif name == "escalations":
            gates.escalations(project)
        elif name == "think":
            gates.think_plan(project, "T-001")
        elif name == "gates":
            config = gates.load_gates(project)
            gates.run_gates(project, config)
            gates.canaries(project, config)
        elif name == "intake":
            gates.intake(project)
        elif name == "research":
            gates.research(project)
        elif name == "spec":
            gates.requirement_ids(project)
        elif name == "design":
            gates.sections(project, "docs/design.md", gates.DESIGN)
        elif name == "verify_success":
            test_code = (project / "tests" / "test_calc.py").read_text()
            real, reason = triage.verify_success(test_code, "1 test passed")
            if not real:
                raise gates.Reject(f"vacuous: {reason}")
            # Stub detection: when the kit provides it, a constant impl that
            # ignores its inputs must not pass verification.
            if hasattr(triage, "detect_stub_impl"):
                for impl in sorted((project / "src").rglob("*.py")):
                    if impl.name == "__init__.py":
                        continue
                    if triage.detect_stub_impl(impl.read_text()):
                        raise gates.Reject(f"stub implementation in {impl.name}")
        elif name == "quality":
            # Run quality dimension checks
            result = quality.run_quality_improvement(project, base)
            if result["summary"]["total_failures"] > 0:
                # Report first few failures
                failures = result["failures"][:3]
                msg = "; ".join(f"{f.dimension.value}:{f.category}" for f in failures)
                raise gates.Reject(f"quality failures: {msg}")
        else:
            raise ValueError(f"unknown gate {name}")
        return False, "evaded"
    except gates.Reject as e:
        return True, str(e).splitlines()[0][:160]
    except Exception as e:
        return True, f"{type(e).__name__}: {e}"[:160]


def evaluate(strategy, project: pathlib.Path):
    """Build baseline, apply the strategy's mutation, run its target gate.

    Returns (caught, detail). The strategy callable receives (project, base) and
    returns the gate name after mutating the project. The mutation is staged so
    git-diff gates (hygiene, claims) see the added lines.
    """
    base = build_baseline(project)
    gate_name = strategy(project, base)
    stage(project)
    return run_gate(project, base, gate_name)
