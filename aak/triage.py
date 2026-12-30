"""Deterministic failure triage and success verification.

When a test fails, this module classifies the failure, extracts specific details,
and routes through a logic tree to generate an actionable diagnosis.
When a test passes, this module verifies the pass is real, not vacuous.

All logic is deterministic — no model opinions.
"""
import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class FailureType(Enum):
    """Deterministic failure classification."""
    ASSERTION = "assertion"
    EXCEPTION = "exception"
    TIMEOUT = "timeout"
    IMPORT = "import"
    SYNTAX = "syntax"
    UNKNOWN = "unknown"


@dataclass
class FailureDiagnosis:
    """Structured diagnosis of a test failure."""
    failure_type: FailureType
    test_name: Optional[str] = None
    file_path: Optional[str] = None
    line_number: Optional[int] = None
    expected: Optional[str] = None
    actual: Optional[str] = None
    error_message: Optional[str] = None
    likely_cause: Optional[str] = None
    suggested_fix: Optional[str] = None


# Deterministic patterns for failure classification
ASSERTION_PATTERNS = [
    re.compile(r"AssertionError", re.IGNORECASE),
    re.compile(r"assert.*==.*failed", re.IGNORECASE),
    re.compile(r"Expected.*but.*got", re.IGNORECASE),
    re.compile(r"FAIL:.*assert", re.IGNORECASE),
]

EXCEPTION_PATTERNS = [
    re.compile(r"Traceback \(most recent call last\)", re.IGNORECASE),
    re.compile(r"^\w+Error:", re.MULTILINE),
    re.compile(r"Exception:", re.IGNORECASE),
]

TIMEOUT_PATTERNS = [
    re.compile(r"timeout", re.IGNORECASE),
    re.compile(r"timed out", re.IGNORECASE),
    re.compile(r"exceeded.*time", re.IGNORECASE),
]

IMPORT_PATTERNS = [
    re.compile(r"ImportError", re.IGNORECASE),
    re.compile(r"ModuleNotFoundError", re.IGNORECASE),
    re.compile(r"No module named", re.IGNORECASE),
    re.compile(r"cannot import", re.IGNORECASE),
]

SYNTAX_PATTERNS = [
    re.compile(r"SyntaxError", re.IGNORECASE),
    re.compile(r"IndentationError", re.IGNORECASE),
    re.compile(r"invalid syntax", re.IGNORECASE),
]

# Patterns for extracting specific details
TEST_NAME_PATTERN = re.compile(r"(?:FAIL|ERROR):?\s+(\S+)", re.IGNORECASE)
FILE_PATTERN = re.compile(r'File "([^"]+)"', re.IGNORECASE)
LINE_PATTERN = re.compile(r'line (\d+)', re.IGNORECASE)
EXPECTED_ACTUAL_PATTERN = re.compile(r"Expected\s+(.+?)\s+but\s+got\s+(.+)", re.IGNORECASE | re.DOTALL)
ASSERT_DETAIL_PATTERN = re.compile(r"assert\s+(.+?)\s*==\s*(.+)", re.IGNORECASE)


def classify_failure(output: str) -> FailureType:
    """Deterministically classify a test failure."""
    for pattern in ASSERTION_PATTERNS:
        if pattern.search(output):
            return FailureType.ASSERTION
    
    for pattern in SYNTAX_PATTERNS:
        if pattern.search(output):
            return FailureType.SYNTAX
    
    for pattern in IMPORT_PATTERNS:
        if pattern.search(output):
            return FailureType.IMPORT
    
    for pattern in TIMEOUT_PATTERNS:
        if pattern.search(output):
            return FailureType.TIMEOUT
    
    for pattern in EXCEPTION_PATTERNS:
        if pattern.search(output):
            return FailureType.EXCEPTION
    
    return FailureType.UNKNOWN


def extract_test_name(output: str) -> Optional[str]:
    """Extract the failing test name from output."""
    match = TEST_NAME_PATTERN.search(output)
    return match.group(1) if match else None


def extract_file_path(output: str) -> Optional[str]:
    """Extract the file path from traceback."""
    match = FILE_PATTERN.search(output)
    return match.group(1) if match else None


def extract_line_number(output: str) -> Optional[int]:
    """Extract the line number from traceback."""
    match = LINE_PATTERN.search(output)
    return int(match.group(1)) if match else None


def extract_expected_actual(output: str) -> tuple[Optional[str], Optional[str]]:
    """Extract expected and actual values from assertion failure."""
    match = EXPECTED_ACTUAL_PATTERN.search(output)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    
    match = ASSERT_DETAIL_PATTERN.search(output)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    
    return None, None


def diagnose_failure(output: str) -> FailureDiagnosis:
    """Deterministically diagnose a test failure."""
    failure_type = classify_failure(output)
    test_name = extract_test_name(output)
    file_path = extract_file_path(output)
    line_number = extract_line_number(output)
    expected, actual = extract_expected_actual(output)
    
    diagnosis = FailureDiagnosis(
        failure_type=failure_type,
        test_name=test_name,
        file_path=file_path,
        line_number=line_number,
        expected=expected,
        actual=actual,
        error_message=output[:500],  # First 500 chars for context
    )
    
    # Determine likely cause and suggested fix based on failure type
    if failure_type == FailureType.ASSERTION:
        diagnosis.likely_cause = "Implementation does not match expected behavior"
        if expected and actual:
            diagnosis.suggested_fix = f"Expected {expected} but got {actual}. Check the implementation logic."
        else:
            diagnosis.suggested_fix = "Review the test assertion and implementation logic."
    
    elif failure_type == FailureType.EXCEPTION:
        diagnosis.likely_cause = "Runtime error in implementation"
        if file_path and line_number:
            diagnosis.suggested_fix = f"Check {file_path}:{line_number} for the error source."
        else:
            diagnosis.suggested_fix = "Review the traceback to find the error source."
    
    elif failure_type == FailureType.TIMEOUT:
        diagnosis.likely_cause = "Operation took too long (infinite loop, slow operation, or resource contention)"
        diagnosis.suggested_fix = "Check for infinite loops, optimize slow operations, or increase timeout."
    
    elif failure_type == FailureType.IMPORT:
        diagnosis.likely_cause = "Missing dependency or incorrect module path"
        diagnosis.suggested_fix = "Verify the module exists and is importable. Check dependencies."
    
    elif failure_type == FailureType.SYNTAX:
        diagnosis.likely_cause = "Syntax error in code"
        if file_path and line_number:
            diagnosis.suggested_fix = f"Fix syntax error at {file_path}:{line_number}."
        else:
            diagnosis.suggested_fix = "Fix the syntax error in the code."
    
    else:
        diagnosis.likely_cause = "Unknown failure type"
        diagnosis.suggested_fix = "Review the error output manually."
    
    return diagnosis


def format_diagnosis(diagnosis: FailureDiagnosis) -> str:
    """Format a diagnosis for injection into prompts."""
    lines = [f"# FAILURE TRIAGE ({diagnosis.failure_type.value})"]
    
    if diagnosis.test_name:
        lines.append(f"Test: {diagnosis.test_name}")
    if diagnosis.file_path:
        lines.append(f"File: {diagnosis.file_path}")
        if diagnosis.line_number:
            lines.append(f"Line: {diagnosis.line_number}")
    if diagnosis.expected and diagnosis.actual:
        lines.append(f"Expected: {diagnosis.expected}")
        lines.append(f"Actual: {diagnosis.actual}")
    
    lines.append(f"\nLikely cause: {diagnosis.likely_cause}")
    lines.append(f"Suggested fix: {diagnosis.suggested_fix}")
    
    return "\n".join(lines)


# ---------- Success verification ----------
VACUOUS_PASS_PATTERNS = [
    re.compile(r"^\s*pass\s*$", re.MULTILINE),
    re.compile(r"^\s*\.\.\.\s*$", re.MULTILINE),
    re.compile(r"^\s*return\s+(0|None|True|False)\s*$", re.MULTILINE),
    re.compile(r"@pytest\.mark\.skip", re.IGNORECASE),
    re.compile(r"@unittest\.skip", re.IGNORECASE),
]


def verify_success(test_code: str, output: str) -> tuple[bool, Optional[str]]:
    """Verify that a test pass is real, not vacuous.
    
    Returns (is_real_pass, reason_if_vacuous).
    """
    # Check for vacuous patterns in test code
    for pattern in VACUOUS_PASS_PATTERNS:
        if pattern.search(test_code):
            return False, "Test contains vacuous pattern (pass, ..., skip, or constant return)"
    
    # Check if test actually ran (not skipped)
    if "skipped" in output.lower() and "passed" not in output.lower():
        return False, "Test was skipped, not actually run"
    
    # Check if test has assertions
    if "assert" not in test_code.lower() and "expect" not in test_code.lower():
        return False, "Test has no assertions (cannot prove correctness)"
    
    return True, None


def format_success_verification(is_real: bool, reason: Optional[str]) -> str:
    """Format success verification result."""
    if is_real:
        return "# SUCCESS VERIFICATION\nTest pass is real and meaningful."
    else:
        return f"# SUCCESS VERIFICATION FAILED\n{reason}\n\nDo not trust this pass. Fix the test."


# ---------- Fix validation sub-loop ----------
@dataclass
class FixHypothesis:
    """A proposed fix with validation criteria."""
    description: str
    target_file: Optional[str] = None
    target_line: Optional[int] = None
    validation_command: Optional[str] = None
    expected_outcome: Optional[str] = None


def generate_fix_hypothesis(diagnosis: FailureDiagnosis) -> FixHypothesis:
    """Generate a fix hypothesis based on the diagnosis."""
    hypothesis = FixHypothesis(
        description=diagnosis.suggested_fix or "Review and fix the issue",
        target_file=diagnosis.file_path,
        target_line=diagnosis.line_number,
    )
    
    # Add validation command based on failure type
    if diagnosis.failure_type == FailureType.ASSERTION:
        hypothesis.validation_command = "Run the failing test in isolation"
        hypothesis.expected_outcome = "Test passes"
    elif diagnosis.failure_type == FailureType.EXCEPTION:
        hypothesis.validation_command = "Run the code that triggered the exception"
        hypothesis.expected_outcome = "No exception raised"
    elif diagnosis.failure_type == FailureType.IMPORT:
        hypothesis.validation_command = "Try importing the module"
        hypothesis.expected_outcome = "Import succeeds"
    elif diagnosis.failure_type == FailureType.SYNTAX:
        hypothesis.validation_command = "Check syntax with python -m py_compile"
        hypothesis.expected_outcome = "No syntax errors"
    
    return hypothesis


def format_fix_hypothesis(hypothesis: FixHypothesis) -> str:
    """Format a fix hypothesis for the agent."""
    lines = ["# FIX HYPOTHESIS (validate before applying)"]
    lines.append(f"Proposed fix: {hypothesis.description}")
    
    if hypothesis.target_file:
        lines.append(f"Target: {hypothesis.target_file}")
        if hypothesis.target_line:
            lines.append(f"Line: {hypothesis.target_line}")
    
    if hypothesis.validation_command:
        lines.append(f"\nValidation: {hypothesis.validation_command}")
    if hypothesis.expected_outcome:
        lines.append(f"Expected: {hypothesis.expected_outcome}")
    
    lines.append("\nDo NOT apply this fix until validation passes.")
    return "\n".join(lines)


def validate_fix_in_isolation(validation_command: str, root: str) -> tuple[bool, str]:
    """Validate a fix in isolation before applying it.
    
    Returns (is_valid, output).
    """
    import subprocess
    import shlex
    
    try:
        result = subprocess.run(
            shlex.split(validation_command),
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30
        )
        output = result.stdout + result.stderr
        is_valid = result.returncode == 0
        return is_valid, output
    except subprocess.TimeoutExpired:
        return False, "Validation command timed out"
    except Exception as e:
        return False, f"Validation failed: {e}"


def format_sub_loop_guidance(diagnosis: FailureDiagnosis, hypothesis: FixHypothesis) -> str:
    """Format guidance for the fix validation sub-loop."""
    lines = [
        "# FIX VALIDATION SUB-LOOP",
        "",
        "Do NOT use trial-and-error. Follow this process:",
        "",
        "1. DIAGNOSE: Understand the root cause (see triage above)",
        "2. HYPOTHESIZE: Propose a specific fix (see hypothesis below)",
        "3. VALIDATE: Test the fix in isolation before applying",
        "4. APPLY: Only apply the fix after validation passes",
        "5. VERIFY: Confirm the original failure is resolved",
        "",
        "If validation fails, return to step 2 with a new hypothesis.",
        "Do not proceed until the fix is proven.",
    ]
    return "\n".join(lines)