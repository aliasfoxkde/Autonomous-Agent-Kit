"""Unit tests for aak.gates: the deterministic check suite.

Covers the pure analysis functions (categorization, postmortem, loops, domain,
stack) and the file/git-backed gates (claims, hygiene, sections, tickets,
atomicity) against throwaway projects.
"""

import pytest

from aak import gates
from aak.core import Reject


# ---------- _deobfuscate ----------
def test_deobfuscate_strips_zero_width():
    assert gates._deobfuscate("to\u200bdo") == "todo"


def test_deobfuscate_maps_cyrillic_homoglyphs():
    # Cyrillic А (U+0410) maps to Latin A.
    assert gates._deobfuscate("\u0410BC") == "ABC"


def test_deobfuscate_strips_combining_marks():
    # e + combining acute -> e
    assert gates._deobfuscate("e\u0301") == "e"


# ---------- added_lines / claims / hygiene (git-backed) ----------
def _commit(root, name, content):
    import subprocess

    (root / name).write_text(content, encoding="utf-8")
    env = {
        "GIT_AUTHOR_NAME": "aak",
        "GIT_AUTHOR_EMAIL": "aak@localhost",
        "GIT_COMMITTER_NAME": "aak",
        "GIT_COMMITTER_EMAIL": "aak@localhost",
    }
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True, env=env)
    subprocess.run(
        ["git", "commit", "-qm", "x"], cwd=root, check=True, capture_output=True, env=env
    )


def test_added_lines_yields_added_content(git_project):
    _commit(git_project, "src/new.py", "line one\nline two\n")
    base = gates.git(git_project, "rev-parse", "HEAD~1").strip()
    added = list(gates.added_lines(git_project, base))
    assert ("src/new.py", "line one") in added
    assert ("src/new.py", "line two") in added


def test_claims_passes_on_clean_code(git_project):
    _commit(git_project, "src/clean.py", "def f():\n    return 1\n")
    base = gates.git(git_project, "rev-parse", "HEAD~1").strip()
    gates.claims(git_project, base)  # no raise


def test_claims_rejects_status_claim(git_project):
    _commit(git_project, "src/claim.py", "# production ready\n")
    base = gates.git(git_project, "rev-parse", "HEAD~1").strip()
    with pytest.raises(Reject, match="Unproven status claims"):
        gates.claims(git_project, base)


def test_hygiene_rejects_todo(git_project):
    _commit(git_project, "src/todo.py", "# TODO: fix this\n")
    base = gates.git(git_project, "rev-parse", "HEAD~1").strip()
    with pytest.raises(Reject, match="Forbidden text"):
        gates.hygiene(git_project, base)


def test_hygiene_rejects_suppression(git_project):
    _commit(git_project, "src/sup.py", "x = 1  # noqa\n")
    base = gates.git(git_project, "rev-parse", "HEAD~1").strip()
    with pytest.raises(Reject, match="Forbidden text"):
        gates.hygiene(git_project, base)


def test_hygiene_allows_docs(git_project):
    _commit(git_project, "docs/notes.md", "# TODO later\n")
    base = gates.git(git_project, "rev-parse", "HEAD~1").strip()
    gates.hygiene(git_project, base)  # docs are exempt


# ---------- text_of / sections ----------
def test_text_of_reads_file(project):
    (project / "docs" / "x.md").write_text("hello", encoding="utf-8")
    assert gates.text_of(project, "docs/x.md") == "hello"


def test_text_of_rejects_missing(project):
    with pytest.raises(Reject, match="missing or empty"):
        gates.text_of(project, "docs/ghost.md")


def test_text_of_rejects_empty(project):
    (project / "docs" / "empty.md").write_text("   \n", encoding="utf-8")
    with pytest.raises(Reject, match="missing or empty"):
        gates.text_of(project, "docs/empty.md")


def test_sections_finds_present_sections(project):
    (project / "docs" / "x.md").write_text("## Alpha\ncontent\n## Beta\nmore\n", encoding="utf-8")
    found = gates.sections(project, "docs/x.md", ["Alpha", "Beta"])
    assert found["Alpha"] == "content"
    assert found["Beta"] == "more"


def test_sections_rejects_missing_section(project):
    (project / "docs" / "x.md").write_text("## Alpha\ncontent\n", encoding="utf-8")
    with pytest.raises(Reject, match="non-empty"):
        gates.sections(project, "docs/x.md", ["Alpha", "Gamma"])


def test_sections_rejects_tbd(project):
    (project / "docs" / "x.md").write_text("## Alpha\nTBD\n", encoding="utf-8")
    with pytest.raises(Reject, match="TBD"):
        gates.sections(project, "docs/x.md", ["Alpha"])


# ---------- requirement_ids ----------
def _write_spec(project, body):
    (project / "docs").mkdir(parents=True, exist_ok=True)
    (project / "docs" / "spec.md").write_text(body, encoding="utf-8")


def test_requirement_ids_extracts(project):
    _write_spec(project, "- R-001: first\n  Accept: it works\n- R-002: second\n  Accept: ok\n")
    assert gates.requirement_ids(project) == ["R-001", "R-002"]


def test_requirement_ids_rejects_duplicate(project):
    _write_spec(project, "- R-001: a\n  Accept: x\n- R-001: b\n  Accept: y\n")
    with pytest.raises(Reject, match="unique requirements"):
        gates.requirement_ids(project)


def test_requirement_ids_rejects_missing_accept(project):
    _write_spec(project, "- R-001: a\n  no accept line\n")
    with pytest.raises(Reject, match="Accept"):
        gates.requirement_ids(project)


# ---------- atomicity_score ----------
def test_atomicity_score_small_ticket():
    t = {"files": ["a.py"], "requirements": ["R-001"], "goal": "do it", "complexity": "S"}
    # 1*2 + 1*2 + 2*0.2 + 1*1.5 = 2 + 2 + 0.4 + 1.5 = 5.9
    assert gates.atomicity_score(t) == pytest.approx(5.9)


def test_atomicity_score_grows_with_files():
    small = gates.atomicity_score(
        {"files": ["a.py"], "requirements": [], "goal": "", "complexity": "S"}
    )
    large = gates.atomicity_score(
        {"files": ["a.py", "b.py", "c.py"], "requirements": [], "goal": "", "complexity": "S"}
    )
    assert large > small


# ---------- categorize_rejection ----------
def test_categorize_atomicity():
    assert gates.categorize_rejection("atomicity score 20 exceeds 16") == "atomicity"


def test_categorize_scope():
    assert gates.categorize_rejection("may only change the named files") == "scope"


def test_categorize_claims():
    assert gates.categorize_rejection("Unproven status claims added") == "claims"


def test_categorize_unknown():
    assert gates.categorize_rejection("something else entirely") == "other"


# ---------- postmortem_analysis ----------
def test_postmortem_counts_rejections():
    events = [
        {"kind": "step_rejected", "step": "T-001-impl", "category": "scope"},
        {"kind": "step_rejected", "step": "T-001-impl", "category": "scope"},
        {"kind": "step_passed", "step": "T-001-test", "attempts": 1},
    ]
    result = gates.postmortem_analysis(events)
    assert result["total_rejections"] == 2
    assert result["top_category"] == "scope"


def test_postmortem_tracks_tickets():
    events = [
        {"kind": "ticket_done", "ticket": "T-001"},
        {"kind": "ticket_blocked", "ticket": "T-002"},
        {"kind": "ticket_split", "ticket": "T-003"},
    ]
    result = gates.postmortem_analysis(events)
    assert result["tickets"]["done"] == ["T-001"]
    assert result["tickets"]["blocked"] == ["T-002"]
    assert result["tickets"]["split"] == ["T-003"]


def test_postmortem_tracks_partial_deliveries():
    events = [{"kind": "partial_delivery", "ticket": "T-001", "missing": ["src/a.py"]}]
    result = gates.postmortem_analysis(events)
    assert result["scope_score"] == 1
    assert result["partial_deliveries"][0]["missing"] == ["src/a.py"]


def test_postmortem_empty():
    result = gates.postmortem_analysis([])
    assert result["total_rejections"] == 0
    assert result["top_category"] is None


# ---------- triage_summary / lessons / effectiveness ----------
def test_triage_summary_counts():
    events = [
        {"kind": "triage", "failure_type": "assertion"},
        {"kind": "triage", "failure_type": "assertion"},
        {"kind": "triage", "failure_type": "timeout"},
    ]
    assert gates.triage_summary(events) == {"assertion": 2, "timeout": 1}


def test_triage_lessons_threshold():
    events = [{"kind": "triage", "failure_type": "assertion"}] * 3
    lessons = gates.triage_lessons(events, threshold=2)
    assert len(lessons) == 1
    assert lessons[0]["category"] == "triage:assertion"


def test_triage_lessons_below_threshold():
    events = [{"kind": "triage", "failure_type": "assertion"}]
    assert gates.triage_lessons(events, threshold=2) == []


def test_triage_effectiveness_resolved():
    events = [
        {"kind": "triage", "failure_type": "assertion", "step": "T-001-impl"},
        {"kind": "step_passed", "step": "T-001-impl"},
    ]
    result = gates.triage_effectiveness(events)
    assert result["assertion"]["resolved"] == 1


def test_triage_effectiveness_ineffective():
    events = [
        {"kind": "triage", "failure_type": "assertion", "step": "T-001-impl"},
        {"kind": "step_rejected", "step": "T-001-impl"},
    ]
    result = gates.triage_effectiveness(events)
    assert result["assertion"]["ineffective"] == 1


# ---------- loop and spiral detection ----------
def test_detect_loops_finds_repeated_category():
    events = [
        {"kind": "step_rejected", "step": "T-001-impl", "category": "scope"},
        {"kind": "step_rejected", "step": "T-001-impl", "category": "scope"},
    ]
    loops = gates.detect_loops(events, threshold=2)
    assert ("T-001-impl", "scope", 2) in loops


def test_detect_loops_below_threshold():
    events = [{"kind": "step_rejected", "step": "T-001-impl", "category": "scope"}]
    assert gates.detect_loops(events, threshold=2) == []


def test_detect_spirals_finds_multi_step_failure():
    events = [
        {"kind": "step_rejected", "step": "T-001-impl"},
        {"kind": "step_rejected", "step": "T-001-test"},
        {"kind": "step_rejected", "step": "T-001-review"},
    ]
    spirals = gates.detect_spirals(events, threshold=3)
    assert any(prefix == "T-001" for prefix, _ in spirals)


def test_spiral_intervention_levels():
    assert "Decompose" in gates.spiral_intervention(1)
    assert "deep failure spiral" in gates.spiral_intervention(2)
    assert "critical failure spiral" in gates.spiral_intervention(3)


# ---------- success patterns ----------
def test_extract_success_patterns():
    events = [
        {"kind": "step_passed", "step": "T-001-impl", "skill": "code"},
        {"kind": "step_passed", "step": "T-001-test", "skill": "test"},
        {"kind": "step_passed", "step": "T-001-review", "skill": "review"},
    ]
    patterns = gates.extract_success_patterns(events)
    assert len(patterns) == 1
    assert patterns[0]["ticket"] == "T-001"
    assert patterns[0]["rejections"] == 0


def test_extract_success_patterns_ignores_noisy_tickets():
    events = [
        {"kind": "step_passed", "step": "T-001-impl", "skill": "code"},
        {"kind": "step_rejected", "step": "T-001-impl", "category": "scope"},
        {"kind": "step_rejected", "step": "T-001-impl", "category": "scope"},
        {"kind": "step_rejected", "step": "T-001-impl", "category": "scope"},
    ]
    assert gates.extract_success_patterns(events) == []


# ---------- domain detection ----------
def test_detect_domain_database():
    ticket = {
        "goal": "design the database schema",
        "requirements": ["sql query"],
        "files": ["db.py"],
    }
    assert gates.detect_domain(ticket) == "database"


def test_detect_domain_api():
    ticket = {
        "goal": "build a rest api endpoint",
        "requirements": ["http route"],
        "files": ["api.py"],
    }
    assert gates.detect_domain(ticket) == "api"


def test_detect_domain_none():
    assert gates.detect_domain({"goal": "do a thing", "requirements": [], "files": []}) is None


def test_domain_guidance_known_and_unknown():
    assert "schema" in gates.domain_guidance("database")
    assert gates.domain_guidance("nonexistent") == ""


# ---------- stack detection ----------
def test_detect_stack_python():
    ticket = {
        "goal": "write a python script for ml",
        "requirements": ["pandas"],
        "files": ["main.py"],
    }
    assert gates.detect_stack(ticket) == "python"


def test_detect_stack_rust():
    ticket = {
        "goal": "build a performance-critical rust binary",
        "requirements": [],
        "files": ["main.rs"],
    }
    assert gates.detect_stack(ticket) == "rust"


def test_detect_stack_none():
    assert gates.detect_stack({"goal": "do a thing", "requirements": [], "files": []}) is None


def test_stack_guidance_known_and_unknown():
    assert "Python" in gates.stack_guidance("python")
    assert gates.stack_guidance("nonexistent") == ""


# ---------- decision framework validation ----------
def test_validate_decision_framework_detects_stub():
    violations = gates.validate_decision_framework(None, {"tests": ["t"]}, "def f():\n    pass\n")
    assert any("stub" in v for v in violations)


def test_validate_decision_framework_detects_laziness():
    violations = gates.validate_decision_framework(None, {"tests": ["t"]}, "# etc.\n")
    assert any("laziness" in v for v in violations)


def test_validate_decision_framework_flags_no_tests():
    violations = gates.validate_decision_framework(None, {"tests": []}, "import os\n")
    assert any("No tests" in v for v in violations)


def test_enforce_decision_framework_raises():
    with pytest.raises(Reject, match="Decision framework violations"):
        gates.enforce_decision_framework(None, {"tests": []}, "def f():\n    pass\n")


def test_enforce_decision_framework_passes_clean():
    code = "import os\n\n\ndef f():\n    return os.getcwd()\n"
    gates.enforce_decision_framework(None, {"tests": ["t"]}, code)  # no raise


# ---------- only_changed ----------
def test_only_changed_passes():
    gates.only_changed(["src/a.py"], ["src/*.py"], "ticket")  # no raise


def test_only_changed_rejects_extra():
    with pytest.raises(Reject, match="may only change"):
        gates.only_changed(["src/a.py", "other/b.txt"], ["src/*.py"], "ticket")


# ---------- changed_source_files ----------
def test_changed_source_files_filters():
    changed = ["src/a.py", "docs/b.md", "src/c.ts", "data/d.json"]
    result = gates.changed_source_files(None, changed)
    assert "src/a.py" in result
    assert "src/c.ts" in result
    assert "data/d.json" in result
    assert "docs/b.md" not in result


# ---------- aegis availability (degrades gracefully) ----------
def test_aegis_scan_returns_list_when_absent_or_present(project):
    # Whatever aegis is on this machine, the call must return a list, never raise.
    result = gates.aegis_scan(project, ["src/a.py"])
    assert isinstance(result, list)


def test_aegis_scan_empty_paths(project):
    assert gates.aegis_scan(project, []) == []
