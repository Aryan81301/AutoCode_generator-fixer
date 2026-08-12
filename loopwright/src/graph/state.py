"""
src/graph/state.py
─────────────────────────────────────────────────────────────────────────────
LangGraph GraphState definition for Loopwright.

INSTALLED LANGGRAPH VERSION (verbatim `pip show langgraph` output):
    Name: langgraph
    Version: 1.2.10
    Summary: Building stateful, multi-actor applications with LLMs
    Location: loopwright/.venv/Lib/site-packages
    Requires: langchain-core, langgraph-checkpoint, langgraph-prebuilt,
              langgraph-sdk, pydantic, xxhash

    Implementation verified against this version's documented Annotated/reducer
    behavior before writing.  See README.md §(e) for the full verbatim output.

Key design notes
────────────────
1.  `feedback_history` uses a HAND-WRITTEN custom reducer (`_append_feedback`)
    via `Annotated[list[str], _append_feedback]`.  This is NOT a LangGraph
    built-in trimmer — the function is defined in this file so its behavior is
    trivially auditable: it always concatenates (appends), never replaces.

    Verified in LangGraph 1.2.10: returning {"feedback_history": ["new item"]}
    from a node causes the framework to call _append_feedback(existing, ["new item"]),
    which returns existing + ["new item"].  The full history grows monotonically.

2.  The Generator node reads `feedback_history[-settings.FEEDBACK_WINDOW:]` with
    a plain Python slice (see src/graph/nodes/generator.py).  The full list is
    NEVER trimmed at the state level — only windowed at read time.

3.  `syntax_valid` and `evaluator_status` drive the conditional edges in
    src/graph/edges.py — keep these field names stable.

4.  `final_status` is set to "PASS" or "BEST_EFFORT" by the routing logic in
    src/graph/edges.py and is the canonical field consumed by the CLI and UI.
    It is NEVER derived indirectly from retry_count.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

from typing import Annotated, Optional, TypedDict


# ─── Custom reducer ───────────────────────────────────────────────────────────

def _append_feedback(left: list[str], right: list[str]) -> list[str]:
    """
    Hand-written append-only reducer for `feedback_history`.

    LangGraph 1.2.10 calls this function with (existing_state_value, node_return_value)
    whenever a node returns a value for an Annotated field.  By returning
    left + right we guarantee the history only ever grows — no overwrite,
    no reset, no trimming at the state level.

    This is a plain Python function, not imported from any LangGraph trimming
    or summarization helper.  The simplicity is intentional and required by the
    spec: the mechanism must be readable without framework knowledge.

    Args:
        left:  The existing feedback_history already in state.
        right: New item(s) a node is returning for this field.

    Returns:
        A new list containing all of left followed by all of right.
    """
    if left is None:
        left = []
    if right is None:
        right = []
    return left + right


# ─── Graph state ──────────────────────────────────────────────────────────────

class GraphState(TypedDict):
    """
    The shared state TypedDict passed between all nodes in the Loopwright graph.

    Uses TypedDict (not a plain dict subclass) for proper LangGraph 1.2.10
    compatibility — the framework reads Annotated hints at compile time.

    Fields
    ──────
    prompt              : str
        The original user prompt — immutable throughout a run.

    current_output      : str
        The most recent generated Python script. Overwritten each Generator
        cycle (default last-value-wins LangGraph reducer behavior).

    retry_count         : int
        How many Generator attempts have been made so far in this run.
        Incremented by the syntax checker (invalid syntax) and by the routing
        edge (evaluator FAIL). Starts at 0 before the first attempt.

    feedback_history    : Annotated[list[str], _append_feedback]
        Every feedback string produced during the run, in chronological order.
        Uses the custom _append_feedback reducer — never overwritten in place.
        The Generator reads only [-FEEDBACK_WINDOW:] of this.

    syntax_valid        : Optional[bool]
        Set by the syntax checker node. True → route to evaluator.
        False → route back to generator (syntax error feedback already appended).
        None = not yet checked this cycle.

    syntax_error        : Optional[str]
        The SyntaxError message string if syntax_valid is False; None otherwise.

    evaluator_ran       : bool
        True if the evaluator actually ran for the current attempt.
        Stays False when syntax checking short-circuited.
        This is the DB field proving "no wasted tokens on unparseable code."

    evaluator_status    : Optional[str]
        "PASS" | "FAIL" — set by the evaluator node. None if not yet run.

    evaluator_feedback  : Optional[str]
        The evaluator's written feedback. None if not run or if status=PASS.

    final_status        : Optional[str]
        Set at the end of a run by the routing logic.
        "PASS"         — evaluator returned PASS before the retry ceiling.
        "BEST_EFFORT"  — retry ceiling hit without a PASS.
        Never derived indirectly; always an explicit assignment.

    generator_tokens_sent : Optional[int]
        Actual prompt token count for the Generator call on this attempt
        (from response.usage.prompt_tokens). Set by the Generator node.

    _feedback_window_sent : list[str]
        The exact [-FEEDBACK_WINDOW:] slice sent to the Generator for this
        attempt. Stored for DB persistence in attempts.feedback_window_sent.
        Internal field — prefixed with _ to indicate it's not user-visible.
    """

    prompt: str
    current_output: str
    retry_count: int
    feedback_history: Annotated[list[str], _append_feedback]
    syntax_valid: Optional[bool]
    syntax_error: Optional[str]
    evaluator_ran: bool
    evaluator_status: Optional[str]
    evaluator_feedback: Optional[str]
    final_status: Optional[str]
    generator_tokens_sent: Optional[int]
    _feedback_window_sent: list[str]
    target_language: str


def initial_state(prompt: str, target_language: str = "python") -> dict:
    """
    Return a fresh state dict for the start of a new run.

    All fields are set to safe zero-values so nodes can assume they're present.
    """
    return {
        "prompt": prompt,
        "current_output": "",
        "retry_count": 0,
        "feedback_history": [],
        "syntax_valid": None,
        "syntax_error": None,
        "evaluator_ran": False,
        "evaluator_status": None,
        "evaluator_feedback": None,
        "final_status": None,
        "generator_tokens_sent": None,
        "_feedback_window_sent": [],
        "target_language": target_language,
    }

