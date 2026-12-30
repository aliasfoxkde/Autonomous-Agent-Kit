# Optional Tools

The driver runs `aak doctor` and tells the agent which tools exist on the machine (`docs/tools.md`). Install what your project needs; everything degrades gracefully when absent.

## Core

- **git** — version control; the build runs in a worktree
- **rg (ripgrep)** — fast code search
- **node / npx** — needed for REA, jscpd, sculta-3d

## Analysis and reverse engineering

- **REA** (Reverse Engineer Anything): https://github.com/morluto/rea. Run `npx rea-agents setup` from a trusted folder outside the project; it modifies your agent's configuration. Native analysis needs Ghidra, Hopper, IDA or Kuna.
- **Ghidra, IDA, Hopper** — set `GHIDRA_INSTALL_DIR` or `IDA_PATH` if not on `PATH`.
- **JADX** — Android/Java decompiler.
- **rizin, gdb** — binary analysis and debugging.

## Scanning

- **semgrep** — pattern lint
- **gitleaks** — secret scan
- **jscpd** — copy/paste detection

## Kit integrations

- **Aegis** — deterministic pattern scanner for secrets, dangerous calls, and anomalies. The harness shells out to `aegis scan` on changed files. Scan results are cached per file by content digest in `~/.aak/<project>/cache/`: unchanged files skip re-scanning. Install: `pip install aegis`.
- **OpenCodifier** — local decision runtime for stub detection and risk rating. The harness shells out to `opencodifier decide`. Decisions are cached per request digest in `~/.aak/<project>/cache/`: identical requests skip re-deciding. Install: `pip install opencodifier`.
- **Amortyx** — token optimization and request auditing. The harness shells out to `amortyx audit` to surface savings. Install: `pip install amortyx`.

## Extended tooling

- **bwrap (bubblewrap)** — unprivileged sandbox; used by the `sandbox` skill
- **lightpanda** — headless browser; used by the `browser` skill
- **tesseract** — OCR; used by the `vision` skill
- **sculta** — 3D B-rep engine; used by the `model3d` skill

Check availability with:

```bash
aak tools
```

## Permission

Only analyse software you own or have permission to analyse. See the [reverse-engineer skill](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/blob/main/skills/reverse-engineer/SKILL.md) for the contract.

## Related

- [Enforcement](Enforcement) — how the integrations are wired in
- [Configuration Reference](Configuration-Reference) — environment variables

---

[← Red Team Harness](Red-Team-Harness) · [Home](Home) · [API and MCP →](API-and-MCP)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
