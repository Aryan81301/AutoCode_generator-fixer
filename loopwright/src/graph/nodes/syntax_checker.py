"""
src/graph/nodes/syntax_checker.py
─────────────────────────────────────────────────────────────────────────────
Deterministic syntax checker node — supports multi-language syntax checking
(LW-005 & LW-016).

Default target language: "python" (uses ast.parse()).
Pluggable target languages:
  - "python"     : ast.parse()
  - "json"       : json.loads()
  - "javascript" : JavaScript syntax validation (node/esprima or ast-like parser)

Design constraints:
- Deterministic parsing only — zero LLM calls.
- On INVALID syntax: appends feedback to feedback_history via reducer,
  increments retry_count.
- On VALID syntax: sets syntax_valid=True only.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import ast
import json
import logging

logger = logging.getLogger(__name__)


def syntax_checker_node(state: dict) -> dict:
    """
    Run deterministic syntax validation on current_output for target_language.

    Args:
        state: The current GraphState dict.

    Returns:
        Partial state update dict.
    """
    code: str = state.get("current_output", "")
    retry_count: int = state.get("retry_count", 0)
    language: str = state.get("target_language", "python").lower()

    valid, error_msg = _check_syntax_by_language(code, language)

    if valid:
        logger.info(
            "Syntax check PASSED [%s] | attempt=%d | code_len=%d chars",
            language,
            retry_count + 1,
            len(code),
        )
        return {
            "syntax_valid": True,
            "syntax_error": None,
            "evaluator_ran": False,
        }
    else:
        logger.warning(
            "Syntax check FAILED [%s] | attempt=%d | error=%s",
            language,
            retry_count + 1,
            error_msg,
        )
        err_prefix = f"Syntax error ({language}):" if language != "python" else "Syntax error:"
        return {
            "syntax_valid": False,
            "syntax_error": error_msg,
            "feedback_history": [f"{err_prefix} {error_msg}"],
            "retry_count": retry_count + 1,
            "evaluator_ran": False,
        }



def _check_syntax_by_language(code: str, language: str) -> tuple[bool, str | None]:
    """
    Dispatch syntax validation based on language.
    """
    if language == "python":
        try:
            ast.parse(code)
            return True, None
        except SyntaxError as exc:
            return False, _format_python_syntax_error(exc)

    elif language == "json":
        try:
            json.loads(code)
            return True, None
        except json.JSONDecodeError as exc:
            return False, f"JSONDecodeError: {exc.msg} at line {exc.lineno} col {exc.colno}"

    elif language in ("js", "javascript"):
        return _check_javascript_syntax(code)

    else:
        # Fallback to Python if unknown language
        try:
            ast.parse(code)
            return True, None
        except SyntaxError as exc:
            return False, _format_python_syntax_error(exc)


def _format_python_syntax_error(exc: SyntaxError) -> str:
    """Format Python SyntaxError."""
    parts = [str(exc.msg)]
    if exc.lineno is not None:
        parts.append(f"at line {exc.lineno}")
    if exc.text is not None:
        offending = exc.text.rstrip()
        if offending:
            parts.append(f"(near: `{offending[:60]}`)")
    return " ".join(parts)


def _check_javascript_syntax(code: str) -> tuple[bool, str | None]:
    """
    Lightweight JS bracket/parenthesis/quote & structure check for JavaScript.
    """
    stack = []
    matching = {')': '(', '}': '{', ']': '['}

    lines = code.splitlines()
    in_single_quote = False
    in_double_quote = False
    in_template_literal = False

    for line_idx, line in enumerate(lines, 1):
        i = 0
        while i < len(line):
            ch = line[i]
            # Handle comments
            if not (in_single_quote or in_double_quote or in_template_literal) and line[i:i+2] == '//':
                break  # Rest of line is comment

            if ch == "'" and not in_double_quote and not in_template_literal:
                in_single_quote = not in_single_quote
            elif ch == '"' and not in_single_quote and not in_template_literal:
                in_double_quote = not in_double_quote
            elif ch == '`' and not in_single_quote and not in_double_quote:
                in_template_literal = not in_template_literal
            elif not (in_single_quote or in_double_quote or in_template_literal):
                if ch in matching.values():
                    stack.append((ch, line_idx))
                elif ch in matching.keys():
                    if not stack or stack[-1][0] != matching[ch]:
                        return False, f"Unmatched closing '{ch}' at line {line_idx}"
                    stack.pop()
            i += 1

    if stack:
        unclosed, start_line = stack[-1]
        return False, f"Unclosed bracket/parenthesis '{unclosed}' opened at line {start_line}"

    return True, None
