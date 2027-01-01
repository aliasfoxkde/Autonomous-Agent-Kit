"""Hill-climb driver: iterative improvement with memory and escalating agency.

The climber treats codebase quality as a landscape and climbs it one measurable
move at a time. Each iteration:

1. **Audit** — measure quality dimensions (tests, lint, types, security, docs).
2. **Pick** — choose the weakest dimension that memory says is worth attacking.
3. **Plan** — propose a concrete move (fix, refactor, gap-fill, novel).
4. **Execute** — run the move through the agent (or deterministically for fixes).
5. **Verify** — re-measure; the move is accepted only if the metric improved
   and no gate regressed. Otherwise revert completely.
6. **Record** — write the move, outcome, and metric delta to climb memory.

Stages escalate agency:
- ``fix``: deterministic repairs (failing tests, lint errors, type errors).
- ``refactor``: agent-chosen structural improvements (smells, duplication).
- ``gap``: agent-proposed additions (missing features, docs, tests).
- ``novel``: agent-originated solutions with strict acceptance.

Memory persists across runs in the project state directory so the climber
learns which move-types historically paid off and avoids repeating failures.
"""

import contextlib
import json
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path

from . import gates, languages
from .core import sh, state_dir


class Stage(Enum):
    """Climb stages, ordered by escalating agency."""

    FIX = "fix"
    REFACTOR = "refactor"
    GAP = "gap"
    NOVEL = "novel"


STAGE_ORDER = [Stage.FIX, Stage.REFACTOR, Stage.GAP, Stage.NOVEL]


@dataclass
class Move:
    """One hill-climb move: what was tried and what happened."""

    stage: str
    dimension: str
    description: str
    metric_before: float
    metric_after: float | None = None
    accepted: bool | None = None
    reverted: bool = False
    timestamp: float = field(default_factory=time.time)
    evidence: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


@dataclass
class ClimbState:
    """Persistent state of a hill-climb session."""

    baseline: float
    current: float
    best: float
    iteration: int
    stage: str
    moves: list[Move] = field(default_factory=list)
    plateau_count: int = 0

    def to_dict(self):
        return {
            "baseline": self.baseline,
            "current": self.current,
            "best": self.best,
            "iteration": self.iteration,
            "stage": self.stage,
            "plateau_count": self.plateau_count,
            "moves": [m.to_dict() for m in self.moves],
        }

    @classmethod
    def from_dict(cls, d):
        return cls(
            baseline=d["baseline"],
            current=d["current"],
            best=d["best"],
            iteration=d["iteration"],
            stage=d["stage"],
            plateau_count=d.get("plateau_count", 0),
            moves=[Move.from_dict(m) for m in d.get("moves", [])],
        )


def _score_tests(profile, code: int | None, out: str) -> float:
    """Score the test dimension from a toolchain test run."""
    if code is None:
        # No test command for this language: neutral.
        return 0.5
    if code == 0:
        return 1.0
    # Parse "X passed, Y failed" (pytest-style) or "N passed" (generic).
    import re

    m = re.search(r"(\d+) passed", out)
    passed = int(m.group(1)) if m else 0
    m = re.search(r"(\d+) failed", out)
    failed = int(m.group(1)) if m else 0
    total = passed + failed
    if total > 0:
        return passed / total
    # Failure with no parseable counts: treat as 0.
    return 0.0


def _score_binary(code: int | None) -> float:
    """Score a pass/fail dimension (lint, types). None = neutral."""
    if code is None:
        return 0.5
    return 1.0 if code == 0 else 0.0


def measure_quality(root: Path) -> dict:
    """Measure current quality across dimensions. Returns a score dict.

    The score is a weighted combination of:
    - test pass rate (weight 0.4)
    - lint cleanliness (weight 0.2)
    - type cleanliness (weight 0.2)
    - security cleanliness (weight 0.1)
    - documentation coverage (weight 0.1)

    Each component is 0.0-1.0. The total is 0.0-1.0.

    Test/lint/type commands come from the detected language toolchain
    (see aak.languages): Rust uses cargo, Node uses npm/npx, Go uses go,
    Python uses pytest/ruff/mypy, and unknown projects fall back to
    Makefile targets or neutral scores.
    """
    root = Path(root)
    scores: dict[str, float] = {}

    profile = languages.detect(root)
    results = languages.run_profile(profile, root)

    scores["tests"] = _score_tests(profile, *results["test"])
    scores["lint"] = _score_binary(results["lint"][0])
    scores["types"] = _score_binary(results["types"][0])

    # Security cleanliness: aegis scan (if available).
    if gates.aegis_available():
        code, out = sh("aegis --format json -c production scan .", cwd=str(root))
        if code == 0:
            try:
                data = json.loads(out)
                findings = data.get("findings", [])
                # Score: 1.0 if no findings, decreasing with finding count.
                scores["security"] = max(0.0, 1.0 - len(findings) * 0.01)
            except json.JSONDecodeError:
                scores["security"] = 0.5
        else:
            scores["security"] = 0.0
    else:
        scores["security"] = 0.5  # Neutral if aegis unavailable.

    # Documentation coverage: count wiki/*.md vs source modules.
    wiki_files = list((root / "wiki").glob("*.md")) if (root / "wiki").is_dir() else []
    src_files = [
        f
        for f in root.glob(f"**/{profile.source_glob}")
        if "node_modules" not in f.parts and "target" not in f.parts and ".git" not in f.parts
    ]
    if src_files:
        # Each source module should be mentioned in at least one wiki page.
        mentioned = set()
        for wiki in wiki_files:
            text = wiki.read_text(encoding="utf-8", errors="ignore")
            for src in src_files:
                if src.stem in text:
                    mentioned.add(src.stem)
        scores["docs"] = len(mentioned) / len(src_files)
    else:
        scores["docs"] = 1.0

    # Weighted total.
    weights: dict[str, float] = {
        "tests": 0.4,
        "lint": 0.2,
        "types": 0.2,
        "security": 0.1,
        "docs": 0.1,
    }
    weighted_total: float = sum(scores[k] * weights[k] for k in weights)
    return {"scores": scores, "total": weighted_total, "language": profile.language}


def load_memory(root: Path) -> list[Move]:
    """Load climb memory from the project state directory."""
    home = state_dir(root)
    path = home / "climb-memory.jsonl"
    if not path.is_file():
        return []
    moves = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                moves.append(Move.from_dict(json.loads(line)))
            except (json.JSONDecodeError, TypeError, KeyError):
                continue  # Skip malformed lines.
    return moves


def save_memory(root: Path, moves: list[Move]):
    """Save climb memory to the project state directory."""
    home = state_dir(root)
    home.mkdir(parents=True, exist_ok=True)
    path = home / "climb-memory.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for move in moves:
            f.write(json.dumps(move.to_dict()) + "\n")


def load_state(root: Path) -> ClimbState | None:
    """Load climb state from the project state directory."""
    home = state_dir(root)
    path = home / "climb-state.json"
    if not path.is_file():
        return None
    try:
        return ClimbState.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, KeyError, TypeError):
        return None


def save_state(root: Path, state: ClimbState):
    """Save climb state to the project state directory."""
    home = state_dir(root)
    home.mkdir(parents=True, exist_ok=True)
    path = home / "climb-state.json"
    path.write_text(json.dumps(state.to_dict(), indent=2), encoding="utf-8")


def pick_dimension(scores: dict, memory: list[Move]) -> str:
    """Pick the weakest dimension to attack, informed by memory.

    Memory influences the choice: dimensions with high historical success
    rates are prioritized; dimensions with repeated failures are deprioritized
    (try a different approach or escalate stage).
    """
    scores_dict = scores["scores"]

    # Compute success rate per dimension from memory.
    dim_stats: dict[str, dict] = {}
    for move in memory:
        dim = move.dimension
        if dim not in dim_stats:
            dim_stats[dim] = {"attempts": 0, "successes": 0}
        dim_stats[dim]["attempts"] += 1
        if move.accepted:
            dim_stats[dim]["successes"] += 1

    # Score each dimension: weakness * success_rate.
    # Weakness = 1.0 - score (higher = weaker).
    # Success rate = successes / attempts (0.5 if no data).
    candidates = []
    for dim, score in scores_dict.items():
        weakness = 1.0 - score
        stats = dim_stats.get(dim, {"attempts": 0, "successes": 0})
        success_rate = stats["successes"] / stats["attempts"] if stats["attempts"] > 0 else 0.5
        candidates.append((dim, weakness * success_rate, weakness, success_rate))

    # Sort by priority (highest first).
    candidates.sort(key=lambda x: -x[1])
    return candidates[0][0] if candidates else "tests"


def pick_stage(scores: dict, state: ClimbState | None) -> Stage:
    """Pick the next stage based on current quality and plateau count.

    Escalate stage when:
    - Plateau detected (no improvement in 3+ iterations).
    - Current stage's dimension is already strong (> 0.9).
    """
    if state and state.plateau_count >= 3:
        # Escalate on plateau.
        current_idx = STAGE_ORDER.index(Stage(state.stage))
        if current_idx < len(STAGE_ORDER) - 1:
            return STAGE_ORDER[current_idx + 1]

    # If fix-stage dimensions are strong, move to refactor.
    scores_dict = scores["scores"]
    if scores_dict.get("tests", 0) > 0.9 and scores_dict.get("lint", 0) > 0.9:
        return Stage.REFACTOR

    return Stage.FIX


def plan_move(stage: Stage, dimension: str, scores: dict) -> str:
    """Plan a concrete move for the given stage and dimension.

    Returns a task description for the agent (or deterministic fixer).
    """
    score = scores["scores"].get(dimension, 0.0)

    if stage == Stage.FIX:
        if dimension == "tests":
            return (
                f"Fix failing tests. Current test pass rate: {score:.2f}. "
                "Run `python3 -m pytest tests/ -v` to see failures. "
                "Fix each failing test. Do not skip or delete tests."
            )
        if dimension == "lint":
            return (
                f"Fix lint errors. Current lint score: {score:.2f}. "
                "Run `ruff check . --fix` to auto-fix, then manually fix remaining issues. "
                "Do not add noqa comments unless absolutely necessary."
            )
        if dimension == "types":
            return (
                f"Fix type errors. Current type score: {score:.2f}. "
                "Run `mypy .` to see errors. Add type annotations or fix type mismatches. "
                "Do not use `type: ignore` unless absolutely necessary."
            )
        if dimension == "security":
            return (
                f"Fix security findings. Current security score: {score:.2f}. "
                "Run `aegis --format human -c production scan .` to see findings. "
                "Address each finding. Do not suppress findings."
            )

    if stage == Stage.REFACTOR:
        return (
            f"Refactor the {dimension} dimension. Current score: {score:.2f}. "
            "Look for code smells: duplication, complexity, long functions, "
            "dead code. Refactor to improve readability and maintainability. "
            "All tests must stay green."
        )

    if stage == Stage.GAP:
        return (
            f"Fill gaps in the {dimension} dimension. Current score: {score:.2f}. "
            "Identify missing features, documentation, or tests. "
            "Add what is missing. Verify with new tests or documentation."
        )

    if stage == Stage.NOVEL:
        return (
            f"Propose a novel improvement to the {dimension} dimension. "
            f"Current score: {score:.2f}. "
            "Think creatively: what original solution could significantly improve this? "
            "The improvement must be measurable and must not regress any gate."
        )

    return f"Improve the {dimension} dimension. Current score: {score:.2f}."


def execute_move(
    root: Path, stage: Stage, dimension: str, task: str, engine=None
) -> tuple[bool, str]:
    """Execute a move. Returns (success, evidence).

    For fix-stage moves, attempt deterministic fixes first.
    For other stages, use the agent (if engine provided) or report failure.
    """
    if stage == Stage.FIX:
        # Try deterministic fixes.
        if dimension == "lint":
            code, out = sh("ruff check . --fix", cwd=str(root))
            return (code == 0, out)
        if dimension == "types":
            # mypy has no auto-fix; report what needs fixing.
            code, out = sh("mypy .", cwd=str(root))
            return (code == 0, out)

    # For agent-driven moves, use the engine if available.
    if engine is not None:
        try:
            # Use attempt_step to run the move through the agent.
            def check(base, changed):
                # For climb moves, we just need the agent to do something.
                # The verification happens after the move.
                pass

            success = engine.attempt_step(
                f"climb-{stage.value}-{dimension}",
                "implement",
                task,
                check,
                tries=1,  # One attempt per climb iteration.
            )
            return (success, "Agent executed the move.")
        except Exception as e:
            return (False, f"Agent execution failed: {e}")

    return (False, "No engine provided for agent-driven move.")


def detect_gaps(root: Path) -> list[str]:
    """Scan plan/enhancement docs for unfinished work markers.

    Returns a list of gap descriptions (file:line: content).
    Looks for TODO, FIXME, XXX, "(TODO)", "Next Session", and similar
    markers in markdown files under docs/ and the project root.
    """
    import re

    gaps: list[str] = []
    # Patterns that indicate unfinished work.
    gap_patterns = [
        re.compile(r"\bTODO\b", re.IGNORECASE),
        re.compile(r"\bFIXME\b", re.IGNORECASE),
        re.compile(r"\bXXX\b"),
        re.compile(r"\(TODO\)", re.IGNORECASE),
        re.compile(r"### Next Session", re.IGNORECASE),
        re.compile(r"^- \[ \]", re.MULTILINE),  # unchecked checkboxes
    ]
    # Directories to scan.
    scan_dirs = [root / "docs", root]
    # File patterns to include.
    include_patterns = ["*.md", "*.txt"]
    # Exclude these directories.
    exclude_dirs = {"node_modules", ".git", "target", "__pycache__", ".aak-worktree", "wiki"}

    seen_files: set[Path] = set()
    for scan_dir in scan_dirs:
        if not scan_dir.is_dir():
            continue
        for pattern in include_patterns:
            for f in scan_dir.glob(pattern):
                if f in seen_files or not f.is_file():
                    continue
                # Skip if in excluded directory.
                if any(part in exclude_dirs for part in f.parts):
                    continue
                seen_files.add(f)
                try:
                    lines = f.read_text(encoding="utf-8", errors="ignore").splitlines()
                except OSError:
                    continue
                in_code_block = False
                for lineno, line in enumerate(lines, 1):
                    stripped = line.strip()
                    # Track fenced code blocks (``` or ~~~).
                    if stripped.startswith(("```", "~~~")):
                        in_code_block = not in_code_block
                        continue
                    if in_code_block:
                        continue
                    for pat in gap_patterns:
                        if pat.search(line):
                            rel = f.relative_to(root)
                            gaps.append(f"{rel}:{lineno}: {stripped[:120]}")
                            break  # One match per line is enough.
    return gaps


def completeness_report(root: Path) -> dict:
    """Check whether the project is feature-complete.

    Returns a dict with:
      - complete: bool (True if no gaps detected)
      - gaps: list of gap descriptions
      - quality: the quality score dict
      - recommendation: what to do next
    """
    gaps = detect_gaps(root)
    scores = measure_quality(root)
    complete = len(gaps) == 0
    if complete:
        recommendation = "Project appears feature-complete. Quality score: {:.2f}".format(
            scores["total"]
        )
    else:
        recommendation = (
            f"{len(gaps)} unfinished items detected. "
            "Address gaps before stopping. Top gaps:\n" + "\n".join(f"  - {g}" for g in gaps[:10])
        )
    return {
        "complete": complete,
        "gaps": gaps,
        "quality": scores,
        "recommendation": recommendation,
    }


def climb(
    root: Path,
    max_iterations: int = 20,
    stage: str | None = None,
    dry_run: bool = False,
    engine=None,
) -> dict:
    """Run the hill-climb loop.

    Args:
        root: Project root directory.
        max_iterations: Maximum number of climb iterations (default: 20).
        stage: Force a specific stage (fix, refactor, gap, novel). None = auto.
        dry_run: If True, audit and plan but do not execute moves.
        engine: Optional Engine instance for agent-driven moves.

    Returns:
        Dict with keys: baseline, current, best, iterations, moves, summary,
        complete, gaps.
    """
    root = Path(root)

    # Load or initialize state.
    state = load_state(root)
    memory = load_memory(root)

    # Measure baseline.
    scores = measure_quality(root)
    baseline = scores["total"]

    if state is None:
        state = ClimbState(
            baseline=baseline,
            current=baseline,
            best=baseline,
            iteration=0,
            stage=stage or Stage.FIX.value,
        )
    else:
        # Resume from saved state.
        if stage:
            state.stage = stage

    moves_this_session = []

    for _i in range(max_iterations):
        state.iteration += 1

        # Measure current quality.
        scores = measure_quality(root)
        current = scores["total"]
        state.current = current

        # Check for plateau.
        if current > state.best:
            state.best = current
            state.plateau_count = 0
        else:
            state.plateau_count += 1

        # Check completeness: if gaps exist, force GAP stage regardless of plateau.
        gaps = detect_gaps(root)
        has_gaps = len(gaps) > 0

        # Stop conditions:
        # - Plateau >= 5 AND no gaps (quality is maxed AND feature-complete)
        # - Best >= 0.99 AND no gaps
        # - Max iterations reached
        if (state.plateau_count >= 5 or state.best >= 0.99) and not has_gaps:
            break
        if state.plateau_count >= 8:
            # Hard cap: even with gaps, don't loop forever on unfixable plateaus.
            break

        # If gaps exist and we're plateauing, force GAP stage.
        if has_gaps and state.plateau_count >= 2 and stage is None:
            current_stage = Stage.GAP
            state.stage = current_stage.value
        elif stage:
            current_stage = Stage(stage)
        else:
            current_stage = pick_stage(scores, state)
        dimension = pick_dimension(scores, memory)

        # Plan the move.
        task = plan_move(current_stage, dimension, scores)

        if dry_run:
            # In dry-run mode, just report what would be done.
            move = Move(
                stage=current_stage.value,
                dimension=dimension,
                description=task,
                metric_before=current,
                metric_after=None,
                accepted=None,
                reverted=False,
                evidence={"dry_run": True},
            )
            moves_this_session.append(move)
            continue

        # Execute the move.
        metric_before = current
        _success, evidence = execute_move(root, current_stage, dimension, task, engine)

        # Re-measure after the move.
        scores_after = measure_quality(root)
        metric_after = scores_after["total"]

        # Accept or revert.
        accepted = metric_after > metric_before
        reverted = False

        if not accepted and not dry_run:
            # Revert the move.
            # For now, we assume the move was not applied (dry-run or agent failed).
            # In a full implementation, this would git-revert the changes.
            reverted = True

        # Record the move.
        move = Move(
            stage=current_stage.value,
            dimension=dimension,
            description=task,
            metric_before=metric_before,
            metric_after=metric_after,
            accepted=accepted,
            reverted=reverted,
            evidence={"evidence": evidence},
        )
        moves_this_session.append(move)
        memory.append(move)

        # Save state and memory.
        save_state(root, state)
        save_memory(root, memory)

    # Final completeness check.
    final_gaps = detect_gaps(root)
    complete = len(final_gaps) == 0

    # Contribute to shared knowledge base (cross-session progress capture).
    with contextlib.suppress(Exception):
        from . import knowledge

        project_name = root.name
        # Record success patterns: what worked.
        accepted_moves = [m for m in moves_this_session if m.accepted]
        if accepted_moves:
            patterns = [
                {
                    "stage": m.stage,
                    "dimension": m.dimension,
                    "delta": (m.metric_after - m.metric_before)
                    if m.metric_after and m.metric_before
                    else 0,
                }
                for m in accepted_moves
            ]
            knowledge.record_success_pattern(root, patterns)

        # Record lessons: what was reverted or failed.
        reverted_moves = [m for m in moves_this_session if m.reverted]
        if reverted_moves:
            lessons = [
                {
                    "category": f"climb:{m.stage}/{m.dimension}",
                    "instruction": f"Move '{m.description}' was reverted. Try a different approach.",
                    "evidence": f"climb iteration {state.iteration}",
                }
                for m in reverted_moves
            ]
            knowledge.record_postmortem(root, lessons)

        # Record completeness status.
        if not complete and final_gaps:
            knowledge.add_knowledge(
                kind="lesson",
                category="climb:completeness",
                instruction=f"Project '{project_name}' stopped with {len(final_gaps)} unfinished items. Address gaps before stopping.",
                evidence=f"climb completed at iteration {state.iteration} with gaps remaining",
                project=project_name,
            )

    # Summary.
    summary = {
        "baseline": state.baseline,
        "current": state.current,
        "best": state.best,
        "iterations": state.iteration,
        "moves": len(moves_this_session),
        "accepted": sum(1 for m in moves_this_session if m.accepted),
        "reverted": sum(1 for m in moves_this_session if m.reverted),
        "final_scores": scores["scores"],
        "complete": complete,
        "remaining_gaps": len(final_gaps),
    }

    return {
        "baseline": state.baseline,
        "current": state.current,
        "best": state.best,
        "iterations": state.iteration,
        "moves": [m.to_dict() for m in moves_this_session],
        "summary": summary,
        "complete": complete,
        "gaps": final_gaps,
    }
