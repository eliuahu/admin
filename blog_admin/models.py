from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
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

    slug: Mapped[str] = mapped_column(String(200), primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str] = mapped_column(Text)
    content_html: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT(), "mysql"))
    taxonomy_slugs: Mapped[List[str]] = mapped_column(JSON, default=list)
    seo_title: Mapped[str] = mapped_column(String(500))
    seo_description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40))
    published_at: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "summary": self.summary,
            "content_html": self.content_html,
            "taxonomy_slugs": self.taxonomy_slugs or [],
            "seo_title": self.seo_title,
            "seo_description": self.seo_description,
            "status": self.status,
            "published_at": self.published_at,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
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

    slug: Mapped[str] = mapped_column(String(200), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    seo_title: Mapped[str] = mapped_column(String(500))
    seo_description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))

    @property
    def is_active(self) -> bool:
        """Convenience flag for published taxonomies."""
        return (self.status or "").lower() == "published"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "seo_title": self.seo_title,
            "seo_description": self.seo_description,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


# ``Material`` is kept as a compatibility alias because some older code paths
# still reference the shorter name when rebuilding indexes during app startup.
Material = PortfolioMaterial


__all__ = ["Base", "Post", "PortfolioMaterial", "Material", "Taxonomy"]
