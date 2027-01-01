"""Coverage tests for aak/gc.py: close the remaining 8-line gap.

Targets specific uncovered lines identified by coverage analysis:
- extract_insights: record_postmortem failure (108, 125-126)
- reclaim: rmtree OSError (191-192)
- reclaim: dry_run project branch (230-233)
"""

import os
import time
import unittest.mock

from aak import gc


def _age(path, days):
    t = time.time() - days * 86400
    os.utime(path, (t, t))


# ---------- extract_insights: record_postmortem failure (108, 125-126) ----------
def test_extract_insights_record_failure(tmp_path):
    """A log with entries whose record_postmortem fails still counts as 0."""
    log_file = tmp_path / "test.log"
    log_file.write_text("some log content", encoding="utf-8")
    with (
        unittest.mock.patch(
            "aak.insight.extract_knowledge_from_log",
            return_value=([{"signature": "err", "count": 2}], "text"),
        ),
        unittest.mock.patch("aak.knowledge.record_postmortem", side_effect=OSError("disk full")),
    ):
        assert gc.extract_insights(tmp_path) == 0


def test_extract_insights_success(tmp_path):
    """Entries recorded successfully are counted."""
    log_file = tmp_path / "test.log"
    log_file.write_text("some log content", encoding="utf-8")
    with (
        unittest.mock.patch(
            "aak.insight.extract_knowledge_from_log",
            return_value=([{"signature": "err", "count": 2}], "text"),
        ),
        unittest.mock.patch("aak.knowledge.record_postmortem"),
    ):
        assert gc.extract_insights(tmp_path) == 1


# ---------- reclaim: rmtree OSError (191-192) ----------
def test_reclaim_rmtree_error(tmp_path):
    """A cache-residue dir that fails to delete is reported in errors."""
    cache_dir = tmp_path / "aak-cache-old"
    cache_dir.mkdir()
    (cache_dir / "junk.bin").write_bytes(b"x" * 100)
    _age(cache_dir, 10)
    with unittest.mock.patch("aak.gc.shutil.rmtree", side_effect=OSError("busy")):
        report = gc.reclaim(tmp_path, max_age_days=5, dry_run=False)
    assert report["deleted"] == 0
    assert any("busy" in e for e in report["errors"])


# ---------- reclaim: dry_run project branch (230-233) ----------
def test_reclaim_dry_run_project(tmp_path):
    """Dry run counts a stale project dir's bytes without deleting."""
    proj = tmp_path / "proj-abc123"
    proj.mkdir()
    (proj / "prompt-1.md").write_text("old prompt", encoding="utf-8")
    _age(proj, 10)
    report = gc.reclaim(tmp_path, max_age_days=5, dry_run=True)
    assert report["bytes_reclaimed"] > 0
    # Nothing was deleted
    assert proj.exists()
    assert (proj / "prompt-1.md").exists()


def test_reclaim_project_partial_cleanup(tmp_path):
    """A project dir with fresh files keeps them; reclaimed bytes are counted."""
    proj = tmp_path / "proj-def456"
    proj.mkdir()
    stale = proj / "prompt-old.md"
    stale.write_text("old prompt", encoding="utf-8")
    _age(stale, 10)
    fresh = proj / "fresh.md"
    fresh.write_text("keep me", encoding="utf-8")
    _age(proj, 10)
    report = gc.reclaim(tmp_path, max_age_days=5, dry_run=False)
    assert not stale.exists()
    assert fresh.exists()
    assert report["bytes_reclaimed"] > 0
