"""
src/llm/client.py
─────────────────────────────────────────────────────────────────────────────
Provider-agnostic LLM client wrapper.

Exposes a single `generate(messages, model) -> LLMResponse` function that
routes to either NVIDIA's OpenAI-compatible endpoint or native OpenAI, driven
entirely by `settings.LLM_PROVIDER`.  Switching providers requires ONLY a
change to the LLM_PROVIDER env var — zero code changes elsewhere.

Both providers use the `openai` SDK.  NVIDIA's build.nvidia.com endpoint is
OpenAI-compatible, so the only difference is the `base_url` and `api_key`.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import openai

from src.config import LLMProvider, settings
from src.llm.token_counter import TokenEstimate, count_tokens, log_token_reconciliation

logger = logging.getLogger(__name__)


@dataclass
class LLMResponse:
    """
    Structured return value from generate().

    Bundles the text content with token accounting so callers can log/persist
    both in one step without making additional calls.
    """
    content: str
    token_estimate: TokenEstimate      # Pre-call estimate
    prompt_tokens_actual: int          # From response.usage.prompt_tokens
    completion_tokens_actual: int      # From response.usage.completion_tokens
    model: str


def _make_client() -> openai.OpenAI:
    """
    Construct an OpenAI SDK client pointed at the correct provider endpoint.

    NVIDIA:  base_url → NVIDIA_BASE_URL, api_key → NVIDIA_API_KEY
    OpenAI:  base_url → default (api.openai.com), api_key → OPENAI_API_KEY

    This function is called lazily so tests can mock settings before the client
    is constructed.
    """
    if settings.LLM_PROVIDER == LLMProvider.NVIDIA:
        logger.debug(
            "Using NVIDIA provider: base_url=%s", settings.NVIDIA_BASE_URL
        )
        return openai.OpenAI(
            base_url=settings.NVIDIA_BASE_URL,
            api_key=settings.NVIDIA_API_KEY,
        )
    else:
        logger.debug("Using OpenAI provider (native endpoint)")
        return openai.OpenAI(api_key=settings.OPENAI_API_KEY)


def generate(
    messages: list[dict],
    model: str,
    attempt_number: int = 0,
    max_tokens: int = 2048,
) -> LLMResponse:
    """
    Send a Chat Completions request to the configured provider.

    Args:
        messages:        List of {"role": ..., "content": ...} dicts.
        model:           The model name (GENERATOR_MODEL or EVALUATOR_MODEL).
        attempt_number:  Current attempt number — used only for logging.
        max_tokens:      Maximum tokens to generate in the response.

    Returns:
        LLMResponse with content, token estimates, and actual usage counts.

    Raises:
        openai.OpenAIError on API failures — callers should handle or let
        bubble up to the CLI/UI for user-facing error display.
    """
    # Pre-call token estimate
    token_estimate = count_tokens(messages, model)

    logger.info(
        "LLM call | provider=%s | model=%s | attempt=%d | estimated_tokens=%d",
        settings.LLM_PROVIDER.value,
        model,
        attempt_number,
        token_estimate.estimated,
    )

    client = _make_client()

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=max_tokens,
    )

    content = response.choices[0].message.content or ""

    # Reconcile estimate against actual usage
    prompt_tokens_actual = response.usage.prompt_tokens if response.usage else 0
    completion_tokens_actual = response.usage.completion_tokens if response.usage else 0

    reconciled_estimate = token_estimate.reconcile(prompt_tokens_actual)
    log_token_reconciliation(attempt_number, model, reconciled_estimate)

    logger.info(
        "LLM response | attempt=%d | prompt_tokens=%d | completion_tokens=%d",
        attempt_number,
        prompt_tokens_actual,
        completion_tokens_actual,
    )

    return LLMResponse(
        content=content,
        token_estimate=reconciled_estimate,
        prompt_tokens_actual=prompt_tokens_actual,
        completion_tokens_actual=completion_tokens_actual,
        model=model,
    )
