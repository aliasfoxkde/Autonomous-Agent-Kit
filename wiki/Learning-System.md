# Learning System

## Overview

The harness learns from every run and adapts its guidance. All learning is deterministic: no model opinions, only observed events and fixed responses.

## Post-mortem

After each run, the driver analyzes rejection patterns and writes lessons to `~/.aak/<project>/lessons.jsonl`. These lessons are injected into every prompt on the next run.

### Lesson categories

- **atomicity**: tickets too large, split into smaller units
- **think-thin**: think analysis too thin, write real substance
- **aegis**: bad patterns found (secrets, dangerous calls)
- **opencodifier-stub**: implementation rated as stub
- **test-fail**: tests fail or prove nothing
- **scope**: changed files outside allowed set
- **protected**: changed protected files
- **claims**: unproven status claims
- **hygiene**: added lint suppressions, stubs, or skipped tests
- **review**: review findings open
- **blocked**: ticket blocked, decompose further
- **triage:<type>**: a triage failure type recurred (assertion, exception, syntax, import, timeout, unknown)
- **partial-delivery**: a ticket named multiple files but only some were touched

## Triage-driven improvement

Every step rejection is triaged (`aak/triage.py`): the failure is classified
deterministically (assertion, exception, syntax, import, timeout, unknown),
diagnosed, and a fix hypothesis is generated. The diagnosis is recorded as an
event. When the same failure type is diagnosed at least twice, it becomes a
persistent lesson (`triage:<type>`) injected into future prompts: the system
improves from its own observed failures, not from model opinions.

The report's post-mortem section lists the triage diagnosis counts for the run.

## Success patterns

The driver extracts patterns from completed tickets (skills used, steps taken, rejections) and writes them to `~/.aak/<project>/patterns.jsonl`. When a similar ticket comes in, the pattern is surfaced as guidance.

## Domain detection

The driver detects the ticket's domain from its goal, requirements, and files:
- **API**: endpoints, routes, HTTP
- **database**: schema, migrations, queries
- **frontend**: UI, components, CSS
- **backend**: server logic, business logic
- **auth**: authentication, authorization
- **data**: pipelines, ETL, analytics
- **test**: testing, fixtures
- **config**: configuration, setup

Domain-specific guidance is injected into the prompt.

## Loop and spiral protection

The driver detects when:
- **Loop**: the same step fails repeatedly
- **Spiral**: a ticket fails across multiple steps

Interventions escalate from decomposition advice to proof-of-impossibility requirements.

## Blocker retry

Before blocking a ticket, the driver retries once with lessons from the post-mortem injected. This gives the agent a chance to learn from its failures.

## Human feedback

Run-level learning is automatic. Human feedback after an audit is a separate, deliberate channel: write it to `docs/feedback.jsonl`, process it with `aak feedback`, extract lessons with `aak reflect`. See [Feedback Loop](Feedback-Loop).

---

[← Custom Skills](Custom-Skills) · [Home](Home) · [Feedback Loop →](Feedback-Loop)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
