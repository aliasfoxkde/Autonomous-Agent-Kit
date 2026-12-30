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
1. Interview you (or skip with `--assume`)
2. Research, spec, design, scaffold
3. Generate tickets
4. Build each ticket: think → tests → implement → gates → review → commit
5. Audit and postmortem

## Monitor progress

```bash
aak status
```

## Resume after interruption

```bash
aak run
```

The harness picks up where it left off.

## Next steps

- [Configuration](Configuration)
- [CLI Commands](CLI-Commands)
