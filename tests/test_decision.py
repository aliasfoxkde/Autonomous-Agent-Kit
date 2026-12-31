"""Unit tests for aak.decision: complexity, simplicity, stub/laziness detection."""

from aak import decision


def _ticket(**kw):
    base = {"id": "T-1", "goal": "do a thing", "files": [], "requirements": [], "depends": []}
    base.update(kw)
    return base


# ---------- Complexity assessment ----------
def test_assess_complexity_low_for_simple_ticket():
    result = decision.assess_complexity(_ticket())
    assert result["complexity"] == "low"
    assert result["decompose"] is False
    assert result["reasons"] == []


def test_assess_complexity_flags_many_files():
    result = decision.assess_complexity(_ticket(files=[f"f{i}.py" for i in range(5)]))
    assert result["decompose"] is True
    assert any("touches 5 files" in r for r in result["reasons"])


def test_assess_complexity_flags_many_requirements():
    result = decision.assess_complexity(_ticket(requirements=["r1", "r2", "r3"]))
    assert result["decompose"] is True
    assert any("implements 3 requirements" in r for r in result["reasons"])


def test_assess_complexity_flags_long_goal():
    result = decision.assess_complexity(_ticket(goal="x" * 250))
    assert result["decompose"] is True
    assert any("long goal" in r for r in result["reasons"])


def test_assess_complexity_flags_L_complexity():
    result = decision.assess_complexity(_ticket(complexity="L"))
    assert result["decompose"] is True
    assert any("marked as complex" in r for r in result["reasons"])


def test_assess_complexity_flags_many_deps():
    result = decision.assess_complexity(_ticket(depends=["a", "b", "c"]))
    assert result["decompose"] is True
    assert any("depends on 3" in r for r in result["reasons"])


def test_assess_complexity_high_with_three_reasons():
    ticket = _ticket(
        files=[f"f{i}.py" for i in range(5)],
        requirements=["r1", "r2", "r3"],
        complexity="L",
    )
    result = decision.assess_complexity(ticket)
    assert result["complexity"] == "high"


def test_assess_complexity_medium_with_one_reason():
    result = decision.assess_complexity(_ticket(complexity="L"))
    assert result["complexity"] == "medium"


def test_decomposition_guidance_none_when_not_complex():
    assert decision.decomposition_guidance({"decompose": False, "reasons": []}) is None


def test_decomposition_guidance_lists_reasons():
    result = {"decompose": True, "reasons": ["touches 5 files"]}
    text = decision.decomposition_guidance(result)
    assert "DECOMPOSITION GUIDANCE" in text
    assert "touches 5 files" in text


# ---------- Simplicity preference ----------
def test_prefer_simple_empty_returns_none():
    assert decision.prefer_simple([]) is None


def test_prefer_simple_prefers_fewer_files():
    options = [
        {"description": "big", "files": 5, "testable": False},
        {"description": "small", "files": 1, "testable": False},
    ]
    assert decision.prefer_simple(options) == 1


def test_prefer_simple_prefers_testable():
    options = [
        {"description": "untested", "files": 1, "testable": False},
        {"description": "tested", "files": 2, "testable": True},
    ]
    # tested: 2*2 - 3 = 1; untested: 1*2 = 2 -> tested wins.
    assert decision.prefer_simple(options) == 1


def test_prefer_simple_prefers_refinable():
    options = [
        {"description": "rigid", "files": 1, "testable": True, "refinable": False},
        {"description": "flexible", "files": 1, "testable": True, "refinable": True},
    ]
    assert decision.prefer_simple(options) == 1


def test_simplicity_guidance_mentions_preference():
    text = decision.simplicity_guidance()
    assert "SIMPLICITY PREFERENCE" in text
    assert "Do not over-engineer" in text


# ---------- Stub detection ----------
def test_detect_stubs_finds_pass():
    stubs = decision.detect_stubs("def f():\n    pass\n")
    assert any(desc == "pass statement" for _, desc in stubs)


def test_detect_stubs_finds_todo():
    stubs = decision.detect_stubs("# TODO: implement this\n")
    assert any(desc == "TODO comment" for _, desc in stubs)


def test_detect_stubs_finds_not_implemented():
    stubs = decision.detect_stubs("raise NotImplementedError\n")
    assert any(desc == "NotImplementedError" for _, desc in stubs)


def test_detect_stubs_clean_code():
    assert decision.detect_stubs("def f():\n    return 1 + 1\n") == []


def test_stub_guidance_none_when_clean():
    assert decision.stub_guidance([]) is None


def test_stub_guidance_lists_findings():
    text = decision.stub_guidance([(3, "pass statement")])
    assert "STUB DETECTION" in text
    assert "Line 3" in text


# ---------- Laziness detection ----------
def test_detect_laziness_finds_etc():
    laziness = decision.detect_laziness("# etc.\n")
    assert any("etc." in desc for _, desc in laziness)


def test_detect_laziness_finds_removed_for_brevity():
    laziness = decision.detect_laziness("# removed for brevity\n")
    assert any("brevity" in desc for _, desc in laziness)


def test_detect_laziness_clean_code():
    assert decision.detect_laziness("def f():\n    return compute()\n") == []


def test_laziness_guidance_none_when_clean():
    assert decision.laziness_guidance([]) is None


def test_laziness_guidance_lists_findings():
    text = decision.laziness_guidance([(1, "etc. comment")])
    assert "LAZINESS DETECTION" in text


# ---------- First-principles validation ----------
def test_first_principles_flags_no_tests():
    violations = decision.validate_first_principles(_ticket(tests=[]), "import os\n")
    assert "no tests specified" in violations


def test_first_principles_flags_no_assertions():
    violations = decision.validate_first_principles(
        _ticket(tests=["t"]), "import os\nx = 1\n"
    )
    assert any("no assertions" in v for v in violations)


def test_first_principles_flags_no_structure():
    violations = decision.validate_first_principles(
        _ticket(tests=["t"]), "print('assert here')\n"
    )
    assert any("does not start with structure" in v for v in violations)


def test_first_principles_clean():
    code = "import os\n\n\ndef f():\n    assert f() == 1\n"
    assert decision.validate_first_principles(_ticket(tests=["t"]), code) == []


def test_first_principles_guidance_none_when_clean():
    assert decision.first_principles_guidance([]) is None


def test_first_principles_guidance_lists_violations():
    text = decision.first_principles_guidance(["no tests specified"])
    assert "FIRST-PRINCIPLES" in text
    assert "no tests specified" in text


# ---------- Structure-first enforcement ----------
def test_structure_first_flags_impl_before_structure():
    violations = decision.validate_structure_first(_ticket(), "x = compute()\n\n\ndef f():\n    pass\n")
    assert any("implementation before structure" in v for v in violations)


def test_structure_first_allows_structure_first():
    code = "def f():\n    return 1\n\n\nx = f()\n"
    assert decision.validate_structure_first(_ticket(), code) == []


def test_structure_first_guidance_none_when_clean():
    assert decision.structure_first_guidance([]) is None


def test_structure_first_guidance_lists_violations():
    text = decision.structure_first_guidance(["implementation before structure"])
    assert "STRUCTURE-FIRST" in text


# ---------- Deterministic tool preference ----------
def test_detect_custom_reimplementations_finds_parse_json():
    reimps = decision.detect_custom_reimplementations("def parse_json(s):\n    return s\n")
    assert any("json" in desc for _, desc in reimps)


def test_detect_custom_reimplementations_clean():
    assert decision.detect_custom_reimplementations("import json\njson.loads('{}')\n") == []


def test_deterministic_tool_guidance_none_when_clean():
    assert decision.deterministic_tool_guidance([]) is None


def test_deterministic_tool_guidance_lists_findings():
    text = decision.deterministic_tool_guidance([(1, "custom JSON parser (use json module)")])
    assert "DETERMINISTIC TOOL PREFERENCE" in text


# ---------- Combined framework ----------
def test_apply_decision_framework_always_includes_simplicity():
    guidance = decision.apply_decision_framework(_ticket(), "import os\n")
    assert "simplicity" in guidance


def test_apply_decision_framework_flags_stubs():
    guidance = decision.apply_decision_framework(_ticket(tests=["t"]), "def f():\n    pass\n")
    assert "stubs" in guidance


def test_format_decision_guidance_none_when_empty():
    assert decision.format_decision_guidance({}) is None


def test_format_decision_guidance_joins_sections():
    text = decision.format_decision_guidance({"a": "section one", "b": "section two"})
    assert "section one" in text
    assert "section two" in text


def test_format_decision_guidance_none_when_all_empty():
    assert decision.format_decision_guidance({"a": None, "b": ""}) is None
