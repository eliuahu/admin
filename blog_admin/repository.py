from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

from sqlalchemy import select

from .cache import cache, CACHE_TTL
from .db import get_session
from .models import Post
from .utils import slugify, strip_tags_keep_text, utc_now_iso


EN_KEYS = "qwertyuiop[]asdfghjkl;'zxcvbnm,."
RU_KEYS = "йцукенгшщзхъфывапролджэячсмитьбю"
EN_TO_RU = str.maketrans(EN_KEYS, RU_KEYS)
RU_TO_EN = str.maketrans(RU_KEYS, EN_KEYS)


@dataclass
class SearchDocument:
    slug: str
    title_tokens: Set[str]
    tag_tokens: Set[str]
    content_tokens: Set[str]
    slug_tokens: Set[str]
    combined_text: str
    tags: Set[str]
    updated_at: str
    created_at: str


_SEARCH_INDEX: Dict[str, SearchDocument] = {}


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


def _swap_layout(token: str) -> str:
    swapped = token.translate(EN_TO_RU)
    if swapped != token:
        return swapped
    return token.translate(RU_TO_EN)


def _tokenize(text: str) -> List[str]:
    cleaned = "".join(ch if ch.isalnum() else " " for ch in text.lower())
    return [t for t in cleaned.split() if t]


def _expand_tokens(raw_tokens: Sequence[str]) -> List[str]:
    expanded: List[str] = []
    for token in raw_tokens:
        expanded.append(token)
        swapped = _swap_layout(token)
        if swapped and swapped != token:
            expanded.append(swapped)
    return list(dict.fromkeys(expanded))


def _build_search_document(post: Post) -> SearchDocument:
    title_tokens = set(_tokenize(post.title))
    tag_tokens = set()
    for tag in post.tags or []:
        tag_tokens.update(_tokenize(str(tag)))
    content_text = strip_tags_keep_text(post.content_html)
    content_tokens = set(_tokenize(" ".join([post.description, content_text])))
    slug_tokens = set(_tokenize(post.slug))

    combined_text = " ".join([post.title, post.slug, post.description, content_text, " ".join(post.tags or [])]).lower()

    return SearchDocument(
        slug=post.slug,
        title_tokens=set(_expand_tokens(title_tokens)),
        tag_tokens=set(_expand_tokens(tag_tokens)),
        content_tokens=set(_expand_tokens(content_tokens)),
        slug_tokens=set(_expand_tokens(slug_tokens)),
        combined_text=combined_text,
        tags={str(t).lower() for t in post.tags or []},
        updated_at=post.updated_at,
        created_at=post.created_at,
    )


def rebuild_search_index() -> None:
    global _SEARCH_INDEX
    with get_session() as session:
        posts = session.scalars(select(Post)).all()
    _SEARCH_INDEX = {post.slug: _build_search_document(post) for post in posts}


def list_posts(
    page: int,
    page_size: int,
    q: str = "",
    tags: Optional[Sequence[str]] = None,
    slugs: Optional[Sequence[str]] = None,
) -> Tuple[List[Post], int]:
    offset = (page - 1) * page_size
    tags = [t.strip().lower() for t in tags or [] if t and str(t).strip()]
    slugs = [s.strip() for s in slugs or [] if s and str(s).strip()]
    raw_tokens = [t.lower() for t in q.replace(",", " ").split() if t.strip()]
    tokens = _expand_tokens(raw_tokens)

    cache_key = (
        f"posts:list:q={q}|tags={','.join(sorted(tags))}|slugs={','.join(sorted(slugs))}|page={page}|size={page_size}"
    )
    cached = cache.get(cache_key)
    if cached:
        items = [_hydrate_post(item) for item in cached.get("items", [])]
        total = int(cached.get("total", 0))
        return items, total

    if not _SEARCH_INDEX:
        rebuild_search_index()

    tag_set = set(tags)
    filtered: List[Tuple[str, int, str, str]] = []

    for doc in _SEARCH_INDEX.values():
        if slugs and doc.slug not in slugs:
            continue
        if tag_set and not (doc.tags & tag_set):
            continue

        score = 0
        if tokens:
            for token in tokens:
                if token in doc.title_tokens:
                    score += 8
                if token in doc.tag_tokens:
                    score += 7
                if token in doc.slug_tokens:
                    score += 5
                if token in doc.content_tokens:
                    score += 4
                if token in doc.combined_text:
                    score += 1
        filtered.append((doc.slug, score, doc.updated_at, doc.created_at))

    filtered.sort(key=lambda item: (item[1], item[2], item[3]), reverse=True)

    total = len(filtered)
    page_slugs = [slug for slug, _, _, _ in filtered[offset : offset + page_size]]

    with get_session() as session:
        posts = session.scalars(select(Post).where(Post.slug.in_(page_slugs))).all()

    post_map = {p.slug: p for p in posts}
    items = [post_map[s] for s in page_slugs if s in post_map]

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
        updated_slug = post.slug

    _invalidate_post_caches(slug)
    if new_slug and new_slug != slug:
        _invalidate_post_caches(updated_slug)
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
    rebuild_search_index()


rebuild_search_index()


__all__ = [
    "list_posts",
    "get_post_by_slug",
    "create_post",
    "update_post",
    "delete_post",
    "ensure_unique_slug",
    "rebuild_search_index",
]
