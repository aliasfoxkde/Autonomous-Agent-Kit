"""Tests for I/O thrashing detection and safeguards."""

from aak import gates, insight


class TestDetectIoThrash:
    """Test insight.detect_io_thrash for agent output scanning."""

    def test_no_thrash_clean_output(self):
        """Clean output with no repeated file access."""
        output = "I implemented the feature. The tests pass. All done."
        signals = insight.detect_io_thrash(output)
        assert signals == []

    def test_detects_repeated_file_read(self):
        """Detects when the same file is mentioned 3+ times with access verbs."""
        output = """
        I read the file src/main.py to understand the structure.
        Now I read src/main.py again to check the imports.
        Let me read src/main.py one more time to verify the changes.
        """
        signals = insight.detect_io_thrash(output)
        assert len(signals) >= 1
        assert any(s["kind"] == "io-thrash" for s in signals)
        assert any("src/main.py" in s["evidence"] for s in signals)

    def test_detects_repeated_file_write(self):
        """Detects when the same file is written multiple times."""
        output = """
        I write the config file config.yaml with the new settings.
        Now I write config.yaml again to add more options.
        Finally I write config.yaml one more time to fix a typo.
        """
        signals = insight.detect_io_thrash(output)
        assert len(signals) >= 1
        assert any(s["kind"] == "io-thrash" for s in signals)
        assert any("config.yaml" in s["evidence"] for s in signals)

    def test_detects_repetition_phrases(self):
        """Detects explicit repetition phrases."""
        output = """
        Let me try again. I'll read the file again.
        Still not working. Let me check again.
        One more time. I'll modify the file again.
        """
        signals = insight.detect_io_thrash(output)
        assert len(signals) >= 1
        assert any(s["kind"] == "io-thrash" for s in signals)
        assert any("repetition phrases" in s["evidence"] for s in signals)

    def test_no_thrash_different_files(self):
        """Different files mentioned multiple times should not trigger thrash."""
        output = """
        I read src/main.py to understand the structure.
        I read src/utils.py to check the helpers.
        I read src/config.py to see the settings.
        """
        signals = insight.detect_io_thrash(output)
        # Each file mentioned once, so no thrash
        assert signals == []

    def test_no_thrash_two_mentions(self):
        """File mentioned twice should not trigger thrash (threshold is 3)."""
        output = """
        I read src/main.py to understand the structure.
        I read src/main.py again to check the imports.
        """
        signals = insight.detect_io_thrash(output)
        assert signals == []

    def test_detects_mixed_patterns(self):
        """Detects both repeated file access and repetition phrases."""
        output = """
        I read src/main.py. Now I read src/main.py again.
        Let me read src/main.py one more time.
        Still not working. I'll try again.
        """
        signals = insight.detect_io_thrash(output)
        assert len(signals) >= 2  # Both file thrash and repetition phrases


class TestDetectIoThrashPattern:
    """Test insight.detect_io_thrash_pattern for event-based detection."""

    def test_no_thrash_no_events(self):
        """No events means no thrash."""
        events = []
        assert insight.detect_io_thrash_pattern(events) is False

    def test_no_thrash_single_signal(self):
        """Single io-thrash signal is not enough (threshold is 2)."""
        events = [
            {"kind": "signal", "signal": "io-thrash", "evidence": "file mentioned 3 times"},
        ]
        assert insight.detect_io_thrash_pattern(events) is False

    def test_detects_thrash_two_signals(self):
        """Two io-thrash signals trigger pattern detection."""
        events = [
            {"kind": "signal", "signal": "io-thrash", "evidence": "file mentioned 3 times"},
            {"kind": "signal", "signal": "io-thrash", "evidence": "repetition phrases"},
        ]
        assert insight.detect_io_thrash_pattern(events) is True

    def test_detects_thrash_multiple_signals(self):
        """Multiple io-thrash signals trigger pattern detection."""
        events = [
            {"kind": "signal", "signal": "io-thrash", "evidence": "file mentioned 3 times"},
            {"kind": "signal", "signal": "io-thrash", "evidence": "repetition phrases"},
            {"kind": "signal", "signal": "io-thrash", "evidence": "file mentioned 4 times"},
        ]
        assert insight.detect_io_thrash_pattern(events) is True

    def test_ignores_other_signals(self):
        """Other signal types should not count toward io-thrash pattern."""
        events = [
            {"kind": "signal", "signal": "apology", "evidence": "sorry"},
            {"kind": "signal", "signal": "frustration", "evidence": "this is wrong"},
        ]
        assert insight.detect_io_thrash_pattern(events) is False


class TestIoThrashRejectionCategory:
    """Test gates.categorize_rejection for io-thrash category."""

    def test_categorizes_io_thrash(self):
        """Rejection message with io-thrash keywords is categorized correctly."""
        reason = "I/O thrashing detected: files were written multiple times without progress"
        category = gates.categorize_rejection(reason)
        assert category == "io-thrash"

    def test_categorizes_re_reading(self):
        """Rejection message with 're-reading' is categorized as io-thrash."""
        reason = "The agent is re-reading the same file multiple times"
        category = gates.categorize_rejection(reason)
        assert category == "io-thrash"

    def test_categorizes_re_writing(self):
        """Rejection message with 're-writing' is categorized as io-thrash."""
        reason = "The agent is re-writing the same file without progress"
        category = gates.categorize_rejection(reason)
        assert category == "io-thrash"

    def test_categorizes_thrashing(self):
        """Rejection message with 'thrashing' is categorized as io-thrash."""
        reason = "I/O thrashing detected in the implementation"
        category = gates.categorize_rejection(reason)
        assert category == "io-thrash"

    def test_does_not_categorize_other_rejections(self):
        """Other rejection types should not be misclassified as io-thrash."""
        reason = "Tests failed: assertion error"
        category = gates.categorize_rejection(reason)
        assert category == "test-fail"


class TestIoThrashLessonInstruction:
    """Test that io-thrash lesson instruction exists and is correct."""

    def test_lesson_instruction_exists(self):
        """The io-thrash lesson instruction should exist in engine.LESSON_INSTRUCTIONS."""
        from aak.engine import LESSON_INSTRUCTIONS

        assert "io-thrash" in LESSON_INSTRUCTIONS
        instruction = LESSON_INSTRUCTIONS["io-thrash"]
        assert "re-reading" in instruction or "re-writing" in instruction
        assert "progress" in instruction


class TestIoThrashMeasures:
    """Test that io-thrash measures exist in insight.MEASURES."""

    def test_measures_exist(self):
        """The io-thrash measures should exist in insight.MEASURES."""
        assert "io-thrash" in insight.MEASURES
        measures = insight.MEASURES["io-thrash"]
        assert len(measures) == 3  # Level 1, 2, 3

    def test_measure_level_1(self):
        """Level 1 measure should be a basic warning."""
        measure = insight.get_measure("io-thrash", 1)
        assert measure is not None
        assert "re-reading" in measure or "re-writing" in measure
        assert "progress" in measure

    def test_measure_level_2(self):
        """Level 2 measure should be stronger."""
        measure = insight.get_measure("io-thrash", 2)
        assert measure is not None
        assert "thrashing" in measure.lower() or "progress" in measure.lower()

    def test_measure_level_3(self):
        """Level 3 measure should be critical."""
        measure = insight.get_measure("io-thrash", 3)
        assert measure is not None
        assert "CRITICAL" in measure or "critical" in measure.lower()


class TestIoThrashPromptGuidance:
    """Test that I/O efficiency guidance is injected into prompts."""

    def test_prompt_contains_io_efficiency_guidance(self):
        """The engine should have I/O efficiency guidance in the prompt method."""
        import inspect

        from aak.engine import Engine

        # Get the source code of the prompt method
        source = inspect.getsource(Engine.prompt)
        assert "# I/O EFFICIENCY" in source
        assert "Read each file once" in source
        assert "Write each file once" in source
