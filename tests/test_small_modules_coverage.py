"""Coverage tests for small adapter modules: model3d, decision, climb, triage,
accelerator, sandbox, vision, cli, knowledge, resources, scheduler.

Targets the specific uncovered lines identified in the coverage report.
"""

import struct
import subprocess
import types
import zlib

from aak import (
    accelerator,
    climb,
    decision,
    knowledge,
    model3d,
    resources,
    sandbox,
    scheduler,
    triage,
    vision,
)

# ---------- model3d ----------


def test_model3d_run_sculta_timeout(monkeypatch):
    """_run_sculta returns (124, '', 'TIMEOUT') on TimeoutExpired."""
    monkeypatch.setattr(model3d, "model3d_available", lambda: True)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="npx", timeout=1)

    monkeypatch.setattr(model3d.subprocess, "run", boom)
    result = model3d._run_sculta(["eval"])
    assert result == (124, "", "TIMEOUT")


def test_model3d_run_sculta_oserror(monkeypatch):
    """_run_sculta returns (127, '', str(e)) on OSError."""
    monkeypatch.setattr(model3d, "model3d_available", lambda: True)

    def boom(*a, **k):
        raise OSError("exec failed")

    monkeypatch.setattr(model3d.subprocess, "run", boom)
    result = model3d._run_sculta(["eval"])
    assert result[0] == 127
    assert "exec failed" in result[2]


def test_model3d_eval_script_with_render_path(monkeypatch, tmp_path):
    """eval_script with render_path creates the render directory."""
    monkeypatch.setattr(model3d, "model3d_available", lambda: True)

    class R:
        returncode = 0
        stdout = "ok"
        stderr = ""

    monkeypatch.setattr(model3d.subprocess, "run", lambda *a, **k: R())
    out = tmp_path / "model.glb"
    render = tmp_path / "preview.png"
    render.write_bytes(b"\x89PNG")
    result = model3d.eval_script("cube()", out, render_path=render)
    assert result is not None
    assert result["ok"] is True
    assert result["render_path"] is not None


def test_model3d_render_preview_not_ok(monkeypatch, tmp_path):
    """render_preview returns None when eval_script result is not ok."""
    monkeypatch.setattr(model3d, "model3d_available", lambda: True)

    class R:
        returncode = 1
        stdout = ""
        stderr = "error"

    monkeypatch.setattr(model3d.subprocess, "run", lambda *a, **k: R())
    png = tmp_path / "preview.png"
    result = model3d.render_preview("cube()", png)
    assert result is None


def test_model3d_lint_script_unavailable(monkeypatch):
    """lint_script returns None when sculta is unavailable."""
    monkeypatch.setattr(model3d, "model3d_available", lambda: False)
    assert model3d.lint_script("cube()") is None


# ---------- decision ----------


def test_decision_structure_first_impl_before_structure_definition():
    """validate_structure_first flags implementation before structure definition (line 278-279)."""
    # Structure first, then implementation, then another class/def triggers the violation.
    code = "class Foo:\n    pass\n\nx = compute()\n\nclass Bar:\n    pass\n"
    violations = decision.validate_structure_first({"id": "T-001"}, code)
    assert any("implementation before structure definition" in v for v in violations)


def test_decision_apply_framework_decomposition():
    """apply_decision_framework includes decomposition guidance for complex tickets."""
    ticket = {
        "id": "T-001",
        "goal": "Build a complete system with many features and requirements",
        "files": ["a.py", "b.py", "c.py", "d.py", "e.py"],
        "requirements": ["R-001", "R-002", "R-003", "R-004", "R-005"],
        "complexity": "L",
        "depends": ["T-002", "T-003"],
    }
    guidance = decision.apply_decision_framework(ticket, "import os\n")
    assert "decomposition" in guidance


def test_decision_apply_framework_stub_guidance():
    """apply_decision_framework includes stub guidance when stubs detected."""
    ticket = {"id": "T-001", "goal": "Test", "files": ["a.py"], "tests": ["t.py"]}
    code = "def f():\n    pass\n"
    guidance = decision.apply_decision_framework(ticket, code)
    assert "stubs" in guidance


def test_decision_apply_framework_laziness_guidance():
    """apply_decision_framework includes laziness guidance when laziness detected."""
    ticket = {"id": "T-001", "goal": "Test", "files": ["a.py"], "tests": ["t.py"]}
    code = "def f():\n    # etc.\n    return 1\n"
    guidance = decision.apply_decision_framework(ticket, code)
    assert "laziness" in guidance


def test_decision_apply_framework_first_principles():
    """apply_decision_framework includes first_principles guidance when violations found."""
    ticket = {"id": "T-001", "goal": "Test", "files": ["a.py"], "tests": []}
    code = "x = 1\n"
    guidance = decision.apply_decision_framework(ticket, code)
    assert "first_principles" in guidance


# ---------- climb ----------


def test_climb_detect_gaps_excluded_dir(tmp_path):
    """detect_gaps skips files in excluded directories (line 434)."""
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "TODO.md").write_text("TODO: fix\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "plan.md").write_text("# Plan\n\nAll done.\n", encoding="utf-8")
    gaps = climb.detect_gaps(tmp_path)
    assert gaps == []


def test_climb_detect_gaps_oserror_continue(tmp_path, monkeypatch):
    """detect_gaps continues on OSError when reading a file (line 441-442)."""
    (tmp_path / "docs").mkdir()
    bad_file = tmp_path / "docs" / "bad.md"
    bad_file.write_text("# Test\n", encoding="utf-8")

    original_read = type(bad_file).read_text

    def mock_read_text(self, *a, **k):
        if "bad" in str(self):
            raise OSError("permission denied")
        return original_read(self, *a, **k)

    monkeypatch.setattr(type(bad_file), "read_text", mock_read_text)
    # Should not raise; should continue past the bad file.
    gaps = climb.detect_gaps(tmp_path)
    assert isinstance(gaps, list)


def test_climb_record_success_patterns_and_lessons(tmp_path, state_home, monkeypatch):
    """climb records success patterns and lessons to knowledge base (lines 640-648)."""
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    (proj / "aak.py").write_text("print('hello')\n", encoding="utf-8")

    # Mock measure_quality to return improving scores so moves are accepted.
    call_count = [0]

    def mock_measure(root):
        call_count[0] += 1
        if call_count[0] == 1:
            return {
                "scores": {"tests": 0.5, "lint": 0.5, "types": 0.5, "security": 0.5, "docs": 0.5},
                "total": 0.5,
                "language": "python",
            }
        return {
            "scores": {"tests": 0.6, "lint": 0.6, "types": 0.6, "security": 0.6, "docs": 0.6},
            "total": 0.6,
            "language": "python",
        }

    monkeypatch.setattr(climb, "measure_quality", mock_measure)
    result = climb.climb(proj, max_iterations=2, dry_run=True)
    # The knowledge base should have been written to (success patterns or lessons).
    # We just verify the climb completed without error.
    assert "best" in result


# ---------- triage ----------


def test_triage_diagnose_assertion_with_expected_actual():
    """diagnose_failure with assertion that has expected/actual (line 166)."""
    output = "FAILED test_foo - AssertionError: Expected 5 but got 3"
    diagnosis = triage.diagnose_failure(output)
    assert diagnosis.suggested_fix is not None
    assert "Expected" in diagnosis.suggested_fix or "got" in diagnosis.suggested_fix


def test_triage_diagnose_exception_with_file_line():
    """diagnose_failure with exception that has file_path and line_number (line 173)."""
    output = 'FAILED test_foo - RuntimeError: error\n  File "src/app.py", line 42, in test_foo'
    diagnosis = triage.diagnose_failure(output)
    assert diagnosis.suggested_fix is not None


def test_triage_diagnose_syntax_with_file_line():
    """diagnose_failure with syntax error that has file_path and line_number (line 190)."""
    output = 'FAILED test_foo - SyntaxError: invalid syntax\n  File "src/app.py", line 10'
    diagnosis = triage.diagnose_failure(output)
    assert diagnosis.suggested_fix is not None


def test_triage_hypothesis_import_validation():
    """generate_fix_hypothesis for IMPORT type sets validation command (lines 285-286)."""
    diagnosis = triage.FailureDiagnosis(
        failure_type=triage.FailureType.IMPORT,
        test_name="test_foo",
        likely_cause="Missing dependency",
        suggested_fix="Install it",
    )
    hypothesis = triage.generate_fix_hypothesis(diagnosis)
    assert hypothesis.validation_command == "Try importing the module"
    assert hypothesis.expected_outcome == "Import succeeds"


def test_triage_hypothesis_syntax_validation():
    """generate_fix_hypothesis for SYNTAX type sets validation command."""
    diagnosis = triage.FailureDiagnosis(
        failure_type=triage.FailureType.SYNTAX,
        test_name="test_foo",
        likely_cause="Syntax error",
        suggested_fix="Fix it",
    )
    hypothesis = triage.generate_fix_hypothesis(diagnosis)
    assert hypothesis.validation_command == "Check syntax with python -m py_compile"


# ---------- accelerator ----------


def test_accelerator_call_json_fn_none(monkeypatch):
    """_call_json returns None when the function is not found on the lib (line 46)."""
    lib = types.SimpleNamespace()
    lib.aak_accelerator_free = lambda raw: None
    # Don't set the function that _call_json looks for.
    monkeypatch.setattr(accelerator, "_LIB", lib)
    assert accelerator._call_json("aak_nonexistent_fn", b"x", 1) is None


def test_accelerator_call_bool_lib_none(monkeypatch):
    """_call_bool returns None when _LIB is None (line 59)."""
    monkeypatch.setattr(accelerator, "_LIB", None)
    assert accelerator._call_bool("aak_detect_apology", "x") is None


# ---------- sandbox ----------


def test_sandbox_run_sandboxed_timeout(monkeypatch, tmp_path):
    """run_sandboxed returns (124, 'TIMEOUT...') on TimeoutExpired (lines 109-110)."""
    monkeypatch.setattr(sandbox, "sandbox_available", lambda: True)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="bwrap", timeout=1)

    monkeypatch.setattr(sandbox.subprocess, "run", boom)
    code, out = sandbox.run_sandboxed(["echo"], tmp_path, timeout=1)
    assert code == 124
    assert "TIMEOUT" in out


def test_sandbox_run_sandboxed_oserror(monkeypatch, tmp_path):
    """run_sandboxed returns (127, str(e)) on OSError (lines 111-112)."""
    monkeypatch.setattr(sandbox, "sandbox_available", lambda: True)

    def boom(*a, **k):
        raise OSError("exec failed")

    monkeypatch.setattr(sandbox.subprocess, "run", boom)
    code, out = sandbox.run_sandboxed(["echo"], tmp_path)
    assert code == 127
    assert "exec failed" in out


# ---------- vision ----------


def test_vision_image_size_jpeg_skip_markers(tmp_path):
    """image_size skips JPEG markers D8, 01, D0-D7 (lines 54-55)."""
    # Build a minimal JPEG-like structure with skip markers before SOF.
    # FFD8 (SOI), FFD7 (RST7 - skip), FFC0 (SOF0 - has dimensions)
    data = b"\xff\xd8"  # SOI
    data += b"\xff\xd7"  # RST7 marker (should be skipped)
    data += b"\xff\xc0"  # SOF0 marker
    data += struct.pack(">H", 17)  # length
    data += b"\x08"  # precision
    data += struct.pack(">HH", 100, 200)  # height, width
    data += b"\x00"  # trailing byte so the loop condition i < len(data) - 9 holds at SOF0
    p = tmp_path / "test.jpg"
    p.write_bytes(data)
    result = vision.image_size(p)
    # image_size returns (width, height); SOF packs height=100, width=200.
    assert result == (200, 100)


def test_vision_dominant_colors_oserror(tmp_path, monkeypatch):
    """dominant_colors returns [] on OSError (line 113)."""
    p = tmp_path / "img.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)

    def boom(*a, **k):
        raise OSError("read failed")

    monkeypatch.setattr(type(p), "read_bytes", boom)
    assert vision.dominant_colors(p) == []


def test_vision_dominant_colors_zlib_error(tmp_path):
    """dominant_colors returns [] on zlib.error (line 136)."""

    # Build a PNG with invalid IDAT data (not valid zlib).
    def chunk(ctype, data):
        return (
            struct.pack(">I", len(data))
            + ctype
            + data
            + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", 10, 10, 8, 2, 0, 0, 0)
    # Invalid zlib data in IDAT.
    bad_idat = b"\xff" * 50
    png_data = (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", bad_idat) + chunk(b"IEND", b"")
    )
    p = tmp_path / "bad.png"
    p.write_bytes(png_data)
    assert vision.dominant_colors(p) == []


# ---------- knowledge ----------


def test_knowledge_malformed_line_skip(tmp_path, state_home):
    """get_lessons_for_project skips malformed JSON lines (lines 67-68)."""
    # Write a knowledge.jsonl with one valid and one malformed line.
    knowledge.add_knowledge(
        kind="lesson",
        category="test-fail",
        instruction="Write tests",
        evidence="14 rejections",
        project="MyProject",
    )
    # Append a malformed line.
    kpath = state_home / "knowledge.jsonl"
    with kpath.open("a", encoding="utf-8") as f:
        f.write("not valid json\n")
    lessons = knowledge.get_lessons_for_project(__import__("pathlib").Path("/path/to/MyProject"))
    # Should have 1 valid lesson, malformed line skipped.
    assert len(lessons) == 1


def test_knowledge_occurrences_relevance(tmp_path, state_home):
    """get_lessons_for_project includes lessons with occurrences >= 3 (line 129)."""
    # Add a lesson from a different project 3 times to trigger high occurrence.
    for i in range(3):
        knowledge.add_knowledge(
            kind="lesson",
            category="io-thrash",
            instruction="Stop thrashing",
            evidence="repeated",
            project=f"Project{i}",
        )
    lessons = knowledge.get_lessons_for_project(__import__("pathlib").Path("/path/to/MyProject"))
    assert len(lessons) == 1


# ---------- resources ----------


def test_resources_read_oserror(tmp_path, monkeypatch):
    """_read returns None on OSError (lines 42-43)."""
    p = tmp_path / "nonexistent"

    def boom(*a, **k):
        raise OSError("no such file")

    monkeypatch.setattr("builtins.open", boom)
    assert resources._read(p) is None


# ---------- scheduler ----------


def test_scheduler_wave_group_limit_break():
    """schedule_wave breaks when wave reaches the limit (line 155)."""
    # Create many tickets in different groups to exceed the limit.
    tickets = [
        {
            "id": f"T-{i:03d}",
            "phase": 1,
            "priority": "P2",
            "depends": [],
            "files": [f"f{i}.py"],
            "complexity": "S",
        }
        for i in range(10)
    ]
    cfg = {"enforcement": {"parallel": True, "max_parallel_workers": 2}}
    wave, _groups = scheduler.schedule_wave(tickets, done=set(), cfg=cfg, capacity=2)
    # Wave should be limited to 2 (the capacity).
    assert len(wave) <= 2
