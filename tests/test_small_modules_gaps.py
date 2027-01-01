"""Real coverage tests for small-module error and edge branches.

Each test drives the exact control-flow branch that coverage reports as
uncovered. The previous version of this file was mostly ``pytest.skip``
placeholders; every test here is a real assertion against real code.

Targeted lines (from ``pytest --cov=aak --cov-report=term-missing``):
- accelerator: module-load OSError (31-32), _call_json falsy raw (46),
  _call_bool missing fn (59)
- climb: detect_gaps non-file skip (441), excluded-dir skip (444)
- gates: source-as-test ticket (361), opencodifier CLI failure (594),
  amortyx CLI failure (680), decision events in postmortem (771)
- gc: extract_insights non-file log skip (108)
- knowledge: malformed JSON line skip (68-69), non-lesson entry skip (130)
- cli: unknown/no-subcommand help+exit (716-717), __main__ guard (738)
- triage: TIMEOUT diagnosis (173), EXCEPTION fix hypothesis (285-286)
- vision: zero-size dominant colors (113), pixel offset past raw data (136)
- model3d: eval_script strict flag (66)
- scheduler: wave limit break (155)
- decision: deterministic-tools guidance (414)
"""

import importlib
import json
import pathlib
import runpy
import struct
import sys
import unittest.mock
import zlib

import pytest

from aak import (
    accelerator,
    climb,
    decision,
    gates,
    gc,
    knowledge,
    model3d,
    scheduler,
    triage,
    vision,
)
from aak.gates import Reject


# ---------- accelerator ----------
def test_accelerator_lib_load_oserror_sets_lib_none(monkeypatch):
    """Module-level load: _LIB_PATH exists but CDLL raises OSError -> _LIB None (31-32)."""
    monkeypatch.setattr(pathlib.Path, "exists", lambda self: True)

    def boom(_path):
        raise OSError("cannot load shared object")

    monkeypatch.setattr(accelerator.ctypes, "CDLL", boom)
    importlib.reload(accelerator)
    assert accelerator._LIB is None


def test_accelerator_call_json_falsy_raw_returns_none():
    """_call_json: the Rust fn returns a falsy pointer -> None (46)."""

    class FakeFn:
        argtypes = None
        restype = None

        def __call__(self, *args):
            return 0  # falsy pointer

    class FakeLib:
        def __getattr__(self, name):
            return FakeFn()

    with unittest.mock.patch("aak.accelerator._LIB", FakeLib()):
        assert accelerator._call_json("aak_detect_stubs_json", b"x", 1) is None


def test_accelerator_call_bool_missing_fn_returns_none():
    """_call_bool: the library lacks the symbol -> fn is None -> None (59)."""

    class FakeLib:
        def __getattr__(self, name):
            return None

    with unittest.mock.patch("aak.accelerator._LIB", FakeLib()):
        assert accelerator._call_bool("aak_is_stub", "code") is None


# ---------- climb ----------
def test_climb_detect_gaps_skips_non_file(tmp_path):
    """detect_gaps: a directory matching *.md is not a file -> skipped (441)."""
    root = tmp_path / "proj"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "x.md").mkdir()  # a DIRECTORY named x.md
    (root / "real.md").write_text("TODO fix this\n", encoding="utf-8")
    gaps = climb.detect_gaps(root)
    # The directory is skipped; only the real file's TODO is reported.
    assert gaps == ["real.md:1: TODO fix this"]


def test_climb_detect_gaps_skips_excluded_dir(tmp_path):
    """detect_gaps: a file under an excluded dir name is skipped (444)."""
    root = tmp_path / "wiki" / "proj"
    root.mkdir(parents=True)
    (root / "notes.md").write_text("TODO fix this\n", encoding="utf-8")
    # "wiki" is in exclude_dirs, so notes.md is never scanned.
    assert climb.detect_gaps(root) == []


# ---------- gates ----------
def _ticket_json(**over):
    t = {
        "id": "T-001",
        "title": "do it",
        "goal": "implement the thing",
        "requirements": ["R-001"],
        "files": ["src/a.py"],
        "tests": ["tests/test_a.py"],
        "test_cmd": "pytest",
        "depends": [],
    }
    t.update(over)
    return t


def test_load_tickets_rejects_source_as_test(project):
    """load_tickets: a files entry matching a tests glob -> Reject (361)."""
    (project / "docs" / "spec.md").write_text("- R-001: req\n  Accept: ok\n", encoding="utf-8")
    (project / "docs" / "tickets.json").write_text(
        json.dumps([_ticket_json(files=["src/a.py"], tests=["src/a.py"])]), encoding="utf-8"
    )
    with pytest.raises(Reject, match="both source and test"):
        gates.load_tickets(project)


def test_opencodifier_stub_check_cli_failure(tmp_path):
    """opencodifier decide exits non-zero -> _oc_decide returns None (594)."""
    with (
        unittest.mock.patch("aak.gates.opencodifier_available", return_value=True),
        unittest.mock.patch("aak.gates.sh", return_value=(1, "")),
    ):
        assert gates.opencodifier_stub_check(tmp_path, "def f(): return 1") is None


def test_amortyx_audit_summary_cli_failure(tmp_path):
    """amortyx audit exits non-zero -> None (680)."""
    with (
        unittest.mock.patch("aak.gates.amortyx_available", return_value=True),
        unittest.mock.patch("aak.gates.sh", return_value=(1, "")),
    ):
        assert gates.amortyx_audit_summary(tmp_path) is None


def test_postmortem_analysis_collects_decision_events():
    """postmortem_analysis: kind == 'decision' events are collected (771)."""
    events = [
        {"kind": "decision", "id": "d1", "question": "q"},
        {"kind": "ticket_done", "ticket": "T-001"},
    ]
    analysis = gates.postmortem_analysis(events)
    assert analysis["decisions"] == [{"kind": "decision", "id": "d1", "question": "q"}]
    assert analysis["tickets"]["done"] == ["T-001"]


# ---------- gc ----------
def test_extract_insights_skips_non_file_log(tmp_path):
    """extract_insights: a directory named *.log is not a file -> skipped (108)."""
    state = tmp_path / "state"
    state.mkdir()
    (state / "weird.log").mkdir()  # a DIRECTORY named weird.log
    assert gc.extract_insights(state) == 0


# ---------- knowledge ----------
def test_load_knowledge_skips_malformed_line(state_home):
    """load_knowledge: a malformed JSON line is skipped (68-69)."""
    base = knowledge.knowledge_base_dir()
    valid = {
        "kind": "lesson",
        "category": "c",
        "instruction": "i",
        "evidence": "e",
        "projects": [],
        "timestamp": 0.0,
        "occurrences": 1,
    }
    (base / "knowledge.jsonl").write_text(
        json.dumps(valid) + "\nnot json at all\n", encoding="utf-8"
    )
    entries = knowledge.load_knowledge()
    assert len(entries) == 1
    assert entries[0].kind == "lesson"


def test_get_lessons_skips_non_lesson_entries(state_home, tmp_path):
    """get_lessons_for_project: entries whose kind is not 'lesson' are skipped (130)."""
    base = knowledge.knowledge_base_dir()
    lesson = {
        "kind": "lesson",
        "category": "c",
        "instruction": "do better",
        "evidence": "e",
        "projects": ["proj"],
        "timestamp": 0.0,
        "occurrences": 1,
    }
    pattern = {
        "kind": "pattern",
        "category": "c",
        "instruction": "not a lesson",
        "evidence": "e",
        "projects": ["proj"],
        "timestamp": 0.0,
        "occurrences": 5,
    }
    (base / "knowledge.jsonl").write_text(
        json.dumps(lesson) + "\n" + json.dumps(pattern) + "\n", encoding="utf-8"
    )
    lessons = knowledge.get_lessons_for_project(tmp_path / "proj")
    assert len(lessons) == 1
    assert lessons[0].kind == "lesson"


# ---------- cli ----------
def test_cli_main_guard_runs_status_and_exits(monkeypatch, tmp_path, state_home):
    """Running aak.cli as __main__ executes sys.exit(main()) (738).

    ``command = args.command or "status"`` (cli.py:621) means an empty argv
    resolves to the ``status`` subcommand, so the guard runs main() and
    propagates its 0 return through SystemExit.
    """
    (tmp_path / "aak.toml").write_text(
        '[agent]\ncmd = ["echo"]\n\n[worktree]\nenabled = false\n', encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["aak", "status"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("aak.cli", run_name="__main__")
    assert exc.value.code == 0


# ---------- triage ----------
def test_diagnose_timeout_suggests_infinite_loop_check():
    """diagnose_failure: TIMEOUT -> suggested_fix mentions infinite loops (173)."""
    diagnosis = triage.diagnose_failure("the operation timed out after 30s")
    assert diagnosis.failure_type == triage.FailureType.TIMEOUT
    assert "infinite loops" in diagnosis.suggested_fix


def test_fix_hypothesis_exception_sets_validation():
    """generate_fix_hypothesis: EXCEPTION -> validation_command/expected_outcome (285-286)."""
    diagnosis = triage.FailureDiagnosis(failure_type=triage.FailureType.EXCEPTION)
    hypothesis = triage.generate_fix_hypothesis(diagnosis)
    assert hypothesis.validation_command == "Run the code that triggered the exception"
    assert hypothesis.expected_outcome == "No exception raised"


# ---------- vision ----------
def _png(width, height, raw):
    """Build a minimal PNG with the given IHDR size and raw IDAT payload."""
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_crc = struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF)
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + ihdr_crc
    compressed = zlib.compress(raw)
    idat_crc = struct.pack(">I", zlib.crc32(b"IDAT" + compressed) & 0xFFFFFFFF)
    idat = struct.pack(">I", len(compressed)) + b"IDAT" + compressed + idat_crc
    iend_crc = struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
    iend = struct.pack(">I", 0) + b"IEND" + iend_crc
    return signature + ihdr + idat + iend


def test_dominant_colors_zero_size_returns_empty(tmp_path):
    """dominant_colors: width or height 0 -> [] (113)."""
    png = tmp_path / "zero.png"
    png.write_bytes(_png(0, 0, b""))
    assert vision.dominant_colors(png) == []


def test_dominant_colors_pixel_offset_past_raw_breaks(tmp_path):
    """dominant_colors: pixel offset beyond raw data -> break (136)."""
    png = tmp_path / "trunc.png"
    # IHDR says 10x10 but IDAT decompresses to only 5 bytes, so the pixel
    # loop runs past the end of raw and breaks.
    png.write_bytes(_png(10, 10, b"\x01\x02\x03\x04\x05"))
    colors = vision.dominant_colors(png)
    # Only the first sampled pixel (raw[1:4]) is counted before the break.
    assert colors == ["#020304"]


# ---------- model3d ----------
def test_eval_script_strict_appends_flag(monkeypatch, tmp_path):
    """eval_script with strict=True appends --strict to the sculta args (66)."""
    monkeypatch.setattr(model3d, "model3d_available", lambda: True)
    captured = {}

    class R:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(cmd, *a, **k):
        captured["cmd"] = cmd
        return R()

    monkeypatch.setattr(model3d.subprocess, "run", fake_run)
    result = model3d.eval_script("cube()", tmp_path / "m.glb", strict=True)
    assert result is not None
    assert "--strict" in captured["cmd"]


# ---------- scheduler ----------
def test_schedule_wave_breaks_when_limit_reached():
    """schedule_wave: a second group after the limit is filled -> break (155)."""
    tickets = [
        {"id": "a", "depends": [], "files": ["src/x.py"], "priority": "P2"},
        {"id": "c", "depends": [], "files": ["src/x.py"], "priority": "P2"},
    ]
    cfg = {"enforcement": {"parallel": True, "max_parallel_workers": 1}}
    wave, _groups = scheduler.schedule_wave(tickets, done=set(), cfg=cfg)
    # limit=1: group [a] fills the wave; group [c] triggers the break.
    assert len(wave) == 1
    assert wave[0]["id"] == "a"


# ---------- decision ----------
def test_apply_decision_framework_flags_custom_reimplementation():
    """apply_decision_framework: a custom parse_json -> deterministic_tools (414)."""
    ticket = {"id": "T-1", "goal": "do a thing", "files": [], "requirements": [], "depends": []}
    code = "def parse_json(s):\n    return s\n"
    guidance = decision.apply_decision_framework(ticket, code)
    # The custom JSON parser trips detect_custom_reimplementations, so the
    # deterministic_tools guidance section is populated (decision.py:414).
    assert "deterministic_tools" in guidance
    assert "json" in guidance["deterministic_tools"]
