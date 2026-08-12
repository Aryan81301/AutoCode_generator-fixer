"""
src/graph/nodes/generator.py
─────────────────────────────────────────────────────────────────────────────
Generator node — produces a Python script from the user's prompt.

Key design constraints (from spec):
─────────────────────────────────────────────────────────────────────────────
1.  FEEDBACK FILTERING:  The Generator sees only the last FEEDBACK_WINDOW items
    from feedback_history.  This is implemented as a plain Python slice:

        window = state["feedback_history"][-settings.FEEDBACK_WINDOW:]

    There is NO import of any LangGraph trimming/summarization utility.
    The full feedback_history in state is never mutated by this node.

2.  TOKEN ACCOUNTING:  count_tokens() is called on the exact messages list
    BEFORE the LLM call.  The actual usage count is reconciled in client.py
    and returned in the LLMResponse.  Both values are stored in the state
    so run_logger.py can persist them to the attempts table.

3.  STATE MUTATIONS:  This node returns ONLY:
    - current_output  (new code)
    - generator_tokens_sent  (for DB persistence)
    It does NOT touch feedback_history, retry_count, or any evaluator fields.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import logging

from src.config import settings
from src.llm.client import generate
from src.llm.prompts import build_generator_messages

logger = logging.getLogger(__name__)


def generator_node(state: dict) -> dict:
    """
    Generator node: build the prompt (with trimmed feedback window), call the
    LLM, and return the generated code with its token count.

    Args:
        state: The current GraphState dict.

    Returns:
        Partial state update:
        {
            "current_output": <generated Python code string>,
            "generator_tokens_sent": <int — actual prompt tokens from response>,
        }
    """
    prompt: str = state["prompt"]
    full_history: list[str] = state.get("feedback_history", [])
    retry_count: int = state.get("retry_count", 0)

    # ─── FEEDBACK FILTERING ──────────────────────────────────────────────────
    # Plain Python slice — NO LangGraph trimming helper.
    # The full history stays in state; only the window is sent to the LLM.
    # This is the exact mechanism referenced in the README's [-2:] section.
    feedback_window: list[str] = full_history[-settings.FEEDBACK_WINDOW :]

    logger.info(
        "Generator | attempt=%d | full_history_len=%d | window_len=%d",
        retry_count + 1,
        len(full_history),
        len(feedback_window),
    )

    if feedback_window:
        logger.debug("Generator | feedback_window_sent=%r", feedback_window)

    # ─── BUILD MESSAGES ──────────────────────────────────────────────────────
    messages = build_generator_messages(
        prompt=prompt,
        feedback_window=feedback_window,
    )

    # ─── CALL LLM ───────────────────────────────────────────────────────────
    llm_response = generate(
        messages=messages,
        model=settings.GENERATOR_MODEL,
        attempt_number=retry_count + 1,
    )

    generated_code = llm_response.content.strip()

    import re
    # Robustly strip accidental markdown fences if the model wrapped the output
    code_pattern = r"^```(?:python|py)?\s*\n(.*?)(?:\n```)?$"
    match = re.match(code_pattern, generated_code, re.DOTALL)
    if match:
        generated_code = match.group(1).strip()
    elif generated_code.startswith("```"):
        lines = generated_code.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        generated_code = "\n".join(lines).strip()


    logger.info(
        "Generator | attempt=%d | generated %d chars | tokens_sent=%d",
        retry_count + 1,
        len(generated_code),
        llm_response.prompt_tokens_actual,
    )

    return {
        "current_output": generated_code,
        # Store the actual (reconciled) prompt token count from response.usage
        # so run_logger can persist it to attempts.generator_tokens_sent.
        "generator_tokens_sent": llm_response.prompt_tokens_actual,
        # Also store the feedback window that was sent, for run_logger to
        # persist to attempts.feedback_window_sent (the audit field).
        "_feedback_window_sent": feedback_window,
    }
