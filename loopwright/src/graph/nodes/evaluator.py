"""
src/graph/nodes/evaluator.py
─────────────────────────────────────────────────────────────────────────────
Evaluator node — LLM-as-judge for generated Python code.

Only runs after the syntax checker confirms valid syntax (enforced by the
conditional edge in edges.py — this node never sees syntactically invalid code).

Response format
───────────────
The Evaluator instructs the LLM to return ONLY valid JSON:
    {"status": "PASS", "feedback": "..."}
or
    {"status": "FAIL", "feedback": "..."}

Malformed response handling
────────────────────────────
If the LLM fails to return parseable JSON, or returns a status value that isn't
"PASS"/"FAIL", the node treats it as FAIL with a generic feedback message
(documented below).  The graph never crashes on a bad evaluator response.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import json
import logging
import re
from typing import Optional

from src.config import settings
from src.llm.client import generate
from src.llm.prompts import build_evaluator_messages

logger = logging.getLogger(__name__)

# Status constants — used here and in edges.py/run_logger.py
STATUS_PASS = "PASS"
STATUS_FAIL = "FAIL"

# Fallback feedback when the evaluator's output can't be parsed
PARSE_FAILURE_FEEDBACK = (
    "Evaluator response was malformed (not valid JSON). "
    "Treating as FAIL — please ensure the generated code is correct and retry."
)


def evaluator_node(state: dict) -> dict:
    """
    Evaluate the generated code with an LLM judge.

    Args:
        state: The current GraphState dict.

    Returns:
        Partial state update.

        On PASS:
        {
            "evaluator_ran": True,
            "evaluator_status": "PASS",
            "evaluator_feedback": <feedback string>,
        }

        On FAIL:
        {
            "evaluator_ran": True,
            "evaluator_status": "FAIL",
            "evaluator_feedback": <feedback string>,
            "feedback_history": [<feedback>],   # appended via reducer
        }
    """
    prompt: str = state["prompt"]
    code: str = state["current_output"]
    retry_count: int = state.get("retry_count", 0)

    logger.info(
        "Evaluator | running LLM judge | attempt=%d | code_len=%d",
        retry_count + 1,
        len(code),
    )

    messages = build_evaluator_messages(prompt=prompt, code=code)

    llm_response = generate(
        messages=messages,
        model=settings.EVALUATOR_MODEL,
        attempt_number=retry_count + 1,
    )

    status, feedback = _parse_evaluator_response(llm_response.content)

    logger.info(
        "Evaluator | verdict=%s | attempt=%d | feedback=%r",
        status,
        retry_count + 1,
        feedback[:120] if feedback else "",
    )

    result: dict = {
        "evaluator_ran": True,
        "evaluator_status": status,
        "evaluator_feedback": feedback,
    }

    if status == STATUS_FAIL:
        # Return feedback as a list so the _append_feedback reducer appends it
        # to the existing history, rather than replacing it.
        result["feedback_history"] = [feedback]

    return result


def _parse_evaluator_response(raw: str) -> tuple[str, str]:
    """
    Parse the LLM's structured JSON response into (status, feedback).

    Tries three strategies in order:
    1. Direct JSON parse of the full response.
    2. Regex extraction of a JSON object from within the response (handles
       models that add surrounding prose despite instructions).
    3. Fallback: return FAIL with a generic parse-error message.

    Args:
        raw: The raw string content from the LLM response.

    Returns:
        A (status, feedback) tuple where status is "PASS" or "FAIL".
    """
    raw = raw.strip()

    # Strategy 1: try the whole response as JSON
    parsed = _try_json_parse(raw)

    # Strategy 2: extract first {...} block
    if parsed is None:
        json_match = re.search(r'\{[^{}]*"status"[^{}]*\}', raw, re.DOTALL)
        if json_match:
            parsed = _try_json_parse(json_match.group(0))

    if parsed is not None:
        status_raw: Optional[str] = parsed.get("status")
        feedback: str = str(parsed.get("feedback", "")).strip()

        if status_raw in (STATUS_PASS, STATUS_FAIL):
            return status_raw, feedback

        logger.warning(
            "Evaluator response had unexpected status value: %r — treating as FAIL",
            status_raw,
        )
        return STATUS_FAIL, (
            f"Evaluator returned unrecognized status '{status_raw}'. "
            "Treating as FAIL."
        )

    # Strategy 3: total parse failure
    logger.error(
        "Could not parse evaluator response as JSON. Raw response (truncated): %r",
        raw[:200],
    )
    return STATUS_FAIL, PARSE_FAILURE_FEEDBACK


def _try_json_parse(text: str) -> Optional[dict]:
    """Attempt JSON parsing; return None on any error."""
    try:
        result = json.loads(text)
        if isinstance(result, dict):
            return result
    except (json.JSONDecodeError, ValueError):
        pass
    return None
