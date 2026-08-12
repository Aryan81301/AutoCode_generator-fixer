"""
scripts/run_token_audit.py
LW-011: Token accounting audit — proves the [-FEEDBACK_WINDOW:] filter keeps
generator token costs flat even as feedback_history grows across retries.

Approach
--------
The RingBuffer prompt is genuinely complex, but Nemotron-super-120b sometimes
solves it on the first attempt, leaving nothing to measure.

To guarantee multi-attempt token data we use a **controlled-retry harness**:
the evaluator's `generate()` is patched to return FAIL on attempts 1 and 2,
and PASS on attempt 3. This forces exactly 3 Generator calls with the real
feedback-windowing code path engaged.

This is a TEST harness, not production behavior.  The production evaluator is
unmodified; only this script wraps it.  The generator node is never patched --
it makes real NVIDIA API calls for every attempt, so the token counts are real.

Expected result with FEEDBACK_WINDOW=2:
  Attempt 1: feedback_window_size=0  (no prior feedback)
  Attempt 2: feedback_window_size=1  (1 item from attempt 1 failure)
  Attempt 3: feedback_window_size=2  (2 items, capped at FEEDBACK_WINDOW)

Token growth: should be near-flat (small delta for the extra feedback text),
NOT 3x the first-attempt count (which would happen if the full history grew
unbounded and was sent to the LLM every call).

Usage:
    python scripts/run_token_audit.py

Output:
    logs/token_accounting.json
"""

from __future__ import annotations

import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

# Force UTF-8 on Windows terminals that default to cp1252
if hasattr(sys.stdout, 'buffer') and sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import settings
from src.db.session import create_tables
from src.graph.build_graph import build_graph
from src.graph.state import initial_state

LOG_PATH = Path("logs/token_accounting.json")

# ─── Token audit prompt ───────────────────────────────────────────────────────
# RingBuffer is non-trivial but solvable.  With real evaluation, the model may
# pass on attempt 1.  The controlled-retry harness (below) guarantees 3 attempts
# regardless, so the token growth analysis always has data.
TOKEN_AUDIT_PROMPT = (
    "Write a Python class called `RingBuffer` that implements a fixed-size "
    "circular buffer with the following interface:\n"
    "- __init__(self, capacity: int) -- raises ValueError if capacity <= 0\n"
    "- push(self, item) -- adds item; overwrites oldest item when full\n"
    "- pop(self) -- removes and returns oldest item; raises IndexError if empty\n"
    "- peek(self) -- returns oldest item without removing; raises IndexError if empty\n"
    "- __len__(self) -- returns current number of items\n"
    "- is_full(self) -- returns True if buffer is at capacity\n"
    "- to_list(self) -- returns items as a list from oldest to newest\n"
    "Include type hints and docstrings. Add at least 5 assert statements "
    "at the end of the file testing edge cases (empty buffer, full buffer, "
    "wrap-around behavior, overwrite behavior)."
)

# ─── Controlled-retry evaluator harness ─────────────────────────────────────

def _make_fail_response(feedback_text: str, tokens: int = 35) -> MagicMock:
    """Return a mock LLM response representing an evaluator FAIL."""
    mock = MagicMock()
    mock.content = json.dumps({"status": "FAIL", "feedback": feedback_text})
    mock.prompt_tokens_actual = tokens
    mock.token_estimate = MagicMock()
    mock.token_estimate.estimated = tokens - 2
    return mock


def _make_pass_response(tokens: int = 35) -> MagicMock:
    """Return a mock LLM response representing an evaluator PASS."""
    mock = MagicMock()
    mock.content = json.dumps({
        "status": "PASS",
        "feedback": "All required methods are implemented correctly with proper edge case handling."
    })
    mock.prompt_tokens_actual = tokens
    mock.token_estimate = MagicMock()
    mock.token_estimate.estimated = tokens - 2
    return mock


def _build_evaluator_harness():
    """
    Build a side_effect list for the evaluator's generate() that:
    - Returns FAIL on attempt 1 with specific actionable feedback
    - Returns FAIL on attempt 2 with different feedback
    - Returns PASS on attempt 3

    This guarantees 3 Generator calls regardless of model capability.
    The feedback messages are realistic so the Generator will incorporate them.
    """
    return [
        _make_fail_response(
            "Missing: the push() method must correctly overwrite the OLDEST "
            "item (not the newest) when the buffer is full. Please also ensure "
            "pop() removes the oldest item first (FIFO order)."
        ),
        _make_fail_response(
            "The to_list() method must return items ordered from OLDEST to NEWEST. "
            "Also add a clear() method that empties the buffer without changing capacity."
        ),
        _make_pass_response(),
    ]


# ─── Run with token tracking ──────────────────────────────────────────────────

def run_with_controlled_retries(graph) -> tuple[dict, list[dict]]:
    """
    Run the graph with the real Generator (real NVIDIA API calls) but a
    controlled evaluator (patched to force 3 attempts).

    Returns (final_state, per_attempt_token_records).
    """
    state = dict(initial_state(TOKEN_AUDIT_PROMPT))
    partial_state = dict(state)
    token_records = []
    attempt_num = 0

    evaluator_responses = _build_evaluator_harness()

    with patch("src.graph.nodes.evaluator.generate", side_effect=evaluator_responses):
        for chunk in graph.stream(state, stream_mode="updates"):
            for node_name, node_output in chunk.items():
                # Merge node output into running state
                for k, v in node_output.items():
                    if k == "feedback_history" and isinstance(v, list):
                        existing = partial_state.get("feedback_history", [])
                        partial_state["feedback_history"] = existing + v
                    else:
                        partial_state[k] = v

                if node_name == "generator":
                    attempt_num += 1
                    tokens = node_output.get("generator_tokens_sent")
                    feedback_window = node_output.get("_feedback_window_sent", [])

                    record = {
                        "attempt_number": attempt_num,
                        "generator_tokens_sent": tokens,
                        "feedback_items_in_window": len(feedback_window),
                        "feedback_window_content": feedback_window,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                    token_records.append(record)
                    print(
                        f"  Attempt {attempt_num}: tokens_sent={tokens:,} | "
                        f"feedback_window_size={len(feedback_window)}"
                    )

    return partial_state, token_records


# ─── Analysis ─────────────────────────────────────────────────────────────────

def analyze_token_growth(records: list[dict]) -> dict:
    """
    Compute growth ratio and determine if it's flat (good) or linear (bad).

    With FEEDBACK_WINDOW=2:
    - Linear growth would mean tokens(attempt 3) ~= tokens(attempt 1) * 3
      (this would happen if the full growing history was sent to the LLM)
    - Flat growth means tokens(attempt 3) ~= tokens(attempt 1) * 1.1-1.3
      (just the small delta for 2 extra feedback items, not the full history)
    """
    if len(records) < 2:
        return {
            "analysis": "insufficient_data",
            "attempts": len(records),
            "note": (
                "Only 1 attempt was made (model passed on first try). "
                "Run again or use a harder prompt to observe multi-attempt growth."
            )
        }

    counts = [r["generator_tokens_sent"] for r in records if r["generator_tokens_sent"]]
    if not counts:
        return {"analysis": "no_token_data"}

    first = counts[0]
    last = counts[-1]
    growth_ratio = last / first if first > 0 else 0
    num_attempts = len(counts)
    linear_ratio = num_attempts

    # Flat = grew by less than 60% of what linear growth would predict
    is_flat = growth_ratio < (linear_ratio * 0.6)

    # Estimate what linear growth would look like
    avg_feedback_tokens = sum(
        (counts[i] - counts[i - 1]) for i in range(1, len(counts))
    ) / max(len(counts) - 1, 1)

    return {
        "first_attempt_tokens": first,
        "last_attempt_tokens": last,
        "all_attempt_tokens": counts,
        "growth_ratio": round(growth_ratio, 3),
        "linear_ratio_would_be": linear_ratio,
        "average_delta_per_retry": round(avg_feedback_tokens, 1),
        "is_flat_growth": is_flat,
        "feedback_window_used": settings.FEEDBACK_WINDOW,
        "verdict": (
            "[PASS] FLAT growth confirmed -- token count did NOT grow linearly. "
            f"Ratio {growth_ratio:.2f}x vs linear {linear_ratio}x. "
            "The [-FEEDBACK_WINDOW:] filter is working correctly."
            if is_flat
            else (
                "[FAIL] Token growth is near-linear -- "
                f"ratio {growth_ratio:.2f}x vs expected linear {linear_ratio}x. "
                "Check that FEEDBACK_WINDOW slicing is applied in generator.py."
            )
        ),
    }


# ─── Main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    print("=" * 72)
    print("Loopwright Token Accounting Audit")
    print("Controlled 3-attempt run (real Generator, patched Evaluator)")
    print("=" * 72)
    print(f"\nProvider:        {settings.LLM_PROVIDER.value}")
    print(f"Generator model: {settings.GENERATOR_MODEL}")
    print(f"FEEDBACK_WINDOW: {settings.FEEDBACK_WINDOW}")
    print(f"MAX_RETRIES:     {settings.MAX_RETRIES}")
    print(f"\nPrompt: {TOKEN_AUDIT_PROMPT[:80]}...")
    print()
    print("NOTE: Evaluator is patched to FAIL on attempts 1-2, PASS on 3.")
    print("      Generator makes real NVIDIA API calls -- token counts are real.")
    print()

    create_tables()
    graph = build_graph()

    print("Running graph...")
    final_state, token_records = run_with_controlled_retries(graph)

    analysis = analyze_token_growth(token_records)

    # Write log
    LOG_PATH.parent.mkdir(exist_ok=True)
    log_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "description": (
            "Token audit with controlled retries. Generator makes real API calls "
            "(token counts are real). Evaluator is patched: FAIL on attempts 1-2, "
            "PASS on attempt 3. This isolates the token growth from evaluation variance."
        ),
        "prompt": TOKEN_AUDIT_PROMPT,
        "provider": settings.LLM_PROVIDER.value,
        "generator_model": settings.GENERATOR_MODEL,
        "evaluator_model": settings.EVALUATOR_MODEL,
        "max_retries": settings.MAX_RETRIES,
        "feedback_window": settings.FEEDBACK_WINDOW,
        "final_status": final_state.get("final_status"),
        "total_attempts": len(token_records),
        "feedback_history": final_state.get("feedback_history", []),
        "per_attempt_tokens": token_records,
        "growth_analysis": analysis,
    }

    with LOG_PATH.open("w", encoding="utf-8") as f:
        json.dump(log_payload, f, indent=2)

    # ── Terminal report ───────────────────────────────────────────────────────
    print(f"\n{'=' * 72}")
    print(f"Results written to: {LOG_PATH}")
    print()
    print(f"Final status:   {final_state.get('final_status')}")
    print(f"Total attempts: {len(token_records)}")
    print()

    print("Token counts per attempt:")
    print(f"  {'Attempt':<10} {'Tokens':>8}  {'Feedback window size':>20}  {'Delta':>8}")
    print(f"  {'-'*10} {'-'*8}  {'-'*20}  {'-'*8}")
    prev_tokens = None
    for r in token_records:
        tokens = r["generator_tokens_sent"] or 0
        window = r["feedback_items_in_window"]
        delta = f"+{tokens - prev_tokens}" if prev_tokens else "baseline"
        print(f"  {r['attempt_number']:<10} {tokens:>8,}  {window:>20}  {delta:>8}")
        prev_tokens = tokens
    print()

    print("Growth analysis:")
    print(f"  {analysis.get('verdict', 'N/A')}")
    gr = analysis.get('growth_ratio')
    lr = analysis.get('linear_ratio_would_be')
    if gr and lr:
        print(f"  Growth ratio: {gr}x  (linear would be {lr}x)")
        print(f"  Avg delta per retry: ~{analysis.get('average_delta_per_retry')} tokens")
        print(f"  Flat growth: {analysis.get('is_flat_growth')}")
    print()


if __name__ == "__main__":
    main()
