# First Project

## Initialize

```bash
aak init myapp --github
cd myapp
```

The `--github` flag creates and pushes a GitHub repo (requires `gh` CLI).

## Configure the agent

Edit `[agent]` in `aak.toml`:

```toml
# Qwen Code
cmd = ["qwen", "--yolo", "{prompt}"]
interactive_cmd = ["qwen", "-i", "{prompt}"]

# OpenCode
cmd = ["opencode", "run", "--auto", "{prompt}"]
interactive_cmd = ["opencode", "--prompt", "{prompt}"]

# Agent Zero Lite
cmd = ["a0", "--isolated", "pipe"]
interactive_cmd = ["a0"]
json_pipe = true
```

## Write your idea

Edit `docs/idea.md` with what you want to build.

## Run

```bash
aak run
```

The harness will:
1. Work autonomously: research, spec, design, scaffold (use `--interview` to involve a human first)
2. Generate tickets
3. Build each ticket: think → tests → implement → gates → review → commit
4. Audit, reflect, postmortem

## Monitor progress

```bash
aak status
```

## Resume after interruption

```bash
aak run
```

The harness picks up where it left off.

---

[← Installation](Installation) · [Home](Home) · [Configuration →](Configuration)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
