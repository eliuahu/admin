from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional

from .utils import post_path, read_json, write_json_atomic


@dataclass
class Post:
    slug: str
    title: str
    description: str
    content_html: str
    tags: List[str]
    created_at: str
    updated_at: str

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Post":
        return Post(
            slug=str(d.get("slug", "")),
            title=str(d.get("title", "")),
            description=str(d.get("description", "")),
            content_html=str(d.get("content_html", "")),
            tags=list(d.get("tags", []) or []),
            created_at=str(d.get("created_at", "")),
            updated_at=str(d.get("updated_at", "")),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_summary(self) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "description": self.description,
            "tags": self.tags,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def save_post(post: Post) -> None:
    write_json_atomic(post_path(post.slug), post.to_dict())


def get_post_or_none(slug: str) -> Optional[Post]:
    p = post_path(slug)
    if not p.exists():
        return None
    try:
        return Post.from_dict(read_json(p))
    except Exception:
        return None


def delete_post(slug: str) -> bool:
    p = post_path(slug)
    if not p.exists():
        return False
    p.unlink()
    return True


__all__ = ["Post", "save_post", "get_post_or_none", "delete_post"]
