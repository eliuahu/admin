from __future__ import annotations

from typing import Any, Dict, List, Optional

from starlette.requests import Request

from .utils import client_upload_path

from sqlalchemy import JSON, String, Text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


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

    def to_dict(self, *, request: Optional[Request] = None, base_url: Optional[str] = None) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "description": self.description,
            "content_html": self.content_html,
            "tags": self.tags or [],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def to_summary(self, *, request: Optional[Request] = None, base_url: Optional[str] = None) -> Dict[str, Any]:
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

    slug: Mapped[str] = mapped_column(String(255), primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text)
    content_html: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT(), "mysql"))
    image_path: Mapped[Optional[str]] = mapped_column(String(1000), default=None)
    image_alt: Mapped[Optional[str]] = mapped_column(String(500), default=None)
    publish_date: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="inactive")
    industries: Mapped[List[str]] = mapped_column(JSON, default=list)
    technologies: Mapped[List[str]] = mapped_column(JSON, default=list)
    solutions: Mapped[List[str]] = mapped_column(JSON, default=list)
    services: Mapped[List[str]] = mapped_column(JSON, default=list)
    seo_title: Mapped[Optional[str]] = mapped_column(String(500), default=None)
    seo_description: Mapped[Optional[str]] = mapped_column(Text, default=None)
    seo_keywords: Mapped[Optional[str]] = mapped_column(String(1000), default=None)
    seo_slug: Mapped[str] = mapped_column(String(300), unique=True)
    seo_image_path: Mapped[Optional[str]] = mapped_column(String(1000), default=None)
    seo_image_alt: Mapped[Optional[str]] = mapped_column(String(500), default=None)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))

    def to_dict(self, *, request: Optional[Request] = None, base_url: Optional[str] = None) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "description": self.description,
            "content_html": self.content_html,
            "image": client_upload_path(self.image_path, request=request, base_url=base_url),
            "image_alt": self.image_alt,
            "publish_date": self.publish_date,
            "status": self.status,
            "industries": self.industries or [],
            "technologies": self.technologies or [],
            "solutions": self.solutions or [],
            "services": self.services or [],
            "seo_title": self.seo_title,
            "seo_description": self.seo_description,
            "seo_keywords": self.seo_keywords,
            "seo_slug": self.seo_slug,
            "seo_image": client_upload_path(self.seo_image_path, request=request, base_url=base_url),
            "seo_image_alt": self.seo_image_alt,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def to_summary(self, *, request: Optional[Request] = None, base_url: Optional[str] = None) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "description": self.description,
            "image": client_upload_path(self.image_path, request=request, base_url=base_url),
            "status": self.status,
            "publish_date": self.publish_date,
            "industries": self.industries or [],
            "technologies": self.technologies or [],
            "solutions": self.solutions or [],
            "services": self.services or [],
            "seo_slug": self.seo_slug,
        }


__all__ = ["Base", "Post", "PortfolioMaterial"]
