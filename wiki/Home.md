# Autonomous Agent Kit Wiki

AAK is a build harness for local coding models: it drives a model through research, spec, design, scaffold, tickets, tests, code, review and audit — one fresh session per step — and undoes any step that fails its deterministic checks. Autonomous by default; feedback after the fact improves the project and the system.

Start with the [README](https://github.com/aliasfoxkde/Autonomous-Agent-Kit#readme) for a quick start, then pick a path below.

## Getting started

- [Installation](Installation) — requirements, pip install, Docker
- [First Project](First-Project) — init, configure, run
- [Configuration](Configuration) — aak.toml, personas, skills
- [Configuration Reference](Configuration-Reference) — every field and environment variable

## Core concepts

- [Architecture](Architecture) — driver, gates, skills, state, worktree
- [Gates and Checks](Gates-and-Checks) — hygiene, claims, scope, protected, canaries
- [Visual Oracle](Visual-Oracle) — deterministic pixel checks against screenshots
- [Enforcement](Enforcement) — what is enforced in code, and the limits
- [Tickets and Escalation](Tickets-and-Escalation) — priority, complexity, phases, delusional goals
- [Parallel Execution](Parallel-Execution) — waves, worktrees, conflict-free groups, dynamic timeouts
- [Skills and Personas](Skills-and-Personas) — the skills and personas
- [Stack Selection](Stack-Selection) — deterministic stack decision table

## Going deeper

- [Learning System](Learning-System) — lessons, patterns, domain detection, loop protection
- [Hill-Climb and Knowledge Base](Hill-Climb-and-Knowledge-Base) — iterative improvement, cross-project learning, automatic self-improvement
- [Feedback Loop](Feedback-Loop) — audit feedback improves project and system
- [Red Team Harness](Red-Team-Harness) — adversarial attacks on the gates
- [Optional Tools](Optional-Tools) — REA, Aegis, OpenCodifier, Amortyx, sandbox tooling
- [Custom Skills](Custom-Skills) — write your own skills

## Reference

- [CLI Commands](CLI-Commands) — every command and flag
- [API and MCP](API-and-MCP) — HTTP API and MCP server
- [Docker Deployment](Docker-Deployment) — containerized runs

## Help

- [Troubleshooting](Troubleshooting) — common issues and fixes
- [FAQ](FAQ) — questions and answers

---

[Installation →](Installation)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
