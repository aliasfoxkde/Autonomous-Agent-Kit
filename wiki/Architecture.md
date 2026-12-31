# Architecture

## Overview

AAK is a state machine that drives a local coding model through a gated build process. The driver (Python) decides what happens next; the model only does one step at a time.

## Components

### Driver (`aak/engine.py`)

The state machine. Manages:
- Planning stages (research, spec, design, scaffold, tickets, escalate)
- Ticket execution (think → tests → implement → gates → review → commit)
- State persistence in `~/.aak/<project>/state.json`
- Event logging in `~/.aak/<project>/events.jsonl`
- Learning (postmortem, success patterns, domain detection)

### Gates (`aak/gates.py`)

Deterministic checks that run after each step:
- **Hygiene**: no lint suppressions, stubs, or skipped tests
- **Claims**: no unproven status claims ("production ready", "fully tested")
- **Scope**: only allowed files changed
- **Protected**: driver, skills, gates not edited
- **Canaries**: planted defects prove gates can fail

### Skills (`skills/*/SKILL.md`)

Markdown instructions that guide the agent through specific tasks:
- `grill`: autonomous intake (interview is opt-in)
- `research`: investigate the problem space
- `spec`: write the specification
- `design`: create the design
- `scaffold`: set up the project structure
- `tickets`: generate atomic tickets
- `think`: analyze before coding
- `tdd`: write failing tests first
- `implement`: write the code
- `code-review`: review the implementation
- `audit`: final quality check

### Personas (`personas/*.md`)

Domain-specific guidance injected into every prompt:
- `backend`: API, database, server-side
- `frontend`: UI, components, client-side
- `data`: pipelines, ETL, analytics
- `security`: auth, crypto, vulnerability scanning

## Build flow

```
grill (autonomous) → research → spec → design → scaffold → tickets → escalate
   → per ticket: think → failing tests → implement → gates → review → commit
   → audit → reflect → postmortem → REPORT.md
```

Each step runs in a fresh agent session. The driver validates the output and undoes any step that fails its checks.

## State management

State lives in `~/.aak/<project>/`:
- `state.json`: planning stages, ticket states, decisions
- `events.jsonl`: structured event log for learning
- `aak.log`: human-readable log
- `lessons.jsonl`: postmortem lessons
- `patterns.jsonl`: success patterns
- `cache/`: content-digest-keyed cache for expensive checks (Aegis scans, OpenCodifier decisions); unchanged inputs reuse stored results

## Worktree isolation

The build runs in a git worktree. Your checkout stays at its last good state; a passing run is fast-forwarded back into your branch.

## Parallel execution

When `[enforcement] parallel = true`, the scheduler (`aak/scheduler.py`) runs independent tickets at the same time. Tickets in the same phase with no file conflicts run concurrently in separate git worktrees; tickets with dependencies wait for their prerequisites. Dynamic timeouts scale by complexity and file count. See [Parallel Execution](Parallel-Execution) for the full model.

## Plan validation

Before the first build, `aak/validate.py` checks the plan for dependency cycles, cross-phase dependencies, and files that do not exist and are not created by an earlier ticket. A bad plan is caught before any tokens are spent building it. `aak plan` prints the same checks without building.

---

[← CLI Commands](CLI-Commands) · [Home](Home) · [Gates and Checks →](Gates-and-Checks)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
