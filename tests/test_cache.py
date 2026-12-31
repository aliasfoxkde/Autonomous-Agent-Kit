"""Unit tests for aak.cache: content-digest-keyed advisory cache."""

import json

from aak import cache


def _reset_stats():
    cache._STATS.update({"hits": 0, "misses": 0})


def test_content_key_is_deterministic():
    assert cache.content_key("tool", "a", "b") == cache.content_key("tool", "a", "b")


def test_content_key_differs_on_different_parts():
    assert cache.content_key("tool", "a") != cache.content_key("tool", "b")


def test_content_key_is_stable_length():
    assert len(cache.content_key("x")) == 32


def test_cache_dir_is_under_state_home(project, state_home):
    d = cache.cache_dir(project)
    assert d.name == "cache"
    assert d.parent.parent == state_home
    assert d.parent.name.startswith(project.name)


def test_put_then_get_roundtrip(project):
    cache.cache_put(project, "k1", {"result": 42})
    assert cache.cache_get(project, "k1") == {"result": 42}


def test_get_missing_key_returns_none(project):
    _reset_stats()
    assert cache.cache_get(project, "nope") is None
    assert cache.stats()["misses"] == 1


def test_get_corrupt_entry_returns_none(project):
    d = cache.cache_dir(project)
    d.mkdir(parents=True, exist_ok=True)
    (d / "bad.json").write_text("{not json", encoding="utf-8")
    _reset_stats()
    assert cache.cache_get(project, "bad") is None
    assert cache.stats()["misses"] == 1


def test_put_is_silent_on_unserializable(project):
    # A value json cannot serialize must not raise; the cache is advisory.
    cache.cache_put(project, "obj", {"set": {1, 2}})
    assert cache.cache_get(project, "obj") is None


def test_stats_counts_hits_and_misses(project):
    _reset_stats()
    cache.cache_put(project, "k", [1, 2, 3])
    cache.cache_get(project, "k")  # hit
    cache.cache_get(project, "k")  # hit
    cache.cache_get(project, "absent")  # miss
    s = cache.stats()
    assert s["hits"] == 2
    assert s["misses"] == 1


def test_stats_returns_a_copy(project):
    s = cache.stats()
    s["hits"] = 999
    assert cache.stats()["hits"] != 999


def test_cached_value_is_json_roundtripped(project):
    cache.cache_put(project, "k", "text")
    raw = (cache.cache_dir(project) / "k.json").read_text(encoding="utf-8")
    assert json.loads(raw) == "text"
