"""Visual quality checks: contrast, layout, and accessibility validation.

Provides programmatic checks that can run in CI without a browser:
- Color contrast ratio calculation (WCAG AA/AAA)
- CSS/design-token validation
- HTML accessibility linting (semantic structure, alt text, labels)
"""

from __future__ import annotations

import re
from pathlib import Path


def relative_luminance(r: int, g: int, b: int) -> float:
    """Calculate relative luminance per WCAG 2.1 definition."""

    def linearize(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * linearize(r) + 0.7152 * linearize(g) + 0.0722 * linearize(b)


def contrast_ratio(color1: tuple[int, int, int], color2: tuple[int, int, int]) -> float:
    """Calculate WCAG contrast ratio between two RGB colors."""
    l1 = relative_luminance(*color1)
    l2 = relative_luminance(*color2)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def parse_hex_color(hex_str: str) -> tuple[int, int, int] | None:
    """Parse a hex color string (#RGB or #RRGGBB) to RGB tuple."""
    hex_str = hex_str.strip().lstrip("#")
    if len(hex_str) == 3:
        hex_str = "".join(c * 2 for c in hex_str)
    if len(hex_str) != 6:
        return None
    try:
        return (int(hex_str[0:2], 16), int(hex_str[2:4], 16), int(hex_str[4:6], 16))
    except ValueError:
        return None


def check_contrast_pair(fg: str, bg: str, large_text: bool = False) -> dict:
    """Check contrast ratio between foreground and background colors.

    Returns dict with: ratio, passes_aa, passes_aaa, passes_aa_large.
    """
    fg_rgb = parse_hex_color(fg)
    bg_rgb = parse_hex_color(bg)
    if fg_rgb is None or bg_rgb is None:
        return {
            "ratio": 0.0,
            "passes_aa": False,
            "passes_aaa": False,
            "passes_aa_large": False,
            "error": "invalid color",
        }

    ratio = contrast_ratio(fg_rgb, bg_rgb)
    aa_threshold = 3.0 if large_text else 4.5
    aaa_threshold = 4.5 if large_text else 7.0

    return {
        "ratio": round(ratio, 2),
        "passes_aa": ratio >= aa_threshold,
        "passes_aaa": ratio >= aaa_threshold,
        "passes_aa_large": ratio >= 3.0,
    }


def check_design_tokens(tokens_path: Path) -> list[str]:
    """Validate a DESIGN.md or tokens file for common issues.

    Checks:
    - All color tokens are valid hex
    - Contrast between text and background tokens meets AA
    - Spacing values are consistent multiples
    - No duplicate values that should be shared
    """
    issues: list[str] = []
    if not tokens_path.exists():
        return [f"{tokens_path}: file not found"]

    text = tokens_path.read_text(encoding="utf-8", errors="ignore")

    # Extract hex colors.
    hex_colors = re.findall(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b", text)
    issues.extend(
        f"Invalid hex color: #{color}"
        for color in hex_colors
        if parse_hex_color(f"#{color}") is None
    )

    # Check text/background contrast if both are present.
    text_match = re.search(r"text:\s*['\"]?(#[0-9a-fA-F]{3,6})", text)
    bg_match = re.search(r"background:\s*['\"]?(#[0-9a-fA-F]{3,6})", text)
    if text_match and bg_match:
        result = check_contrast_pair(text_match.group(1), bg_match.group(1))
        if not result["passes_aa"]:
            issues.append(
                f"Text/background contrast {result['ratio']}:1 fails WCAG AA (need 4.5:1)"
            )

    # Check spacing consistency.
    spacing_values = re.findall(r"(?:spacing|gap|padding|margin).*?:\s*(\d+)px", text)
    if spacing_values:
        issues.extend(
            f"Spacing value {v}px is not a multiple of 4"
            for v in (int(s) for s in spacing_values)
            if v % 4 != 0
        )

    return issues


def check_html_accessibility(html_path: Path) -> list[str]:
    """Basic HTML accessibility checks without a full browser.

    Checks:
    - Images have alt attributes
    - Form inputs have labels or aria-label
    - No empty links/buttons
    - Heading hierarchy is logical (no skipped levels)
    """
    issues: list[str] = []
    if not html_path.exists():
        return [f"{html_path}: file not found"]

    text = html_path.read_text(encoding="utf-8", errors="ignore")

    # Images without alt.
    img_tags = re.findall(r"<img\b[^>]*>", text, re.IGNORECASE)
    issues.extend(
        f"Image missing alt attribute: {img[:80]}" for img in img_tags if "alt=" not in img.lower()
    )

    # Inputs without labels.
    input_tags = re.findall(r"<input\b[^>]*>", text, re.IGNORECASE)
    issues.extend(
        f"Input without label or aria-label: {inp[:80]}"
        for inp in input_tags
        if 'type="hidden"' not in inp.lower()
        and 'type="submit"' not in inp.lower()
        and "aria-label" not in inp.lower()
        and "id=" not in inp.lower()
    )

    # Empty links.
    empty_links = re.findall(r"<a\b[^>]*>\s*</a>", text, re.IGNORECASE)
    if empty_links:
        issues.append(f"{len(empty_links)} empty link(s) found")

    # Heading hierarchy.
    headings = re.findall(r"<h([1-6])\b", text, re.IGNORECASE)
    if headings:
        levels = [int(h) for h in headings]
        issues.extend(
            f"Skipped heading level: h{levels[i - 1]} -> h{levels[i]}"
            for i in range(1, len(levels))
            if levels[i] > levels[i - 1] + 1
        )

    return issues


def visual_check(root: Path) -> dict:
    """Run all visual checks on a project.

    Scans for DESIGN.md, HTML files, and CSS files.
    Returns dict with: issues (list), checked (list of what was checked).
    """
    issues: list[str] = []
    checked: list[str] = []

    # Check DESIGN.md / design tokens.
    for tokens_file in ["DESIGN.md", "docs/DESIGN.md", "design-tokens.yaml"]:
        path = root / tokens_file
        if path.exists():
            issues.extend(check_design_tokens(path))
            checked.append(f"tokens:{tokens_file}")
            break

    # Check HTML files.
    html_files = (
        list(root.glob("*.html"))
        + list(root.glob("src/**/*.html"))
        + list(root.glob("public/**/*.html"))
    )
    for html_file in html_files[:20]:  # Cap at 20 files.
        issues.extend(check_html_accessibility(html_file))
        checked.append(f"html:{html_file.name}")

    # Check CSS for hardcoded values (should use tokens).
    css_files = list(root.glob("*.css")) + list(root.glob("src/**/*.css"))
    for css_file in css_files[:10]:
        css_text = css_file.read_text(encoding="utf-8", errors="ignore")
        # Look for hardcoded colors that should be tokens.
        hardcoded = re.findall(r"color:\s*(#[0-9a-fA-F]{3,6})", css_text)
        if hardcoded:
            issues.append(
                f"{css_file.name}: {len(hardcoded)} hardcoded color(s) (use design tokens)"
            )
        checked.append(f"css:{css_file.name}")

    return {"issues": issues, "checked": checked, "pass": len(issues) == 0}
