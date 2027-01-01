"""Unit tests for aak.quality: the deterministic quality-improvement loop.

Covers the AST scanner (nested loops, string concat, zero guard, ignored
params, formatting), the dimension detectors, reflection, improvement
building, mechanical fixes, validation (dry-run and apply), and the
orchestrator. All deterministic; no model calls.
"""

import json

from aak import quality
from aak.quality import Dimension, Failure


# ---------- helpers ----------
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


# ---------- AST helpers ----------
def test_iter_loops_and_contains():
    import ast

    tree = ast.parse("for i in x:\n    for j in y:\n        pass\n")
    loops = list(quality._iter_loops(tree))
    assert len(loops) == 2
    assert quality._contains_loop(loops[0]) is True


def test_func_of_finds_innermost():
    import ast

    tree = ast.parse("def outer():\n    def inner():\n        x = 1\n")
    inner = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "inner")
    assert quality._func_of(tree, inner).name == "inner"


def test_has_zero_guard_if_compare():
    import ast

    tree = ast.parse("def f(n):\n    if n == 0:\n        return 0\n    return 1 / n\n")
    func = tree.body[0]
    assert quality._has_zero_guard(func, "n") is True


def test_has_zero_guard_try_except():
    import ast

    tree = ast.parse(
        "def f(n):\n    try:\n        return 1 / n\n    except ZeroDivisionError:\n        return 0\n"
    )
    func = tree.body[0]
    assert quality._has_zero_guard(func, "n") is True


def test_has_zero_guard_none():
    assert quality._has_zero_guard(None, "n") is False


def test_string_accumulators():
    import ast

    tree = ast.parse("def f():\n    s = ''\n    for x in y:\n        s += x\n")
    func = tree.body[0]
    assert "s" in quality._string_accumulators(func)


# ---------- _scan_python_file ----------
def test_scan_detects_nested_loop():
    code = "def f():\n    for i in a:\n        for j in b:\n            pass\n"
    failures = quality._scan_python_file("a.py", code)
    assert any(f.category == "nested_loop" for f in failures)


def test_scan_detects_string_concat_loop():
    code = "def f():\n    s = ''\n    for x in a:\n        s += x\n    return s\n"
    failures = quality._scan_python_file("a.py", code)
    assert any(f.category == "string_concat_loop" for f in failures)


def test_scan_detects_missing_zero_check():
    code = "def f(n):\n    return 1 / n\n"
    failures = quality._scan_python_file("a.py", code)
    assert any(f.category == "missing_zero_check" for f in failures)


def test_scan_no_zero_check_when_guarded():
    code = "def f(n):\n    if n == 0:\n        return 0\n    return 1 / n\n"
    failures = quality._scan_python_file("a.py", code)
    assert not any(f.category == "missing_zero_check" for f in failures)


def test_scan_detects_ignored_params():
    code = "def f(a, b):\n    return a\n"
    failures = quality._scan_python_file("a.py", code)
    assert any(f.category == "function_ignores_params" for f in failures)


def test_scan_detects_trailing_whitespace():
    code = "def f():\n    return 1   \n"
    failures = quality._scan_python_file("a.py", code)
    assert any(f.category == "trailing_whitespace" for f in failures)


def test_scan_detects_missing_final_newline():
    code = "def f():\n    return 1"
    failures = quality._scan_python_file("a.py", code)
    assert any(f.category == "missing_final_newline" for f in failures)


def test_scan_detects_tabs():
    code = "def f():\n\treturn 1\n"
    failures = quality._scan_python_file("a.py", code)
    assert any(f.category == "inconsistent_formatting" for f in failures)


def test_scan_detects_debug_print():
    code = "def f():\n    print('debug')\n    return 1\n"
    failures = quality._scan_python_file("a.py", code)
    assert any(f.category == "verbose_output" for f in failures)


def test_scan_ignores_syntax_errors():
    code = "def f(:\n"
    assert quality._scan_python_file("a.py", code) == []


def test_scan_clean_file():
    code = "def f(a):\n    return a + 1\n"
    assert quality._scan_python_file("a.py", code) == []


# ---------- fix builders ----------
def test_fix_trailing_whitespace(project):
    path = _write(project, "a.py", "x = 1   \ny = 2\n")
    assert quality._fix_trailing_whitespace(path) is True
    assert path.read_text(encoding="utf-8") == "x = 1\ny = 2\n"


def test_fix_trailing_whitespace_noop(project):
    path = _write(project, "a.py", "x = 1\n")
    assert quality._fix_trailing_whitespace(path) is False


def test_fix_final_newline(project):
    path = _write(project, "a.py", "x = 1")
    assert quality._fix_final_newline(path) is True
    assert path.read_text(encoding="utf-8") == "x = 1\n"


def test_fix_final_newline_noop(project):
    path = _write(project, "a.py", "x = 1\n")
    assert quality._fix_final_newline(path) is False


def test_fix_tabs_to_spaces(project):
    path = _write(project, "a.py", "def f():\n\treturn 1\n")
    assert quality._fix_tabs_to_spaces(path) is True
    assert "\t" not in path.read_text(encoding="utf-8")


def test_build_fix_for_known_categories():
    assert quality._build_fix_for(_failure("trailing_whitespace")) is not None
    assert quality._build_fix_for(_failure("missing_final_newline")) is not None
    assert quality._build_fix_for(_failure("inconsistent_formatting")) is not None


def test_build_fix_for_report_only():
    assert quality._build_fix_for(_failure("nested_loop")) is None


# ---------- dimension detectors ----------
def test_detect_performance_failures(project):
    _write(
        project, "src/a.py", "def f():\n    for i in a:\n        for j in b:\n            pass\n"
    )
    failures = quality.detect_performance_failures(project)
    assert any(f.dimension == Dimension.PERFORMANCE for f in failures)


def test_detect_output_quality_failures(project):
    _write(project, "src/a.py", "def f():\n    return 1   \n")
    failures = quality.detect_output_quality_failures(project)
    assert any(f.category == "trailing_whitespace" for f in failures)


def test_detect_edge_case_failures(project):
    _write(project, "src/a.py", "def f(n):\n    return 1 / n\n")
    failures = quality.detect_edge_case_failures(project)
    assert any(f.category == "missing_zero_check" for f in failures)


def test_detect_accuracy_failures(project):
    _write(project, "src/a.py", "def f(a, b):\n    return a\n")
    failures = quality.detect_accuracy_failures(project)
    assert any(f.category == "function_ignores_params" for f in failures)


def test_detect_context_efficiency_verbose_doc(project):
    _write(project, "docs/big.md", "word " * 1500)
    failures = quality.detect_context_efficiency_failures(project)
    assert any(f.category == "verbose_documentation" for f in failures)


def test_detect_context_efficiency_duplicate_headers(project):
    _write(project, "docs/dup.md", "# Same\n# Same\n")
    failures = quality.detect_context_efficiency_failures(project)
    assert any(f.category == "duplicate_headers" for f in failures)


def test_detect_memory_failures_corrupted(project):
    _write(project, ".aak/memory/bad.json", "{not json")
    failures = quality.detect_memory_failures(project)
    assert any(f.category == "corrupted_memory" for f in failures)


def test_detect_memory_failures_malformed(project):
    _write(project, ".aak/memory/list.json", "[1, 2, 3]")
    failures = quality.detect_memory_failures(project)
    assert any(f.category == "malformed_memory" for f in failures)


def test_detect_memory_failures_missing_timestamp(project):
    _write(project, ".aak/memory/no_ts.json", json.dumps({"data": 1}))
    failures = quality.detect_memory_failures(project)
    assert any(f.category == "missing_timestamp" for f in failures)


def test_detect_memory_failures_clean(project):
    _write(project, ".aak/memory/good.json", json.dumps({"timestamp": 1, "data": 2}))
    assert quality.detect_memory_failures(project) == []


def test_detect_memory_no_dir(project):
    assert quality.detect_memory_failures(project) == []


def test_detect_instruction_following_missing_file(project):
    _write(project, "docs/tickets.json", json.dumps([{"id": "T-001", "files": ["src/ghost.py"]}]))
    failures = quality.detect_instruction_following_failures(project)
    assert any(f.category == "missing_ticket_file" for f in failures)


def test_detect_instruction_following_no_tickets(project):
    assert quality.detect_instruction_following_failures(project) == []


# ---------- reflection ----------
def test_reflect_known_category():
    reflection = quality._reflect_on_failure(_failure("nested_loop"))
    assert reflection.pattern == "nested_iteration"
    assert reflection.confidence == 0.9


def test_reflect_unknown_category():
    reflection = quality._reflect_on_failure(_failure("totally_unknown"))
    assert reflection.pattern is None
    assert reflection.confidence == 0.5


# ---------- improvement builder ----------
def test_build_improvement_with_fix():
    imp = quality._build_improvement(_failure("trailing_whitespace"))
    assert imp.is_applicable is True
    assert imp.fix is not None


def test_build_improvement_report_only():
    imp = quality._build_improvement(_failure("nested_loop"))
    assert imp.is_applicable is False
    assert imp.fix is None


# ---------- validate_improvement ----------
def test_validate_report_only(project):
    imp = quality._build_improvement(_failure("nested_loop"))
    result = quality.validate_improvement(imp, project)
    assert result.passed is True
    assert result.applied is False


def test_validate_no_file_reference(project):
    failure = Failure(
        dimension=Dimension.PERFORMANCE,
        category="trailing_whitespace",
        severity="low",
        description="x",
        evidence={},
    )
    imp = quality._build_improvement(failure)
    result = quality.validate_improvement(imp, project)
    assert result.passed is False


def test_validate_file_missing(project):
    imp = quality._build_improvement(_failure("trailing_whitespace", file="src/ghost.py"))
    result = quality.validate_improvement(imp, project)
    assert result.passed is False
    assert "does not exist" in result.notes


def test_validate_dry_run(project):
    _write(project, "src/a.py", "x = 1   \n")
    imp = quality._build_improvement(_failure("trailing_whitespace", file="src/a.py"))
    result = quality.validate_improvement(imp, project, apply=False)
    assert result.passed is True
    assert result.applied is False
    assert "Dry-run" in result.notes


def test_validate_apply_resolves(project):
    _write(project, "src/a.py", "x = 1   \n")
    imp = quality._build_improvement(_failure("trailing_whitespace", file="src/a.py"))
    result = quality.validate_improvement(imp, project, apply=True)
    assert result.passed is True
    assert result.applied is True
    assert result.reverted is False


def test_validate_apply_no_change(project):
    # File is already clean: the fix reports no change.
    _write(project, "src/a.py", "x = 1\n")
    imp = quality._build_improvement(_failure("trailing_whitespace", file="src/a.py"))
    result = quality.validate_improvement(imp, project, apply=True)
    assert result.passed is False
    assert "no change" in result.notes


# ---------- run_quality_improvement ----------
def test_run_quality_improvement_dry_run(project):
    _write(
        project, "src/a.py", "def f():\n    for i in a:\n        for j in b:\n            pass\n"
    )
    result = quality.run_quality_improvement(project, apply=False)
    assert result["summary"]["total_failures"] >= 1
    assert result["validations"] == []


def test_run_quality_improvement_apply(project):
    _write(project, "src/a.py", "x = 1   \n")
    result = quality.run_quality_improvement(project, apply=True)
    assert result["summary"]["total_failures"] >= 1


def test_run_quality_improvement_clean(project):
    _write(project, "src/clean.py", "def f(a):\n    return a + 1\n")
    result = quality.run_quality_improvement(project, apply=False)
    assert result["summary"]["total_failures"] == 0


# ---------- main (CLI) ----------
def test_main_returns_zero_on_clean(monkeypatch, project, capsys):
    _write(project, "src/clean.py", "def f(a):\n    return a + 1\n")
    monkeypatch.setattr("sys.argv", ["quality", str(project)])
    code = quality.main()
    assert code == 0


def test_main_returns_one_on_failure(monkeypatch, project, capsys):
    _write(
        project, "src/a.py", "def f():\n    for i in a:\n        for j in b:\n            pass\n"
    )
    monkeypatch.setattr("sys.argv", ["quality", str(project)])
    code = quality.main()
    assert code == 1


def test_main_json_output(monkeypatch, project, capsys):
    _write(project, "src/clean.py", "def f(a):\n    return a + 1\n")
    monkeypatch.setattr("sys.argv", ["quality", str(project), "--json"])
    quality.main()
    out = capsys.readouterr().out
    data = json.loads(out)
    assert "summary" in data
