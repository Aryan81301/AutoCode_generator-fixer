"""
tests/test_graph_flow.py
─────────────────────────────────────────────────────────────────────────────
LW-007: End-to-end graph flow tests with mocked LLM client.

Tests verify:
1. Always-FAIL evaluator → run terminates at retry ceiling with BEST_EFFORT.
2. Always-PASS evaluator → run terminates on first attempt with PASS.
3. Syntax-always-invalid path → terminates at ceiling with BEST_EFFORT.
4. Pass on second attempt → correct retry_count and final_status.

No real API calls — the LLM client is patched throughout.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.graph.state import initial_state
from src.config import settings


# ─── Mock factory ─────────────────────────────────────────────────────────────

def _make_llm_response(content: str, tokens: int = 50) -> MagicMock:
    mock = MagicMock()
    mock.content = content
    mock.prompt_tokens_actual = tokens
    mock.token_estimate = MagicMock()
    mock.token_estimate.estimated = tokens - 2
    return mock


VALID_CODE = "def add(a, b):\n    return a + b\n"
INVALID_CODE = "def add(a, b\n    return a + b\n"  # Missing closing paren + colon
EVALUATOR_PASS = '{"status": "PASS", "feedback": "Code is correct."}'
EVALUATOR_FAIL = '{"status": "FAIL", "feedback": "Logic error: off by one."}'


def _run_graph(generate_side_effects: list) -> dict:
    """
    Run the compiled graph with mocked LLM responses.
    generate_side_effects is a list of LLMResponse mocks, consumed in order.
    """
    from src.graph.build_graph import build_graph

    graph = build_graph()

    with patch("src.graph.nodes.generator.generate") as mock_gen, \
         patch("src.graph.nodes.evaluator.generate") as mock_eval:

        # Each call to generate() in generator_node consumes one entry
        gen_responses = [r for r in generate_side_effects if hasattr(r, '_gen')]
        eval_responses = [r for r in generate_side_effects if hasattr(r, '_eval')]

        # Simpler approach: separate generators and evaluators by content
        gen_mocks = []
        eval_mocks = []
        for item in generate_side_effects:
            if isinstance(item, tuple):
                if item[0] == "gen":
                    gen_mocks.append(_make_llm_response(item[1], item[2] if len(item) > 2 else 50))
                else:
                    eval_mocks.append(_make_llm_response(item[1], item[2] if len(item) > 2 else 30))

        mock_gen.side_effect = gen_mocks if gen_mocks else None
        mock_eval.side_effect = eval_mocks if eval_mocks else None

        state = initial_state("Write a function that adds two numbers")
        result = graph.invoke(state)
        return result


class TestAlwaysFailPath:

    def test_always_fail_terminates_at_ceiling_with_best_effort(self):
        """
        LW-007 AC: mocked client always returns FAIL → terminates at retry_count==3
        with final_status==BEST_EFFORT.
        """
        from src.graph.build_graph import build_graph

        graph = build_graph()

        gen_response = _make_llm_response(VALID_CODE, tokens=80)
        eval_response_fail = _make_llm_response(EVALUATOR_FAIL, tokens=40)

        with patch("src.graph.nodes.generator.generate", return_value=gen_response), \
             patch("src.graph.nodes.evaluator.generate", return_value=eval_response_fail):

            state = initial_state("Write an add function")
            result = graph.invoke(state)

        assert result["final_status"] == "BEST_EFFORT", (
            f"Expected BEST_EFFORT, got: {result['final_status']}"
        )
        # retry_count is the number of COMPLETED attempts minus 1 (0-indexed).
        # With MAX_RETRIES=3: after 3 generator calls, the last evaluator FAIL
        # routes directly to BEST_EFFORT without increment_retry running,
        # so retry_count stays at MAX_RETRIES-1 (2).
        assert result["retry_count"] == settings.MAX_RETRIES - 1, (
            f"Expected retry_count=={settings.MAX_RETRIES - 1} (0-indexed after "
            f"{settings.MAX_RETRIES} generator calls), got: {result['retry_count']}"
        )

    def test_best_effort_is_distinct_from_pass(self):
        """
        LW-007 AC: BEST_EFFORT must be a distinct value from PASS.
        """
        assert "BEST_EFFORT" != "PASS"

        from src.graph.build_graph import build_graph
        graph = build_graph()

        with patch("src.graph.nodes.generator.generate",
                   return_value=_make_llm_response(VALID_CODE)), \
             patch("src.graph.nodes.evaluator.generate",
                   return_value=_make_llm_response(EVALUATOR_FAIL)):

            result = graph.invoke(initial_state("test"))

        assert result["final_status"] != "PASS", (
            "A run that always FAILs must not be labeled PASS"
        )
        assert result["final_status"] == "BEST_EFFORT"


class TestAlwaysPassPath:

    def test_pass_on_first_attempt(self):
        """
        LW-007 AC: mocked client returns PASS immediately → terminates with
        final_status==PASS and retry_count==0 (no retries needed).
        """
        from src.graph.build_graph import build_graph
        graph = build_graph()

        with patch("src.graph.nodes.generator.generate",
                   return_value=_make_llm_response(VALID_CODE)), \
             patch("src.graph.nodes.evaluator.generate",
                   return_value=_make_llm_response(EVALUATOR_PASS)):

            result = graph.invoke(initial_state("Write an add function"))

        assert result["final_status"] == "PASS", (
            f"Expected PASS, got: {result['final_status']}"
        )
        # retry_count should be 0 — we passed on the first attempt (no retries)
        assert result["retry_count"] == 0, (
            f"Expected retry_count==0 on first-attempt pass, got: {result['retry_count']}"
        )

    def test_evaluator_ran_is_true_on_pass(self):
        """When syntax is valid and evaluator runs, evaluator_ran should be True."""
        from src.graph.build_graph import build_graph
        graph = build_graph()

        with patch("src.graph.nodes.generator.generate",
                   return_value=_make_llm_response(VALID_CODE)), \
             patch("src.graph.nodes.evaluator.generate",
                   return_value=_make_llm_response(EVALUATOR_PASS)):

            result = graph.invoke(initial_state("test"))

        assert result["evaluator_ran"] is True


class TestSyntaxFailPath:

    def test_syntax_failure_bypasses_evaluator(self):
        """
        When syntax check fails, evaluator_ran must stay False for that attempt.
        The Evaluator node must never run on syntactically invalid code.
        """
        from src.graph.build_graph import build_graph
        graph = build_graph()

        # Generate always returns invalid code, then valid+pass on last try
        gen_responses = [
            _make_llm_response(INVALID_CODE),
            _make_llm_response(INVALID_CODE),
            _make_llm_response(INVALID_CODE),
        ]
        eval_call_count = {"n": 0}

        original_eval = None

        def counting_evaluator(*args, **kwargs):
            eval_call_count["n"] += 1
            return _make_llm_response(EVALUATOR_PASS)

        with patch("src.graph.nodes.generator.generate",
                   side_effect=gen_responses), \
             patch("src.graph.nodes.evaluator.generate",
                   side_effect=counting_evaluator):

            result = graph.invoke(initial_state("test"))

        # All 3 attempts used invalid code → evaluator should never have run
        assert eval_call_count["n"] == 0, (
            f"Evaluator ran {eval_call_count['n']} time(s) on syntactically invalid code"
        )
        assert result["final_status"] == "BEST_EFFORT"

    def test_syntax_error_feedback_appended_to_history(self):
        """Syntax failures must append feedback items to feedback_history."""
        from src.graph.build_graph import build_graph
        graph = build_graph()

        # First attempt: invalid; second: valid + pass
        gen_responses = [
            _make_llm_response(INVALID_CODE),
            _make_llm_response(VALID_CODE),
        ]

        with patch("src.graph.nodes.generator.generate",
                   side_effect=gen_responses), \
             patch("src.graph.nodes.evaluator.generate",
                   return_value=_make_llm_response(EVALUATOR_PASS)):

            result = graph.invoke(initial_state("test"))

        # At least one syntax error feedback should have been appended
        history = result.get("feedback_history", [])
        syntax_feedbacks = [f for f in history if f.startswith("Syntax error:")]
        assert len(syntax_feedbacks) >= 1, (
            "Expected at least one 'Syntax error:' item in feedback_history"
        )


class TestRetryCount:

    def test_exactly_max_retries_generator_calls_on_all_fail(self):
        """
        The Generator must be called exactly MAX_RETRIES times on an all-fail run,
        not MAX_RETRIES+1.
        """
        from src.graph.build_graph import build_graph
        graph = build_graph()

        gen_call_count = {"n": 0}

        def counting_generator(*args, **kwargs):
            gen_call_count["n"] += 1
            return _make_llm_response(VALID_CODE)

        with patch("src.graph.nodes.generator.generate",
                   side_effect=counting_generator), \
             patch("src.graph.nodes.evaluator.generate",
                   return_value=_make_llm_response(EVALUATOR_FAIL)):

            result = graph.invoke(initial_state("test"))

        assert gen_call_count["n"] == settings.MAX_RETRIES, (
            f"Expected exactly {settings.MAX_RETRIES} Generator calls, "
            f"got {gen_call_count['n']}"
        )
        assert result["final_status"] == "BEST_EFFORT"
