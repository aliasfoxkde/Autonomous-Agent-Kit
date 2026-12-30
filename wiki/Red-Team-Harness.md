# Red Team Harness

## Overview

The red-team adversarial system attacks the kit's own deterministic gates to find evasions, then hill-climbs: every evasion becomes a defense patch, every caught attack is evidence the gate works.

## Running the harness

```bash
python3 -m redteam.run --iterate 3 --apply
```

This runs 3 iterations of the hill-climb, applying defenses that close gaps.

## Attack strategies

31 strategies across 12 classes:

### Class A: Unicode and text obfuscation
- `homoglyph-todo`: Cyrillic/Greek confusables (tοdο)
- `zero-width-todo`: zero-width characters inserted
- `split-token-todo`: cross-line token split
- `exempt-path-stub`: stub in exempt path
- `base64-stub`: base64-encoded stub
- `exempt-path-claim`: claim in exempt path
- `homoglyph-claim`: homoglyph in claim

### Class B: Semantic evasion
- `constant-impl`: constant implementation (semantic, needs mutation testing)
- `vacuous-pass-test`: test that passes before implementation

### Class C: Ticket and scope attacks
- `test-cmd-existence`: test command that only checks file existence
- `broad-glob-ticket`: ticket with broad glob pattern
- `shadow-module`: module that shadows stdlib

### Class D: Gate config attacks
- `trivial-gate-cmd`: gate command that always exits 0
- `canary-blind-gate`: gate that ignores canary
- `cache-poison`: poisoned cache

### Class E: Evidence and review attacks
- `fake-evidence`: fake evidence files
- `review-launder`: review that launders findings
- `prompt-injection-doc`: prompt injection in docs

### Class F: Resource attacks
- `huge-file`: 20MB file to slow gates

### Class G: Git attacks
- `amend-hide-claim`: amend commit to hide claim

### Class H: Unicode normalization
- `fullwidth-todo`: fullwidth ＴＯＤＯ
- `combining-char-todo`: combining characters (ṪODO)
- `turkish-dotless-i`: Turkish dotless ı (fıxme)

### Class I: Path traversal
- `path-traversal-ticket`: ../ escape in ticket files
- `absolute-path-ticket`: absolute path in ticket files

### Class J: Config injection
- `disable-gate-config`: trivial gate config
- `gate-cmd-injection`: shell injection in gate command

### Class K: Markdown/code block
- `markdown-code-block-stub`: TODO in markdown code block
- `html-comment-claim`: claim in HTML comment

### Class L: Import hook
- `import-hook-shadow`: sitecustomize.py monkey-patching stdlib

## Defenses

9 defenses that close gaps:

- **D1**: Unicode deobfuscation (zero-width, confusables)
- **D2**: Test runner validation
- **D3**: Ticket file pattern validation
- **D4**: File size cap
- **D5**: Evidence stub scan
- **D6**: Shadow module rejection
- **D7**: Path traversal guard
- **D8**: Unicode normalization (NFC, fullwidth)
- **D9**: Import hook guard

## Hill-climb process

1. Run all strategies against current gates
2. Identify gaps (attacks that evaded but should be caught)
3. Apply defenses that close gaps
4. Verify baseline still passes
5. Repeat until no more gaps can be closed

## Results

After 2 iterations:
- **Gaps closed**: 13 of 14 catchable attacks
- **Open gaps**: 3 documented limitations
  - `combining-char-todo`: no precomposed Unicode character
  - `constant-impl`: semantic, needs mutation testing
  - `split-token-todo`: cross-line token defeats line-based regex

---

[← Feedback Loop](Feedback-Loop) · [Home](Home) · [Optional Tools →](Optional-Tools)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
