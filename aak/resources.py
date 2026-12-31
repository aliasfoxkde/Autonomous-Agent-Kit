"""Resource-aware routing: probe host capacity, route work by class.

Deterministic: probe() reads /proc directly (no subprocess); capacity(),
route(), and storage_route() are pure functions over injected probe data,
so tests never depend on the live host.

Work classes (by resource intensity):
  light  - lint, docs, status checks: always run
  medium - tests, builds: run when capacity allows
  heavy  - cargo/rust builds, large compiles: defer under pressure

Storage tiers:
  local - NVMe/SSD: hot state, small files
  bulk  - NAS/JBOD: large artifacts, worktrees, datasets
"""

import contextlib
import os
import shutil

# PSI (Pressure Stall Information) threshold: above this avg10, defer heavy work.
_IO_PRESSURE_LIMIT = 20.0

# Memory floor in MB: below this, defer heavy work and halve capacity.
_MEM_FLOOR_MB = 1024

# Storage routing: files at or below this size go local when local has room.
_LOCAL_SIZE_LIMIT_MB = 256

# Storage routing: local free space must exceed this to accept local writes.
_LOCAL_FREE_FLOOR_MB = 2048

# Work classes in increasing resource intensity.
WORK_CLASSES = ("light", "medium", "heavy")


def _read(path):
    """Read a file's text content, returning None on any failure."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def probe():
    """Read current host capacity from /proc and df. Returns a dict.

    Keys: cpu_count, load1, mem_available_mb, io_pressure_avg10,
    disk_free_local_mb, disk_free_bulk_mb. Missing data yields None for
    the affected key (callers treat None as "unknown, assume fine").
    """
    result: dict = {}
    result["cpu_count"] = os.cpu_count() or 2

    # Load average (1-minute).
    result["load1"] = None
    loadavg = _read("/proc/loadavg")
    if loadavg:
        parts = loadavg.split()
        if parts:
            with contextlib.suppress(ValueError):
                result["load1"] = float(parts[0])

    # Available memory in MB.
    meminfo = _read("/proc/meminfo")
    result["mem_available_mb"] = None
    if meminfo:
        for line in meminfo.splitlines():
            if line.startswith("MemAvailable:"):
                with contextlib.suppress(ValueError):
                    result["mem_available_mb"] = int(line.split()[1]) // 1024
                break

    # I/O pressure (PSI avg10). None if the kernel lacks PSI.
    psi = _read("/proc/pressure/io")
    result["io_pressure_avg10"] = None
    if psi:
        for line in psi.splitlines():
            if line.startswith("some"):
                for token in line.split():
                    if token.startswith("avg10="):
                        with contextlib.suppress(ValueError):
                            result["io_pressure_avg10"] = float(token.split("=")[1])
                        break
                break

    # Disk free space for local (/) and bulk (/nas) mounts.
    result["disk_free_local_mb"] = shutil.disk_usage("/").free // (1024 * 1024)
    nas_free = None
    if os.path.isdir("/nas"):
        with contextlib.suppress(OSError):
            nas_free = shutil.disk_usage("/nas").free // (1024 * 1024)
    result["disk_free_bulk_mb"] = nas_free

    return result


def capacity(probe_data):
    """Compute how many parallel workers the host can absorb right now.

    Pure function over probe_data. Starts from cpu_count and scales down
    for load, memory pressure, and I/O pressure. Returns at least 1.
    """
    cpu_count = probe_data.get("cpu_count") or 2
    cap = float(cpu_count)

    # Load factor: if load1 exceeds cores, scale proportionally.
    load1 = probe_data.get("load1")
    if load1 is not None and load1 > cpu_count:
        cap *= cpu_count / load1

    # Memory factor: below floor, halve capacity.
    mem_mb = probe_data.get("mem_available_mb")
    if mem_mb is not None and mem_mb < _MEM_FLOOR_MB:
        cap *= 0.5

    # I/O pressure factor: above limit, halve capacity.
    io_p = probe_data.get("io_pressure_avg10")
    if io_p is not None and io_p > _IO_PRESSURE_LIMIT:
        cap *= 0.5

    return max(1, int(cap))


def route(work_class, probe_data):
    """Decide whether a work class should run now. Returns "run" or "defer".

    Pure function. Light work always runs. Medium work runs when capacity
    allows at least 2 workers. Heavy work additionally requires low I/O
    pressure and sufficient memory.
    """
    if work_class == "light":
        return "run"
    cap = capacity(probe_data)
    if cap < 2:
        return "defer"
    if work_class == "medium":
        return "run"
    # heavy
    io_p = probe_data.get("io_pressure_avg10")
    if io_p is not None and io_p > _IO_PRESSURE_LIMIT:
        return "defer"
    mem_mb = probe_data.get("mem_available_mb")
    if mem_mb is not None and mem_mb < _MEM_FLOOR_MB:
        return "defer"
    return "run"


def storage_route(size_mb, probe_data):
    """Decide where to place data. Returns "local" or "bulk".

    Pure function. Small files (<= _LOCAL_SIZE_LIMIT_MB) go local when
    local free space exceeds the floor. Larger files go bulk (NAS) when
    available, otherwise local.
    """
    local_free = probe_data.get("disk_free_local_mb")
    bulk_free = probe_data.get("disk_free_bulk_mb")
    if size_mb <= _LOCAL_SIZE_LIMIT_MB:
        if local_free is None or local_free > _LOCAL_FREE_FLOOR_MB:
            return "local"
        if bulk_free is not None:
            return "bulk"
        return "local"
    # Large file: prefer bulk when available.
    if bulk_free is not None:
        return "bulk"
    return "local"
