# Configuration

## aak.toml

The main configuration file. Key sections:

### [agent]

Configure your coding agent:

```toml
[agent]
cmd = ["qwen", "--yolo", "{prompt}"]
interactive_cmd = ["qwen", "-i", "{prompt}"]
persona = "backend"  # optional: backend, frontend, data, security, or custom
```

### [enforcement]

Configure what the harness enforces:

```toml
[enforcement]
think = true           # require think analysis before coding
atomicity = true       # enforce ticket atomicity (≤16 points, ≤2 files, ≤2 requirements)
aegis = true           # scan with Aegis for bad patterns
opencodifier = true    # rate implementation as stub or real
stub_gate = false      # make stub check a hard gate (default: advisory)
amortyx = true         # audit token usage
blocker_retries = 1    # retry blocked tickets once with lessons
```

### [planning]

```toml
[planning]
escalate = true  # run be-delusional skill to push goals
```

## Personas

Personas inject domain-specific guidance into every prompt. Built-in personas:

- `backend`: API, database, server-side logic
- `frontend`: UI, components, client-side
- `data`: pipelines, ETL, analytics
- `security`: auth, crypto, vulnerability scanning

Create custom personas in `personas/your-persona.md`.

## Skills

Skills are markdown files in `skills/*/SKILL.md` that guide the agent through specific tasks. The harness installs them to `~/.agents/` with `aak install`.

---

[← First Project](First-Project) · [Home](Home) · [Configuration Reference →](Configuration-Reference)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
