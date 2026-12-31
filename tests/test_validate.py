"""Unit tests for aak.validate: pre-build plan validation (pure functions)."""

from aak import validate


def _t(tid, phase=1, depends=None):
    return {"id": tid, "phase": phase, "depends": depends or []}


def test_ticket_map():
    tickets = [_t("a"), _t("b")]
    assert validate._ticket_map(tickets) == {"a": tickets[0], "b": tickets[1]}


def test_detect_cycles_acyclic():
    tickets = [_t("a"), _t("b", depends=["a"]), _t("c", depends=["a", "b"])]
    assert validate.detect_cycles(tickets) == []


def test_detect_cycles_self_dependency():
    tickets = [_t("a", depends=["a"])]
    problems = validate.detect_cycles(tickets)
    assert len(problems) == 1
    assert "dependency cycle" in problems[0]
    assert "a -> a" in problems[0]


def test_detect_cycles_two_node_cycle():
    tickets = [_t("a", depends=["b"]), _t("b", depends=["a"])]
    problems = validate.detect_cycles(tickets)
    assert len(problems) >= 1
    assert any("dependency cycle" in p for p in problems)


def test_detect_cycles_unknown_dependency():
    tickets = [_t("a", depends=["ghost"])]
    problems = validate.detect_cycles(tickets)
    assert any("unknown ticket ghost" in p for p in problems)


def test_detect_cycles_empty():
    assert validate.detect_cycles([]) == []


def test_cross_phase_same_phase_ok():
    tickets = [_t("a", phase=1), _t("b", phase=1, depends=["a"])]
    assert validate.cross_phase_dependencies(tickets) == []


def test_cross_phase_earlier_phase_ok():
    tickets = [_t("a", phase=1), _t("b", phase=2, depends=["a"])]
    assert validate.cross_phase_dependencies(tickets) == []


def test_cross_phase_later_phase_flagged():
    tickets = [_t("a", phase=2), _t("b", phase=1, depends=["a"])]
    problems = validate.cross_phase_dependencies(tickets)
    assert len(problems) == 1
    assert "can never be satisfied" in problems[0]


def test_cross_phase_unknown_dep_ignored():
    tickets = [_t("a", phase=1, depends=["ghost"])]
    assert validate.cross_phase_dependencies(tickets) == []


def test_validate_plan_sound():
    tickets = [_t("a"), _t("b", phase=2, depends=["a"])]
    assert validate.validate_plan(tickets) == []


def test_validate_plan_combines_both_checks():
    tickets = [
        _t("a", phase=2, depends=["b"]),
        _t("b", phase=1, depends=["a"]),
    ]
    problems = validate.validate_plan(tickets)
    assert len(problems) >= 2


def test_validate_plan_root_arg_unused():
    tickets = [_t("a")]
    assert validate.validate_plan(tickets, root="/nonexistent") == []
