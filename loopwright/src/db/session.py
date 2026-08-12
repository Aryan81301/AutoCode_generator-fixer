"""
src/db/session.py
─────────────────────────────────────────────────────────────────────────────
SQLAlchemy engine and session factory for Loopwright.

DATABASE_URL from config drives the connection — SQLite by default, but
swapping to PostgreSQL only requires changing DATABASE_URL in .env.

create_tables() creates all tables if they don't exist (used by Alembic
head-check and by tests that need a clean in-memory DB).
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from src.config import settings
from src.db.models import Base

logger = logging.getLogger(__name__)


def _build_engine(database_url: str) -> Engine:
    """
    Create the SQLAlchemy engine.

    For SQLite, enforce WAL journal mode and foreign key support
    (both are off by default in SQLite — needed for cascade deletes).
    """
    kwargs: dict = {}
    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}

    engine = create_engine(database_url, **kwargs)

    if database_url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def set_sqlite_pragmas(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    logger.debug("Database engine created: %s", database_url)
    return engine


# Module-level engine and session factory
engine: Engine = _build_engine(settings.DATABASE_URL)
SessionLocal: sessionmaker[Session] = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


def create_tables() -> None:
    """
    Create all ORM-defined tables if they don't already exist.

    In production use, Alembic migrations manage schema changes.
    This function is useful for tests (in-memory SQLite) and for
    first-run table creation before Alembic is fully bootstrapped.
    """
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables ensured (create_all)")


@contextmanager
def get_session() -> Generator[Session, None, None]:
    """
    Context manager that yields a database session and handles
    commit/rollback/close automatically.

    Usage:
        with get_session() as session:
            session.add(some_model)
    """
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
