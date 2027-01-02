"""Tests for the visual oracle: deterministic pixel checks against rules.

Every test generates real PNGs with Pillow and measures them; no mocks of the
measurement itself. The point of the oracle is that a gate can fail on pixels,
so the tests must prove it fails on bad pixels and passes on good ones.
"""

import json

import pytest
from PIL import Image

from aak import cli, gates, oracle
from aak.core import Reject


def make_image(path, size=(64, 64), fill=(0, 0, 0)):
    """Write a solid-color PNG."""
    Image.new("RGB", size, fill).save(path)
    return path


def make_dark_sky(path, size=(64, 64)):
    """Dark sky (top half) over a mid-gray ground (bottom half)."""
    img = Image.new("RGB", size, (128, 128, 128))
    img.paste((10, 10, 30), (0, 0, size[0], size[1] // 2))
    img.save(path)
    return path


def make_daylight_sky(path, size=(64, 64)):
    """Daylight-blue sky (top half) over a mid-gray ground (bottom half)."""
    img = Image.new("RGB", size, (128, 128, 128))
    img.paste((95, 180, 240), (0, 0, size[0], size[1] // 2))
    img.save(path)
    return path


def make_pink_scene(path, size=(64, 64)):
    """Mostly riot-pink pixels."""
    Image.new("RGB", size, (230, 30, 140)).save(path)
    return path


def make_checker(path, size=(64, 64)):
    """High edge density: a checkerboard."""
    img = Image.new("RGB", size, (0, 0, 0))
    for y in range(size[1]):
        for x in range(size[0]):
            if (x // 4 + y // 4) % 2 == 0:
                img.putpixel((x, y), (255, 255, 255))
    img.save(path)
    return path


def write_rules(root, checks, screenshots=None):
    rules = {"checks": checks}
    if screenshots is not None:
        rules["screenshots"] = screenshots
    (root / "docs" / "visual-rules.json").write_text(json.dumps(rules), encoding="utf-8")
    return rules


# ---------- rule validation ----------


def test_validate_rules_rejects_empty_checks(project):
    with pytest.raises(ValueError, match="non-empty"):
        oracle.validate_rules({"checks": []})


def test_validate_rules_rejects_unknown_type(project):
    with pytest.raises(ValueError, match="unknown type"):
        oracle.validate_rules({"checks": [{"type": "vibes"}]})


def test_validate_rules_rejects_bad_region(project):
    with pytest.raises(ValueError, match="region"):
        oracle.validate_rules(
            {"checks": [{"type": "region_brightness", "region": [0, 0, 2], "max_luma": 0.5}]}
        )


def test_validate_rules_rejects_out_of_range_region(project):
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        oracle.validate_rules(
            {"checks": [{"type": "region_brightness", "region": [0, 0, 0.5, 1.5], "max_luma": 0.5}]}
        )


def test_validate_rules_accepts_full_set(project):
    checks = [
        {"type": "region_brightness", "region": [0, 0, 1, 0.5], "max_luma": 0.3},
        {"type": "hue_presence", "hue_range": [300, 340], "min_fraction": 0.1},
        {"type": "edge_density", "region": [0, 0, 1, 1], "min_density": 0.05},
        {
            "type": "histogram_distance",
            "reference": "docs/ref.png",
            "max_distance": 0.5,
        },
    ]
    assert oracle.validate_rules({"checks": checks}) == checks


# ---------- loading ----------


def test_load_rules_missing_file_returns_none(project):
    assert oracle.load_rules(project) is None


def test_load_rules_invalid_json(project):
    (project / "docs" / "visual-rules.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid JSON"):
        oracle.load_rules(project)


def test_load_rules_custom_path(project):
    (project / "custom-rules.json").write_text(
        json.dumps(
            {"checks": [{"type": "edge_density", "region": [0, 0, 1, 1], "min_density": 0.0}]}
        ),
        encoding="utf-8",
    )
    rules = oracle.load_rules(project, "custom-rules.json")
    assert rules is not None and len(rules["checks"]) == 1


# ---------- measurement ----------


def test_region_brightness_dark_sky_passes(tmp_path):
    img = make_dark_sky(tmp_path / "shot.png")
    result = oracle.run_oracle(
        tmp_path,
        rules={
            "checks": [
                {
                    "type": "region_brightness",
                    "region": [0, 0, 1, 0.5],
                    "max_luma": 0.3,
                }
            ]
        },
        screenshots=[img],
    )
    assert result["pass"]
    assert result["checks"][0]["measured"] < 0.3


def test_region_brightness_daylight_sky_fails(tmp_path):
    img = make_daylight_sky(tmp_path / "shot.png")
    result = oracle.run_oracle(
        tmp_path,
        rules={
            "checks": [
                {
                    "type": "region_brightness",
                    "region": [0, 0, 1, 0.5],
                    "max_luma": 0.3,
                }
            ]
        },
        screenshots=[img],
    )
    assert not result["pass"]
    assert result["checks"][0]["measured"] > 0.3


def test_hue_presence_pink_passes(tmp_path):
    img = make_pink_scene(tmp_path / "shot.png")
    result = oracle.run_oracle(
        tmp_path,
        rules={"checks": [{"type": "hue_presence", "hue_range": [300, 340], "min_fraction": 0.5}]},
        screenshots=[img],
    )
    assert result["pass"]
    assert result["checks"][0]["measured"] > 0.5


def test_hue_presence_wrong_hue_fails(tmp_path):
    img = make_pink_scene(tmp_path / "shot.png")
    result = oracle.run_oracle(
        tmp_path,
        rules={"checks": [{"type": "hue_presence", "hue_range": [100, 140], "min_fraction": 0.5}]},
        screenshots=[img],
    )
    assert not result["pass"]


def test_edge_density_checker_passes_flat_fails(tmp_path):
    checker = make_checker(tmp_path / "checker.png")
    flat = make_image(tmp_path / "flat.png", fill=(100, 100, 100))
    rules = {"checks": [{"type": "edge_density", "region": [0, 0, 1, 1], "min_density": 0.1}]}
    assert oracle.run_oracle(tmp_path, rules=rules, screenshots=[checker])["pass"]
    assert not oracle.run_oracle(tmp_path, rules=rules, screenshots=[flat])["pass"]


def test_histogram_distance_identical_passes_opposite_fails(tmp_path):
    ref = make_image(tmp_path / "ref.png", fill=(20, 40, 60))
    same = make_image(tmp_path / "same.png", fill=(20, 40, 60))
    opposite = make_image(tmp_path / "opposite.png", fill=(235, 215, 195))
    rules = {
        "checks": [
            {
                "type": "histogram_distance",
                "reference": str(ref),
                "max_distance": 0.2,
            }
        ]
    }
    assert oracle.run_oracle(tmp_path, rules=rules, screenshots=[same])["pass"]
    assert not oracle.run_oracle(tmp_path, rules=rules, screenshots=[opposite])["pass"]


def test_histogram_distance_missing_reference_errors(tmp_path):
    img = make_image(tmp_path / "shot.png")
    rules = {
        "checks": [
            {
                "type": "histogram_distance",
                "reference": "docs/nope.png",
                "max_distance": 0.2,
            }
        ]
    }
    result = oracle.run_oracle(tmp_path, rules=rules, screenshots=[img])
    assert not result["pass"]
    assert any("not found" in e for e in result["errors"])


def test_unreadable_image_errors(tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not an image")
    rules = {"checks": [{"type": "edge_density", "region": [0, 0, 1, 1], "min_density": 0.0}]}
    result = oracle.run_oracle(tmp_path, rules=rules, screenshots=[bad])
    assert not result["pass"]
    assert result["errors"]


def test_missing_screenshot_errors(tmp_path):
    rules = {"checks": [{"type": "edge_density", "region": [0, 0, 1, 1], "min_density": 0.0}]}
    result = oracle.run_oracle(tmp_path, rules=rules, screenshots=["docs/evidence/gone.png"])
    assert not result["pass"]
    assert any("not found" in e for e in result["errors"])


# ---------- skip and auto-collection ----------


def test_no_rules_skips(tmp_path):
    result = oracle.run_oracle(tmp_path)
    assert result["pass"] and result["skipped"]


def test_rules_without_screenshots_fails(tmp_path):
    """Measure first, claim second: rules but no screenshots is a failure."""
    (tmp_path / "docs").mkdir()
    write_rules(tmp_path, [{"type": "edge_density", "region": [0, 0, 1, 1], "min_density": 0.0}])
    result = oracle.run_oracle(tmp_path)
    assert not result["pass"]
    assert result["screenshots"] == []


def test_collect_screenshots_finds_evidence(tmp_path):
    (tmp_path / "docs" / "evidence").mkdir(parents=True)
    (tmp_path / "shots").mkdir()
    make_image(tmp_path / "docs" / "evidence" / "a.png")
    make_image(tmp_path / "shots" / "b.jpg")
    (tmp_path / "docs" / "notes.txt").write_text("x", encoding="utf-8")
    found = oracle.collect_screenshots(tmp_path)
    assert [p.name for p in found] == ["a.png", "b.jpg"]


def test_run_oracle_auto_collects(tmp_path):
    (tmp_path / "docs" / "evidence").mkdir(parents=True)
    make_dark_sky(tmp_path / "docs" / "evidence" / "arena.png")
    write_rules(
        tmp_path,
        [{"type": "region_brightness", "region": [0, 0, 1, 0.5], "max_luma": 0.3}],
    )
    result = oracle.run_oracle(tmp_path)
    assert result["pass"]
    assert result["screenshots"] == ["docs/evidence/arena.png"]


# ---------- gates integration ----------


def test_gate_skips_without_rules(git_project):
    gates.visual_oracle(git_project)  # must not raise


def test_gate_rejects_daylight_sky(git_project):
    (git_project / "docs" / "evidence").mkdir(parents=True)
    make_daylight_sky(git_project / "docs" / "evidence" / "arena.png")
    write_rules(
        git_project,
        [{"type": "region_brightness", "region": [0, 0, 1, 0.5], "max_luma": 0.3}],
    )
    with pytest.raises(Reject, match="Visual oracle failed"):
        gates.visual_oracle(git_project)


def test_gate_passes_dark_sky(git_project):
    (git_project / "docs" / "evidence").mkdir(parents=True)
    make_dark_sky(git_project / "docs" / "evidence" / "arena.png")
    write_rules(
        git_project,
        [{"type": "region_brightness", "region": [0, 0, 1, 0.5], "max_luma": 0.3}],
    )
    gates.visual_oracle(git_project)  # must not raise


def test_gate_rejects_invalid_rules(git_project):
    (git_project / "docs" / "visual-rules.json").write_text(
        json.dumps({"checks": [{"type": "vibes"}]}), encoding="utf-8"
    )
    with pytest.raises(Reject, match="visual rules invalid"):
        gates.visual_oracle(git_project)


def test_gate_fails_loudly_without_pillow(git_project, monkeypatch):
    """A gate that cannot measure must not pass silently."""
    (git_project / "docs" / "evidence").mkdir(parents=True)
    make_image(git_project / "docs" / "evidence" / "arena.png")
    write_rules(
        git_project,
        [{"type": "edge_density", "region": [0, 0, 1, 1], "min_density": 0.0}],
    )

    import sys

    monkeypatch.setitem(sys.modules, "PIL", None)
    with pytest.raises(Reject, match="Pillow"):
        gates.visual_oracle(git_project)


# ---------- CLI ----------


def test_cli_visual_oracle_skipped(git_project, capsys):
    assert cli.main(["visual-oracle", "--path", str(git_project)]) == 0
    assert "nothing to measure" in capsys.readouterr().out


def test_cli_visual_oracle_pass(git_project, capsys):
    (git_project / "docs" / "evidence").mkdir(parents=True)
    make_dark_sky(git_project / "docs" / "evidence" / "arena.png")
    write_rules(
        git_project,
        [{"type": "region_brightness", "region": [0, 0, 1, 0.5], "max_luma": 0.3}],
    )
    assert cli.main(["visual-oracle", "--path", str(git_project)]) == 0
    out = capsys.readouterr().out
    assert "PASSED" in out and "measured" in out


def test_cli_visual_oracle_fail(git_project, capsys):
    (git_project / "docs" / "evidence").mkdir(parents=True)
    make_daylight_sky(git_project / "docs" / "evidence" / "arena.png")
    write_rules(
        git_project,
        [{"type": "region_brightness", "region": [0, 0, 1, 0.5], "max_luma": 0.3}],
    )
    assert cli.main(["visual-oracle", "--path", str(git_project)]) == 1
    assert "FAILED" in capsys.readouterr().out


def test_cli_visual_oracle_explicit_screenshot(git_project, capsys):
    shot = make_dark_sky(git_project / "arena.png")
    write_rules(
        git_project,
        [{"type": "region_brightness", "region": [0, 0, 1, 0.5], "max_luma": 0.3}],
    )
    assert cli.main(["visual-oracle", "--path", str(git_project), "--screenshot", str(shot)]) == 0
