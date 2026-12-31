"""Shared helpers: processes, git, globs, file hashing."""

import hashlib
import json
import os
import pathlib
import re
import subprocess

IDENTITY = {
    "GIT_AUTHOR_NAME": "aak",
    "GIT_AUTHOR_EMAIL": "aak@localhost",
    "GIT_COMMITTER_NAME": "aak",
    "GIT_COMMITTER_EMAIL": "aak@localhost",
}


class Reject(Exception):
    """An attempt that does not meet its gate. The message is fed to the next attempt."""


def sh(cmd, cwd, timeout=900):
    """Run a shell command and return (exit_code, combined_output)."""
    try:
        r = subprocess.run(
            cmd,
            cwd=cwd,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, f"TIMEOUT after {timeout}s: {cmd}"
    return r.returncode, r.stdout + r.stderr


def git(root, *args):
    r = subprocess.run(
        ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "core.quotepath=off", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**IDENTITY, **os.environ},
        check=False,
    )
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def glob_regex(pattern):
    """`**` crosses folders, `*` and `?` do not."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        else:
            c = pattern[i]
            out += "[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c)
            i += 1
    return re.compile(out + r"\Z")


def matches(path, patterns):
    return any(glob_regex(p).match(path) for p in patterns)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2), encoding="utf-8")
    tmp.replace(path)


def state_dir(root):
    """State lives outside the project so the agent does not edit it by accident."""
    base = pathlib.Path(os.environ.get("AAK_STATE_HOME", pathlib.Path.home() / ".aak"))
    return base / f"{root.name}-{hashlib.sha256(str(root).encode()).hexdigest()[:10]}"
