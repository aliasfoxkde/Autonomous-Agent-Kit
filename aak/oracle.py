"""Visual oracle: deterministic pixel checks against reference-derived rules.

The RollerRiot postmortems showed gates that verify structure but never pixels
let "looks like shit" ship as done: 61 structural tests passed while the game
rendered flat boxes, and a self-graded "Visual Fidelity 8/10" went unchallenged.

The oracle closes that gap. Rules in ``docs/visual-rules.json`` describe
measurable properties of screenshots (dark sky, hue presence, edge density,
histogram distance to a reference image). Every rule must pass on every
screenshot for the gate to pass. No model opinions, no self-grading: every
result is a measured fact about the pixels.

Rule types:
- ``region_brightness``: mean luminance of a region must be <= max_luma or
  >= min_luma (e.g. "the sky must be dark").
- ``hue_presence``: fraction of saturated pixels in a hue range must be
  >= min_fraction (e.g. "riot pink must be visible").
- ``edge_density``: fraction of edge pixels in a region must be >= min_density
  (a deterministic proxy for outlines/detail).
- ``histogram_distance``: Bhattacharyya distance between the screenshot's
  color histogram and a reference image's must be <= max_distance.

Regions are fractions [x, y, w, h] of the image, each in [0, 1].

Pillow is required at run time (not at import). When it is missing the oracle
fails loudly: a gate that cannot measure proves nothing.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

# Screenshot directories scanned when a rules file does not name screenshots.
SCREENSHOT_DIRS = ("docs/evidence", "shots", "screenshots")
SCREENSHOT_SUFFIXES = {".png", ".jpg", ".jpeg"}
DEFAULT_RULES_PATH = "docs/visual-rules.json"
# Images are downscaled to this max side before measurement: deterministic,
# fast, and immune to resolution differences between capture runs.
MAX_SIDE = 512
# Saturation/value floors (0-255) below which a pixel counts as gray, not hue.
GRAY_FLOOR = 40
# Edge magnitude floor (0-255) for counting an edge pixel.
EDGE_FLOOR = 32


class OracleUnavailable(RuntimeError):
    """The oracle cannot run (e.g. Pillow missing). Callers must fail loudly."""


def _pillow():
    try:
        from PIL import Image, ImageFilter
    except ImportError as e:
        raise OracleUnavailable(
            "Pillow is required for the visual oracle: pip install pillow "
            "(or: pip install 'autonomous-agent-kit[visual]')"
        ) from e
    return Image, ImageFilter


def _open_image(path: Path):
    """Load an image as RGB, downscaled to MAX_SIDE on the long edge."""
    Image, _ = _pillow()
    try:
        img = Image.open(path)
        img.load()
    except OSError as e:
        raise ValueError(f"cannot read image {path}: {e}") from e
    img = img.convert("RGB")
    if max(img.size) > MAX_SIDE:
        scale = MAX_SIDE / max(img.size)
        img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))))
    return img


def _region(img, region):
    """Crop a fractional region [x, y, w, h]; returns the cropped image."""
    x, y, w, h = region
    width, height = img.size
    box = (
        max(0, min(width - 1, round(x * width))),
        max(0, min(height - 1, round(y * height))),
        max(1, min(width, round((x + w) * width))),
        max(1, min(height, round((y + h) * height))),
    )
    return img.crop(box)


def _mean_luma(img) -> float:
    """Mean relative luminance (0-1) of an image, WCAG coefficients."""
    small = img.resize((min(img.width, 64), min(img.height, 64)))
    total = 0.0
    count = 0
    for r, g, b in small.getdata():
        total += (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
        count += 1
    return total / count if count else 0.0


def _hue_fraction(img, hue_range) -> float:
    """Fraction of saturated pixels whose hue falls in [lo, hi] degrees."""
    _, _ = _pillow()
    hsv = img.convert("HSV")
    lo, hi = hue_range
    # PIL hue is 0-255 over 360 degrees.
    lo255 = int(lo / 360 * 255) % 256
    hi255 = int(hi / 360 * 255) % 256
    inside = 0
    total = 0
    for h, s, v in hsv.getdata():
        total += 1
        if s < GRAY_FLOOR or v < GRAY_FLOOR:
            continue
        if lo255 <= hi255:
            if lo255 <= h <= hi255:
                inside += 1
        elif h >= lo255 or h <= hi255:  # wraps through 0
            inside += 1
    return inside / total if total else 0.0


def _edge_density(img) -> float:
    """Fraction of pixels above the edge-magnitude floor (outline proxy)."""
    _, ImageFilter = _pillow()
    edges = img.convert("L").filter(ImageFilter.FIND_EDGES)
    total = 0
    above = 0
    for value in edges.getdata():
        total += 1
        if value > EDGE_FLOOR:
            above += 1
    return above / total if total else 0.0


def _histogram(img) -> list[float]:
    """Normalized per-channel RGB histogram as a flat list of fractions."""
    hist = img.histogram()  # 3 * 256 bins
    total = sum(hist)
    if not total:
        return [0.0] * (3 * 256)
    return [bin_count / total for bin_count in hist]


def _bhattacharyya_distance(p: list[float], q: list[float]) -> float:
    """Bhattacharyya distance in [0, 1]: 0 = identical, 1 = disjoint."""
    return 1.0 - sum(math.sqrt(a * b) for a, b in zip(p, q, strict=True))


def _validate_region(region, check_name):
    if not isinstance(region, (list, tuple)) or len(region) != 4:
        raise ValueError(f"check '{check_name}': region must be [x, y, w, h]")
    for value in region:
        if not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
            raise ValueError(f"check '{check_name}': region values must be fractions in [0, 1]")


def validate_rules(rules) -> list[dict]:
    """Validate a rules document; returns the check list. Raises ValueError."""
    if not isinstance(rules, dict):
        raise ValueError("visual rules must be a JSON object")
    checks = rules.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ValueError("visual rules need a non-empty 'checks' list")
    for i, check in enumerate(checks):
        if not isinstance(check, dict):
            raise ValueError(f"check {i}: must be an object")
        kind = check.get("type")
        name = check.get("name", f"check-{i}")
        if kind == "region_brightness":
            _validate_region(check.get("region"), name)
            if "max_luma" not in check and "min_luma" not in check:
                raise ValueError(f"check '{name}': needs max_luma or min_luma")
        elif kind == "hue_presence":
            hue = check.get("hue_range")
            if not isinstance(hue, (list, tuple)) or len(hue) != 2:
                raise ValueError(f"check '{name}': hue_range must be [lo, hi] degrees")
            if not isinstance(check.get("min_fraction"), (int, float)):
                raise ValueError(f"check '{name}': needs min_fraction")
        elif kind == "edge_density":
            _validate_region(check.get("region"), name)
            if not isinstance(check.get("min_density"), (int, float)):
                raise ValueError(f"check '{name}': needs min_density")
        elif kind == "histogram_distance":
            if not check.get("reference"):
                raise ValueError(f"check '{name}': needs a reference image path")
            if not isinstance(check.get("max_distance"), (int, float)):
                raise ValueError(f"check '{name}': needs max_distance")
        else:
            raise ValueError(f"check '{name}': unknown type '{kind}'")
    return checks


def load_rules(root: Path, rules_path: str | None = None) -> dict | None:
    """Load the rules document; None when the project has no visual rules."""
    path = root / (rules_path or DEFAULT_RULES_PATH)
    if not path.exists():
        return None
    try:
        rules = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"{path}: invalid JSON: {e}") from e
    validate_rules(rules)
    return rules


def collect_screenshots(root: Path) -> list[Path]:
    """Find screenshots in the conventional evidence directories, sorted."""
    found: list[Path] = []
    for directory in SCREENSHOT_DIRS:
        base = root / directory
        if not base.is_dir():
            continue
        found.extend(
            path
            for path in sorted(base.rglob("*"))
            if path.suffix.lower() in SCREENSHOT_SUFFIXES and path.is_file()
        )
    return found


def _run_check(root: Path, img, check: dict, screenshot: str) -> dict:
    """Run one check against one image; returns the measured result."""
    name = check.get("name", check["type"])
    result = {
        "screenshot": screenshot,
        "type": check["type"],
        "name": name,
        "pass": False,
        "measured": None,
        "threshold": None,
    }
    if check["type"] == "region_brightness":
        region = _region(img, check["region"])
        luma = _mean_luma(region)
        result["measured"] = round(luma, 4)
        if "max_luma" in check:
            result["threshold"] = f"max_luma <= {check['max_luma']}"
            result["pass"] = luma <= float(check["max_luma"])
        else:
            result["threshold"] = f"min_luma >= {check['min_luma']}"
            result["pass"] = luma >= float(check["min_luma"])
    elif check["type"] == "hue_presence":
        fraction = _hue_fraction(img, check["hue_range"])
        result["measured"] = round(fraction, 4)
        result["threshold"] = f"min_fraction >= {check['min_fraction']}"
        result["pass"] = fraction >= float(check["min_fraction"])
    elif check["type"] == "edge_density":
        region = _region(img, check["region"])
        density = _edge_density(region)
        result["measured"] = round(density, 4)
        result["threshold"] = f"min_density >= {check['min_density']}"
        result["pass"] = density >= float(check["min_density"])
    elif check["type"] == "histogram_distance":
        reference = root / check["reference"]
        if not reference.exists():
            raise ValueError(f"check '{name}': reference image not found: {check['reference']}")
        ref_img = _open_image(reference)
        distance = _bhattacharyya_distance(_histogram(img), _histogram(ref_img))
        result["measured"] = round(distance, 4)
        result["threshold"] = f"max_distance <= {check['max_distance']}"
        result["pass"] = distance <= float(check["max_distance"])
    return result


def run_oracle(root: Path, rules: dict | None = None, screenshots=None) -> dict:
    """Run every rule against every screenshot.

    Returns {"pass", "skipped", "checks", "screenshots", "errors"}. When the
    project has no rules file the result is skipped (nothing to measure).
    When rules exist but no screenshots do, the result fails: measure first,
    claim second.
    """
    if rules is None:
        rules = load_rules(root)
    if rules is None:
        return {"pass": True, "skipped": True, "checks": [], "screenshots": [], "errors": []}

    checks = validate_rules(rules)
    if screenshots is None:
        screenshots = rules.get("screenshots") or collect_screenshots(root)
    screenshot_paths = [Path(s) if Path(s).is_absolute() else root / s for s in screenshots]

    errors = []
    results = []
    for path in screenshot_paths:
        if not path.exists():
            errors.append(f"screenshot not found: {path}")
            continue
        try:
            img = _open_image(path)
        except ValueError as e:
            errors.append(str(e))
            continue
        rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
        for check in checks:
            try:
                results.append(_run_check(root, img, check, rel))
            except ValueError as e:
                errors.append(str(e))

    # Rules but no screenshots is a failure: measure first, claim second.
    passed = bool(screenshot_paths) and not errors and all(r["pass"] for r in results)

    def rel_path(p):
        return str(p.relative_to(root)) if p.is_relative_to(root) else str(p)

    return {
        "pass": passed,
        "skipped": False,
        "checks": results,
        "screenshots": [rel_path(p) for p in screenshot_paths],
        "errors": errors,
    }
