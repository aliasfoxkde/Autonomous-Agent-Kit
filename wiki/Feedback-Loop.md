# Feedback Loop

The system is autonomous by default: you review the finished work, not the process. Feedback you give afterwards improves both the project and the system itself — the kit refines over time.

## Workflow

1. **Build runs autonomously** — `aak run` completes end-to-end; `REPORT.md` is written by the driver.
2. **You audit** — review the work and write feedback to `docs/feedback.jsonl`.
3. **The system processes it** — `aak feedback` implements fixes; `aak reflect` extracts lessons.
4. **Lessons feed the next run** — deterministic lessons are injected into every prompt.

## Providing feedback

One JSON object per line in `docs/feedback.jsonl`:

```json
{"timestamp": 1234567890, "ticket": "T-001", "category": "quality", "severity": "high", "description": "The error handling is too generic", "resolution": "", "lesson": "", "system_improvement": ""}
```

| Field | Meaning |
|---|---|
| `ticket` | the ticket the feedback is about (optional) |
| `category` | `quality`, `performance`, `accuracy`, `security`, … |
| `severity` | `critical`, `high`, `medium`, `low` |
| `description` | what is wrong, in your words |
| `resolution` | filled in when the fix lands |
| `lesson` | what could have been done better to avoid this |
| `system_improvement` | how the kit itself should change |

## Processing feedback

```bash
aak feedback          # process docs/feedback.jsonl: fix the project, fill in resolutions
aak reflect           # analyze run events + feedback, write docs/reflections.jsonl
```

`aak reflect` derives reflections deterministically from observed events (rejection categories, hotspots) — no model opinions.

## Reflections

Each line in `docs/reflections.jsonl`:

```json
{"timestamp": 1234567890, "run_id": "abc123", "category": "quality", "root_cause": "Why this happened", "prevention": "How to prevent this in the future", "system_change": "What to change in the system"}
```

## System self-improvement

The `system-refine` skill analyzes reflection patterns and proposes improvements to:

- **Skills** — update instructions based on recurring feedback
- **Gates** — add new gates or tighten existing ones
- **Engine** — optimize workflow based on patterns
- **Quality loop** — add new detectors or fixes

Proposals land in `docs/system-improvements.jsonl` with status `proposed`, `applied` or `rejected`. Every applied change is validated against the full test suite (`selftest.py`, `dogfood.py`, redteam hill-climb) before it stays.

## Related skills

- [`audit-feedback`](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/blob/main/skills/audit-feedback/SKILL.md) — process feedback, fix the project, extract lessons
- [`reflect`](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/blob/main/skills/reflect/SKILL.md) — analyze events, write reflections
- [`system-refine`](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/blob/main/skills/system-refine/SKILL.md) — propose and validate system changes

## Related

- [Learning System](Learning-System) — the deterministic learning that runs on every build
- [CLI Commands](CLI-Commands) — `feedback` and `reflect` command reference

---

[← Learning System](Learning-System) · [Home](Home) · [Red Team Harness →](Red-Team-Harness)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
