"""Unit tests for aak.triage: failure classification, diagnosis, fix sub-loop."""

from aak import triage


# ---------- classify_failure ----------
def test_classify_assertion():
    assert triage.classify_failure("AssertionError: 1 != 2") == triage.FailureType.ASSERTION


def test_classify_expected_but_got():
    assert triage.classify_failure("Expected 5 but got 3") == triage.FailureType.ASSERTION


def test_classify_syntax():
    assert triage.classify_failure("SyntaxError: invalid syntax") == triage.FailureType.SYNTAX


def test_classify_import():
    assert triage.classify_failure("ModuleNotFoundError: No module named 'foo'") == (
        triage.FailureType.IMPORT
    )


def test_classify_timeout():
    assert triage.classify_failure("operation timed out") == triage.FailureType.TIMEOUT


def test_classify_exception():
    assert triage.classify_failure("Traceback (most recent call last):\nValueError: bad") == (
        triage.FailureType.EXCEPTION
    )


def test_classify_unknown():
    assert triage.classify_failure("something odd happened") == triage.FailureType.UNKNOWN


# ---------- extractors ----------
def test_extract_test_name():
    assert triage.extract_test_name("FAIL: test_foo_bar") == "test_foo_bar"


def test_extract_test_name_missing():
    assert triage.extract_test_name("no test here") is None


def test_extract_file_path():
    assert triage.extract_file_path('File "src/app.py", line 10') == "src/app.py"


def test_extract_file_path_missing():
    assert triage.extract_file_path("no file") is None


def test_extract_line_number():
    assert triage.extract_line_number("line 42") == 42


def test_extract_line_number_missing():
    assert triage.extract_line_number("no line") is None


def test_extract_expected_actual():
    expected, actual = triage.extract_expected_actual("Expected 5 but got 3")
    assert expected == "5"
    assert actual == "3"


def test_extract_expected_actual_from_assert():
    expected, actual = triage.extract_expected_actual("assert x == y")
    assert expected == "x"
    assert actual == "y"


def test_extract_expected_actual_missing():
    assert triage.extract_expected_actual("nothing") == (None, None)


# ---------- diagnose_failure ----------
def test_diagnose_assertion_failure():
    diagnosis = triage.diagnose_failure("FAIL: test_x\nExpected 5 but got 3")
    assert diagnosis.failure_type == triage.FailureType.ASSERTION
    assert diagnosis.test_name == "test_x"
    assert diagnosis.expected == "5"
    assert diagnosis.actual == "3"
    assert diagnosis.suggested_fix is not None


def test_diagnose_exception_with_location():
    diagnosis = triage.diagnose_failure(
        'Traceback (most recent call last):\n  File "src/app.py", line 10\nValueError: bad'
    )
    assert diagnosis.failure_type == triage.FailureType.EXCEPTION
    assert diagnosis.file_path == "src/app.py"
    assert diagnosis.line_number == 10
    assert "src/app.py:10" in diagnosis.suggested_fix


def test_diagnose_timeout():
    diagnosis = triage.diagnose_failure("operation timed out")
    assert diagnosis.failure_type == triage.FailureType.TIMEOUT
    assert "infinite loop" in diagnosis.likely_cause.lower() or "too long" in (
        diagnosis.likely_cause.lower()
    )


def test_diagnose_unknown():
    diagnosis = triage.diagnose_failure("weird stuff")
    assert diagnosis.failure_type == triage.FailureType.UNKNOWN
    assert diagnosis.likely_cause == "Unknown failure type"


def test_format_diagnosis_includes_details():
    diagnosis = triage.diagnose_failure("FAIL: test_x\nExpected 5 but got 3")
    text = triage.format_diagnosis(diagnosis)
    assert "FAILURE TRIAGE" in text
    assert "test_x" in text
    assert "Expected: 5" in text


# ---------- verify_success ----------
def test_verify_success_real_pass():
    is_real, reason = triage.verify_success("def test_x():\n    assert f() == 1\n", "1 passed")
    assert is_real is True
    assert reason is None


def test_verify_success_vacuous_pass_body():
    is_real, reason = triage.verify_success("def test_x():\n    pass\n", "1 passed")
    assert is_real is False
    assert "vacuous" in reason.lower()


def test_verify_success_skipped():
    is_real, reason = triage.verify_success("def test_x():\n    assert True\n", "1 skipped")
    assert is_real is False
    assert "skipped" in reason.lower()


def test_verify_success_no_assertions():
    is_real, reason = triage.verify_success("def test_x():\n    f()\n", "1 passed")
    assert is_real is False
    assert "no assertions" in reason.lower()


def test_format_success_verification_real():
    text = triage.format_success_verification(True, None)
    assert "real and meaningful" in text


def test_format_success_verification_failed():
    text = triage.format_success_verification(False, "vacuous")
    assert "FAILED" in text
    assert "vacuous" in text


# ---------- fix hypothesis ----------
def test_generate_fix_hypothesis_assertion():
    diagnosis = triage.diagnose_failure("FAIL: test_x\nExpected 5 but got 3")
    hypothesis = triage.generate_fix_hypothesis(diagnosis)
    assert hypothesis.validation_command == "Run the failing test in isolation"
    assert hypothesis.expected_outcome == "Test passes"


def test_generate_fix_hypothesis_import():
    diagnosis = triage.diagnose_failure("ModuleNotFoundError: No module named 'foo'")
    hypothesis = triage.generate_fix_hypothesis(diagnosis)
    assert hypothesis.validation_command == "Try importing the module"


def test_generate_fix_hypothesis_syntax():
    diagnosis = triage.diagnose_failure("SyntaxError: invalid syntax")
    hypothesis = triage.generate_fix_hypothesis(diagnosis)
    assert "py_compile" in hypothesis.validation_command


def test_format_fix_hypothesis():
    diagnosis = triage.diagnose_failure("FAIL: test_x\nExpected 5 but got 3")
    hypothesis = triage.generate_fix_hypothesis(diagnosis)
    text = triage.format_fix_hypothesis(hypothesis)
    assert "FIX HYPOTHESIS" in text
    assert "Do NOT apply" in text


# ---------- validate_fix_in_isolation ----------
def test_validate_fix_in_isolation_success(tmp_path):
    is_valid, _ = triage.validate_fix_in_isolation("true", str(tmp_path))
    assert is_valid is True


def test_validate_fix_in_isolation_failure(tmp_path):
    is_valid, _ = triage.validate_fix_in_isolation("false", str(tmp_path))
    assert is_valid is False


def test_validate_fix_in_isolation_timeout(tmp_path, monkeypatch):
    # Force the 30s timeout to fire immediately so the timeout path is hit
    # deterministically without a slow sleep.
    import subprocess

    def _fast_timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="sleep", timeout=0)

    monkeypatch.setattr(subprocess, "run", _fast_timeout)
    is_valid, output = triage.validate_fix_in_isolation("sleep 100", str(tmp_path))
    assert is_valid is False
    assert "timed out" in output


def test_format_sub_loop_guidance():
    diagnosis = triage.diagnose_failure("FAIL: test_x\nExpected 5 but got 3")
    hypothesis = triage.generate_fix_hypothesis(diagnosis)
    text = triage.format_sub_loop_guidance(diagnosis, hypothesis)
    assert "FIX VALIDATION SUB-LOOP" in text
    assert "DIAGNOSE" in text
