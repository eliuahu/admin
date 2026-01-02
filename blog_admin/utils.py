from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
import jwt
from starlette.datastructures import UploadFile
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from urllib.parse import quote

from .config import (
    ADMIN_PASS,
    ADMIN_USER,
    DATA_DIR,
    JWT_EXPIRES_SECONDS,
    JWT_SECRET,
    MAX_PAGE_SIZE,
    PUBLIC_BASE_URL,
    UPLOAD_DIR,
)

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


def create_jwt(username: str) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(seconds=JWT_EXPIRES_SECONDS)
    payload = {"sub": username, "iat": int(now.timestamp()), "exp": int(exp.timestamp())}
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def decode_jwt(token: str) -> Optional[Dict[str, Any]]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except Exception:
        return None


def is_bearer_token_valid(request: Request) -> bool:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return False
    token = auth.split(" ", 1)[1].strip()
    payload = decode_jwt(token)
    if not payload:
        return False
    return payload.get("sub") == ADMIN_USER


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
    if is_session_valid(request) or is_basic_auth_valid(request) or is_bearer_token_valid(request):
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


def resolve_public_base(request: Optional[Request] = None, base_url: Optional[str] = None) -> str:
    explicit = (base_url or PUBLIC_BASE_URL).rstrip("/")
    if explicit:
        return explicit

    if request:
        # Prefer Starlette's base_url to avoid losing the host when path/query are
        # manipulated by upstream routers or proxies.
        try:
            raw_base = str(request.base_url).rstrip("/")
            if raw_base:
                return raw_base
        except Exception:
            pass

        url = request.url
        if url.scheme and url.netloc:
            return f"{url.scheme}://{url.netloc}"

        host = request.headers.get("host")
        if host:
            scheme = "https" if request.url.scheme == "https" else "http"
            return f"{scheme}://{host}"

    return ""


def save_upload_content(filename: str, content: bytes, *, prefix: Optional[str] = None) -> str:
    if not filename:
        filename = "upload.bin"

    converted = _convert_image_to_webp(content)
    ext = ".webp" if converted else Path(filename).suffix or ".bin"
    content_to_write = converted or content
    safe_prefix = slugify(prefix or Path(filename).stem or uuid4().hex)
    unique_name = f"{safe_prefix}-{uuid4().hex}{ext}"
    dest = UPLOAD_DIR / unique_name
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content_to_write)

    # Return a path that can be used by the client instead of the server's
    # absolute filesystem path.
    client_path = f"/{UPLOAD_DIR.name}/{unique_name}"
    base = resolve_public_base()
    return f"{base}{client_path}" if base else client_path


def _convert_image_to_webp(content: bytes) -> Optional[bytes]:
    if not content:
        return None

    try:
        with Image.open(BytesIO(content)) as img:
            if (img.format or "").upper() == "WEBP":
                return content

            mode = "RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB"
            if img.mode != mode:
                img = img.convert(mode)

            output = BytesIO()
            img.save(output, format="WEBP", quality=85, method=6)
            return output.getvalue()
    except UnidentifiedImageError:
        return None
    except Exception:
        return None


def client_upload_path(
    path: Optional[str], *, request: Optional[Request] = None, base_url: Optional[str] = None
) -> Optional[str]:
    if not path:
        return None

    if isinstance(path, str) and path.lower().startswith(("http://", "https://")):
        return path

    try:
        resolved_upload_dir = str(UPLOAD_DIR.resolve())
    except Exception:
        resolved_upload_dir = str(UPLOAD_DIR)

    try:
        as_path = Path(path)
        resolved_path = str(as_path.resolve()) if as_path.is_absolute() else str(as_path)
    except Exception:
        return path

    client_path = (
        f"/{UPLOAD_DIR.name}/{Path(path).name}"
        if resolved_path.startswith(resolved_upload_dir)
        else path
    )

    base = resolve_public_base(request=request, base_url=base_url)
    return f"{base}{client_path}" if base else client_path


def ensure_list_of_strings(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw_items = value.split(",")
    else:
        raw_items = value
    items = []
    for item in raw_items:
        try:
            text_item = str(item).strip()
        except Exception:
            continue
        if text_item:
            items.append(text_item)
    return items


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
    "create_jwt",
    "decode_jwt",
    "is_bearer_token_valid",
    "is_basic_auth_valid",
    "require_admin",
    "strip_tags_keep_text",
    "make_session_cookie",
    "is_session_valid",
    "save_upload_content",
    "client_upload_path",
    "resolve_public_base",
    "ensure_list_of_strings",
    "ADMIN_USER",
    "ADMIN_PASS",
    "MAX_PAGE_SIZE",
    "PUBLIC_BASE_URL",
]
