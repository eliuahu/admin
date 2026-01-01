from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from datetime import datetime, timezone
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from urllib.parse import quote

from .config import ADMIN_PASS, ADMIN_USER, DATA_DIR, MAX_PAGE_SIZE

_slug_re = re.compile(r"[^a-z0-9]+")

ALLOWED_TAGS = {
    "h2",
    "h3",
    "p",
    "ul",
    "ol",
    "li",
    "strong",
    "em",
    "blockquote",
    "code",
    "pre",
    "a",
    "img",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "br",
}
ALLOWED_ATTRS = {
    "a": {"href", "title", "rel"},
    "img": {"src", "alt", "title"},
}
SAFE_PROTOCOLS = {"http", "https", "mailto"}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def slugify(s: str) -> str:
    s = s.strip().lower()
    s = _slug_re.sub("-", s).strip("-")
    return s or f"post-{int(time.time())}"


def safe_filename(slug: str) -> str:
    slug = slugify(slug)
    return f"{slug}.json"


def post_path(slug: str) -> Path:
    return DATA_DIR / safe_filename(slug)


def read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_atomic(path: Path, data: Dict[str, Any]) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def list_post_files() -> List[Path]:
    return sorted(DATA_DIR.glob("*.json"))


def load_all_posts() -> List[Dict[str, Any]]:
    posts: List[Dict[str, Any]] = []
    for p in list_post_files():
        try:
            posts.append(read_json(p))
        except Exception:
            continue

    def key(x: Dict[str, Any]) -> Tuple[str, str]:
        return (x.get("updated_at", ""), x.get("created_at", ""))

    posts.sort(key=key, reverse=True)
    return posts


def matches_query(post: Dict[str, Any], q: str) -> bool:
    if not q:
        return True
    q = q.strip().lower()
    hay = " ".join(
        [
            str(post.get("title", "")),
            str(post.get("slug", "")),
            str(post.get("description", "")),
            str(post.get("content_html", "")),
            " ".join(post.get("tags", []) or []),
        ]
    ).lower()
    return q in hay


def paginate(items: List[Any], page: int, page_size: int) -> Tuple[List[Any], int]:
    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size
    return items[start:end], total


def parse_int(val: Optional[str], default: int, min_v: int, max_v: int) -> int:
    try:
        n = int(val) if val is not None else default
    except ValueError:
        n = default
    return max(min_v, min(max_v, n))


def is_basic_auth_valid(request: Request) -> bool:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("basic "):
        return False
    b64 = auth.split(" ", 1)[1].strip()
    try:
        raw = base64.b64decode(b64).decode("utf-8")
    except Exception:
        return False
    if ":" not in raw:
        return False
    user, pw = raw.split(":", 1)
    return user == ADMIN_USER and pw == ADMIN_PASS


def require_admin(request: Request) -> Optional[Response]:
    if is_session_valid(request) or is_basic_auth_valid(request):
        return None
    if request.url.path.startswith("/admin"):
        next_path = request.url.path
        if request.url.query:
            next_path += f"?{request.url.query}"
        return RedirectResponse(f"/admin/login?next={quote(next_path)}", status_code=303)
    return Response(
        status_code=401,
        headers={"WWW-Authenticate": 'Basic realm="Blog Admin"'},
        content="Authentication required.",
        media_type="text/plain",
    )


def strip_tags_keep_text(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s or "")


class _HTMLSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._output: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[tuple[str, str | None]]) -> None:
        self._output.append(self._serialize_tag(tag, attrs, self_closing=False))

    def handle_startendtag(self, tag: str, attrs: List[tuple[str, str | None]]) -> None:
        self._output.append(self._serialize_tag(tag, attrs, self_closing=True))

    def handle_endtag(self, tag: str) -> None:
        if tag not in ALLOWED_TAGS:
            raise ValueError("disallowed_tag")
        self._output.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        self._output.append(escape(data))

    def _serialize_tag(self, tag: str, attrs: List[tuple[str, str | None]], *, self_closing: bool) -> str:
        if tag not in ALLOWED_TAGS:
            raise ValueError("disallowed_tag")

        allowed_attrs = ALLOWED_ATTRS.get(tag, set())
        clean_attrs: dict[str, str] = {}
        for name, value in attrs:
            attr = (name or "").lower()
            if attr.startswith("on") or attr == "style":
                raise ValueError("disallowed_attr")
            if attr not in allowed_attrs:
                continue
            if value is None:
                continue
            val = str(value).strip()
            if attr in {"href", "src"}:
                if ":" in val:
                    scheme = val.split(":", 1)[0].lower()
                    if scheme and scheme not in SAFE_PROTOCOLS:
                        raise ValueError("invalid_scheme")
            clean_attrs[attr] = val

        if tag == "img" and "alt" not in clean_attrs:
            raise ValueError("img_alt_required")
        if tag == "a":
            rel_val = clean_attrs.get("rel", "")
            rel_parts = {p for p in rel_val.split() if p}
            rel_parts.update(["nofollow", "noopener", "noreferrer"])
            clean_attrs["rel"] = " ".join(sorted(rel_parts))

        attrs_serialized = "".join(
            f' {attr}="{escape(val, quote=True)}"' for attr, val in clean_attrs.items() if val is not None
        )
        if self_closing:
            return f"<{tag}{attrs_serialized}/>"
        return f"<{tag}{attrs_serialized}>"

    def get_html(self) -> str:
        return "".join(self._output)


def sanitize_content_html(html_input: str) -> str:
    parser = _HTMLSanitizer()
    parser.feed(html_input or "")
    parser.close()
    return parser.get_html()


def _session_signature(username: str) -> str:
    secret = f"{ADMIN_USER}:{ADMIN_PASS}".encode("utf-8")
    msg = f"{username}:blog-admin".encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def make_session_cookie() -> str:
    sig = _session_signature(ADMIN_USER)
    return f"{ADMIN_USER}:{sig}"


def is_session_valid(request: Request) -> bool:
    cookie = request.cookies.get("admin_session", "")
    if ":" not in cookie:
        return False
    username, sig = cookie.split(":", 1)
    if username != ADMIN_USER:
        return False
    return hmac.compare_digest(sig, _session_signature(username))


__all__ = [
    "utc_now_iso",
    "slugify",
    "safe_filename",
    "post_path",
    "read_json",
    "write_json_atomic",
    "list_post_files",
    "load_all_posts",
    "matches_query",
    "paginate",
    "parse_int",
    "is_basic_auth_valid",
    "require_admin",
    "strip_tags_keep_text",
    "sanitize_content_html",
    "make_session_cookie",
    "is_session_valid",
    "ADMIN_USER",
    "ADMIN_PASS",
    "MAX_PAGE_SIZE",
]
