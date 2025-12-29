from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from urllib.parse import quote

from .config import ADMIN_PASS, ADMIN_USER, DATA_DIR, MAX_PAGE_SIZE

_slug_re = re.compile(r"[^a-z0-9]+")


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
    "make_session_cookie",
    "is_session_valid",
    "ADMIN_USER",
    "ADMIN_PASS",
    "MAX_PAGE_SIZE",
]
