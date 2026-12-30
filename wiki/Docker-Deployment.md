# Docker Deployment

## Building the image

```bash
docker build -t aak .
```

The image includes:
- Python 3.11
- git
- ripgrep
- Rust accelerator (compiled from source)
- All skills and personas

## Running

### Interactive

```bash
docker run -it aak python aak.py --help
```

### With a project

```bash
docker run -v $(pwd)/projects:/app/projects aak python aak.py run --path /app/projects/myapp
```

### With API server

```bash
docker run -d -p 8765:8765 aak python aak.py serve --host 0.0.0.0 --port 8765
```

## Docker Compose

```bash
docker compose up
```

The `docker-compose.yml` mounts:
- `./projects` → `/app/projects` (your projects)
- `~/.aak` → `/home/aak/.aak` (state directory)

## Publishing to GitHub Packages

```bash
# Tag the image
docker tag aak:latest ghcr.io/aliasfoxkde/aak:latest

# Login to GitHub Container Registry
echo $GITHUB_TOKEN | docker login ghcr.io -u aliasfoxkde --password-stdin

# Push
docker push ghcr.io/aliasfoxkde/aak:latest
```

## Multi-stage build

The Dockerfile uses a multi-stage build:
1. **Stage 1**: Build Rust accelerator with `rust:1.75-slim`
2. **Stage 2**: Python runtime with `python:3.11-slim`

This keeps the final image small (~200MB) while including the compiled Rust accelerator.

---

[← API and MCP](API-and-MCP) · [Home](Home) · [Troubleshooting →](Troubleshooting)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*
