"""Lightweight browser automation via Lightpanda.

Lightpanda is a headless browser built from scratch for AI agents: 16x less
memory, 9x faster than Chromium. Written in Zig. Interfaces:
- CLI fetch: one-off page extraction (markdown, HTML, PDF)
- CDP server: Puppeteer/Playwright/chromedp compatibility
- MCP server: interactive agent workflows
- Agent mode: plain-English browsing with PandaScript replay

This module uses the CLI fetch interface for one-off extraction and can
start a CDP server for more complex automation. Degrades gracefully when
lightpanda is absent.
"""

import pathlib
import shutil
import subprocess


def browser_available() -> bool:
    """True when lightpanda is on PATH."""
    return shutil.which("lightpanda") is not None


def fetch_markdown(url: str, timeout: int = 30) -> str | None:
    """Fetch a URL and return its content as markdown. Returns None on failure.

    Uses `lightpanda fetch --dump markdown <url>`.
    """
    if not browser_available():
        return None
    try:
        r = subprocess.run(
            ["lightpanda", "fetch", "--dump", "markdown", url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    except OSError:
        return None
    if r.returncode != 0:
        return None
    return r.stdout


def fetch_html(url: str, timeout: int = 30) -> str | None:
    """Fetch a URL and return its serialized HTML. Returns None on failure.

    Uses `lightpanda fetch --dump html <url>`.
    """
    if not browser_available():
        return None
    try:
        r = subprocess.run(
            ["lightpanda", "fetch", "--dump", "html", url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    except OSError:
        return None
    if r.returncode != 0:
        return None
    return r.stdout


def fetch_json(url: str, timeout: int = 30) -> str | None:
    """Fetch a URL and return raw JSON output. Returns None on failure.

    Uses `lightpanda fetch --json <url>`.
    """
    if not browser_available():
        return None
    try:
        r = subprocess.run(
            ["lightpanda", "fetch", "--json", url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    except OSError:
        return None
    if r.returncode != 0:
        return None
    return r.stdout


def serve_cdp(port: int = 9222, host: str = "127.0.0.1") -> subprocess.Popen | None:
    """Start a Lightpanda CDP server. Returns the Popen handle, or None if unavailable.

    The server speaks Chrome DevTools Protocol, compatible with Puppeteer,
    Playwright, and chromedp. Caller is responsible for terminating the process.
    """
    if not browser_available():
        return None
    try:
        p = subprocess.Popen(
            ["lightpanda", "serve", "--host", host, "--port", str(port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError:
        return None
    return p


def fetch_png(url: str, out_path: pathlib.Path, timeout: int = 30) -> bool:
    """Render a URL as PNG and save to out_path. Returns True on success.

    Uses `lightpanda fetch --dump png <url>`. Note: Lightpanda renders the
    layout engine's view of the page, not pixel-accurate browser rendering.
    For pixel-accurate screenshots, a full browser (Chrome/Chromium) is needed.
    """
    if not browser_available():
        return False
    try:
        r = subprocess.run(
            ["lightpanda", "fetch", "--dump", "png", url],
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False
    except OSError:
        return False
    if r.returncode != 0 or not r.stdout:
        return False
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(r.stdout)
    return True
