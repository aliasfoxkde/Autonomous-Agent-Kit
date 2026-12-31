"""Python wrapper for the Rust accelerator.

Loads the Rust cdylib when it has been built (``cargo build --release`` in
``rust-accelerator/``) and exposes its hot-path functions through ctypes.
Every function returns ``None`` when the library is absent or a call fails,
so callers fall back to the pure-Python implementations in ``gates``,
``insight`` and ``decision``. The harness never depends on the accelerator.

The Rust side returns JSON strings that must be freed with
``aak_accelerator_free``; this module frees them after parsing.
"""

import ctypes
import json
import pathlib

_LIB_PATH = (
    pathlib.Path(__file__).resolve().parent.parent
    / "rust-accelerator"
    / "target"
    / "release"
    / "libaak_accelerator.so"
)

_LIB = None
if _LIB_PATH.exists():
    try:
        _LIB = ctypes.CDLL(str(_LIB_PATH))
        _LIB.aak_accelerator_free.argtypes = [ctypes.c_void_p]
        _LIB.aak_accelerator_free.restype = None
    except OSError:
        _LIB = None


def _call_json(fn_name: str, *args) -> str | None:
    """Call a Rust JSON-returning function; free and return the result."""
    if _LIB is None:
        return None
    fn = getattr(_LIB, fn_name, None)
    if fn is None:
        return None
    fn.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    fn.restype = ctypes.c_void_p
    raw = fn(*args)
    if not raw:
        return None
    try:
        decoded = ctypes.cast(raw, ctypes.c_char_p).value
        return decoded.decode("utf-8") if decoded is not None else None
    finally:
        _LIB.aak_accelerator_free(raw)


def _call_bool(fn_name: str, text: str) -> bool | None:
    if _LIB is None:
        return None
    fn = getattr(_LIB, fn_name, None)
    if fn is None:
        return None
    fn.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    fn.restype = ctypes.c_bool
    data = text.encode("utf-8")
    return bool(fn(data, len(data)))


def detect_stubs_rust(code: str) -> list | None:
    """Stub violations from Rust as [{'line': int, 'description': str}]; None if unavailable."""
    data = code.encode("utf-8")
    raw = _call_json("aak_detect_stubs_json", data, len(data))
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def detect_laziness_rust(code: str) -> list | None:
    """Laziness violations from Rust; None if unavailable."""
    data = code.encode("utf-8")
    raw = _call_json("aak_detect_laziness_json", data, len(data))
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def detect_apology_rust(text: str) -> bool | None:
    """Apology signal from Rust; None if unavailable."""
    return _call_bool("aak_detect_apology", text)


def detect_frustration_rust(text: str) -> bool | None:
    """Frustration signal from Rust; None if unavailable."""
    return _call_bool("aak_detect_frustration", text)


def atomicity_score_rust(
    files_count: int, requirements_count: int, goal_words: int, complexity: str
) -> float | None:
    """Atomicity score from Rust; None if unavailable."""
    if _LIB is None:
        return None
    fn = getattr(_LIB, "aak_atomicity_score", None)
    if fn is None:
        return None
    fn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t]
    fn.restype = ctypes.c_double
    data = complexity.encode("utf-8")
    return float(fn(files_count, requirements_count, goal_words, data, len(data)))
