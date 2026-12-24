"""Unit tests for sanitize_for_prompt."""
import pytest

from agent.prompts import sanitize_for_prompt


class TestSanitizeForPrompt:
    def test_empty_string_returns_empty(self):
        assert sanitize_for_prompt("") == ""

    def test_none_returns_empty(self):
        assert sanitize_for_prompt(None) == ""

    def test_strips_template_vars(self):
        result = sanitize_for_prompt("Hello {user_input} and {tool_name}")
        assert "{user_input}" not in result
        assert "{tool_name}" not in result

    def test_collapses_multiple_spaces(self):
        result = sanitize_for_prompt("hello   world")
        assert "  " not in result
        assert "hello world" in result

    def test_collapses_excess_newlines(self):
        result = sanitize_for_prompt("line1\n\n\n\n\nline2")
        assert result.count("\n") <= 2

    def test_truncates_at_max_chars(self):
        long_text = "word " * 200  # 1000 chars
        result = sanitize_for_prompt(long_text, max_chars=50)
        assert len(result) <= 54  # allow for " ..." suffix

    def test_truncation_ends_on_word_boundary(self):
        text = "the quick brown fox jumps over the lazy dog " * 20
        result = sanitize_for_prompt(text, max_chars=30)
        assert result.endswith("...")
        # Should not split mid-word
        body = result[:-4]
        assert not body.endswith(" ")  # rsplit strips trailing space

    def test_strips_leading_trailing_whitespace(self):
        result = sanitize_for_prompt("  hello world  ")
        assert result == "hello world"

    def test_short_text_unchanged(self):
        result = sanitize_for_prompt("top 5 products by revenue")
        assert result == "top 5 products by revenue"

    def test_custom_max_chars(self):
        result = sanitize_for_prompt("hello world foo bar", max_chars=10)
        assert len(result) <= 14  # "hello ..."

    def test_template_var_at_edges(self):
        result = sanitize_for_prompt("{available_tools} are ready and {parsed_context} is set")
        assert "{available_tools}" not in result
        assert "{parsed_context}" not in result
        assert "are ready and" in result

    def test_preserves_normal_braces_if_too_long(self):
        # Curly braces with content > 40 chars should NOT be stripped
        long_key = "{" + "a" * 50 + "}"
        result = sanitize_for_prompt(f"data {long_key} end")
        assert long_key in result
