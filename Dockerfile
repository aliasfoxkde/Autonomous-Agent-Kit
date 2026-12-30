# Multi-stage Dockerfile for Autonomous Agent Kit
# Stage 1: Build Rust accelerator
FROM rust:1.85-slim AS rust-builder

WORKDIR /build
COPY rust-accelerator/ ./rust-accelerator/
RUN cd rust-accelerator && cargo build --release

# Stage 2: Python runtime
FROM python:3.11-slim

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    ripgrep \
    && rm -rf /var/lib/apt/lists/*

# Create app user
RUN useradd -m -u 1000 aak
WORKDIR /app

# Copy Python package
COPY aak/ ./aak/
COPY aak.py ./
COPY pyproject.toml ./
COPY aak.toml ./

# Copy Rust accelerator from builder
COPY --from=rust-builder /build/rust-accelerator/target/release/libaak_accelerator.so ./aak/

# Copy skills and personas
COPY skills/ ./skills/
COPY personas/ ./personas/

# Install Python package
RUN pip install --no-cache-dir -e .

# Switch to app user
USER aak

# Default command
CMD ["python", "aak.py", "--help"]
