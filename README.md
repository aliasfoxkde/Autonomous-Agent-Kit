# AAK: Autonomous Agent Kit

A build harness for a local coding model. You describe an application. The model works **autonomously** to build it. A Python program then walks it through research, spec, design, scaffold, tickets, tests, code, review and audit, one fresh session per step, and undoes any step that fails its checks. The application can be in any language; only the harness is Python.

**Autonomous by default**: The system works end-to-end without human intervention. You review the completed work and provide feedback afterward. The system learns from feedback and improves itself over time.

```
grill (autonomous) -> research -> spec -> design -> scaffold -> tickets -> escalate
   -> per ticket: think -> failing tests -> implement -> gates -> review -> commit
   -> audit -> reflect -> postmortem -> REPORT.md (written by Python, not the model)
```

The build runs in a **git worktree**: your checkout stays at its last good state, and a passing run is fast-forwarded back into your branch.

## Install as a tool

```
git clone https://github.com/aliasfoxkde/Autonomous-Agent-Kit.git
cd Autonomous-Agent-Kit
pip install -e .        # gives you the `aak` command
```

Or run it in place with `python aak.py <command>`.

## Start a project

```
aak init myapp --github        # scaffold from the kit; --github creates and pushes a repo (needs gh)
cd myapp
```

1. You need Python 3.11+, git, and a local coding agent that can edit files and run commands.
2. Edit `[agent]` in `aak.toml`. These flags match each tool's `--help` (Qwen Code 0.35.0; OpenCode installed 2026-12-30), but no real model has been run through this harness.

```toml
# Qwen Code
cmd = ["qwen", "--yolo", "{prompt}"]
interactive_cmd = ["qwen", "-i", "{prompt}"]

# OpenCode
cmd = ["opencode", "run", "--auto", "{prompt}"]
interactive_cmd = ["opencode", "--prompt", "{prompt}"]

# Agent Zero Lite (the `a0` wrapper trusts project folders and runs yolo by default)
cmd = ["a0", "--isolated", "pipe"]
interactive_cmd = ["a0"]
json_pipe = true
```

On Windows, or if the prompt is too long for a command line, use `{short}` instead of `{prompt}`; the agent must then be allowed to read `~/.aak`.

3. Optionally set `agent.persona = "backend"` (or `frontend`, `data`, `security`, or your own file in `personas/`) to inject a domain persona into every prompt.
4. Configure enforcement in `[enforcement]`:
   - `think = true`: require a think analysis step before coding (default: true)
   - `atomicity = true`: enforce ticket atomicity (≤16 complexity points, ≤2 files, ≤2 requirements) (default: true)
   - `aegis = true`: scan changed files with Aegis for bad patterns (default: true, requires `aegis` CLI)
   - `opencodifier = true`: rate implementation as stub or real with OpenCodifier (default: true, requires `opencodifier` CLI)
   - `stub_gate = false`: make the OpenCodifier stub check a hard gate instead of advisory (default: false; only enable with a reliable model backend)
   - `amortyx = true`: audit token usage with Amortyx (default: true, requires `amortyx` CLI)
   - `blocker_retries = 1`: retry a blocked ticket once with lessons before blocking (default: 1)
5. Write your idea in `docs/idea.md`.
6. Run it from your own terminal, not from inside the agent:

```
python selftest.py     # checks the harness's guards with a fake agent, no model needed
aak run                # interview, then unattended. Exit the agent when the interview is confirmed.
```

`aak run --assume` skips the interview and records assumptions. After an interruption, run the same command again. `aak status` shows progress; `aak retry T-004` reopens a blocked ticket (then `run`). `aak gates` runs the project's gates and canaries once — the same command CI runs.

**Run it in a container or VM.** The agent commands above auto-approve every action.

## Commands

| Command | What it does |
|---|---|
| `aak init NAME [--github] [--private\|--public]` | scaffold a new project from this kit, optionally creating a GitHub repo |
| `aak run [--assume]` | interview, then build unattended |
| `aak status` | planning stages and ticket states |
| `aak retry T-004` | reopen a blocked ticket |
| `aak doctor` | list tools on this machine into `docs/tools.md` |
| `aak install` | install `skills/` and `personas/` into `~/.agents/` for your agent |
| `aak gates` | run the project's gates and canaries once |
| `aak serve [--host HOST] [--port PORT]` | start HTTP API server for remote control |
| `aak mcp` | start MCP server (JSON-RPC over stdin/stdout) |

## API and MCP

The kit exposes its state and operations via HTTP API and MCP (Model Context Protocol).

**HTTP API** (`aak serve`):
```bash
aak serve --port 8765
curl http://localhost:8765/api/status
curl http://localhost:8765/api/tickets
curl -X POST http://localhost:8765/api/retry -d '{"ticket_id": "T-004"}'
```

Endpoints: `/api/status`, `/api/tickets`, `/api/tickets/<id>`, `/api/triage`, `/api/events`, `/api/health`.

**MCP Server** (`aak mcp`):
```bash
echo '{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}' | aak mcp
```

Tools: `status`, `tickets`, `retry`, `triage`, `events`.

## Docker

Build and run in a container:
```bash
docker build -t aak .
docker run -v $(pwd)/projects:/app/projects aak python aak.py run
```

Or use Docker Compose:
```bash
docker compose up
```

The image includes Python 3.11, git, ripgrep, and the Rust accelerator.

## Escalation: delusional goals, locked invariants

After tickets are written, the `escalate` stage runs the `be-delusional` skill:
each ticket's goal is pushed by an order of magnitude on one axis (metric leap,
radical subtraction, total systematization, or exhaustive proof) and written to
`docs/escalations.json` with a concrete target, a hard invariant (the locked
tests and gates keep passing; no protected file changes) and a proof bar. The
driver validates the file deterministically — one entry per ticket, a target
with a number or universal quantifier, non-empty invariant and proof — and
appends the escalation to every brief the agent gets for that ticket. The
escalation forces bigger work; the invariant and gates keep it honest.

Set `planning.escalate = false` in `aak.toml` to build the plain ticket goals.

## Tickets: priority, complexity, phases

Tickets in `docs/tickets.json` may carry planning fields the driver orders by:

- `priority`: `P1`, `P2` (default) or `P3`
- `complexity`: `S`, `M` or `L`
- `phase`: an integer; lower phases build first

The driver picks the next ticket by `(phase, priority, id)` after its dependencies are done. The tickets skill tells the model to fill these in.

## What the harness enforces, and what it cannot

| Enforced by code | Tested in selftest.py |
|---|---|
| Driver, skills and rules are not edited | yes |
| Lint settings listed as `protected` are not loosened | yes |
| A step only changes its allowed files | yes |
| New tests fail before implementation | yes |
| A gate that passes a planted defect is rejected | yes |
| No added lint suppressions, stubs or skipped tests (common patterns) | suppressions only |
| No added "production ready" style claims (common phrases) | yes |
| A failing ticket is split, then blocked; other tickets continue | blocking only |
| Unresolved review findings make the run exit 1 | yes |
| Resume after the driver is killed mid-ticket | yes |
| Tickets are atomic (≤16 complexity points, ≤2 files, ≤2 requirements) | yes |
| Think analysis exists and has substance (≥8 words per section) | yes |
| Aegis scans changed files for bad patterns (secrets, dangerous calls) | advisory |
| OpenCodifier rates implementation as stub or real (advisory by default) | advisory |
| Amortyx audits token usage and suggests optimizations | advisory |
| Post-mortem learns from failures and injects lessons into prompts | yes |
| Success patterns learn from completed tickets and surface guidance | yes |
| Domain detection injects domain-specific guidance (API, database, etc.) | yes |
| Loop detection catches repeated failures and injects interventions | yes |
| Spiral detection escalates interventions for persistent failures | yes |
| Blocker retry with lessons before blocking a ticket | yes |
| Premature-done detection verifies ticket completion | yes |

Limits, plainly:

* **Not a security boundary.** An agent with a shell can reach the driver's state in `~/.aak` or anything else you can. These guards stop shortcuts, not a hostile program.
* The same model writes tests and code. Weak but failing tests can still slip through.
* The pattern checks can be worded around.
* Canaries prove a gate can fail, not that it is strict.
* `selftest.py` uses a scripted fake agent. How well your model follows the skills is unknown until you run it; read `~/.aak/*/aak.log` on the first project.

## Optional tools

The driver runs `doctor` and tells the agent which of these exist. Install what your project needs.

* **REA** (Reverse Engineer Anything): https://github.com/morluto/rea. Run `npx rea-agents setup` from a trusted folder outside the project; it modifies your agent's configuration. Native analysis needs Ghidra, Hopper, IDA or Kuna.
* **Ghidra, IDA, Hopper**: set `GHIDRA_INSTALL_DIR` or `IDA_PATH` if not on `PATH`.
* **JADX** for Android, **ripgrep**, **semgrep**, **gitleaks**, **jscpd**.
* **Aegis**: deterministic pattern scanner for secrets, dangerous calls, and anomalies. The harness shells out to `aegis scan` on changed files. Install: `pip install aegis` or see https://github.com/yourorg/aegis.
* **OpenCodifier**: local decision runtime for stub detection and risk rating. The harness shells out to `opencodifier decide`. Install: `pip install opencodifier` or see https://github.com/yourorg/opencodifier.
* **Amortyx**: token optimization and request auditing. The harness shells out to `amortyx audit` to surface savings. Install: `pip install amortyx` or see https://github.com/yourorg/amortyx.

Only analyse software you own or have permission to analyse.

## Learning and adaptation

The harness learns from every run and adapts its guidance:

* **Post-mortem**: after each run, the driver analyzes rejection patterns and writes deterministic lessons to `~/.aak/<project>/lessons.jsonl`. These lessons are injected into every prompt on the next run. Categories: atomicity, think-thin, aegis, opencodifier-stub, test-fail, scope, protected, claims, hygiene, review, blocked.
* **Success patterns**: the driver extracts patterns from completed tickets (skills used, steps taken, rejections) and writes them to `~/.aak/<project>/patterns.jsonl`. When a similar ticket comes in, the pattern is surfaced as guidance.
* **Domain detection**: the driver detects the ticket's domain (API, database, frontend, backend, auth, data, test, config) from its goal, requirements, and files. Domain-specific guidance is injected into the prompt.
* **Loop and spiral protection**: the driver detects when the same step fails repeatedly (loop) or when a ticket fails across multiple steps (spiral). Interventions escalate from decomposition advice to proof-of-impossibility requirements.
* **Blocker retry**: before blocking a ticket, the driver retries once with lessons from the post-mortem injected. This gives the agent a chance to learn from its failures.

All learning is deterministic: no model opinions, only observed events and fixed responses.

## Feedback Loop: improving the system

After the system completes a build, you can review the work and provide feedback. The system processes this feedback to improve both the project and the system itself.

### Providing feedback

Write feedback to `docs/feedback.jsonl`:

```json
{"timestamp": 1234567890, "ticket": "T-001", "category": "quality", "severity": "high", "description": "The error handling is too generic", "resolution": "", "lesson": "", "system_improvement": ""}
```

### Processing feedback

```bash
aak feedback          # Process feedback and improve the project
aak reflect           # Analyze events and extract lessons
```

### System self-improvement

The system analyzes feedback patterns and suggests improvements to:
- **Skills**: Update instructions based on recurring feedback
- **Gates**: Add new gates or tighten existing ones
- **Engine**: Optimize workflow based on patterns
- **Quality loop**: Add new detectors or fixes

All system improvements are validated against the full test suite before being applied.

## Red Team: adversarial harness

The kit includes a red-team adversarial system that attacks its own gates to find evasions, then hardens them. Run the hill-climb:

```bash
python3 -m redteam.run --iterate 3 --apply
```

This runs 31 attack strategies across 12 classes (unicode normalization, path traversal, config injection, markdown/code blocks, import hooks, etc.), applies 9 defenses, and reports which gaps remain open. The harness is deterministic: every attack is a fixed mutation, every defense is an exact-text patch.

See `docs/redteam.md` for methodology and `skills/redteam/SKILL.md` for the skill contract.

## Changing it

Skills are `skills/*/SKILL.md`; personas are `personas/*.md`; the contract is `AGENTS.md`; the checks are `aak/gates.py`. Edit them between runs, commit, and run `selftest.py`. See `.github/CONTRIBUTING.md`.