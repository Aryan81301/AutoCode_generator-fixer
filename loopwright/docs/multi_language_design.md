# Multi-Language Syntax Checker Design (LW-016)

## Overview
Loopwright provides language-aware deterministic syntax checking before invoking the LLM Evaluator judge.

## Architecture & Dispatch Pattern
1. `GraphState` carries a `target_language` field (defaults to `"python"`).
2. The `syntax_checker_node` routes code validation through language-specific handlers:
   - **Python**: Uses Python's native `ast.parse()`.
   - **JSON**: Uses `json.loads()` for strict structure validation.
   - **JavaScript**: Uses a structural bracket/string-literal scanner (`_check_javascript_syntax`).
3. Short-circuit behavior is preserved across all languages: invalid syntax immediately appends feedback and increments retry count without calling the LLM judge.
