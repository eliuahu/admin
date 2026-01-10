"""Migrate blog data from a source DB to a PostgreSQL target."""

from __future__ import annotations

import os
from typing import Iterable, Type

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from blog_admin.models import Base, PortfolioMaterial, Post


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is required")
    return value


def _iter_records(session: Session, model: Type[Base]) -> Iterable[dict]:
    columns = [column.name for column in model.__table__.columns]
    for row in session.execute(select(model)).scalars():
        yield {column: getattr(row, column) for column in columns}


def _upsert_records(session: Session, model: Type[Base], records: Iterable[dict]) -> int:
    count = 0
    for record in records:
        session.merge(model(**record))
        count += 1
    session.commit()
    return count


def main() -> None:
    source_url = _require_env("SOURCE_DATABASE_URL")
    target_url = _require_env("TARGET_DATABASE_URL")

    source_engine = create_engine(source_url, future=True)
    target_engine = create_engine(target_url, future=True)

    with Session(source_engine) as source_session, Session(target_engine) as target_session:
        posts_count = _upsert_records(target_session, Post, _iter_records(source_session, Post))
        materials_count = _upsert_records(
            target_session,
            PortfolioMaterial,
            _iter_records(source_session, PortfolioMaterial),
        )

    print(f"Migrated posts: {posts_count}")
    print(f"Migrated portfolio materials: {materials_count}")


if __name__ == "__main__":
    main()
