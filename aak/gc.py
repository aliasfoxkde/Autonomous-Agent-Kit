"""Dream-cycle garbage collection: reclaim stale state without losing knowledge.

Scans ``$AAK_STATE_HOME`` (default ``~/.aak``) for residue left by test runs,
crashed builds, and abandoned projects. Before deleting any log, extracts
recurring error patterns into the shared knowledge base so lessons survive
the cleanup. Never touches ``shared/`` (the knowledge base) or ``kit/`` (the
installed kit copy).

Deterministic: no subprocess calls, no model opinions, no network.
"""

import contextlib
import os
import pathlib
import shutil
import time
from typing import Any

from . import insight, knowledge

# Directory name prefixes that are always safe to delete when stale.
_CACHE_PREFIX = "aak-cache-"
_TMP_PREFIX = "tmp"

# Directories that are never deleted regardless of age.
_PROTECTED = {"shared", "kit"}

# File patterns considered stale within a project state directory.
_STALE_FILE_GLOBS = ("prompt-*.md", "*.log")


def _state_base() -> pathlib.Path:
    """Resolve the state home directory, respecting AAK_STATE_HOME."""
    return pathlib.Path(os.environ.get("AAK_STATE_HOME", pathlib.Path.home() / ".aak"))


def classify(entry: pathlib.Path) -> str:
    """Classify a state directory entry.

    Returns one of: "protected", "cache-residue", "tmp-residue", "project".
    """
    name = entry.name
    if name in _PROTECTED:
        return "protected"
    if name.startswith(_CACHE_PREFIX):
        return "cache-residue"
    if name.startswith(_TMP_PREFIX):
        return "tmp-residue"
    return "project"


def scan_state_dirs(base: pathlib.Path | None = None) -> list[pathlib.Path]:
    """Enumerate all children of the state home directory."""
    base = base or _state_base()
    if not base.is_dir():
        return []
    return sorted(base.iterdir())


def _dir_age_days(path: pathlib.Path) -> float:
    """Age of the directory in days, based on its mtime."""
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return 0.0
    return (time.time() - mtime) / 86400


def _file_age_days(path: pathlib.Path) -> float:
    """Age of a file in days, based on its mtime."""
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return 0.0
    return (time.time() - mtime) / 86400


def stale_files(directory: pathlib.Path, max_age_days: float) -> list[pathlib.Path]:
    """Find files in directory matching stale patterns and older than max_age_days.

    Checks ``prompt-*.md`` and ``*.log`` files. Returns list of paths to delete.
    """
    if not directory.is_dir():
        return []
    result: list[pathlib.Path] = []
    for pattern in _STALE_FILE_GLOBS:
        result.extend(
            f for f in directory.glob(pattern)
            if f.is_file() and _file_age_days(f) > max_age_days
        )
    return result


def extract_insights(directory: pathlib.Path, project_name: str | None = None) -> int:
    """Extract knowledge from log files before deletion.

    Calls ``insight.extract_knowledge_from_log`` on each ``*.log`` file and
    records any lessons to the shared knowledge base. Returns the number of
    knowledge entries extracted.

    The project_name is used to tag lessons; if None, derived from directory name.
    """
    if not directory.is_dir():
        return 0
    extracted = 0
    project_root = pathlib.Path(project_name) if project_name else directory
    for log_file in directory.glob("*.log"):
        if not log_file.is_file():
            continue
        try:
            entries, _text = insight.extract_knowledge_from_log(log_file)
        except (OSError, ValueError):
            continue
        if entries:
            lessons = [
                {
                    "category": "gc-extracted",
                    "instruction": f"Recurring error pattern: {e['signature']}",
                    "evidence": f"Observed {e['count']} time(s) in {log_file.name}",
                }
                for e in entries
            ]
            try:
                knowledge.record_postmortem(project_root, lessons)
                extracted += len(lessons)
            except (OSError, ValueError):
                pass
    return extracted


def _dir_size(path: pathlib.Path) -> int:
    """Total size of all files under path, in bytes."""
    total = 0
    with contextlib.suppress(OSError):
        for f in path.rglob("*"):
            if f.is_file():
                with contextlib.suppress(OSError):
                    total += f.stat().st_size
    return total


def reclaim(
    base: pathlib.Path | None = None,
    dry_run: bool = False,
    max_age_days: float = 7.0,
) -> dict:
    """Run the dream-cycle GC: scan, extract insights, delete stale state.

    Args:
        base: State home directory (default: $AAK_STATE_HOME or ~/.aak).
        dry_run: If True, report what would be deleted without deleting.
        max_age_days: Minimum age in days for a directory to be considered stale.

    Returns:
        Report dict with keys: scanned, deleted, bytes_reclaimed, insights_extracted,
        skipped_protected, skipped_fresh, errors.
    """
    base = base or _state_base()
    report: dict[str, Any] = {
        "scanned": 0,
        "deleted": 0,
        "bytes_reclaimed": 0,
        "insights_extracted": 0,
        "skipped_protected": 0,
        "skipped_fresh": 0,
        "errors": [],
    }

    if not base.is_dir():
        return report

    for entry in scan_state_dirs(base):
        report["scanned"] += 1
        kind = classify(entry)

        if kind == "protected":
            report["skipped_protected"] += 1
            continue

        # For cache/tmp residue: delete if older than max_age_days.
        if kind in ("cache-residue", "tmp-residue"):
            age = _dir_age_days(entry)
            if age <= max_age_days:
                report["skipped_fresh"] += 1
                continue
            size = _dir_size(entry)
            if not dry_run:
                try:
                    shutil.rmtree(entry)
                    report["deleted"] += 1
                    report["bytes_reclaimed"] += size
                except OSError as e:
                    report["errors"].append(f"{entry.name}: {e}")
            else:
                report["deleted"] += 1  # counted as "would delete"
                report["bytes_reclaimed"] += size
            continue

        # For project directories: extract insights from stale logs, then
        # delete the directory if it's older than max_age_days and empty
        # after insight extraction (or if all files are stale).
        if kind == "project":
            age = _dir_age_days(entry)
            if age <= max_age_days:
                report["skipped_fresh"] += 1
                continue

            # Extract insights before deletion.
            with contextlib.suppress(Exception):
                n = extract_insights(entry, project_name=entry.name)
                report["insights_extracted"] += n

            # Delete stale files within the project dir.
            stale = stale_files(entry, max_age_days)
            size_before = _dir_size(entry)
            if not dry_run:
                for f in stale:
                    with contextlib.suppress(OSError):
                        f.unlink()
                # If directory is now empty (or nearly), remove it.
                try:
                    remaining = list(entry.iterdir())
                    if not remaining:
                        entry.rmdir()
                        report["deleted"] += 1
                        report["bytes_reclaimed"] += size_before
                    else:
                        # Partial cleanup: count reclaimed bytes from deleted files.
                        size_after = _dir_size(entry)
                        report["bytes_reclaimed"] += size_before - size_after
                except OSError:
                    pass
            else:
                report["bytes_reclaimed"] += size_before

    return report
