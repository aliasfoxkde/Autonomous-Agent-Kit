"""Language detection and toolchain profiles for hill-climb quality measurement.

Detects the primary language of a project and returns the commands used to
measure test pass rate, lint cleanliness, and type cleanliness. Keeps
climb.py language-agnostic: Rust, JS/TS, Go, Python, and generic Makefile
projects all get appropriate commands instead of hardcoded pytest/ruff/mypy.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from .core import sh


@dataclass
class Toolchain:
    """Commands for measuring one quality dimension in one language."""

    language: str
    # Test command; exit code 0 = all pass. Empty string = not applicable.
    test: str = ""
    # Lint command; exit code 0 = clean. Empty string = not applicable.
    lint: str = ""
    # Type-check command; exit code 0 = clean. Empty string = not applicable.
    types: str = ""
    # Source file glob for docs-coverage counting.
    source_glob: str = "*.py"
    # Whether the test command exists in this project (else tests score neutral).
    has_tests: bool = True


def _cargo_profile(root: Path) -> Toolchain:
    """Rust project: cargo test / clippy / check."""
    has_clippy = shutil.which("cargo-clippy") is not None
    lint = "cargo clippy --quiet -- -D warnings" if has_clippy else "cargo fmt --check"
    return Toolchain(
        language="rust",
        test="cargo test --quiet",
        lint=lint,
        types="cargo check --quiet",
        source_glob="*.rs",
    )


def _node_profile(root: Path) -> Toolchain:
    """JS/TS project: package.json scripts, falling back to npx tools."""
    pkg_path = root / "package.json"
    scripts: dict = {}
    if pkg_path.is_file():
        try:
            scripts = json.loads(pkg_path.read_text(encoding="utf-8")).get("scripts", {})
        except (json.JSONDecodeError, OSError):
            scripts = {}

    # Test: prefer npm test script; vitest/jest direct if no script.
    if "test" in scripts:
        test = "npm test --if-present"
    elif (root / "node_modules" / ".bin" / "vitest").exists():
        test = "npx vitest run"
    elif (root / "node_modules" / ".bin" / "jest").exists():
        test = "npx jest --ci"
    else:
        test = ""

    # Lint: prefer lint script; eslint if available.
    if "lint" in scripts:
        lint = "npm run lint --if-present"
    elif (root / "node_modules" / ".bin" / "eslint").exists():
        lint = "npx eslint ."
    else:
        lint = ""

    # Types: tsc --noEmit when TypeScript is configured.
    types: str = ""
    if (root / "tsconfig.json").is_file() or (root / "node_modules" / ".bin" / "tsc").exists():
        types = "npx tsc --noEmit"

    has_tests = bool(test)
    return Toolchain(
        language="node",
        test=test,
        lint=lint,
        types=types,
        source_glob="*.ts" if types else "*.js",
        has_tests=has_tests,
    )


def _go_profile(root: Path) -> Toolchain:
    """Go project: go test / vet."""
    return Toolchain(
        language="go",
        test="go test ./...",
        lint="go vet ./...",
        types="go vet ./...",
        source_glob="*.go",
    )


def _python_profile(root: Path) -> Toolchain:
    """Python project: pytest / ruff / mypy (the original AAK stack)."""
    return Toolchain(
        language="python",
        test="python3 -m pytest tests/ -q --tb=no",
        lint="ruff check . --quiet",
        types="mypy . --quiet",
        source_glob="*.py",
    )


def _make_profile(root: Path) -> Toolchain:
    """Generic Makefile project: make test / make lint if targets exist."""
    makefile = root / "Makefile"
    test: str = ""
    lint: str = ""
    if makefile.is_file():
        try:
            text = makefile.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            text = ""
        if "\ntest:" in f"\n{text}" or text.startswith("test:"):
            test = "make test"
        if "\nlint:" in f"\n{text}" or text.startswith("lint:"):
            lint = "make lint"
    return Toolchain(
        language="generic",
        test=test,
        lint=lint,
        types="",
        source_glob="*",
        has_tests=bool(test),
    )


def detect(root: Path) -> Toolchain:
    """Detect the project's language and return its toolchain profile.

    Detection order: Cargo.toml (Rust) -> package.json (Node) -> go.mod (Go)
    -> pyproject.toml/pytest.ini/tests dir (Python) -> Makefile -> generic.
    """
    root = Path(root)
    if (root / "Cargo.toml").is_file():
        return _cargo_profile(root)
    if (root / "package.json").is_file():
        return _node_profile(root)
    if (root / "go.mod").is_file():
        return _go_profile(root)
    if (
        (root / "pyproject.toml").is_file()
        or (root / "pytest.ini").is_file()
        or (root / "tests").is_dir()
    ):
        return _python_profile(root)
    if (root / "Makefile").is_file():
        return _make_profile(root)
    return Toolchain(language="generic", source_glob="*", has_tests=False)


def run_profile(profile: Toolchain, root: Path) -> dict:
    """Run the toolchain's test/lint/type commands and return raw results.

    Returns {"test": (code, out), "lint": (code, out), "types": (code, out)}
    where a missing command yields (None, "") and a neutral score.

    Timeouts: test 300s, lint 60s, types 120s. Timeouts return code 124.
    """
    results: dict[str, tuple[int | None, str]] = {}
    timeouts = {"test": 120, "lint": 30, "types": 60}
    for dim, cmd in (("test", profile.test), ("lint", profile.lint), ("types", profile.types)):
        if not cmd:
            results[dim] = (None, "")
            continue
        code, out = sh(cmd, cwd=str(root), timeout=timeouts[dim])
        results[dim] = (code, out)
    return results
