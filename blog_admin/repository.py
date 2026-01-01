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
from .utils import sanitize_html, slugify, utc_now_iso, validate_slug_format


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
    MATERIAL_TYPES = {"case_study", "solution"}
    VALID_STATUSES = {"draft", "published", "archived"}

    def _validate_slug(self, slug: str) -> str:
        slug = slugify(slug)
        if not validate_slug_format(slug):
            raise ValueError("invalid_slug")
        return slug

    def _ensure_unique_slug(self, base_slug: str, *, exclude_slug: Optional[str] = None) -> str:
        slug = self._validate_slug(base_slug)
        candidate = slug
        i = 2
        with get_session() as session:
            while True:
                exists = (
                    session.query(PortfolioMaterial)
                    .filter(PortfolioMaterial.slug == candidate)
                    .first()
                )
                if not exists or candidate == exclude_slug:
                    return candidate
                candidate = f"{slug}-{i}"
                i += 1

    def _normalize_taxonomies(self, items: Optional[Iterable[str]]) -> List[str]:
        return [slugify(item) for item in items or [] if slugify(item)]

    def _sanitize_content(self, content_html: str) -> str:
        return sanitize_html(content_html)

    def _apply_filters(
        self,
        query,
        *,
        include_unpublished: bool,
        include_deleted: bool,
        filters: Dict[str, Optional[str]],
        q: str,
    ):
        if not include_deleted:
            query = query.filter(PortfolioMaterial.is_deleted.is_(False))
        if not include_unpublished:
            query = query.filter(PortfolioMaterial.status == "published")

        if filters.get("type"):
            query = query.filter(PortfolioMaterial.type == filters["type"])

        for key in ("industry", "solution", "technology", "service"):
            slug = filters.get(key)
            if slug:
                column = getattr(PortfolioMaterial, f"{key}s")
                query = query.filter(column.contains([slug]))

        if q:
            like_q = f"%{q.lower()}%"
            query = query.filter(
                func.lower(PortfolioMaterial.title).like(like_q)
                | func.lower(PortfolioMaterial.excerpt).like(like_q)
                | func.lower(PortfolioMaterial.content_html).like(like_q)
                | func.lower(PortfolioMaterial.meta_description).like(like_q)
            )
        return query

    def list_materials(
        self,
        *,
        page: int,
        page_size: int,
        include_unpublished: bool = False,
        include_deleted: bool = False,
        filters: Optional[Dict[str, Optional[str]]] = None,
        q: str = "",
        sort: str = "-published_at",
    ) -> Tuple[List[PortfolioMaterial], int]:
        filters = filters or {}
        offset = (page - 1) * page_size
        with get_session() as session:
            query = session.query(PortfolioMaterial)
            query = self._apply_filters(
                query,
                include_unpublished=include_unpublished,
                include_deleted=include_deleted,
                filters=filters,
                q=q,
            )
            total = query.count()

            if sort == "published_at":
                query = query.order_by(PortfolioMaterial.published_at.asc())
            else:
                query = query.order_by(PortfolioMaterial.published_at.desc(), PortfolioMaterial.updated_at.desc())

            materials = query.offset(offset).limit(page_size).all()
            return materials, int(total)

    def get_material_by_slug(
        self, slug: str, *, include_unpublished: bool = False
    ) -> Optional[PortfolioMaterial]:
        with get_session() as session:
            query = session.query(PortfolioMaterial).filter(PortfolioMaterial.slug == slug)
            query = self._apply_filters(
                query,
                include_unpublished=include_unpublished,
                include_deleted=False,
                filters={},
                q="",
            )
            return query.first()

    def create_material(self, **kwargs: object) -> PortfolioMaterial:
        slug = kwargs.get("slug") or kwargs.get("title") or ""
        slug = self._ensure_unique_slug(str(slug))

        material_type = str(kwargs.get("type") or "").strip() or "case_study"
        if material_type not in self.MATERIAL_TYPES:
            raise ValueError("invalid_type")

        status = str(kwargs.get("status") or "draft")
        if status not in self.VALID_STATUSES:
            raise ValueError("invalid_status")

        excerpt = str(kwargs.get("excerpt") or "").strip()
        content_html = self._sanitize_content(str(kwargs.get("content_html") or ""))

        industries = self._normalize_taxonomies(kwargs.get("industries"))
        solutions = self._normalize_taxonomies(kwargs.get("solutions"))
        technologies = self._normalize_taxonomies(kwargs.get("technologies"))
        services = self._normalize_taxonomies(kwargs.get("services"))

        cover_image = str(kwargs.get("cover_image") or "").strip() or None
        cover_alt = str(kwargs.get("cover_alt") or "").strip() or None
        if cover_image and not cover_alt:
            raise ValueError("cover_alt_required")

        meta_title = str(kwargs.get("meta_title") or "").strip()
        meta_description = str(kwargs.get("meta_description") or "").strip()
        canonical = str(kwargs.get("canonical") or "").strip() or None
        og_image = str(kwargs.get("og_image") or "").strip() or None

        published_at = str(kwargs.get("published_at") or "").strip() or None
        if status == "published":
            if not (meta_title and meta_description and excerpt and content_html):
                raise ValueError("missing_required_for_publish")
            if not (industries or solutions):
                raise ValueError("taxonomy_required")
            if not published_at:
                published_at = utc_now_iso()

        now = utc_now_iso()
        material = PortfolioMaterial(
            slug=slug,
            type=material_type,
            title=str(kwargs.get("title") or "").strip(),
            excerpt=excerpt,
            content_html=content_html,
            status=status,
            created_at=now,
            updated_at=now,
            published_at=published_at,
            meta_title=meta_title,
            meta_description=meta_description,
            canonical=canonical,
            og_image=og_image,
            cover_image=cover_image,
            cover_alt=cover_alt,
            industries=industries,
            solutions=solutions,
            technologies=technologies,
            services=services,
            results=kwargs.get("results") or [],
            client_hidden=bool(kwargs.get("client_hidden")),
            client_name=str(kwargs.get("client_name") or "").strip() or None,
            project_duration=str(kwargs.get("project_duration") or "").strip() or None,
            team_size=kwargs.get("team_size"),
            is_deleted=False,
        )

        with get_session() as session:
            session.add(material)
            session.commit()
            session.refresh(material)
        return material

    def update_material(self, slug: str, **kwargs: object) -> Optional[PortfolioMaterial]:
        with get_session() as session:
            material = session.query(PortfolioMaterial).filter(
                PortfolioMaterial.slug == slug, PortfolioMaterial.is_deleted.is_(False)
            ).first()
            if not material:
                return None

            new_slug = kwargs.get("slug") or kwargs.get("new_slug")
            if new_slug and new_slug != material.slug:
                if material.status == "published":
                    raise ValueError("slug_locked")
                material.slug = self._ensure_unique_slug(str(new_slug))

            if "title" in kwargs:
                material.title = str(kwargs.get("title") or "").strip()
            if "excerpt" in kwargs:
                material.excerpt = str(kwargs.get("excerpt") or "").strip()
            if "content_html" in kwargs:
                material.content_html = self._sanitize_content(str(kwargs.get("content_html") or ""))
            if "type" in kwargs:
                new_type = str(kwargs.get("type") or material.type)
                if new_type not in self.MATERIAL_TYPES:
                    raise ValueError("invalid_type")
                material.type = new_type

            if "industries" in kwargs:
                material.industries = self._normalize_taxonomies(kwargs.get("industries"))
            if "solutions" in kwargs:
                material.solutions = self._normalize_taxonomies(kwargs.get("solutions"))
            if "technologies" in kwargs:
                material.technologies = self._normalize_taxonomies(kwargs.get("technologies"))
            if "services" in kwargs:
                material.services = self._normalize_taxonomies(kwargs.get("services"))

            if "meta_title" in kwargs:
                material.meta_title = str(kwargs.get("meta_title") or "").strip()
            if "meta_description" in kwargs:
                material.meta_description = str(kwargs.get("meta_description") or "").strip()
            if "canonical" in kwargs:
                material.canonical = str(kwargs.get("canonical") or "").strip() or None
            if "og_image" in kwargs:
                material.og_image = str(kwargs.get("og_image") or "").strip() or None

            if "cover_image" in kwargs:
                material.cover_image = str(kwargs.get("cover_image") or "").strip() or None
            if "cover_alt" in kwargs:
                material.cover_alt = str(kwargs.get("cover_alt") or "").strip() or None
            if material.cover_image and not material.cover_alt:
                raise ValueError("cover_alt_required")

            if "results" in kwargs:
                material.results = kwargs.get("results") or []
            if "client_hidden" in kwargs:
                material.client_hidden = bool(kwargs.get("client_hidden"))
            if "client_name" in kwargs:
                material.client_name = str(kwargs.get("client_name") or "").strip() or None
            if "project_duration" in kwargs:
                material.project_duration = str(kwargs.get("project_duration") or "").strip() or None
            if "team_size" in kwargs:
                material.team_size = kwargs.get("team_size")

            if "status" in kwargs:
                new_status = str(kwargs.get("status") or material.status)
                if new_status not in self.VALID_STATUSES:
                    raise ValueError("invalid_status")
                material.status = new_status
            if "published_at" in kwargs:
                material.published_at = str(kwargs.get("published_at") or "").strip() or None

            if material.status == "published":
                if not (material.meta_title and material.meta_description and material.excerpt and material.content_html):
                    raise ValueError("missing_required_for_publish")
                if not (material.industries or material.solutions):
                    raise ValueError("taxonomy_required")
                if not material.published_at:
                    material.published_at = utc_now_iso()

            material.updated_at = utc_now_iso()
            session.commit()
            session.refresh(material)
            return material

    def delete_material(self, slug: str) -> bool:
        with get_session() as session:
            material = session.query(PortfolioMaterial).filter(PortfolioMaterial.slug == slug).first()
            if not material:
                return False
            material.is_deleted = True
            material.status = "archived"
            material.updated_at = utc_now_iso()
            session.commit()
            return True

    def ensure_unique_slug(self, base_slug: str, *, exclude_slug: Optional[str] = None) -> str:
        return self._ensure_unique_slug(base_slug, exclude_slug=exclude_slug)


class TaxonomyService:
    VALID_TYPES = {"industry", "solution", "technology", "service"}
    VALID_STATUSES = {"draft", "published", "archived"}

    def _validate_slug(self, slug: str) -> str:
        slug = slugify(slug)
        if not validate_slug_format(slug):
            raise ValueError("invalid_slug")
        return slug

    def _ensure_unique_slug(
        self, *, type_: str, base_slug: str, exclude_slug: Optional[str] = None
    ) -> str:
        slug = self._validate_slug(base_slug)
        candidate = slug
        i = 2
        with get_session() as session:
            while True:
                existing = (
                    session.query(Taxonomy)
                    .filter(Taxonomy.type == type_, Taxonomy.slug == candidate)
                    .first()
                )
                if not existing or candidate == exclude_slug:
                    return candidate
                candidate = f"{slug}-{i}"
                i += 1

    def list_taxonomies(
        self, *, type_: Optional[str] = None, include_inactive: bool = False
    ) -> List[Taxonomy]:
        with get_session() as session:
            query = session.query(Taxonomy)
            if type_:
                query = query.filter(Taxonomy.type == type_)
            if not include_inactive:
                query = query.filter(Taxonomy.is_active.is_(True))
            return query.order_by(Taxonomy.sort_order.asc(), Taxonomy.name.asc()).all()

    def get_taxonomy(
        self, slug: str, *, type_: Optional[str] = None, include_inactive: bool = False
    ) -> Optional[Taxonomy]:
        with get_session() as session:
            query = session.query(Taxonomy).filter(Taxonomy.slug == slug)
            if type_:
                query = query.filter(Taxonomy.type == type_)
            if not include_inactive:
                query = query.filter(Taxonomy.is_active.is_(True))
            return query.first()

    def create_taxonomy(self, **kwargs: object) -> Taxonomy:
        type_ = str(kwargs.get("type") or "").strip()
        if type_ not in self.VALID_TYPES:
            raise ValueError("invalid_type")

        slug = kwargs.get("slug") or kwargs.get("name") or ""
        slug = self._ensure_unique_slug(type_=type_, base_slug=str(slug))

        status = str(kwargs.get("status") or "draft")
        if status not in self.VALID_STATUSES:
            raise ValueError("invalid_status")

        now = utc_now_iso()
        taxonomy = Taxonomy(
            type=type_,
            slug=slug,
            name=str(kwargs.get("name") or "").strip(),
            description=str(kwargs.get("description") or "").strip() or None,
            sort_order=int(kwargs.get("sort_order") or 0),
            is_active=bool(kwargs.get("is_active", True)),
            seo_h1=str(kwargs.get("seo_h1") or "").strip() or None,
            seo_title=str(kwargs.get("seo_title") or "").strip(),
            seo_description=str(kwargs.get("seo_description") or "").strip(),
            canonical=str(kwargs.get("canonical") or "").strip() or None,
            status=status,
            created_at=now,
            updated_at=now,
        )
        with get_session() as session:
            session.add(taxonomy)
            session.commit()
            session.refresh(taxonomy)
        return taxonomy

    def update_taxonomy(self, slug: str, **kwargs: object) -> Optional[Taxonomy]:
        with get_session() as session:
            taxonomy = session.query(Taxonomy).filter(Taxonomy.slug == slug).first()
            if not taxonomy:
                return None

            if "type" in kwargs:
                new_type = str(kwargs.get("type") or taxonomy.type)
                if new_type not in self.VALID_TYPES:
                    raise ValueError("invalid_type")
                taxonomy.type = new_type

            new_slug = kwargs.get("slug")
            if new_slug and new_slug != taxonomy.slug:
                if taxonomy.status == "published":
                    raise ValueError("slug_locked")
                taxonomy.slug = self._ensure_unique_slug(
                    type_=taxonomy.type, base_slug=str(new_slug), exclude_slug=taxonomy.slug
                )

            if "name" in kwargs:
                taxonomy.name = str(kwargs.get("name") or "").strip()
            if "description" in kwargs:
                taxonomy.description = str(kwargs.get("description") or "").strip() or None
            if "sort_order" in kwargs:
                taxonomy.sort_order = int(kwargs.get("sort_order") or 0)
            if "is_active" in kwargs:
                taxonomy.is_active = bool(kwargs.get("is_active"))
            if "seo_h1" in kwargs:
                taxonomy.seo_h1 = str(kwargs.get("seo_h1") or "").strip() or None
            if "seo_title" in kwargs:
                taxonomy.seo_title = str(kwargs.get("seo_title") or "").strip()
            if "seo_description" in kwargs:
                taxonomy.seo_description = str(kwargs.get("seo_description") or "").strip()
            if "canonical" in kwargs:
                taxonomy.canonical = str(kwargs.get("canonical") or "").strip() or None
            if "status" in kwargs:
                new_status = str(kwargs.get("status") or taxonomy.status)
                if new_status not in self.VALID_STATUSES:
                    raise ValueError("invalid_status")
                taxonomy.status = new_status

            taxonomy.updated_at = utc_now_iso()
            session.commit()
            session.refresh(taxonomy)
            return taxonomy

    def delete_taxonomy(self, slug: str) -> bool:
        with get_session() as session:
            taxonomy = session.query(Taxonomy).filter(Taxonomy.slug == slug).first()
            if not taxonomy:
                return False

            usage_column = None
            if taxonomy.type == "industry":
                usage_column = PortfolioMaterial.industries
            elif taxonomy.type == "solution":
                usage_column = PortfolioMaterial.solutions
            elif taxonomy.type == "technology":
                usage_column = PortfolioMaterial.technologies
            elif taxonomy.type == "service":
                usage_column = PortfolioMaterial.services

            if usage_column is not None:
                in_use = (
                    session.query(PortfolioMaterial)
                    .filter(PortfolioMaterial.is_deleted.is_(False), usage_column.contains([taxonomy.slug]))
                    .first()
                    is not None
                )
                if in_use:
                    raise ValueError("taxonomy_in_use")

            session.delete(taxonomy)
            session.commit()
            return True

    def ensure_unique_slug(
        self, base_slug: str, *, type_: str = "industry", exclude_slug: Optional[str] = None
    ) -> str:
        return self._ensure_unique_slug(type_=type_, base_slug=base_slug, exclude_slug=exclude_slug)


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
