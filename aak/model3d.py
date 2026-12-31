"""3D modeling via Sculta (wrong-nebula/sculta).

Sculta is a 1.2MB pure-Rust B-rep modeling engine designed for agents:
every result is checked for gaps and broken edges, failed steps are undone
with an error, and models export to glTF/STEP. Runs via npx (WASM) or a
native binary. No GPU needed. Degrades gracefully when npx/sculta is absent.

Interface: `npx -y sculta-3d eval --out model.glb --render preview.png`
with the modeling script on stdin. Exit codes: 0=ok, 1=model error,
2=script error, 3=environment error.
"""

import pathlib
import shutil
import subprocess


def model3d_available() -> bool:
    """True when npx is on PATH (sculta runs via npx -y sculta-3d)."""
    return shutil.which("npx") is not None


def _run_sculta(
    args: list[str], stdin_text: str | None = None, timeout: int = 120
) -> tuple[int, str, str] | None:
    """Run sculta via npx. Returns (exit_code, stdout, stderr) or None if unavailable."""
    if not model3d_available():
        return None
    cmd = ["npx", "-y", "sculta-3d", *args]
    try:
        r = subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, "", "TIMEOUT"
    except OSError as e:
        return 127, "", str(e)
    return r.returncode, r.stdout, r.stderr


def eval_script(
    script: str,
    out_path: pathlib.Path,
    render_path: pathlib.Path | None = None,
    strict: bool = False,
    timeout: int = 120,
) -> dict | None:
    """Evaluate a sculta modeling script. Returns a result dict, or None if unavailable.

    Result dict keys: ok (bool), exit_code (int), stdout, stderr,
    model_path (str), render_path (str or None).
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    args = ["eval", "--out", str(out_path)]
    if render_path is not None:
        render_path.parent.mkdir(parents=True, exist_ok=True)
        args += ["--render", str(render_path)]
    if strict:
        args.append("--strict")
    result = _run_sculta(args, stdin_text=script, timeout=timeout)
    if result is None:
        return None
    code, out, err = result
    return {
        "ok": code == 0,
        "exit_code": code,
        "stdout": out,
        "stderr": err,
        "model_path": str(out_path) if code == 0 and out_path.exists() else None,
        "render_path": str(render_path) if render_path and render_path.exists() else None,
    }


def render_preview(script: str, out_path: pathlib.Path, timeout: int = 120) -> str | None:
    """Render a sculta script to a preview PNG. Returns the PNG path, or None."""
    result = eval_script(
        script, out_path.with_suffix(".glb"), render_path=out_path, timeout=timeout
    )
    if result is None or not result["ok"]:
        return None
    return result["render_path"]


def inspect_model(path: pathlib.Path, timeout: int = 60) -> dict | None:
    """Inspect an existing 3D model file. Returns info dict, or None if unavailable."""
    result = _run_sculta(["inspect", str(path)], timeout=timeout)
    if result is None:
        return None
    code, out, err = result
    return {"ok": code == 0, "exit_code": code, "stdout": out, "stderr": err}


def lint_script(script: str, timeout: int = 60) -> dict | None:
    """Lint a sculta script without executing. Returns result dict, or None."""
    result = _run_sculta(["lint"], stdin_text=script, timeout=timeout)
    if result is None:
        return None
    code, out, err = result
    return {"ok": code == 0, "exit_code": code, "stdout": out, "stderr": err}
