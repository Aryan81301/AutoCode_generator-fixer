"""
tests/test_syntax_checker.py
─────────────────────────────────────────────────────────────────────────────
LW-005: Unit tests for the deterministic syntax checker node.

Verifies both the routing decisions and state mutations on valid/invalid code.
No mocking required — the syntax checker makes no external calls.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import pytest

from src.graph.nodes.syntax_checker import syntax_checker_node
from src.graph.state import initial_state


VALID_CODE_SAMPLES = [
    "def add(a, b):\n    return a + b\n",
    "x = [i**2 for i in range(10)]",
    "import os\n\npath = os.getcwd()\nprint(path)\n",
    "class Foo:\n    def __init__(self):\n        self.x = 42\n",
    "",   # Empty string is technically valid Python
]

INVALID_CODE_SAMPLES = [
    ("def foo(\n    return 1\n", "missing colon / malformed def"),
    ("x = [1, 2, 3\n", "unclosed bracket"),
    ("if True\n    print('yes')\n", "missing colon in if"),
    ("def bar():\n  print('hi')\n    return 1\n", "indentation error"),
    ("x = 1 +\n", "incomplete expression"),
]


class TestSyntaxCheckerValidCode:

    @pytest.mark.parametrize("code", VALID_CODE_SAMPLES)
    def test_valid_code_sets_syntax_valid_true(self, code):
        state = initial_state("test prompt")
        state["current_output"] = code
        result = syntax_checker_node(state)
        assert result["syntax_valid"] is True

    @pytest.mark.parametrize("code", VALID_CODE_SAMPLES)
    def test_valid_code_does_not_modify_feedback_history(self, code):
        """
        LW-005 AC: Given valid syntax, the node must NOT modify feedback_history.
        """
        state = initial_state("test prompt")
        state["current_output"] = code
        state["feedback_history"] = ["pre-existing feedback"]

        result = syntax_checker_node(state)

        # feedback_history should NOT appear in the returned partial state
        assert "feedback_history" not in result, (
            "Syntax checker must not return feedback_history on valid code"
        )

    @pytest.mark.parametrize("code", VALID_CODE_SAMPLES)
    def test_valid_code_does_not_increment_retry_count(self, code):
        """
        LW-005 AC: Given valid syntax, retry_count must NOT be incremented.
        """
        state = initial_state("test prompt")
        state["current_output"] = code
        state["retry_count"] = 1

        result = syntax_checker_node(state)

        assert "retry_count" not in result, (
            "Syntax checker must not return retry_count on valid code"
        )

    def test_valid_code_sets_syntax_error_to_none(self):
        state = initial_state("test prompt")
        state["current_output"] = "x = 1 + 1"
        result = syntax_checker_node(state)
        assert result.get("syntax_error") is None


class TestSyntaxCheckerInvalidCode:

    @pytest.mark.parametrize("code,description", INVALID_CODE_SAMPLES)
    def test_invalid_code_sets_syntax_valid_false(self, code, description):
        state = initial_state("test prompt")
        state["current_output"] = code
        result = syntax_checker_node(state)
        assert result["syntax_valid"] is False, (
            f"Expected INVALID result for: {description}"
        )

    @pytest.mark.parametrize("code,description", INVALID_CODE_SAMPLES)
    def test_invalid_code_appends_feedback(self, code, description):
        """
        LW-005 AC: Invalid syntax appends a specific, readable feedback string.
        The returned list is what the _append_feedback reducer will merge into state.
        """
        state = initial_state("test prompt")
        state["current_output"] = code
        result = syntax_checker_node(state)

        assert "feedback_history" in result, (
            f"Expected feedback_history in result for: {description}"
        )
        feedback_list = result["feedback_history"]
        assert len(feedback_list) == 1, "Checker should return exactly one feedback item"

        feedback_text = feedback_list[0]
        assert feedback_text.startswith("Syntax error:"), (
            f"Feedback should start with 'Syntax error:' — got: {feedback_text!r}"
        )
        # Must contain something specific from the SyntaxError
        assert len(feedback_text) > len("Syntax error: "), (
            "Feedback must include error details, not just the label"
        )

    @pytest.mark.parametrize("code,description", INVALID_CODE_SAMPLES)
    def test_invalid_code_increments_retry_count(self, code, description):
        """
        LW-005 AC: retry_count is incremented on invalid syntax.
        """
        state = initial_state("test prompt")
        state["current_output"] = code
        state["retry_count"] = 1

        result = syntax_checker_node(state)

        assert result["retry_count"] == 2, (
            f"retry_count should increment from 1 to 2 for: {description}"
        )

    def test_missing_colon_error_references_line_number(self):
        """
        LW-005 AC: The error message must reference the actual SyntaxError details.
        """
        code = "def foo()\n    return 1\n"  # Missing colon
        state = initial_state("test")
        state["current_output"] = code
        result = syntax_checker_node(state)

        feedback = result["feedback_history"][0]
        # Should mention the line (e.g. "at line 1")
        assert "line" in feedback.lower(), (
            f"Feedback should mention line number — got: {feedback!r}"
        )


class TestSyntaxCheckerNoLLMImport:
    """Verify that syntax_checker.py contains no LLM client imports."""

    def test_no_llm_client_import(self):
        import inspect
        import src.graph.nodes.syntax_checker as checker_module

        source = inspect.getsource(checker_module)

        forbidden = [
            "from src.llm",
            "import client",
            "import openai",
            "generate(",
        ]
        for pattern in forbidden:
            assert pattern not in source, (
                f"syntax_checker.py must not import the LLM client: found '{pattern}'"
            )
