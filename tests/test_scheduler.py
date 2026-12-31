"""Unit tests for aak.scheduler: dependency-aware parallel scheduling (pure)."""

import json
import pathlib

from aak import scheduler


def _t(tid, phase=1, priority="P2", depends=None, files=None, complexity="S"):
    return {
        "id": tid,
        "phase": phase,
        "priority": priority,
        "depends": depends or [],
        "files": files or [],
        "complexity": complexity,
    }


def test_phase_groups_sorted_and_default_phase():
    # A ticket with no phase field defaults to phase 0 (sorted first).
    no_phase = {"id": "x", "depends": [], "files": [], "priority": "P2"}
    tickets = [_t("b", phase=2), no_phase, _t("c", phase=1)]
    groups = scheduler.phase_groups(tickets)
    assert [phase for phase, _ in groups] == [0, 1, 2]


def test_phase_groups_sorts_by_priority_then_id():
    tickets = [_t("z", priority="P3"), _t("a", priority="P1"), _t("m", priority="P2")]
    _, phase0 = scheduler.phase_groups(tickets)[0]
    assert [t["id"] for t in phase0] == ["a", "m", "z"]


def test_ready_tickets_respects_dependencies():
    tickets = [_t("a"), _t("b", depends=["a"]), _t("c", depends=["a", "b"])]
    ready = scheduler.ready_tickets(tickets, done=set())
    assert [t["id"] for t in ready] == ["a"]
    ready = scheduler.ready_tickets(tickets, done={"a"})
    assert [t["id"] for t in ready] == ["b"]
    ready = scheduler.ready_tickets(tickets, done={"a", "b"})
    assert [t["id"] for t in ready] == ["c"]


def test_ready_tickets_excludes_done_and_in_progress():
    tickets = [_t("a"), _t("b")]
    ready = scheduler.ready_tickets(tickets, done={"a"}, in_progress={"b"})
    assert ready == []


def test_conflict_free_groups_separates_shared_files():
    tickets = [
        _t("a", files=["src/x.py"]),
        _t("b", files=["src/y.py"]),
        _t("c", files=["src/x.py"]),
    ]
    groups = scheduler.conflict_free_groups(tickets)
    # a and b share no files -> one group; c conflicts with a -> new group.
    assert len(groups) == 2
    group_ids = {frozenset(t["id"] for t in g) for g in groups}
    assert frozenset({"a", "b"}) in group_ids
    assert frozenset({"c"}) in group_ids


def test_conflict_free_groups_empty_files_never_conflict():
    tickets = [_t("a", files=[]), _t("b", files=[])]
    groups = scheduler.conflict_free_groups(tickets)
    assert len(groups) == 1
    assert len(groups[0]) == 2


def test_dynamic_timeout_scales_with_complexity():
    # Complexity factors are exact in binary: S=1.0, M=1.5, L=2.0.
    assert scheduler.dynamic_timeout(_t("a", complexity="S"), 100) == 100
    assert scheduler.dynamic_timeout(_t("a", complexity="M"), 100) == 150
    assert scheduler.dynamic_timeout(_t("a", complexity="L"), 100) == 200


def test_dynamic_timeout_scales_with_file_count():
    # One file -> file_factor 1.0; each extra file adds 0.1.
    one = _t("a", complexity="S", files=["f1"])
    three = _t("a", complexity="S", files=["f1", "f2", "f3"])
    assert scheduler.dynamic_timeout(one, 100) == 100
    assert scheduler.dynamic_timeout(three, 100) == 120


def test_dynamic_timeout_caps_at_four_times():
    ticket = _t("a", complexity="L", files=[f"f{i}" for i in range(50)])
    assert scheduler.dynamic_timeout(ticket, 100) == 400


def test_dynamic_timeout_non_positive_base_unchanged():
    assert scheduler.dynamic_timeout(_t("a"), 0) == 0
    assert scheduler.dynamic_timeout(_t("a"), -5) == -5


def test_max_parallel_bounded_by_tickets():
    tickets = [_t("a"), _t("b")]
    cfg = {"enforcement": {"max_parallel_workers": 8}}
    assert scheduler.max_parallel(tickets, cfg) == 2


def test_max_parallel_default_when_unconfigured():
    assert scheduler.max_parallel([_t("a")], {}) == 1


def test_schedule_wave_sequential_when_disabled():
    tickets = [_t("a"), _t("b")]
    cfg = {"enforcement": {"parallel": False}}
    wave, groups = scheduler.schedule_wave(tickets, done=set(), cfg=cfg)
    assert len(wave) == 1
    assert len(groups) == 1


def test_schedule_wave_empty_when_nothing_ready():
    tickets = [_t("a", depends=["ghost"])]
    wave, groups = scheduler.schedule_wave(tickets, done=set(), cfg={})
    assert wave == []
    assert groups == []


def test_schedule_wave_parallel_partitions_conflicts():
    tickets = [
        _t("a", files=["x.py"]),
        _t("b", files=["y.py"]),
        _t("c", files=["x.py"]),
    ]
    cfg = {"enforcement": {"parallel": True, "max_parallel_workers": 4}}
    wave, groups = scheduler.schedule_wave(tickets, done=set(), cfg=cfg)
    assert len(wave) == 3
    # a and b in one group, c in another (shares x.py with a).
    assert len(groups) == 2


def test_phase_file_path():
    path = scheduler.phase_file_path(pathlib.Path("/root"), 3)
    assert path == pathlib.Path("/root/docs/tickets/phase-3.json")


def test_split_phase_files_writes_one_file_per_phase(tmp_path):
    tickets = [_t("a", phase=1), _t("b", phase=2), _t("c", phase=1)]
    results = scheduler.split_phase_files(tickets, tmp_path)
    assert [(phase, count) for phase, _, count in results] == [(1, 2), (2, 1)]
    for phase, path, _ in results:
        assert path.is_file()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert len(data) == (2 if phase == 1 else 1)
