# Visual Oracle

## Overview

The visual oracle turns "looks good" into a measurable, enforceable requirement. It runs deterministic pixel checks against screenshots and fails the build when the pixels do not match the rules. No model opinions, no self-grading: every result is a measured fact about the pixels.

Why it exists: a build harness that only checks structure can ship programmer art. Gates verify that code compiles and tests pass; they say nothing about whether the rendered output matches the intended look. The oracle closes that gap.

## Rules file

Rules live in `docs/visual-rules.json`:

```json
{
  "checks": [
    {
      "type": "region_brightness",
      "name": "sky is dark",
      "region": [0, 0, 1, 0.5],
      "max_luma": 0.3
    },
    {
      "type": "hue_presence",
      "name": "riot pink visible",
      "hue_range": [300, 340],
      "min_fraction": 0.05
    },
    {
      "type": "edge_density",
      "name": "outlines present",
      "region": [0.2, 0.2, 0.6, 0.6],
      "min_density": 0.02
    },
    {
      "type": "histogram_distance",
      "name": "palette close to reference",
      "reference": "docs/reference/concept-arena.jpg",
      "max_distance": 0.35
    }
  ],
  "screenshots": ["docs/evidence/arena.png"]
}
```

- `region` is `[x, y, w, h]` as fractions of the image, each in `[0, 1]`.
- `screenshots` is optional. Without it, the oracle auto-collects images from `docs/evidence/`, `shots/`, and `screenshots/`.
- Every rule must pass on every screenshot for the gate to pass.

## Rule types

| Type | Measures | Passes when |
|------|----------|-------------|
| `region_brightness` | Mean luminance of a region (WCAG coefficients) | `<= max_luma` or `>= min_luma` |
| `hue_presence` | Fraction of saturated pixels in a hue range (degrees) | `>= min_fraction` |
| `edge_density` | Fraction of edge pixels (outline/detail proxy) | `>= min_density` |
| `histogram_distance` | Bhattacharyya distance between color histograms | `<= max_distance` |

Images are downscaled to 512px on the long edge before measurement, so results are deterministic across capture resolutions.

## Behavior

- **No rules file**: the oracle is skipped. Projects without visual rules are unaffected.
- **Rules but no screenshots**: the gate fails. Measure first, claim second.
- **Pillow missing**: the gate fails loudly. A gate that cannot measure proves nothing.
- **Unreadable image or missing reference**: recorded as an error; the gate fails.

## CLI

```bash
aak visual-oracle [--path DIR] [--rules FILE] [--screenshot PATH]
```

- `--rules`: rules file (default: `docs/visual-rules.json`)
- `--screenshot`: check a specific screenshot (repeatable; default: auto-collect)

Exit code 0 when every check passes, 1 otherwise.

## Engine integration

The oracle runs as a gate at three points:

1. **Scaffold**: after `aak.gates.toml` gates and canaries pass.
2. **Per-ticket build**: in the worktree, after the project's own gates.
3. **Final report**: before the report is written.

A failing oracle rejects the step with the measured values and thresholds, so the fix is obvious: either the pixels change or the rules change, and both are visible in the rejection message.

## Requirements

Pillow (`pip install pillow`). The oracle imports it lazily; the rest of the kit works without it.