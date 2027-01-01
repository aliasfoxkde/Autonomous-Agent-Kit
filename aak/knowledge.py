"""Shared knowledge base: cross-project learning and improvement.

The knowledge base is a global store of lessons, patterns, and improvements
that all AAK instances can read from and write to. This enables:

1. **Cross-project learning**: A fix that worked in project A can inform
   project B when it hits a similar problem.
2. **Automatic improvement**: Post-mortems and reflections automatically
   contribute to the shared knowledge base.
3. **Pattern recognition**: Recurring failure patterns across projects
   trigger systemic improvements to the AAK engine itself.

The knowledge base lives at ``~/.aak/shared/`` and is read at the start of
every AAK run. Lessons are injected into prompts; patterns inform the
climber's move selection; improvements are suggested to the engine.
"""

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Note: state_dir is not used here; the knowledge base is global, not per-project.


@dataclass
class KnowledgeEntry:
    """One entry in the shared knowledge base."""

    kind: str  # "lesson", "pattern", "improvement", "success"
    category: str  # e.g. "test-fail", "scope", "io-thrash"
    instruction: str  # What to do (or not do)
    evidence: str  # Why this knowledge exists
    projects: list[str] = field(default_factory=list)  # Which projects contributed
    timestamp: float = field(default_factory=time.time)
    occurrences: int = 1  # How many times this pattern was observed

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


def knowledge_base_dir() -> Path:
    """The shared knowledge base directory.

    Respects AAK_STATE_HOME for testing isolation.
    """
    import os

    base = Path(os.environ.get("AAK_STATE_HOME", Path.home() / ".aak")) / "shared"
    base.mkdir(parents=True, exist_ok=True)
    return base


def load_knowledge() -> list[KnowledgeEntry]:
    """Load all entries from the shared knowledge base."""
    path = knowledge_base_dir() / "knowledge.jsonl"
    if not path.is_file():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                entries.append(KnowledgeEntry.from_dict(json.loads(line)))
            except (json.JSONDecodeError, TypeError, KeyError):
                continue  # Skip malformed lines.
    return entries


def save_knowledge(entries: list[KnowledgeEntry]):
    """Save all entries to the shared knowledge base."""
    path = knowledge_base_dir() / "knowledge.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps(entry.to_dict()) + "\n")


def add_knowledge(
    kind: str,
    category: str,
    instruction: str,
    evidence: str,
    project: str | None = None,
):
    """Add a new entry to the shared knowledge base.

    If an entry with the same category already exists, increment its
    occurrence count and add the project to its list.
    """
    entries = load_knowledge()

    # Look for an existing entry with the same category.
    for entry in entries:
        if entry.category == category and entry.kind == kind:
            entry.occurrences += 1
            if project and project not in entry.projects:
                entry.projects.append(project)
            save_knowledge(entries)
            return

    # No existing entry; add a new one.
    entry = KnowledgeEntry(
        kind=kind,
        category=category,
        instruction=instruction,
        evidence=evidence,
        projects=[project] if project else [],
    )
    entries.append(entry)
    save_knowledge(entries)


def get_lessons_for_project(project_root: Path) -> list[KnowledgeEntry]:
    """Get lessons relevant to this project from the shared knowledge base.

    Returns lessons that:
    - Were observed in this project (high relevance).
    - Were observed in other projects but are general (medium relevance).
    - Have high occurrence counts (strong signal).
    """
    project_name = project_root.name
    entries = load_knowledge()

    relevant = []
    for entry in entries:
        if entry.kind != "lesson":
            continue
        # High relevance: observed in this project.
        # Medium relevance: general lesson with high occurrences.
        if project_name in entry.projects or entry.occurrences >= 3:
            relevant.append(entry)

    # Sort by occurrence count (highest first).
    relevant.sort(key=lambda e: -e.occurrences)
    return relevant


def get_patterns_for_climber() -> list[KnowledgeEntry]:
    """Get patterns relevant to the hill-climber from the shared knowledge base.

    Patterns inform move selection: if a certain type of move has historically
    failed across projects, the climber should avoid it or escalate stage.
    """
    entries = load_knowledge()
    return [e for e in entries if e.kind == "pattern"]


def get_improvements() -> list[KnowledgeEntry]:
    """Get suggested improvements to the AAK engine itself.

    These are systemic improvements discovered through cross-project analysis.
    For example, if 5 projects all hit the same "No test file was written"
    error, that's a signal that the engine's retry logic needs improvement.
    """
    entries = load_knowledge()
    return [e for e in entries if e.kind == "improvement"]


def record_postmortem(project_root: Path, lessons: list[dict]):
    """Record lessons from a post-mortem to the shared knowledge base.

    Called automatically after each AAK run's post-mortem phase.
    """
    project_name = project_root.name
    for lesson in lessons:
        category = lesson.get("category", "unknown")
        instruction = lesson.get("instruction", "")
        evidence = lesson.get("evidence", "")
        add_knowledge(
            kind="lesson",
            category=category,
            instruction=instruction,
            evidence=evidence,
            project=project_name,
        )


def record_success_pattern(project_root: Path, patterns: list[dict]):
    """Record success patterns to the shared knowledge base.

    Called automatically after each AAK run's post-mortem phase.
    """
    project_name = project_root.name
    for pattern in patterns:
        category = pattern.get("category", "unknown")
        instruction = pattern.get("instruction", "")
        evidence = pattern.get("evidence", "")
        add_knowledge(
            kind="success",
            category=category,
            instruction=instruction,
            evidence=evidence,
            project=project_name,
        )


def suggest_engine_improvements() -> list[str]:
    """Analyze the knowledge base and suggest improvements to the AAK engine.

    This is the "automatic self-improvement" mechanism: if certain failure
    patterns recur across many projects, the engine itself should be improved
    to prevent those failures.

    Returns a list of suggested improvements (for human review).
    """
    entries = load_knowledge()
    suggestions = []

    # Group by category.
    by_category: dict[str, list[KnowledgeEntry]] = {}
    for entry in entries:
        if entry.category not in by_category:
            by_category[entry.category] = []
        by_category[entry.category].append(entry)

    # Check for high-occurrence patterns.
    for category, entries_list in by_category.items():
        total_occurrences = sum(e.occurrences for e in entries_list)
        project_count = len({p for e in entries_list for p in e.projects})

        # If a pattern appears in 3+ projects or 5+ times, suggest improvement.
        if project_count >= 3 or total_occurrences >= 5:
            suggestions.append(
                f"Category '{category}' appears in {project_count} projects "
                f"({total_occurrences} total occurrences). "
                f"Consider improving the engine to prevent this failure mode."
            )

    return suggestions
