"""Screenshot and image analysis.

Deterministic checks first (size, format, blank detection, dominant colors),
then OCR via tesseract when available. No model opinions: every result is
a measured fact about the pixels. Degrades gracefully when tools are absent.
"""

import pathlib
import shutil
import struct
import subprocess
import zlib


def ocr_available() -> bool:
    """True when tesseract is on PATH."""
    return shutil.which("tesseract") is not None


def image_size(path: pathlib.Path) -> tuple[int, int] | None:
    """Return (width, height) from PNG/IHDR or JPEG SOF markers. None if unreadable."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        return (w, h)
    if data[:2] == b"\xff\xd8":  # JPEG
        i = 2
        while i < len(data) - 9:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (
                0xC0,
                0xC1,
                0xC2,
                0xC3,
                0xC5,
                0xC6,
                0xC7,
                0xC9,
                0xCA,
                0xCB,
                0xCD,
                0xCE,
                0xCF,
            ):
                h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                return (w, h)
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            length = struct.unpack(">H", data[i + 2 : i + 4])[0]
            i += 2 + length
        return None
    return None


def is_blank(path: pathlib.Path, threshold: int = 2) -> bool:
    """True when the image is (near-)uniform: one color, or near-blank.

    Deterministic: decodes PNG via zlib, samples pixels, checks variance.
    For non-PNG images, falls back to file-size heuristic (tiny file = likely blank).
    """
    try:
        data = path.read_bytes()
    except OSError:
        return False
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        # Non-PNG: heuristic. A blank 100x100 PNG compresses to ~100 bytes;
        # a JPEG of a blank page is similarly tiny.
        return len(data) < 500
    # Decode PNG IDAT chunks (8-bit RGB/RGBA/gray only; sufficient for screenshots).
    w, h = image_size(path) or (0, 0)
    if w == 0 or h == 0 or w * h > 50_000_000:
        return False
    idat = b""
    i = 8
    while i < len(data):
        length = struct.unpack(">I", data[i : i + 4])[0]
        ctype = data[i + 4 : i + 8]
        if ctype == b"IDAT":
            idat += data[i + 8 : i + 8 + length]
        i += 12 + length
        if ctype == b"IEND":
            break
    try:
        raw = zlib.decompress(idat)
    except zlib.error:
        return False
    # Sample: count distinct byte values in the raw scanline data.
    # A blank image has near-zero variance; content-rich images have high variance.
    if len(raw) < 100:
        return True
    sample = raw[:: max(1, len(raw) // 10000)]
    distinct = len(set(sample))
    return distinct <= threshold


def dominant_colors(path: pathlib.Path, n: int = 5) -> list[str]:
    """Extract dominant colors as hex strings. PNG only; empty list otherwise."""
    try:
        data = path.read_bytes()
    except OSError:
        return []
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return []
    w, h = image_size(path) or (0, 0)
    if w == 0 or h == 0:
        return []
    idat = b""
    i = 8
    while i < len(data):
        length = struct.unpack(">I", data[i : i + 4])[0]
        ctype = data[i + 4 : i + 8]
        if ctype == b"IDAT":
            idat += data[i + 8 : i + 8 + length]
        i += 12 + length
        if ctype == b"IEND":
            break
    try:
        raw = zlib.decompress(idat)
    except zlib.error:
        return []
    # Count RGB triples (assume 8-bit RGB, filter byte per scanline).
    stride = w * 3 + 1
    counts: dict[tuple[int, int, int], int] = {}
    for row in range(h):
        base = row * stride + 1
        for col in range(0, w, max(1, w // 200)):  # sample columns
            off = base + col * 3
            if off + 2 >= len(raw):
                break
            px = (raw[off], raw[off + 1], raw[off + 2])
            counts[px] = counts.get(px, 0) + 1
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:n]
    return [f"#{px[0]:02x}{px[1]:02x}{px[2]:02x}" for px, _ in top]


def ocr_text(path: pathlib.Path, timeout: int = 60) -> str | None:
    """Extract text from an image via tesseract. Returns None when unavailable or failed."""
    if not ocr_available():
        return None
    try:
        r = subprocess.run(
            ["tesseract", str(path), "-"],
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


def analyze_image(path: pathlib.Path) -> dict:
    """Full deterministic analysis of an image. Returns a facts dict."""
    result: dict = {"path": str(path), "exists": path.exists()}
    if not result["exists"]:
        return result
    result["size_bytes"] = path.stat().st_size
    dims = image_size(path)
    result["dimensions"] = list(dims) if dims else None
    result["blank"] = is_blank(path)
    result["colors"] = dominant_colors(path)
    result["ocr"] = ocr_text(path)
    return result
