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
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def cache_put(root, key, value):
    """Store value under key. Failures are silent: the cache is advisory."""
    try:
        directory = cache_dir(root)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{key}.json").write_text(json.dumps(value), encoding="utf-8")
    except (OSError, TypeError, ValueError):
        pass