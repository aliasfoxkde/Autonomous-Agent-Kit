# Contributing

The kit is three things: the driver (`aak/`, `aak.py`), the contract (`AGENTS.md`,
`skills/`, `personas/`), and the checks (`aak/gates.py`, `selftest.py`).

## Ground rules

- Every check is deterministic code. Never add a check that asks a model for an opinion.
- Every guard change needs a scenario in `selftest.py` that proves it fires.
- Skills are short rewrites for a small model; keep them under one screen.
- No status claims ("done", "works", "production ready") in code or docs; the
  driver writes all status.

## Workflow

1. Fork or branch; keep each change to one concern.
2. `python selftest.py` must pass — all scenarios, not just yours.
3. Prefix your PR title: `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `ci:`, `chore:`.
4. For fixes, describe the root cause in the PR template, not just the symptom.

## Layout

| Path | What lives there |
|---|---|
| `aak/` | driver: core helpers, engine state machine, gates |
| `aak.py` | entry point; `aak/cli.py` holds the commands |
| `skills/*/SKILL.md` | one skill per step, injected into every prompt |
| `personas/*.md` | domain personas, injected when `agent.persona` is set |
| `selftest.py` | scripted fake agent proving the guards |
| `.github/` | CI, templates, dependabot, security policy |