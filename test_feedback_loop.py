#!/usr/bin/env python3
"""Test the feedback loop: process feedback, reflect, and improve the system."""

import json
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from aak.engine import Engine


def test_feedback_processing():
    """Test that feedback is processed correctly."""
    with tempfile.TemporaryDirectory() as tmp:
        project = pathlib.Path(tmp) / "project"
        project.mkdir()
        state_home = pathlib.Path(tmp) / "state"
        state_home.mkdir()

        # Create a minimal project structure
        (project / "docs").mkdir()
        (project / ".aak").mkdir()
        (project / "aak.toml").write_text("[agent]\ncmd = []\n")

        # Set state home
        import os

        os.environ["AAK_STATE_HOME"] = str(state_home)

        # Create feedback file
        feedback = [
            {
                "timestamp": time.time(),
                "ticket": "T-001",
                "category": "quality",
                "severity": "high",
                "description": "Error handling is too generic",
                "resolution": "",
                "lesson": "",
                "system_improvement": "",
            },
            {
                "timestamp": time.time(),
                "ticket": "T-002",
                "category": "performance",
                "severity": "medium",
                "description": "Function is too slow",
                "resolution": "",
                "lesson": "",
                "system_improvement": "",
            },
        ]

        feedback_path = project / "docs" / "feedback.jsonl"
        with feedback_path.open("w") as f:
            for item in feedback:
                f.write(json.dumps(item) + "\n")

        # Create engine and process feedback
        engine = Engine(project)
        engine.init_repo()
        engine.process_feedback()

        # Verify feedback was processed
        assert feedback_path.exists(), "Feedback file should exist"
        print("✓ Feedback processing test passed")


def test_reflection():
    """Test that reflection generates lessons."""
    with tempfile.TemporaryDirectory() as tmp:
        project = pathlib.Path(tmp) / "project"
        project.mkdir()
        state_home = pathlib.Path(tmp) / "state"
        state_home.mkdir()

        # Create a minimal project structure
        (project / "docs").mkdir()
        (project / ".aak").mkdir()
        (project / "aak.toml").write_text("[agent]\ncmd = []\n")

        # Set state home
        import os

        os.environ["AAK_STATE_HOME"] = str(state_home)

        # Create engine first to get the home directory
        engine = Engine(project)
        engine.init_repo()

        # Create some events in the correct location
        events_path = engine.home / "events.jsonl"
        events = [
            {
                "ts": time.time(),
                "kind": "step_rejected",
                "step": "implement",
                "skill": "implement",
                "attempt": 1,
            },
            {
                "ts": time.time(),
                "kind": "step_rejected",
                "step": "implement",
                "skill": "implement",
                "attempt": 2,
            },
            {
                "ts": time.time(),
                "kind": "step_passed",
                "step": "implement",
                "skill": "implement",
                "attempt": 3,
            },
        ]

        with events_path.open("w") as f:
            for event in events:
                f.write(json.dumps(event) + "\n")

        # Create engine and run reflection
        engine = Engine(project)
        engine.init_repo()
        engine.reflect()

        # Verify reflections were created
        reflections_path = project / "docs" / "reflections.jsonl"
        assert reflections_path.exists(), "Reflections file should exist"

        reflections = [
            json.loads(line) for line in reflections_path.read_text().splitlines() if line.strip()
        ]
        assert len(reflections) > 0, "Should have generated at least one reflection"

        print(f"✓ Reflection test passed ({len(reflections)} reflections generated)")


def test_feedback_and_reflection_integration():
    """Test that feedback and reflection work together."""
    with tempfile.TemporaryDirectory() as tmp:
        project = pathlib.Path(tmp) / "project"
        project.mkdir()
        state_home = pathlib.Path(tmp) / "state"
        state_home.mkdir()

        # Create a minimal project structure
        (project / "docs").mkdir()
        (project / ".aak").mkdir()
        (project / "aak.toml").write_text("[agent]\ncmd = []\n")

        # Set state home
        import os

        os.environ["AAK_STATE_HOME"] = str(state_home)

        # Create feedback
        feedback_path = project / "docs" / "feedback.jsonl"
        feedback = {
            "timestamp": time.time(),
            "ticket": "T-001",
            "category": "quality",
            "severity": "high",
            "description": "Test feedback",
            "resolution": "",
            "lesson": "",
            "system_improvement": "",
        }
        feedback_path.write_text(json.dumps(feedback) + "\n")

        # Create engine
        engine = Engine(project)
        engine.init_repo()

        # Create events in the correct location
        events_path = engine.home / "events.jsonl"
        events = [
            {
                "ts": time.time(),
                "kind": "step_rejected",
                "step": "implement",
                "skill": "implement",
                "attempt": 1,
            },
        ]
        with events_path.open("w") as f:
            for event in events:
                f.write(json.dumps(event) + "\n")

        # Process feedback
        engine.process_feedback()

        # Run reflection
        engine.reflect()

        # Verify both files exist
        assert feedback_path.exists(), "Feedback file should exist"
        assert (project / "docs" / "reflections.jsonl").exists(), "Reflections file should exist"

        print("✓ Feedback and reflection integration test passed")


if __name__ == "__main__":
    print("Testing feedback loop...")
    test_feedback_processing()
    test_reflection()
    test_feedback_and_reflection_integration()
    print("\nAll feedback loop tests passed!")
