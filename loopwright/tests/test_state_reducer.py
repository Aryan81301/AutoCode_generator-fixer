"""
tests/test_state_reducer.py
─────────────────────────────────────────────────────────────────────────────
LW-002: Unit tests for the custom feedback_history append-only reducer.

These tests verify the reducer function directly (not via a full graph run)
so the behavior is testable without any LLM calls or LangGraph compilation.
─────────────────────────────────────────────────────────────────────────────
"""

import pytest
from src.graph.state import _append_feedback, initial_state


class TestAppendFeedbackReducer:
    """Direct tests for the hand-written reducer function."""

    def test_appends_new_item_to_existing_list(self):
        """New feedback is added after existing items — not replacing them."""
        existing = ["item1", "item2", "item3"]
        new_items = ["item4"]
        result = _append_feedback(existing, new_items)
        assert result == ["item1", "item2", "item3", "item4"]

    def test_all_original_items_preserved_with_3_plus_starting_items(self):
        """
        LW-002 acceptance criterion: start with 3+ items, confirm all survive
        plus the new one. This is the spec's explicit test case.
        """
        existing = ["fb_1", "fb_2", "fb_3", "fb_4", "fb_5"]
        new_items = ["fb_6"]
        result = _append_feedback(existing, new_items)

        # All 5 originals still present
        for item in existing:
            assert item in result, f"Original item '{item}' was lost after append"

        # New item was added
        assert "fb_6" in result

        # Total length is correct
        assert len(result) == 6

    def test_multiple_new_items_appended_in_order(self):
        """Multiple items returned by a node are all appended in order."""
        existing = ["a", "b"]
        new_items = ["c", "d", "e"]
        result = _append_feedback(existing, new_items)
        assert result == ["a", "b", "c", "d", "e"]

    def test_appending_to_empty_list(self):
        """Starting from empty state (first feedback) works correctly."""
        result = _append_feedback([], ["first feedback"])
        assert result == ["first feedback"]

    def test_result_is_new_list_not_mutation(self):
        """Reducer returns a new list — original left list is not mutated."""
        existing = ["original"]
        original_ref = existing
        result = _append_feedback(existing, ["new"])
        # original list is unchanged
        assert original_ref == ["original"]
        # result is a new object
        assert result is not original_ref

    def test_none_left_handled_gracefully(self):
        """None as left (uninitialised state) doesn't crash."""
        result = _append_feedback(None, ["first"])
        assert result == ["first"]

    def test_none_right_handled_gracefully(self):
        """None as right (node returning nothing) doesn't crash."""
        result = _append_feedback(["existing"], None)
        assert result == ["existing"]

    def test_reducer_is_not_identity_replace(self):
        """
        Confirm this is truly append, not replace:
        if it were replace, the result would equal ['new'] only.
        """
        existing = ["old_1", "old_2", "old_3"]
        new_items = ["new_only"]
        result = _append_feedback(existing, new_items)
        # Must NOT be just ['new_only']
        assert result != ["new_only"]
        # Must contain all old items
        assert "old_1" in result
        assert "old_2" in result
        assert "old_3" in result


class TestInitialState:
    """Confirm initial_state returns the correct zero-value dict."""

    def test_prompt_is_set(self):
        state = initial_state("test prompt")
        assert state["prompt"] == "test prompt"

    def test_feedback_history_starts_empty(self):
        state = initial_state("p")
        assert state["feedback_history"] == []

    def test_retry_count_starts_at_zero(self):
        state = initial_state("p")
        assert state["retry_count"] == 0

    def test_final_status_starts_none(self):
        state = initial_state("p")
        assert state["final_status"] is None

    def test_evaluator_ran_starts_false(self):
        state = initial_state("p")
        assert state["evaluator_ran"] is False
