"""
src/llm/prompts.py
─────────────────────────────────────────────────────────────────────────────
Prompt templates for the Generator and Evaluator nodes.

Design principle: all LLM-facing text lives here, nowhere else.
Nodes import these constants and fill in the variable slots — no f-strings
scattered across node files.
─────────────────────────────────────────────────────────────────────────────
"""

# ─── Generator ────────────────────────────────────────────────────────────────

GENERATOR_SYSTEM_PROMPT = """\
You are an expert Python developer. Your task is to write a complete, correct,
and well-structured Python script that fulfills the user's request.

Requirements:
- Output ONLY valid Python code — no explanations, no markdown fences, no prose.
- The script must be syntactically correct and ready to run.
- Always ensure all docstrings and string literals (e.g. triple quotes \"\"\"...) are properly closed with matching quotes.

- If this is a retry attempt, carefully incorporate the feedback provided below
  to fix the specific issues identified in previous attempts.
- Write clean, idiomatic Python with meaningful variable names and comments where
  helpful for clarity.
"""


GENERATOR_USER_TEMPLATE = """\
Write a Python script that does the following:

{prompt}

{feedback_section}
"""

FEEDBACK_SECTION_TEMPLATE = """\
--- Previous attempt feedback (address ALL of these issues) ---
{feedback_items}
--- End of feedback ---

Produce an improved script that fixes every issue listed above.\
"""


def build_generator_messages(prompt: str, feedback_window: list[str]) -> list[dict]:
    """
    Build the messages list for a Generator call.

    Args:
        prompt:          The original user prompt.
        feedback_window: The last FEEDBACK_WINDOW items from feedback_history.
                         Must already be sliced by the caller — this function
                         does not trim or filter.

    Returns:
        A list of message dicts compatible with the OpenAI Chat Completions API.
    """
    if feedback_window:
        numbered = "\n".join(
            f"{i + 1}. {item}" for i, item in enumerate(feedback_window)
        )
        feedback_section = FEEDBACK_SECTION_TEMPLATE.format(feedback_items=numbered)
    else:
        feedback_section = ""

    user_content = GENERATOR_USER_TEMPLATE.format(
        prompt=prompt,
        feedback_section=feedback_section,
    ).strip()

    return [
        {"role": "system", "content": GENERATOR_SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


# ─── Evaluator ────────────────────────────────────────────────────────────────

EVALUATOR_SYSTEM_PROMPT = """\
You are a strict Python code reviewer. Your task is to evaluate whether the
provided Python script correctly and completely fulfills the given requirement.

You MUST respond with a JSON object in EXACTLY this format — no other text:
{"status": "PASS", "feedback": "Brief explanation of why it passes."}
or
{"status": "FAIL", "feedback": "Specific, actionable description of what is wrong."}

Rules:
- "status" must be exactly "PASS" or "FAIL" (uppercase, no variations).
- "feedback" must be a single string with no newlines inside it.
- Do NOT add any text outside the JSON object.
- PASS only if the code is syntactically correct AND logically correct AND
  fully addresses the requirement with no critical bugs.
- FAIL if the code has logic errors, missing edge cases, incorrect behavior,
  or does not fully address the requirement.
"""

EVALUATOR_USER_TEMPLATE = """\
Original requirement:
{prompt}

Python script to evaluate:
```python
{code}
```

Respond with the JSON verdict only.
"""


def build_evaluator_messages(prompt: str, code: str) -> list[dict]:
    """
    Build the messages list for an Evaluator call.

    Args:
        prompt: The original user prompt.
        code:   The generated Python script to be evaluated.

    Returns:
        A list of message dicts compatible with the OpenAI Chat Completions API.
    """
    user_content = EVALUATOR_USER_TEMPLATE.format(prompt=prompt, code=code)
    return [
        {"role": "system", "content": EVALUATOR_SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]
