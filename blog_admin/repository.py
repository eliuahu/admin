from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import func, select

from .cache import CACHE_TTL, cache
from .db import get_session
from .models import PortfolioMaterial, Post, Taxonomy

# ``Material`` is kept as a compatibility alias because some older code paths
# still reference the shorter name when rebuilding indexes during app startup.
Material = PortfolioMaterial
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


class PortfolioMaterialService:
    VALID_STATUSES = {"draft", "published", "archived"}

    def list_materials(self, page: int, page_size: int) -> Tuple[List[PortfolioMaterial], int]:
        offset = (page - 1) * page_size
        with get_session() as session:
            total = session.scalar(select(func.count()).select_from(PortfolioMaterial)) or 0
            materials = (
                session.query(PortfolioMaterial)
                .order_by(PortfolioMaterial.updated_at.desc())
                .offset(offset)
                .limit(page_size)
                .all()
            )
        return materials, int(total)

    def get_material_by_slug(self, slug: str) -> Optional[PortfolioMaterial]:
        with get_session() as session:
            return session.get(PortfolioMaterial, slug)

    def create_material(
        self,
        *,
        slug: str,
        title: str,
        summary: str,
        content_html: str,
        taxonomy_slugs: List[str],
        seo_title: str,
        seo_description: str,
        status: str,
        published_at: str,
    ) -> PortfolioMaterial:
        now = utc_now_iso()
        material = PortfolioMaterial(
            slug=slug,
            title=title,
            summary=summary,
            content_html=content_html,
            taxonomy_slugs=taxonomy_slugs,
            seo_title=seo_title,
            seo_description=seo_description,
            status=status,
            published_at=published_at,
            created_at=now,
            updated_at=now,
        )
        with get_session() as session:
            session.add(material)
            session.commit()
            session.refresh(material)
        return material

    def update_material(
        self,
        slug: str,
        *,
        new_slug: Optional[str] = None,
        title: Optional[str] = None,
        summary: Optional[str] = None,
        content_html: Optional[str] = None,
        taxonomy_slugs: Optional[List[str]] = None,
        seo_title: Optional[str] = None,
        seo_description: Optional[str] = None,
        status: Optional[str] = None,
        published_at: Optional[str] = None,
    ) -> Optional[PortfolioMaterial]:
        with get_session() as session:
            material = session.get(PortfolioMaterial, slug)
            if not material:
                return None

            if new_slug and new_slug != material.slug:
                material.slug = new_slug
            if title is not None:
                material.title = title
            if summary is not None:
                material.summary = summary
            if content_html is not None:
                material.content_html = content_html
            if taxonomy_slugs is not None:
                material.taxonomy_slugs = taxonomy_slugs
            if seo_title is not None:
                material.seo_title = seo_title
            if seo_description is not None:
                material.seo_description = seo_description
            if status is not None:
                material.status = status
            if published_at is not None:
                material.published_at = published_at

            material.updated_at = utc_now_iso()
            session.commit()
            session.refresh(material)
            return material

    def delete_material(self, slug: str) -> bool:
        with get_session() as session:
            material = session.get(PortfolioMaterial, slug)
            if not material:
                return False
            session.delete(material)
            session.commit()
            return True

    def ensure_unique_slug(self, base_slug: str, *, exclude_slug: Optional[str] = None) -> str:
        slug = slugify(base_slug)
        candidate = slug
        i = 2
        with get_session() as session:
            while True:
                existing = session.get(PortfolioMaterial, candidate)
                if not existing or candidate == exclude_slug:
                    return candidate
                candidate = f"{slug}-{i}"
                i += 1


class TaxonomyService:
    VALID_STATUSES = {"draft", "published", "archived"}

    def list_taxonomies(self) -> List[Taxonomy]:
        with get_session() as session:
            return session.query(Taxonomy).order_by(Taxonomy.name.asc()).all()

    def get_taxonomy(self, slug: str) -> Optional[Taxonomy]:
        with get_session() as session:
            return session.get(Taxonomy, slug)

    def create_taxonomy(
        self,
        *,
        slug: str,
        name: str,
        description: str,
        seo_title: str,
        seo_description: str,
        status: str,
    ) -> Taxonomy:
        now = utc_now_iso()
        taxonomy = Taxonomy(
            slug=slug,
            name=name,
            description=description,
            seo_title=seo_title,
            seo_description=seo_description,
            status=status,
            created_at=now,
            updated_at=now,
        )
        with get_session() as session:
            session.add(taxonomy)
            session.commit()
            session.refresh(taxonomy)
        return taxonomy

    def update_taxonomy(
        self,
        slug: str,
        *,
        new_slug: Optional[str] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        seo_title: Optional[str] = None,
        seo_description: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Optional[Taxonomy]:
        with get_session() as session:
            taxonomy = session.get(Taxonomy, slug)
            if not taxonomy:
                return None

            if new_slug and new_slug != taxonomy.slug:
                taxonomy.slug = new_slug
            if name is not None:
                taxonomy.name = name
            if description is not None:
                taxonomy.description = description
            if seo_title is not None:
                taxonomy.seo_title = seo_title
            if seo_description is not None:
                taxonomy.seo_description = seo_description
            if status is not None:
                taxonomy.status = status

            taxonomy.updated_at = utc_now_iso()
            session.commit()
            session.refresh(taxonomy)
            return taxonomy

    def delete_taxonomy(self, slug: str) -> bool:
        with get_session() as session:
            taxonomy = session.get(Taxonomy, slug)
            if not taxonomy:
                return False
            session.delete(taxonomy)
            session.commit()
            return True

    def ensure_unique_slug(self, base_slug: str, *, exclude_slug: Optional[str] = None) -> str:
        slug = slugify(base_slug)
        candidate = slug
        i = 2
        with get_session() as session:
            while True:
                existing = session.get(Taxonomy, candidate)
                if not existing or candidate == exclude_slug:
                    return candidate
                candidate = f"{slug}-{i}"
                i += 1


portfolio_material_service = PortfolioMaterialService()
taxonomy_service = TaxonomyService()


list_posts = post_service.list_posts
get_post_by_slug = post_service.get_post_by_slug
create_post = post_service.create_post
update_post = post_service.update_post
delete_post = post_service.delete_post
ensure_unique_slug = post_service.ensure_unique_slug
rebuild_search_index = post_service.rebuild_search_index

list_materials = portfolio_material_service.list_materials
get_material_by_slug = portfolio_material_service.get_material_by_slug
create_material = portfolio_material_service.create_material
update_material = portfolio_material_service.update_material
delete_material = portfolio_material_service.delete_material
ensure_unique_material_slug = portfolio_material_service.ensure_unique_slug

list_taxonomies = taxonomy_service.list_taxonomies
get_taxonomy = taxonomy_service.get_taxonomy
create_taxonomy = taxonomy_service.create_taxonomy
update_taxonomy = taxonomy_service.update_taxonomy
delete_taxonomy = taxonomy_service.delete_taxonomy
ensure_unique_taxonomy_slug = taxonomy_service.ensure_unique_slug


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
    "portfolio_material_service",
    "taxonomy_service",
    "list_materials",
    "get_material_by_slug",
    "create_material",
    "update_material",
    "delete_material",
    "ensure_unique_material_slug",
    "list_taxonomies",
    "get_taxonomy",
    "create_taxonomy",
    "update_taxonomy",
    "delete_taxonomy",
    "ensure_unique_taxonomy_slug",
]
