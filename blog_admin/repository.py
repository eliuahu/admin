from __future__ import annotations

from typing import List, Optional, Tuple

from sqlalchemy import cast, func, or_, select, String

from .db import get_session
from .models import Post
from .utils import slugify, utc_now_iso


def ensure_unique_slug(base_slug: str, *, exclude_slug: Optional[str] = None) -> str:
    """Generate a unique slug based on the database contents."""

    slug = slugify(base_slug)
    candidate = slug
    i = 2
    with get_session() as session:
        while True:
            existing = session.get(Post, candidate)
            if not existing or candidate == exclude_slug:
                return candidate
            candidate = f"{slug}-{i}"
            i += 1


def list_posts(page: int, page_size: int, q: str = "") -> Tuple[List[Post], int]:
    offset = (page - 1) * page_size
    pattern = f"%{q.lower()}%" if q else None

    with get_session() as session:
        stmt = select(Post)
        if pattern:
            stmt = stmt.where(
                or_(
                    func.lower(Post.title).like(pattern),
                    func.lower(Post.slug).like(pattern),
                    func.lower(Post.description).like(pattern),
                    func.lower(Post.content_html).like(pattern),
                    func.lower(cast(Post.tags, String)).like(pattern),
                )
            )
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = session.scalar(count_stmt) or 0
        stmt = stmt.order_by(Post.updated_at.desc(), Post.created_at.desc()).offset(offset).limit(page_size)
        items = session.scalars(stmt).all()
    return items, total


def get_post_by_slug(slug: str) -> Optional[Post]:
    with get_session() as session:
        return session.get(Post, slug)


def create_post(
    *,
    slug: str,
    title: str,
    description: str,
    content_html: str,
    tags: List[str],
    created_at: Optional[str] = None,
    updated_at: Optional[str] = None,
) -> Post:
    now = utc_now_iso()
    post = Post(
        slug=slug,
        title=title,
        description=description,
        content_html=content_html,
        tags=tags,
        created_at=created_at or now,
        updated_at=updated_at or now,
    )
    with get_session() as session:
        session.add(post)
        session.commit()
        session.refresh(post)
        return post


def update_post(
    slug: str,
    *,
    new_slug: Optional[str] = None,
    title: Optional[str] = None,
    description: Optional[str] = None,
    content_html: Optional[str] = None,
    tags: Optional[List[str]] = None,
) -> Optional[Post]:
    with get_session() as session:
        post = session.get(Post, slug)
        if not post:
            return None

        if new_slug and new_slug != post.slug:
            post.slug = new_slug
        if title is not None:
            post.title = title
        if description is not None:
            post.description = description
        if content_html is not None:
            post.content_html = content_html
        if tags is not None:
            post.tags = tags

        post.updated_at = utc_now_iso()
        session.commit()
        session.refresh(post)
        return post


def delete_post(slug: str) -> bool:
    with get_session() as session:
        post = session.get(Post, slug)
        if not post:
            return False
        session.delete(post)
        session.commit()
        return True


__all__ = [
    "list_posts",
    "get_post_by_slug",
    "create_post",
    "update_post",
    "delete_post",
    "ensure_unique_slug",
]
