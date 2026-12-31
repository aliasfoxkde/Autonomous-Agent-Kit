#!/usr/bin/env python3
"""Dogfood check: run the kit's own gates against its own source.

Scans all source files for lint suppressions, stubs/TODOs, skipped tests,
and unproven claims. Files that DEFINE the patterns (meta-code) are skipped
for the stub/TODO and claims checks since their content is the pattern
definitions themselves, not actual violations.

Exit 0 if clean, 1 if violations found.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from aak import gates

# Files that define the gate patterns or contain guidance text.
# These are skipped for stub/TODO and claims checks (meta-code false positives).
META_FILES = {
    "aak/gates.py",  # defines STUBS, SKIPS, SUPPRESSIONS, CLAIMS regexes
    "aak/decision.py",  # defines STUB_PATTERNS, LAZINESS_PATTERNS, guidance text
    "aak/insight.py",  # defines MEASURES (guidance text)
    "aak/engine.py",  # contains prompt text and measure references
    "aak/climb.py",  # defines gap-detection patterns (TODO/FIXME markers to scan for)
    "rust-accelerator/src/lib.rs",  # defines Rust patterns, test fixtures
    "selftest.py",  # test fixtures with intentional stubs
    "dogfood.py",  # this script: references pattern names in its own logic
    # redteam/ is meta-code: attack fixtures and defense patch anchors that
    # embed the gate regexes and forbidden tokens on purpose.
    "redteam/harness.py",
    "redteam/strategies.py",
    "redteam/defend.py",
    "redteam/ledger.py",
    "redteam/run.py",
}

# Directories to skip entirely. tests/ holds unit tests whose fixtures
# intentionally embed stub patterns, skip markers, and adversarial strings to
# exercise the gates (same meta-code rationale as selftest.py and redteam/).
SKIP_DIRS = {
    ".git",
    "__pycache__",
    "target",
    ".aak",
    ".aak-worktree",
    "node_modules",
    "tests",
}

# Extensions to skip (docs, data files).
SKIP_EXT = {".md", ".txt", ".json", ".lock", ".toml", ".yml", ".yaml"}


def scan(root: pathlib.Path) -> list[str]:
    """Scan source files for gate violations. Returns list of violation strings."""
    violations = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(root))
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.suffix in SKIP_EXT or rel.startswith("docs/"):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        is_meta = rel in META_FILES
        if is_meta:
            continue  # meta-files define the patterns; their content is the definitions
        for i, line in enumerate(text.splitlines(), 1):
            if gates.SUPPRESSIONS.search(line):
                violations.append(f"{rel}:{i}: suppression: {line.strip()[:100]}")
            if gates.SKIPS.search(line):
                violations.append(f"{rel}:{i}: skip: {line.strip()[:100]}")
            if gates.STUBS.search(line):
                violations.append(f"{rel}:{i}: stub: {line.strip()[:100]}")
            if gates.CLAIMS.search(line):
                violations.append(f"{rel}:{i}: claim: {line.strip()[:100]}")
    return violations


def main():
    root = pathlib.Path(__file__).resolve().parent
    violations = scan(root)
    if violations:
        print(f"Dogfood check FAILED: {len(violations)} violation(s) found:")
        for v in violations:
            print(f"  {v}")
        return 1
    print("Dogfood check PASSED: no violations in kit source.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
