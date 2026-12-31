"""Coverage tests for aak/vision.py: target 99% coverage.

Covers the missing lines: JPEG marker scanning, is_blank zlib error and small
raw, dominant_colors OSError and zlib error and bounds check, ocr_text
TimeoutExpired and OSError and returncode.
"""

import struct
import subprocess
import zlib
from unittest.mock import patch

from aak import vision


def _make_png(width: int, height: int, color: tuple[int, int, int] = (255, 0, 0)) -> bytes:
    """Create a minimal valid PNG file."""
    # PNG signature
    signature = b"\x89PNG\r\n\x1a\n"

    # IHDR chunk
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8-bit RGB
    ihdr_crc = struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF)
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + ihdr_crc

    # IDAT chunk (raw image data)
    raw = b""
    for _ in range(height):
        raw += b"\x00"  # filter byte
        for _ in range(width):
            raw += bytes(color)
    compressed = zlib.compress(raw)
    idat_crc = struct.pack(">I", zlib.crc32(b"IDAT" + compressed) & 0xFFFFFFFF)
    idat = struct.pack(">I", len(compressed)) + b"IDAT" + compressed + idat_crc

    # IEND chunk
    iend_crc = struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
    iend = struct.pack(">I", 0) + b"IEND" + iend_crc

    return signature + ihdr + idat + iend


class TestImageSizeCoverage:
    def test_jpeg_marker_scanning(self, tmp_path):
        # Create a minimal JPEG-like file with markers
        jpeg_data = b"\xff\xd8"  # SOI
        jpeg_data += b"\xff\xe0"  # APP0 marker
        jpeg_data += struct.pack(">H", 4)  # length
        jpeg_data += b"JFIF"
        jpeg_data += b"\x00" * 10
        # SOF0 marker with dimensions
        jpeg_data += b"\xff\xc0"
        jpeg_data += struct.pack(">H", 17)  # length
        jpeg_data += b"\x08"  # precision
        jpeg_data += struct.pack(">HH", 100, 200)  # height, width
        jpeg_data += b"\x03"  # number of components
        jpeg_data += b"\xff\xd9"  # EOI

        img = tmp_path / "test.jpg"
        img.write_bytes(jpeg_data)
        size = vision.image_size(img)
        assert size == (200, 100)  # (width, height)

    def test_jpeg_no_sof_marker(self, tmp_path):
        # JPEG without SOF marker
        jpeg_data = b"\xff\xd8\xff\xe0" + struct.pack(">H", 4) + b"JFIF" + b"\x00" * 10
        jpeg_data += b"\xff\xd9"

        img = tmp_path / "test.jpg"
        img.write_bytes(jpeg_data)
        size = vision.image_size(img)
        assert size is None

    def test_unknown_format(self, tmp_path):
        img = tmp_path / "test.xyz"
        img.write_bytes(b"not an image")
        size = vision.image_size(img)
        assert size is None


class TestIsBlankCoverage:
    def test_zlib_error(self, tmp_path):
        # Create a PNG with invalid IDAT data
        png_data = b"\x89PNG\r\n\x1a\n"
        # IHDR
        ihdr_data = struct.pack(">IIBBBBB", 10, 10, 8, 2, 0, 0, 0)
        ihdr_crc = struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF)
        ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + ihdr_crc
        # Invalid IDAT (not compressed)
        idat_data = b"invalid compressed data"
        idat_crc = struct.pack(">I", zlib.crc32(b"IDAT" + idat_data) & 0xFFFFFFFF)
        idat = struct.pack(">I", len(idat_data)) + b"IDAT" + idat_data + idat_crc
        # IEND
        iend_crc = struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
        iend = struct.pack(">I", 0) + b"IEND" + iend_crc

        img = tmp_path / "test.png"
        img.write_bytes(png_data + ihdr + idat + iend)
        result = vision.is_blank(img)
        assert result is False

    def test_small_raw_data(self, tmp_path):
        # Create a PNG with very small raw data (< 100 bytes)
        png_data = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
        ihdr_crc = struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF)
        ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + ihdr_crc
        # Small raw data
        raw = b"\x00\xff\x00\x00\x00\xff\x00\x00\x00\xff\x00"  # 11 bytes
        compressed = zlib.compress(raw)
        idat_crc = struct.pack(">I", zlib.crc32(b"IDAT" + compressed) & 0xFFFFFFFF)
        idat = struct.pack(">I", len(compressed)) + b"IDAT" + compressed + idat_crc
        iend_crc = struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
        iend = struct.pack(">I", 0) + b"IEND" + iend_crc

        img = tmp_path / "test.png"
        img.write_bytes(png_data + ihdr + idat + iend)
        result = vision.is_blank(img)
        assert result is True  # Small data is considered blank


class TestDominantColorsCoverage:
    def test_oserror(self, tmp_path):
        # Non-existent file
        img = tmp_path / "nonexistent.png"
        result = vision.dominant_colors(img)
        assert result == []

    def test_not_png(self, tmp_path):
        img = tmp_path / "test.jpg"
        img.write_bytes(b"not a png")
        result = vision.dominant_colors(img)
        assert result == []

    def test_zlib_error(self, tmp_path):
        # PNG with invalid IDAT
        png_data = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", 10, 10, 8, 2, 0, 0, 0)
        ihdr_crc = struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF)
        ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + ihdr_crc
        idat_data = b"invalid"
        idat_crc = struct.pack(">I", zlib.crc32(b"IDAT" + idat_data) & 0xFFFFFFFF)
        idat = struct.pack(">I", len(idat_data)) + b"IDAT" + idat_data + idat_crc
        iend_crc = struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
        iend = struct.pack(">I", 0) + b"IEND" + iend_crc

        img = tmp_path / "test.png"
        img.write_bytes(png_data + ihdr + idat + iend)
        result = vision.dominant_colors(img)
        assert result == []

    def test_valid_png(self, tmp_path):
        # Create a valid PNG with known colors
        png_bytes = _make_png(10, 10, (255, 0, 0))
        img = tmp_path / "test.png"
        img.write_bytes(png_bytes)
        result = vision.dominant_colors(img)
        assert len(result) > 0
        assert result[0] == "#ff0000"


class TestOcrTextCoverage:
    def test_timeout_expired(self, tmp_path):
        img = tmp_path / "test.png"
        img.write_bytes(_make_png(10, 10))

        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="tesseract", timeout=60)
            result = vision.ocr_text(img)
            assert result is None

    def test_oserror(self, tmp_path):
        img = tmp_path / "test.png"
        img.write_bytes(_make_png(10, 10))

        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = OSError("command not found")
            result = vision.ocr_text(img)
            assert result is None

    def test_nonzero_returncode(self, tmp_path):
        img = tmp_path / "test.png"
        img.write_bytes(_make_png(10, 10))

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=["tesseract"], returncode=1, stdout="", stderr="error"
            )
            result = vision.ocr_text(img)
            assert result is None

    def test_successful_ocr(self, tmp_path):
        img = tmp_path / "test.png"
        img.write_bytes(_make_png(10, 10))

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=["tesseract"], returncode=0, stdout="extracted text", stderr=""
            )
            result = vision.ocr_text(img)
            assert result == "extracted text"
