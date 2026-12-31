# Parallel Execution

How the driver runs independent tickets at the same time, keeps them from racing on files, and scales to any number of tickets.

Parallel execution is off by default. Turn it on with `[enforcement] parallel = true` in `aak.toml`.

## The scheduler

`aak/scheduler.py` is a pure module: it takes data and returns data, with no I/O and no model opinions. It answers three questions for the build loop:

1. **Which tickets are ready?** `ready_tickets()` returns tickets whose dependencies are all done and that are not already in progress.
2. **Which ready tickets can run together?** `conflict_free_groups()` partitions ready tickets so no two tickets in a group share any file. It sorts by `(priority, id)` and greedily assigns each ticket to the first group whose file set does not intersect. A ticket with no files never conflicts and joins the first group.
3. **How long does each ticket get?** `dynamic_timeout()` scales the base agent timeout by complexity (`S` = 1.0x, `M` = 1.5x, `L` = 2.0x) and by file count (+10% per file beyond the first), capped at 4x. A non-positive base timeout is returned unchanged.

`schedule_wave()` combines these: it returns the tickets to run now (bounded by `max_parallel`) and the conflict-free groups within that wave.

## Waves and worktrees

The engine's `build()` processes one phase at a time. Within a phase it computes the next wave:

- **Sequential** (parallel off, or one ticket ready): one ticket at a time on the main worktree.
- **Parallel** (parallel on, multiple tickets ready): each ticket gets its own git worktree (`.aak-parallel-<T-xxx>`) and branch (`aak/parallel-<T-xxx>`), and the wave runs on a thread pool. Threads use thread-local storage for their work root; shared state (events, log, `state.json`) is protected by a lock.

After the wave, `_merge_wave_results()` merges each completed ticket's branch back into the main worktree with `--no-ff`. A merge conflict keeps the branch; the ticket stays done and the work is preserved on it.

### Guards

- **Dirty worktree**: a parallel wave is refused when the main worktree has uncommitted changes, because `git worktree add` would branch from inconsistent state. The wave falls back to sequential.
- **Worktree failure**: if a worktree cannot be created, that ticket falls back to sequential execution.
- **Cleanup**: worktrees and branches are removed best-effort after each ticket; the branch merge handles the rest.

## Concurrency bound

`max_parallel()` bounds the wave by the number of ready tickets, the configured `max_parallel_workers` (default 4), and the CPU count. CPU count is a proxy for cores, not memory: a memory-constrained machine should lower `max_parallel_workers` rather than rely on the CPU bound.

## Phase files

Before the first build, the engine writes one derived ticket file per phase under the state home (`~/.aak/<project>/docs/tickets/phase-N.json`). Each file holds only that phase's tickets, so a reader can inspect one phase without loading the whole plan. `docs/tickets.json` remains the source of truth; phase files are derived artifacts and safe to delete and regenerate.

## Inspecting the plan

`aak plan` prints the plan without building: validation results, phases, tickets with priority/complexity/deps/timeout, and the conflict-free groups the scheduler would run. `aak run --dry-run` does the same for a project that already has a plan.

## Related

- [Tickets and Escalation](Tickets-and-Escalation) — priority, complexity, phases
- [Architecture](Architecture) — the driver, gates, and worktree isolation
- [CLI Commands](CLI-Commands) — `aak plan`, `aak run --dry-run`

---

[← Tickets and Escalation](Tickets-and-Escalation) · [Home](Home) · [Skills and Personas →](Skills-and-Personas)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
