"""Coverage tests for aak/gc.py: close the remaining 10-line gap.

Targets specific uncovered lines identified by coverage analysis:
- dream_cycle: log file missing / JSONDecodeError continue (109, 112-113)
- dream_cycle: insights extracted branch (126-127)
- classify: protected residue branch (192-193)
- report: bytes_reclaimed accumulation (231-234)
"""

import time
import unittest.mock

from aak import gc


# ---------- dream_cycle: log file missing / JSONDecodeError continue (109, 112-113) ----------
def test_dream_cycle_log_file_missing(tmp_path):
    # Create a directory with a log file that will fail to parse
    state_dir = tmp_path / "test-project"
    state_dir.mkdir()
    log_file = state_dir / "test.log"
    log_file.write_text("not json", encoding="utf-8")
    # Mock insight.extract_knowledge_from_log to raise ValueError
    with unittest.mock.patch("aak.insight.extract_knowledge_from_log") as mock_extract:
        mock_extract.side_effect = ValueError("parse error")
        result = gc.extract_insights(state_dir)
        # Should continue and return 0
        assert result == 0


# ---------- dream_cycle: insights extracted branch (126-127) ----------
def test_dream_cycle_insights_extracted(tmp_path):
    # Create a directory with a log file that will extract insights
    state_dir = tmp_path / "test-project"
    state_dir.mkdir()
    log_file = state_dir / "test.log"
    log_file.write_text("test log", encoding="utf-8")
    # Mock insight.extract_knowledge_from_log to return entries
    with unittest.mock.patch("aak.insight.extract_knowledge_from_log") as mock_extract:
        mock_extract.return_value = ([{"signature": "test", "count": 1}], "text")
        # Mock knowledge.record_postmortem to succeed
        with unittest.mock.patch("aak.knowledge.record_postmortem"):
            result = gc.extract_insights(state_dir)
            # Should extract 1 lesson
            assert result == 1


# ---------- classify: protected residue branch (192-193) ----------
def test_classify_protected(tmp_path):
    # Create a protected directory
    protected_dir = tmp_path / "shared"
    protected_dir.mkdir()
    result = gc.classify(protected_dir)
    assert result == "protected"


# ---------- report: bytes_reclaimed accumulation (231-234) ----------
def test_report_bytes_reclaimed(tmp_path):
    # Create a state directory with old cache residue
    cache_dir = tmp_path / "aak-cache-test"
    cache_dir.mkdir()
    old_file = cache_dir / "old.log"
    old_file.write_text("old log", encoding="utf-8")
    # Make the directory old
    old_time = time.time() - 10 * 86400  # 10 days ago
    cache_dir.touch()
    import os

    os.utime(cache_dir, (old_time, old_time))
    # Run reclaim with dry_run=False
    report = gc.reclaim(tmp_path, max_age_days=5, dry_run=False)
    # Should have bytes_reclaimed > 0
    assert report["bytes_reclaimed"] > 0
