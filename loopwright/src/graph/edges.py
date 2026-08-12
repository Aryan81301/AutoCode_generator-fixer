"""
src/graph/edges.py
─────────────────────────────────────────────────────────────────────────────
Conditional routing functions for the Loopwright LangGraph graph.

Graph topology:
    generator → syntax_checker → [conditional A]
        A: syntax invalid → generator (if retry_count < MAX_RETRIES)
        A: syntax invalid → END with BEST_EFFORT (if retry_count >= MAX_RETRIES)
        A: syntax valid   → evaluator

    evaluator → [conditional B]
        B: PASS → END with PASS
        B: FAIL and retry_count < MAX_RETRIES → generator
        B: FAIL and retry_count >= MAX_RETRIES → END with BEST_EFFORT

Hard constraints (from spec):
─────────────────────────────────────────────────────────────────────────────
- `final_status` is ALWAYS set explicitly — never derived indirectly from
  retry_count. "PASS" and "BEST_EFFORT" are distinct string constants.
- The retry ceiling check happens BEFORE routing back to generator, so the
  graph stops after exactly MAX_RETRIES Generator calls (not MAX_RETRIES+1).
- The Evaluator never runs on code that failed ast.parse() — enforced here
  by the syntax-check conditional only routing to "evaluator" on syntax_valid=True.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import logging
from typing import Literal

from src.config import settings

logger = logging.getLogger(__name__)

# Final status constants — must match run_logger expectations
STATUS_PASS = "PASS"
STATUS_BEST_EFFORT = "BEST_EFFORT"

# Node name constants — keep in sync with build_graph.py
NODE_GENERATOR = "generator"
NODE_SYNTAX_CHECKER = "syntax_checker"
NODE_EVALUATOR = "evaluator"
END_NODE = "__end__"


def route_after_syntax_check(
    state: dict,
) -> Literal["evaluator", "generator", "__end__"]:
    """
    Conditional edge after the syntax checker node.

    - syntax_valid=True  → send to evaluator (LLM judge).
    - syntax_valid=False → retry ceiling check:
        * retry_count < MAX_RETRIES → send back to generator.
        * retry_count >= MAX_RETRIES → force break, mark BEST_EFFORT, END.

    Note: when routing back to generator on a syntax error, the retry_count
    was ALREADY incremented by the syntax_checker node — we check the new value.
    """
    syntax_valid: bool = state.get("syntax_valid", True)
    retry_count: int = state.get("retry_count", 0)

    if syntax_valid:
        logger.debug("Edge: syntax valid → evaluator")
        return NODE_EVALUATOR

    # Syntax invalid — check ceiling
    if retry_count < settings.MAX_RETRIES:
        logger.info(
            "Edge: syntax invalid → generator retry (attempt %d of %d)",
            retry_count + 1,
            settings.MAX_RETRIES,
        )
        return NODE_GENERATOR
    else:
        logger.warning(
            "Edge: syntax invalid, retry ceiling reached (%d) → BEST_EFFORT END",
            retry_count,
        )
        return END_NODE


def route_after_evaluator(
    state: dict,
) -> Literal["generator", "__end__"]:
    """
    Conditional edge after the evaluator node.

    - PASS → END with final_status=PASS.
    - FAIL and retries remaining → to increment_retry, then back to generator.
    - FAIL and ceiling reached → END with final_status=BEST_EFFORT.

    Ceiling logic: retry_count is the number of attempts COMPLETED so far.
    The increment_retry node will add 1 BEFORE the next generator call.
    So the next attempt would be retry_count+1.  We route to BEST_EFFORT if
    that next attempt would exceed MAX_RETRIES.

    Example with MAX_RETRIES=3:
        - retry_count=0: attempt 1 just ran → allow attempt 2 (0+1 < 3) → generator
        - retry_count=1: attempt 2 just ran → allow attempt 3 (1+1 < 3) → generator
        - retry_count=2: attempt 3 just ran → ceiling reached (2+1 >= 3) → BEST_EFFORT
    """
    evaluator_status: str = state.get("evaluator_status", "FAIL")
    retry_count: int = state.get("retry_count", 0)

    if evaluator_status == STATUS_PASS:
        logger.info("Edge: evaluator PASS → END")
        return END_NODE

    # FAIL path — check if we've exhausted our retries
    # retry_count is attempts completed; the NEXT attempt would be retry_count+1
    next_attempt = retry_count + 1
    if next_attempt < settings.MAX_RETRIES:
        logger.info(
            "Edge: evaluator FAIL → generator retry (attempt %d completed, %d remaining)",
            retry_count + 1,
            settings.MAX_RETRIES - next_attempt,
        )
        return NODE_GENERATOR
    else:
        logger.warning(
            "Edge: evaluator FAIL, retry ceiling reached (%d/%d) → BEST_EFFORT END",
            retry_count + 1,
            settings.MAX_RETRIES,
        )
        return END_NODE
