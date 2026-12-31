"""Unit tests for aak.insight: signal detection, choice ledger, log knowledge."""

from aak import insight


# ---------- caps_ratio ----------
def test_caps_ratio_empty_text():
    assert insight.caps_ratio("") == 0.0


def test_caps_ratio_all_caps():
    assert insight.caps_ratio("STOP THIS NOW") == 1.0


def test_caps_ratio_ignores_single_letters():
    # Single-letter words (len 1) are not counted as caps.
    assert insight.caps_ratio("I am fine") == 0.0


def test_caps_ratio_mixed():
    # 2 caps words (STOP, NOW) out of 3 words.
    assert insight.caps_ratio("STOP this NOW") == 2 / 3


# ---------- scan_signals ----------
def test_scan_signals_detects_apology():
    signals = insight.scan_signals("sorry about that")
    assert any(s["kind"] == "apology" for s in signals)


def test_scan_signals_detects_frustration_phrase():
    signals = insight.scan_signals("this is wrong, fix it")
    assert any(s["kind"] == "frustration" for s in signals)


def test_scan_signals_detects_repeated_punctuation():
    signals = insight.scan_signals("why!!!")
    assert any(s["kind"] == "frustration" for s in signals)


def test_scan_signals_detects_caps_frustration():
    signals = insight.scan_signals("WHY IS THIS BROKEN AGAIN")
    assert any(s["kind"] == "frustration" for s in signals)


def test_scan_signals_clean_text():
    assert insight.scan_signals("The implementation looks correct.") == []


# ---------- hollow_apology ----------
def test_hollow_apology_detects_apology_then_rejection():
    events = [
        {"kind": "signal", "signal": "apology", "step": "T-001-impl"},
        {"kind": "step_rejected", "step": "T-001-impl"},
    ]
    assert insight.hollow_apology(events) is True


def test_hollow_apology_ignores_different_ticket():
    events = [
        {"kind": "signal", "signal": "apology", "step": "T-001-impl"},
        {"kind": "step_rejected", "step": "T-002-impl"},
    ]
    assert insight.hollow_apology(events) is False


def test_hollow_apology_ignores_rejection_without_apology():
    events = [{"kind": "step_rejected", "step": "T-001-impl"}]
    assert insight.hollow_apology(events) is False


# ---------- choice_ledger ----------
def test_choice_ledger_counts_rejections():
    events = [
        {"kind": "step_rejected", "category": "scope"},
        {"kind": "step_rejected", "category": "scope"},
    ]
    ledger = insight.choice_ledger(events)
    assert ledger["scope"]["rejections"] == 2


def test_choice_ledger_counts_good_choices():
    events = [{"kind": "step_passed", "step": "T-001-impl"}]
    ledger = insight.choice_ledger(events)
    assert ledger["impl"]["good"] == 1


def test_choice_ledger_empty():
    assert insight.choice_ledger([]) == {}


# ---------- escalation_level ----------
def test_escalation_level_one():
    assert insight.escalation_level(1) == 1
    assert insight.escalation_level(2) == 1


def test_escalation_level_two():
    assert insight.escalation_level(3) == 2
    assert insight.escalation_level(4) == 2


def test_escalation_level_three():
    assert insight.escalation_level(5) == 3
    assert insight.escalation_level(10) == 3


# ---------- get_measure ----------
def test_get_measure_returns_level_one_by_default():
    measure = insight.get_measure("atomicity", 1)
    assert measure == insight.MEASURES["atomicity"][0]


def test_get_measure_escalates():
    assert insight.get_measure("atomicity", 3) == insight.MEASURES["atomicity"][2]


def test_get_measure_caps_at_last_level():
    assert insight.get_measure("atomicity", 99) == insight.MEASURES["atomicity"][-1]


def test_get_measure_unknown_category_returns_none():
    assert insight.get_measure("nonexistent", 1) is None


# ---------- normalize_error ----------
def test_normalize_error_strips_paths():
    result = insight.normalize_error("error in /home/user/project/file.py")
    assert "<path>" in result
    assert "/home/user" not in result


def test_normalize_error_strips_numbers():
    result = insight.normalize_error("failed after 42 attempts")
    assert "<n>" in result
    assert "42" not in result


def test_normalize_error_strips_hashes():
    result = insight.normalize_error("commit abcdef1234567890 failed")
    assert "<hash>" in result


def test_normalize_error_truncates_to_120():
    result = insight.normalize_error("error " + "x" * 200)
    assert len(result) <= 120


# ---------- audit_log ----------
def test_audit_log_counts_recurring_errors():
    log = "error: thing failed\nerror: thing failed\nerror: thing failed\n"
    knowledge = insight.audit_log(log)
    assert len(knowledge) == 1
    assert knowledge[0]["count"] == 3


def test_audit_log_ignores_non_error_lines():
    log = "info: all good\nerror: bad\n"
    knowledge = insight.audit_log(log)
    assert all("<path>" not in k["signature"] or "bad" in k["signature"] for k in knowledge)
    # Only the error line is analyzed.
    assert sum(k["count"] for k in knowledge) == 1


def test_audit_log_sorted_by_frequency():
    log = "error: rare\nerror: common\nerror: common\nerror: common\n"
    knowledge = insight.audit_log(log)
    counts = [k["count"] for k in knowledge]
    assert counts == sorted(counts, reverse=True)


def test_audit_log_empty():
    assert insight.audit_log("") == []


# ---------- extract_knowledge_from_log ----------
def test_extract_knowledge_from_missing_log(tmp_path):
    knowledge, text = insight.extract_knowledge_from_log(tmp_path / "ghost.log")
    assert knowledge == []
    assert text == ""


def test_extract_knowledge_from_log(tmp_path):
    log = tmp_path / "run.log"
    log.write_text("error: boom\nerror: boom\n", encoding="utf-8")
    knowledge, text = insight.extract_knowledge_from_log(log)
    assert len(knowledge) == 1
    assert knowledge[0]["count"] == 2
    assert "boom" in text
