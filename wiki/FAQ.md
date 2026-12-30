# FAQ

## General

### What is AAK?

AAK (Autonomous Agent Kit) is a build harness for local coding models. It drives a model through research, spec, design, scaffold, tickets, tests, code, review and audit, one fresh session per step, and undoes any step that fails its checks.

### What languages can I build with?

Any language. The harness is Python, but the application can be in any language.

### Do I need a specific agent?

No. AAK works with any local coding agent that can edit files and run commands. Tested with Qwen Code, OpenCode, and Agent Zero Lite.

### Is this a security boundary?

No. An agent with a shell can reach the driver's state in `~/.aak` or anything else you can. These guards stop shortcuts, not a hostile program. Run in a container or VM.

## Configuration

### How do I change the agent?

Edit `[agent]` in `aak.toml`:
```toml
[agent]
cmd = ["your-agent", "{prompt}"]
```

### What are personas?

Personas inject domain-specific guidance into every prompt. Built-in: backend, frontend, data, security. Create custom personas in `personas/`.

### Can I disable enforcement?

Yes, in `[enforcement]` in `aak.toml`. But the harness is designed to enforce quality; disabling enforcement may produce poor results.

## Building

### How do I resume after interruption?

Run `aak run` again. The harness picks up where it left off.

### What if a ticket is blocked?

Retry with lessons: `aak retry T-004` then `aak run`. The harness injects lessons from the post-mortem.

### Can I run multiple projects?

Yes. Each project has its own state in `~/.aak/<project>/`.

### How do I add more tickets?

Edit `docs/tickets.json` and run `aak run` again.

## Gates

### What gates are there?

- Hygiene: no lint suppressions, stubs, skipped tests
- Claims: no unproven status claims
- Scope: only allowed files changed
- Protected: driver, skills, gates not edited
- Canaries: planted defects prove gates can fail

### Can I add custom gates?

Yes, in `[gates]` in `aak.toml`:
```toml
[[gate]]
name = "lint"
cmd = ["ruff", "check", "."]
canary_path = "src/bad.py"
canary_text = "def bad():"
```

### What if gates are too strict?

Edit `aak/gates.py` to adjust patterns. Run `python selftest.py` to verify.

## Learning

### How does learning work?

The harness learns from every run:
- Post-mortem: analyzes rejection patterns, writes lessons
- Success patterns: extracts patterns from completed tickets
- Domain detection: detects ticket domain, injects guidance
- Loop/spiral protection: detects repeated failures, escalates interventions

All learning is deterministic: no model opinions, only observed events and fixed responses.

### Where is learning data stored?

In `~/.aak/<project>/`:
- `lessons.jsonl`: postmortem lessons
- `patterns.jsonl`: success patterns
- `events.jsonl`: structured event log

## Red team

### What is the red team harness?

An adversarial system that attacks the kit's own gates to find evasions, then hardens them. Run `python3 -m redteam.run --iterate 3 --apply`.

### How many attack strategies are there?

31 strategies across 12 classes (unicode normalization, path traversal, config injection, markdown/code blocks, import hooks, etc.).

### What if I find a new evasion?

Add a new strategy to `redteam/strategies.py` and a defense to `redteam/defend.py`. Run the hill-climb to verify.

## Docker

### How do I build the Docker image?

```bash
docker build -t aak .
```

### How do I run in Docker?

```bash
docker run -v $(pwd)/projects:/app/projects aak python aak.py run
```

### How do I publish to GitHub Packages?

```bash
docker tag aak:latest ghcr.io/aliasfoxkde/aak:latest
docker push ghcr.io/aliasfoxkde/aak:latest
```

---

[← Troubleshooting](Troubleshooting) · [Home](Home)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
