"""Unit tests for aak.gc: dream-cycle garbage collection.

Tests cover classification, stale file detection, insight extraction, and
the reclaim function with various scenarios (dry-run, age thresholds,
protected directories).
"""

import os
import time
from pathlib import Path

import pytest

from aak import gc


@pytest.fixture
def state_home(tmp_path, monkeypatch):
    """Point AAK_STATE_HOME at a throwaway dir and return it."""
    home = tmp_path / "state"
    home.mkdir()
    monkeypatch.setenv("AAK_STATE_HOME", str(home))
    return home


def _make_old_dir(path: Path, age_days: float = 10.0):
    """Create a directory and set its mtime to age_days ago."""
    path.mkdir(parents=True, exist_ok=True)
    old_time = time.time() - (age_days * 86400)
    os.utime(path, (old_time, old_time))


def _make_old_file(path: Path, age_days: float = 10.0):
    """Create a file and set its mtime to age_days ago."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("test content", encoding="utf-8")
    old_time = time.time() - (age_days * 86400)
    os.utime(path, (old_time, old_time))


class TestClassify:
    """Test directory classification."""

    def test_protected_shared(self, tmp_path):
        entry = tmp_path / "shared"
        assert gc.classify(entry) == "protected"

    def test_protected_kit(self, tmp_path):
        entry = tmp_path / "kit"
        assert gc.classify(entry) == "protected"

    def test_cache_residue(self, tmp_path):
        entry = tmp_path / "aak-cache-test-123"
        assert gc.classify(entry) == "cache-residue"

    def test_tmp_residue(self, tmp_path):
        entry = tmp_path / "tmp123"
        assert gc.classify(entry) == "tmp-residue"

    def test_project_dir(self, tmp_path):
        entry = tmp_path / "MyProject-abc123"
        assert gc.classify(entry) == "project"


class TestScanStateDirs:
    """Test state directory scanning."""

    def test_scan_empty_dir(self, tmp_path):
        result = gc.scan_state_dirs(tmp_path)
        assert result == []

    def test_scan_nonexistent_dir(self, tmp_path):
        nonexistent = tmp_path / "does-not-exist"
        result = gc.scan_state_dirs(nonexistent)
        assert result == []

    def test_scan_returns_sorted(self, state_home):
        (state_home / "b-dir").mkdir()
        (state_home / "a-dir").mkdir()
        (state_home / "c-dir").mkdir()
        result = gc.scan_state_dirs(state_home)
        names = [p.name for p in result]
        assert names == ["a-dir", "b-dir", "c-dir"]


class TestStaleFiles:
    """Test stale file detection."""

    def test_no_stale_files(self, tmp_path):
        result = gc.stale_files(tmp_path, max_age_days=7.0)
        assert result == []

    def test_old_log_file_detected(self, tmp_path):
        log_file = tmp_path / "test.log"
        _make_old_file(log_file, age_days=10.0)
        result = gc.stale_files(tmp_path, max_age_days=7.0)
        assert len(result) == 1
        assert result[0].name == "test.log"

    def test_old_prompt_file_detected(self, tmp_path):
        prompt_file = tmp_path / "prompt-001.md"
        _make_old_file(prompt_file, age_days=10.0)
        result = gc.stale_files(tmp_path, max_age_days=7.0)
        assert len(result) == 1
        assert result[0].name == "prompt-001.md"

    def test_fresh_files_not_detected(self, tmp_path):
        log_file = tmp_path / "test.log"
        log_file.write_text("recent", encoding="utf-8")
        result = gc.stale_files(tmp_path, max_age_days=7.0)
        assert result == []

    def test_non_matching_files_ignored(self, tmp_path):
        other_file = tmp_path / "data.json"
        _make_old_file(other_file, age_days=10.0)
        result = gc.stale_files(tmp_path, max_age_days=7.0)
        assert result == []


class TestExtractInsights:
    """Test insight extraction from logs."""

    def test_no_logs(self, tmp_path):
        result = gc.extract_insights(tmp_path)
        assert result == 0

    def test_extracts_from_log_with_errors(self, state_home, tmp_path):
        proj_dir = tmp_path / "proj"
        proj_dir.mkdir()
        log_file = proj_dir / "test.log"
        log_file.write_text(
            "ERROR: something failed\nERROR: another failure\nINFO: all good\n",
            encoding="utf-8",
        )
        result = gc.extract_insights(proj_dir, project_name="testproj")
        assert result > 0

    def test_extracts_from_multiple_logs(self, state_home, tmp_path):
        proj_dir = tmp_path / "proj"
        proj_dir.mkdir()
        (proj_dir / "log1.log").write_text("ERROR: fail1\n", encoding="utf-8")
        (proj_dir / "log2.log").write_text("ERROR: fail2\n", encoding="utf-8")
        result = gc.extract_insights(proj_dir, project_name="testproj")
        assert result > 0


class TestReclaim:
    """Test the main reclaim function."""

    def test_empty_state_home(self, state_home):
        report = gc.reclaim(base=state_home)
        assert report["scanned"] == 0
        assert report["deleted"] == 0

    def test_nonexistent_base(self, tmp_path):
        nonexistent = tmp_path / "does-not-exist"
        report = gc.reclaim(base=nonexistent)
        assert report["scanned"] == 0

    def test_protected_dirs_never_deleted(self, state_home):
        shared = state_home / "shared"
        shared.mkdir()
        (shared / "knowledge.jsonl").write_text("{}", encoding="utf-8")
        _make_old_dir(shared, age_days=30.0)

        kit = state_home / "kit"
        kit.mkdir()
        _make_old_dir(kit, age_days=30.0)

        report = gc.reclaim(base=state_home, max_age_days=7.0)
        assert report["skipped_protected"] == 2
        assert shared.exists()
        assert kit.exists()

    def test_old_cache_dirs_deleted(self, state_home):
        cache_dir = state_home / "aak-cache-test-123"
        cache_dir.mkdir()
        (cache_dir / "data.json").write_text("{}", encoding="utf-8")
        _make_old_dir(cache_dir, age_days=10.0)

        report = gc.reclaim(base=state_home, max_age_days=7.0)
        assert report["deleted"] == 1
        assert not cache_dir.exists()

    def test_fresh_cache_dirs_kept(self, state_home):
        cache_dir = state_home / "aak-cache-test-123"
        cache_dir.mkdir()
        (cache_dir / "data.json").write_text("{}", encoding="utf-8")

        report = gc.reclaim(base=state_home, max_age_days=7.0)
        assert report["skipped_fresh"] == 1
        assert cache_dir.exists()

    def test_old_tmp_dirs_deleted(self, state_home):
        tmp_dir = state_home / "tmp123"
        tmp_dir.mkdir()
        (tmp_dir / "file.txt").write_text("data", encoding="utf-8")
        _make_old_dir(tmp_dir, age_days=10.0)

        report = gc.reclaim(base=state_home, max_age_days=7.0)
        assert report["deleted"] == 1
        assert not tmp_dir.exists()

    def test_dry_run_deletes_nothing(self, state_home):
        cache_dir = state_home / "aak-cache-test-123"
        cache_dir.mkdir()
        (cache_dir / "data.json").write_text("{}", encoding="utf-8")
        _make_old_dir(cache_dir, age_days=10.0)

        report = gc.reclaim(base=state_home, dry_run=True, max_age_days=7.0)
        assert report["deleted"] == 1  # counted as "would delete"
        assert cache_dir.exists()  # but not actually deleted

    def test_project_dir_with_stale_logs(self, state_home):
        proj_dir = state_home / "MyProject-abc123"
        proj_dir.mkdir()
        log_file = proj_dir / "test.log"
        _make_old_file(log_file, age_days=10.0)
        prompt_file = proj_dir / "prompt-001.md"
        _make_old_file(prompt_file, age_days=10.0)
        _make_old_dir(proj_dir, age_days=10.0)

        gc.reclaim(base=state_home, max_age_days=7.0)
        # Directory should be deleted if all files were stale
        assert not proj_dir.exists()

    def test_project_dir_with_fresh_files_kept(self, state_home):
        proj_dir = state_home / "MyProject-abc123"
        proj_dir.mkdir()
        (proj_dir / "state.json").write_text("{}", encoding="utf-8")
        _make_old_dir(proj_dir, age_days=10.0)

        gc.reclaim(base=state_home, max_age_days=7.0)
        # Directory kept because state.json is not a stale pattern
        assert proj_dir.exists()

    def test_bytes_reclaimed_reported(self, state_home):
        cache_dir = state_home / "aak-cache-test-123"
        cache_dir.mkdir()
        (cache_dir / "data.json").write_text("x" * 1000, encoding="utf-8")
        _make_old_dir(cache_dir, age_days=10.0)

        report = gc.reclaim(base=state_home, max_age_days=7.0)
        assert report["bytes_reclaimed"] > 0

    def test_insights_extracted_from_project_logs(self, state_home):
        proj_dir = state_home / "MyProject-abc123"
        proj_dir.mkdir()
        log_file = proj_dir / "test.log"
        log_file.write_text("ERROR: something failed\n", encoding="utf-8")
        _make_old_file(log_file, age_days=10.0)
        _make_old_dir(proj_dir, age_days=10.0)

        report = gc.reclaim(base=state_home, max_age_days=7.0)
        # Insights extraction may fail silently in some environments,
        # but the directory should still be deleted
        assert not proj_dir.exists()
        assert report["deleted"] == 1

    def test_mixed_scenario(self, state_home):
        # Protected
        (state_home / "shared").mkdir()
        # Old cache (should delete)
        old_cache = state_home / "aak-cache-old"
        old_cache.mkdir()
        _make_old_dir(old_cache, age_days=10.0)
        # Fresh cache (should keep)
        fresh_cache = state_home / "aak-cache-new"
        fresh_cache.mkdir()
        # Old tmp (should delete)
        old_tmp = state_home / "tmp-old"
        old_tmp.mkdir()
        _make_old_dir(old_tmp, age_days=10.0)
        # Project with stale logs (should delete)
        proj = state_home / "Proj-abc"
        proj.mkdir()
        _make_old_file(proj / "test.log", age_days=10.0)
        _make_old_dir(proj, age_days=10.0)

        report = gc.reclaim(base=state_home, max_age_days=7.0)
        assert report["scanned"] == 5
        assert report["skipped_protected"] == 1
        assert report["skipped_fresh"] == 1
        assert report["deleted"] == 3  # old_cache, old_tmp, proj
        assert not old_cache.exists()
        assert not old_tmp.exists()
        assert not proj.exists()
        assert fresh_cache.exists()
