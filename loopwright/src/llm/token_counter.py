"""
src/llm/token_counter.py
─────────────────────────────────────────────────────────────────────────────
Local token counting with tiktoken.

Neither NVIDIA's build.nvidia.com endpoint nor the native OpenAI API exposes a
dedicated pre-call token-counting endpoint.  We estimate locally before the
call using tiktoken, then reconcile against the usage object returned in the
actual response.

Encoding strategy
─────────────────
- OpenAI models (gpt-*): use the model's native tiktoken encoding.
- NVIDIA Nemotron and other non-native models: fall back to "cl100k_base"
  (GPT-4's encoding), which is a reasonable approximation.  Results are
  explicitly labelled as estimates in logs/UI to avoid false precision.

The reconciled value (from response.usage.prompt_tokens) is always the one
stored in the database — the pre-call estimate is only used for logging the
delta and for the initial display in the UI before the response arrives.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import tiktoken

logger = logging.getLogger(__name__)

# Fallback encoding used for models not natively supported by tiktoken
# (e.g. nvidia/nemotron-3-super-120b-a12b).
FALLBACK_ENCODING = "cl100k_base"

# Native OpenAI model prefix patterns that tiktoken supports directly.
_OPENAI_NATIVE_PREFIXES = ("gpt-4", "gpt-3.5", "text-embedding", "o1", "o3")


@dataclass
class TokenEstimate:
    """
    Holds both the pre-call estimate and the post-call actual count.
    The 'actual' field is None until reconcile() is called with the response.
    """
    estimated: int
    actual: Optional[int] = None
    encoding_used: str = FALLBACK_ENCODING

    @property
    def drift(self) -> Optional[int]:
        """Signed difference: actual − estimated (positive = underestimate)."""
        if self.actual is None:
            return None
        return self.actual - self.estimated

    def reconcile(self, actual_prompt_tokens: int) -> "TokenEstimate":
        """Return a new TokenEstimate with the actual count filled in."""
        return TokenEstimate(
            estimated=self.estimated,
            actual=actual_prompt_tokens,
            encoding_used=self.encoding_used,
        )


def _get_encoding(model: str) -> tuple[tiktoken.Encoding, str]:
    """
    Return the appropriate tiktoken encoding and its name for a given model.

    For native OpenAI models, use get_encoding_for_model().
    For all others (Nemotron, etc.) fall back to FALLBACK_ENCODING.
    """
    model_lower = model.lower()
    is_native = any(model_lower.startswith(p) for p in _OPENAI_NATIVE_PREFIXES)

    if is_native:
        try:
            enc = tiktoken.encoding_for_model(model)
            return enc, enc.name
        except KeyError:
            logger.warning(
                "tiktoken has no encoding for model '%s'; falling back to %s",
                model,
                FALLBACK_ENCODING,
            )

    enc = tiktoken.get_encoding(FALLBACK_ENCODING)
    return enc, FALLBACK_ENCODING


def count_tokens(messages: list[dict], model: str) -> TokenEstimate:
    """
    Estimate the token count for a list of Chat Completions messages.

    Follows the message-token formula from OpenAI's cookbook:
    each message costs 4 tokens for the role/structure overhead,
    plus the content token count.  This is an approximation — the actual
    count returned by the API (usage.prompt_tokens) may differ by a few tokens
    due to provider-side formatting.

    Args:
        messages: List of {"role": ..., "content": ...} dicts.
        model:    The model name, used to select the correct encoding.

    Returns:
        TokenEstimate with the pre-call estimate filled in; actual=None
        until reconcile() is called with the response usage object.
    """
    enc, encoding_name = _get_encoding(model)

    total = 0
    for message in messages:
        # Per-message overhead (role token + structure)
        total += 4
        for key, value in message.items():
            if isinstance(value, str):
                total += len(enc.encode(value))
    # Reply priming overhead
    total += 3

    estimate = TokenEstimate(estimated=total, encoding_used=encoding_name)

    if encoding_name == FALLBACK_ENCODING:
        logger.debug(
            "Token count for model '%s' is an ESTIMATE using fallback encoding '%s': %d tokens",
            model,
            FALLBACK_ENCODING,
            total,
        )
    else:
        logger.debug(
            "Token count for model '%s' (native encoding '%s'): %d tokens",
            model,
            encoding_name,
            total,
        )

    return estimate


def log_token_reconciliation(
    attempt_number: int,
    model: str,
    estimate: TokenEstimate,
) -> None:
    """
    Log the pre-call estimate vs actual usage side by side.
    Called after receiving the LLM response so the drift is visible.
    """
    if estimate.actual is not None:
        drift_str = f"{estimate.drift:+d}" if estimate.drift is not None else "N/A"
        logger.info(
            "Token reconciliation | attempt=%d | model=%s | encoding=%s | "
            "estimated=%d | actual=%d | drift=%s",
            attempt_number,
            model,
            estimate.encoding_used,
            estimate.estimated,
            estimate.actual,
            drift_str,
        )
    else:
        logger.info(
            "Token estimate (pre-call) | attempt=%d | model=%s | encoding=%s | "
            "estimated=%d",
            attempt_number,
            model,
            estimate.encoding_used,
            estimate.estimated,
        )
