"""
tests/test_feedback_filtering.py
─────────────────────────────────────────────────────────────────────────────
LW-004: Unit tests for the Generator node's feedback filtering.

Verifies that:
1. The LLM client receives at most FEEDBACK_WINDOW feedback items,
   regardless of how large feedback_history grows.
2. The full feedback_history in state is NOT modified by the Generator node.
3. No LangGraph trimming utility is imported in generator.py.

All tests mock client.generate() so no real API calls are made.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import importlib
import ast as ast_module
from unittest.mock import MagicMock, patch

import pytest

from src.graph.state import initial_state


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _make_mock_llm_response(content: str = "def hello(): pass", tokens: int = 42):
    """Return a mock LLMResponse that generator_node accepts."""
    mock_resp = MagicMock()
    mock_resp.content = content
    mock_resp.prompt_tokens_actual = tokens
    mock_resp.token_estimate.estimated = tokens - 2
    return mock_resp


def _run_generator(state: dict, mock_response=None) -> dict:
    """Patch client.generate and run the Generator node, returning its output."""
    if mock_response is None:
        mock_response = _make_mock_llm_response()

    with patch("src.graph.nodes.generator.generate", return_value=mock_response) as mock_gen:
        from src.graph.nodes.generator import generator_node
        result = generator_node(state)
        return result, mock_gen


# ─── Core filtering tests ─────────────────────────────────────────────────────

class TestFeedbackFiltering:

    def test_only_last_feedback_window_items_sent_to_llm(self):
        """
        LW-004 acceptance criterion: seed 10 items, assert at most
        FEEDBACK_WINDOW (2 by default) items appear in the call args.

        Uses a unique suffix marker (e.g. '[fb_001]') so that substring
        checks don't produce false matches (e.g. 'item 1' inside 'item 10').
        """
        from src.config import settings

        # Build a state with 10 feedback items — unique enough not to collide
        state = initial_state("Write a sort function")
        state["feedback_history"] = [f"[fb_{i:03d}] feedback item {i}" for i in range(1, 11)]
        state["retry_count"] = 2

        mock_response = _make_mock_llm_response()

        with patch("src.graph.nodes.generator.generate", return_value=mock_response) as mock_gen:
            from src.graph.nodes.generator import generator_node
            generator_node(state)

        # Inspect what was passed to generate()
        call_args = mock_gen.call_args
        messages_sent = call_args.kwargs.get("messages") or call_args.args[0]

        # Reconstruct what feedback items were included in the user message
        user_message = next(m for m in messages_sent if m["role"] == "user")
        user_content = user_message["content"]

        # The last FEEDBACK_WINDOW items should be present
        window_size = settings.FEEDBACK_WINDOW
        all_items = state["feedback_history"]
        expected_window = all_items[-window_size:]
        excluded_items = all_items[:-window_size]

        # Verify included items ARE present
        for item in expected_window:
            assert item in user_content, (
                f"Expected feedback item '{item}' not found in generator payload"
            )

        # Verify excluded items are NOT present
        # Using the unique [fb_NNN] tag to avoid substring false-positives
        for item in excluded_items:
            # Extract the unique marker (e.g. '[fb_001]')
            unique_marker = item.split("]")[0] + "]"
            assert unique_marker not in user_content, (
                f"Excluded feedback item {unique_marker!r} was incorrectly "
                f"included in generator payload"
            )

    def test_full_feedback_history_unchanged_after_generator_runs(self):
        """
        The Generator node reads feedback_history but must not trim/mutate it.
        The state's history should have exactly the same items after the node runs.
        """
        state = initial_state("Write a sort function")
        original_history = [f"item_{i}" for i in range(10)]
        state["feedback_history"] = original_history.copy()

        mock_response = _make_mock_llm_response()

        with patch("src.graph.nodes.generator.generate", return_value=mock_response):
            from src.graph.nodes.generator import generator_node
            result = generator_node(state)

        # The state dict passed in should be unchanged
        assert state["feedback_history"] == original_history, (
            "Generator node must NOT mutate feedback_history in state"
        )
        # The returned partial state should not include feedback_history
        assert "feedback_history" not in result, (
            "Generator node must NOT return feedback_history in its output"
        )

    def test_empty_feedback_history_works(self):
        """First attempt (no prior feedback) should still produce output."""
        state = initial_state("Write hello world")
        state["feedback_history"] = []

        mock_response = _make_mock_llm_response(content="print('hello world')")

        with patch("src.graph.nodes.generator.generate", return_value=mock_response):
            from src.graph.nodes.generator import generator_node
            result = generator_node(state)

        assert result["current_output"] == "print('hello world')"

    def test_exactly_window_size_history_all_included(self):
        """With exactly FEEDBACK_WINDOW items, all should be included."""
        from src.config import settings
        state = initial_state("test")
        state["feedback_history"] = [f"item_{i}" for i in range(settings.FEEDBACK_WINDOW)]

        mock_response = _make_mock_llm_response()

        with patch("src.graph.nodes.generator.generate", return_value=mock_response) as mock_gen:
            from src.graph.nodes.generator import generator_node
            generator_node(state)

        call_args = mock_gen.call_args
        messages_sent = call_args.kwargs.get("messages") or call_args.args[0]
        user_content = next(m for m in messages_sent if m["role"] == "user")["content"]

        for item in state["feedback_history"]:
            assert item in user_content

    def test_token_count_is_returned(self):
        """Generator node must return generator_tokens_sent."""
        state = initial_state("test prompt")
        state["feedback_history"] = []
        mock_response = _make_mock_llm_response(tokens=123)

        with patch("src.graph.nodes.generator.generate", return_value=mock_response):
            from src.graph.nodes.generator import generator_node
            result = generator_node(state)

        assert "generator_tokens_sent" in result
        assert result["generator_tokens_sent"] == 123

    def test_feedback_window_sent_field_present(self):
        """Generator node must return _feedback_window_sent for DB logging."""
        state = initial_state("test")
        state["feedback_history"] = ["a", "b", "c"]

        mock_response = _make_mock_llm_response()

        with patch("src.graph.nodes.generator.generate", return_value=mock_response):
            from src.graph.nodes.generator import generator_node
            result = generator_node(state)

        assert "_feedback_window_sent" in result
        from src.config import settings
        assert len(result["_feedback_window_sent"]) <= settings.FEEDBACK_WINDOW


class TestNoLangGraphTrimImport:
    """Verify that generator.py doesn't import any LangGraph trimming utilities."""

    def test_no_trim_messages_import(self):
        """
        LW-004 spec: no import of LangGraph's trim_messages or any prebuilt
        history-trimming helper.
        """
        import src.graph.nodes.generator as gen_module
        import inspect

        source = inspect.getsource(gen_module)

        forbidden_patterns = [
            "trim_messages",
            "trimMessages",
            "summarize_messages",
            "from langgraph.prebuilt",
            "from langchain",
        ]

        for pattern in forbidden_patterns:
            assert pattern not in source, (
                f"generator.py imports a forbidden trimming utility: '{pattern}'"
            )
