# Enforcement

What the harness enforces in code, what is tested, and what it cannot do.

## Enforced by code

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
| Aegis scan results cached per file by content digest (unchanged files skip re-scan) | yes |
| OpenCodifier rates implementation as stub or real (advisory by default) | advisory |
| OpenCodifier decisions cached per request digest (identical requests skip re-decide) | yes |
| Report post-mortem shows cache hits/misses for the run | yes |
| Triage diagnoses recorded; recurring failure types become persistent lessons | yes |
| Amortyx audits token usage and suggests optimizations | advisory |
| Post-mortem learns from failures and injects lessons into prompts | yes |
| Success patterns learn from completed tickets and surface guidance | yes |
| Domain detection injects domain-specific guidance (API, database, etc.) | yes |
| Loop detection catches repeated failures and injects interventions | yes |
| Spiral detection escalates interventions for persistent failures | yes |
| Blocker retry with lessons before blocking a ticket | yes |
| Premature-done detection verifies ticket completion | yes |

## Enforcement config

All toggles live in `[enforcement]` in `aak.toml`:

```toml
[enforcement]
think = true          # gated per-ticket analysis step before any code
atomicity = true      # reject tickets that score above the atomicity budget
aegis = true          # scan changed files with aegis when the CLI is present
opencodifier = true   # stub detection and risk rating when the CLI is present
stub_gate = false     # make the stub check a hard gate instead of advisory
amortyx = true        # surface token-optimization audit in the report
blocker_retries = 1   # retry a blocked ticket this many times with lessons
```

External tools (Aegis, OpenCodifier, Amortyx) degrade gracefully when the CLI is absent. See [Optional Tools](Optional-Tools).

## Limits, plainly

* **Not a security boundary.** An agent with a shell can reach the driver's state in `~/.aak` or anything else you can. These guards stop shortcuts, not a hostile program. Run in a container or VM.
* The same model writes tests and code. Weak but failing tests can still slip through.
* The pattern checks can be worded around.
* Canaries prove a gate can fail, not that it is strict.
* `selftest.py` uses a scripted fake agent. How well your model follows the skills is unknown until you run it; read `~/.aak/*/aak.log` on the first project.

## Next

The gates themselves are covered in [Gates and Checks](Gates-and-Checks); the adversarial harness that attacks them is the [Red Team Harness](Red-Team-Harness).

---

[← Gates and Checks](Gates-and-Checks) · [Home](Home) · [Tickets and Escalation →](Tickets-and-Escalation)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
