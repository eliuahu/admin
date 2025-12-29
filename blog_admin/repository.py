from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from sqlalchemy import and_, cast, case, func, literal, or_, select, String

from .cache import cache, CACHE_TTL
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


def list_posts(
    page: int,
    page_size: int,
    q: str = "",
    tags: Optional[Sequence[str]] = None,
    slugs: Optional[Sequence[str]] = None,
) -> Tuple[List[Post], int]:
    offset = (page - 1) * page_size
    tags = [t.strip() for t in tags or [] if t and str(t).strip()]
    slugs = [s.strip() for s in slugs or [] if s and str(s).strip()]
    tokens = [t.lower() for t in q.replace(",", " ").split() if t.strip()]

    cache_key = (
        f"posts:list:q={q}|tags={','.join(sorted(tags))}|slugs={','.join(sorted(slugs))}|page={page}|size={page_size}"
    )
    cached = cache.get(cache_key)
    if cached:
        items = [_hydrate_post(item) for item in cached.get("items", [])]
        total = int(cached.get("total", 0))
        return items, total

    with get_session() as session:
        stmt = select(Post)
        filters = []
        score_expr = literal(0)

        if tokens:
            tag_json = func.lower(cast(Post.tags, String))
            base_fields = [
                func.lower(Post.title),
                func.lower(Post.slug),
                func.lower(Post.description),
                func.lower(Post.content_html),
            ]
            token_filters = []
            for token in tokens:
                like = f"%{token}%"
                token_filters.append(
                    or_(
                        *(field.like(like) for field in base_fields),
                        tag_json.like(f'%"{token}"%'),
                        tag_json.like(like),
                    )
                )
                score_expr = score_expr + case((func.lower(Post.title).like(like), 5), else_=0)
                score_expr = score_expr + case((tag_json.like(f'%"{token}"%'), 4), else_=0)
                score_expr = score_expr + case((func.lower(Post.description).like(like), 2), else_=0)
                score_expr = score_expr + case((func.lower(Post.content_html).like(like), 1), else_=0)
            filters.append(and_(*token_filters))
        if tags:
            filters.append(or_(*[Post.tags.contains(tag) for tag in tags]))
        if slugs:
            filters.append(Post.slug.in_(slugs))

        if filters:
            stmt = stmt.where(and_(*filters))
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = session.scalar(count_stmt) or 0
        stmt = stmt.order_by(score_expr.desc(), Post.updated_at.desc(), Post.created_at.desc()).offset(offset).limit(page_size)
        items = session.scalars(stmt).all()
        cache.set(
            cache_key,
            {"items": [p.to_dict() for p in items], "total": total},
            ttl=CACHE_TTL,
        )
    return items, total


def get_post_by_slug(slug: str) -> Optional[Post]:
    cache_key = f"posts:detail:{slug}"
    cached = cache.get(cache_key)
    if cached:
        return _hydrate_post(cached)

    with get_session() as session:
        post = session.get(Post, slug)
        if post:
            cache.set(cache_key, post.to_dict(), ttl=CACHE_TTL)
        return post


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
        _invalidate_post_caches(slug)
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
        _invalidate_post_caches(slug)
        if new_slug and new_slug != slug:
            _invalidate_post_caches(new_slug)
        return post


def delete_post(slug: str) -> bool:
    with get_session() as session:
        post = session.get(Post, slug)
        if not post:
            return False
        session.delete(post)
        session.commit()
        _invalidate_post_caches(slug)
        return True


def _hydrate_post(data: Dict[str, object]) -> Post:
    return Post(
        slug=str(data.get("slug", "")),
        title=str(data.get("title", "")),
        description=str(data.get("description", "")),
        content_html=str(data.get("content_html", "")),
        tags=list(data.get("tags") or []),
        created_at=str(data.get("created_at", "")),
        updated_at=str(data.get("updated_at", "")),
    )


def _invalidate_post_caches(slug: str) -> None:
    cache.delete(f"posts:detail:{slug}")
    cache.invalidate_prefix("posts:list:")


__all__ = [
    "list_posts",
    "get_post_by_slug",
    "create_post",
    "update_post",
    "delete_post",
    "ensure_unique_slug",
]
