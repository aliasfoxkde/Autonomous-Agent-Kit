# Installation

## Requirements

- Python 3.11 or newer
- git
- A local coding agent (Qwen Code, OpenCode, Agent Zero Lite, or similar)

## Install as a tool

```bash
git clone https://github.com/aliasfoxkde/Autonomous-Agent-Kit.git
cd Autonomous-Agent-Kit
pip install -e .
```

This gives you the `aak` command.

## Run in place

```bash
python aak.py --help
```

## Docker

```bash
docker build -t aak .
docker run -v $(pwd)/projects:/app/projects aak python aak.py --help
```

## Verify installation

```bash
python selftest.py
```

This runs 19 checks with a fake agent, no model needed. All should pass.

---

[Home](Home) · [First Project →](First-Project)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
