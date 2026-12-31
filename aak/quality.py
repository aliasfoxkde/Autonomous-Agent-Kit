"""Quality dimensions: detect, reflect, improve, validate.

Every dimension is deterministic — no model opinions. The loop:

1. **Detect** failures with AST analysis (code) or structural checks (docs/memory).
2. **Reflect** on root causes.
3. **Improve** — each improvement carries a concrete ``Fix`` (an apply callable +
   a measure callable) when a safe mechanical transformation exists. Failures
   without a safe mechanical fix are report-only with a specific recommendation.
4. **Validate** — apply the fix, re-run the detector (the failure must be gone),
   check the file still parses, and compare before/after metrics. Keep the fix
   only if every check passes; otherwise revert to the original content.

``run_quality_improvement(root, baseline=None, apply=False)``:
- ``apply=False`` (default): detect + reflect + report. The engine uses this
  because it resets the tree after a rejection, so applied fixes would be wiped.
- ``apply=True``: run the full fix loop with real validation. The CLI uses this.
"""

import ast
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

# Directories never scanned for source files.
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".tox", "dist", "build"}
_CODE_EXTS = (".py",)
_DOC_EXTS = (".md", ".txt")


class Dimension(Enum):
    """Quality dimensions the system can detect and improve."""

    PERFORMANCE = "performance"
    OUTPUT_QUALITY = "output_quality"
    CONTEXT_EFFICIENCY = "context_efficiency"
    INSTRUCTION_FOLLOWING = "instruction_following"
    EDGE_CASES = "edge_cases"
    ACCURACY = "accuracy"
    MEMORY = "memory"
    PERSONAS = "personas"
    TOOLING = "tooling"
    DOMAIN_SPECIFIC = "domain_specific"


@dataclass
class Failure:
    """A detected failure in a quality dimension."""

    dimension: Dimension
    category: str
    severity: str  # "critical", "high", "medium", "low"
    description: str
    evidence: dict = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    @property
    def file(self) -> str | None:
        return self.evidence.get("file")


@dataclass
class Reflection:
    """Root cause analysis of a failure."""

    failure: Failure
    root_cause: str
    contributing_factors: list[str] = field(default_factory=list)
    pattern: str | None = None
    confidence: float = 0.0


@dataclass
class Fix:
    """A concrete, mechanically applicable transformation for a failure.

    ``apply`` reads the file at ``path``, transforms it in place, and returns
    True if it changed anything. ``measure`` returns a dict of before/after
    metrics computed from file content. ``category`` ties the fix to the
    failure category it resolves so validation can re-detect it.
    """

    description: str
    category: str
    apply: Callable[[Path], bool]
    measure: Callable[[str], dict]


@dataclass
class Improvement:
    """A proposed improvement to address a failure."""

    reflection: Reflection
    description: str
    implementation: str  # human-readable description of the change
    expected_outcome: str
    validation_criteria: list[str] = field(default_factory=list)
    fix: Fix | None = None  # None = report-only (no safe mechanical fix)
    timestamp: float = field(default_factory=time.time)

    @property
    def is_applicable(self) -> bool:
        return self.fix is not None


@dataclass
class ValidationResult:
    """Result of validating an improvement with real metrics."""

    improvement: Improvement
    passed: bool
    applied: bool = False
    reverted: bool = False
    metrics: dict = field(default_factory=dict)
    notes: str = ""
    timestamp: float = field(default_factory=time.time)


# ---------- AST helpers ----------


def _iter_loops(tree):
    """Yield every For/While node in the tree."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.For, ast.While)):
            yield node


def _contains_loop(node) -> bool:
    """True if a For/While appears anywhere inside this node's subtree."""
    return any(isinstance(sub, (ast.For, ast.While)) for sub in ast.walk(node) if sub is not node)


def _func_of(tree, target):
    """Return the innermost FunctionDef containing `target`, or None."""
    best = None
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(sub is target for sub in ast.walk(node))
            and (best is None or node.lineno >= best.lineno)
        ):
            best = node
    return best


def _has_zero_guard(func, divisor_name: str) -> bool:
    """True if `func` guards `divisor_name` against zero (if-compare or try/except)."""
    if func is None:
        return False
    for node in ast.walk(func):
        if isinstance(node, ast.Try):
            for handler in node.handlers:
                if handler.type is None:
                    return True  # bare except
                names = [handler.type.id] if isinstance(handler.type, ast.Name) else []
                if isinstance(handler.type, ast.Tuple):
                    names = [e.id for e in handler.type.elts if isinstance(e, ast.Name)]
                if "ZeroDivisionError" in names:
                    return True
        if isinstance(node, ast.If):
            for sub in ast.walk(node.test):
                if isinstance(sub, ast.Compare):
                    left = sub.left
                    if isinstance(left, ast.Name) and left.id == divisor_name:
                        return True
    return False


def _string_accumulators(func) -> set[str]:
    """Names assigned a string literal ('' or \"\") anywhere in `func`."""
    acc: set[str] = set()
    if func is None:
        return acc
    for node in ast.walk(func):
        if isinstance(node, ast.Assign):
            values = node.value.elts if isinstance(node.value, ast.Tuple) else [node.value]
            for value in values:
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            acc.add(target.id)
    return acc


# ---------- Python file scanner (AST-based) ----------


def _scan_python_file(name: str, content: str) -> list[Failure]:
    """Run all code detectors on one Python file's content. Deterministic."""
    failures: list[Failure] = []
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return failures  # syntax errors are the gates' job, not quality's

    lines = content.splitlines()

    # --- PERFORMANCE: nested loops ---
    for loop in _iter_loops(tree):
        if _contains_loop(loop):
            failures.append(
                Failure(
                    dimension=Dimension.PERFORMANCE,
                    category="nested_loop",
                    severity="medium",
                    description=f"Nested loop at line {loop.lineno} in {name} (potential O(n^2))",
                    evidence={"file": name, "line": loop.lineno},
                )
            )
            break  # one report per file is enough

    # --- PERFORMANCE: string concatenation in a loop ---
    for loop in _iter_loops(tree):
        func = _func_of(tree, loop)
        accumulators = _string_accumulators(func)
        hit = None
        hit_var = ""
        for sub in ast.walk(loop):
            if (
                isinstance(sub, ast.AugAssign)
                and isinstance(sub.op, ast.Add)
                and isinstance(sub.target, ast.Name)
                and sub.target.id in accumulators
            ):
                hit = sub
                hit_var = sub.target.id
                break
        if hit is not None:
            failures.append(
                Failure(
                    dimension=Dimension.PERFORMANCE,
                    category="string_concat_loop",
                    severity="medium",
                    description=(
                        f"String concatenation `{hit_var} += ...` in loop at "
                        f"line {hit.lineno} in {name} (use list + join)"
                    ),
                    evidence={"file": name, "line": hit.lineno, "var": hit_var},
                )
            )
            break

    # --- EDGE_CASES: division without a zero guard ---
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv)):
            right = node.right
            if isinstance(right, ast.Name):
                func = _func_of(tree, node)
                if not _has_zero_guard(func, right.id):
                    failures.append(
                        Failure(
                            dimension=Dimension.EDGE_CASES,
                            category="missing_zero_check",
                            severity="high",
                            description=(
                                f"Division by `{right.id}` at line {node.lineno} in {name} "
                                f"has no zero guard"
                            ),
                            evidence={"file": name, "line": node.lineno, "var": right.id},
                        )
                    )
                    break

    # --- ACCURACY: function ignores one of its parameters (stub) ---
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            params = {a.arg for a in node.args.args if a.arg != "self"}
            if not params:
                continue
            referenced = {sub.id for sub in ast.walk(node) if isinstance(sub, ast.Name)}
            ignored = params - referenced
            if ignored:
                failures.append(
                    Failure(
                        dimension=Dimension.ACCURACY,
                        category="function_ignores_params",
                        severity="high",
                        description=(
                            f"`{node.name}` at line {node.lineno} in {name} ignores "
                            f"parameter(s): {sorted(ignored)}"
                        ),
                        evidence={
                            "file": name,
                            "line": node.lineno,
                            "func": node.name,
                            "ignored": sorted(ignored),
                        },
                    )
                )
                break

    # --- OUTPUT_QUALITY: tabs (should be spaces in Python) ---
    if "\t" in content:
        failures.append(
            Failure(
                dimension=Dimension.OUTPUT_QUALITY,
                category="inconsistent_formatting",
                severity="low",
                description=f"Tab characters in {name} (Python convention is 4 spaces)",
                evidence={"file": name, "tabs": content.count("\t")},
            )
        )

    # --- OUTPUT_QUALITY: trailing whitespace ---
    tw_lines = [i + 1 for i, ln in enumerate(lines) if ln != ln.rstrip()]
    if tw_lines:
        failures.append(
            Failure(
                dimension=Dimension.OUTPUT_QUALITY,
                category="trailing_whitespace",
                severity="low",
                description=f"Trailing whitespace on {len(tw_lines)} line(s) in {name}",
                evidence={"file": name, "lines": tw_lines[:10], "count": len(tw_lines)},
            )
        )

    # --- OUTPUT_QUALITY: missing final newline ---
    if content and not content.endswith("\n"):
        failures.append(
            Failure(
                dimension=Dimension.OUTPUT_QUALITY,
                category="missing_final_newline",
                severity="low",
                description=f"{name} does not end with a newline",
                evidence={"file": name},
            )
        )

    # --- OUTPUT_QUALITY: debug print left in code ---
    for i, ln in enumerate(lines):
        if re.search(r"^\s*print\s*\(", ln) and not re.search(
            r"#\s*(debug|test|verbose)", ln, re.IGNORECASE
        ):
            failures.append(
                Failure(
                    dimension=Dimension.OUTPUT_QUALITY,
                    category="verbose_output",
                    severity="low",
                    description=f"print() at line {i + 1} in {name} (use logging or remove)",
                    evidence={"file": name, "line": i + 1},
                )
            )
            break

    return failures


# ---------- Fix builders: concrete transformations for safe mechanical fixes ----------


def _fix_trailing_whitespace(path: Path) -> bool:
    """Strip trailing spaces/tabs from all lines, preserving line endings."""
    content = path.read_text(encoding="utf-8")
    # Remove spaces/tabs that precede a newline or end-of-string
    new_content = re.sub(r"[ \t]+(?=\r?\n|\r|$)", "", content, flags=re.MULTILINE)
    if new_content == content:
        return False
    path.write_text(new_content, encoding="utf-8")
    return True


def _fix_final_newline(path: Path) -> bool:
    """Ensure file ends with a newline."""
    content = path.read_text(encoding="utf-8")
    if not content or content.endswith("\n"):
        return False
    path.write_text(content + "\n", encoding="utf-8")
    return True


def _fix_tabs_to_spaces(path: Path) -> bool:
    """Convert leading tabs to 4 spaces (Python convention)."""
    content = path.read_text(encoding="utf-8")
    lines = content.splitlines(keepends=True)
    new_lines = []
    for ln in lines:
        # Only convert leading whitespace tabs, not tabs inside strings
        stripped = ln.lstrip()
        indent = ln[: len(ln) - len(stripped)]
        if "\t" in indent:
            new_indent = indent.replace("\t", "    ")
            new_lines.append(new_indent + stripped)
        else:
            new_lines.append(ln)
    new_content = "".join(new_lines)
    if new_content == content:
        return False
    path.write_text(new_content, encoding="utf-8")
    return True


def _measure_trailing_whitespace(content: str) -> dict:
    lines = content.splitlines()
    count = sum(1 for ln in lines if ln != ln.rstrip())
    return {"trailing_whitespace_lines": count}


def _measure_final_newline(content: str) -> dict:
    return {"ends_with_newline": content.endswith("\n") if content else False}


def _measure_tabs(content: str) -> dict:
    return {"tab_count": content.count("\t")}


def _build_fix_for(failure: Failure) -> Fix | None:
    """Return a concrete Fix for this failure, or None if report-only."""
    cat = failure.category
    if cat == "trailing_whitespace":
        return Fix(
            description="Strip trailing whitespace from all lines",
            category=cat,
            apply=_fix_trailing_whitespace,
            measure=_measure_trailing_whitespace,
        )
    if cat == "missing_final_newline":
        return Fix(
            description="Append a final newline",
            category=cat,
            apply=_fix_final_newline,
            measure=_measure_final_newline,
        )
    if cat == "inconsistent_formatting":
        return Fix(
            description="Convert leading tabs to 4 spaces",
            category=cat,
            apply=_fix_tabs_to_spaces,
            measure=_measure_tabs,
        )
    # Report-only categories (no safe mechanical fix):
    # - nested_loop: requires algorithmic redesign, not mechanical
    # - string_concat_loop: requires understanding data flow
    # - missing_zero_check: requires understanding business logic
    # - function_ignores_params: requires understanding intent
    # - verbose_output: requires understanding if print is intentional
    return None


# ---------- Dimension detectors ----------


def _changed_python_files(root: Path, baseline: str | None) -> list[tuple[str, str]]:
    """Return (rel_path, content) for Python files changed since baseline.

    If baseline is None, scan all Python files in the project (excluding skip dirs).
    If baseline is given, use git diff to find changed files.
    """
    files: list[tuple[str, str]] = []
    if baseline is None:
        # Scan all Python files
        for path in root.rglob("*.py"):
            if any(part in _SKIP_DIRS for part in path.parts):
                continue
            rel = str(path.relative_to(root))
            try:
                content = path.read_text(encoding="utf-8")
                files.append((rel, content))
            except (OSError, UnicodeDecodeError):
                continue
    else:
        # Use git diff to find changed files
        try:
            result = subprocess.run(
                ["git", "diff", "--name-only", baseline],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if result.returncode != 0:
                return files  # git failed, return empty
            changed = [f.strip() for f in result.stdout.splitlines() if f.strip()]
            for rel in changed:
                if not rel.endswith(".py"):
                    continue
                path = root / rel
                if not path.exists():
                    continue
                try:
                    content = path.read_text(encoding="utf-8")
                    files.append((rel, content))
                except (OSError, UnicodeDecodeError):
                    continue
        except (subprocess.TimeoutExpired, OSError):
            pass
    return files


def detect_performance_failures(root: Path, baseline: str | None = None) -> list[Failure]:
    """Detect performance issues: nested loops, string concat in loops."""
    failures: list[Failure] = []
    for rel, content in _changed_python_files(root, baseline):
        failures.extend(
            f for f in _scan_python_file(rel, content) if f.dimension == Dimension.PERFORMANCE
        )
    return failures


def detect_output_quality_failures(root: Path, baseline: str | None = None) -> list[Failure]:
    """Detect output quality issues: formatting, trailing whitespace, debug prints."""
    failures: list[Failure] = []
    for rel, content in _changed_python_files(root, baseline):
        failures.extend(
            f for f in _scan_python_file(rel, content) if f.dimension == Dimension.OUTPUT_QUALITY
        )
    return failures


def detect_edge_case_failures(root: Path, baseline: str | None = None) -> list[Failure]:
    """Detect edge case issues: division without zero check."""
    failures: list[Failure] = []
    for rel, content in _changed_python_files(root, baseline):
        failures.extend(
            f for f in _scan_python_file(rel, content) if f.dimension == Dimension.EDGE_CASES
        )
    return failures


def detect_accuracy_failures(root: Path, baseline: str | None = None) -> list[Failure]:
    """Detect accuracy issues: functions ignoring parameters (stubs)."""
    failures: list[Failure] = []
    for rel, content in _changed_python_files(root, baseline):
        failures.extend(
            f for f in _scan_python_file(rel, content) if f.dimension == Dimension.ACCURACY
        )
    return failures


def detect_context_efficiency_failures(root: Path, baseline: str | None = None) -> list[Failure]:
    """Detect context efficiency issues: overly long docs, duplicate headers."""
    failures: list[Failure] = []
    # Scan markdown files
    for path in root.rglob("*.md"):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        rel = str(path.relative_to(root))
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue

        # Word count check
        words = len(content.split())
        if words > 1000:
            failures.append(
                Failure(
                    dimension=Dimension.CONTEXT_EFFICIENCY,
                    category="verbose_documentation",
                    severity="low",
                    description=f"{rel} is {words} words (consider splitting or condensing)",
                    evidence={"file": rel, "words": words},
                )
            )

        # Duplicate headers check
        headers = [ln.strip() for ln in content.splitlines() if ln.strip().startswith("#")]
        seen = set()
        duplicates = []
        for h in headers:
            if h in seen:
                duplicates.append(h)
            seen.add(h)
        if duplicates:
            failures.append(
                Failure(
                    dimension=Dimension.CONTEXT_EFFICIENCY,
                    category="duplicate_headers",
                    severity="low",
                    description=f"{rel} has duplicate headers: {duplicates[:3]}",
                    evidence={"file": rel, "duplicates": duplicates[:5]},
                )
            )

    return failures


def detect_memory_failures(root: Path, baseline: str | None = None) -> list[Failure]:
    """Detect memory issues: malformed or stale memory files."""
    failures: list[Failure] = []
    memory_dir = root / ".aak" / "memory"
    if not memory_dir.exists():
        return failures

    for path in memory_dir.glob("*.json"):
        rel = str(path.relative_to(root))
        try:
            content = path.read_text(encoding="utf-8")
            data = json.loads(content)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            failures.append(
                Failure(
                    dimension=Dimension.MEMORY,
                    category="corrupted_memory",
                    severity="high",
                    description=f"{rel} is corrupted or unreadable: {e}",
                    evidence={"file": rel, "error": str(e)},
                )
            )
            continue

        # Check structure
        if not isinstance(data, dict):
            failures.append(
                Failure(
                    dimension=Dimension.MEMORY,
                    category="malformed_memory",
                    severity="medium",
                    description=f"{rel} is not a JSON object",
                    evidence={"file": rel},
                )
            )
            continue

        # Check for timestamp
        if "timestamp" not in data and "created" not in data:
            failures.append(
                Failure(
                    dimension=Dimension.MEMORY,
                    category="missing_timestamp",
                    severity="low",
                    description=f"{rel} has no timestamp or created field",
                    evidence={"file": rel},
                )
            )

    return failures


def detect_instruction_following_failures(root: Path, baseline: str | None = None) -> list[Failure]:
    """Detect instruction-following issues: tickets not implemented as specified."""
    failures: list[Failure] = []
    tickets_path = root / "docs" / "tickets.json"
    if not tickets_path.exists():
        return failures

    try:
        tickets = json.loads(tickets_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return failures

    if not isinstance(tickets, list):
        return failures

    # Check if ticket files exist
    for ticket in tickets:
        if not isinstance(ticket, dict):
            continue
        tid = ticket.get("id", "?")
        files = ticket.get("files", [])
        if not isinstance(files, list):
            continue
        for rel in files:
            if not isinstance(rel, str):
                continue
            path = root / rel
            if not path.exists():
                failures.append(
                    Failure(
                        dimension=Dimension.INSTRUCTION_FOLLOWING,
                        category="missing_ticket_file",
                        severity="high",
                        description=f"Ticket {tid} specifies file {rel} which does not exist",
                        evidence={"ticket": tid, "file": rel},
                    )
                )

    return failures


# ---------- Reflection ----------


def _reflect_on_failure(failure: Failure) -> Reflection:
    """Analyze root cause of a failure."""
    cat = failure.category
    dim = failure.dimension

    if cat == "nested_loop":
        root_cause = "O(n^2) algorithm where O(n) or O(n log n) is possible"
        factors = ["lack of data structure optimization", "no hash-based lookup"]
        pattern = "nested_iteration"
        confidence = 0.9
    elif cat == "string_concat_loop":
        root_cause = "String concatenation in loop causes O(n^2) memory allocation"
        factors = ["not using list + join pattern", "immutable string accumulation"]
        pattern = "inefficient_string_building"
        confidence = 0.95
    elif cat == "missing_zero_check":
        root_cause = "Division without guarding against zero divisor"
        factors = ["no input validation", "no try/except for ZeroDivisionError"]
        pattern = "unguarded_division"
        confidence = 0.85
    elif cat == "function_ignores_params":
        root_cause = "Function signature includes parameters that are never used"
        factors = ["stub implementation", "incomplete refactor", "copy-paste error"]
        pattern = "unused_parameters"
        confidence = 0.9
    elif cat == "trailing_whitespace":
        root_cause = "Editor or tool did not strip trailing whitespace"
        factors = ["no pre-commit hook", "editor settings"]
        pattern = "formatting"
        confidence = 1.0
    elif cat == "missing_final_newline":
        root_cause = "File was written without a final newline"
        factors = ["editor settings", "tool behavior"]
        pattern = "formatting"
        confidence = 1.0
    elif cat == "inconsistent_formatting":
        root_cause = "Tabs used instead of spaces (Python convention)"
        factors = ["editor settings", "mixed indentation"]
        pattern = "formatting"
        confidence = 1.0
    elif cat == "verbose_output":
        root_cause = "Debug print statements left in production code"
        factors = ["no logging framework", "debug code not removed"]
        pattern = "debug_leftover"
        confidence = 0.8
    elif cat == "verbose_documentation":
        root_cause = "Documentation is too verbose for efficient context usage"
        factors = ["no word limit", "redundant content"]
        pattern = "verbosity"
        confidence = 0.7
    elif cat == "duplicate_headers":
        root_cause = "Same header appears multiple times in a document"
        factors = ["copy-paste", "poor document structure"]
        pattern = "duplication"
        confidence = 0.9
    elif cat == "corrupted_memory":
        root_cause = "Memory file is corrupted or unreadable"
        factors = ["write error", "concurrent access", "disk failure"]
        pattern = "data_corruption"
        confidence = 0.95
    elif cat == "malformed_memory":
        root_cause = "Memory file has unexpected structure"
        factors = ["schema violation", "write error"]
        pattern = "schema_violation"
        confidence = 0.9
    elif cat == "missing_timestamp":
        root_cause = "Memory file lacks timestamp for staleness detection"
        factors = ["incomplete write", "schema violation"]
        pattern = "missing_metadata"
        confidence = 0.85
    elif cat == "missing_ticket_file":
        root_cause = "Ticket specifies a file that was never created"
        factors = ["incomplete implementation", "ticket not followed"]
        pattern = "missing_implementation"
        confidence = 0.95
    else:
        root_cause = f"Unknown issue in {dim.value} dimension"
        factors = []
        pattern = None
        confidence = 0.5

    return Reflection(
        failure=failure,
        root_cause=root_cause,
        contributing_factors=factors,
        pattern=pattern,
        confidence=confidence,
    )


# ---------- Improvement builder ----------


def _build_improvement(failure: Failure) -> Improvement:
    """Build an Improvement for a failure, with a concrete Fix if available."""
    reflection = _reflect_on_failure(failure)
    fix = _build_fix_for(failure)

    if fix is not None:
        description = f"Apply mechanical fix: {fix.description}"
        implementation = fix.description
        expected_outcome = f"Failure category '{failure.category}' resolved"
        validation_criteria = [
            f"Re-detect: '{failure.category}' failures should be 0",
            "File still parses (for Python files)",
            "No new failures introduced",
        ]
    else:
        description = f"Report-only: {failure.description}"
        implementation = f"No safe mechanical fix available for '{failure.category}'"
        expected_outcome = "Manual review required"
        validation_criteria = []

    return Improvement(
        reflection=reflection,
        description=description,
        implementation=implementation,
        expected_outcome=expected_outcome,
        validation_criteria=validation_criteria,
        fix=fix,
    )


# ---------- Validation ----------


def validate_improvement(
    improvement: Improvement, root: Path, apply: bool = False
) -> ValidationResult:
    """Validate an improvement by applying it, re-detecting, and measuring.

    If ``apply=False``, this is a dry-run: report what would happen without
    modifying files. If ``apply=True``, actually apply the fix, validate it,
    and keep or revert based on the result.

    Returns a ValidationResult with real metrics (before/after counts).
    """
    if improvement.fix is None:
        # Report-only: no fix to validate
        return ValidationResult(
            improvement=improvement,
            passed=True,
            applied=False,
            reverted=False,
            metrics={},
            notes="Report-only: no mechanical fix to apply",
        )

    failure = improvement.reflection.failure
    if failure.file is None:
        return ValidationResult(
            improvement=improvement,
            passed=False,
            applied=False,
            reverted=False,
            metrics={},
            notes="Failure has no file reference",
        )

    path = root / failure.file
    if not path.exists():
        return ValidationResult(
            improvement=improvement,
            passed=False,
            applied=False,
            reverted=False,
            metrics={},
            notes=f"File {failure.file} does not exist",
        )

    # Measure before
    before_content = path.read_text(encoding="utf-8")
    before_metrics = improvement.fix.measure(before_content)
    all_before_failures = _scan_python_file(failure.file, before_content)
    before_failures = [f for f in all_before_failures if f.category == improvement.fix.category]
    before_count = len(before_failures)

    if not apply:
        # Dry-run: report what would happen
        return ValidationResult(
            improvement=improvement,
            passed=True,
            applied=False,
            reverted=False,
            metrics={"before": before_metrics, "before_count": before_count},
            notes=f"Dry-run: would apply fix (category '{improvement.fix.category}', {before_count} failure(s))",
        )

    # Apply the fix
    try:
        changed = improvement.fix.apply(path)
    except Exception as e:
        return ValidationResult(
            improvement=improvement,
            passed=False,
            applied=False,
            reverted=False,
            metrics={"before": before_metrics, "before_count": before_count},
            notes=f"Fix application failed: {e}",
        )

    if not changed:
        return ValidationResult(
            improvement=improvement,
            passed=False,
            applied=False,
            reverted=False,
            metrics={"before": before_metrics, "before_count": before_count},
            notes="Fix reported no change (file already clean?)",
        )

    # Measure after
    after_content = path.read_text(encoding="utf-8")
    after_metrics = improvement.fix.measure(after_content)
    after_failures = [
        f
        for f in _scan_python_file(failure.file, after_content)
        if f.category == improvement.fix.category
    ]
    after_count = len(after_failures)

    # Check if file still parses (for Python files)
    parses = True
    if failure.file.endswith(".py"):
        try:
            ast.parse(after_content)
        except SyntaxError:
            parses = False

    # Check for new failures: compare before/after counts for other categories
    before_other = [f for f in all_before_failures if f.category != improvement.fix.category]
    after_other = [
        f
        for f in _scan_python_file(failure.file, after_content)
        if f.category != improvement.fix.category
    ]
    new_failure_count = len(after_other) - len(before_other)

    # Validation criteria:
    # 1. Target category count dropped to 0
    # 2. File still parses (for Python)
    # 3. No new failures introduced (count didn't increase)
    passed = after_count == 0 and parses and new_failure_count <= 0

    if passed:
        # Keep the fix
        return ValidationResult(
            improvement=improvement,
            passed=True,
            applied=True,
            reverted=False,
            metrics={
                "before": before_metrics,
                "after": after_metrics,
                "before_count": before_count,
                "after_count": after_count,
                "new_failure_count": new_failure_count,
            },
            notes=f"Fix applied and validated: '{improvement.fix.category}' resolved ({before_count} → {after_count})",
        )
    else:
        # Revert the fix
        path.write_text(before_content, encoding="utf-8")
        reasons = []
        if after_count > 0:
            reasons.append(
                f"category '{improvement.fix.category}' still has {after_count} failure(s)"
            )
        if not parses:
            reasons.append("file no longer parses")
        if new_failure_count > 0:
            reasons.append(f"{new_failure_count} new failure(s) introduced")
        return ValidationResult(
            improvement=improvement,
            passed=False,
            applied=True,
            reverted=True,
            metrics={
                "before": before_metrics,
                "after": after_metrics,
                "before_count": before_count,
                "after_count": after_count,
                "new_failure_count": new_failure_count,
            },
            notes=f"Fix reverted: {', '.join(reasons)}",
        )


# ---------- Orchestrator ----------


def run_quality_improvement(root: Path, baseline: str | None = None, apply: bool = False) -> dict:
    """Run the full quality improvement loop.

    Args:
        root: Project root directory.
        baseline: Git baseline for detecting changed files (None = scan all).
        apply: If True, actually apply fixes and validate them. If False,
               detect and report only (dry-run).

    Returns:
        Dict with keys: failures, reflections, improvements, validations, summary.
    """
    root = Path(root)

    # Detect failures across all dimensions
    all_failures: list[Failure] = []
    all_failures.extend(detect_performance_failures(root, baseline))
    all_failures.extend(detect_output_quality_failures(root, baseline))
    all_failures.extend(detect_edge_case_failures(root, baseline))
    all_failures.extend(detect_accuracy_failures(root, baseline))
    all_failures.extend(detect_context_efficiency_failures(root, baseline))
    all_failures.extend(detect_memory_failures(root, baseline))
    all_failures.extend(detect_instruction_following_failures(root, baseline))

    # Reflect on each failure
    reflections = [_reflect_on_failure(f) for f in all_failures]

    # Build improvements
    improvements = [_build_improvement(f) for f in all_failures]

    # Validate improvements (apply + measure if apply=True)
    validations: list[ValidationResult] = []
    if apply:
        for imp in improvements:
            if imp.is_applicable:
                result = validate_improvement(imp, root, apply=True)
                validations.append(result)
            # Report-only improvements are not validated (no fix to apply)

    # Summary
    by_dimension: dict[str, int] = {}
    by_severity: dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    summary = {
        "total_failures": len(all_failures),
        "by_dimension": by_dimension,
        "by_severity": by_severity,
        "applicable_fixes": sum(1 for imp in improvements if imp.is_applicable),
        "report_only": sum(1 for imp in improvements if not imp.is_applicable),
        "fixes_applied": sum(1 for v in validations if v.applied and not v.reverted),
        "fixes_reverted": sum(1 for v in validations if v.reverted),
    }

    for f in all_failures:
        dim = f.dimension.value
        by_dimension[dim] = by_dimension.get(dim, 0) + 1
        by_severity[f.severity] = by_severity.get(f.severity, 0) + 1

    return {
        "failures": all_failures,
        "reflections": reflections,
        "improvements": improvements,
        "validations": validations,
        "summary": summary,
    }


# ---------- CLI ----------


def main() -> int:
    """CLI entry point for quality improvement."""
    import argparse

    parser = argparse.ArgumentParser(description="Run quality improvement loop")
    parser.add_argument(
        "root", nargs="?", default=".", help="Project root (default: current directory)"
    )
    parser.add_argument("--baseline", help="Git baseline for detecting changed files")
    parser.add_argument(
        "--apply", action="store_true", help="Actually apply fixes (default: dry-run)"
    )
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()
    root = Path(args.root)

    result = run_quality_improvement(root, args.baseline, args.apply)

    if args.json:
        # Serialize to JSON (convert dataclasses to dicts)
        import json as json_module

        def serialize(obj):
            if isinstance(obj, (Failure, Reflection, Improvement, ValidationResult)):
                return obj.__dict__
            if isinstance(obj, Enum):
                return obj.value
            if isinstance(obj, Path):
                return str(obj)
            raise TypeError(f"Cannot serialize {type(obj)}")

        print(json_module.dumps(result, default=serialize, indent=2))
    else:
        # Human-readable output
        print("Quality Improvement Report")
        print("==========================")
        print(f"Total failures: {result['summary']['total_failures']}")
        print(f"Applicable fixes: {result['summary']['applicable_fixes']}")
        print(f"Report-only: {result['summary']['report_only']}")
        if args.apply:
            print(f"Fixes applied: {result['summary']['fixes_applied']}")
            print(f"Fixes reverted: {result['summary']['fixes_reverted']}")
        print()

        if result["failures"]:
            print("Failures by dimension:")
            for dim, count in sorted(result["summary"]["by_dimension"].items()):
                print(f"  {dim}: {count}")
            print()

            print("Failures by severity:")
            for sev, count in sorted(result["summary"]["by_severity"].items()):
                if count > 0:
                    print(f"  {sev}: {count}")
            print()

            print("First 10 failures:")
            for f in result["failures"][:10]:
                print(f"  [{f.dimension.value}] {f.category} ({f.severity}): {f.description}")
            print()

        if args.apply and result["validations"]:
            print("Validation results:")
            for v in result["validations"]:
                status = "✓ applied" if v.applied and not v.reverted else "✗ reverted"
                print(f"  {status}: {v.improvement.description}")
                print(f"    {v.notes}")
                if v.metrics:
                    print(f"    Metrics: {v.metrics}")
            print()

    return 0 if result["summary"]["total_failures"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
