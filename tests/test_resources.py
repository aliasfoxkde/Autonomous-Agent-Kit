"""Unit tests for aak.resources: host probing, capacity, routing (pure)."""

from aak import resources


def _probe(**overrides):
    """Baseline probe data: idle 16-core host with plenty of memory."""
    base = {
        "cpu_count": 16,
        "load1": 2.0,
        "mem_available_mb": 16000,
        "io_pressure_avg10": 1.0,
        "disk_free_local_mb": 27000,
        "disk_free_bulk_mb": 3300000,
    }
    base.update(overrides)
    return base


# --- capacity ---


def test_capacity_full_when_idle():
    assert resources.capacity(_probe()) == 16


def test_capacity_scales_down_with_load():
    # load1=32 on 16 cores -> half capacity.
    assert resources.capacity(_probe(load1=32.0)) == 8


def test_capacity_no_reduction_below_core_count():
    # load1 <= cpu_count: no scaling.
    assert resources.capacity(_probe(load1=15.0)) == 16


def test_capacity_halved_when_memory_low():
    assert resources.capacity(_probe(mem_available_mb=512)) == 8


def test_capacity_halved_when_io_pressure_high():
    assert resources.capacity(_probe(io_pressure_avg10=25.0)) == 8


def test_capacity_stacked_penalties():
    # load 32/16 -> 8, memory low -> 4, io high -> 2.
    result = resources.capacity(_probe(load1=32.0, mem_available_mb=512, io_pressure_avg10=25.0))
    assert result == 2


def test_capacity_minimum_one():
    result = resources.capacity(_probe(load1=1000.0, mem_available_mb=1, io_pressure_avg10=99.0))
    assert result == 1


def test_capacity_none_values_treated_as_fine():
    # None means "unknown" -> no penalty.
    assert (
        resources.capacity(_probe(load1=None, mem_available_mb=None, io_pressure_avg10=None)) == 16
    )


# --- route ---


def test_route_light_always_runs():
    assert resources.route("light", _probe(load1=1000.0, mem_available_mb=1)) == "run"


def test_route_medium_runs_when_capacity_allows():
    assert resources.route("medium", _probe()) == "run"


def test_route_medium_defers_when_capacity_one():
    # load1=1000 on 16 cores -> capacity 1 -> medium deferred.
    assert resources.route("medium", _probe(load1=1000.0)) == "defer"


def test_route_heavy_runs_when_idle():
    assert resources.route("heavy", _probe()) == "run"


def test_route_heavy_defers_on_io_pressure():
    assert resources.route("heavy", _probe(io_pressure_avg10=25.0)) == "defer"


def test_route_heavy_defers_on_low_memory():
    assert resources.route("heavy", _probe(mem_available_mb=512)) == "defer"


def test_route_heavy_runs_with_moderate_load():
    # load1=20 on 16 cores -> capacity 12 (>=2), io/mem fine -> heavy runs.
    assert resources.route("heavy", _probe(load1=20.0)) == "run"


# --- storage_route ---


def test_storage_small_file_goes_local():
    assert resources.storage_route(10, _probe()) == "local"


def test_storage_small_file_goes_bulk_when_local_full():
    assert resources.storage_route(10, _probe(disk_free_local_mb=500)) == "bulk"


def test_storage_small_file_local_when_no_bulk():
    assert (
        resources.storage_route(10, _probe(disk_free_local_mb=500, disk_free_bulk_mb=None))
        == "local"
    )


def test_storage_large_file_goes_bulk():
    assert resources.storage_route(1000, _probe()) == "bulk"


def test_storage_large_file_local_when_no_bulk():
    assert resources.storage_route(1000, _probe(disk_free_bulk_mb=None)) == "local"


def test_storage_boundary_at_limit():
    # Exactly at the limit: still local.
    assert resources.storage_route(resources._LOCAL_SIZE_LIMIT_MB, _probe()) == "local"
    # One over: bulk.
    assert resources.storage_route(resources._LOCAL_SIZE_LIMIT_MB + 1, _probe()) == "bulk"


# --- probe (integration, reads real /proc) ---


def test_probe_returns_expected_keys():
    data = resources.probe()
    assert data["cpu_count"] >= 1
    assert data["load1"] is not None
    assert data["mem_available_mb"] is not None
    assert data["disk_free_local_mb"] is not None
    # io_pressure may be None on kernels without PSI; key must exist.
    assert "io_pressure_avg10" in data
    assert "disk_free_bulk_mb" in data


def test_probe_values_are_sane():
    data = resources.probe()
    assert data["load1"] >= 0
    assert data["mem_available_mb"] > 0
    assert data["disk_free_local_mb"] > 0
