from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Boolean, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Post(Base):
    __tablename__ = "posts"

    slug: Mapped[str] = mapped_column(String(200), primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text)
    content_html: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT(), "mysql"))
    tags: Mapped[List[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "description": self.description,
            "content_html": self.content_html,
            "tags": self.tags or [],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def to_summary(self) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "description": self.description,
            "tags": self.tags or [],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class PortfolioMaterial(Base):
    __tablename__ = "portfolio_materials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    type: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(500))
    excerpt: Mapped[str] = mapped_column(Text)
    content_html: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT(), "mysql"))
    status: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    published_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    meta_title: Mapped[str] = mapped_column(String(500))
    meta_description: Mapped[str] = mapped_column(Text)
    canonical: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    og_image: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    cover_image: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    cover_alt: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    industries: Mapped[List[str]] = mapped_column(JSON, default=list)
    solutions: Mapped[List[str]] = mapped_column(JSON, default=list)
    technologies: Mapped[List[str]] = mapped_column(JSON, default=list)
    services: Mapped[List[str]] = mapped_column(JSON, default=list)

    results: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list)
    client_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    client_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    project_duration: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    team_size: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "slug": self.slug,
            "type": self.type,
            "title": self.title,
            "excerpt": self.excerpt,
            "content_html": self.content_html,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "published_at": self.published_at,
            "meta_title": self.meta_title,
            "meta_description": self.meta_description,
            "canonical": self.canonical,
            "og_image": self.og_image,
            "cover_image": self.cover_image,
            "cover_alt": self.cover_alt,
            "industries": self.industries or [],
            "solutions": self.solutions or [],
            "technologies": self.technologies or [],
            "services": self.services or [],
            "results": self.results or [],
            "client_hidden": self.client_hidden,
            "client_name": self.client_name,
            "project_duration": self.project_duration,
            "team_size": self.team_size,
        }

    def to_summary(self) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "description": self.summary,
            "tags": [],
            "taxonomy_slugs": self.taxonomy_slugs or [],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class Taxonomy(Base):
    __tablename__ = "taxonomies"
    __table_args__ = (UniqueConstraint("type", "slug", name="uq_taxonomy_type_slug"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(50))
    slug: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    seo_h1: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    seo_title: Mapped[str] = mapped_column(String(500))
    seo_description: Mapped[str] = mapped_column(Text)
    canonical: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="draft")
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))

    @property
    def is_active(self) -> bool:
        """Convenience flag for published taxonomies."""
        return (self.status or "").lower() == "published"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "sort_order": self.sort_order,
            "is_active": self.is_active,
            "seo_h1": self.seo_h1,
            "seo_title": self.seo_title,
            "seo_description": self.seo_description,
            "canonical": self.canonical,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


# ``Material`` is kept as a compatibility alias because some older code paths
# still reference the shorter name when rebuilding indexes during app startup.
Material = PortfolioMaterial


__all__ = ["Base", "Post", "PortfolioMaterial", "Material", "Taxonomy"]
