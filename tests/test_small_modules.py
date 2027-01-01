"""Unit tests for the small adapter modules: api, browser, mcp, model3d,
sandbox, vision, accelerator.

These modules wrap external tools (lightpanda, tesseract, npx/sculta, bwrap,
the Rust accelerator) and degrade gracefully when the tool is absent. Tests
verify both paths: unavailable (returns None / False) and available (mocked
subprocess or real deterministic input for vision).
"""

import json
import struct
import subprocess
import zlib

import pytest

from aak import accelerator, api, browser, mcp, model3d, sandbox, vision


# ---------- helpers ----------
def _png(width: int, height: int, color: tuple[int, int, int] = (255, 255, 255)) -> bytes:
    """Build a minimal valid 8-bit RGB PNG of the given size and solid color."""

    def chunk(ctype: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + ctype
            + data
            + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b""
    for _ in range(height):
        raw += b"\x00" + bytes(color) * width
    idat = zlib.compress(raw)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


# ---------- accelerator ----------
def test_accelerator_unavailable(monkeypatch):
    monkeypatch.setattr(accelerator, "_LIB", None)
    assert accelerator.detect_stubs_rust("x = 1") is None
    assert accelerator.detect_laziness_rust("x = 1") is None
    assert accelerator.detect_apology_rust("sorry") is None
    assert accelerator.detect_frustration_rust("ugh") is None
    assert accelerator.atomicity_score_rust(1, 1, 5, "S") is None


def test_accelerator_call_json_no_lib(monkeypatch):
    monkeypatch.setattr(accelerator, "_LIB", None)
    assert accelerator._call_json("aak_detect_stubs_json", b"x", 1) is None


def test_accelerator_call_bool_no_lib(monkeypatch):
    monkeypatch.setattr(accelerator, "_LIB", None)
    assert accelerator._call_bool("aak_detect_apology", "x") is None


def test_accelerator_with_mock_lib(monkeypatch):
    """Mock a loaded library: JSON and bool calls round-trip."""

    class FakeLib:
        def __init__(self):
            self.freed = []

        def aak_accelerator_free(self, raw):
            self.freed.append(raw)

    lib = FakeLib()

    def fake_detect_stubs(data, length):
        return b'[{"line": 1, "description": "stub"}]'

    lib.aak_detect_stubs_json = fake_detect_stubs
    monkeypatch.setattr(accelerator, "_LIB", lib)
    result = accelerator.detect_stubs_rust("pass  # TODO")
    assert result == [{"line": 1, "description": "stub"}]
    assert lib.freed  # the raw pointer was freed


def test_accelerator_bad_json(monkeypatch):
    import types

    lib = types.SimpleNamespace()
    lib.aak_accelerator_free = lambda raw: None
    lib.aak_detect_stubs_json = lambda data, length: b"not json"
    monkeypatch.setattr(accelerator, "_LIB", lib)
    assert accelerator.detect_stubs_rust("x") is None


def test_accelerator_atomicity_mock(monkeypatch):
    import types

    lib = types.SimpleNamespace()
    lib.aak_atomicity_score = lambda f, r, g, data, length: 1.5
    monkeypatch.setattr(accelerator, "_LIB", lib)
    assert accelerator.atomicity_score_rust(1, 1, 5, "S") == 1.5


# ---------- sandbox ----------
def test_sandbox_unavailable(monkeypatch):
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: None)
    assert sandbox.sandbox_available() is False
    assert sandbox.wrap_command(["echo"], sandbox.pathlib.Path(".")) is None


def test_sandbox_available_mock(monkeypatch):
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: "/usr/bin/bwrap")

    class R:
        returncode = 0

    monkeypatch.setattr(sandbox.subprocess, "run", lambda *a, **k: R())
    assert sandbox.sandbox_available() is True


def test_sandbox_wrap_command(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "sandbox_available", lambda: True)
    cmd = sandbox.wrap_command(["echo", "hi"], tmp_path / "proj")
    assert cmd is not None
    assert cmd[0] == "bwrap"
    assert "--unshare-net" in cmd
    assert "--" in cmd
    assert cmd[-2:] == ["echo", "hi"]


def test_sandbox_wrap_command_network(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "sandbox_available", lambda: True)
    cmd = sandbox.wrap_command(["echo"], tmp_path, network=True)
    assert "--unshare-net" not in cmd


def test_sandbox_run_sandboxed(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "sandbox_available", lambda: True)

    class R:
        returncode = 0
        stdout = "out"
        stderr = ""

    monkeypatch.setattr(sandbox.subprocess, "run", lambda *a, **k: R())
    code, out = sandbox.run_sandboxed(["echo"], tmp_path)
    assert code == 0
    assert out == "out"


# ---------- browser ----------
def test_browser_unavailable(monkeypatch):
    monkeypatch.setattr(browser.shutil, "which", lambda name: None)
    assert browser.browser_available() is False
    assert browser.fetch_markdown("http://x") is None
    assert browser.fetch_html("http://x") is None
    assert browser.fetch_json("http://x") is None


def test_browser_fetch_markdown(monkeypatch):
    monkeypatch.setattr(browser, "browser_available", lambda: True)

    class R:
        returncode = 0
        stdout = "# page"

    monkeypatch.setattr(browser.subprocess, "run", lambda *a, **k: R())
    assert browser.fetch_markdown("http://x") == "# page"


def test_browser_fetch_timeout(monkeypatch):
    monkeypatch.setattr(browser, "browser_available", lambda: True)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="lightpanda", timeout=1)

    monkeypatch.setattr(browser.subprocess, "run", boom)
    assert browser.fetch_markdown("http://x") is None


def test_browser_fetch_nonzero(monkeypatch):
    monkeypatch.setattr(browser, "browser_available", lambda: True)

    class R:
        returncode = 1
        stdout = ""

    monkeypatch.setattr(browser.subprocess, "run", lambda *a, **k: R())
    assert browser.fetch_html("http://x") is None


def test_browser_serve_cdp_unavailable(monkeypatch):
    monkeypatch.setattr(browser, "browser_available", lambda: False)
    assert browser.serve_cdp() is None


# ---------- model3d ----------
def test_model3d_unavailable(monkeypatch):
    monkeypatch.setattr(model3d.shutil, "which", lambda name: None)
    assert model3d.model3d_available() is False
    assert model3d._run_sculta(["eval"]) is None
    assert model3d.eval_script("x", model3d.pathlib.Path("/tmp/m.glb")) is None  # noqa: S108


def test_model3d_eval(monkeypatch, tmp_path):
    monkeypatch.setattr(model3d, "model3d_available", lambda: True)

    class R:
        returncode = 0
        stdout = "ok"
        stderr = ""

    monkeypatch.setattr(model3d.subprocess, "run", lambda *a, **k: R())
    out = tmp_path / "m.glb"
    result = model3d.eval_script("cube()", out)
    assert result is not None
    assert result["ok"] is True


def test_model3d_inspect_mock(monkeypatch, tmp_path):
    monkeypatch.setattr(model3d, "model3d_available", lambda: True)

    class R:
        returncode = 0
        stdout = "info"
        stderr = ""

    monkeypatch.setattr(model3d.subprocess, "run", lambda *a, **k: R())
    result = model3d.inspect_model(tmp_path / "m.glb")
    assert result is not None
    assert result["ok"] is True


def test_model3d_render_preview(monkeypatch, tmp_path):
    monkeypatch.setattr(model3d, "model3d_available", lambda: True)

    class R:
        returncode = 0
        stdout = "ok"
        stderr = ""

    monkeypatch.setattr(model3d.subprocess, "run", lambda *a, **k: R())
    png = tmp_path / "preview.png"
    # eval_script checks render_path.exists(); create it so the path is returned.
    png.write_bytes(b"\x89PNG")
    result = model3d.render_preview("cube()", png)
    assert result is not None


def test_model3d_inspect_unavailable(monkeypatch):
    monkeypatch.setattr(model3d, "model3d_available", lambda: False)
    assert model3d.inspect_model(model3d.pathlib.Path("m.glb")) is None


def test_model3d_lint(monkeypatch):
    monkeypatch.setattr(model3d, "model3d_available", lambda: True)

    class R:
        returncode = 0
        stdout = "clean"
        stderr = ""

    monkeypatch.setattr(model3d.subprocess, "run", lambda *a, **k: R())
    result = model3d.lint_script("cube()")
    assert result is not None
    assert result["ok"] is True


# ---------- vision ----------
def test_vision_ocr_unavailable(monkeypatch, tmp_path):
    monkeypatch.setattr(vision.shutil, "which", lambda name: None)
    assert vision.ocr_available() is False
    assert vision.ocr_text(tmp_path / "x.png") is None


def test_vision_image_size_png(tmp_path):
    p = tmp_path / "img.png"
    p.write_bytes(_png(10, 20))
    assert vision.image_size(p) == (10, 20)


def test_vision_image_size_missing(tmp_path):
    assert vision.image_size(tmp_path / "nope.png") is None


def test_vision_image_size_garbage(tmp_path):
    p = tmp_path / "bad.png"
    p.write_bytes(b"not an image")
    assert vision.image_size(p) is None


def test_vision_is_blank_png(tmp_path):
    p = tmp_path / "blank.png"
    p.write_bytes(_png(50, 50, (255, 255, 255)))
    assert vision.is_blank(p) is True


def test_vision_is_blank_non_png_small(tmp_path):
    p = tmp_path / "tiny.jpg"
    p.write_bytes(b"\xff\xd8" + b"\x00" * 100)
    assert vision.is_blank(p) is True


def test_vision_dominant_colors(tmp_path):
    p = tmp_path / "img.png"
    p.write_bytes(_png(10, 10, (255, 0, 0)))
    colors = vision.dominant_colors(p)
    assert colors == ["#ff0000"]


def test_vision_dominant_colors_non_png(tmp_path):
    p = tmp_path / "x.jpg"
    p.write_bytes(b"\xff\xd8" + b"\x00" * 100)
    assert vision.dominant_colors(p) == []


def test_vision_analyze_image(tmp_path):
    p = tmp_path / "img.png"
    p.write_bytes(_png(10, 10, (0, 255, 0)))
    result = vision.analyze_image(p)
    assert result["exists"] is True
    assert result["dimensions"] == [10, 10]
    # A solid-color image is (near-)uniform, so the blank heuristic says True.
    assert result["blank"] is True
    assert result["colors"] == ["#00ff00"]


def test_vision_analyze_missing(tmp_path):
    result = vision.analyze_image(tmp_path / "nope.png")
    assert result["exists"] is False


# ---------- mcp ----------
@pytest.fixture
def mcp_engine(git_project):
    from aak.engine import Engine

    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    return Engine(git_project)


def test_mcp_initialize(mcp_engine):
    resp = mcp.handle_request({"method": "initialize", "id": 1}, mcp_engine)
    assert resp["result"]["serverInfo"]["name"] == "aak"


def test_mcp_tools_list(mcp_engine):
    resp = mcp.handle_request({"method": "tools/list", "id": 2}, mcp_engine)
    names = [t["name"] for t in resp["result"]["tools"]]
    assert "status" in names
    assert "retry" in names


def test_mcp_tools_call_status(mcp_engine):
    resp = mcp.handle_request(
        {"method": "tools/call", "params": {"name": "status"}, "id": 3}, mcp_engine
    )
    text = resp["result"]["content"][0]["text"]
    assert "done" in text


def test_mcp_tools_call_retry(mcp_engine):
    mcp_engine.state["tickets"]["T-001"] = {"status": "blocked"}
    resp = mcp.handle_request(
        {
            "method": "tools/call",
            "params": {"name": "retry", "arguments": {"ticket_id": "T-001"}},
            "id": 4,
        },
        mcp_engine,
    )
    assert "Retried" in resp["result"]["content"][0]["text"]
    assert "T-001" not in mcp_engine.state["tickets"]


def test_mcp_tools_call_retry_missing_id(mcp_engine):
    resp = mcp.handle_request(
        {"method": "tools/call", "params": {"name": "retry", "arguments": {}}, "id": 5},
        mcp_engine,
    )
    assert resp["error"]["code"] == -32602


def test_mcp_tools_call_triage(mcp_engine):
    mcp_engine.queue_triage("T-001", "failed")
    resp = mcp.handle_request(
        {"method": "tools/call", "params": {"name": "triage"}, "id": 6}, mcp_engine
    )
    assert "T-001" in resp["result"]["content"][0]["text"]


def test_mcp_tools_call_events(mcp_engine):
    mcp_engine.event("test_event")
    resp = mcp.handle_request(
        {"method": "tools/call", "params": {"name": "events"}, "id": 7}, mcp_engine
    )
    assert "test_event" in resp["result"]["content"][0]["text"]


def test_mcp_unknown_tool(mcp_engine):
    resp = mcp.handle_request(
        {"method": "tools/call", "params": {"name": "bogus"}, "id": 8}, mcp_engine
    )
    assert resp["error"]["code"] == -32601


def test_mcp_unknown_method(mcp_engine):
    resp = mcp.handle_request({"method": "bogus", "id": 9}, mcp_engine)
    assert resp["error"]["code"] == -32601


def test_mcp_main_no_args(monkeypatch):
    monkeypatch.setattr("sys.argv", ["mcp"])
    with pytest.raises(SystemExit):
        mcp.main()


def test_mcp_main_processes_lines(monkeypatch, git_project):
    import io

    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["mcp", str(git_project)])
    # Each list element is one line read from stdin.
    monkeypatch.setattr("sys.stdin", [json.dumps({"method": "initialize", "id": 1}), "not json"])
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    mcp.main()
    lines = [json.loads(line) for line in out.getvalue().strip().splitlines()]
    assert lines[0]["result"]["serverInfo"]["name"] == "aak"
    assert lines[1]["error"]["code"] == -32700


# ---------- api ----------
@pytest.fixture
def api_engine(git_project):
    from aak.engine import Engine

    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    return Engine(git_project)


def _api_request(handler_cls, method, path, body=None):
    """Drive APIHandler without a real socket by calling its methods directly."""
    import io

    class FakeWfile(io.BytesIO):
        def __init__(self):
            super().__init__()
            self.headers = {}

    handler = handler_cls.__new__(handler_cls)
    handler.path = path
    handler.wfile = FakeWfile()
    handler.headers = {}
    handler.rfile = io.BytesIO(json.dumps(body).encode() if body else b"")
    if body:
        handler.headers["Content-Length"] = str(len(json.dumps(body)))
    responses = []
    handler.send_response = lambda code: responses.append(("status", code))
    handler.send_header = lambda *a: None
    handler.end_headers = lambda: None
    getattr(handler, method)()
    return responses, handler.wfile.getvalue()


def test_api_get_status(api_engine):
    api.APIHandler.engine = api_engine
    responses, body = _api_request(api.APIHandler, "do_GET", "/api/status")
    data = json.loads(body)
    assert "done" in data
    assert responses[0] == ("status", 200)


def test_api_get_tickets(api_engine):
    api.APIHandler.engine = api_engine
    api_engine.state["tickets"]["T-001"] = {"status": "done"}
    _, body = _api_request(api.APIHandler, "do_GET", "/api/tickets")
    assert "T-001" in json.loads(body)["tickets"]


def test_api_get_ticket_detail(api_engine):
    api.APIHandler.engine = api_engine
    api_engine.state["tickets"]["T-001"] = {"status": "done"}
    _, body = _api_request(api.APIHandler, "do_GET", "/api/tickets/T-001")
    assert json.loads(body)["ticket_id"] == "T-001"


def test_api_get_ticket_not_found(api_engine):
    api.APIHandler.engine = api_engine
    responses, _body = _api_request(api.APIHandler, "do_GET", "/api/tickets/T-999")
    assert responses[0] == ("status", 404)


def test_api_get_triage(api_engine):
    api.APIHandler.engine = api_engine
    api_engine.queue_triage("T-001", "failed")
    _, body = _api_request(api.APIHandler, "do_GET", "/api/triage")
    queue = json.loads(body)["queue"]
    assert queue[0]["ticket_id"] == "T-001"


def test_api_get_events(api_engine):
    api.APIHandler.engine = api_engine
    api_engine.event("test_event")
    _, body = _api_request(api.APIHandler, "do_GET", "/api/events?limit=5")
    assert len(json.loads(body)["events"]) == 1


def test_api_get_health(api_engine):
    api.APIHandler.engine = api_engine
    _, body = _api_request(api.APIHandler, "do_GET", "/api/health")
    assert json.loads(body)["status"] == "ok"


def test_api_get_not_found(api_engine):
    api.APIHandler.engine = api_engine
    responses, _body = _api_request(api.APIHandler, "do_GET", "/api/bogus")
    assert responses[0] == ("status", 404)


def test_api_post_retry(api_engine):
    api.APIHandler.engine = api_engine
    api_engine.state["tickets"]["T-001"] = {"status": "blocked"}
    _, body = _api_request(api.APIHandler, "do_POST", "/api/retry", {"ticket_id": "T-001"})
    assert json.loads(body)["retried"] == "T-001"


def test_api_post_retry_missing_id(api_engine):
    api.APIHandler.engine = api_engine
    responses, _ = _api_request(api.APIHandler, "do_POST", "/api/retry", {})
    assert responses[0] == ("status", 400)


def test_api_post_triage_resolve(api_engine):
    api.APIHandler.engine = api_engine
    api_engine.queue_triage("T-001", "failed")
    _, body = _api_request(
        api.APIHandler,
        "do_POST",
        "/api/triage/resolve",
        {"ticket_id": "T-001", "resolution": "fixed"},
    )
    assert json.loads(body)["resolved"] == "T-001"


def test_api_post_not_found(api_engine):
    api.APIHandler.engine = api_engine
    responses, _ = _api_request(api.APIHandler, "do_POST", "/api/bogus", {})
    assert responses[0] == ("status", 404)


def test_api_serve_background(git_project):
    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    server, thread = api.serve(git_project, host="127.0.0.1", port=0, background=True)
    try:
        assert thread.is_alive()
    finally:
        server.shutdown()
        thread.join(timeout=5)


# ---------- browser: fetch_json / serve_cdp / fetch_png ----------
def test_browser_fetch_json(monkeypatch):
    monkeypatch.setattr(browser, "browser_available", lambda: True)

    class R:
        returncode = 0
        stdout = '{"ok": true}'

    monkeypatch.setattr(browser.subprocess, "run", lambda *a, **k: R())
    assert browser.fetch_json("http://x") == '{"ok": true}'


def test_browser_fetch_json_timeout(monkeypatch):
    monkeypatch.setattr(browser, "browser_available", lambda: True)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="lightpanda", timeout=1)

    monkeypatch.setattr(browser.subprocess, "run", boom)
    assert browser.fetch_json("http://x") is None


def test_browser_fetch_html_oserror(monkeypatch):
    monkeypatch.setattr(browser, "browser_available", lambda: True)

    def boom(*a, **k):
        raise OSError("no exec")

    monkeypatch.setattr(browser.subprocess, "run", boom)
    assert browser.fetch_html("http://x") is None


def test_browser_serve_cdp(monkeypatch):
    monkeypatch.setattr(browser, "browser_available", lambda: True)

    class FakePopen:
        pass

    monkeypatch.setattr(browser.subprocess, "Popen", lambda *a, **k: FakePopen())
    assert isinstance(browser.serve_cdp(), FakePopen)


def test_browser_serve_cdp_oserror(monkeypatch):
    monkeypatch.setattr(browser, "browser_available", lambda: True)

    def boom(*a, **k):
        raise OSError("no exec")

    monkeypatch.setattr(browser.subprocess, "Popen", boom)
    assert browser.serve_cdp() is None


def test_browser_fetch_png(monkeypatch, tmp_path):
    monkeypatch.setattr(browser, "browser_available", lambda: True)

    class R:
        returncode = 0
        stdout = b"\x89PNGdata"

    monkeypatch.setattr(browser.subprocess, "run", lambda *a, **k: R())
    out = tmp_path / "shot.png"
    assert browser.fetch_png("http://x", out) is True
    assert out.exists()


def test_browser_fetch_png_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(browser, "browser_available", lambda: True)

    class R:
        returncode = 0
        stdout = b""

    monkeypatch.setattr(browser.subprocess, "run", lambda *a, **k: R())
    assert browser.fetch_png("http://x", tmp_path / "shot.png") is False


def test_browser_fetch_png_unavailable(monkeypatch, tmp_path):
    monkeypatch.setattr(browser, "browser_available", lambda: False)
    assert browser.fetch_png("http://x", tmp_path / "shot.png") is False


# ---------- vision: JPEG / ocr available / edge cases ----------
def _jpeg(width: int, height: int) -> bytes:
    """Build a minimal JPEG with a SOF0 marker carrying the dimensions."""
    sof = (
        b"\xff\xc0"
        + struct.pack(">H", 17)
        + b"\x08"
        + struct.pack(">HH", height, width)
        + b"\x03"
        + b"\x00" * 9
    )
    return b"\xff\xd8" + sof + b"\xff\xd9"


def test_vision_image_size_jpeg(tmp_path):
    p = tmp_path / "img.jpg"
    p.write_bytes(_jpeg(30, 40))
    assert vision.image_size(p) == (30, 40)


def test_vision_ocr_available_mock(monkeypatch):
    monkeypatch.setattr(vision.shutil, "which", lambda name: "/usr/bin/tesseract")
    assert vision.ocr_available() is True


def test_vision_ocr_text(monkeypatch, tmp_path):
    monkeypatch.setattr(vision, "ocr_available", lambda: True)

    class R:
        returncode = 0
        stdout = "hello"

    monkeypatch.setattr(vision.subprocess, "run", lambda *a, **k: R())
    assert vision.ocr_text(tmp_path / "x.png") == "hello"


def test_vision_ocr_text_timeout(monkeypatch, tmp_path):
    monkeypatch.setattr(vision, "ocr_available", lambda: True)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="tesseract", timeout=1)

    monkeypatch.setattr(vision.subprocess, "run", boom)
    assert vision.ocr_text(tmp_path / "x.png") is None


def test_vision_is_blank_missing(tmp_path):
    assert vision.is_blank(tmp_path / "nope.png") is False


def test_vision_is_blank_corrupt_png(tmp_path):
    # Valid PNG header but garbage IDAT: zlib fails, returns False.
    p = tmp_path / "bad.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
    assert vision.is_blank(p) is False


def test_vision_dominant_colors_missing(tmp_path):
    assert vision.dominant_colors(tmp_path / "nope.png") == []


# ---------- sandbox: run_sandboxed fallback / timeout / oserror ----------
def test_sandbox_run_unsandboxed(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "wrap_command", lambda *a, **k: None)

    class R:
        returncode = 0
        stdout = "out"
        stderr = "err"

    monkeypatch.setattr(sandbox.subprocess, "run", lambda *a, **k: R())
    code, out = sandbox.run_sandboxed(["echo"], tmp_path)
    assert code == 0
    assert out == "outerr"


def test_sandbox_run_timeout(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "wrap_command", lambda *a, **k: None)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="echo", timeout=1)

    monkeypatch.setattr(sandbox.subprocess, "run", boom)
    code, out = sandbox.run_sandboxed(["echo"], tmp_path, timeout=1)
    assert code == 124
    assert "TIMEOUT" in out


def test_sandbox_run_oserror(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "wrap_command", lambda *a, **k: None)

    def boom(*a, **k):
        raise OSError("no exec")

    monkeypatch.setattr(sandbox.subprocess, "run", boom)
    code, _out = sandbox.run_sandboxed(["echo"], tmp_path)
    assert code == 127


def test_sandbox_available_timeout(monkeypatch):
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: "/usr/bin/bwrap")

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="bwrap", timeout=1)

    monkeypatch.setattr(sandbox.subprocess, "run", boom)
    assert sandbox.sandbox_available() is False


# ---------- accelerator: laziness / fn-missing paths ----------
def test_accelerator_laziness(monkeypatch):
    import types

    lib = types.SimpleNamespace()
    lib.aak_accelerator_free = lambda raw: None
    lib.aak_detect_laziness_json = lambda data, length: b'[{"line": 2}]'
    monkeypatch.setattr(accelerator, "_LIB", lib)
    assert accelerator.detect_laziness_rust("x") == [{"line": 2}]


def test_accelerator_laziness_bad_json(monkeypatch):
    import types

    lib = types.SimpleNamespace()
    lib.aak_accelerator_free = lambda raw: None
    lib.aak_detect_laziness_json = lambda data, length: b"bad"
    monkeypatch.setattr(accelerator, "_LIB", lib)
    assert accelerator.detect_laziness_rust("x") is None


def test_accelerator_apology_mock(monkeypatch):
    import types

    lib = types.SimpleNamespace()
    lib.aak_detect_apology = lambda data, length: True
    monkeypatch.setattr(accelerator, "_LIB", lib)
    assert accelerator.detect_apology_rust("sorry") is True


def test_accelerator_frustration_mock(monkeypatch):
    import types

    lib = types.SimpleNamespace()
    lib.aak_detect_frustration = lambda data, length: False
    monkeypatch.setattr(accelerator, "_LIB", lib)
    assert accelerator.detect_frustration_rust("ugh") is False


def test_accelerator_call_json_fn_missing(monkeypatch):
    import types

    lib = types.SimpleNamespace()
    monkeypatch.setattr(accelerator, "_LIB", lib)
    assert accelerator._call_json("nonexistent_fn", b"x", 1) is None


def test_accelerator_atomicity_fn_missing(monkeypatch):
    import types

    lib = types.SimpleNamespace()
    monkeypatch.setattr(accelerator, "_LIB", lib)
    assert accelerator.atomicity_score_rust(1, 1, 5, "S") is None
