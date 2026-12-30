# Configuration Reference

## aak.toml

The main configuration file. All paths are relative to the project root.

### [agent]

Configure your coding agent.

```toml
[agent]
cmd = ["qwen", "--yolo", "{prompt}"]
interactive_cmd = ["qwen", "-i", "{prompt}"]
persona = "backend"
```

Fields:
- `cmd`: command to run the agent (required)
- `interactive_cmd`: command for interactive mode (optional)
- `persona`: domain persona to inject (optional)
- `json_pipe`: set to `true` if the agent expects JSON on stdin (optional)

Placeholders:
- `{prompt}`: the full prompt (may be too long for command line)
- `{short}`: a short prompt (agent must read `~/.aak` for details)

### [enforcement]

Configure what the harness enforces.

```toml
[enforcement]
think = true
atomicity = true
aegis = true
opencodifier = true
stub_gate = false
amortyx = true
blocker_retries = 1
```

Fields:
- `think`: require think analysis before coding (default: true)
- `atomicity`: enforce ticket atomicity (default: true)
  - ≤16 complexity points
  - ≤2 files
  - ≤2 requirements
- `aegis`: scan with Aegis for bad patterns (default: true, requires `aegis` CLI)
- `opencodifier`: rate implementation as stub or real (default: true, requires `opencodifier` CLI)
- `stub_gate`: make stub check a hard gate (default: false; only enable with reliable model)
- `amortyx`: audit token usage (default: true, requires `amortyx` CLI)
- `blocker_retries`: retry blocked tickets once with lessons (default: 1)

### [planning]

Configure planning stages.

```toml
[planning]
escalate = true
```

Fields:
- `escalate`: run be-delusional skill to push goals (default: true)

### [gates]

Configure custom gates.

```toml
[[gate]]
name = "lint"
cmd = ["ruff", "check", "."]
canary_path = "src/bad.py"
canary_text = "def bad():"
```

Fields:
- `name`: gate name (required)
- `cmd`: command to run (required)
- `canary_path`: file with planted defect (required)
- `canary_text`: text that must be caught (required)

## Personas

Personas are markdown files in `personas/`.

### Built-in personas

- `backend`: API, database, server-side logic
- `frontend`: UI, components, client-side
- `data`: pipelines, ETL, analytics
- `security`: auth, crypto, vulnerability scanning

### Custom persona format

```markdown
# Persona Name

You are an expert in [domain]. When building:
- [guidance 1]
- [guidance 2]
- [guidance 3]
```

## Skills

Skills are markdown files in `skills/*/SKILL.md`.

### Skill structure

```markdown
# Skill Name

## Contract

What the agent must do.

## Steps

1. Step 1
2. Step 2

## Examples

### Good example
...

### Bad example
...
```

## Environment variables

- `AAK_KIT`: path to kit checkout (if not running from kit directory)
- `GHIDRA_INSTALL_DIR`: Ghidra installation directory
- `IDA_PATH`: IDA installation directory

---

[← Configuration](Configuration) · [Home](Home) · [CLI Commands →](CLI-Commands)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
