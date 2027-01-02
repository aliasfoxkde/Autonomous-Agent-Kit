# AAK: Autonomous Agent Kit

A build harness for local coding models. Describe an application; the model builds it **autonomously** — research, spec, design, scaffold, tickets, tests, code, review, audit — one fresh session per step, with a Python driver that undoes any step that fails its deterministic checks. Any language; only the harness is Python.

**Autonomous by default.** No human in the loop. Review the finished work, give feedback, and the system improves both the project and itself.

## Navigation

- [Features](docs/FEATURES.md) — what the kit does: gates, enforcement, learning, caching, parallel execution, red team, API
- [Installation](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Installation) — requirements, pip install, Docker
- [First Project](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/First-Project) — init, configure, run your first build
- [Configuration](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Configuration) — aak.toml, personas, skills, enforcement flags
- [Architecture](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Architecture) — driver, gates, state, worktree, parallel execution
- [CLI Commands](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/CLI-Commands) — every command and flag
- [API and MCP](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/API-and-MCP) — HTTP API and MCP server for remote control
- [Docker Deployment](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Docker-Deployment) — containerized runs for isolation
- [Troubleshooting](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Troubleshooting) — common issues and fixes
- [FAQ](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/FAQ) — questions and answers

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
| `aak visual-oracle` | run pixel checks from `docs/visual-rules.json` |
| `aak doctor` | list tools on this machine into `docs/tools.md` |
| `aak install` | install skills and personas into `~/.agents/` |
| `aak serve` / `aak mcp` | HTTP API / MCP server |
| `aak github ACTION` | repo, PR and release operations |

## License

MIT — see [LICENSE](LICENSE).
