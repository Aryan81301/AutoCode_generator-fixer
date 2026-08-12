"""
src/main.py
─────────────────────────────────────────────────────────────────────────────
Loopwright — Headless CLI entrypoint.

Usage:
    python -m src.main "Write a function that returns the nth Fibonacci number"

Options:
    --max-retries N      Override MAX_RETRIES for this run only (LW-015)
    --feedback-window N  Override FEEDBACK_WINDOW for this run only (LW-015)

The CLI runs the full LangGraph graph end-to-end and prints attempt-by-attempt
progress.  Final output is clearly labeled PASS or BEST EFFORT.

Exit codes:
    0 — run completed (either PASS or BEST_EFFORT — both are valid outcomes)
    1 — startup error (bad config) or unhandled exception
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import argparse
import io
import sys
import textwrap

# Force UTF-8 on Windows terminals that default to cp1252
if hasattr(sys.stdout, 'buffer') and sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# config.py must be imported first — it does fail-fast validation and sets up
# logging before any graph code runs.
from src.config import settings
from src.db.session import create_tables
from src.graph.build_graph import build_graph
from src.graph.state import initial_state
from src.logging.run_logger import log_full_run_from_state


# ── ANSI color codes (used when stdout is a TTY) ─────────────────────────────
def _supports_color() -> bool:
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


def _green(s: str) -> str:
    return f"\033[92m{s}\033[0m" if _supports_color() else s


def _yellow(s: str) -> str:
    return f"\033[93m{s}\033[0m" if _supports_color() else s


def _cyan(s: str) -> str:
    return f"\033[96m{s}\033[0m" if _supports_color() else s


def _red(s: str) -> str:
    return f"\033[91m{s}\033[0m" if _supports_color() else s


def _dim(s: str) -> str:
    return f"\033[2m{s}\033[0m" if _supports_color() else s


def _bold(s: str) -> str:
    return f"\033[1m{s}\033[0m" if _supports_color() else s


# ── Progress printing ─────────────────────────────────────────────────────────

def print_separator(char: str = "─", width: int = 72) -> None:
    print(_dim(char * width))


def print_attempt_header(attempt_num: int, max_retries: int) -> None:
    print()
    print_separator()
    print(_bold(_cyan(f"  Attempt {attempt_num} of {max_retries}")))
    print_separator()


def print_code_block(code: str, max_lines: int = 30) -> None:
    lines = code.splitlines()
    if len(lines) > max_lines:
        shown = lines[:max_lines]
        print("\n".join(f"  {line}" for line in shown))
        print(_dim(f"  ... ({len(lines) - max_lines} more lines)"))
    else:
        print("\n".join(f"  {line}" for line in lines))


def print_graph_progress(state: dict, attempt_number: int) -> None:
    """
    Print the progress of a single attempt based on the current graph state.
    Called after the graph completes each attempt.
    """
    print_attempt_header(attempt_number, settings.MAX_RETRIES)

    # Generated code
    code = state.get("current_output", "")
    if code:
        print(_dim("  Generated code:"))
        print_code_block(code)
    else:
        print(_red("  No code generated this attempt."))

    print()

    # Syntax check result
    syntax_valid = state.get("syntax_valid")
    syntax_error = state.get("syntax_error")
    if syntax_valid is True:
        print(f"  Syntax check:   {_green('✓ VALID')}")
    elif syntax_valid is False:
        print(f"  Syntax check:   {_red('✗ INVALID')} — {syntax_error}")
    else:
        print(f"  Syntax check:   {_dim('(not run)')}")

    # Evaluator result
    eval_ran = state.get("evaluator_ran", False)
    eval_status = state.get("evaluator_status")
    eval_feedback = state.get("evaluator_feedback")

    if eval_ran:
        if eval_status == "PASS":
            print(f"  Evaluator:      {_green('✓ PASS')}")
        else:
            print(f"  Evaluator:      {_red('✗ FAIL')}")
        if eval_feedback:
            feedback_wrapped = textwrap.fill(
                eval_feedback,
                width=68,
                initial_indent="               ",
                subsequent_indent="               ",
            )
            print(f"  Feedback:       {eval_feedback[:200]}")
    else:
        if syntax_valid is False:
            print(f"  Evaluator:      {_dim('skipped — syntax error short-circuited')}")
        else:
            print(f"  Evaluator:      {_dim('(not run)')}")

    # Token count
    tokens = state.get("generator_tokens_sent")
    if tokens is not None:
        print(f"  Tokens sent:    {tokens:,}")


def run_cli(prompt: str) -> int:
    """
    Run the full Loopwright graph for the given prompt.

    Returns the exit code (0 for both PASS and BEST_EFFORT).
    """
    # Ensure database tables exist
    create_tables()

    print()
    print(_bold("🔄  Loopwright — Self-Correcting Code Agent"))
    print(_dim(f"    Provider: {settings.LLM_PROVIDER.value} | "
               f"Model: {settings.GENERATOR_MODEL} | "
               f"Max retries: {settings.MAX_RETRIES}"))
    print()
    print(_bold("Prompt:"))
    print(textwrap.fill(f"  {prompt}", width=72))
    print()

    # Build and invoke the graph
    graph = build_graph()
    state = initial_state(prompt)

    # Track attempt-by-attempt state via streaming
    # For the headless CLI, we use invoke() and parse final state.
    # The UI (LW-013) will use stream() for live updates.
    attempt_states: list[dict] = []

    # Use stream to capture intermediate states
    final_state = None
    attempt_num = 0
    last_code = None

    for chunk in graph.stream(state, stream_mode="updates"):
        for node_name, node_output in chunk.items():
            if node_name == "generator":
                attempt_num += 1
                last_code = node_output.get("current_output", "")

            if node_name in ("syntax_checker", "evaluator", "finalize_pass", "finalize_best_effort"):
                # Merge this node's output into a running state snapshot
                pass  # We'll read final state below

    # Re-invoke to get final state (stream consumed above for progress)
    # Since streaming consumed the graph, re-run cleanly
    attempt_num = 0
    partial_state = dict(initial_state(prompt))

    for chunk in graph.stream(dict(initial_state(prompt)), stream_mode="updates"):
        for node_name, node_output in chunk.items():
            # Merge node output into partial state
            for k, v in node_output.items():
                if k == "feedback_history" and isinstance(v, list):
                    existing = partial_state.get("feedback_history", [])
                    partial_state["feedback_history"] = existing + v
                else:
                    partial_state[k] = v

            if node_name == "generator":
                attempt_num += 1

            # After each full attempt cycle (evaluator or syntax fail → gen again)
            if node_name in ("syntax_checker",):
                if partial_state.get("syntax_valid") is False:
                    print_graph_progress(partial_state, attempt_num)

            if node_name == "evaluator":
                print_graph_progress(partial_state, attempt_num)

    final_state = partial_state

    # Handle case where we only had syntax errors (no evaluator ran at all)
    if attempt_num > 0 and not any(
        n in str(final_state.get("evaluator_ran", False)) for n in ["True"]
    ):
        # If evaluator never ran (all syntax failures), print last attempt
        if final_state.get("evaluator_ran") is False and final_state.get("syntax_valid") is False:
            print_graph_progress(final_state, attempt_num)

    # Print final verdict
    print()
    print_separator("═")
    final_status = final_state.get("final_status")

    if final_status == "PASS":
        print(_bold(_green(f"  ✅  PASSED EVALUATION")))
        print(f"  The generated code passed the LLM evaluator's review.")
    else:
        retries = final_state.get("retry_count", settings.MAX_RETRIES)
        print(_bold(_yellow(f"  ⚠️   BEST EFFORT — did not pass after {retries} retries")))
        print(f"  The code was not evaluated as correct within the retry ceiling.")
        print(f"  This result is labeled BEST_EFFORT, not PASS.")

    print_separator("═")
    print()

    # Print the final code
    final_code = final_state.get("current_output", "")
    if final_code:
        print(_bold("Final generated code:"))
        print()
        print_code_block(final_code, max_lines=100)
        print()

    # Persist to database
    try:
        run_id = log_full_run_from_state(prompt, final_state)
        print(_dim(f"  Run persisted to database (run_id={run_id})"))
    except Exception as exc:
        print(_dim(f"  Warning: could not persist run to database: {exc}"))

    print()
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="loopwright",
        description=(
            "Loopwright — Self-Correcting Python Code Generation Agent.\n"
            "Generates Python code from a prompt and automatically self-corrects "
            "using a Generator → Syntax Checker → Evaluator loop."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "prompt",
        type=str,
        help="Natural language description of the Python script to generate.",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=None,
        help=(
            f"Override MAX_RETRIES for this run only "
            f"(default: {settings.MAX_RETRIES} from .env)."
        ),
    )
    parser.add_argument(
        "--feedback-window",
        type=int,
        default=None,
        help=(
            f"Override FEEDBACK_WINDOW for this run only "
            f"(default: {settings.FEEDBACK_WINDOW} from .env)."
        ),
    )

    args = parser.parse_args()

    # Apply per-run overrides (LW-015 groundwork)
    if args.max_retries is not None:
        if args.max_retries < 1:
            print(
                f"❌  Invalid --max-retries {args.max_retries}: must be >= 1",
                file=sys.stderr,
            )
            sys.exit(1)
        settings.MAX_RETRIES = args.max_retries

    if args.feedback_window is not None:
        if args.feedback_window < 1:
            print(
                f"❌  Invalid --feedback-window {args.feedback_window}: must be >= 1",
                file=sys.stderr,
            )
            sys.exit(1)
        settings.FEEDBACK_WINDOW = args.feedback_window

    exit_code = run_cli(args.prompt)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
