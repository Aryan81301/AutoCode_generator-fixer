"""
tests/test_ui_and_multilang.py
─────────────────────────────────────────────────────────────────────────────
Phase 2 Unit Tests:
1. Verifies multi-language syntax checker dispatch (Python, JSON, JavaScript).
2. Verifies explain_run_with_llm database history retrieval.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

from unittest.mock import patch, MagicMock
import pytest

from src.graph.nodes.syntax_checker import syntax_checker_node
from src.graph.state import initial_state
from src.logging.run_logger import create_run, log_attempt, finalize_run, explain_run_with_llm


class TestMultiLanguageSyntaxChecker:

    def test_json_valid_syntax(self):
        state = initial_state('{"key": "value"}', target_language="json")
        state["current_output"] = '{"name": "Loopwright", "version": 1}'
        result = syntax_checker_node(state)
        assert result["syntax_valid"] is True

    def test_json_invalid_syntax(self):
        state = initial_state('{"key": "value"}', target_language="json")
        state["current_output"] = '{"name": "Loopwright", "version": unquoted}'
        result = syntax_checker_node(state)
        assert result["syntax_valid"] is False
        assert "Syntax error (json)" in result["feedback_history"][0]

    def test_js_valid_syntax(self):
        state = initial_state('function add(a, b)', target_language="javascript")
        state["current_output"] = "function add(a, b) {\n  return a + b;\n}"
        result = syntax_checker_node(state)
        assert result["syntax_valid"] is True

    def test_js_unmatched_bracket(self):
        state = initial_state('function add(a, b)', target_language="javascript")
        state["current_output"] = "function add(a, b) {\n  return a + b;\n"  # missing closing brace
        result = syntax_checker_node(state)
        assert result["syntax_valid"] is False
        assert "Unclosed bracket" in result["syntax_error"]


class TestPostRunExplanation:

    def test_explain_run_retrieves_stored_history(self):
        run_id = create_run("Test prompt")
        log_attempt(
            run_id=run_id,
            attempt_number=1,
            feedback_window_sent=[],
            generated_code="def foo():",
            syntax_valid=False,
            syntax_error="unexpected EOF while parsing",
            evaluator_ran=False,
            evaluator_status=None,
            evaluator_feedback=None,
            generator_tokens_sent=120,
        )
        finalize_run(run_id, "BEST_EFFORT", 1, "def foo():")

        mock_llm_response = MagicMock()
        mock_llm_response.content = "Attempt 1 failed due to a missing colon in def foo():"

        with patch("src.llm.client.generate", return_value=mock_llm_response):
            ans = explain_run_with_llm(run_id, "Why did attempt 1 fail?")
            assert "missing colon" in ans
