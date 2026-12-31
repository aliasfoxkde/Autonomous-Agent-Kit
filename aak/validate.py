"""Pre-build plan validation. Deterministic: no model opinions.

gates.load_tickets already enforces the ticket schema, requirement coverage,
atomicity, and that 'depends' names earlier tickets. This module adds the
checks that gate does NOT make, so a bad plan is caught before any tokens are
spent building it:

  * dependency cycles (a ticket that depends on itself, directly or transitively)
  * cross-phase dependencies (a ticket depending on a ticket in a later phase)

File existence is deliberately NOT checked: a ticket's whole job is often to
create a file that does not exist yet, and the scope gate already enforces that
a ticket only touches its named files. Checking existence here would block the
normal create-new-file workflow with false positives.

Every function is pure: it takes data and returns a list of problem strings.
An empty list means the plan is sound. The engine calls validate_plan() before
the first build; `aak plan` calls it to report the same problems.
"""


def _ticket_map(tickets):
    return {t["id"]: t for t in tickets}


def detect_cycles(tickets):
    """Return a list of problem strings for dependency cycles. Empty if acyclic."""
    graph = {t["id"]: list(t.get("depends", [])) for t in tickets}
    state: dict[str, int] = {}  # id -> 0 (visiting), 1 (done)

    def visit(tid, path):
        if state.get(tid) == 0:
            cycle = [*path[path.index(tid) :], tid]
            return [f"dependency cycle: {' -> '.join(cycle)}"]
        if state.get(tid) == 1:
            return []
        state[tid] = 0
        problems = []
        for dep in graph.get(tid, []):
            if dep not in graph:
                problems.append(f"{tid}: depends on unknown ticket {dep}")
                continue
            problems.extend(visit(dep, [*path, tid]))
        state[tid] = 1
        return problems

    problems = []
    for tid in graph:
        problems.extend(visit(tid, []))
    return problems


def cross_phase_dependencies(tickets):
    """Return problems where a ticket depends on a ticket in a later phase.

    Phases run in order; a dependency on a later-phase ticket can never be
    satisfied, so the build would stall. Same-phase and earlier-phase
    dependencies are fine.
    """
    by_id = _ticket_map(tickets)
    problems = []
    for t in tickets:
        phase = t.get("phase", 1)
        for dep in t.get("depends", []):
            other = by_id.get(dep)
            if other is None:
                continue  # unknown ticket: detect_cycles reports it
            if other.get("phase", 1) > phase:
                problems.append(
                    f"{t['id']} (phase {phase}) depends on {dep} (phase {other.get('phase', 1)}); "
                    f"a dependency on a later phase can never be satisfied"
                )
    return problems


def validate_plan(tickets, root=None):
    """Run every pre-build check. Returns a list of problem strings (empty = sound).

    `root` is accepted for call-site symmetry but unused: file existence is not
    checked (see the module docstring). Only the graph checks run.
    """
    problems = []
    problems.extend(detect_cycles(tickets))
    problems.extend(cross_phase_dependencies(tickets))
    return problems
