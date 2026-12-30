# Tickets and Escalation

How work is cut into tickets, how the driver orders it, and how the escalation stage pushes goals.

## Tickets: priority, complexity, phases

Tickets in `docs/tickets.json` may carry planning fields the driver orders by:

- `priority`: `P1`, `P2` (default) or `P3`
- `complexity`: `S`, `M` or `L`
- `phase`: an integer; lower phases build first

The driver picks the next ticket by `(phase, priority, id)` after its dependencies are done. The [tickets skill](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/blob/main/skills/tickets/SKILL.md) tells the model to fill these in.

### Atomicity budget

Tickets are enforced atomic: ≤16 complexity points, ≤2 files, ≤2 requirements. A ticket above the budget is rejected and split. See [Enforcement](Enforcement).

## Escalation: delusional goals, locked invariants

After tickets are written, the `escalate` stage runs the `be-delusional` skill: each ticket's goal is pushed by an order of magnitude on one axis (metric leap, radical subtraction, total systematization, or exhaustive proof) and written to `docs/escalations.json` with:

- a concrete target (a number or universal quantifier)
- a hard invariant (the locked tests and gates keep passing; no protected file changes)
- a proof bar

The driver validates the file deterministically — one entry per ticket, non-empty invariant and proof — and appends the escalation to every brief the agent gets for that ticket. The escalation forces bigger work; the invariant and gates keep it honest.

Set `planning.escalate = false` in `aak.toml` to build the plain ticket goals instead.

## Related

- [Gates and Checks](Gates-and-Checks) — what validates each step
- [Enforcement](Enforcement) — atomicity and the full enforcement table
- [Skills and Personas](Skills-and-Personas) — the skills that produce tickets

---

[← Enforcement](Enforcement) · [Home](Home) · [Skills and Personas →](Skills-and-Personas)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
