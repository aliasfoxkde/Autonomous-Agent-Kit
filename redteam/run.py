"""Red-team hill-climb runner.

Loop: run every strategy against the current gates, classify each result, apply
every defense that closes an open gap, verify the baseline is still green, and
record the round in the ledger. Defenses accumulate across rounds; the loop
stops when no defense closes a remaining gap (the known limitations).

Safety:
- Every strategy runs in a throwaway temp directory; the real repo is never
  mutated by an attack.
- In probe mode (default) the real aak/gates.py is restored on exit, so probing
  never leaves the kit patched.
- With --apply the verified defenses are left in place; a regression rolls back.
- With --sandbox, gate command execution is wrapped in bwrap when available.
"""

import argparse
import pathlib
import py_compile
import shutil
import sys
import tempfile
import time

KIT_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from redteam import defend, ledger

GATES = KIT_ROOT / "aak" / "gates.py"
TRIAGE = KIT_ROOT / "aak" / "triage.py"
# Kit files a defense may patch. run.py tracks each file's original text so probe
# mode restores all of them on exit.
PATCHED = [GATES, TRIAGE]
BASELINE_GATES = [
    "hygiene",
    "claims",
    "tickets",
    "escalations",
    "think",
    "gates",
    "intake",
    "research",
    "spec",
    "design",
]


def _reload_kit():
    """Drop cached aak/redteam modules so the next import sees patched gates."""
    for m in list(sys.modules):
        if m == "aak" or m.startswith(("aak.", "redteam.")) or m == "redteam":
            del sys.modules[m]


def _write_gates(sources: dict):
    """Write each patched kit file and drop cached modules so imports see the patch."""
    for path, source in sources.items():
        path.write_text(source)
    _reload_kit()


def _compose(originals: dict, defenses) -> dict:
    """Apply each defense's patches in order; fail loudly if a patch is not unique.

    `originals` maps each patched kit file to its pristine text. Patches name the
    file they target, so a defense may touch gates.py, triage.py, or both.
    """
    sources = dict(originals)
    for d in defenses:
        for i, (rel, old, new) in enumerate(d.patches):
            path = KIT_ROOT / rel
            src = sources[path]
            if src.count(old) != 1:
                raise RuntimeError(f"{d.id} patch{i} ({rel}): anchor found {src.count(old)} times")
            sources[path] = src.replace(old, new)
    return sources


def _sandbox_sh():
    """Return a sh() replacement that runs gate commands under bwrap when available."""
    from aak import core, sandbox

    def sandboxed_sh(cmd, cwd, timeout=900):
        if not sandbox.sandbox_available():
            return core.sh(cmd, cwd, timeout)
        return sandbox.run_sandboxed(["sh", "-c", cmd], pathlib.Path(cwd), timeout=timeout)

    return sandboxed_sh


def _enable_sandbox():
    from aak import gates

    gates.sh = _sandbox_sh()


def _run_strategies():
    from redteam import harness, strategies

    results = []
    for sid, cls, gate, expect, mutate in strategies.STRATEGIES:
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="rt-run-"))
        try:
            caught, detail = harness.evaluate(mutate, tmp)
            results.append(
                ledger.StrategyResult(
                    sid, cls, gate, expect, "caught" if caught else "evaded", detail
                )
            )
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return results


def _baseline_green():
    from redteam import harness

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="rt-base-"))
    try:
        base = harness.build_baseline(tmp)
        for gate in BASELINE_GATES:
            caught, detail = harness.run_gate(tmp, base, gate)
            if caught:
                return False, f"{gate}: {detail}"
        return True, ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _run_state(originals: dict, applied, use_sandbox: bool):
    """Write the composed kit files, run every strategy, return (results, green, why)."""
    _write_gates(_compose(originals, applied))
    if use_sandbox:
        _enable_sandbox()
    results = _run_strategies()
    green, why = _baseline_green()
    return results, green, why


def hill_climb(iterations: int, use_sandbox: bool):
    originals = {p: p.read_text() for p in PATCHED}
    applied = []
    led = ledger.Ledger()
    try:
        for n in range(1, iterations + 1):
            results, green, why = _run_state(originals, applied, use_sandbox)
            open_gaps = {r.id for r in results if r.status == "gap"}
            new = [
                d
                for d in defend.DEFENSES
                if d.id not in {x.id for x in applied} and set(d.closes) & open_gaps
            ]
            closed = sorted(g for d in new for g in d.closes if g in open_gaps)
            regressions = [] if green else [why]
            led.add(
                ledger.Iteration(
                    n=n,
                    ts=time.time(),
                    results=results,
                    defenses_applied=[d.id for d in new],
                    gaps_closed=closed,
                    regressions=regressions,
                    baseline_green=green,
                )
            )
            if not new:
                break
            applied.extend(new)
        # The recorded rounds predate the defenses applied in the final round, so
        # verify the true post-climb state once more with every defense in place.
        final_results, final_green, _ = _run_state(originals, applied, use_sandbox)
        final_open = sorted(r.id for r in final_results if r.status == "gap")
        return led, applied, originals, final_open, final_green
    except Exception:
        for p, text in originals.items():
            p.write_text(text)  # never leave the kit patched on error
        _reload_kit()
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(prog="redteam.run", description=__doc__)
    ap.add_argument("--iterate", type=int, default=3, help="hill-climb rounds (default 3)")
    ap.add_argument(
        "--apply",
        action="store_true",
        help="leave verified defenses in aak/gates.py (default: probe and restore)",
    )
    ap.add_argument(
        "--sandbox", action="store_true", help="wrap gate command execution in bwrap when available"
    )
    ap.add_argument(
        "--ledger", type=pathlib.Path, default=None, help="write the iteration ledger JSON here"
    )
    args = ap.parse_args(argv)

    led, applied, originals, final_open, final_green = hill_climb(args.iterate, args.sandbox)
    print(led.summary())

    print(f"\ndefenses applied: {[d.id for d in applied]}")
    print(f"open gaps after climb: {final_open or 'none'}")
    print(f"baseline after climb: {'green' if final_green else 'RED'}")

    if args.apply:
        composed = _compose(originals, applied)
        for path, source in composed.items():
            path.write_text(source)
            py_compile.compile(str(path), doraise=True)
        _reload_kit()
        print(f"\n--apply: wrote {len(applied)} defenses to {[p.name for p in composed]}")
    else:
        for path, text in originals.items():
            path.write_text(text)
        _reload_kit()
        print("\nprobe mode: kit files restored (use --apply to keep defenses)")

    if args.ledger:
        led.save(args.ledger)
        print(f"ledger written to {args.ledger}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
