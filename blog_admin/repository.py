from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import select

from .cache import CACHE_TTL, cache
from .db import get_session
from .models import PortfolioMaterial, Post
from .search import SearchEngine, SearchHit
from .utils import slugify, utc_now_iso


@dataclass
class PostListResult:
    items: List[Post]
    total: int


class PostService:
    def __init__(self, search_engine: SearchEngine | None = None) -> None:
        self.search_engine = search_engine or SearchEngine()
        self._ensure_index()

    def list_posts(
        self,
        page: int,
        page_size: int,
        q: str = "",
        tags: Optional[Sequence[str]] = None,
        slugs: Optional[Sequence[str]] = None,
    ) -> Tuple[List[Post], int]:
        offset = (page - 1) * page_size
        tags_clean = [t.strip().lower() for t in tags or [] if t and str(t).strip()]
        slugs_clean = [s.strip() for s in slugs or [] if s and str(s).strip()]

        cache_key = (
            f"posts:list:q={q}|tags={','.join(sorted(tags_clean))}|slugs={','.join(sorted(slugs_clean))}|page={page}|size={page_size}"
        )
        cached = cache.get(cache_key)
        if cached:
            return [self._hydrate_post(item) for item in cached.get("items", [])], int(cached.get("total", 0))

        hits = self._search_hits(q, tags_clean, slugs_clean)
        total = len(hits)
        page_hits = hits[offset : offset + page_size]
        page_slugs = [hit.slug for hit in page_hits]

        posts = self._posts_by_slugs(page_slugs)
        items = [posts[slug] for slug in page_slugs if slug in posts]

        cache.set(cache_key, {"items": [p.to_dict() for p in items], "total": total}, ttl=CACHE_TTL)
        return items, total

    def get_post_by_slug(self, slug: str) -> Optional[Post]:
        cache_key = f"posts:detail:{slug}"
        cached = cache.get(cache_key)
        if cached:
            return self._hydrate_post(cached)

        with get_session() as session:
            post = session.get(Post, slug)
            if post:
                cache.set(cache_key, post.to_dict(), ttl=CACHE_TTL)
            return post

    def create_post(
        self,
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
        self._invalidate_post_caches(slug)
        self.search_engine.upsert(post)
        return post

    def update_post(
        self,
        slug: str,
        *,
        new_slug: Optional[str] = None,
        title: Optional[str] = None,
        description: Optional[str] = None,
        content_html: Optional[str] = None,
        tags: Optional[List[str]] = None,
        created_at: Optional[str] = None,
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
            if created_at is not None:
                post.created_at = created_at

            post.updated_at = utc_now_iso()
            session.commit()
            session.refresh(post)
            updated_slug = post.slug

        self._invalidate_post_caches(slug)
        if new_slug and new_slug != slug:
            self._invalidate_post_caches(updated_slug)
            self.search_engine.remove(slug)
        self.search_engine.upsert(post)
        return post

    def delete_post(self, slug: str) -> bool:
        with get_session() as session:
            post = session.get(Post, slug)
            if not post:
                return False
            session.delete(post)
            session.commit()
        self._invalidate_post_caches(slug)
        self.search_engine.remove(slug)
        return True

    def ensure_unique_slug(self, base_slug: str, *, exclude_slug: Optional[str] = None) -> str:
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

    def rebuild_search_index(self) -> None:
        posts = self._all_posts()
        self.search_engine.rebuild(posts)

    def _ensure_index(self) -> None:
        if not self.search_engine:
            self.search_engine = SearchEngine()
        if not self.search_engine.has_documents:
            self.rebuild_search_index()

    def _search_hits(self, q: str, tags: Sequence[str], slugs: Sequence[str]) -> List[SearchHit]:
        self._ensure_index()
        return self.search_engine.search(q, tags=tags, slugs=slugs)

    def _all_posts(self) -> Iterable[Post]:
        with get_session() as session:
            return session.scalars(select(Post)).all()

    def _posts_by_slugs(self, slugs: List[str]) -> Dict[str, Post]:
        if not slugs:
            return {}
        with get_session() as session:
            posts = session.scalars(select(Post).where(Post.slug.in_(slugs))).all()
        return {p.slug: p for p in posts}

    def _hydrate_post(self, data: Dict[str, object]) -> Post:
        return Post(
            slug=str(data.get("slug", "")),
            title=str(data.get("title", "")),
            description=str(data.get("description", "")),
            content_html=str(data.get("content_html", "")),
            tags=list(data.get("tags") or []),
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
        )

    def _invalidate_post_caches(self, slug: str) -> None:
        cache.delete(f"posts:detail:{slug}")
        cache.invalidate_prefix("posts:list:")


post_service = PostService()


list_posts = post_service.list_posts
get_post_by_slug = post_service.get_post_by_slug
create_post = post_service.create_post
update_post = post_service.update_post
delete_post = post_service.delete_post
ensure_unique_slug = post_service.ensure_unique_slug
rebuild_search_index = post_service.rebuild_search_index


@dataclass
class PortfolioListResult:
    items: List[PortfolioMaterial]
    total: int


class PortfolioService:
    def list_materials(
        self,
        page: int,
        page_size: int,
        *,
        status: Optional[str] = None,
        industry: Optional[str] = None,
        technology: Optional[str] = None,
        solution: Optional[str] = None,
        service: Optional[str] = None,
    ) -> Tuple[List[PortfolioMaterial], int]:
        status_key = (status or "").lower()
        key_parts = [
            f"status={status_key}",
            f"industry={industry or ''}",
            f"technology={technology or ''}",
            f"solution={solution or ''}",
            f"service={service or ''}",
            f"page={page}",
            f"size={page_size}",
        ]
        cache_key = "portfolio:list:" + "|".join(key_parts)
        cached = cache.get(cache_key)
        if cached:
            cached_items = [self._hydrate_material(item) for item in cached.get("items", [])]
            return cached_items, int(cached.get("total", 0))

        with get_session() as session:
            materials = session.scalars(select(PortfolioMaterial)).all()

        filtered: List[PortfolioMaterial] = []
        for material in materials:
            if status_key and str(material.status or "").lower() != status_key:
                continue
            if industry and industry not in (material.industries or []):
                continue
            if technology and technology not in (material.technologies or []):
                continue
            if solution and solution not in (material.solutions or []):
                continue
            if service and service not in (material.services or []):
                continue
            filtered.append(material)

        filtered.sort(key=lambda m: (m.publish_date or "", m.updated_at or ""), reverse=True)

        total = len(filtered)
        offset = (page - 1) * page_size
        page_items = filtered[offset : offset + page_size]

        cache.set(
            cache_key,
            {"items": [m.to_dict() for m in page_items], "total": total},
            ttl=CACHE_TTL,
        )
        return page_items, total

    def get_material_by_slug(self, slug: str) -> Optional[PortfolioMaterial]:
        cache_key = f"portfolio:detail:{slug}"
        cached = cache.get(cache_key)
        if cached:
            return self._hydrate_material(cached)

        with get_session() as session:
            material = session.get(PortfolioMaterial, slug)
            if material:
                cache.set(cache_key, material.to_dict(), ttl=CACHE_TTL)
            return material

    def create_material(
        self,
        *,
        slug: str,
        title: str,
        description: str,
        content_html: str,
        image_path: Optional[str],
        image_alt: Optional[str],
        publish_date: str,
        status: str,
        industries: List[str],
        technologies: List[str],
        solutions: List[str],
        services: List[str],
        seo_title: Optional[str],
        seo_description: Optional[str],
        seo_keywords: Optional[str],
        seo_slug: str,
        seo_image_path: Optional[str],
        seo_image_alt: Optional[str],
    ) -> PortfolioMaterial:
        now = utc_now_iso()
        material = PortfolioMaterial(
            slug=slug,
            title=title,
            description=description,
            content_html=content_html,
            image_path=image_path,
            image_alt=image_alt,
            publish_date=publish_date,
            status=status,
            industries=industries,
            technologies=technologies,
            solutions=solutions,
            services=services,
            seo_title=seo_title,
            seo_description=seo_description,
            seo_keywords=seo_keywords,
            seo_slug=seo_slug,
            seo_image_path=seo_image_path,
            seo_image_alt=seo_image_alt,
            created_at=now,
            updated_at=now,
        )
        with get_session() as session:
            session.add(material)
            session.commit()
            session.refresh(material)
        self._invalidate_material_cache(slug)
        return material

    def update_material(
        self,
        slug: str,
        *,
        new_slug: Optional[str] = None,
        title: Optional[str] = None,
        description: Optional[str] = None,
        content_html: Optional[str] = None,
        image_path: Optional[str] = None,
        image_alt: Optional[str] = None,
        publish_date: Optional[str] = None,
        status: Optional[str] = None,
        industries: Optional[List[str]] = None,
        technologies: Optional[List[str]] = None,
        solutions: Optional[List[str]] = None,
        services: Optional[List[str]] = None,
        seo_title: Optional[str] = None,
        seo_description: Optional[str] = None,
        seo_keywords: Optional[str] = None,
        seo_slug: Optional[str] = None,
        seo_image_path: Optional[str] = None,
        seo_image_alt: Optional[str] = None,
    ) -> Optional[PortfolioMaterial]:
        with get_session() as session:
            material = session.get(PortfolioMaterial, slug)
            if not material:
                return None

            if new_slug and new_slug != material.slug:
                material.slug = new_slug
            if title is not None:
                material.title = title
            if description is not None:
                material.description = description
            if content_html is not None:
                material.content_html = content_html
            if image_path is not None:
                material.image_path = image_path
            if image_alt is not None:
                material.image_alt = image_alt
            if publish_date is not None:
                material.publish_date = publish_date
            if status is not None:
                material.status = status
            if industries is not None:
                material.industries = industries
            if technologies is not None:
                material.technologies = technologies
            if solutions is not None:
                material.solutions = solutions
            if services is not None:
                material.services = services
            if seo_title is not None:
                material.seo_title = seo_title
            if seo_description is not None:
                material.seo_description = seo_description
            if seo_keywords is not None:
                material.seo_keywords = seo_keywords
            if seo_slug is not None:
                material.seo_slug = seo_slug
            if seo_image_path is not None:
                material.seo_image_path = seo_image_path
            if seo_image_alt is not None:
                material.seo_image_alt = seo_image_alt

            material.updated_at = utc_now_iso()
            session.commit()
            session.refresh(material)
            updated_slug = material.slug

        self._invalidate_material_cache(slug)
        if new_slug and new_slug != slug:
            self._invalidate_material_cache(updated_slug)
        return material

    def delete_material(self, slug: str) -> bool:
        with get_session() as session:
            material = session.get(PortfolioMaterial, slug)
            if not material:
                return False
            session.delete(material)
            session.commit()
        self._invalidate_material_cache(slug)
        return True

    def ensure_unique_slug(self, base_slug: str, *, exclude_slug: Optional[str] = None) -> str:
        slug = slugify(base_slug)
        candidate = slug or f"portfolio-{int(utc_now_iso().replace('-', '').replace(':', '').replace('T', '').replace('+', '')[:12])}"
        i = 2
        with get_session() as session:
            while True:
                existing = session.get(PortfolioMaterial, candidate)
                if not existing or candidate == exclude_slug:
                    return candidate
                candidate = f"{slug}-{i}"
                i += 1

    def ensure_unique_seo_slug(self, seo_slug: str, *, exclude_slug: Optional[str] = None) -> str:
        slug = slugify(seo_slug)
        candidate = slug
        i = 2
        with get_session() as session:
            while True:
                existing = session.scalars(
                    select(PortfolioMaterial).where(PortfolioMaterial.seo_slug == candidate)
                ).first()
                if not existing or candidate == exclude_slug:
                    return candidate
                candidate = f"{slug}-{i}"
                i += 1

    def list_taxonomy(self, field: str) -> List[str]:
        with get_session() as session:
            materials = session.scalars(select(PortfolioMaterial)).all()
        values: List[str] = []
        for material in materials:
            values.extend(getattr(material, field, []) or [])
        uniq = sorted({v for v in values if v})
        return uniq

    def _hydrate_material(self, data: Dict[str, object]) -> PortfolioMaterial:
        return PortfolioMaterial(
            slug=str(data.get("slug", "")),
            title=str(data.get("title", "")),
            description=str(data.get("description", "")),
            content_html=str(data.get("content_html", "")),
            image_path=data.get("image"),
            image_alt=data.get("image_alt"),
            publish_date=str(data.get("publish_date", "")),
            status=str(data.get("status", "")),
            industries=list(data.get("industries") or []),
            technologies=list(data.get("technologies") or []),
            solutions=list(data.get("solutions") or []),
            services=list(data.get("services") or []),
            seo_title=data.get("seo_title"),
            seo_description=data.get("seo_description"),
            seo_keywords=data.get("seo_keywords"),
            seo_slug=str(data.get("seo_slug", "")),
            seo_image_path=data.get("seo_image"),
            seo_image_alt=data.get("seo_image_alt"),
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
        )

    def _invalidate_material_cache(self, slug: str) -> None:
        cache.delete(f"portfolio:detail:{slug}")
        cache.invalidate_prefix("portfolio:list:")


portfolio_service = PortfolioService()


list_portfolio_materials = portfolio_service.list_materials
get_portfolio_by_slug = portfolio_service.get_material_by_slug
create_portfolio_material = portfolio_service.create_material
update_portfolio_material = portfolio_service.update_material
delete_portfolio_material = portfolio_service.delete_material
ensure_unique_portfolio_slug = portfolio_service.ensure_unique_slug
ensure_unique_portfolio_seo_slug = portfolio_service.ensure_unique_seo_slug
list_portfolio_taxonomy = portfolio_service.list_taxonomy


__all__ = [
    "PostListResult",
    "PostService",
    "list_posts",
    "get_post_by_slug",
    "create_post",
    "update_post",
    "delete_post",
    "ensure_unique_slug",
    "rebuild_search_index",
    "post_service",
    "PortfolioListResult",
    "PortfolioService",
    "list_portfolio_materials",
    "get_portfolio_by_slug",
    "create_portfolio_material",
    "update_portfolio_material",
    "delete_portfolio_material",
    "ensure_unique_portfolio_slug",
    "ensure_unique_portfolio_seo_slug",
    "list_portfolio_taxonomy",
    "portfolio_service",
]
