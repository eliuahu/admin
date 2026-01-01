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


__all__ = ["Base", "Post", "Material", "TaxonomyItem", "MaterialTaxonomy", "Media"]


class Media(Base):
    __tablename__ = "media"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    url: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    alt: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[str] = mapped_column(String(40))


class TaxonomyItem(Base):
    __tablename__ = "taxonomy_items"
    __table_args__ = (UniqueConstraint("type", "slug", name="uq_taxonomy_type_slug"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    seo_h1: Mapped[str | None] = mapped_column(String(255), default=None)
    seo_title: Mapped[str] = mapped_column(String(255))
    seo_description: Mapped[str] = mapped_column(String(500))
    canonical: Mapped[str | None] = mapped_column(String(500), default=None)

    materials: Mapped[List["Material"]] = relationship(
        "Material",
        secondary="material_taxonomies",
        back_populates="taxonomies",
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "slug": self.slug,
            "description": self.description,
            "sort_order": self.sort_order,
            "is_active": self.is_active,
            "seo_h1": self.seo_h1,
            "seo_title": self.seo_title,
            "seo_description": self.seo_description,
            "canonical": self.canonical,
        }


class Material(Base):
    __tablename__ = "materials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(500))
    slug: Mapped[str] = mapped_column(String(200), unique=True)
    excerpt: Mapped[str] = mapped_column(Text)
    content_html: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT(), "mysql"))
    status: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    published_at: Mapped[str | None] = mapped_column(String(40), default=None)

    meta_title: Mapped[str] = mapped_column(String(255))
    meta_description: Mapped[str] = mapped_column(String(500))
    canonical: Mapped[str | None] = mapped_column(String(500), default=None)
    og_image: Mapped[str | None] = mapped_column(String(500), default=None)

    cover_image: Mapped[str | None] = mapped_column(String(500), default=None)
    cover_alt: Mapped[str | None] = mapped_column(String(500), default=None)

    results: Mapped[List[Dict[str, Any]] | None] = mapped_column(JSON, default=list)
    client_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    client_name: Mapped[str | None] = mapped_column(String(255), default=None)
    project_duration: Mapped[str | None] = mapped_column(String(100), default=None)
    team_size: Mapped[str | None] = mapped_column(String(100), default=None)

    taxonomies: Mapped[List[TaxonomyItem]] = relationship(
        "TaxonomyItem",
        secondary="material_taxonomies",
        back_populates="materials",
    )

    def to_summary(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "title": self.title,
            "slug": self.slug,
            "excerpt": self.excerpt,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "cover_image": self.cover_image,
            "cover_alt": self.cover_alt,
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            **self.to_summary(),
            "content_html": self.content_html,
            "published_at": self.published_at,
            "meta_title": self.meta_title,
            "meta_description": self.meta_description,
            "canonical": self.canonical,
            "og_image": self.og_image,
            "results": self.results or [],
            "client_hidden": self.client_hidden,
            "client_name": self.client_name,
            "project_duration": self.project_duration,
            "team_size": self.team_size,
            "taxonomies": [t.to_dict() for t in self.taxonomies],
        }

    @property
    def tags(self) -> List[str]:
        return [t.slug for t in getattr(self, "taxonomies", []) or []]


class MaterialTaxonomy(Base):
    __tablename__ = "material_taxonomies"
    __table_args__ = (UniqueConstraint("material_id", "taxonomy_id", name="uq_material_taxonomy"),)

    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), primary_key=True)
    taxonomy_id: Mapped[int] = mapped_column(ForeignKey("taxonomy_items.id"), primary_key=True)
