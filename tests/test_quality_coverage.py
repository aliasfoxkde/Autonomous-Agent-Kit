"""Coverage tests for aak.quality: the uncovered branches and edge cases.

Complements tests/test_quality.py by exercising:
- AST helper edge cases (bare except, tuple handlers, None accumulators)
- Mechanical fix no-ops and measure functions
- _changed_python_files skip dirs, read errors, git baseline paths
- Context-efficiency and instruction-following detector edge cases
- Reflection for every known category
- validate_improvement failure modes (apply raises, broken syntax,
  unresolved category, new failures introduced)
- main() JSON serialization fallbacks, --apply output, __main__ guard
"""

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from aak import quality
from aak.quality import Dimension, Failure

GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "aak",
    "GIT_AUTHOR_EMAIL": "aak@localhost",
    "GIT_COMMITTER_NAME": "aak",
    "GIT_COMMITTER_EMAIL": "aak@localhost",
}


def _write(project, rel, content):
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _failure(category, dim=Dimension.PERFORMANCE, file="src/a.py"):
    return Failure(
        dimension=dim,
        category=category,
        severity="medium",
        description=f"{category} failure",
        evidence={"file": file},
    )


def _improvement_with_fix(category, apply_fn, measure_fn=None, file="src/a.py"):
    """Build an Improvement carrying a custom Fix for validate_improvement tests."""
    failure = _failure(category, dim=Dimension.OUTPUT_QUALITY, file=file)
    fix = quality.Fix(
        description="test fix",
        category=category,
        apply=apply_fn,
        measure=measure_fn or (lambda content: {}),
    )
    return quality.Improvement(
        reflection=quality.Reflection(failure=failure, root_cause="test"),
        description="test improvement",
        implementation="test",
        expected_outcome="test",
        fix=fix,
    )


# ---------- AST helper edge cases ----------
def test_has_zero_guard_bare_except():
    import ast

    tree = ast.parse("def f(n):\n    try:\n        return 1 / n\n    except:\n        return 0\n")
    assert quality._has_zero_guard(tree.body[0], "n") is True


def test_has_zero_guard_tuple_handler():
    import ast

    code = "def f(n):\n    try:\n        return 1 / n\n    except (ZeroDivisionError, ValueError):\n        return 0\n"
    tree = ast.parse(code)
    assert quality._has_zero_guard(tree.body[0], "n") is True


def test_string_accumulators_none():
    assert quality._string_accumulators(None) == set()


# ---------- Mechanical fix no-ops and measure functions ----------
def test_fix_tabs_to_spaces_noop(project):
    path = _write(project, "src/clean.py", "def f(a):\n    return a + 1\n")
    assert quality._fix_tabs_to_spaces(path) is False


def test_measure_final_newline():
    assert quality._measure_final_newline("x = 1\n") == {"ends_with_newline": True}
    assert quality._measure_final_newline("x = 1") == {"ends_with_newline": False}
    assert quality._measure_final_newline("") == {"ends_with_newline": False}


def test_measure_tabs():
    assert quality._measure_tabs("a\tb\n") == {"tab_count": 1}
    assert quality._measure_tabs("ab\n") == {"tab_count": 0}


# ---------- _changed_python_files ----------
def test_changed_python_files_skip_dirs(project):
    (project / "node_modules").mkdir()
    _write(project, "node_modules/a.py", "x = 1\n")
    _write(project, "src/ok.py", "y = 2\n")
    files = quality._changed_python_files(project, None)
    rels = [rel for rel, _ in files]
    assert "src/ok.py" in rels
    assert not any("node_modules" in r for r in rels)


def test_changed_python_files_read_error(project):
    (project / "src" / "bad.py").write_bytes(b"\xff\xfe invalid utf8")
    _write(project, "src/ok.py", "y = 2\n")
    files = quality._changed_python_files(project, None)
    rels = [rel for rel, _ in files]
    assert "src/ok.py" in rels
    assert "src/bad.py" not in rels


def test_changed_python_files_git_failure(git_project):
    files = quality._changed_python_files(git_project, "nonexistent-ref-xyz")
    assert files == []


def test_changed_python_files_git_baseline(git_project):
    _write(git_project, "src/a.py", "x = 1\n")
    _write(git_project, "src/gone.py", "z = 3\n")
    (git_project / "src" / "bad.py").write_bytes(b"\xff\xfe")
    subprocess.run(
        ["git", "add", "-A"], cwd=git_project, check=True, capture_output=True, env=GIT_ENV
    )
    subprocess.run(
        ["git", "commit", "-qm", "add files"],
        cwd=git_project,
        check=True,
        capture_output=True,
        env=GIT_ENV,
    )
    # Working-tree changes: modify a.py, delete gone.py, modify bad.py (still invalid utf-8),
    # and touch README.md (non-.py -> skipped by the endswith check)
    _write(git_project, "src/a.py", "x = 1 \n")
    (git_project / "src" / "gone.py").unlink()
    (git_project / "src" / "bad.py").write_bytes(b"\xfe\xff modified")
    _write(git_project, "README.md", "# proj changed\n")
    files = quality._changed_python_files(git_project, "HEAD")
    rels = [rel for rel, _ in files]
    assert "src/a.py" in rels  # readable -> appended
    assert "src/gone.py" not in rels  # deleted -> skipped
    assert "src/bad.py" not in rels  # unreadable -> skipped


def test_changed_python_files_git_timeout(git_project, monkeypatch):
    def boom(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="git", timeout=10)

    monkeypatch.setattr(quality.subprocess, "run", boom)
    files = quality._changed_python_files(git_project, "HEAD")
    assert files == []


# ---------- Context efficiency detector edge cases ----------
def test_detect_context_efficiency_skip_dirs(project):
    (project / "node_modules").mkdir()
    _write(project, "node_modules/big.md", "word " * 2000)
    failures = quality.detect_context_efficiency_failures(project)
    assert failures == []


def test_detect_context_efficiency_read_error(project):
    (project / "bad.md").write_bytes(b"\xff\xfe")
    failures = quality.detect_context_efficiency_failures(project)
    assert failures == []


# ---------- Instruction following detector edge cases ----------
def test_detect_instruction_following_corrupted_tickets(project):
    _write(project, "docs/tickets.json", "{not valid json")
    failures = quality.detect_instruction_following_failures(project)
    assert failures == []


def test_detect_instruction_following_tickets_not_list(project):
    _write(project, "docs/tickets.json", '{"a": 1}')
    failures = quality.detect_instruction_following_failures(project)
    assert failures == []


def test_detect_instruction_following_ticket_not_dict(project):
    _write(project, "docs/tickets.json", '[123, "str"]')
    failures = quality.detect_instruction_following_failures(project)
    assert failures == []


def test_detect_instruction_following_files_not_list(project):
    _write(project, "docs/tickets.json", '[{"id": "t1", "files": "notalist"}]')
    failures = quality.detect_instruction_following_failures(project)
    assert failures == []


def test_detect_instruction_following_file_not_str(project):
    _write(project, "docs/tickets.json", '[{"id": "t1", "files": [123, null]}]')
    failures = quality.detect_instruction_following_failures(project)
    assert failures == []


# ---------- Reflection: every known category ----------
@pytest.mark.parametrize(
    "category,pattern",
    [
        ("string_concat_loop", "inefficient_string_building"),
        ("missing_zero_check", "unguarded_division"),
        ("function_ignores_params", "unused_parameters"),
        ("trailing_whitespace", "formatting"),
        ("missing_final_newline", "formatting"),
        ("inconsistent_formatting", "formatting"),
        ("verbose_output", "debug_leftover"),
        ("verbose_documentation", "verbosity"),
        ("duplicate_headers", "duplication"),
        ("corrupted_memory", "data_corruption"),
        ("malformed_memory", "schema_violation"),
        ("missing_timestamp", "missing_metadata"),
        ("missing_ticket_file", "missing_implementation"),
    ],
)
def test_reflect_all_categories(category, pattern):
    reflection = quality._reflect_on_failure(_failure(category))
    assert reflection.pattern == pattern
    assert reflection.root_cause
    assert reflection.confidence > 0


# ---------- validate_improvement failure modes ----------
def test_validate_apply_raises(project):
    _write(project, "src/a.py", "x = 1 \n")

    def boom(path):
        raise RuntimeError("boom")

    imp = _improvement_with_fix("trailing_whitespace", boom)
    result = quality.validate_improvement(imp, project, apply=True)
    assert result.passed is False
    assert result.applied is False
    assert "Fix application failed" in result.notes


def test_validate_apply_broken_syntax(project):
    path = _write(project, "src/a.py", "x = 1 \n")

    def apply_broken(p):
        p.write_text("def f(:\n", encoding="utf-8")
        return True

    imp = _improvement_with_fix("trailing_whitespace", apply_broken)
    result = quality.validate_improvement(imp, project, apply=True)
    assert result.passed is False
    assert result.reverted is True
    assert "file no longer parses" in result.notes
    # File was reverted to its original content
    assert path.read_text(encoding="utf-8") == "x = 1 \n"


def test_validate_apply_category_still_present(project):
    _write(project, "src/a.py", "x = 1 \n")

    def apply_still_bad(p):
        p.write_text("y = 2 \n", encoding="utf-8")  # still has trailing whitespace
        return True

    imp = _improvement_with_fix("trailing_whitespace", apply_still_bad)
    result = quality.validate_improvement(imp, project, apply=True)
    assert result.passed is False
    assert result.reverted is True
    assert "still has 1 failure" in result.notes


def test_validate_apply_new_failure_introduced(project):
    _write(project, "src/a.py", "x = 1 \n")

    def apply_new_failure(p):
        # Trailing whitespace gone, but a debug print is introduced
        p.write_text("x = 1\nprint('debug')\n", encoding="utf-8")
        return True

    imp = _improvement_with_fix("trailing_whitespace", apply_new_failure)
    result = quality.validate_improvement(imp, project, apply=True)
    assert result.passed is False
    assert result.reverted is True
    assert "new failure" in result.notes


# ---------- main() CLI ----------
def test_main_json_report_only_failures(monkeypatch, project, capsys):
    # nested_loop is report-only (fix=None), so the result is fully serializable
    _write(
        project, "src/a.py", "def f():\n    for i in a:\n        for j in b:\n            pass\n"
    )
    monkeypatch.setattr(sys, "argv", ["quality", str(project), "--json"])
    code = quality.main()
    assert code == 1
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["total_failures"] >= 1
    # Failure/Reflection/Improvement were serialized via __dict__, Enum via .value
    assert data["failures"][0]["dimension"] == "performance"


def test_main_json_serialize_fallbacks(monkeypatch, project, capsys):
    crafted = {
        "failures": [],
        "reflections": [],
        "improvements": [],
        "validations": [],
        "summary": {
            "total_failures": 0,
            "by_dimension": {},
            "by_severity": {},
            "applicable_fixes": 0,
            "report_only": 0,
            "fixes_applied": 0,
            "fixes_reverted": 0,
        },
        "extra_path": Path("relative/path"),  # covers the Path branch
        "extra_bad": object(),  # covers the TypeError fallback
    }
    monkeypatch.setattr(quality, "run_quality_improvement", lambda *a, **k: crafted)
    monkeypatch.setattr(sys, "argv", ["quality", str(project), "--json"])
    with pytest.raises(TypeError):
        quality.main()


def test_main_apply_human_readable(monkeypatch, project, capsys):
    _write(project, "src/a.py", "x = 1 \n")  # trailing whitespace -> fixable
    monkeypatch.setattr(sys, "argv", ["quality", str(project), "--apply"])
    code = quality.main()
    assert code == 1
    out = capsys.readouterr().out
    assert "Fixes applied: 1" in out
    assert "Fixes reverted: 0" in out
    # Validation results block is printed when apply=True and validations exist
    assert "Validation results:" in out
    assert "Metrics:" in out


def test_module_main_guard(monkeypatch, project):
    # Execute the module as __main__ in-process so coverage counts the guard
    monkeypatch.setattr(sys, "argv", ["aak.quality", str(project)])
    with pytest.raises(SystemExit) as excinfo:
        runpy.run_module("aak.quality", run_name="__main__")
    assert excinfo.value.code == 0
