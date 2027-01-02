# CLI Commands

## Overview

All commands are available via `aak <command>` or `python aak.py <command>`.

## Core commands

### init

Scaffold a new project from the kit.

```bash
aak init NAME [--github] [--private|--public] [--dest DIR]
```

Options:
- `--github`: create and push a GitHub repo (requires `gh`)
- `--private`: make the repo private (default: public)
- `--public`: make the repo public (default)
- `--dest`: parent directory (default: cwd)

### run

Build autonomously, end to end.

```bash
aak run [--interview] [--dry-run]
```

Options:
- `--interview`: interview the human first (opt-in; the default is fully autonomous)
- `--assume`: deprecated; autonomous is the default
- `--dry-run`: print the plan (phases, waves, timeouts) without building

### plan

Print the build plan without building: validation results, phases, tickets with priority/complexity/deps/timeout, and the conflict-free groups the scheduler would run.

```bash
aak plan [--path DIR]
```

### status

Show planning stages and ticket states.

```bash
aak status
```

### retry

Reopen a blocked ticket.

```bash
aak retry T-004
```

### doctor

List tools on this machine into `docs/tools.md`.

```bash
aak doctor [--path DIR]
```

### install

Install `skills/` and `personas/` for your agent.

```bash
aak install [--scope global|project] [--path DIR] [--skills-dir DIR] [--personas-dir DIR]
```

Options:
- `--scope`: install scope — `global` (default, installs to `~/.agents/`) or `project` (installs to `.aak/` in project dir)
- `--path`: project directory for project scope (default: cwd)
- `--skills-dir`: custom skills directory (overrides scope)
- `--personas-dir`: custom personas directory (overrides scope)

Examples:
```bash
# Global install (default): ~/.agents/skills and ~/.agents/personas
aak install

# Project install: .aak/skills and .aak/personas in the project
aak install --scope project --path /path/to/project

# Custom directories
aak install --skills-dir /custom/skills --personas-dir /custom/personas
```

### gates

Run the project's gates and canaries once.

```bash
aak gates [--path DIR]
```

### feedback

Process user feedback from `docs/feedback.jsonl`.

```bash
aak feedback [--path DIR]
```

### visual-oracle

Run deterministic pixel checks from `docs/visual-rules.json` against screenshots.

```bash
aak visual-oracle [--path DIR] [--rules FILE] [--screenshot PATH]
```

Options:
- `--path`: project directory (default: cwd)
- `--rules`: rules file (default: `docs/visual-rules.json`)
- `--screenshot`: check a specific screenshot (repeatable; default: auto-collect from `docs/evidence/`, `shots/`, `screenshots/`)

Exit code 0 when every check passes, 1 otherwise. See [Visual Oracle](Visual-Oracle.md).

### reflect

Analyze run events and feedback; write `docs/reflections.jsonl`.

```bash
aak reflect [--path DIR]
```

### climb

Hill-climb: iteratively improve codebase quality with memory and escalating agency.

```bash
aak climb [--path DIR] [--stage fix|refactor|gap|novel] [--max-iters N] [--dry-run]
```

Options:
- `--path`: project directory (default: cwd)
- `--stage`: force a specific stage — `fix` (deterministic repairs), `refactor` (structural improvements), `gap` (missing features/docs/tests), `novel` (agent-originated solutions). Default: auto-escalate based on quality scores.
- `--max-iters`: maximum climb iterations (default: 10)
- `--dry-run`: audit and plan but do not execute moves

The climber measures quality across dimensions (tests, lint, types, security, docs), picks the weakest dimension, plans a move, executes it, and accepts or reverts based on measurable improvement. Memory persists across runs in `~/.aak/<project>-<hash>/climb-memory.jsonl`.

Examples:
```bash
# Auto-escalate through stages
aak climb

# Force fix stage only
aak climb --stage fix

# Dry run: see what would be done
aak climb --dry-run --max-iters 5
```

## API and MCP

### serve

Start HTTP API server.

```bash
aak serve [--host HOST] [--port PORT] [--path DIR]
```

Options:
- `--host`: bind address (default: 127.0.0.1)
- `--port`: bind port (default: 8765)
- `--path`: project directory (default: cwd)

### mcp

Start MCP server (JSON-RPC over stdin/stdout).

```bash
aak mcp [--path DIR]
```

## GitHub operations

### github

GitHub operations: status, cleanup, release, extract, cherry-pick, merge-gate, babysit.

```bash
aak github ACTION [--path DIR] [options]
```

Actions:
- `status`: repo/PR/branch state
- `cleanup`: delete merged branches + close stale PRs
- `release`: create a release from the next tag
- `extract`: list commits
- `cherry-pick`: cherry-pick a commit (needs `--commit`)
- `merge-gate`: check if a PR is ready to merge (needs `--pr`)
- `babysit`: watch a PR until ready or action needed (needs `--pr`)

Options:
- `--commit`: commit hash for cherry-pick
- `--tag`: tag for release (default: computed next tag)
- `--days`: stale PR threshold in days (default: 30)
- `--pr`: PR number for merge-gate/babysit
- `--interval`: babysit poll interval in seconds (default: 60)
- `--timeout`: babysit timeout in seconds (default: 3600)

## Tooling

### tools

Check availability of extended tooling (sandbox, browser, vision, 3D).

```bash
aak tools
```

## Red team

### redteam.run

Run the adversarial harness.

```bash
python3 -m redteam.run [--iterate N] [--apply] [--sandbox] [--ledger FILE]
```

Options:
- `--iterate`: number of hill-climb iterations (default: 3)
- `--apply`: apply defenses to `aak/gates.py` (default: probe mode, restores on exit)
- `--sandbox`: run gates in sandbox (requires bwrap)
- `--ledger`: write iteration metrics to JSON file

---

[← Configuration Reference](Configuration-Reference) · [Home](Home) · [Architecture →](Architecture)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
