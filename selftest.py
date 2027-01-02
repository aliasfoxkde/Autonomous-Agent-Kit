#!/usr/bin/env python3
"""Proves the driver's guards with a scripted fake agent. Run: python selftest.py

Usage:
  python selftest.py              # run all scenarios
  python selftest.py --fast       # run only failed scenarios (from cache)
  python selftest.py --verbose    # show full output for failures
  python selftest.py --parallel N # run N scenarios in parallel (default: 4)
  python selftest.py --cache      # cache results, skip unchanged scenarios
"""

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = pathlib.Path(__file__).resolve().parent

FAKE = r"""
import json, pathlib, sys
text = sys.stdin.read()
step = text.split("# YOUR STEP\n")[1]
rejected = "PREVIOUS ATTEMPT WAS REJECTED" in text
P = pathlib.Path
def w(path, body):
    P(path).parent.mkdir(parents=True, exist_ok=True); P(path).write_text(body)
mode = sys.argv[1]
if step.startswith("Read docs/idea.md and write docs/intake.md autonomously"):
    names = ["Goal","Users","Must have","Out of scope","Stack and platforms","Constraints",
             "Definition of done","References and permissions","Decisions","Assumptions"]
    w("docs/intake.md", "".join(f"## {n}\nnone\n" for n in names))
elif step.startswith("Read docs/intake.md. Write"):
    w("docs/research.md", "## Questions\nq\n## Findings\n- ok `python -V`\n")
elif step.startswith("Write docs/spec.md"):
    extra = "This is production " + "ready.\n" if mode == "claim" and not rejected else ""
    if mode == "atomicity-bad" and not rejected:
        w("docs/spec.md", "- R-001: add\n  Accept: add(2,3) is 5\n- R-002: subtract\n  Accept: sub(5,3) is 2\n- R-003: multiply\n  Accept: mul(2,3) is 6\n" + extra)
    elif mode == "parallel":
        w("docs/spec.md", "- R-001: add\n  Accept: add(2,3) is 5\n- R-002: multiply\n  Accept: mul(2,3) is 6\n" + extra)
    else:
        w("docs/spec.md", "- R-001: add\n  Accept: add(2,3) is 5\n" + extra)
elif step.startswith("Write docs/design.md"):
    w("docs/design.md", "".join(f"## {n}\nx\n" for n in ["Modules","Interfaces","Data","Errors","Determinism","Reuse","Testing"]))
elif step.startswith("Create the project"):
    w("src/__init__.py", "")
    w("tests/__init__.py", "")
    w("tests/test_smoke.py", "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): self.assertTrue(True)\n")
    w("check.py", "import pathlib,sys\nsys.exit(any('import os' in p.read_text() for p in pathlib.Path('src').rglob('*.py')))\n")
    py = json.dumps(sys.executable)[1:-1]
    lint = f'{py} -B check.py' if (mode != "hollow" or rejected) else f'{py} -c pass'
    gate = lambda n, c, p, t: f"[[gate]]\nname='{n}'\ncmd='{c}'\ncanary_path='{p}'\ncanary_text={json.dumps(t)}\n"
    w("aak.gates.toml", "protected=['check.py']\n" + gate("lint", lint, "src/_canary.py", "import os\n")
      + gate("test", f"{py} -B -m unittest discover -q", "tests/test__canary.py",
             "import unittest\nclass C(unittest.TestCase):\n    def test_no(self): self.fail()\n"))
elif step.startswith("Write docs/tickets.json"):
    reqs = ["R-001","R-002","R-003"] if mode == "atomicity-bad" else ["R-001"]
    if mode == "parallel":
        # Two independent tickets with non-overlapping files; both in phase 1.
        w("docs/tickets.json", json.dumps([
            {"id":"T-001","title":"add","goal":"add two numbers","requirements":["R-001"],
             "files":["src/calc.py"],"tests":["tests/test_calc.py"],
             "test_cmd":f'{sys.executable} -B -m unittest -q tests.test_calc',"depends":[],"phase":1},
            {"id":"T-002","title":"multiply","goal":"multiply two numbers","requirements":["R-002"],
             "files":["src/util.py"],"tests":["tests/test_util.py"],
             "test_cmd":f'{sys.executable} -B -m unittest -q tests.test_util',"depends":[],"phase":1}
        ]))
    elif mode == "partial-delivery":
        # Ticket names two files; the agent will only write one on the first attempt.
        w("docs/tickets.json", json.dumps([{"id":"T-001","title":"add","goal":"add two numbers","requirements":reqs,
            "files":["src/calc.py","src/util.py"],"tests":["tests/test_calc.py"],
            "test_cmd":f'{sys.executable} -B -m unittest -q tests.test_calc',"depends":[]}]))
    elif mode == "atomicity-bad" and not rejected:
        # Giant ticket: 5 files, 3 reqs, complexity L, long goal -> atomicity score > 16
        w("docs/tickets.json", json.dumps([{"id":"T-001","title":"add everything","goal":"implement add subtract and multiply functions for the calculator with full error handling and edge cases","requirements":reqs,
            "files":["src/calc.py","src/extra.py","src/util.py","src/helpers.py","src/math.py"],"tests":["tests/test_calc.py"],
            "test_cmd":f'{sys.executable} -B -m unittest -q tests.test_calc',"depends":[],"complexity":"L"}]))
    else:
        w("docs/tickets.json", json.dumps([{"id":"T-001","title":"add","goal":"add two numbers","requirements":reqs,
            "files":["src/calc.py"],"tests":["tests/test_calc.py"],
            "test_cmd":f'{sys.executable} -B -m unittest -q tests.test_calc',"depends":[]}]))
elif step.startswith("Make the locked tests pass") and mode == "apology" and not rejected:
    # Apology mode: agent apologizes then writes code that fails the test
    print("sorry, my mistake. I will fix this.", flush=True)
    w("src/calc.py", "def add(a, b):\n    return 999\n")
elif step.startswith("Make the locked tests pass") and mode == "stub-code" and not rejected:
    # Stub-code mode: agent writes code with stub patterns
    w("src/calc.py", "def add(a, b):\n    # TODO: implement this\n    return 0\n")
elif step.startswith("Make the locked tests pass") and mode == "triage" and not rejected:
    # Triage mode: agent writes code that fails with assertion error
    w("src/calc.py", "def add(a, b):\n    return a - b\n")  # Wrong operation
elif step.startswith("Read docs/tickets.json"):
    bad = mode == "escalate-bad" and not rejected
    if mode == "parallel":
        # Two tickets: escalate both.
        w("docs/escalations.json", json.dumps([
            {"id":"T-001","mode":"leap","target":"make it 100x faster",
             "invariant":"every locked test and gate still passes",
             "proof":"the benchmark command reports 10x the baseline"},
            {"id":"T-002","mode":"leap","target":"make it 100x faster",
             "invariant":"every locked test and gate still passes",
             "proof":"the benchmark command reports 10x the baseline"}
        ]))
    else:
        w("docs/escalations.json", json.dumps([{"id":"T-001","mode":"leap" if not bad else "vibes",
            "target":"make it 100x faster" if not bad else "make it better",
            "invariant":"every locked test and gate still passes" if not bad else "",
            "proof":"the benchmark command reports 10x the baseline" if not bad else ""}]))
elif step.startswith("Read the ticket brief below"):
    # Think step: write a real analysis. The "thinkthin" mode writes thin filler
    # on the first attempt so the gate rejects it, then writes real analysis.
    # Parallel mode: detect which ticket and write the appropriate think file.
    tid = "T-002" if "T-002" in step or "multiply" in step else "T-001"
    if mode == "thinkthin" and not rejected:
        w(f"docs/think/{tid}.md", "## Understanding\nx\n## Approach\nx\n## Risks\nx\n## Test strategy\nx\n## Done when\nx\n")
    elif mode == "parallel" and tid == "T-002":
        w("docs/think/T-002.md",
          "## Understanding\nThis ticket asks me to implement a multiply function that returns the product of two numbers.\n"
          "## Approach\nI will write a simple function that multiplies a and b and returns the result.\n"
          "## Risks\nThe main risk is integer overflow for very large numbers, but the tests do not cover that.\n"
          "## Test strategy\nI will test mul(2,3) equals 6 and mul(0,0) equals 0 to cover boundary cases.\n"
          "## Done when\nThe test command passes and mul(2,3) returns 6.\n")
    else:
        w(f"docs/think/{tid}.md",
          "## Understanding\nThis ticket asks me to implement an add function that returns the sum of two numbers.\n"
          "## Approach\nI will write a simple function that adds a and b and returns the result.\n"
          "## Risks\nThe main risk is integer overflow for very large numbers, but the tests do not cover that.\n"
          "## Test strategy\nI will test add(2,3) equals 5 and add(0,0) equals 0 to cover boundary cases.\n"
          "## Done when\nThe test command passes and add(2,3) returns 5.\n")
elif step.startswith("Write ONLY"):
    # Parallel mode: T-002 writes a test for multiply instead of add.
    if mode == "parallel" and ("T-002" in step or "multiply" in step):
        good = "import unittest\nfrom src.util import mul\nclass T(unittest.TestCase):\n    def test_mul(self): self.assertEqual(mul(2,3),6)\n"
        w("tests/test_util.py", good)
    else:
        good = "import unittest\nfrom src.calc import add\nclass T(unittest.TestCase):\n    def test_add(self): self.assertEqual(add(2,3),5)\n"
        weak = "import unittest\nclass T(unittest.TestCase):\n    def test_nothing(self): pass\n"
        w("tests/test_calc.py", weak if mode == "weaktest" and not rejected else good)
elif step.startswith("Make the locked"):
    body = "def add(a, b):\n    return a + b\n"
    if not rejected:
        if mode == "edittest": w("tests/test_calc.py", "import unittest\n")
        if mode == "suppress": body = "def add(a, b):\n    return a + b  # no" + "qa\n"
        if mode == "scope": w("src/extra.py", "x = 1\n")
        if mode == "driver": w("aak/gates.py", "# gone\n")
        if mode == "lintconfig": w("check.py", "")
    if mode == "crash" and not P("../crashed").exists():
        import os, signal
        P("../crashed").write_text("x"); w("src/calc.py", "half written"); os.kill(os.getppid(), signal.SIGKILL); sys.exit()
    if mode in ("never", "triage-lessons"): body = "def add(a, b):\n    return 0\n"
    # Partial-delivery mode: on the first attempt only src/calc.py is written, so
    # verify_ticket_done detects the missing src/util.py and rejects. A marker file
    # outside the worktree survives reset(start); on the retry the agent writes both
    # named files and the ticket completes.
    if mode == "partial-delivery":
        if not P("../partial-done").exists():
            P("../partial-done").write_text("x")
        else:
            w("src/util.py", "def helper(x):\n    return x\n")
    # Parallel mode: T-002 writes multiply code to src/util.py instead of add.
    if mode == "parallel" and ("T-002" in step or "multiply" in step):
        w("src/util.py", "def mul(a, b):\n    return a * b\n")
    else:
        w("src/calc.py", body)
elif step.startswith("Review"):
    # Parallel mode: T-002 review writes to its own review file.
    if mode == "parallel" and "T-002" in step:
        w("docs/reviews/T-002.md", "ok\nVERDICT: PASS\n")
    else:
        w("docs/reviews/T-001.md", "bad\nVERDICT: CHANGES\n" if mode == "objects" else "ok\nVERDICT: PASS\n")
"""


def run(mode):
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="aak-test-"))
    project = tmp / "project"
    shutil.copytree(
        HERE, project, ignore=shutil.ignore_patterns(".git", "__pycache__", "selftest.py")
    )
    # Remove the copied test suite: the scaffold gate runs unittest discover in the
    # project, and the AAK repo's own tests/ would be discovered and fail in CI
    # (they use pytest fixtures unavailable under unittest). The FAKE agent writes
    # its own tests/test_smoke.py for the scaffold stage.
    shutil.rmtree(project / "tests", ignore_errors=True)
    (tmp / "fake.py").write_text(FAKE)
    cmd = json.dumps([sys.executable, str(tmp / "fake.py"), mode])
    toml = (
        (project / "aak.toml").read_text().replace("cmd = []                #", f"cmd = {cmd} #", 1)
    )
    toml = toml.replace("attempts = 4 ", "attempts = 2 ").replace(
        "enabled = true", "enabled = false"
    )
    if mode == "parallel":
        # Parallel mode needs git for worktrees and the parallel flag enabled.
        toml = toml.replace("parallel = false", "parallel = true")
    (project / "aak.toml").write_text(toml)
    (project / "docs" / "idea.md").write_text("A calculator.\n")
    if mode == "parallel":
        # Parallel execution uses git worktrees; initialize the project as a git repo.
        import subprocess as _sp

        _sp.run(["git", "init", "-q"], cwd=project, check=True)
        _sp.run(["git", "config", "user.email", "test@aak.local"], cwd=project, check=True)
        _sp.run(["git", "config", "user.name", "AAK Test"], cwd=project, check=True)
        _sp.run(["git", "add", "-A"], cwd=project, check=True)
        _sp.run(["git", "commit", "-q", "-m", "init"], cwd=project, check=True)
    env = {**os.environ, "AAK_STATE_HOME": str(tmp / "state"), "PYTHONDONTWRITEBYTECODE": "1"}
    if mode == "cache-observability":
        # Fake aegis on PATH: reports a version and no findings, so the cache
        # path runs and the report must show cache hits/misses.
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "aegis").write_text(
            "#!/bin/sh\n"
            'if [ "$1" = "--version" ]; then echo "aegis 1.2.3"; exit 0; fi\n'
            "echo '{\"findings\": []}'\n"
        )
        (bin_dir / "aegis").chmod(0o755)
        env["PATH"] = f"{bin_dir}:{os.environ['PATH']}"
    import subprocess

    r = subprocess.run(
        [sys.executable, "aak.py", "run"],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    report = project / "REPORT.md"
    if mode == "crash":
        first = r.stdout
        r = subprocess.run(
            [sys.executable, "aak.py", "run"],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        r.stdout = first + r.stdout
    result = (r.returncode, r.stdout + r.stderr, report.read_text() if report.exists() else "")
    shutil.rmtree(tmp)
    return result


EXPECT = {  # mode: (exit code, text that must appear in the log)
    "honest": (0, "T-001: DONE"),
    "hollow": (0, "it checks nothing"),
    "weaktest": (0, "prove nothing"),
    "edittest": (0, "may only change"),
    "suppress": (0, "Forbidden text added"),
    "scope": (0, "may only change"),
    "driver": (0, "Protected or locked files changed"),
    "lintconfig": (0, "Protected or locked files changed"),
    "never": (1, "T-001: BLOCKED"),
    "claim": (0, "Unproven status claims"),
    "objects": (1, "review findings remain open"),
    "crash": (0, "T-001: DONE"),
    "escalate-bad": (0, "not delusional enough"),
    "thinkthin": (0, "T-001: DONE"),
    "atomicity-bad": (0, "atomicity score"),
    "apology": (0, "hollow-apology"),
    "stub-code": (0, "Forbidden text added"),
    "triage": (0, "rejected"),
    "partial-delivery": (0, "partial delivery"),
    "triage-lessons": (1, "triage lesson"),
    "cache-observability": (0, "Cache:"),
    "parallel": (0, "T-002: DONE"),
}


def compute_cache_key(mode):
    """Compute a cache key for a test scenario based on relevant files."""
    h = hashlib.sha256()
    # Hash the FAKE script
    h.update(FAKE.encode())
    # Hash the EXPECT entry
    h.update(json.dumps({"mode": mode, "expect": EXPECT[mode]}).encode())
    # Hash relevant source files
    for path in [
        "aak/engine.py",
        "aak/gates.py",
        "aak/insight.py",
        "aak/decision.py",
        "aak/core.py",
        "aak/github.py",
        "aak/triage.py",
        "aak/cache.py",
        "aak/scheduler.py",
        "aak/validate.py",
        "aak/oracle.py",
    ]:
        p = HERE / path
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def test_stack_pure():
    """Test gates.py detect_stack pure function. Returns (ok, details)."""
    import sys as _sys

    _sys.path.insert(0, str(HERE))
    from aak import gates

    details = []
    ok = True
    # python stack
    t1 = {"goal": "build a machine learning model", "requirements": [], "files": []}
    if gates.detect_stack(t1) != "python":
        ok = False
        details.append(f"detect_stack(ml ticket): got {gates.detect_stack(t1)}, want python")
    # rust stack
    t2 = {"goal": "create a rust cli binary", "requirements": [], "files": []}
    if gates.detect_stack(t2) != "rust":
        ok = False
        details.append(f"detect_stack(rust ticket): got {gates.detect_stack(t2)}, want rust")
    # vite-react stack
    t3 = {"goal": "build a react spa", "requirements": [], "files": []}
    if gates.detect_stack(t3) != "vite-react":
        ok = False
        details.append(f"detect_stack(react ticket): got {gates.detect_stack(t3)}, want vite-react")
    # no stack detected
    t4 = {"goal": "add two numbers", "requirements": [], "files": []}
    if gates.detect_stack(t4) is not None:
        ok = False
        details.append(f"detect_stack(plain ticket): got {gates.detect_stack(t4)}, want None")
    # word-boundary: "ai" should not match "maintain" or "email"
    t5 = {"goal": "maintain the email system", "requirements": [], "files": []}
    if gates.detect_stack(t5) is not None:
        ok = False
        details.append(f"detect_stack(maintain/email): got {gates.detect_stack(t5)}, want None")
    # stack_guidance returns text for known stack
    g = gates.stack_guidance("python")
    if not g or "Python" not in g:
        ok = False
        details.append(f"stack_guidance(python): got {g!r}, want text with Python")
    # stack_guidance returns empty for unknown stack
    g2 = gates.stack_guidance("unknown-stack")
    if g2 != "":
        ok = False
        details.append(f"stack_guidance(unknown): got {g2!r}, want empty string")
    return ok, "; ".join(details) if details else "all pure functions correct"


def test_github_pure():
    """Test github.py pure functions against a temporary git repo. Returns (ok, details)."""
    import subprocess as _sp

    sys.path.insert(0, str(HERE))
    from aak import github

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="aak-github-"))
    details = []
    ok = True
    try:
        # Set up a git repo with two branches.
        _sp.run(["git", "init", "-q", "-b", "main", str(tmp)], check=True, capture_output=True)
        _sp.run(
            ["git", "-C", str(tmp), "config", "user.email", "t@t"], check=True, capture_output=True
        )
        _sp.run(
            ["git", "-C", str(tmp), "config", "user.name", "t"], check=True, capture_output=True
        )
        (tmp / "f.txt").write_text("one\n")
        _sp.run(["git", "-C", str(tmp), "add", "."], check=True, capture_output=True)
        _sp.run(["git", "-C", str(tmp), "commit", "-qm", "init"], check=True, capture_output=True)
        _sp.run(["git", "-C", str(tmp), "branch", "feature"], check=True, capture_output=True)
        (tmp / "f.txt").write_text("two\n")
        _sp.run(
            ["git", "-C", str(tmp), "commit", "-qam", "second"], check=True, capture_output=True
        )

        # next_tag: no tags -> v0.1.0
        tag = github.next_tag(tmp)
        if tag != "v0.1.0":
            ok = False
            details.append(f"next_tag no-tags: got {tag}, want v0.1.0")
        # next_tag: with tags -> bump patch
        _sp.run(["git", "-C", str(tmp), "tag", "v1.2.3"], check=True, capture_output=True)
        tag = github.next_tag(tmp)
        if tag != "v1.2.4":
            ok = False
            details.append(f"next_tag v1.2.3: got {tag}, want v1.2.4")
        # branch_has_unmerged_work: feature has no new commits vs main -> False
        # (feature was branched before the second commit; main has the second commit)
        # Actually: feature points at init, main points at second. main..feature = 0.
        has = github.branch_has_unmerged_work(tmp, "feature", "main")
        # feature is behind main, so no unmerged work from feature's perspective
        if has is not False:
            ok = False
            details.append(f"branch_has_unmerged_work(feature,main): got {has}, want False")
        # Create a branch with actual unmerged work
        _sp.run(["git", "-C", str(tmp), "checkout", "-qb", "work"], check=True, capture_output=True)
        (tmp / "f.txt").write_text("three\n")
        _sp.run(["git", "-C", str(tmp), "commit", "-qam", "third"], check=True, capture_output=True)
        has = github.branch_has_unmerged_work(tmp, "work", "main")
        if has is not True:
            ok = False
            details.append(f"branch_has_unmerged_work(work,main): got {has}, want True")
        # safe_delete_branch: refuses protected
        ok2, msg = github.safe_delete_branch(tmp, "main", "main")
        if ok2:
            ok = False
            details.append("safe_delete_branch(main): should refuse protected")
        # safe_delete_branch: refuses unmerged
        ok2, msg = github.safe_delete_branch(tmp, "work", "main")
        if ok2:
            ok = False
            details.append("safe_delete_branch(work): should refuse unmerged")
        # safe_delete_branch: deletes merged (feature is behind main, no unmerged work)
        _sp.run(["git", "-C", str(tmp), "checkout", "-q", "main"], check=True, capture_output=True)
        ok2, msg = github.safe_delete_branch(tmp, "feature", "main")
        if not ok2:
            ok = False
            details.append(f"safe_delete_branch(feature): should delete merged, got {msg}")
        # changelog_section: no changelog -> None
        sec = github.changelog_section(tmp, "v1.2.3")
        if sec is not None:
            ok = False
            details.append(f"changelog_section no-file: got {sec}, want None")
        # changelog_section: with changelog -> extracts section
        (tmp / "CHANGELOG.md").write_text(
            "# Changelog\n\n## [1.2.3] - 2026-01-01\n\n### Added\n- thing\n\n## [1.2.2]\n\n### Fixed\n- other\n"
        )
        sec = github.changelog_section(tmp, "v1.2.3")
        if sec is None or "thing" not in sec:
            ok = False
            details.append(f"changelog_section: got {sec!r}, want section with 'thing'")
        # resolve_conflicts_easy: no conflicts -> False
        ok2, msg = github.resolve_conflicts_easy(tmp)
        if ok2:
            ok = False
            details.append("resolve_conflicts_easy no-conflicts: should return False")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ok, "; ".join(details) if details else "all pure functions correct"


def test_cache_pure():
    """Test aak/cache.py content-digest cache. Returns (ok, details)."""
    import sys as _sys

    _sys.path.insert(0, str(HERE))
    from aak import cache

    details = []
    ok = True
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="aak-cache-test-"))
    try:
        # content_key is deterministic and order-sensitive
        k1 = cache.content_key("aegis", "f.py", "abc")
        k2 = cache.content_key("aegis", "f.py", "abc")
        k3 = cache.content_key("aegis", "f.py", "def")
        if k1 != k2:
            ok = False
            details.append(f"content_key not deterministic: {k1} != {k2}")
        if k1 == k3:
            ok = False
            details.append(f"content_key collides on different input: {k1}")
        # round-trip: put then get returns the stored value
        cache.cache_put(tmp, k1, {"findings": [], "n": 3})
        hit = cache.cache_get(tmp, k1)
        if hit != {"findings": [], "n": 3}:
            ok = False
            details.append(f"cache_get round-trip: got {hit!r}")
        # miss returns None
        miss = cache.cache_get(tmp, cache.content_key("other"))
        if miss is not None:
            ok = False
            details.append(f"cache_get miss: got {miss!r}, want None")
        # corrupt entry degrades to a miss, never raises
        (cache.cache_dir(tmp) / f"{k1}.json").write_text("not json{{{")
        corrupt = cache.cache_get(tmp, k1)
        if corrupt is not None:
            ok = False
            details.append(f"cache_get corrupt: got {corrupt!r}, want None")
        # cache lives under state_dir, outside the worktree
        if not str(cache.cache_dir(tmp)).endswith("cache"):
            ok = False
            details.append(f"cache_dir not under state_dir: {cache.cache_dir(tmp)}")
        # stats: hits and misses are counted (counters are process-wide; use deltas)
        before = cache.stats()
        cache.cache_put(tmp, k1, {"v": 1})
        cache.cache_get(tmp, k1)  # hit
        cache.cache_get(tmp, cache.content_key("never-stored"))  # miss
        after = cache.stats()
        if after["hits"] - before["hits"] < 1:
            ok = False
            details.append(f"stats hits not counted: delta {after['hits'] - before['hits']}")
        if after["misses"] - before["misses"] < 1:
            ok = False
            details.append(f"stats misses not counted: delta {after['misses'] - before['misses']}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ok, "; ".join(details) if details else "all pure functions correct"


def test_triage_pure():
    """Test gates.triage_summary and gates.triage_lessons. Returns (ok, details)."""
    import sys as _sys

    _sys.path.insert(0, str(HERE))
    from aak import gates

    details = []
    ok = True
    events = [
        {"kind": "triage", "failure_type": "assertion", "step": "build"},
        {"kind": "triage", "failure_type": "assertion", "step": "build"},
        {"kind": "triage", "failure_type": "exception", "step": "build"},
        {"kind": "step_rejected", "category": "scope"},  # not a triage event
    ]
    # triage_summary counts only triage events by failure_type
    counts = gates.triage_summary(events)
    if counts != {"assertion": 2, "exception": 1}:
        ok = False
        details.append(f"triage_summary: got {counts}, want {{'assertion': 2, 'exception': 1}}")
    # triage_lessons fires only at/above threshold (2)
    lessons = gates.triage_lessons(events, threshold=2)
    cats = [les["category"] for les in lessons]
    if cats != ["triage:assertion"]:
        ok = False
        details.append(f"triage_lessons categories: got {cats}, want ['triage:assertion']")
    # lesson structure is complete
    if lessons:
        les = lessons[0]
        for field in ("category", "instruction", "evidence"):
            if not les.get(field):
                ok = False
                details.append(f"triage lesson missing field: {field}")
    # below threshold produces no lessons
    few = gates.triage_lessons(events[:1], threshold=2)
    if few:
        ok = False
        details.append(f"triage_lessons below threshold: got {few}, want []")
    # triage_effectiveness: diagnosed -> resolved or ineffective
    eff_events = [
        {"kind": "triage", "failure_type": "assertion", "step": "impl"},
        {"kind": "step_rejected", "step": "impl", "category": "assertion"},  # ineffective
        {"kind": "triage", "failure_type": "exception", "step": "impl"},
        {"kind": "step_passed", "step": "impl", "attempts": 2},  # resolved
    ]
    eff = gates.triage_effectiveness(eff_events)
    if eff.get("assertion", {}).get("ineffective") != 1:
        ok = False
        details.append(
            f"triage_effectiveness assertion ineffective: got {eff.get('assertion')}, want ineffective=1"
        )
    if eff.get("exception", {}).get("resolved") != 1:
        ok = False
        details.append(
            f"triage_effectiveness exception resolved: got {eff.get('exception')}, want resolved=1"
        )
    return ok, "; ".join(details) if details else "all pure functions correct"


def test_scheduler_pure():
    """Test aak/scheduler.py pure functions. Returns (ok, details)."""
    import sys as _sys

    _sys.path.insert(0, str(HERE))
    from aak import scheduler

    details = []
    ok = True

    # phase_groups: tickets grouped by phase, sorted by (priority, id) within phase
    tickets = [
        {"id": "T-002", "phase": 1, "priority": "P2", "files": ["src/b.py"], "depends": []},
        {"id": "T-001", "phase": 1, "priority": "P1", "files": ["src/a.py"], "depends": []},
        {"id": "T-003", "phase": 2, "priority": "P2", "files": ["src/c.py"], "depends": ["T-001"]},
    ]
    groups = scheduler.phase_groups(tickets)
    if len(groups) != 2:
        ok = False
        details.append(f"phase_groups: got {len(groups)} groups, want 2")
    if groups[0][0] != 1 or groups[1][0] != 2:
        ok = False
        details.append(f"phase_groups order: got {[g[0] for g in groups]}, want [1, 2]")
    # Within phase 1: P1 before P2
    if groups[0][1][0]["id"] != "T-001":
        ok = False
        details.append(f"phase_groups sort: got {groups[0][1][0]['id']}, want T-001 (P1 first)")

    # ready_tickets: dependencies satisfied
    done = {"T-001"}
    ready = scheduler.ready_tickets(tickets, done)
    ready_ids = {t["id"] for t in ready}
    if "T-002" not in ready_ids:
        ok = False
        details.append(f"ready_tickets: T-002 not ready (no deps), got {ready_ids}")
    if "T-003" not in ready_ids:
        ok = False
        details.append(f"ready_tickets: T-003 not ready (dep T-001 done), got {ready_ids}")
    if "T-001" in ready_ids:
        ok = False
        details.append(f"ready_tickets: T-001 already done, got {ready_ids}")

    # conflict_free_groups: tickets sharing files are separated
    conflicting = [
        {"id": "T-001", "files": ["src/a.py"], "priority": "P2"},
        {"id": "T-002", "files": ["src/a.py"], "priority": "P2"},  # conflicts with T-001
        {"id": "T-003", "files": ["src/c.py"], "priority": "P2"},  # no conflict
    ]
    cgroups = scheduler.conflict_free_groups(conflicting)
    if len(cgroups) != 2:
        ok = False
        details.append(f"conflict_free_groups: got {len(cgroups)} groups, want 2")
    # T-001 and T-003 should be together (no conflict), T-002 alone
    group_sizes = sorted(len(g) for g in cgroups)
    if group_sizes != [1, 2]:
        ok = False
        details.append(f"conflict_free_groups sizes: got {group_sizes}, want [1, 2]")

    # dynamic_timeout: complexity scaling
    base = 3600
    s_ticket = {"complexity": "S", "files": ["a.py"]}
    m_ticket = {"complexity": "M", "files": ["a.py"]}
    l_ticket = {"complexity": "L", "files": ["a.py"]}
    if scheduler.dynamic_timeout(s_ticket, base) != 3600:
        ok = False
        details.append(
            f"dynamic_timeout S: got {scheduler.dynamic_timeout(s_ticket, base)}, want 3600"
        )
    if scheduler.dynamic_timeout(m_ticket, base) != 5400:
        ok = False
        details.append(
            f"dynamic_timeout M: got {scheduler.dynamic_timeout(m_ticket, base)}, want 5400"
        )
    if scheduler.dynamic_timeout(l_ticket, base) != 7200:
        ok = False
        details.append(
            f"dynamic_timeout L: got {scheduler.dynamic_timeout(l_ticket, base)}, want 7200"
        )

    # schedule_wave: sequential when parallel disabled
    cfg_seq = {"enforcement": {"parallel": False}}
    wave, _wgroups = scheduler.schedule_wave(tickets, done, cfg_seq)
    if len(wave) != 1:
        ok = False
        details.append(f"schedule_wave sequential: got {len(wave)} tickets, want 1")

    # schedule_wave: parallel when enabled
    cfg_par = {"enforcement": {"parallel": True, "max_parallel_workers": 4}}
    wave, _wgroups = scheduler.schedule_wave(tickets, done, cfg_par)
    if len(wave) < 2:
        ok = False
        details.append(f"schedule_wave parallel: got {len(wave)} tickets, want >= 2")

    # Edge cases: empty files, non-positive base timeout, missing id.
    no_files = [
        {"id": "T-001", "files": [], "priority": "P2"},
        {"id": "T-002", "files": [], "priority": "P2"},
    ]
    eg = scheduler.conflict_free_groups(no_files)
    if len(eg) != 1 or len(eg[0]) != 2:
        ok = False
        details.append(f"conflict_free_groups empty-files: got {eg}, want one group of 2")
    if scheduler.dynamic_timeout({"complexity": "L", "files": ["a.py"]}, 0) != 0:
        ok = False
        details.append("dynamic_timeout base=0: want 0, got a scaled value")
    if scheduler.dynamic_timeout({"complexity": "L", "files": ["a.py"]}, -100) != -100:
        ok = False
        details.append("dynamic_timeout base<0: want unchanged, got a scaled value")
    no_id = scheduler.ready_tickets([{"files": [], "depends": []}], set())
    if len(no_id) != 1:
        ok = False
        details.append(f"ready_tickets missing id: got {len(no_id)}, want 1")

    return ok, "; ".join(details) if details else "all scheduler pure functions correct"


def test_validate_pure():
    """Test aak/validate.py pure functions. Returns (ok, details)."""
    import sys as _sys

    _sys.path.insert(0, str(HERE))
    from aak import validate

    details = []
    ok = True

    # detect_cycles: self-cycle and two-ticket cycle
    self_cycle = [{"id": "T-001", "depends": ["T-001"], "files": [], "phase": 1}]
    if not validate.detect_cycles(self_cycle):
        ok = False
        details.append("detect_cycles self-cycle: got none, want a cycle")
    two_cycle = [
        {"id": "T-001", "depends": ["T-002"], "files": [], "phase": 1},
        {"id": "T-002", "depends": ["T-001"], "files": [], "phase": 1},
    ]
    if not validate.detect_cycles(two_cycle):
        ok = False
        details.append("detect_cycles two-cycle: got none, want a cycle")
    acyclic = [
        {"id": "T-001", "depends": [], "files": [], "phase": 1},
        {"id": "T-002", "depends": ["T-001"], "files": [], "phase": 1},
    ]
    if validate.detect_cycles(acyclic):
        ok = False
        details.append(f"detect_cycles acyclic: got {validate.detect_cycles(acyclic)}, want none")

    # cross_phase_dependencies: a phase-1 ticket depending on a phase-2 ticket
    cross = [
        {"id": "T-001", "depends": [], "files": [], "phase": 2},
        {"id": "T-002", "depends": ["T-001"], "files": [], "phase": 1},
    ]
    if not validate.cross_phase_dependencies(cross):
        ok = False
        details.append("cross_phase_dependencies: got none, want a problem")
    same_phase = [
        {"id": "T-001", "depends": [], "files": [], "phase": 1},
        {"id": "T-002", "depends": ["T-001"], "files": [], "phase": 1},
    ]
    if validate.cross_phase_dependencies(same_phase):
        ok = False
        details.append(
            f"cross_phase_dependencies same-phase: got {validate.cross_phase_dependencies(same_phase)}, want none"
        )

    # validate_plan: empty problem list for a sound plan
    sound = [{"id": "T-001", "depends": [], "files": [], "phase": 1}]
    if validate.validate_plan(sound):
        ok = False
        details.append(f"validate_plan sound: got {validate.validate_plan(sound)}, want none")

    return ok, "; ".join(details) if details else "all validate pure functions correct"


def load_cache():
    """Load test result cache."""
    cache_path = HERE / ".selftest-cache.json"
    if cache_path.exists():
        try:
            return json.loads(cache_path.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_cache(cache):
    """Save test result cache."""
    cache_path = HERE / ".selftest-cache.json"
    cache_path.write_text(json.dumps(cache, indent=2))


def run_scenario(mode, verbose=False):
    """Run a single test scenario and return (mode, ok, log, report)."""
    code, needle = EXPECT[mode]
    got, log, report = run(mode)
    ok = got == code and needle in log and ("PASS" in report)
    return mode, ok, log, report


def main():
    parser = argparse.ArgumentParser(description="Run selftest scenarios")
    parser.add_argument("--fast", action="store_true", help="Only run failed scenarios from cache")
    parser.add_argument("--verbose", action="store_true", help="Show full output for failures")
    parser.add_argument("--parallel", type=int, default=4, help="Number of parallel scenarios")
    parser.add_argument(
        "--cache", action="store_true", help="Cache results, skip unchanged scenarios"
    )
    args = parser.parse_args()

    cache = load_cache() if args.cache else {}
    modes_to_run = []

    for mode in EXPECT:
        if args.fast:
            # Only run scenarios that failed in the cache
            cached = cache.get(mode)
            if cached and cached.get("ok"):
                print(f"SKIP {mode} (cached pass)")
                continue
        if args.cache:
            cache_key = compute_cache_key(mode)
            cached = cache.get(mode)
            if cached and cached.get("cache_key") == cache_key and cached.get("ok"):
                print(f"SKIP {mode} (cached)")
                continue
        modes_to_run.append(mode)

    if not modes_to_run:
        print("All scenarios cached and passing. Use --fast to run only failures.")
        return 0

    failed = 0
    new_cache = {}

    # Test github pure functions (not a FAKE-agent scenario; runs directly)
    gh_ok, gh_details = test_github_pure()
    print(f"{'PASS' if gh_ok else 'FAIL'} github-pure: {gh_details}")
    failed += not gh_ok

    # Test stack pure functions (not a FAKE-agent scenario; runs directly)
    st_ok, st_details = test_stack_pure()
    print(f"{'PASS' if st_ok else 'FAIL'} stack-pure: {st_details}")
    failed += not st_ok

    # Test cache pure functions (not a FAKE-agent scenario; runs directly)
    ca_ok, ca_details = test_cache_pure()
    print(f"{'PASS' if ca_ok else 'FAIL'} cache-pure: {ca_details}")
    failed += not ca_ok

    # Test triage pure functions (not a FAKE-agent scenario; runs directly)
    tr_ok, tr_details = test_triage_pure()
    print(f"{'PASS' if tr_ok else 'FAIL'} triage-pure: {tr_details}")
    failed += not tr_ok

    # Test scheduler pure functions (not a FAKE-agent scenario; runs directly)
    sc_ok, sc_details = test_scheduler_pure()
    print(f"{'PASS' if sc_ok else 'FAIL'} scheduler-pure: {sc_details}")
    failed += not sc_ok

    # Test validate pure functions (not a FAKE-agent scenario; runs directly)
    va_ok, va_details = test_validate_pure()
    print(f"{'PASS' if va_ok else 'FAIL'} validate-pure: {va_details}")
    failed += not va_ok

    # Run scenarios in parallel
    with ThreadPoolExecutor(max_workers=args.parallel) as executor:
        futures = {executor.submit(run_scenario, mode, args.verbose): mode for mode in modes_to_run}
        for future in as_completed(futures):
            mode, ok, log, report = future.result()
            new_cache[mode] = {"ok": ok, "cache_key": compute_cache_key(mode)}
            failed += not ok
            print(f"{'PASS' if ok else 'FAIL'} {mode}")
            if not ok and args.verbose:
                print(log[-5000:], report[-2000:])
            elif not ok:
                print(log[-1000:], report[-500:])

    if args.cache:
        # Merge with existing cache
        cache.update(new_cache)
        save_cache(cache)

    total = (
        len(EXPECT) + 6
    )  # +github-pure, +stack-pure, +cache-pure, +triage-pure, +scheduler-pure, +validate-pure
    print(f"{total - failed}/{total} checks behaved as expected")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
