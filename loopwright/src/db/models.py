"""
src/db/models.py
─────────────────────────────────────────────────────────────────────────────
SQLAlchemy ORM models for Loopwright's local audit database.

Schema exactly follows the architecture doc §4.  Field names are stable — any
change here requires an Alembic migration.

Tables:
    runs     — one row per end-to-end graph invocation
    attempts — one row per Generator→Checker(→Evaluator) cycle within a run

Cascade: deleting a run deletes all its attempts.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Run(Base):
    """
    One row per end-to-end graph invocation.

    final_status is always "PASS" or "BEST_EFFORT" — never left as None
    after the graph completes.  The CLI and UI read this field to determine
    how to label the output.
    """

    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    generator_model: Mapped[str] = mapped_column(String(256), nullable=False)
    evaluator_model: Mapped[str] = mapped_column(String(256), nullable=False)

    # "PASS" | "BEST_EFFORT" — never silently set to PASS if it wasn't
    final_status: Mapped[str] = mapped_column(String(32), nullable=False)

    total_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    final_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Relationship — deleting a Run cascades to delete all its Attempts
    attempts: Mapped[list["Attempt"]] = relationship(
        "Attempt",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="Attempt.attempt_number",
    )

    def __repr__(self) -> str:
        return (
            f"<Run id={self.id} status={self.final_status} "
            f"attempts={self.total_attempts}>"
        )


class Attempt(Base):
    """
    One row per Generator→Checker(→Evaluator) cycle within a run.

    feedback_window_sent stores the exact list that was sent to the Generator
    (the [-FEEDBACK_WINDOW:] slice), serialized as JSON — this is the field
    that makes the filtering claim auditable without trusting any code assertion.

    evaluator_ran=False means the syntax check short-circuited — the evaluator
    node never ran, so no LLM judge tokens were spent on this attempt.
    """

    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)

    # JSON array of the exact feedback strings sent to the Generator this attempt
    feedback_window_sent: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    generated_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    syntax_valid: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    syntax_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # False if syntax check short-circuited — proves "no wasted LLM tokens"
    evaluator_ran: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    evaluator_status: Mapped[Optional[str]] = mapped_column(
        String(16), nullable=True
    )  # "PASS" | "FAIL" | None
    evaluator_feedback: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Real token count from response.usage.prompt_tokens
    generator_tokens_sent: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


    run: Mapped["Run"] = relationship("Run", back_populates="attempts")

    # ── Helpers ───────────────────────────────────────────────────────────────

    @property
    def feedback_window_list(self) -> list[str]:
        """Deserialize feedback_window_sent JSON back to a list."""
        if not self.feedback_window_sent:
            return []
        try:
            return json.loads(self.feedback_window_sent)
        except (json.JSONDecodeError, TypeError):
            return []

    @feedback_window_list.setter
    def feedback_window_list(self, value: list[str]) -> None:
        """Serialize a list to JSON for storage."""
        self.feedback_window_sent = json.dumps(value)

    def __repr__(self) -> str:
        return (
            f"<Attempt id={self.id} run_id={self.run_id} "
            f"attempt={self.attempt_number} syntax={self.syntax_valid} "
            f"eval_ran={self.evaluator_ran} status={self.evaluator_status}>"
        )
