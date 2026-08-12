"""
scripts/run_reliability_test.py
"""

from __future__ import annotations

import io
import json
import sys
import time
from datetime import datetime
from pathlib import Path

# Force UTF-8 output on Windows (avoids cp1252 UnicodeEncodeError)
if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')


# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import settings
from src.db.session import create_tables
from src.graph.build_graph import build_graph
from src.graph.state import initial_state

# ─── Tricky prompt ────────────────────────────────────────────────────────────
# This prompt is designed to produce evaluation variance:
# - "flatten nested lists to arbitrary depth" requires recursion and handles
#   non-list elements correctly — naive implementations miss edge cases
# - The evaluator may disagree on whether a given implementation is "complete"
RELIABILITY_PROMPT = (
    "Write a Python function called `flatten(lst)` that takes a list which may "
    "contain nested lists to arbitrary depth, and returns a single flat list "
    "containing all non-list elements in their original order. "
    "For example: flatten([1, [2, [3, 4]], 5]) should return [1, 2, 3, 4, 5]. "
    "The function must handle empty lists, lists containing only nested lists, "
    "and lists containing non-list iterables like strings and tuples (which should "
    "NOT be flattened — only list elements are recursed into). "
    "Include at least 3 assert statements at the end of the file that verify "
    "the function works correctly on edge cases."
)

NUM_RUNS = 5
LOG_PATH = Path("logs/reliability_runs.json")


def extract_attempt_data(final_state: dict, run_number: int) -> dict:
    """
    Extract the key data from a final graph state into a loggable dict.
    """
    feedback_history = final_state.get("feedback_history", [])
    return {
        "run_number": run_number,
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "final_status": final_state.get("final_status"),
        "retry_count": final_state.get("retry_count", 0),
        "total_feedback_items": len(feedback_history),
        "feedback_history": feedback_history,
        "final_code": final_state.get("current_output", ""),
        "evaluator_ran": final_state.get("evaluator_ran", False),
        "evaluator_status": final_state.get("evaluator_status"),
        "evaluator_feedback": final_state.get("evaluator_feedback"),
        "syntax_valid": final_state.get("syntax_valid"),
        "generator_tokens_sent": final_state.get("generator_tokens_sent"),
    }


def run_one(graph, run_number: int) -> dict:
    """Execute one full graph run and return extracted data."""
    print(f"\n  Run {run_number}/{NUM_RUNS} — starting...")

    state = dict(initial_state(RELIABILITY_PROMPT))
    partial_state = dict(state)

    for chunk in graph.stream(state, stream_mode="updates"):
        for node_name, node_output in chunk.items():
            for k, v in node_output.items():
                if k == "feedback_history" and isinstance(v, list):
                    existing = partial_state.get("feedback_history", [])
                    partial_state["feedback_history"] = existing + v
                else:
                    partial_state[k] = v

    result = extract_attempt_data(partial_state, run_number)
    print(
        f"  Run {run_number}/{NUM_RUNS} -> "
        f"status={result['final_status']} | "
        f"retries={result['retry_count']} | "
        f"eval_status={result['evaluator_status']}"
    )
    return result


def main() -> None:
    print("=" * 72)
    print("Loopwright Reliability Test — 5 runs of the same tricky prompt")
    print("=" * 72)
    print(f"\nProvider: {settings.LLM_PROVIDER.value}")
    print(f"Model:    {settings.GENERATOR_MODEL}")
    print(f"Prompt:   {RELIABILITY_PROMPT[:80]}...")
    print()

    create_tables()
    graph = build_graph()

    results = []
    for i in range(1, NUM_RUNS + 1):
        try:
            run_data = run_one(graph, i)
            results.append(run_data)
        except Exception as exc:
            print(f"  [ERROR] Run {i} failed with exception: {exc}")
            results.append({
                "run_number": i,
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "error": str(exc),
                "final_status": "ERROR",
            })
        # Brief pause between runs to avoid rate limiting
        if i < NUM_RUNS:
            time.sleep(2)

    # Write log file
    LOG_PATH.parent.mkdir(exist_ok=True)
    log_payload = {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "prompt": RELIABILITY_PROMPT,
        "provider": settings.LLM_PROVIDER.value,
        "generator_model": settings.GENERATOR_MODEL,
        "evaluator_model": settings.EVALUATOR_MODEL,
        "max_retries": settings.MAX_RETRIES,
        "feedback_window": settings.FEEDBACK_WINDOW,
        "runs": results,
    }

    with LOG_PATH.open("w", encoding="utf-8") as f:
        json.dump(log_payload, f, indent=2)

    print(f"\n{'=' * 72}")
    print(f"Results written to: {LOG_PATH}")
    print()

    # Summary
    statuses = [r.get("final_status") for r in results]
    pass_count = statuses.count("PASS")
    best_effort_count = statuses.count("BEST_EFFORT")
    error_count = statuses.count("ERROR")

    print(f"Summary across {NUM_RUNS} runs:")
    print(f"  PASS:         {pass_count}")
    print(f"  BEST_EFFORT:  {best_effort_count}")
    print(f"  ERROR:        {error_count}")
    print()
    print("This variance is expected — see README §(f) for explanation.")


if __name__ == "__main__":
    main()
