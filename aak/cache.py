"""Content-digest-keyed cache for expensive deterministic checks.

The cache lives outside the project tree (state_dir), so the agent cannot edit
it by accident. Keys are sha256 digests of a check's inputs (tool identity plus
file contents or request payload), so unchanged inputs reuse the stored result
and changed inputs recompute. Every cache error degrades to a miss: the cache
is an optimization, never a correctness dependency.
"""

import hashlib
import json

from .core import state_dir

# Process-wide hit/miss counters. The engine is one process per run, so the
# report can surface how much work the cache saved.
_STATS = {"hits": 0, "misses": 0}


def stats():
    """Return a copy of the hit/miss counters."""
    return dict(_STATS)


def cache_dir(root):
    """Cache directory for this project, outside the worktree."""
    return state_dir(root) / "cache"


def content_key(*parts):
    """Deterministic cache key from arbitrary parts (tool name, paths, digests)."""
    h = hashlib.sha256()
    for part in parts:
        h.update(str(part).encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:32]


def cache_get(root, key):
    """Return the cached value for key, or None on miss or corrupt entry."""
    path = cache_dir(root) / f"{key}.json"
    if not path.is_file():
        _STATS["misses"] += 1
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        _STATS["misses"] += 1
        return None
    _STATS["hits"] += 1
    return value


def cache_put(root, key, value):
    """Store value under key. Failures are silent: the cache is advisory."""
    try:
        directory = cache_dir(root)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{key}.json").write_text(json.dumps(value), encoding="utf-8")
    except (OSError, TypeError, ValueError):
        pass
