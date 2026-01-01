from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from urllib.parse import quote

from .config import ADMIN_PASS, ADMIN_USER, DATA_DIR, MAX_PAGE_SIZE

ALLOWED_HTML_TAGS = {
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

ALLOWED_HTML_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt"},
}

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


def _is_allowed_href(href: str) -> bool:
    href = (href or "").strip().lower()
    return href.startswith("http://") or href.startswith("https://") or href.startswith("mailto:")


def _is_allowed_src(src: str) -> bool:
    src = (src or "").strip().lower()
    return src.startswith("http://") or src.startswith("https://")


class _HTMLSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.output: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag not in ALLOWED_HTML_TAGS:
            return

        allowed_attrs = ALLOWED_HTML_ATTRS.get(tag, set())
        cleaned_attrs: List[Tuple[str, str]] = []
        for name, value in attrs:
            if name not in allowed_attrs or value is None:
                continue
            if name.lower().startswith("on"):
                continue
            if tag == "a" and name == "href" and not _is_allowed_href(value):
                continue
            if tag == "img" and name == "src" and not _is_allowed_src(value):
                continue
            cleaned_attrs.append((name, value))

        if tag == "a":
            cleaned_attrs.append(("rel", "nofollow noopener noreferrer"))
        if tag == "img" and not any(name == "alt" for name, _ in cleaned_attrs):
            return

        attr_str = "".join(
            f' {name}="{html.escape(value, quote=True)}"' for name, value in cleaned_attrs
        )
        self.output.append(f"<{tag}{attr_str}>")

    def handle_endtag(self, tag: str) -> None:
        if tag in ALLOWED_HTML_TAGS:
            self.output.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        self.output.append(html.escape(data))

    def handle_entityref(self, name: str) -> None:
        self.output.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.output.append(f"&#{name};")


def sanitize_html(raw_html: str) -> str:
    parser = _HTMLSanitizer()
    parser.feed(raw_html or "")
    parser.close()
    return "".join(parser.output)


def split_csv(value: str) -> List[str]:
    parts = [part.strip() for part in (value or "").split(",")]
    return [p for p in parts if p]


def validate_slug_format(slug: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug or ""))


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
    "sanitize_html",
    "split_csv",
    "validate_slug_format",
    "make_session_cookie",
    "is_session_valid",
    "ALLOWED_HTML_TAGS",
    "ALLOWED_HTML_ATTRS",
    "ADMIN_USER",
    "ADMIN_PASS",
    "MAX_PAGE_SIZE",
]
