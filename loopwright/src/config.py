"""
src/config.py
─────────────────────────────────────────────────────────────────────────────
Loopwright configuration — loaded once at import time via pydantic-settings.

Fail-fast design: any missing required value or malformed type raises a clear
ValidationError at startup (before any graph node runs), not mid-loop.

Every variable here must also appear in .env.example with a placeholder value.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import logging
import sys
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMProvider(str, Enum):
    NVIDIA = "nvidia"
    OPENAI = "openai"


class Settings(BaseSettings):
    """
    All Loopwright configuration, validated at import time.

    Required variables are those with no default value — pydantic-settings will
    raise a ValidationError immediately if they are absent or malformed, before
    any graph node is invoked.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",  # silently ignore unknown env vars — keeps .env flexible
    )

    # ── Provider selection ────────────────────────────────────────────────────
    LLM_PROVIDER: LLMProvider = LLMProvider.NVIDIA

    # ── NVIDIA credentials (required when LLM_PROVIDER=nvidia) ───────────────
    NVIDIA_API_KEY: Optional[str] = None
    NVIDIA_BASE_URL: str = "https://integrate.api.nvidia.com/v1"

    # ── OpenAI credentials (required when LLM_PROVIDER=openai) ───────────────
    OPENAI_API_KEY: Optional[str] = None

    # ── Model selection ───────────────────────────────────────────────────────
    GENERATOR_MODEL: str = "nvidia/nemotron-3-super-120b-a12b"
    EVALUATOR_MODEL: str = "nvidia/nemotron-3-super-120b-a12b"

    # ── Loop control ──────────────────────────────────────────────────────────
    MAX_RETRIES: int = 3
    FEEDBACK_WINDOW: int = 2

    # ── Database ──────────────────────────────────────────────────────────────
    DATABASE_URL: str = "sqlite:///./data/loopwright.db"

    # ── Optional / operational ────────────────────────────────────────────────
    LOG_LEVEL: str = "INFO"
    STREAMLIT_SERVER_PORT: int = 8501
    SYNTAX_CHECK_TIMEOUT_MS: int = 1000

    # ── Cross-field validation ────────────────────────────────────────────────

    @field_validator("MAX_RETRIES")
    @classmethod
    def max_retries_must_be_positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError(
                f"MAX_RETRIES must be a positive integer (got {v}). "
                "Check your .env file."
            )
        return v

    @field_validator("FEEDBACK_WINDOW")
    @classmethod
    def feedback_window_must_be_positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError(
                f"FEEDBACK_WINDOW must be a positive integer (got {v}). "
                "Check your .env file."
            )
        return v

    @model_validator(mode="after")
    def api_key_required_for_provider(self) -> "Settings":
        """
        Ensure the API key for the selected provider is present.
        Raises at startup so users see a clear message, not a 401 mid-loop.
        """
        if self.LLM_PROVIDER == LLMProvider.NVIDIA and not self.NVIDIA_API_KEY:
            raise ValueError(
                "LLM_PROVIDER is set to 'nvidia' but NVIDIA_API_KEY is missing. "
                "Set NVIDIA_API_KEY=nvapi-... in your .env file."
            )
        if self.LLM_PROVIDER == LLMProvider.OPENAI and not self.OPENAI_API_KEY:
            raise ValueError(
                "LLM_PROVIDER is set to 'openai' but OPENAI_API_KEY is missing. "
                "Set OPENAI_API_KEY=sk-... in your .env file."
            )
        return self

    def ensure_directories(self) -> None:
        """
        Create data/ and logs/ directories if they don't exist.
        Called once at startup so the app never fails on a missing path mid-run.
        """
        Path("data").mkdir(exist_ok=True)
        Path("logs").mkdir(exist_ok=True)

    def configure_logging(self) -> None:
        """Apply LOG_LEVEL to the root logger."""
        numeric_level = getattr(logging, self.LOG_LEVEL.upper(), logging.INFO)
        logging.basicConfig(
            level=numeric_level,
            format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
            stream=sys.stdout,
        )


def _load_settings() -> Settings:
    """
    Load and validate settings, then configure the runtime environment.
    Exits with a clear error message (not a raw traceback) if validation fails.
    """
    try:
        s = Settings()
    except Exception as exc:
        # Strip pydantic's internal noise — surface only the user-facing message.
        print(
            "\n❌  Loopwright startup error — invalid configuration:\n",
            file=sys.stderr,
        )
        # pydantic ValidationError formats nicely via str()
        print(str(exc), file=sys.stderr)
        print(
            "\n   Check your .env file against .env.example for required values.\n",
            file=sys.stderr,
        )
        sys.exit(1)

    s.ensure_directories()
    s.configure_logging()
    return s


# ── Module-level singleton — import this everywhere ───────────────────────────
settings: Settings = _load_settings()
