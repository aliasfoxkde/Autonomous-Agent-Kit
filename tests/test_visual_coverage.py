"""Coverage tests for aak/visual.py: target 99% coverage.

Covers the missing lines: parse_hex_color invalid, check_contrast_pair invalid,
check_design_tokens file not found, check_html_accessibility file not found and
heading hierarchy, visual_check full function.
"""

from aak import visual


class TestParseHexColorCoverage:
    def test_invalid_hex_length(self):
        assert visual.parse_hex_color("#12345") is None

    def test_invalid_hex_chars(self):
        assert visual.parse_hex_color("#gggggg") is None

    def test_empty_string(self):
        assert visual.parse_hex_color("") is None

    def test_whitespace_stripped(self):
        assert visual.parse_hex_color("  #ff0000  ") == (255, 0, 0)


class TestCheckContrastPairCoverage:
    def test_invalid_fg_color(self):
        result = visual.check_contrast_pair("notacolor", "#ffffff")
        assert result["ratio"] == 0.0
        assert result["passes_aa"] is False
        assert result["passes_aaa"] is False
        assert "error" in result

    def test_invalid_bg_color(self):
        result = visual.check_contrast_pair("#000000", "notacolor")
        assert result["ratio"] == 0.0
        assert result["passes_aa"] is False

    def test_both_invalid(self):
        result = visual.check_contrast_pair("bad", "worse")
        assert result["ratio"] == 0.0


class TestCheckDesignTokensCoverage:
    def test_file_not_found(self, tmp_path):
        issues = visual.check_design_tokens(tmp_path / "nonexistent.md")
        assert len(issues) == 1
        assert "file not found" in issues[0]

    def test_spacing_not_multiple_of_4(self, tmp_path):
        tokens = tmp_path / "DESIGN.md"
        tokens.write_text(
            "text: '#000000'\nbackground: '#ffffff'\nspacing: 13px\n",
            encoding="utf-8",
        )
        issues = visual.check_design_tokens(tokens)
        assert any("not a multiple of 4" in i for i in issues)

    def test_contrast_fails_aa(self, tmp_path):
        tokens = tmp_path / "DESIGN.md"
        tokens.write_text(
            "text: '#777777'\nbackground: '#888888'\n",
            encoding="utf-8",
        )
        issues = visual.check_design_tokens(tokens)
        assert any("fails WCAG AA" in i for i in issues)


class TestCheckHtmlAccessibilityCoverage:
    def test_file_not_found(self, tmp_path):
        issues = visual.check_html_accessibility(tmp_path / "nonexistent.html")
        assert len(issues) == 1
        assert "file not found" in issues[0]

    def test_heading_hierarchy_skip(self, tmp_path):
        html = tmp_path / "test.html"
        html.write_text(
            "<html><body><h1>Title</h1><h3>Skipped h2</h3></body></html>",
            encoding="utf-8",
        )
        issues = visual.check_html_accessibility(html)
        assert any("heading" in i.lower() or "hierarchy" in i.lower() for i in issues)

    def test_empty_link(self, tmp_path):
        html = tmp_path / "test.html"
        html.write_text(
            '<html><body><a href="#"></a></body></html>',
            encoding="utf-8",
        )
        issues = visual.check_html_accessibility(html)
        assert any("empty link" in i for i in issues)

    def test_image_missing_alt(self, tmp_path):
        html = tmp_path / "test.html"
        html.write_text(
            '<html><body><img src="test.png"></body></html>',
            encoding="utf-8",
        )
        issues = visual.check_html_accessibility(html)
        assert any("alt" in i.lower() for i in issues)

    def test_input_without_label(self, tmp_path):
        html = tmp_path / "test.html"
        html.write_text(
            '<html><body><input type="text"></body></html>',
            encoding="utf-8",
        )
        issues = visual.check_html_accessibility(html)
        assert any("label" in i.lower() for i in issues)


class TestVisualCheckCoverage:
    def test_empty_project(self, tmp_path):
        result = visual.visual_check(tmp_path)
        assert result["pass"] is True
        assert result["issues"] == []
        assert result["checked"] == []

    def test_with_design_tokens(self, tmp_path):
        tokens = tmp_path / "DESIGN.md"
        tokens.write_text(
            "text: '#000000'\nbackground: '#ffffff'\n",
            encoding="utf-8",
        )
        result = visual.visual_check(tmp_path)
        assert "tokens:DESIGN.md" in result["checked"]

    def test_with_html_file(self, tmp_path):
        html = tmp_path / "index.html"
        html.write_text(
            "<html><body><h1>Title</h1></body></html>",
            encoding="utf-8",
        )
        result = visual.visual_check(tmp_path)
        assert any("html:index.html" in c for c in result["checked"])

    def test_with_css_hardcoded_colors(self, tmp_path):
        css = tmp_path / "style.css"
        css.write_text("color: #ff0000;\n", encoding="utf-8")
        result = visual.visual_check(tmp_path)
        assert any("hardcoded" in i for i in result["issues"])
        assert any("css:style.css" in c for c in result["checked"])

    def test_with_src_html(self, tmp_path):
        src = tmp_path / "src"
        src.mkdir()
        html = src / "page.html"
        html.write_text("<html><body><h1>Title</h1></body></html>", encoding="utf-8")
        result = visual.visual_check(tmp_path)
        assert any("html:page.html" in c for c in result["checked"])

    def test_with_public_html(self, tmp_path):
        public = tmp_path / "public"
        public.mkdir()
        html = public / "index.html"
        html.write_text("<html><body><h1>Title</h1></body></html>", encoding="utf-8")
        result = visual.visual_check(tmp_path)
        assert any("html:index.html" in c for c in result["checked"])
