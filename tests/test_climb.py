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
        path.write_text('{"stage": "fix", "dimension": "tests", "description": "x", "metric_before": 0.5}\nnot json\n', encoding="utf-8")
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
            climb.Move(stage="fix", dimension="tests", description="x", metric_before=0.5, accepted=False),
            climb.Move(stage="fix", dimension="tests", description="x", metric_before=0.5, accepted=False),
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
        scores = {"scores": {"tests": 0.95, "lint": 0.95, "types": 0.5, "security": 0.5, "docs": 0.5}}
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
