# Hill-Climb and Knowledge Base

## Overview

AAK includes two powerful systems for continuous improvement:

1. **Hill-climb** (`aak climb`): Iteratively improve codebase quality with memory and escalating agency.
2. **Knowledge base** (`~/.aak/shared/`): Cross-project learning and automatic self-improvement.

Together, they enable AAK to not just build projects, but to *learn* from every project and *improve itself* automatically.

---

## Hill-Climb

### What is it?

Hill-climbing treats codebase quality as a landscape and climbs it one measurable move at a time. Each iteration:

1. **Audit** — measure quality dimensions (tests, lint, types, security, docs).
2. **Pick** — choose the weakest dimension that memory says is worth attacking.
3. **Plan** — propose a concrete move (fix, refactor, gap-fill, novel).
4. **Execute** — run the move through the agent (or deterministically for fixes).
5. **Verify** — re-measure; the move is accepted only if the metric improved and no gate regressed. Otherwise revert completely.
6. **Record** — write the move, outcome, and metric delta to climb memory.

### Stages (escalating agency)

| Stage | Focus | Acceptance criterion | Agency |
|-------|-------|---------------------|--------|
| **fix** | Failing tests, lint errors, type errors, security findings | Objective: gate goes green | Low — deterministic fixes |
| **refactor** | Code smells, duplication, complexity, dead code | Tests stay green + quality metric improves | Medium — agent chooses moves |
| **gap** | Missing features, docs, tests, error handling | Proposed additions verified by new tests | High — agent proposes |
| **novel** | Original solutions the agent invents | Strict acceptance: measurable improvement + zero regression | Highest — agent originates |

### Usage

```bash
# Auto-escalate through stages
aak climb

# Force fix stage only
aak climb --stage fix

# Dry run: see what would be done
aak climb --dry-run --max-iters 5

# Limit iterations
aak climb --max-iters 20
```

### Quality dimensions

The climber measures five dimensions, weighted:

- **Tests** (0.4): pytest pass rate
- **Lint** (0.2): ruff cleanliness
- **Types** (0.2): mypy cleanliness
- **Security** (0.1): aegis findings
- **Docs** (0.1): wiki coverage vs modules

The total score is 0.0–1.0. The climber stops when:
- The score reaches 0.99 (near-optimal).
- A plateau is detected (no improvement in 5 iterations).
- Maximum iterations reached.

### Memory

Climb memory persists across runs in `~/.aak/<project>-<hash>/climb-memory.jsonl`. Each entry records:

```json
{
  "stage": "fix",
  "dimension": "tests",
  "description": "Fix failing tests...",
  "metric_before": 0.75,
  "metric_after": 0.82,
  "accepted": true,
  "reverted": false,
  "timestamp": 1798687735.78,
  "evidence": {}
}
```

The climber reads memory to:
- Skip moves that previously regressed.
- Prioritize move-types that historically paid off.
- Detect plateaus (no improvement in N iterations → escalate stage or stop).

---

## Knowledge Base

### What is it?

The knowledge base is a global store of lessons, patterns, and improvements that all AAK instances can read from and write to. It lives at `~/.aak/shared/knowledge.jsonl`.

### Why?

1. **Cross-project learning**: A fix that worked in project A can inform project B when it hits a similar problem.
2. **Automatic improvement**: Post-mortems and reflections automatically contribute to the shared knowledge base.
3. **Pattern recognition**: Recurring failure patterns across projects trigger systemic improvements to the AAK engine itself.

### How it works

#### Writing (automatic)

After each AAK run's post-mortem phase, lessons and success patterns are automatically recorded to the knowledge base:

```python
# In engine.postmortem():
knowledge.record_postmortem(self.project, lessons)
knowledge.record_success_pattern(self.project, patterns)
```

Each entry records:
- **kind**: "lesson", "pattern", "improvement", or "success"
- **category**: e.g. "test-fail", "scope", "io-thrash"
- **instruction**: What to do (or not do)
- **evidence**: Why this knowledge exists
- **projects**: Which projects contributed
- **occurrences**: How many times this pattern was observed

#### Reading (automatic)

At the start of every AAK run, the engine's `lessons()` method includes shared cross-project lessons:

```python
# In engine.lessons():
shared = knowledge.get_lessons_for_project(self.project)
for entry in shared:
    out.append(
        {
            "category": entry.category,
            "instruction": entry.instruction,
            "evidence": f"[shared] {entry.evidence} (seen in {len(entry.projects)} projects)",
        }
    )
```

Lessons are filtered by relevance:
- **High relevance**: Observed in this project.
- **Medium relevance**: General lesson with high occurrences (≥3).

#### Self-improvement

The knowledge base can suggest improvements to the AAK engine itself:

```python
suggestions = knowledge.suggest_engine_improvements()
```

This analyzes the knowledge base and returns suggestions like:

> "Category 'test-fail' appears in 5 projects (12 total occurrences). Consider improving the engine to prevent this failure mode."

These suggestions are for human review — the engine does not automatically modify itself.

### Safety

The knowledge base is designed to be safe:

1. **Read-only by default**: Other sessions can read lessons, but only the project that generated a lesson can write it.
2. **Filtered by relevance**: Projects only see lessons relevant to them (their own + high-occurrence general lessons).
3. **No contamination**: Lessons are tagged with project names, so cross-project insights are clearly marked.
4. **Optional**: If the knowledge base is unavailable, AAK continues to work (graceful degradation).

### API

```python
from aak import knowledge

# Add a lesson
knowledge.add_knowledge(
    kind="lesson",
    category="test-fail",
    instruction="Write tests that fail before implementation.",
    evidence="14 rejections across 3 projects",
    project="RollerRiot-EXP",
)

# Get lessons for a project
lessons = knowledge.get_lessons_for_project(Path("/path/to/project"))

# Get patterns for the climber
patterns = knowledge.get_patterns_for_climber()

# Suggest engine improvements
suggestions = knowledge.suggest_engine_improvements()
```

---

## Integration

### Climber + Knowledge Base

The hill-climber can use the knowledge base to inform move selection:

```python
# In climb.pick_dimension():
patterns = knowledge.get_patterns_for_climber()
# Use patterns to avoid moves that historically failed
```

### Engine + Knowledge Base

The engine automatically:
1. Records lessons from post-mortems.
2. Injects shared lessons into prompts.
3. Suggests improvements when patterns recur across projects.

### CLI + Knowledge Base

Future CLI commands could include:

```bash
# View shared knowledge
aak knowledge list

# Search for lessons
aak knowledge search "test-fail"

# Suggest improvements
aak knowledge suggest
```

---

## Examples

### Example 1: Cross-project learning

Project A hits a "No test file was written" rejection 14 times. The post-mortem records:

```json
{
  "kind": "lesson",
  "category": "test-fail",
  "instruction": "Write tests that fail before implementation. Check the ticket's `tests` field.",
  "evidence": "14 rejections in RollerRiot-EXP",
  "projects": ["RollerRiot-EXP"],
  "occurrences": 1
}
```

Project B hits the same issue. The engine injects the shared lesson into prompts:

```
[shared] 14 rejections in RollerRiot-EXP (seen in 1 projects)
```

Project B's agent sees the lesson and avoids the same mistake.

### Example 2: Automatic self-improvement

After 5 projects all hit the same "scope" rejection, `suggest_engine_improvements()` returns:

> "Category 'scope' appears in 5 projects (12 total occurrences). Consider improving the engine to prevent this failure mode."

A human reviews this and improves the engine's scope enforcement (e.g. better ticket validation, clearer error messages).

### Example 3: Hill-climb with memory

First climb on Project A:
- Iteration 1: fix tests (0.75 → 0.82, accepted)
- Iteration 2: fix lint (0.82 → 0.85, accepted)
- Iteration 3: fix types (0.85 → 0.85, reverted — no improvement)

Second climb on Project A (days later):
- The climber reads memory and sees that "fix types" didn't help last time.
- It prioritizes "fix tests" and "fix lint" instead.
- It reaches 0.92 in 3 iterations instead of 5.

---

## Best practices

1. **Run the climber regularly**: `aak climb --max-iters 5` after major changes.
2. **Review knowledge base suggestions**: `aak knowledge suggest` to find systemic improvements.
3. **Don't ignore plateaus**: If the climber plateaus, escalate stage or investigate manually.
4. **Trust the memory**: The climber learns from past runs; don't override it without evidence.
5. **Contribute lessons**: The knowledge base gets smarter as more projects use it.

---

## See also

- [CLI Commands](CLI-Commands) — `aak climb` and `aak install` reference
- [Learning System](Learning-System) — how AAK learns from runs
- [Architecture](Architecture) — how the knowledge base fits into the system
- [Feedback Loop](Feedback-Loop) — how user feedback improves the system

---

[← CLI Commands](CLI-Commands) · [Home](Home) · [Learning System →](Learning-System)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*