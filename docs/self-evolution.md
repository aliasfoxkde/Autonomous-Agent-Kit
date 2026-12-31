# Self-Evolution Architecture

Insights from recent research (2025-2026) applied to the Autonomous Agent Kit.

## Research sources

- **Autogenesis Protocol (AGP)**: Decouples what evolves from how evolution occurs. Models prompts, agents, tools, environments, and memory as versioned resources with auditable lineage and rollback.
- **Self-Evolving Agent Harness**: Revises scaffolding (prompts, memory, workflows, executable components) while keeping model weights fixed. Feedback-driven: accepted revisions persist across runs.
- **OpenLoopEvolve (OLE)**: Represents observation, planning, memory, action, verification, recovery, stopping, and budget control as portable policy assets with versions and lineages. Champion-Challenger paired evaluation with robust release and rollback.
- **SEA (Self-Evolving Agents with Anytime-Valid Certificates)**: Confines self-modification to a small steering adapter and versioned harness around a frozen base model. Admits modifications only through an anytime-valid gate with auditable certificates.

## Key patterns adopted by AAK

### 1. Versioned harness (from SEA + AGP)

The AAK's skills, gates, and engine are the "harness" (L2 in SEA's architecture). The model is frozen (L0). Improvements to the harness are:
- Proposed as a diff (the move in hill-climb).
- Evaluated against gates (the anytime-valid gate equivalent).
- Committed with lineage (git history + climb-memory.jsonl).
- Rollback-able (git revert + state restoration).

### 2. Champion-Challenger evaluation (from OLE)

The hill-climb loop implements champion-challenger:
- **Champion**: current best score.
- **Challenger**: the proposed move.
- **Evaluation**: measure_quality() after the move.
- **Decision**: accept if better, revert if worse or equal.

### 3. Completeness as a stopping policy (from OLE's stopping control)

The climb loop's stopping condition is no longer just "metric stopped moving." It now requires:
- Metric plateau (quality saturated), AND
- No gaps (feature-complete), OR
- Hard cap reached (plateau >= 8).

This prevents the "stops early" failure where quality is high but features are missing.

### 4. Experience distillation (from Mem2Evolve)

The AAK's knowledge base (`knowledge.jsonl`) and lessons (`lessons.jsonl`) serve as experience distillation:
- Each climb move records evidence.
- Reflections extract patterns.
- The next session loads accumulated knowledge.

### 5. Resource substrate (from AGP's RSPL)

The AAK models its evolvable resources:
- **Prompts**: skills/ directory (versioned in git).
- **Tools**: aak/ modules (versioned in git).
- **Memory**: state home (~/.aak/<project>/).
- **Environment**: aak.toml configuration.
- **Gates**: aak.gates.toml (versioned in git).

Each has explicit state, lifecycle, and versioned interfaces (git + file-based state).

## Improvement roadmap

Based on the research, these AAK improvements are identified:

1. **Policy lineage tracking**: Record which skill/gate version produced which climb result. Currently implicit in git; could be explicit in climb-state.json.
2. **Online vs offline evolution**: OLE distinguishes online (feedback from live operation) from offline (search from archived traces). The AAK's `reflect` command is offline; a future `evolve` command could do online adaptation.
3. **Trust-region constraints**: SEA limits policy delta magnitude. The AAK's atomicity budget (ATOMICITY_MAX) serves a similar role for ticket size.
4. **Verifier-in-the-loop**: SEA uses best-of-N and self-authored oracles. The AAK's gate system is the verifier; could be extended with self-authored regression tests.
5. **Rollback certificates**: SEA emits auditable certificates for each modification. The AAK's climb-memory.jsonl serves this role; could be formalized with pass/fail certificates per move.