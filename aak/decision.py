"""Deterministic decision framework: complexity assessment, simplicity preference,
stub detection, laziness detection, first-principles validation, structure-first
enforcement, and deterministic tool preference.

All decisions are deterministic (regex, counting, correlation) — no model opinions.
"""

import re


# ---------- Complexity assessment ----------
def assess_complexity(ticket):
    """Assess ticket complexity and recommend decomposition if needed.

    Returns {"complexity": "low|medium|high", "reasons": [...], "decompose": bool}.
    """
    reasons = []
    decompose = False

    # File count
    files = ticket.get("files", [])
    if len(files) > 3:
        reasons.append(f"touches {len(files)} files")
        decompose = True

    # Requirement count
    reqs = ticket.get("requirements", [])
    if len(reqs) > 2:
        reasons.append(f"implements {len(reqs)} requirements")
        decompose = True

    # Goal length (proxy for scope)
    goal = ticket.get("goal", "")
    if len(goal) > 200:
        reasons.append(f"long goal ({len(goal)} chars)")
        decompose = True

    # Complexity field
    complexity = ticket.get("complexity", "M")
    if complexity == "L":
        reasons.append("marked as complex (L)")
        decompose = True

    # Dependencies
    deps = ticket.get("depends", [])
    if len(deps) > 2:
        reasons.append(f"depends on {len(deps)} other tickets")
        decompose = True

    # Determine overall complexity
    if len(reasons) >= 3:
        level = "high"
    elif len(reasons) >= 1:
        level = "medium"
    else:
        level = "low"

    return {"complexity": level, "reasons": reasons, "decompose": decompose}


def decomposition_guidance(complexity_result):
    """Generate guidance for decomposing a complex ticket."""
    if not complexity_result["decompose"]:
        return None

    reasons = complexity_result["reasons"]
    lines = ["# DECOMPOSITION GUIDANCE (ticket is complex)"]
    lines.append("This ticket is complex. Break it down:")
    lines.extend(f"- {reason}" for reason in reasons)
    lines.append("")
    lines.append("Split into smaller tickets:")
    lines.append("- One file per ticket when possible")
    lines.append("- One requirement per ticket")
    lines.append("- Each ticket should have a single observable outcome")
    lines.append("- Each ticket should be testable in isolation")
    return "\n".join(lines)


# ---------- Simplicity preference ----------
def prefer_simple(options):
    """Given a list of options, prefer the simpler/more testable one.

    Each option should be a dict with:
    - "description": str
    - "files": int (number of files touched)
    - "testable": bool (can be easily tested)
    - "refinable": bool (can be easily refined later)

    Returns the index of the preferred option.
    """
    if not options:
        return None

    # Score each option: lower is better
    scores = []
    for i, opt in enumerate(options):
        score = 0
        score += opt.get("files", 1) * 2  # fewer files is better
        if opt.get("testable", False):
            score -= 3  # testable is much better
        if opt.get("refinable", False):
            score -= 1  # refinable is slightly better
        scores.append((score, i))

    # Return the option with the lowest score
    scores.sort()
    return scores[0][1]


def simplicity_guidance():
    """Generate guidance for preferring simple solutions."""
    return """# SIMPLICITY PREFERENCE
When multiple approaches are equally valid, prefer:
1. The simpler approach (fewer moving parts)
2. The more testable approach (easier to prove correct)
3. The more refinable approach (easier to improve later)

Do not over-engineer. Start with the smallest solution that works.
Refine only when necessary, not speculatively."""


# ---------- Stub detection ----------
STUB_PATTERNS = [
    (
        re.compile(r"^\s*return\s+(0|None|False|True|\[\]|\{\}|\"\")\s*$", re.MULTILINE),
        "returns constant",
    ),
    (re.compile(r"^\s*pass\s*$", re.MULTILINE), "pass statement"),
    (re.compile(r"^\s*\.\.\.\s*$", re.MULTILINE), "ellipsis placeholder"),
    (re.compile(r"^\s*raise\s+NotImplementedError\s*$", re.MULTILINE), "NotImplementedError"),
    (re.compile(r"^\s*#\s*TODO", re.MULTILINE), "TODO comment"),
    (re.compile(r"^\s*#\s*FIXME", re.MULTILINE), "FIXME comment"),
]


def detect_stubs(code):
    """Detect stub patterns in code. Returns list of (line_number, pattern_description)."""
    stubs = []
    lines = code.splitlines()
    for i, line in enumerate(lines, 1):
        for pattern, description in STUB_PATTERNS:
            if pattern.match(line):
                stubs.append((i, description))
    return stubs


def stub_guidance(stubs):
    """Generate guidance for fixing stubs."""
    if not stubs:
        return None

    lines = ["# STUB DETECTION (unnecessary placeholders found)"]
    for line_num, description in stubs[:5]:  # top 5
        lines.append(f"- Line {line_num}: {description}")
    lines.append("")
    lines.append("Remove stubs unless they are genuinely needed:")
    lines.append("- Implement the real logic")
    lines.append("- If a stub is needed, document why")
    lines.append("- Never leave TODO/FIXME comments in production code")
    return "\n".join(lines)


# ---------- Laziness detection ----------
LAZINESS_PATTERNS = [
    (
        re.compile(r"^\s*#\s*removed for brevity", re.MULTILINE | re.IGNORECASE),
        "removed code for brevity",
    ),
    (
        re.compile(r"^\s*#\s*rest of implementation", re.MULTILINE | re.IGNORECASE),
        "rest of implementation comment",
    ),
    (
        re.compile(r"^\s*#\s*similar to above", re.MULTILINE | re.IGNORECASE),
        "similar to above comment",
    ),
    (re.compile(r"^\s*#\s*etc\.?$", re.MULTILINE | re.IGNORECASE), "etc. comment"),
    (re.compile(r"^\s*#\s*and so on", re.MULTILINE | re.IGNORECASE), "and so on comment"),
    (re.compile(r"^\s*#\s*omitted", re.MULTILINE | re.IGNORECASE), "omitted comment"),
]


def detect_laziness(code):
    """Detect laziness patterns in code. Returns list of (line_number, pattern_description)."""
    laziness = []
    lines = code.splitlines()
    for i, line in enumerate(lines, 1):
        for pattern, description in LAZINESS_PATTERNS:
            if pattern.match(line):
                laziness.append((i, description))
    return laziness


def laziness_guidance(laziness):
    """Generate guidance for fixing laziness."""
    if not laziness:
        return None

    lines = ["# LAZINESS DETECTION (bad patterns found)"]
    for line_num, description in laziness[:5]:  # top 5
        lines.append(f"- Line {line_num}: {description}")
    lines.append("")
    lines.append("Do not cut corners:")
    lines.append("- Implement all required logic")
    lines.append("- Do not use 'etc.', 'and so on', or 'similar to above'")
    lines.append("- Do not remove code 'for brevity'")
    lines.append("- Write complete, production-ready code")
    return "\n".join(lines)


# ---------- First-principles validation ----------
def validate_first_principles(ticket, code):
    """Validate that the implementation builds from provable foundations.

    Returns list of violations.
    """
    violations = []

    # Check if tests exist and are meaningful
    tests = ticket.get("tests", [])
    if not tests:
        violations.append("no tests specified")

    # Check if code has assertions or tests
    if "assert" not in code and "test" not in code.lower():
        violations.append("no assertions or tests in code")

    # Check if code starts with structure (imports, class/function definitions)
    lines = [
        ln.strip() for ln in code.splitlines() if ln.strip() and not ln.strip().startswith("#")
    ]
    if lines:
        first_line = lines[0]
        if not first_line.startswith(("import", "from", "class", "def")):
            violations.append("code does not start with structure (imports/definitions)")

    return violations


def first_principles_guidance(violations):
    """Generate guidance for first-principles validation."""
    if not violations:
        return None

    lines = ["# FIRST-PRINCIPLES VALIDATION (foundations not provable)"]
    lines.extend(f"- {violation}" for violation in violations)
    lines.append("")
    lines.append("Build from provable foundations:")
    lines.append("- Start with structure (imports, class/function definitions)")
    lines.append("- Write tests that prove the implementation is correct")
    lines.append("- Use assertions to validate behavior")
    lines.append("- Do not assume correctness without proof")
    return "\n".join(lines)


# ---------- Structure-first enforcement ----------
def validate_structure_first(ticket, code):
    """Validate that structure is built before features.

    Returns list of violations.
    """
    violations = []

    # Check if code has structure (classes, functions) before implementation
    lines = code.splitlines()
    has_structure = False
    has_implementation = False

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if stripped.startswith(("class", "def")):
            if not has_structure:
                has_structure = True
            if has_implementation:
                violations.append("implementation before structure definition")
                break
        elif stripped.startswith(("import", "from")):
            continue  # imports are fine
        else:
            # This is implementation code
            if not has_structure:
                violations.append("implementation before structure (no class/function definition)")
                break
            has_implementation = True

    return violations


def structure_first_guidance(violations):
    """Generate guidance for structure-first enforcement."""
    if not violations:
        return None

    lines = ["# STRUCTURE-FIRST ENFORCEMENT (foundations missing)"]
    lines.extend(f"- {violation}" for violation in violations)
    lines.append("")
    lines.append("Build structure before features:")
    lines.append("- Define classes and functions first")
    lines.append("- Set up interfaces before implementation")
    lines.append("- Write the skeleton, then fill in the details")
    lines.append("- Do not implement logic without structure")
    return "\n".join(lines)


# ---------- Deterministic tool preference ----------
DETERMINISTIC_TOOLS = {
    "json": "json (standard library)",
    "re": "re (standard library)",
    "os": "os (standard library)",
    "sys": "sys (standard library)",
    "pathlib": "pathlib (standard library)",
    "datetime": "datetime (standard library)",
    "collections": "collections (standard library)",
    "itertools": "itertools (standard library)",
    "functools": "functools (standard library)",
}


def detect_custom_reimplementations(code):
    """Detect custom reimplementations of standard library functions.

    Returns list of (line_number, description).
    """
    reimplementations = []
    lines = code.splitlines()

    # Common patterns: custom JSON parsing, custom regex, custom path handling
    patterns = [
        (
            re.compile(r"def\s+parse_json\s*\(", re.IGNORECASE),
            "custom JSON parser (use json module)",
        ),
        (
            re.compile(r"def\s+parse_regex\s*\(", re.IGNORECASE),
            "custom regex parser (use re module)",
        ),
        (
            re.compile(r"def\s+parse_path\s*\(", re.IGNORECASE),
            "custom path parser (use pathlib module)",
        ),
        (
            re.compile(r"def\s+parse_date\s*\(", re.IGNORECASE),
            "custom date parser (use datetime module)",
        ),
    ]

    for i, line in enumerate(lines, 1):
        for pattern, description in patterns:
            if pattern.search(line):
                reimplementations.append((i, description))

    return reimplementations


def deterministic_tool_guidance(reimplementations):
    """Generate guidance for deterministic tool preference."""
    if not reimplementations:
        return None

    lines = ["# DETERMINISTIC TOOL PREFERENCE (reinventing the wheel)"]
    for line_num, description in reimplementations[:5]:  # top 5
        lines.append(f"- Line {line_num}: {description}")
    lines.append("")
    lines.append("Use proven, deterministic tools:")
    lines.append("- Prefer standard library over custom code")
    lines.append("- Use well-tested libraries")
    lines.append("- Do not reinvent the wheel")
    lines.append("- Custom code is harder to test and maintain")
    return "\n".join(lines)


# ---------- Combined decision framework ----------
def apply_decision_framework(ticket, code):
    """Apply the full decision framework to a ticket and code.

    Returns a dict with all guidance sections.
    """
    guidance = {}

    # Complexity assessment
    complexity = assess_complexity(ticket)
    if complexity["decompose"]:
        guidance["decomposition"] = decomposition_guidance(complexity)

    # Simplicity preference
    guidance["simplicity"] = simplicity_guidance()

    # Stub detection
    stubs = detect_stubs(code)
    if stubs:
        guidance["stubs"] = stub_guidance(stubs)

    # Laziness detection
    laziness = detect_laziness(code)
    if laziness:
        guidance["laziness"] = laziness_guidance(laziness)

    # First-principles validation
    fp_violations = validate_first_principles(ticket, code)
    if fp_violations:
        guidance["first_principles"] = first_principles_guidance(fp_violations)

    # Structure-first enforcement
    sf_violations = validate_structure_first(ticket, code)
    if sf_violations:
        guidance["structure_first"] = structure_first_guidance(sf_violations)

    # Deterministic tool preference
    reimplementations = detect_custom_reimplementations(code)
    if reimplementations:
        guidance["deterministic_tools"] = deterministic_tool_guidance(reimplementations)

    return guidance


def format_decision_guidance(guidance):
    """Format decision guidance for injection into prompts."""
    if not guidance:
        return None

    sections = [text for text in guidance.values() if text]

    if not sections:
        return None

    return "\n\n".join(sections)
