from __future__ import annotations

import os
from typing import Iterator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL = os.environ.get("BLOG_DATABASE_URL", "sqlite:///./blog.db")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, future=True, echo=False, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_session() -> Session:
    """Return a new SQLAlchemy session."""

    return SessionLocal()


def session_scope() -> Iterator[Session]:
    """Provide a transactional scope around a series of operations."""

    session = get_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """Create database tables if they do not exist."""

    from .models import Base

    Base.metadata.create_all(bind=engine)
    _ensure_mysql_longtext()


def _ensure_mysql_longtext() -> None:
    """Ensure MySQL uses LONGTEXT for the content column to avoid truncation.

    Existing deployments might have created the table before the dialect variant
    was added, leaving the column as ``TEXT``. Upgrading that column in place
    prevents ``DataError: (1406) Data too long for column 'content_html'`` when
    posts contain large HTML bodies or embedded images.
    """

    if engine.dialect.name != "mysql":
        return

    inspector = inspect(engine)
    for table in ("posts", "portfolio_materials"):
        try:
            columns = inspector.get_columns(table)
        except Exception:
            # Table does not exist yet; create_all will handle it on next run.
            continue

        for column in columns:
            if column.get("name") == "content_html":
                if column.get("type").__class__.__name__.lower() == "longtext":
                    break

                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table} MODIFY content_html LONGTEXT"))
                break


__all__ = ["DATABASE_URL", "engine", "get_session", "session_scope", "init_db"]
