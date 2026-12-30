# Tooling Expansion Plan

## Research Summary

| Tool | What it does | Why chosen | Overhead | Fallback |
|------|-------------|-----------|----------|----------|
| **bubblewrap (bwrap)** | Unprivileged namespace sandbox | No daemon, ~5ms/cmd, Flatpak's primitive | ~5ms | Skip sandboxing |
| **Lightpanda** | Headless browser for AI agents | 16x lighter, 9x faster than Chromium; Zig; CDP+CLI+MCP | ~50ms startup | Skip browser ops |
| **tesseract** | OCR engine | Available locally, 95%+ accuracy on screenshots | ~100ms/image | Skip OCR |
| **Sculta** | 3D modeling engine for agents | 1.2MB pure Rust, no GPU, checked results, 95.5% pass rate | ~15ms eval | Skip 3D ops |

## Architecture

Each tooling module follows the same pattern:
1. **Availability check**: `shutil.which()` or equivalent
2. **Graceful degradation**: return None/empty when tool absent
3. **Deterministic interface**: no model opinions, pure functions
4. **Engine integration**: optional hooks that degrade silently

## Modules

### aak/sandbox.py
- `sandbox_available() -> bool`: check for bwrap
- `wrap_command(argv, root, network=False) -> list[str] | None`: wrap a command in bwrap
- `run_sandboxed(argv, root, timeout=300) -> tuple[int, str]`: run command in sandbox
- Policy: read-only root, writable project dir, no network by default

### aak/browser.py
- `browser_available() -> bool`: check for lightpanda
- `fetch_markdown(url) -> str | None`: one-off page extraction via CLI
- `fetch_html(url) -> str | None`: raw HTML extraction
- `serve(port=9222) -> subprocess.Popen | None`: start CDP server
- Uses `lightpanda fetch --dump markdown <url>` for extraction

### aak/vision.py
- `ocr_available() -> bool`: check for tesseract
- `analyze_image(path) -> dict`: deterministic checks (size, format, blank detection)
- `ocr_text(path) -> str | None`: extract text via tesseract
- `is_blank(path) -> bool`: detect blank/uniform images
- `dominant_colors(path) -> list[str]`: extract color palette

### aak/model3d.py
- `model3d_available() -> bool`: check for npx + sculta
- `eval_script(script, out_path, render_path=None) -> dict | None`: run sculta eval
- `render_preview(script, out_path) -> str | None`: render preview PNG
- `inspect_model(path) -> dict | None`: inspect existing model
- Uses `npx -y sculta-3d eval --json` for machine-readable output

## Integration Points

1. **doctor**: add bwrap, lightpanda, tesseract, sculta to TOOLS dict
2. **engine**: optional post-build hooks (none required; tools are opt-in)
3. **CLI**: `aak tools` subcommand to check availability
4. **skills**: new skills for browser extraction, 3D modeling, sandbox execution

## Implementation Order

1. sandbox.py (security foundation)
2. browser.py (web extraction)
3. vision.py (screenshot analysis)
4. model3d.py (3D modeling)
5. doctor + CLI integration
6. Skills for each tool