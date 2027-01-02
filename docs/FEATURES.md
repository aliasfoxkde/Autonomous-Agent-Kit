# Features

Everything the kit does, in one place. Each item links to the wiki page with the full detail.

## Deterministic gates

Every step must pass checks written in code. No model opinions, no vibes.

- **Hygiene** — no lint suppressions, stubs, skipped tests, or forbidden text in changed files. → [Gates and Checks](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Gates-and-Checks)
- **Claims** — unproven status claims ("production ready", "fully tested") are rejected. → [Gates and Checks](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Gates-and-Checks)
- **Scope** — a step may only change the files it was allowed to change. → [Gates and Checks](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Gates-and-Checks)
- **Protected files** — the driver, skills, gates, and config are locked; changing them is rejected. → [Gates and Checks](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Gates-and-Checks)
- **Canaries** — every gate must fail on a planted defect; a gate that cannot fail proves nothing. → [Gates and Checks](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Gates-and-Checks)
- **Dependency audit** — the scaffold skill configures an audit gate (pip-audit, npm audit, cargo audit) so vulnerable dependencies are caught at build time. → [Gates and Checks](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Gates-and-Checks)
- **Visual oracle** — pixel checks (brightness, hue, edges, histogram distance) from `docs/visual-rules.json` verify visual requirements against a reference screenshot. → [Visual Oracle](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Visual-Oracle)

## Enforcement

Anti-laziness and anti-lie enforcement, all deterministic.

- **Think step** — a gated written analysis before any code; thin filler is rejected. → [Enforcement](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Enforcement)
- **Ticket atomicity** — tickets scoring above the atomicity budget are rejected and split. → [Enforcement](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Enforcement)
- **Aegis** — scans changed files for secrets, dangerous calls, and anomalies. → [Optional Tools](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Optional-Tools)
- **OpenCodifier** — rates implementations as stub or real; advisory by default. → [Optional Tools](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Optional-Tools)
- **Amortyx** — audits token usage and suggests routing optimizations. → [Optional Tools](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Optional-Tools)
- **Partial-delivery detection** — a ticket that names multiple files but only touches some is rejected. → [Enforcement](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Enforcement)

## Learning system

The system improves from its own observed failures. Every lesson is derived from events, never from model opinions.

- **Post-mortem lessons** — recurring failure categories become persistent instructions. → [Learning System](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Learning-System)
- **Triage-driven improvement** — every rejection is triaged; recurring failure types become lessons. → [Learning System](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Learning-System)
- **Fix-effectiveness tracking** — the system records whether a triaged fix actually worked; ineffective fixes escalate the intervention. → [Learning System](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Learning-System)
- **Success patterns** — tickets that completed with few rejections become patterns for future runs. → [Learning System](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Learning-System)
- **Loop and spiral protection** — the same rejection repeating is a loop; a ticket failing across steps is a spiral. Both trigger escalating interventions. → [Learning System](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Learning-System)
- **Domain and stack detection** — the ticket's domain and stack are detected and relevant guidance is injected. → [Learning System](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Learning-System)

## Engine-level caching

Expensive checks are cached by content digest. Unchanged inputs reuse stored results.

- **Aegis scans** — per-file results cached; unchanged files skip re-scanning. → [Optional Tools](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Optional-Tools)
- **OpenCodifier decisions** — identical requests skip re-deciding. → [Optional Tools](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Optional-Tools)
- **Cache observability** — the report shows hits and misses for the run. → [Enforcement](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Enforcement)

## Parallel execution

Tickets with no dependencies can be built in parallel. The driver manages concurrency, timeouts, and conflict detection.

- **Dependency-aware scheduling** — tickets are scheduled by dependencies and priority; non-conflicting tickets run concurrently. → [Architecture](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Architecture)
- **Worktree isolation** — each parallel worker gets its own git worktree; the checkout stays at its last good state. → [Architecture](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Architecture)
- **Dynamic timeouts** — agent calls have timeouts; long-running steps are detected and handled. → [Architecture](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Architecture)
- **Conflict detection** — file-level conflicts between parallel workers are detected and resolved. → [Architecture](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Architecture)

## Feedback loop

Audit feedback improves both the project and the system itself.

- **Audit stage** — a whole-project review that may only append tickets, never edit existing ones. → [Feedback Loop](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Feedback-Loop)
- **User feedback** — `docs/feedback.jsonl` is processed; feedback becomes tickets and lessons. → [Feedback Loop](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Feedback-Loop)
- **Reflection** — run events and feedback are analyzed; reflections are written to the project. → [Feedback Loop](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Feedback-Loop)

## Skills and personas

Markdown-based guidance injected into every prompt.

- **30 skills** — from grill and research to implement, review, and audit. → [Skills and Personas](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Skills-and-Personas)
- **7 domain personas** — backend, frontend, data, security, python, rust, web. → [Skills and Personas](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Skills-and-Personas)
- **Custom skills** — write your own skills in `skills/<name>/SKILL.md`. → [Custom Skills](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Custom-Skills)

## Red team harness

An adversarial system that attacks its own gates to find evasions.

- **31 attack strategies** — from prompt injection to gate bypass. → [Red Team Harness](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Red-Team-Harness)
- **9 defenses** — hill-climbing to close gaps as attacks are found. → [Red Team Harness](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Red-Team-Harness)

## API and MCP

Remote control and integration with AI tools.

- **HTTP API** — start, monitor, and control runs over HTTP. → [API and MCP](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/API-and-MCP)
- **MCP server** — JSON-RPC 2.0 over stdin/stdout for integration with AI tools. → [API and MCP](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/API-and-MCP)

## Docker

Containerized runs for isolation.

- **Multi-stage build** — Python 3.11, git, ripgrep, and the Rust accelerator. → [Docker Deployment](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Docker-Deployment)
- **GHCR images** — published on every main push. → [Docker Deployment](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/wiki/Docker-Deployment)
