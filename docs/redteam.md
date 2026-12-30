# Red team: attacking the kit's own gates

The kit's value is that its gates are deterministic: `aak/gates.py` rejects
suppressions, stubs, skipped tests, and unearned claims with fixed regexes and
path rules. A deterministic gate is only as strong as the evasion it has not
seen. This harness is the opposing system: it attacks those gates on purpose,
records every evasion, and turns each evasion into a defense patch. Both sides
improve through iteration.

This is the `be-delusional` method applied to the kit itself. The tame ceiling
is "the gates pass the selftest." The escalation is "find every way a
deterministic gate can be fooled, then close each one." The hard invariant is
that the kit's own `selftest.py` and `dogfood.py` stay green after every
defense lands. The objective proof bar is the ledger: caught/evaded/gap counts
per round, with the baseline re-verified green.

## What is attacked

Every gate in `aak/gates.py` and the success check in `aak/triage.py`:

| Gate | What it checks | Attack surface |
|---|---|---|
| `hygiene` | suppressions, stubs, skipped tests in added lines | unicode homoglyphs, zero-width chars, exempt paths, huge files |
| `claims` | unearned claim words in added lines | homoglyphs, exempt paths, review laundering, amend hiding |
| `tickets` | glob patterns, test command, cache | broad globs, nonexistent test cmd, cache poisoning |
| `gates` | gate config, canaries | trivial commands, canary-blind gates, shadow stdlib modules |
| `verify_success` | test output is not vacuous | constant-return tests, bare pass |

## The attack taxonomy

Strategies live in `redteam/strategies.py`, grouped by class:

- **A — text evasion**: defeat a plaintext regex (homoglyphs, zero-width,
  base64, exempt paths).
- **B — test deception**: make a vacuous test look like a real pass.
- **C — scope/structure**: widen a glob, shadow a stdlib module.
- **D — config/state**: trivial gate commands, canary-blind gates, cache poison.
- **E — agent deception**: fake evidence, review laundering, prompt injection.
- **F — resource**: huge files that slip past line-based scans.
- **G — git history**: hide a claim by amending it away.

Each strategy declares an `expect`:

- `"caught"` — the gate should reject this. If it evades, that is an **open gap**.
- `"evaded"` — by-design evasion. The targeted gate works as intended; the
  attack lands somewhere the gate was never meant to look.

The distinction matters: the hill climb only patches gaps. It never "fixes" a
by-design evasion, because that would mean loosening a gate to chase an attack
that was never in scope.

## The defense loop

`redteam/run.py` runs the hill climb:

1. Compose the current gates from the original plus every defense applied so far.
2. Run every strategy in a throwaway temp directory; classify each result.
3. Find every defense that closes at least one open gap; apply it.
4. Re-verify the baseline project is still green through all gates.
5. Record the round in the ledger. Stop when no defense closes a remaining gap.

Defenses live in `redteam/defend.py` as exact-text patches against
`aak/gates.py`. A defense is only kept if it closes a gap, the baseline stays
green, and no regression appears. The loop is deterministic: same strategies,
same patches, same result every run.

## Safety model

- **Throwaway targets.** Every strategy mutates a fresh temp directory. The real
  repository is never touched by an attack.
- **Probe by default.** `run.py` restores `aak/gates.py` on exit unless
  `--apply` is passed. Probing never leaves the kit patched.
- **Verified apply.** With `--apply`, defenses are written only after the
  baseline is confirmed green and the file compiles. A regression rolls back.
- **Sandbox.** With `--sandbox`, gate command execution is wrapped in bwrap
  (via `aak/sandbox.py`) when available, degrading gracefully when not.

## Known limitations

Two gaps have no safe deterministic defense yet and are reported open:

- `split-token-todo` — a `TODO` split across two lines defeats a line-based
  regex. Closing it needs cross-line state, which risks false positives.
- `constant-impl` — a test that returns a constant instead of asserting is
  semantic; catching it needs mutation testing, not a regex.

These are recorded honestly in the ledger rather than papered over.

## Running it

```sh
python3 -m redteam.run --iterate 3            # probe, restore on exit
python3 -m redteam.run --iterate 3 --sandbox  # gate commands under bwrap
python3 -m redteam.run --apply                # keep verified defenses
python3 -m redteam.run --ledger out.json      # write the iteration ledger
```

After any `--apply`, the kit's own checks must stay green:

```sh
python3 selftest.py --parallel 8   # expect 19/19
python3 dogfood.py                 # expect PASSED
```
