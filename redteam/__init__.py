"""Red team: an adversarial harness that attacks the kit's own deterministic gates.

The adversary builds a minimal valid project, applies one attack payload, runs the
target gate, and records whether the kit caught it or the attack evaded. The hill-climb
loop in run.py turns every evasion into a defense patch and every caught attack into
evidence the gate works. Both sides improve through iteration.

Safety: all attacks run in a throwaway temp directory inside a bwrap sandbox (when
available). The real repository is never mutated by an attack; defenses are applied
only by an explicit --apply step with verification and rollback.
"""
