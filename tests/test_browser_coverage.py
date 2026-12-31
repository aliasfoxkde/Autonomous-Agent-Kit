"""Coverage tests for aak/browser.py error and success paths.

Covers the branches the main suite misses: OSError and nonzero-returncode
handling in fetch_markdown/fetch_json, TimeoutExpired and success in
fetch_html, and TimeoutExpired/OSError in fetch_png. All subprocess calls
are mocked; no real browser is ever spawned.
"""

import subprocess

from aak import browser


def _available(monkeypatch):
    monkeypatch.setattr(browser, "browser_available", lambda: True)


def _raise_oserror(*args, **kwargs):
    raise OSError("no exec")


def _raise_timeout(*args, **kwargs):
    raise subprocess.TimeoutExpired(cmd="lightpanda", timeout=1)


class _Result:
    def __init__(self, returncode: int, stdout):
        self.returncode = returncode
        self.stdout = stdout


# ---------- fetch_markdown ----------


def test_fetch_markdown_oserror(monkeypatch):
    _available(monkeypatch)
    monkeypatch.setattr(browser.subprocess, "run", _raise_oserror)
    assert browser.fetch_markdown("http://x") is None


def test_fetch_markdown_nonzero(monkeypatch):
    _available(monkeypatch)
    monkeypatch.setattr(
        browser.subprocess, "run", lambda *a, **k: _Result(1, "")
    )
    assert browser.fetch_markdown("http://x") is None


# ---------- fetch_html ----------


def test_fetch_html_timeout(monkeypatch):
    _available(monkeypatch)
    monkeypatch.setattr(browser.subprocess, "run", _raise_timeout)
    assert browser.fetch_html("http://x") is None


def test_fetch_html_success(monkeypatch):
    _available(monkeypatch)
    monkeypatch.setattr(
        browser.subprocess, "run", lambda *a, **k: _Result(0, "<html/>")
    )
    assert browser.fetch_html("http://x") == "<html/>"


# ---------- fetch_json ----------


def test_fetch_json_oserror(monkeypatch):
    _available(monkeypatch)
    monkeypatch.setattr(browser.subprocess, "run", _raise_oserror)
    assert browser.fetch_json("http://x") is None


def test_fetch_json_nonzero(monkeypatch):
    _available(monkeypatch)
    monkeypatch.setattr(
        browser.subprocess, "run", lambda *a, **k: _Result(2, "")
    )
    assert browser.fetch_json("http://x") is None


# ---------- fetch_png ----------


def test_fetch_png_timeout(monkeypatch, tmp_path):
    _available(monkeypatch)
    monkeypatch.setattr(browser.subprocess, "run", _raise_timeout)
    assert browser.fetch_png("http://x", tmp_path / "shot.png") is False


def test_fetch_png_oserror(monkeypatch, tmp_path):
    _available(monkeypatch)
    monkeypatch.setattr(browser.subprocess, "run", _raise_oserror)
    assert browser.fetch_png("http://x", tmp_path / "shot.png") is False


def test_fetch_png_nonzero_with_output(monkeypatch, tmp_path):
    _available(monkeypatch)
    monkeypatch.setattr(
        browser.subprocess, "run", lambda *a, **k: _Result(1, b"partial")
    )
    out = tmp_path / "shot.png"
    assert browser.fetch_png("http://x", out) is False
    assert not out.exists()


def test_fetch_png_creates_parent_dirs(monkeypatch, tmp_path):
    _available(monkeypatch)
    monkeypatch.setattr(
        browser.subprocess, "run", lambda *a, **k: _Result(0, b"\x89PNG")
    )
    out = tmp_path / "deep" / "nested" / "shot.png"
    assert browser.fetch_png("http://x", out) is True
    assert out.read_bytes() == b"\x89PNG"
