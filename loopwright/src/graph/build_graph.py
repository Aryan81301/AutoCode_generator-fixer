"""
src/graph/build_graph.py
─────────────────────────────────────────────────────────────────────────────
Assembles the Loopwright LangGraph state machine.

Graph topology (LangGraph 1.2.10):

    [START] → generator → syntax_checker
                              │
                    ┌─────────┴────────────┐
                    │ syntax invalid        │ syntax valid
                    ▼                       ▼
               [ceiling?]              evaluator
                │       │                  │
             retry    END                  │
             (→gen)   BEST_EFFORT   ┌──────┴──────┐
                                    │ FAIL         │ PASS
                                    ▼              ▼
                               [ceiling?]         END
                                │       │         PASS
                             retry    END
                             (→gen)   BEST_EFFORT

Key implementation notes:
─────────────────────────────────────────────────────────────────────────────
1. The retry_count increment on evaluator FAIL is handled via a small
   "increment_retry" passthrough node, so the ceiling check in the
   conditional edge sees the updated count.

2. final_status is set by a "finalize" node that runs before END, so it's
   always explicit and never derived from retry_count post-hoc.

3. The compiled graph is returned from build_graph() — callers invoke it with
   an initial_state dict.  The graph object is stateless and reusable.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import logging

from langgraph.graph import END, StateGraph  # pyrefly: ignore [missing-import]


from src.config import settings
from src.graph.edges import (

    STATUS_BEST_EFFORT,
    STATUS_PASS,
    NODE_EVALUATOR,
    NODE_GENERATOR,
    NODE_SYNTAX_CHECKER,
    route_after_evaluator,
    route_after_syntax_check,
)
from src.graph.nodes.evaluator import evaluator_node
from src.graph.nodes.generator import generator_node
from src.graph.nodes.syntax_checker import syntax_checker_node
from src.graph.state import GraphState

logger = logging.getLogger(__name__)

# Internal node names used only in this module
NODE_INCREMENT_RETRY = "increment_retry"
NODE_FINALIZE_PASS = "finalize_pass"
NODE_FINALIZE_BEST_EFFORT = "finalize_best_effort"


def _increment_retry_node(state: dict) -> dict:
    """
    Passthrough node that increments retry_count when the evaluator returns FAIL.

    This increment happens BEFORE re-entering the generator, so the generator
    node correctly sees the attempt number for logging, and the next syntax
    check's ceiling check reflects the true attempt count.
    """
    return {"retry_count": state.get("retry_count", 0) + 1}


def _finalize_pass_node(state: dict) -> dict:
    """Set final_status = PASS explicitly before terminating."""
    logger.info("Run completed with status: PASS")
    return {"final_status": STATUS_PASS}


def _finalize_best_effort_node(state: dict) -> dict:
    """Set final_status = BEST_EFFORT explicitly before terminating."""
    logger.warning(
        "Run completed with status: BEST_EFFORT (retry ceiling reached at %d)",
        state.get("retry_count", 0),
    )
    return {"final_status": STATUS_BEST_EFFORT}


def _route_after_syntax_with_finalize(state: dict) -> str:
    """
    Extended routing after syntax check that adds finalize nodes.

    Returns a node name rather than the raw __end__ so we can inject
    final_status before the graph terminates.
    """
    raw_route = route_after_syntax_check(state)
    if raw_route == END or raw_route == "__end__":
        return NODE_FINALIZE_BEST_EFFORT
    return raw_route



def _route_after_evaluator_with_finalize(state: dict) -> str:
    """
    Extended routing after evaluator that adds finalize nodes.

    Uses the same next_attempt ceiling logic as route_after_evaluator:
    ceiling is hit when retry_count+1 >= MAX_RETRIES.
    """
    evaluator_status = state.get("evaluator_status", "FAIL")
    retry_count = state.get("retry_count", 0)

    if evaluator_status == STATUS_PASS:
        return NODE_FINALIZE_PASS

    # FAIL path — check ceiling using next_attempt count
    next_attempt = retry_count + 1
    if next_attempt < settings.MAX_RETRIES:
        # Retries remaining → increment before going back to generator
        return NODE_INCREMENT_RETRY
    else:
        # Ceiling reached
        return NODE_FINALIZE_BEST_EFFORT


def build_graph():
    """
    Assemble and compile the Loopwright LangGraph graph.

    Returns:
        A compiled LangGraph graph ready to invoke with an initial_state dict.
    """
    graph = StateGraph(GraphState)

    # ── Register nodes ────────────────────────────────────────────────────────
    graph.add_node(NODE_GENERATOR, generator_node)
    graph.add_node(NODE_SYNTAX_CHECKER, syntax_checker_node)
    graph.add_node(NODE_EVALUATOR, evaluator_node)
    graph.add_node(NODE_INCREMENT_RETRY, _increment_retry_node)
    graph.add_node(NODE_FINALIZE_PASS, _finalize_pass_node)
    graph.add_node(NODE_FINALIZE_BEST_EFFORT, _finalize_best_effort_node)

    # ── Entry point ───────────────────────────────────────────────────────────
    graph.set_entry_point(NODE_GENERATOR)

    # ── Fixed edges ───────────────────────────────────────────────────────────
    graph.add_edge(NODE_GENERATOR, NODE_SYNTAX_CHECKER)

    # After increment_retry (evaluator FAIL path), go back to generator
    graph.add_edge(NODE_INCREMENT_RETRY, NODE_GENERATOR)

    # Finalize nodes always lead to END
    graph.add_edge(NODE_FINALIZE_PASS, END)
    graph.add_edge(NODE_FINALIZE_BEST_EFFORT, END)

    # ── Conditional edges ─────────────────────────────────────────────────────
    graph.add_conditional_edges(
        NODE_SYNTAX_CHECKER,
        _route_after_syntax_with_finalize,
        {
            NODE_EVALUATOR: NODE_EVALUATOR,
            NODE_GENERATOR: NODE_GENERATOR,
            NODE_FINALIZE_BEST_EFFORT: NODE_FINALIZE_BEST_EFFORT,
        },
    )

    graph.add_conditional_edges(
        NODE_EVALUATOR,
        _route_after_evaluator_with_finalize,
        {
            NODE_FINALIZE_PASS: NODE_FINALIZE_PASS,
            NODE_FINALIZE_BEST_EFFORT: NODE_FINALIZE_BEST_EFFORT,
            NODE_INCREMENT_RETRY: NODE_INCREMENT_RETRY,
        },
    )

    return graph.compile()


# Module-level compiled graph — import this for CLI and UI use
compiled_graph = build_graph()
