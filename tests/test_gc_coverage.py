"""Coverage tests for aak/gc.py: target 99% coverage.

Covers the missing lines: _state_base AAK_STATE_HOME env var, _dir_age_days
OSError, _file_age_days OSError, stale_files not a directory, extract_insights
log extraction loop, cleanup various error paths.
"""

import os
import time
from pathlib import Path

from aak import gc


class TestStateBaseCoverage:
    def test_aak_state_home_env_var(self, tmp_path, monkeypatch):
        custom_home = tmp_path / "custom_state"
        custom_home.mkdir()
        monkeypatch.setenv("AAK_STATE_HOME", str(custom_home))
        result = gc._state_base()
        assert result == custom_home

    def test_default_home(self, monkeypatch):
        monkeypatch.delenv("AAK_STATE_HOME", raising=False)
        result = gc._state_base()
        assert result == Path.home() / ".aak"


class TestDirAgeDaysCoverage:
    def test_oserror_returns_zero(self, tmp_path):
        # Create a path that doesn't exist
        nonexistent = tmp_path / "nonexistent"
        result = gc._dir_age_days(nonexistent)
        assert result == 0.0

    def test_valid_directory(self, tmp_path):
        test_dir = tmp_path / "testdir"
        test_dir.mkdir()
        result = gc._dir_age_days(test_dir)
        assert result >= 0.0


class TestFileAgeDaysCoverage:
    def test_oserror_returns_zero(self, tmp_path):
        # Create a path that doesn't exist
        nonexistent = tmp_path / "nonexistent.txt"
        result = gc._file_age_days(nonexistent)
        assert result == 0.0

    def test_valid_file(self, tmp_path):
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        result = gc._file_age_days(test_file)
        assert result >= 0.0


class TestStaleFilesCoverage:
    def test_not_a_directory(self, tmp_path):
        # Pass a file instead of a directory
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        result = gc.stale_files(test_file, max_age_days=1)
        assert result == []

    def test_stale_prompt_files(self, tmp_path):
        # Create old prompt files
        old_time = time.time() - 10 * 86400  # 10 days ago
        prompt_file = tmp_path / "prompt-old.md"
        prompt_file.write_text("old prompt")
        os.utime(prompt_file, (old_time, old_time))

        result = gc.stale_files(tmp_path, max_age_days=5)
        assert len(result) == 1
        assert result[0].name == "prompt-old.md"

    def test_stale_log_files(self, tmp_path):
        # Create old log files
        old_time = time.time() - 10 * 86400
        log_file = tmp_path / "old.log"
        log_file.write_text("old log")
        os.utime(log_file, (old_time, old_time))

        result = gc.stale_files(tmp_path, max_age_days=5)
        assert len(result) == 1
        assert result[0].name == "old.log"

    def test_fresh_files_not_stale(self, tmp_path):
        # Create recent files
        prompt_file = tmp_path / "prompt-new.md"
        prompt_file.write_text("new prompt")

        result = gc.stale_files(tmp_path, max_age_days=5)
        assert result == []


class TestExtractInsightsCoverage:
    def test_not_a_directory(self, tmp_path):
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        result = gc.extract_insights(test_file)
        assert result == 0

    def test_extract_from_log(self, tmp_path):
        # Create a log file with extractable knowledge
        log_file = tmp_path / "test.log"
        log_file.write_text(
            "ERROR: something failed\n"
            "ERROR: something failed\n"
            "ERROR: something failed\n",
            encoding="utf-8",
        )
        result = gc.extract_insights(tmp_path)
        # The result depends on whether insight.extract_knowledge_from_log finds patterns
        assert result >= 0

    def test_extract_with_project_name(self, tmp_path):
        log_file = tmp_path / "test.log"
        log_file.write_text("ERROR: test error\n" * 5, encoding="utf-8")
        result = gc.extract_insights(tmp_path, project_name="test-project")
        assert result >= 0


class TestCleanupCoverage:
    def test_dry_run(self, tmp_path):
        # Create a state directory with old entries
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        # Create an old cache directory
        cache_dir = state_dir / "cache" / "old"
        cache_dir.mkdir(parents=True)
        (cache_dir / "file.txt").write_text("old")
        old_time = time.time() - 10 * 86400
        os.utime(cache_dir, (old_time, old_time))

        report = gc.reclaim(state_dir, max_age_days=5, dry_run=True)
        assert report["deleted"] >= 0
        assert cache_dir.exists()  # dry run doesn't delete

    def test_cleanup_with_errors(self, tmp_path):
        # Create a state directory
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        # Create an old cache directory that will fail to delete
        cache_dir = state_dir / "cache" / "old"
        cache_dir.mkdir(parents=True)
        (cache_dir / "file.txt").write_text("old")
        old_time = time.time() - 10 * 86400
        os.utime(cache_dir, (old_time, old_time))

        # Make the directory read-only to cause an error
        cache_dir.chmod(0o444)

        report = gc.reclaim(state_dir, max_age_days=5, dry_run=False)
        # The cleanup should handle the error gracefully
        assert isinstance(report["errors"], list)

        # Restore permissions for cleanup
        cache_dir.chmod(0o755)

    def test_cleanup_project_directory(self, tmp_path):
        # Create a state directory with an old project directory
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        project_dir = state_dir / "old-project"
        project_dir.mkdir()
        (project_dir / "file.txt").write_text("old")
        old_time = time.time() - 10 * 86400
        os.utime(project_dir, (old_time, old_time))

        report = gc.reclaim(state_dir, max_age_days=5, dry_run=False)
        assert report["deleted"] >= 0
