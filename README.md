# AAK: Autonomous Agent Kit

A build harness for local coding models. Describe an application; the model builds it **autonomously** — research, spec, design, scaffold, tickets, tests, code, review, audit — one fresh session per step, with a Python driver that undoes any step that fails its deterministic checks. Any language; only the harness is Python.

**Autonomous by default.** No human in the loop. Review the finished work, give feedback, and the system improves both the project and itself.

```
grill (autonomous) → research → spec → design → scaffold → tickets → escalate
  → per ticket: think → failing tests → implement → gates → review → commit
  → audit → reflect → postmortem → REPORT.md (written by Python, not the model)
```

The build runs in a **git worktree**: your checkout stays at its last good state, and a passing run is fast-forwarded back into your branch.

## Getting started

```bash
git clone https://github.com/aliasfoxkde/Autonomous-Agent-Kit.git
cd Autonomous-Agent-Kit
pip install -e .                  # gives you the `aak` command (or run: python aak.py <command>)

aak init myapp --github           # scaffold; --github creates and pushes a repo (needs gh)
cd myapp
# 1. Edit [agent] in aak.toml          → wiki/Configuration
# 2. Write your idea in docs/idea.md
aak run                           # fully autonomous; --interview to involve a human
```

Requirements: Python 3.11+, git, and a local coding agent that can edit files and run commands. **Run it in a container or VM** — the agent commands auto-approve every action.

## Quick reference

| Command | What it does |
|---|---|
| `aak init NAME [--github]` | scaffold a new project |
| `aak run [--interview]` | build autonomously (interview is opt-in) |
| `aak status` | planning stages and ticket states |
| `aak retry T-004` | reopen a blocked ticket |
| `aak feedback` | process user feedback from `docs/feedback.jsonl` |
| `aak reflect` | analyze run events and extract lessons |
| `aak gates` | run the project's gates and canaries once |
| `aak doctor` | list tools on this machine into `docs/tools.md` |
| `aak install` | install skills and personas into `~/.agents/` |
| `aak serve` / `aak mcp` | HTTP API / MCP server |
| `aak github ACTION` | repo, PR and release operations |

Full reference: [CLI Commands](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/CLI-Commands)

## Features

- **Deterministic gates** — hygiene, claims, scope, protected files, canaries. No model opinions in checks. → [Gates and Checks](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Gates-and-Checks)
- **Enforcement** — think analysis, ticket atomicity, Aegis, OpenCodifier, Amortyx. → [Enforcement](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Enforcement)
- **Learning system** — post-mortem lessons, triage-driven improvement, success patterns, domain detection, loop/spiral protection. → [Learning System](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Learning-System)
- **Engine-level caching** — Aegis scans and OpenCodifier decisions cached by content digest; unchanged files skip re-scanning. → [Optional Tools](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Optional-Tools)
- **Feedback loop** — audit feedback improves the project and the system itself. → [Feedback Loop](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Feedback-Loop)
- **Skills and personas** — 30 skills, 7 domain personas. → [Skills and Personas](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Skills-and-Personas)
- **Red team harness** — attacks its own gates, hill-climbs defenses. → [Red Team Harness](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Red-Team-Harness)
- **API and MCP** — HTTP API and MCP server for remote control. → [API and MCP](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/API-and-MCP)
- **Docker** — containerized runs for isolation. → [Docker Deployment](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Docker-Deployment)

## Documentation

Everything lives in the [wiki](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki):

| | |
|---|---|
| **Start here** | [Installation](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Installation) · [First Project](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/First-Project) · [Configuration](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Configuration) |
| **Concepts** | [Architecture](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Architecture) · [Gates and Checks](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Gates-and-Checks) · [Enforcement](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Enforcement) · [Tickets and Escalation](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Tickets-and-Escalation) · [Skills and Personas](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Skills-and-Personas) |
| **Going deeper** | [Learning System](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Learning-System) · [Feedback Loop](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Feedback-Loop) · [Red Team Harness](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Red-Team-Harness) · [Optional Tools](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Optional-Tools) · [Custom Skills](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Custom-Skills) |
| **Reference** | [CLI Commands](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/CLI-Commands) · [Configuration Reference](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Configuration-Reference) · [API and MCP](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/API-and-MCP) · [Docker Deployment](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Docker-Deployment) |
| **Help** | [Troubleshooting](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Troubleshooting) · [FAQ](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/FAQ) |

In-repo docs: [`docs/redteam.md`](docs/redteam.md) (methodology) · [`docs/REFERENCES.md`](docs/REFERENCES.md) (upstream skill sources) · [`AGENTS.md`](AGENTS.md) (agent contract) · [`.github/CONTRIBUTING.md`](.github/CONTRIBUTING.md) (contributing).

## License

MIT — see [LICENSE](LICENSE).
