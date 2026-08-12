"""
src/logging/run_logger.py
─────────────────────────────────────────────────────────────────────────────
Persistence layer for Loopwright graph runs and attempts.

This module is called by:
- src/main.py (CLI) — to create/finalize Run rows
- The graph callback mechanism — to log each Attempt row as the graph executes

Key data integrity rules (from spec):
─────────────────────────────────────────────────────────────────────────────
- runs.final_status is NEVER set to PASS for a run that hit the retry ceiling.
- attempts.feedback_window_sent contains EXACTLY the [-FEEDBACK_WINDOW:] slice
  that was actually sent to the Generator — not the full history.
- attempts.evaluator_ran is False for any attempt where the syntax check failed.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Optional

from src.config import settings
from src.db.models import Attempt, Run
from src.db.session import get_session

logger = logging.getLogger(__name__)


def create_run(prompt: str) -> int:
    """
    Create a new Run row at the start of a graph invocation.

    Returns the run_id (integer primary key) for use in subsequent
    log_attempt() calls.
    """
    with get_session() as session:
        run = Run(
            prompt=prompt,
            generator_model=settings.GENERATOR_MODEL,
            evaluator_model=settings.EVALUATOR_MODEL,
            final_status="IN_PROGRESS",  # placeholder — finalized at end
            total_attempts=0,
            created_at=datetime.now(timezone.utc),
        )
        session.add(run)
        session.flush()  # get the auto-generated id before commit
        run_id = run.id

    logger.info("Created run id=%d for prompt=%r", run_id, prompt[:60])
    return run_id


def log_attempt(
    run_id: int,
    attempt_number: int,
    feedback_window_sent: list[str],
    generated_code: Optional[str],
    syntax_valid: Optional[bool],
    syntax_error: Optional[str],
    evaluator_ran: bool,
    evaluator_status: Optional[str],
    evaluator_feedback: Optional[str],
    generator_tokens_sent: Optional[int],
) -> int:
    """
    Persist one Generator→Checker(→Evaluator) attempt to the attempts table.

    feedback_window_sent is the exact [-FEEDBACK_WINDOW:] slice that was
    passed to the Generator — this is the auditable proof field.

    Returns the attempt id.
    """
    with get_session() as session:
        attempt = Attempt(
            run_id=run_id,
            attempt_number=attempt_number,
            feedback_window_sent=json.dumps(feedback_window_sent),
            generated_code=generated_code,
            syntax_valid=syntax_valid,
            syntax_error=syntax_error,
            evaluator_ran=evaluator_ran,
            evaluator_status=evaluator_status,
            evaluator_feedback=evaluator_feedback,
            generator_tokens_sent=generator_tokens_sent,
            created_at=datetime.now(timezone.utc),
        )
        session.add(attempt)
        session.flush()
        attempt_id = attempt.id

    logger.info(
        "Logged attempt id=%d | run=%d | attempt_number=%d | syntax=%s | "
        "eval_ran=%s | eval_status=%s | tokens=%s",
        attempt_id,
        run_id,
        attempt_number,
        syntax_valid,
        evaluator_ran,
        evaluator_status,
        generator_tokens_sent,
    )
    return attempt_id


def finalize_run(
    run_id: int,
    final_status: str,
    total_attempts: int,
    final_code: Optional[str],
) -> None:
    """
    Update the Run row with final results after the graph completes.

    final_status must be "PASS" or "BEST_EFFORT" — the caller (main.py) is
    responsible for passing the correct value from graph state.
    """
    assert final_status in ("PASS", "BEST_EFFORT"), (
        f"finalize_run called with invalid final_status={final_status!r}. "
        "Must be 'PASS' or 'BEST_EFFORT'."
    )

    with get_session() as session:
        run = session.get(Run, run_id)
        if run is None:
            logger.error("finalize_run: no run found with id=%d", run_id)
            return

        run.final_status = final_status
        run.total_attempts = total_attempts
        run.final_code = final_code
        run.completed_at = datetime.now(timezone.utc)


    logger.info(
        "Finalized run id=%d | status=%s | total_attempts=%d",
        run_id,
        final_status,
        total_attempts,
    )


def log_full_run_from_state(prompt: str, final_state: dict) -> int:
    """
    Convenience function: given the final graph state after a complete run,
    reconstruct and persist the full run + all attempts.

    This is used by the CLI (main.py) which doesn't have access to intermediate
    state snapshots — it only has the final state.  For detailed per-attempt
    data, the graph would need streaming callbacks (LW-013 / UI path).

    Returns run_id.
    """
    final_status: str = final_state.get("final_status", "BEST_EFFORT")
    retry_count: int = final_state.get("retry_count", 0)
    total_attempts = retry_count + 1  # retry_count 0 = 1 attempt

    # Cap at MAX_RETRIES for labeling
    if final_status == "BEST_EFFORT":
        total_attempts = min(total_attempts, settings.MAX_RETRIES)

    run_id = create_run(prompt)

    # We only have the final state — log a single summary attempt
    # (The streaming UI path in LW-013 will log each attempt individually)
    log_attempt(
        run_id=run_id,
        attempt_number=total_attempts,
        feedback_window_sent=final_state.get("_feedback_window_sent", []),
        generated_code=final_state.get("current_output"),
        syntax_valid=final_state.get("syntax_valid"),
        syntax_error=final_state.get("syntax_error"),
        evaluator_ran=final_state.get("evaluator_ran", False),
        evaluator_status=final_state.get("evaluator_status"),
        evaluator_feedback=final_state.get("evaluator_feedback"),
        generator_tokens_sent=final_state.get("generator_tokens_sent"),
    )

    finalize_run(
        run_id=run_id,
        final_status=final_status,
        total_attempts=total_attempts,
        final_code=final_state.get("current_output"),
    )

    return run_id


def get_run_with_attempts(run_id: int) -> dict | None:
    """
    Fetch a complete run and its attempt history from the SQLite DB.
    """
    with get_session() as session:
        run = session.get(Run, run_id)
        if not run:
            return None

        attempts_data = []
        for att in run.attempts:
            attempts_data.append({
                "attempt_number": att.attempt_number,
                "syntax_valid": att.syntax_valid,
                "syntax_error": att.syntax_error,
                "evaluator_ran": att.evaluator_ran,
                "evaluator_status": att.evaluator_status,
                "evaluator_feedback": att.evaluator_feedback,
                "generator_tokens_sent": att.generator_tokens_sent,
                "feedback_window_sent": att.feedback_window_list,
                "generated_code": att.generated_code,
            })

        return {
            "run_id": run.id,
            "prompt": run.prompt,
            "final_status": run.final_status,
            "total_attempts": run.total_attempts,
            "final_code": run.final_code,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "attempts": attempts_data,
        }


def explain_run_with_llm(run_id: int, user_question: str) -> str:
    """
    LW-017: Answer a user question about a run using stored DB history as context.
    """
    run_data = get_run_with_attempts(run_id)
    if not run_data:
        return "Error: Run not found in database."

    from src.llm.client import generate

    history_summary = []
    for att in run_data["attempts"]:
        history_summary.append(
            f"Attempt {att['attempt_number']}:\n"
            f"  Syntax Valid: {att['syntax_valid']}\n"
            f"  Syntax Error: {att['syntax_error']}\n"
            f"  Evaluator Ran: {att['evaluator_ran']}\n"
            f"  Evaluator Verdict: {att['evaluator_status']}\n"
            f"  Evaluator Feedback: {att['evaluator_feedback']}\n"
            f"  Tokens Billed: {att['generator_tokens_sent']}\n"
        )

    system_prompt = (
        "You are an expert software engineer assistant analyzing an automated "
        "self-correcting code generation run. You are given the full attempt history "
        "stored in the database for a specific run. Answer the user's question concisely "
        "and accurately based on the attempt details provided."
    )

    user_payload = (
        f"Prompt submitted: {run_data['prompt']}\n"
        f"Final status: {run_data['final_status']}\n"
        f"Total attempts: {run_data['total_attempts']}\n\n"
        f"--- STORED ATTEMPT HISTORY ---\n"
        + "\n".join(history_summary) +
        f"\n--- USER QUESTION ---\n{user_question}"
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_payload},
    ]

    response = generate(messages=messages, model=settings.EVALUATOR_MODEL, attempt_number=0)
    return response.content

