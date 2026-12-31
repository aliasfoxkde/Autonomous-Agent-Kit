"""Dependency-aware parallel scheduling. Deterministic: no model opinions.

The scheduler answers three questions for the build loop:
  1. Which tickets are ready to run? (dependencies satisfied)
  2. Which ready tickets can run together? (no file conflicts)
  3. How long should each ticket get? (dynamic timeout by complexity)

The scheduling functions (phase_groups, ready_tickets, conflict_free_groups,
dynamic_timeout, max_parallel, schedule_wave) are pure: they take data and
return data. No I/O, no state. split_phase_files is the one derived-artifact
writer: it serialises each phase to a file so the engine and `aak plan` can
inspect the phase structure without re-deriving it.
"""

import json
import os

# Priority ordering: P1 is most important.
_PRIORITY_ORDER = {"P1": 0, "P2": 1, "P3": 2}

# Complexity multipliers for dynamic timeout scaling.
_COMPLEXITY_FACTOR = {"S": 1.0, "M": 1.5, "L": 2.0}

# Default maximum parallel workers (overridable via [enforcement] max_parallel_workers).
_DEFAULT_MAX_WORKERS = 4


def phase_groups(tickets):
    """Group tickets by phase number. Returns [(phase, [tickets]), ...] sorted by phase.

    Tickets without a phase field default to phase 0. Within each phase,
    tickets are sorted by (priority, id) so the most important run first.
    """
    groups: dict[int, list] = {}
    for t in tickets:
        groups.setdefault(t.get("phase", 0), []).append(t)
    result = []
    for phase in sorted(groups):
        tickets_in_phase = sorted(
            groups[phase],
            key=lambda t: (_PRIORITY_ORDER.get(t.get("priority", "P2"), 1), t.get("id", "")),
        )
        result.append((phase, tickets_in_phase))
    return result


def ready_tickets(tickets, done, in_progress=None):
    """Tickets whose dependencies are all in `done` and not already in progress.

    `done`: set of ticket ids that have completed successfully.
    `in_progress`: set of ticket ids currently being built (excluded from ready).
    """
    in_progress = in_progress or set()
    return [
        t
        for t in tickets
        if t.get("id") not in done
        and t.get("id") not in in_progress
        and set(t.get("depends", [])) <= done
    ]


def conflict_free_groups(tickets):
    """Partition tickets into groups where no two tickets in a group share any file.

    Greedy algorithm: sort by (priority, id), then assign each ticket to the first
    group whose file set does not intersect. Tickets that conflict with all existing
    groups start a new group. This maximizes parallelism while preventing file races.

    A ticket with no files (or an empty list) has an empty file set and never
    conflicts, so it joins the first group.

    Returns a list of groups (each group is a list of tickets).
    """
    sorted_tickets = sorted(
        tickets, key=lambda t: (_PRIORITY_ORDER.get(t.get("priority", "P2"), 1), t.get("id", ""))
    )
    groups: list[tuple[set, list]] = []  # list of (files_set, [tickets])
    for t in sorted_tickets:
        t_files = set(t.get("files", []))
        placed = False
        for g_files, g_tickets in groups:
            if not (t_files & g_files):
                g_files.update(t_files)
                g_tickets.append(t)
                placed = True
                break
        if not placed:
            groups.append((set(t_files), [t]))
    return [g_tickets for _, g_tickets in groups]


def dynamic_timeout(ticket, base_timeout):
    """Scale the agent timeout by ticket complexity and file count.

    A ticket with 3 files and complexity M gets 1.5x the base timeout.
    Capped at 4x to prevent runaway timeouts on large tickets.

    A non-positive base timeout is returned unchanged: scaling a zero or
    negative budget is meaningless and must not produce a negative timeout.
    """
    if base_timeout <= 0:
        return base_timeout
    complexity = ticket.get("complexity", "S")
    factor = _COMPLEXITY_FACTOR.get(complexity, 1.0)
    file_count = len(ticket.get("files", []))
    file_factor = 1.0 + 0.1 * max(0, file_count - 1)
    scale = min(factor * file_factor, 4.0)
    return int(base_timeout * scale)


def max_parallel(tickets, cfg, capacity=None):
    """How many tickets may run in parallel for this wave.

    Bounded by: the number of ready tickets, the configured max, and the
    effective core budget. When `capacity` is given (from aak.resources),
    it replaces the raw cpu_count bound, reflecting live load, memory, and
    I/O pressure. When None, falls back to os.cpu_count() for backward
    compatibility. Tune max_parallel_workers rather than relying on either.
    """
    enforcement = cfg.get("enforcement", {})
    configured = enforcement.get("max_parallel_workers", _DEFAULT_MAX_WORKERS)
    core_budget = capacity if capacity is not None else (os.cpu_count() or 2)
    return max(1, min(len(tickets), configured, core_budget))


def schedule_wave(tickets, done, cfg, capacity=None):
    """Compute the next parallel execution wave.

    Returns (wave, groups) where:
      - wave: list of tickets to run now (bounded by max_parallel)
      - groups: list of conflict-free groups within the wave (for worktree assignment)

    `capacity` (optional) is the live core budget from aak.resources.capacity();
    when None, max_parallel falls back to os.cpu_count().

    If parallelism is disabled or only one ticket is ready, returns ([ticket], [[ticket]]).
    """
    enforcement = cfg.get("enforcement", {})
    parallel_enabled = enforcement.get("parallel", False)
    ready = ready_tickets(tickets, done)
    if not ready:
        return [], []
    if not parallel_enabled or len(ready) == 1:
        # Sequential: pick the highest-priority ready ticket.
        ready.sort(key=lambda t: (_PRIORITY_ORDER.get(t.get("priority", "P2"), 1), t.get("id", "")))
        return [ready[0]], [[ready[0]]]
    # Parallel: partition into conflict-free groups, then take up to max_parallel.
    groups = conflict_free_groups(ready)
    limit = max_parallel(ready, cfg, capacity=capacity)
    wave: list = []
    wave_groups = []
    for group in groups:
        if len(wave) >= limit:
            break
        # Take as many tickets from this group as fit under the limit.
        taken = []
        for t in group:
            if len(wave) < limit:
                wave.append(t)
                taken.append(t)
        if taken:
            wave_groups.append(taken)
    return wave, wave_groups


def phase_file_path(root, phase):
    """Path to the per-phase ticket file. Phase files reduce context per phase."""
    return root / "docs" / "tickets" / f"phase-{phase}.json"


def split_phase_files(tickets, root):
    """Write one derived ticket file per phase. Returns list of (phase, path, count).

    Each phase file holds only that phase's tickets, so a reader (the engine log,
    `aak plan`, or a human) can inspect one phase without loading the whole plan.
    The original tickets.json remains the source of truth; phase files are derived
    artifacts and are safe to delete and regenerate. `root` is typically the state
    home, keeping derived files out of the project tree and its gates.
    """
    groups = phase_groups(tickets)
    results = []
    for phase, phase_tickets in groups:
        path = phase_file_path(root, phase)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(phase_tickets, indent=2), encoding="utf-8")
        results.append((phase, path, len(phase_tickets)))
    return results
