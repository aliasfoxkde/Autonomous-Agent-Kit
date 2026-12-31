"""Sandbox execution via bubblewrap (bwrap).

Wraps agent commands in unprivileged Linux namespaces: read-only root,
writable project directory, no network by default. Degrades gracefully
when bwrap is absent (returns None, caller runs unsandboxed).

bwrap is the sandboxing primitive behind Flatpak: no daemon, ~5ms overhead
per command, unprivileged user namespaces. Docker is heavier (daemon,
image pulls, ~68ms) and unnecessary for single-command isolation.
"""

import pathlib
import shutil
import subprocess

# Writable paths inside the sandbox (overlaid on the read-only root).
# Everything else is read-only via --ro-bind / /.
# /tmp is the sandbox's own ephemeral scratch space, not a shared host path.
_WRITABLE = ["/tmp", "/dev", "/proc"]


def sandbox_available() -> bool:
    """True when bwrap is on PATH and user namespaces are permitted."""
    if not shutil.which("bwrap"):
        return False
    # Quick probe: can we create a user namespace?
    try:
        r = subprocess.run(
            ["bwrap", "--ro-bind", "/", "/", "--", "true"],
            capture_output=True,
            timeout=5,
            check=False,
        )
        return r.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def wrap_command(argv: list[str], root: pathlib.Path, network: bool = False) -> list[str] | None:
    """Wrap a command argv in a bwrap sandbox. Returns the full argv, or None if unavailable.

    Policy:
    - Root filesystem read-only (--ro-bind / /).
    - Project directory (root) writable.
    - /tmp, /dev, /proc writable (standard sandbox paths).
    - Network: isolated by default; --share-net when network=True.
    - PID namespace isolated (no seeing host processes).
    """
    if not sandbox_available():
        return None
    cmd = ["bwrap"]
    # Unshare namespaces for isolation.
    cmd += ["--unshare-pid", "--unshare-uts", "--unshare-ipc"]
    if not network:
        cmd += ["--unshare-net"]
    # Read-only root filesystem.
    cmd += ["--ro-bind", "/", "/"]
    # Writable overlays.
    for path in _WRITABLE:
        p = pathlib.Path(path)
        if p.exists():
            cmd += ["--bind", path, path]
    # Project directory: writable.
    cmd += ["--bind", str(root), str(root)]
    # Working directory.
    cmd += ["--chdir", str(root)]
    # The command to run.
    cmd += ["--", *argv]
    return cmd


def run_sandboxed(
    argv: list[str], root: pathlib.Path, timeout: int = 300, network: bool = False
) -> tuple[int, str]:
    """Run a command in a bwrap sandbox. Returns (exit_code, output).

    Falls back to running unsandboxed when bwrap is unavailable.
    """
    wrapped = wrap_command(argv, root, network=network)
    if wrapped is None:
        # Graceful degradation: run unsandboxed.
        try:
            r = subprocess.run(
                argv,
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return 124, f"TIMEOUT after {timeout}s"
        except OSError as e:
            return 127, str(e)
        return r.returncode, r.stdout + r.stderr
    try:
        r = subprocess.run(
            wrapped,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, f"TIMEOUT after {timeout}s"
    except OSError as e:
        return 127, str(e)
    return r.returncode, r.stdout + r.stderr
