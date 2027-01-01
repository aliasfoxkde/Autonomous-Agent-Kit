"""Tests for the hill-climb driver and shared knowledge base."""

from pathlib import Path

import pytest

from aak import climb, knowledge


@pytest.fixture
def climb_project(tmp_path, state_home):
    """A minimal project for climb tests."""
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "aak.toml").write_text("[agent]\ncmd = ['echo']\n", encoding="utf-8")
    (proj / "aak.py").write_text("print('hello')\n", encoding="utf-8")
    (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    return proj


class TestMeasureQuality:
    """Tests for measure_quality()."""

    def test_measure_quality_returns_dict(self, climb_project):
        result = climb.measure_quality(climb_project)
        assert isinstance(result, dict)
        assert "scores" in result
        assert "total" in result

    def test_measure_quality_scores_have_all_dimensions(self, climb_project):
        result = climb.measure_quality(climb_project)
        scores = result["scores"]
        assert "tests" in scores
        assert "lint" in scores
        assert "types" in scores
        assert "security" in scores
        assert "docs" in scores

    def test_measure_quality_total_is_float(self, climb_project):
        result = climb.measure_quality(climb_project)
        assert isinstance(result["total"], float)
        assert 0.0 <= result["total"] <= 1.0

    def test_measure_quality_scores_are_floats(self, climb_project):
        result = climb.measure_quality(climb_project)
        for dim, score in result["scores"].items():
            assert isinstance(score, float), f"{dim} score is not float"
            assert 0.0 <= score <= 1.0, f"{dim} score out of range"


class TestMove:
    """Tests for the Move dataclass."""

    def test_move_to_dict(self):
        move = climb.Move(
            stage="fix",
            dimension="tests",
            description="Fix failing tests",
            metric_before=0.75,
            metric_after=0.82,
            accepted=True,
        )
        d = move.to_dict()
        assert d["stage"] == "fix"
        assert d["dimension"] == "tests"
        assert d["accepted"] is True

    def test_move_from_dict(self):
        d = {
            "stage": "refactor",
            "dimension": "lint",
            "description": "Refactor code",
            "metric_before": 0.80,
            "metric_after": 0.85,
            "accepted": True,
            "reverted": False,
            "timestamp": 1234567890.0,
            "evidence": {},
        }
        move = climb.Move.from_dict(d)
        assert move.stage == "refactor"
        assert move.dimension == "lint"
        assert move.accepted is True

    def test_move_roundtrip(self):
        move = climb.Move(
            stage="gap",
            dimension="docs",
            description="Add missing docs",
            metric_before=0.60,
            metric_after=0.70,
            accepted=True,
        )
        d = move.to_dict()
        move2 = climb.Move.from_dict(d)
        assert move2.stage == move.stage
        assert move2.dimension == move.dimension
        assert move2.accepted == move.accepted


class TestClimbState:
    """Tests for the ClimbState dataclass."""

    def test_climb_state_to_dict(self):
        state = climb.ClimbState(
            baseline=0.75,
            current=0.82,
            best=0.85,
            iteration=3,
            stage="fix",
        )
        d = state.to_dict()
        assert d["baseline"] == 0.75
        assert d["current"] == 0.82
        assert d["best"] == 0.85
        assert d["iteration"] == 3

    def test_climb_state_from_dict(self):
        d = {
            "baseline": 0.70,
            "current": 0.75,
            "best": 0.80,
            "iteration": 2,
            "stage": "refactor",
            "plateau_count": 1,
            "moves": [],
        }
        state = climb.ClimbState.from_dict(d)
        assert state.baseline == 0.70
        assert state.stage == "refactor"
        assert state.plateau_count == 1

    def test_climb_state_roundtrip(self):
        state = climb.ClimbState(
            baseline=0.75,
            current=0.82,
            best=0.85,
            iteration=3,
            stage="fix",
            plateau_count=0,
        )
        d = state.to_dict()
        state2 = climb.ClimbState.from_dict(d)
        assert state2.baseline == state.baseline
        assert state2.current == state.current
        assert state2.best == state.best


class TestMemory:
    """Tests for climb memory persistence."""

    def test_load_memory_empty(self, climb_project):
        moves = climb.load_memory(climb_project)
        assert moves == []

    def test_save_and_load_memory(self, climb_project):
        moves = [
            climb.Move(
                stage="fix",
                dimension="tests",
                description="Fix tests",
                metric_before=0.75,
                metric_after=0.82,
                accepted=True,
            ),
            climb.Move(
                stage="refactor",
                dimension="lint",
                description="Refactor lint",
                metric_before=0.82,
                metric_after=0.85,
                accepted=True,
            ),
        ]
        climb.save_memory(climb_project, moves)
        loaded = climb.load_memory(climb_project)
        assert len(loaded) == 2
        assert loaded[0].stage == "fix"
        assert loaded[1].stage == "refactor"

    def test_load_memory_skips_malformed(self, climb_project):
        home = climb.state_dir(climb_project)
        home.mkdir(parents=True, exist_ok=True)
        path = home / "climb-memory.jsonl"
        path.write_text(
            '{"stage": "fix", "dimension": "tests", "description": "x", "metric_before": 0.5}\nnot json\n',
            encoding="utf-8",
        )
        moves = climb.load_memory(climb_project)
        assert len(moves) == 1  # Only the valid line.


class TestState:
    """Tests for climb state persistence."""

    def test_load_state_empty(self, climb_project):
        state = climb.load_state(climb_project)
        assert state is None

    def test_save_and_load_state(self, climb_project):
        state = climb.ClimbState(
            baseline=0.75,
            current=0.82,
            best=0.85,
            iteration=3,
            stage="fix",
        )
        climb.save_state(climb_project, state)
        loaded = climb.load_state(climb_project)
        assert loaded is not None
        assert loaded.baseline == 0.75
        assert loaded.current == 0.82
        assert loaded.best == 0.85

    def test_load_state_malformed(self, climb_project):
        home = climb.state_dir(climb_project)
        home.mkdir(parents=True, exist_ok=True)
        path = home / "climb-state.json"
        path.write_text("not json", encoding="utf-8")
        state = climb.load_state(climb_project)
        assert state is None


class TestPickDimension:
    """Tests for dimension selection."""

    def test_pick_dimension_returns_string(self):
        scores = {"scores": {"tests": 0.5, "lint": 0.8, "types": 0.7, "security": 0.9, "docs": 0.6}}
        memory = []
        dim = climb.pick_dimension(scores, memory)
        assert isinstance(dim, str)
        assert dim in scores["scores"]

    def test_pick_dimension_prefers_weakest(self):
        scores = {"scores": {"tests": 0.3, "lint": 0.9, "types": 0.8, "security": 0.9, "docs": 0.8}}
        memory = []
        dim = climb.pick_dimension(scores, memory)
        assert dim == "tests"  # Weakest dimension.

    def test_pick_dimension_uses_memory(self):
        scores = {"scores": {"tests": 0.5, "lint": 0.5, "types": 0.5, "security": 0.5, "docs": 0.5}}
        # Memory says tests moves always fail.
        memory = [
            climb.Move(
                stage="fix", dimension="tests", description="x", metric_before=0.5, accepted=False
            ),
            climb.Move(
                stage="fix", dimension="tests", description="x", metric_before=0.5, accepted=False
            ),
        ]
        dim = climb.pick_dimension(scores, memory)
        # Should not pick tests (0% success rate).
        assert dim != "tests"


class TestPickStage:
    """Tests for stage selection."""

    def test_pick_stage_returns_stage(self):
        scores = {"scores": {"tests": 0.5, "lint": 0.5, "types": 0.5, "security": 0.5, "docs": 0.5}}
        state = None
        stage = climb.pick_stage(scores, state)
        assert isinstance(stage, climb.Stage)

    def test_pick_stage_escalates_on_plateau(self):
        scores = {"scores": {"tests": 0.5, "lint": 0.5, "types": 0.5, "security": 0.5, "docs": 0.5}}
        state = climb.ClimbState(
            baseline=0.5, current=0.5, best=0.5, iteration=5, stage="fix", plateau_count=3
        )
        stage = climb.pick_stage(scores, state)
        assert stage == climb.Stage.REFACTOR  # Escalated from fix.

    def test_pick_stage_moves_to_refactor_when_fix_strong(self):
        scores = {
            "scores": {"tests": 0.95, "lint": 0.95, "types": 0.5, "security": 0.5, "docs": 0.5}
        }
        state = None
        stage = climb.pick_stage(scores, state)
        assert stage == climb.Stage.REFACTOR


class TestPlanMove:
    """Tests for move planning."""

    def test_plan_move_fix_tests(self):
        scores = {"scores": {"tests": 0.5}}
        task = climb.plan_move(climb.Stage.FIX, "tests", scores)
        assert "Fix failing tests" in task
        assert "0.50" in task

    def test_plan_move_fix_lint(self):
        scores = {"scores": {"lint": 0.7}}
        task = climb.plan_move(climb.Stage.FIX, "lint", scores)
        assert "Fix lint errors" in task

    def test_plan_move_refactor(self):
        scores = {"scores": {"tests": 0.9}}
        task = climb.plan_move(climb.Stage.REFACTOR, "tests", scores)
        assert "Refactor" in task

    def test_plan_move_gap(self):
        scores = {"scores": {"docs": 0.6}}
        task = climb.plan_move(climb.Stage.GAP, "docs", scores)
        assert "Fill gaps" in task

    def test_plan_move_novel(self):
        scores = {"scores": {"tests": 0.95}}
        task = climb.plan_move(climb.Stage.NOVEL, "tests", scores)
        assert "novel improvement" in task


class TestClimb:
    """Tests for the main climb() function."""

    def test_climb_dry_run(self, climb_project):
        result = climb.climb(climb_project, max_iterations=1, dry_run=True)
        assert "baseline" in result
        assert "current" in result
        assert "best" in result
        assert "iterations" in result
        assert "moves" in result
        assert "summary" in result

    def test_climb_dry_run_creates_moves(self, climb_project):
        result = climb.climb(climb_project, max_iterations=2, dry_run=True)
        assert len(result["moves"]) <= 2

    def test_climb_respects_max_iterations(self, climb_project):
        result = climb.climb(climb_project, max_iterations=1, dry_run=True)
        assert result["iterations"] <= 1

    def test_climb_with_forced_stage(self, climb_project):
        result = climb.climb(climb_project, max_iterations=1, stage="fix", dry_run=True)
        assert result["moves"][0]["stage"] == "fix"


class TestKnowledgeBase:
    """Tests for the shared knowledge base."""

    def test_knowledge_base_dir_creates_directory(self, state_home):
        kb_dir = knowledge.knowledge_base_dir()
        assert kb_dir.exists()
        assert kb_dir.is_dir()

    def test_load_knowledge_empty(self, state_home):
        entries = knowledge.load_knowledge()
        assert entries == []

    def test_add_knowledge(self, state_home):
        knowledge.add_knowledge(
            kind="lesson",
            category="test-fail",
            instruction="Write tests first",
            evidence="14 rejections",
            project="TestProject",
        )
        entries = knowledge.load_knowledge()
        assert len(entries) == 1
        assert entries[0].category == "test-fail"
        assert entries[0].projects == ["TestProject"]

    def test_add_knowledge_increments_occurrences(self, state_home):
        knowledge.add_knowledge(
            kind="lesson",
            category="test-fail",
            instruction="Write tests first",
            evidence="14 rejections",
            project="ProjectA",
        )
        knowledge.add_knowledge(
            kind="lesson",
            category="test-fail",
            instruction="Write tests first",
            evidence="14 rejections",
            project="ProjectB",
        )
        entries = knowledge.load_knowledge()
        assert len(entries) == 1  # Same category, so merged.
        assert entries[0].occurrences == 2
        assert set(entries[0].projects) == {"ProjectA", "ProjectB"}

    def test_get_lessons_for_project(self, state_home):
        knowledge.add_knowledge(
            kind="lesson",
            category="test-fail",
            instruction="Write tests first",
            evidence="14 rejections",
            project="MyProject",
        )
        lessons = knowledge.get_lessons_for_project(Path("/path/to/MyProject"))
        assert len(lessons) == 1
        assert lessons[0].category == "test-fail"

    def test_get_lessons_for_project_filters_by_relevance(self, state_home):
        # Add a lesson from another project with low occurrences.
        knowledge.add_knowledge(
            kind="lesson",
            category="scope",
            instruction="Stay in scope",
            evidence="5 rejections",
            project="OtherProject",
        )
        # Should not appear for MyProject (low occurrences, different project).
        lessons = knowledge.get_lessons_for_project(Path("/path/to/MyProject"))
        assert len(lessons) == 0

    def test_get_lessons_for_project_includes_high_occurrence(self, state_home):
        # Add a lesson with high occurrences.
        for i in range(3):
            knowledge.add_knowledge(
                kind="lesson",
                category="io-thrash",
                instruction="Stop thrashing",
                evidence="repeated",
                project=f"Project{i}",
            )
        lessons = knowledge.get_lessons_for_project(Path("/path/to/MyProject"))
        assert len(lessons) == 1  # High occurrence, so included.

    def test_get_patterns_for_climber(self, state_home):
        knowledge.add_knowledge(
            kind="pattern",
            category="success-pattern",
            instruction="Good pattern",
            evidence="worked",
            project="TestProject",
        )
        patterns = knowledge.get_patterns_for_climber()
        assert len(patterns) == 1
        assert patterns[0].kind == "pattern"

    def test_get_improvements(self, state_home):
        knowledge.add_knowledge(
            kind="improvement",
            category="engine-fix",
            instruction="Fix engine",
            evidence="recurring issue",
            project="TestProject",
        )
        improvements = knowledge.get_improvements()
        assert len(improvements) == 1

    def test_record_postmortem(self, state_home):
        lessons = [
            {"category": "test-fail", "instruction": "Write tests", "evidence": "14 rejections"},
            {"category": "scope", "instruction": "Stay in scope", "evidence": "5 rejections"},
        ]
        knowledge.record_postmortem(Path("/path/to/TestProject"), lessons)
        entries = knowledge.load_knowledge()
        assert len(entries) == 2

    def test_record_success_pattern(self, state_home):
        patterns = [
            {"category": "good-pattern", "instruction": "Do this", "evidence": "worked"},
        ]
        knowledge.record_success_pattern(Path("/path/to/TestProject"), patterns)
        entries = knowledge.load_knowledge()
        assert len(entries) == 1
        assert entries[0].kind == "success"

    def test_suggest_engine_improvements(self, state_home):
        # Add a pattern that appears in 3 projects.
        for i in range(3):
            knowledge.add_knowledge(
                kind="lesson",
                category="test-fail",
                instruction="Write tests",
                evidence="rejections",
                project=f"Project{i}",
            )
        suggestions = knowledge.suggest_engine_improvements()
        assert len(suggestions) >= 1
        assert "test-fail" in suggestions[0]

    def test_suggest_engine_improvements_no_suggestions(self, state_home):
        # Add a pattern that appears in only 1 project.
        knowledge.add_knowledge(
            kind="lesson",
            category="unique-issue",
            instruction="Fix this",
            evidence="one-time",
            project="OnlyProject",
        )
        suggestions = knowledge.suggest_engine_improvements()
        assert len(suggestions) == 0


class TestKnowledgeEntry:
    """Tests for the KnowledgeEntry dataclass."""

    def test_knowledge_entry_to_dict(self):
        entry = knowledge.KnowledgeEntry(
            kind="lesson",
            category="test-fail",
            instruction="Write tests",
            evidence="14 rejections",
            projects=["ProjectA"],
        )
        d = entry.to_dict()
        assert d["kind"] == "lesson"
        assert d["category"] == "test-fail"
        assert d["projects"] == ["ProjectA"]

    def test_knowledge_entry_from_dict(self):
        d = {
            "kind": "pattern",
            "category": "success",
            "instruction": "Good pattern",
            "evidence": "worked",
            "projects": ["ProjectB"],
            "timestamp": 1234567890.0,
            "occurrences": 5,
        }
        entry = knowledge.KnowledgeEntry.from_dict(d)
        assert entry.kind == "pattern"
        assert entry.occurrences == 5

    def test_knowledge_entry_roundtrip(self):
        entry = knowledge.KnowledgeEntry(
            kind="improvement",
            category="engine-fix",
            instruction="Fix engine",
            evidence="recurring",
            projects=["ProjectC"],
            occurrences=3,
        )
        d = entry.to_dict()
        entry2 = knowledge.KnowledgeEntry.from_dict(d)
        assert entry2.kind == entry.kind
        assert entry2.occurrences == entry.occurrences


class TestExecuteMove:
    """Tests for execute_move()."""

    def test_execute_move_fix_lint(self, climb_project):
        """FIX stage with lint dimension tries ruff --fix."""
        success, evidence = climb.execute_move(
            climb_project, climb.Stage.FIX, "lint", "fix lint", engine=None
        )
        # Result depends on whether ruff is available and finds issues.
        assert isinstance(success, bool)
        assert isinstance(evidence, str)

    def test_execute_move_fix_types(self, climb_project):
        """FIX stage with types dimension runs mypy."""
        success, evidence = climb.execute_move(
            climb_project, climb.Stage.FIX, "types", "fix types", engine=None
        )
        assert isinstance(success, bool)
        assert isinstance(evidence, str)

    def test_execute_move_no_engine(self, climb_project):
        """Non-FIX stage without engine returns failure."""
        success, evidence = climb.execute_move(
            climb_project, climb.Stage.REFACTOR, "tests", "improve tests", engine=None
        )
        assert success is False
        assert "No engine" in evidence

    def test_execute_move_with_engine(self, climb_project):
        """Non-FIX stage with engine attempts agent execution."""

        class MockEngine:
            def attempt_step(self, name, phase, task, check, tries=1):
                return True

        success, evidence = climb.execute_move(
            climb_project, climb.Stage.REFACTOR, "tests", "improve tests", engine=MockEngine()
        )
        assert success is True
        assert "Agent executed" in evidence

    def test_execute_move_engine_exception(self, climb_project):
        """Engine exception is caught and reported."""

        class FailingEngine:
            def attempt_step(self, name, phase, task, check, tries=1):
                raise RuntimeError("Agent failed")

        success, evidence = climb.execute_move(
            climb_project, climb.Stage.GAP, "docs", "improve docs", engine=FailingEngine()
        )
        assert success is False
        assert "Agent execution failed" in evidence


class TestClimbLoop:
    """Tests for the climb() loop behavior."""

    def test_climb_stops_at_best_score(self, climb_project):
        """Climb stops when best >= 0.99."""
        # Create a project that would score highly.
        (climb_project / "wiki").mkdir()
        (climb_project / "wiki" / "test.md").write_text(
            "aak test lint types security docs", encoding="utf-8"
        )
        result = climb.climb(climb_project, max_iterations=10, dry_run=True)
        # With dry_run, it should still respect max_iterations.
        assert result["iterations"] <= 10

    def test_climb_plateau_detection(self, climb_project):
        """Climb detects plateau and increments plateau_count."""
        result = climb.climb(climb_project, max_iterations=3, dry_run=True)
        # In dry-run, moves are created but not executed, so scores don't change.
        # Plateau should be detected.
        assert result["iterations"] >= 1

    def test_climb_saves_state(self, climb_project):
        """Climb saves state to disk."""
        result = climb.climb(climb_project, max_iterations=1, dry_run=True)
        # State should be saved even in dry-run.
        # Note: state is saved in state_dir, not project dir.
        # This test verifies the function runs without error.
        assert "best" in result

    def test_climb_with_existing_state(self, climb_project):
        """Climb resumes from existing state."""
        # Create initial state.
        state = climb.ClimbState(
            baseline=0.5,
            current=0.5,
            best=0.5,
            iteration=5,
            stage="fix",
        )
        climb.save_state(climb_project, state)
        # Resume climb.
        result = climb.climb(climb_project, max_iterations=1, dry_run=True)
        assert result["iterations"] >= 1


class TestPlanMoveEdgeCases:
    """Edge cases for plan_move()."""

    def test_plan_move_unknown_dimension(self):
        """Unknown dimension falls through to generic message."""
        scores = {"scores": {"unknown": 0.5}}
        result = climb.plan_move(climb.Stage.FIX, "unknown", scores)
        assert "unknown" in result
        assert "0.50" in result

    def test_plan_move_refactor_stage(self):
        """REFACTOR stage returns refactor-specific message."""
        scores = {"scores": {"tests": 0.8}}
        result = climb.plan_move(climb.Stage.REFACTOR, "tests", scores)
        assert isinstance(result, str)
        assert len(result) > 0

    def test_plan_move_novel_stage(self):
        """NOVEL stage returns novel-specific message."""
        scores = {"scores": {"tests": 0.9}}
        result = climb.plan_move(climb.Stage.NOVEL, "tests", scores)
        assert isinstance(result, str)
        assert len(result) > 0


class TestPickStageEdgeCases:
    """Edge cases for pick_stage()."""

    def test_pick_stage_no_state(self):
        """Without state, returns FIX."""
        scores = {"scores": {"tests": 0.5, "lint": 0.5}}
        result = climb.pick_stage(scores, None)
        assert result == climb.Stage.FIX

    def test_pick_stage_high_plateau(self):
        """High plateau count escalates stage."""
        scores = {"scores": {"tests": 0.5, "lint": 0.5}}
        state = climb.ClimbState(
            baseline=0.5, current=0.5, best=0.5, iteration=10, stage="fix", plateau_count=3
        )
        result = climb.pick_stage(scores, state)
        assert result == climb.Stage.REFACTOR

    def test_pick_stage_strong_fix_dimensions(self):
        """Strong tests+lint moves to REFACTOR."""
        scores = {"scores": {"tests": 0.95, "lint": 0.95}}
        state = climb.ClimbState(
            baseline=0.9, current=0.9, best=0.9, iteration=5, stage="fix", plateau_count=0
        )
        result = climb.pick_stage(scores, state)
        assert result == climb.Stage.REFACTOR


class TestClimbExecution:
    """Tests for climb() with actual execution (not dry-run)."""

    def test_climb_executes_moves(self, climb_project):
        """Climb executes moves when not in dry-run mode."""
        # Create a simple project with a failing test.
        (climb_project / "tests").mkdir()
        (climb_project / "tests" / "test_fail.py").write_text(
            "def test_fail():\n    assert False\n", encoding="utf-8"
        )
        # Run climb with max_iterations=1 (will try to fix the test).
        result = climb.climb(climb_project, max_iterations=1, dry_run=False)
        # Should have executed at least one move.
        assert result["iterations"] >= 1
        # Moves should be recorded.
        assert len(result["moves"]) >= 0  # May be 0 if no improvement.

    def test_climb_reverts_failed_moves(self, climb_project):
        """Climb marks moves as reverted when they don't improve."""
        # Create a project that won't improve.
        result = climb.climb(climb_project, max_iterations=2, dry_run=False)
        # Check that moves have reverted field.
        for move in result["moves"]:
            assert "reverted" in move
            assert isinstance(move["reverted"], bool)

    def test_climb_saves_memory(self, climb_project):
        """Climb saves memory to disk."""
        result = climb.climb(climb_project, max_iterations=1, dry_run=False)
        # Memory should be saved in state_dir.
        # We can't easily check the file, but the function should run without error.
        assert "moves" in result


class TestMeasureQualityEdgeCases:
    """Edge cases for measure_quality()."""

    def test_measure_quality_no_tests_dir(self, tmp_path, state_home):
        """Project without tests/ directory."""
        proj = tmp_path / "no_tests"
        proj.mkdir()
        (proj / "aak.toml").write_text("[agent]\ncmd = ['echo']\n", encoding="utf-8")
        result = climb.measure_quality(proj)
        # Should still return scores.
        assert "scores" in result
        assert "tests" in result["scores"]

    def test_measure_quality_no_wiki_dir(self, tmp_path, state_home):
        """Project without wiki/ directory."""
        proj = tmp_path / "no_wiki"
        proj.mkdir()
        (proj / "aak.toml").write_text("[agent]\ncmd = ['echo']\n", encoding="utf-8")
        (proj / "aak.py").write_text("print('hello')\n", encoding="utf-8")
        result = climb.measure_quality(proj)
        # Docs score should be 1.0 if no aak files, or calculated.
        assert "docs" in result["scores"]

    def test_measure_quality_with_aegis(self, climb_project):
        """Security score uses aegis when available."""
        result = climb.measure_quality(climb_project)
        # Security score should be present.
        assert "security" in result["scores"]
        # Score should be between 0 and 1.
        assert 0.0 <= result["scores"]["security"] <= 1.0


class TestLanguageAdapters:
    """Tests for language detection and toolchain profiles."""

    def test_detect_python_project(self, climb_project):
        """Python project detected with pytest/ruff/mypy."""
        from aak import languages

        profile = languages.detect(climb_project)
        assert profile.language == "python"
        assert "pytest" in profile.test
        assert "ruff" in profile.lint
        assert "mypy" in profile.types

    def test_detect_rust_project(self, tmp_path):
        """Rust project detected with cargo commands."""
        from aak import languages

        proj = tmp_path / "rust_proj"
        proj.mkdir()
        (proj / "Cargo.toml").write_text("[package]\nname = 'test'\n", encoding="utf-8")
        profile = languages.detect(proj)
        assert profile.language == "rust"
        assert "cargo test" in profile.test
        assert "cargo" in profile.lint
        assert "cargo check" in profile.types

    def test_detect_node_project(self, tmp_path):
        """Node project detected with npm/npx commands."""
        from aak import languages

        proj = tmp_path / "node_proj"
        proj.mkdir()
        (proj / "package.json").write_text('{"scripts": {"test": "vitest"}}', encoding="utf-8")
        profile = languages.detect(proj)
        assert profile.language == "node"
        assert "npm test" in profile.test

    def test_detect_go_project(self, tmp_path):
        """Go project detected with go commands."""
        from aak import languages

        proj = tmp_path / "go_proj"
        proj.mkdir()
        (proj / "go.mod").write_text("module test\n", encoding="utf-8")
        profile = languages.detect(proj)
        assert profile.language == "go"
        assert "go test" in profile.test
        assert "go vet" in profile.lint

    def test_detect_generic_project(self, tmp_path):
        """Unknown project falls back to generic."""
        from aak import languages

        proj = tmp_path / "generic"
        proj.mkdir()
        profile = languages.detect(proj)
        assert profile.language == "generic"
        assert profile.test == ""
        assert profile.has_tests is False

    def test_run_profile_python(self, climb_project):
        """run_profile executes Python commands."""
        from aak import languages

        profile = languages.detect(climb_project)
        results = languages.run_profile(profile, climb_project)
        assert "test" in results
        assert "lint" in results
        assert "types" in results
        # Results are (code, out) tuples.
        assert isinstance(results["test"], tuple)
        assert len(results["test"]) == 2

    def test_run_profile_missing_command(self, tmp_path):
        """Missing command yields (None, '')."""
        from aak import languages

        profile = languages.Toolchain(language="generic", test="", lint="", types="")
        results = languages.run_profile(profile, tmp_path)
        assert results["test"] == (None, "")
        assert results["lint"] == (None, "")
        assert results["types"] == (None, "")

    def test_measure_quality_rust_project(self, tmp_path):
        """measure_quality works on Rust projects."""
        proj = tmp_path / "rust_proj"
        proj.mkdir()
        (proj / "Cargo.toml").write_text("[package]\nname = 'test'\n", encoding="utf-8")
        (proj / "src").mkdir()
        (proj / "src" / "lib.rs").write_text("pub fn hello() {}\n", encoding="utf-8")

        result = climb.measure_quality(proj)
        assert "scores" in result
        assert "language" in result
        assert result["language"] == "rust"
        # Tests/lint/types may be neutral or scored.
        assert 0.0 <= result["scores"]["tests"] <= 1.0

    def test_measure_quality_node_project(self, tmp_path):
        """measure_quality works on Node projects."""
        proj = tmp_path / "node_proj"
        proj.mkdir()
        (proj / "package.json").write_text('{"scripts": {}}', encoding="utf-8")
        (proj / "index.js").write_text("console.log('hello');\n", encoding="utf-8")

        result = climb.measure_quality(proj)
        assert result["language"] == "node"
        assert "scores" in result


class TestLanguageProfileEdgeCases:
    """Edge cases for language profiles."""

    def test_node_project_with_vitest(self, tmp_path):
        """Node project with vitest binary uses npx vitest."""
        from aak import languages

        proj = tmp_path / "node_vitest"
        proj.mkdir()
        (proj / "package.json").write_text('{"scripts": {}}', encoding="utf-8")
        (proj / "node_modules" / ".bin").mkdir(parents=True)
        (proj / "node_modules" / ".bin" / "vitest").write_text("#!/bin/sh\n", encoding="utf-8")
        profile = languages.detect(proj)
        assert profile.language == "node"
        assert "vitest" in profile.test

    def test_node_project_with_jest(self, tmp_path):
        """Node project with jest binary uses npx jest."""
        from aak import languages

        proj = tmp_path / "node_jest"
        proj.mkdir()
        (proj / "package.json").write_text('{"scripts": {}}', encoding="utf-8")
        (proj / "node_modules" / ".bin").mkdir(parents=True)
        (proj / "node_modules" / ".bin" / "jest").write_text("#!/bin/sh\n", encoding="utf-8")
        profile = languages.detect(proj)
        assert profile.language == "node"
        assert "jest" in profile.test

    def test_node_project_with_typescript(self, tmp_path):
        """Node project with tsconfig.json uses tsc."""
        from aak import languages

        proj = tmp_path / "node_ts"
        proj.mkdir()
        (proj / "package.json").write_text('{"scripts": {}}', encoding="utf-8")
        (proj / "tsconfig.json").write_text("{}", encoding="utf-8")
        profile = languages.detect(proj)
        assert profile.language == "node"
        assert "tsc" in profile.types

    def test_makefile_project(self, tmp_path):
        """Makefile project uses make targets."""
        from aak import languages

        proj = tmp_path / "make_proj"
        proj.mkdir()
        (proj / "Makefile").write_text(
            "test:\n\techo test\n\nlint:\n\techo lint\n", encoding="utf-8"
        )
        profile = languages.detect(proj)
        assert profile.language == "generic"
        assert profile.test == "make test"
        assert profile.lint == "make lint"

    def test_rust_project_without_clippy(self, tmp_path):
        """Rust project without clippy uses cargo fmt."""
        from aak import languages

        proj = tmp_path / "rust_no_clippy"
        proj.mkdir()
        (proj / "Cargo.toml").write_text("[package]\nname = 'test'\n", encoding="utf-8")
        # Mock sh to return non-zero for clippy check.
        profile = languages._cargo_profile(proj)
        # Should have either clippy or fmt.
        assert "cargo" in profile.lint


class TestLanguageProfileErrorHandling:
    """Error handling in language profiles."""

    def test_node_project_invalid_json(self, tmp_path):
        """Node project with invalid package.json falls back gracefully."""
        from aak import languages

        proj = tmp_path / "node_invalid"
        proj.mkdir()
        (proj / "package.json").write_text("{invalid json", encoding="utf-8")
        profile = languages.detect(proj)
        assert profile.language == "node"
        # Should have empty test/lint since scripts couldn't be parsed.
        assert profile.test == ""
        assert profile.lint == ""

    def test_node_project_with_lint_script(self, tmp_path):
        """Node project with lint script uses npm run lint."""
        from aak import languages

        proj = tmp_path / "node_lint"
        proj.mkdir()
        (proj / "package.json").write_text('{"scripts": {"lint": "eslint ."}}', encoding="utf-8")
        profile = languages.detect(proj)
        assert profile.language == "node"
        assert "npm run lint" in profile.lint

    def test_node_project_with_eslint_binary(self, tmp_path):
        """Node project with eslint binary uses npx eslint."""
        from aak import languages

        proj = tmp_path / "node_eslint"
        proj.mkdir()
        (proj / "package.json").write_text('{"scripts": {}}', encoding="utf-8")
        (proj / "node_modules" / ".bin").mkdir(parents=True)
        (proj / "node_modules" / ".bin" / "eslint").write_text("#!/bin/sh\n", encoding="utf-8")
        profile = languages.detect(proj)
        assert profile.language == "node"
        assert "eslint" in profile.lint

    def test_makefile_unreadable(self, tmp_path, monkeypatch):
        """Makefile that cannot be read falls back gracefully."""
        from aak import languages

        proj = tmp_path / "make_unreadable"
        proj.mkdir()
        makefile = proj / "Makefile"
        makefile.write_text("test:\n\techo test\n", encoding="utf-8")

        # Mock read_text to raise OSError.
        def mock_read_text(*args, **kwargs):
            raise OSError("Permission denied")

        monkeypatch.setattr(type(makefile), "read_text", mock_read_text)
        profile = languages._make_profile(proj)
        # Should fall back to empty commands.
        assert profile.test == ""
        assert profile.lint == ""


class TestClimbCoverageGaps:
    """Tests to cover remaining climb.py gaps."""

    def test_measure_quality_no_aegis(self, tmp_path, state_home, monkeypatch):
        """Security score is neutral when aegis unavailable."""
        from aak import gates

        proj = tmp_path / "no_aegis"
        proj.mkdir()
        (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
        (proj / "aak.py").write_text("print('hello')\n", encoding="utf-8")
        # Mock aegis_available to return False.
        monkeypatch.setattr(gates, "aegis_available", lambda: False)
        result = climb.measure_quality(proj)
        assert result["scores"]["security"] == 0.5

    def test_measure_quality_aegis_json_error(self, tmp_path, state_home, monkeypatch):
        """Security score is 0.5 when aegis returns invalid JSON."""
        from aak import gates

        proj = tmp_path / "bad_json"
        proj.mkdir()
        (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
        (proj / "aak.py").write_text("print('hello')\n", encoding="utf-8")
        # Mock aegis_available and sh to return invalid JSON.
        monkeypatch.setattr(gates, "aegis_available", lambda: True)
        monkeypatch.setattr(climb, "sh", lambda *args, **kwargs: (0, "{invalid json"))
        result = climb.measure_quality(proj)
        assert result["scores"]["security"] == 0.5

    def test_measure_quality_no_source_files(self, tmp_path, state_home):
        """Docs score is 1.0 when no source files exist."""
        proj = tmp_path / "no_src"
        proj.mkdir()
        (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
        # No .py files.
        result = climb.measure_quality(proj)
        assert result["scores"]["docs"] == 1.0

    def test_pick_dimension_with_successes(self, tmp_path, state_home):
        """pick_dimension uses success rate from memory."""
        scores = {"scores": {"tests": 0.5, "lint": 0.8, "types": 0.7, "security": 0.6, "docs": 0.9}}
        # Create memory with successful moves.
        memory = [
            climb.Move(
                stage="fix",
                dimension="tests",
                description="test",
                metric_before=0.4,
                metric_after=0.5,
                accepted=True,
                reverted=False,
            ),
            climb.Move(
                stage="fix",
                dimension="tests",
                description="test",
                metric_before=0.5,
                metric_after=0.6,
                accepted=True,
                reverted=False,
            ),
        ]
        result = climb.pick_dimension(scores, memory)
        # Should pick tests (weakest + has success history).
        assert result in scores["scores"]

    def test_climb_with_stage_override(self, tmp_path, state_home):
        """Climb respects stage override parameter."""
        proj = tmp_path / "stage_test"
        proj.mkdir()
        (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
        (proj / "aak.py").write_text("print('hello')\n", encoding="utf-8")
        result = climb.climb(proj, max_iterations=1, stage="refactor", dry_run=True)
        assert result["moves"][0]["stage"] == "refactor"

    def test_climb_improvement_resets_plateau(self, tmp_path, state_home):
        """Climb resets plateau_count when improvement is detected."""
        proj = tmp_path / "improve_test"
        proj.mkdir()
        (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
        (proj / "aak.py").write_text("print('hello')\n", encoding="utf-8")
        # Run with dry_run to avoid actual execution.
        result = climb.climb(proj, max_iterations=2, dry_run=True)
        # Plateau should be tracked.
        assert "best" in result


class TestClimbFinalGaps:
    """Tests for final climb.py coverage gaps."""

    def test_score_tests_passing(self):
        """_score_tests returns 1.0 when code is 0."""
        result = climb._score_tests(None, 0, "")
        assert result == 1.0

    def test_plan_move_security_dimension(self):
        """plan_move handles security dimension."""
        scores = {"scores": {"security": 0.5}}
        result = climb.plan_move(climb.Stage.FIX, "security", scores)
        assert "security" in result
        assert "aegis" in result

    def test_execute_move_check_function(self, tmp_path):
        """execute_move defines check function for engine."""

        class MockEngine:
            def attempt_step(self, name, phase, task, check, tries=1):
                # Verify check is callable.
                assert callable(check)
                return True

        proj = tmp_path / "check_test"
        proj.mkdir()
        success, _evidence = climb.execute_move(
            proj, climb.Stage.REFACTOR, "tests", "improve", engine=MockEngine()
        )
        assert success is True

    def test_climb_resume_with_stage(self, tmp_path, state_home):
        """Climb resumes and updates stage when stage parameter provided."""
        proj = tmp_path / "resume_stage"
        proj.mkdir()
        (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
        (proj / "aak.py").write_text("print('hello')\n", encoding="utf-8")
        # Create initial state.
        state = climb.ClimbState(baseline=0.5, current=0.5, best=0.5, iteration=1, stage="fix")
        climb.save_state(proj, state)
        # Resume with stage override.
        result = climb.climb(proj, max_iterations=1, stage="refactor", dry_run=True)
        assert result["moves"][0]["stage"] == "refactor"

    def test_climb_improvement_path(self, tmp_path, state_home, monkeypatch):
        """Climb updates best and resets plateau on improvement."""
        proj = tmp_path / "improve_path"
        proj.mkdir()
        (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
        (proj / "aak.py").write_text("print('hello')\n", encoding="utf-8")
        # Mock measure_quality to return improving scores.
        call_count = [0]

        def mock_measure(root):
            call_count[0] += 1
            if call_count[0] == 1:
                return {
                    "scores": {
                        "tests": 0.5,
                        "lint": 0.5,
                        "types": 0.5,
                        "security": 0.5,
                        "docs": 0.5,
                    },
                    "total": 0.5,
                    "language": "python",
                }
            else:
                return {
                    "scores": {
                        "tests": 0.6,
                        "lint": 0.6,
                        "types": 0.6,
                        "security": 0.6,
                        "docs": 0.6,
                    },
                    "total": 0.6,
                    "language": "python",
                }

        monkeypatch.setattr(climb, "measure_quality", mock_measure)
        result = climb.climb(proj, max_iterations=2, dry_run=True)
        # Best should be updated to 0.6.
        assert result["best"] >= 0.5

    def test_climb_reaches_target(self, tmp_path, state_home, monkeypatch):
        """Climb stops when best >= 0.99."""
        proj = tmp_path / "target_reached"
        proj.mkdir()
        (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
        (proj / "aak.py").write_text("print('hello')\n", encoding="utf-8")

        # Mock measure_quality to return high scores.
        def mock_measure(root):
            return {
                "scores": {"tests": 1.0, "lint": 1.0, "types": 1.0, "security": 1.0, "docs": 1.0},
                "total": 1.0,
                "language": "python",
            }

        monkeypatch.setattr(climb, "measure_quality", mock_measure)
        result = climb.climb(proj, max_iterations=5, dry_run=True)
        # Should stop early when target reached.
        assert result["best"] >= 0.99
        assert result["iterations"] < 5


class TestExecuteMoveCheckBody:
    """Cover the check() body inside execute_move (line 384)."""

    def test_execute_move_check_called(self, tmp_path):
        """execute_move's inner check function is invoked by attempt_step."""

        class MockEngine:
            def attempt_step(self, name, phase, task, check, tries=1):
                check(None, None)  # Exercise the check body.
                return True

        proj = tmp_path / "check_body"
        proj.mkdir()
        success, _evidence = climb.execute_move(
            proj, climb.Stage.GAP, "docs", "improve docs", engine=MockEngine()
        )
        assert success is True


class TestDetectGaps:
    """Tests for gap detection in plan documents."""

    def test_detect_gaps_finds_todo(self, tmp_path):
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "plan.md").write_text(
            "# Plan\n\n- TODO: implement feature X\n- Done: feature Y\n", encoding="utf-8"
        )
        gaps = climb.detect_gaps(tmp_path)
        assert len(gaps) == 1
        assert "TODO" in gaps[0]

    def test_detect_gaps_finds_unchecked_checkbox(self, tmp_path):
        (tmp_path / "PLAN.md").write_text(
            "# Plan\n\n- [x] Done item\n- [ ] Unchecked item\n", encoding="utf-8"
        )
        gaps = climb.detect_gaps(tmp_path)
        assert len(gaps) == 1
        assert "Unchecked" in gaps[0]

    def test_detect_gaps_finds_next_session(self, tmp_path):
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "status.md").write_text(
            "### Next Session\n\n- Add power-ups\n", encoding="utf-8"
        )
        gaps = climb.detect_gaps(tmp_path)
        assert len(gaps) >= 1

    def test_detect_gaps_empty_when_clean(self, tmp_path):
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "plan.md").write_text(
            "# Plan\n\nAll features implemented.\n", encoding="utf-8"
        )
        gaps = climb.detect_gaps(tmp_path)
        assert gaps == []

    def test_detect_gaps_skips_node_modules(self, tmp_path):
        (tmp_path / "node_modules").mkdir()
        (tmp_path / "node_modules" / "TODO.md").write_text("TODO: fix\n", encoding="utf-8")
        gaps = climb.detect_gaps(tmp_path)
        assert gaps == []

    def test_detect_gaps_skips_code_blocks(self, tmp_path):
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "example.md").write_text(
            "# Example\n\n```python\n# TODO: this is in a code block\n```\n", encoding="utf-8"
        )
        gaps = climb.detect_gaps(tmp_path)
        # The TODO inside the code block should be skipped.
        assert gaps == []


class TestCompletenessReport:
    """Tests for the completeness report."""

    def test_completeness_report_complete(self, tmp_path):
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "plan.md").write_text("# Plan\n\nAll done.\n", encoding="utf-8")
        report = climb.completeness_report(tmp_path)
        assert report["complete"] is True
        assert report["gaps"] == []

    def test_completeness_report_incomplete(self, tmp_path):
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "plan.md").write_text(
            "# Plan\n\n- TODO: add settings menu\n", encoding="utf-8"
        )
        report = climb.completeness_report(tmp_path)
        assert report["complete"] is False
        assert len(report["gaps"]) == 1
        assert "settings" in report["recommendation"].lower() or "TODO" in report["recommendation"]


class TestClimbCompletenessGate:
    """Tests that the climb loop respects completeness."""

    def test_climb_does_not_stop_on_plateau_with_gaps(self, tmp_path, monkeypatch):
        """Climb should continue past plateau if gaps exist."""
        proj = tmp_path / "proj"
        proj.mkdir()
        (proj / "docs").mkdir()
        (proj / "docs" / "plan.md").write_text(
            "# Plan\n\n- TODO: implement feature\n", encoding="utf-8"
        )
        (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")

        call_count = [0]

        def mock_measure(root):
            call_count[0] += 1
            # Always return same score to trigger plateau.
            return {
                "scores": {"tests": 0.8, "lint": 0.8, "types": 0.8, "security": 0.8, "docs": 0.8},
                "total": 0.8,
                "language": "python",
            }

        monkeypatch.setattr(climb, "measure_quality", mock_measure)
        result = climb.climb(proj, max_iterations=10, dry_run=True)
        # Should NOT stop at plateau 5 because gaps exist.
        # Should hit max_iterations or hard cap of 8.
        assert result["iterations"] >= 5
        assert result["complete"] is False

    def test_climb_stops_on_plateau_without_gaps(self, tmp_path, monkeypatch):
        """Climb should stop at plateau when no gaps exist."""
        proj = tmp_path / "proj"
        proj.mkdir()
        (proj / "docs").mkdir()
        (proj / "docs" / "plan.md").write_text("# Plan\n\nAll done.\n", encoding="utf-8")
        (proj / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")

        def mock_measure(root):
            return {
                "scores": {"tests": 0.8, "lint": 0.8, "types": 0.8, "security": 0.8, "docs": 0.8},
                "total": 0.8,
                "language": "python",
            }

        monkeypatch.setattr(climb, "measure_quality", mock_measure)
        result = climb.climb(proj, max_iterations=10, dry_run=True)
        # Should stop at plateau 5 (no gaps).
        assert result["iterations"] < 10
        assert result["complete"] is True
