# Gates and Checks

## Overview

Gates are deterministic checks that run after each step. They catch common mistakes and enforce quality standards. The harness cannot be bypassed: every step must pass its gates before the driver moves on.

## Gate categories

### Hygiene

Catches:
- Lint suppressions (`# noqa`, `// eslint-disable`, `@SuppressWarnings`)
- Stubs (`TODO`, `FIXME`, `XXX`, `pass  # TODO`)
- Skipped tests (`@pytest.mark.skip`, `test.skip()`)

Skips:
- `.md`, `.txt`, `.json` files
- `docs/` directory (by design)

### Claims

Catches unproven status claims:
- "production ready"
- "fully tested"
- "battle tested"
- "bug free"
- "all tests pass"
- "works perfectly"
- "100% complete"
- ✅ emoji

### Scope

Enforces that a step only changes its allowed files. The ticket's `files` field lists what can be touched.

### Protected

Prevents editing:
- `aak/**` (driver)
- `aak.py`
- `selftest.py`
- `aak.toml`
- `skills/**`
- `personas/**`
- `AGENTS.md`
- `REPORT.md`

### Canaries

Planted defects prove gates can fail. Each gate has a canary: a known-bad pattern that must be caught. If the canary passes, the gate is rejected.

### Visual oracle

Deterministic pixel checks against screenshots, driven by `docs/visual-rules.json`. Projects without a rules file are skipped; projects with rules but no screenshots fail. See [Visual Oracle](Visual-Oracle.md).

## Unicode deobfuscation

Before matching, the harness:
1. Strips zero-width characters (U+200B, U+200C, U+200D, U+FEFF)
2. Maps confusable Cyrillic/Greek to ASCII (e.g., `а` → `a`, `ο` → `o`)
3. Normalizes to NFC (composition)
4. Maps fullwidth ASCII variants (U+FF01-U+FF5E) to ASCII

This catches homoglyph attacks like `tοdο` (with Greek omicron) or `ＴＯＤＯ` (fullwidth).

## Red team

The kit includes an adversarial harness that attacks its own gates to find evasions. Run:

```bash
python3 -m redteam.run --iterate 3 --apply
```

This runs 31 attack strategies and 9 defenses, then reports which gaps remain open.

---

[← Architecture](Architecture) · [Home](Home) · [Enforcement →](Enforcement)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
