"""
Single-file Starlette blog admin + API (disk-backed) + Swagger UI.

Install:
  pip install starlette uvicorn python-multipart

Run:
  uvicorn app:app --reload --port 8001
  # or: uvicorn blog_admin:app --reload --port 8001

Open:
  Admin UI:     http://127.0.0.1:8001/admin   (Basic Auth)
  Swagger UI:   http://127.0.0.1:8001/docs
  OpenAPI JSON: http://127.0.0.1:8001/openapi.json

Auth (HTTP Basic):
  BLOG_ADMIN_USER=admin
  BLOG_ADMIN_PASS=admin
"""

from __future__ import annotations

import base64
import html
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from starlette.applications import Starlette
from starlette.datastructures import FormData
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from starlette.routing import Route

# ----------------------------
# Config
# ----------------------------

DATA_DIR = Path(os.environ.get("BLOG_DATA_DIR", "./posts")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)

ADMIN_USER = os.environ.get("BLOG_ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("BLOG_ADMIN_PASS", "admin")

MAX_PAGE_SIZE = 100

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
            # skip corrupted files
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
    if is_basic_auth_valid(request):
        return None
    return Response(
        status_code=401,
        headers={"WWW-Authenticate": 'Basic realm="Blog Admin"'},
        content="Authentication required.",
        media_type="text/plain",
    )


def strip_tags_keep_text(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s or "")


def ensure_unique_slug(base_slug: str) -> str:
    s = slugify(base_slug)
    candidate = s
    i = 2
    while post_path(candidate).exists():
        candidate = f"{s}-{i}"
        i += 1
    return candidate


# ----------------------------
# Data model
# ----------------------------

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


# ----------------------------
# HTML templates (inline)
# ----------------------------

BASE_HTML = """<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>{title}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 0; background: #f7f7fb; color: #111; }}
    header {{ background: #111; color: #fff; padding: 14px 18px; display:flex; align-items:center; justify-content:space-between; gap: 10px; flex-wrap:wrap; }}
    header a {{ color:#fff; text-decoration:none; font-weight:600; }}
    header .links a {{ margin-left: 12px; font-weight:500; opacity: .9; }}
    main {{ padding: 18px; max-width: 980px; margin: 0 auto; }}
    .card {{ background:#fff; border-radius:12px; padding: 14px; box-shadow: 0 1px 10px rgba(0,0,0,.06); margin-bottom: 14px; }}
    .row {{ display:flex; gap:12px; flex-wrap:wrap; }}
    .row > * {{ flex: 1; min-width: 220px; }}
    input[type="text"], textarea {{ width: 100%; padding: 10px 12px; border: 1px solid #ddd; border-radius: 10px; font-size: 14px; }}
    label {{ font-size: 12px; color:#444; display:block; margin: 6px 0 6px; }}
    button {{ background:#111; color:#fff; border:0; border-radius: 10px; padding: 10px 12px; cursor:pointer; }}
    button.secondary {{ background:#efefef; color:#111; }}
    .pill {{ display:inline-block; padding: 3px 10px; border-radius:999px; background:#efefef; font-size: 12px; margin-right:6px; }}
    .muted {{ color:#666; font-size: 12px; }}
    table {{ width:100%; border-collapse: collapse; }}
    th, td {{ padding: 10px 8px; border-bottom: 1px solid #eee; vertical-align: top; }}
    th {{ text-align:left; font-size: 12px; color:#444; }}
    .actions a {{ margin-right: 10px; }}
    .danger {{ color: #b00020; }}
    .topbar {{ display:flex; gap:10px; align-items:center; justify-content:space-between; margin-bottom: 12px; flex-wrap:wrap; }}
    .topbar form {{ display:flex; gap:10px; align-items:center; flex-wrap:wrap; }}
    .flash {{ padding: 10px 12px; border-radius: 10px; background: #fff7d6; border: 1px solid #ffe08a; margin-bottom: 12px; }}
    .preview {{ border:1px solid #eee; border-radius: 12px; padding: 12px; background: #fff; }}
  </style>
  {head_extra}
</head>
<body>
<header>
  <div>
    <a href="/admin">Mini Blog Admin</a>
    <span class="muted" style="margin-left:10px;">Disk-backed • Starlette • Single file</span>
  </div>
  <div class="links">
    <a href="/docs">API Docs</a>
  </div>
</header>
<main>
  {body}
</main>
</body>
</html>
"""

ADMIN_LIST_BODY = """
<div class="topbar">
  <form method="get" action="/admin">
    <input type="text" name="q" placeholder="Search..." value="{q}" />
    <button type="submit" class="secondary">Search</button>
  </form>
  <div>
    <a href="/admin/new"><button>+ New post</button></a>
  </div>
</div>

<div class="card">
  <table>
    <thead>
      <tr>
        <th style="width:38%">Title</th>
        <th>Description</th>
        <th>Slug</th>
        <th>Updated</th>
        <th style="width:18%">Actions</th>
      </tr>
    </thead>
    <tbody>
      {rows}
    </tbody>
  </table>

  <div class="muted" style="margin-top:10px;">
    Page {page} of {page_count} • Total {total} •
    <a href="/admin?{prev_qs}">Prev</a> |
    <a href="/admin?{next_qs}">Next</a>
  </div>
</div>
"""

ADMIN_LIST_ROW = """
<tr>
  <td>
    <div><strong>{title}</strong></div>
    <div>{tags}</div>
  </td>
  <td class="muted">{description}</td>
  <td class="muted">{slug}</td>
  <td class="muted">{updated_at}</td>
  <td class="actions">
    <a href="/admin/edit/{slug}">Edit</a>
    <a href="/p/{slug}" target="_blank">View</a>
    <a class="danger" href="/admin/delete/{slug}" onclick="return confirm('Delete this post?')">Delete</a>
  </td>
</tr>
"""

ADMIN_EDIT_BODY = """
{flash}
<div class="card">
  <form method="post" action="{action}">
    <div class="row">
      <div>
        <label>Title</label>
        <input type="text" name="title" value="{title}" required />
      </div>
      <div>
        <label>Slug (optional)</label>
        <input type="text" name="slug" value="{slug}" placeholder="auto-from-title" />
      </div>
    </div>

    <div class="row">
      <div>
        <label>Description (short)</label>
        <input type="text" name="description" value="{description}" placeholder="Used in list + SEO" />
      </div>
      <div>
        <label>Tags (comma separated)</label>
        <input type="text" name="tags" value="{tags}" placeholder="news, python, travel" />
      </div>
    </div>

    <label style="margin-top:10px;">Content (HTML)</label>
    <textarea id="content_html" name="content_html" rows="14">{content_html}</textarea>

    <div style="display:flex; gap:10px; margin-top: 12px; flex-wrap:wrap;">
      <button type="submit">Save</button>
      <a href="/admin"><button type="button" class="secondary">Back</button></a>
      {maybe_view}
    </div>

    <div class="muted" style="margin-top:10px;">
      Created: {created_at} • Updated: {updated_at}
    </div>
  </form>
</div>

<div class="card">
  <div class="muted" style="margin-bottom:8px;">Preview</div>
  <div class="preview" id="preview"></div>
</div>

<script>
  function updatePreview() {{
    const html = tinymce.get('content_html')?.getContent() || document.getElementById('content_html').value;
    document.getElementById('preview').innerHTML = html;
  }}
  setInterval(updatePreview, 700);
</script>
"""

POST_VIEW_BODY = """
<div class="card">
  <div class="muted">{created_at} • tags: {tags}</div>
  <h1 style="margin-top:8px;">{title}</h1>
  <p class="muted" style="font-size: 14px; margin-top: 6px;">{description}</p>
  <div>{content_html}</div>
</div>
"""

TINYMCE_HEAD = """
<script src="https://cdn.jsdelivr.net/npm/tinymce@6/tinymce.min.js" referrerpolicy="origin"></script>
<script>
  tinymce.init({
    selector: '#content_html',
    height: 420,
    menubar: false,
    plugins: 'link lists code table autoresize',
    toolbar: 'undo redo | blocks | bold italic underline | bullist numlist | link table | code',
    content_style: 'body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; font-size: 14px; }'
  });
</script>
"""

# ----------------------------
# Routes: UI
# ----------------------------

async def admin_list(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    q = (request.query_params.get("q") or "").strip()
    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(request.query_params.get("page_size"), 10, 1, 50)

    posts = [p for p in load_all_posts() if matches_query(p, q)]
    page_items, total = paginate(posts, page, page_size)
    page_count = max(1, (total + page_size - 1) // page_size)

    rows = ""
    for p in page_items:
        tags = "".join(f'<span class="pill">{html.escape(t)}</span>' for t in (p.get("tags") or [])[:8])
        rows += ADMIN_LIST_ROW.format(
            title=html.escape(p.get("title", "")),
            description=html.escape((p.get("description") or "")[:220]),
            tags=tags,
            slug=html.escape(p.get("slug", "")),
            updated_at=html.escape(p.get("updated_at", "")),
        )

    def qs(new_page: int) -> str:
        qp = []
        if q:
            qp.append(f"q={html.escape(q)}")
        qp.append(f"page={new_page}")
        qp.append(f"page_size={page_size}")
        return "&".join(qp)

    body = ADMIN_LIST_BODY.format(
        q=html.escape(q),
        rows=rows or "<tr><td colspan='5' class='muted'>No posts.</td></tr>",
        page=page,
        page_count=page_count,
        total=total,
        prev_qs=qs(max(1, page - 1)),
        next_qs=qs(min(page_count, page + 1)),
    )
    return HTMLResponse(BASE_HTML.format(title="Admin", head_extra="", body=body))


async def admin_new(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    body = ADMIN_EDIT_BODY.format(
        flash="",
        action="/admin/new",
        title="",
        slug="",
        description="",
        tags="",
        content_html="",
        created_at="(not saved yet)",
        updated_at="(not saved yet)",
        maybe_view="",
    )
    return HTMLResponse(BASE_HTML.format(title="New post", head_extra=TINYMCE_HEAD, body=body))


async def admin_new_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    form: FormData = await request.form()
    title = (form.get("title") or "").strip()
    if not title:
        return HTMLResponse("Title is required", status_code=400)

    desired_slug = (form.get("slug") or "").strip()
    if desired_slug:
        slug = slugify(desired_slug)
        if post_path(slug).exists():
            slug = ensure_unique_slug(slug)
    else:
        slug = ensure_unique_slug(title)

    tags_raw = (form.get("tags") or "").strip()
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

    content_html = str(form.get("content_html") or "")
    description = (form.get("description") or "").strip()
    if not description:
        # default: first 160 chars of text content
        description = strip_tags_keep_text(content_html).strip()[:160]

    now = utc_now_iso()
    post = Post(
        slug=slug,
        title=title,
        description=description,
        content_html=content_html,
        tags=tags,
        created_at=now,
        updated_at=now,
    )
    save_post(post)
    return RedirectResponse(url=f"/admin/edit/{slug}?saved=1", status_code=303)


async def admin_edit(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    post = get_post_or_none(slug)
    if not post:
        return PlainTextResponse("Not found", status_code=404)

    flash = ""
    if request.query_params.get("saved") == "1":
        flash = '<div class="flash">Saved.</div>'

    body = ADMIN_EDIT_BODY.format(
        flash=flash,
        action=f"/admin/edit/{html.escape(slug)}",
        title=html.escape(post.title),
        slug=html.escape(post.slug),
        description=html.escape(post.description),
        tags=html.escape(", ".join(post.tags)),
        content_html=html.escape(post.content_html),
        created_at=html.escape(post.created_at),
        updated_at=html.escape(post.updated_at),
        maybe_view=f'<a href="/p/{html.escape(slug)}" target="_blank"><button type="button" class="secondary">View</button></a>',
    )
    return HTMLResponse(BASE_HTML.format(title=f"Edit {slug}", head_extra=TINYMCE_HEAD, body=body))


async def admin_edit_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    old_slug = request.path_params["slug"]
    post = get_post_or_none(old_slug)
    if not post:
        return PlainTextResponse("Not found", status_code=404)

    form: FormData = await request.form()
    title = (form.get("title") or "").strip()
    if not title:
        return PlainTextResponse("Title is required", status_code=400)

    desired_slug = (form.get("slug") or "").strip()
    new_slug = slugify(desired_slug) if desired_slug else slugify(title)
    if new_slug != old_slug and post_path(new_slug).exists():
        new_slug = ensure_unique_slug(new_slug)

    tags_raw = (form.get("tags") or "").strip()
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

    content_html = str(form.get("content_html") or "")
    description = (form.get("description") or "").strip()
    if not description:
        description = strip_tags_keep_text(content_html).strip()[:160]

    post.title = title
    post.slug = new_slug
    post.tags = tags
    post.content_html = content_html
    post.description = description
    post.updated_at = utc_now_iso()

    if new_slug != old_slug:
        old_path = post_path(old_slug)
        new_path = post_path(new_slug)
        if old_path.exists():
            shutil.move(str(old_path), str(new_path))
    save_post(post)

    return RedirectResponse(url=f"/admin/edit/{new_slug}?saved=1", status_code=303)


async def admin_delete(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    delete_post(slug)
    return RedirectResponse(url="/admin", status_code=303)


async def view_post(request: Request) -> Response:
    slug = request.path_params["slug"]
    post = get_post_or_none(slug)
    if not post:
        return PlainTextResponse("Not found", status_code=404)

    tags = ", ".join(post.tags) if post.tags else "(none)"
    body = POST_VIEW_BODY.format(
        title=html.escape(post.title),
        description=html.escape(post.description),
        created_at=html.escape(post.created_at),
        tags=html.escape(tags),
        content_html=post.content_html,  # stored HTML
    )
    return HTMLResponse(BASE_HTML.format(title=post.title, head_extra="", body=body))


# ----------------------------
# API: OpenAPI + Swagger UI
# ----------------------------

def openapi_schema(request: Request) -> Dict[str, Any]:
    base = str(request.base_url).rstrip("/")
    return {
        "openapi": "3.0.3",
        "info": {"title": "Mini Blog API", "version": "1.0.0"},
        "servers": [{"url": base}],
        "components": {
            "securitySchemes": {
                "basicAuth": {"type": "http", "scheme": "basic"}
            },
            "schemas": {
                "PostSummary": {
                    "type": "object",
                    "required": ["slug", "title", "description", "tags", "created_at", "updated_at"],
                    "properties": {
                        "slug": {"type": "string"},
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "tags": {"type": "array", "items": {"type": "string"}},
                        "created_at": {"type": "string"},
                        "updated_at": {"type": "string"},
                    },
                },
                "Post": {
                    "allOf": [
                        {"$ref": "#/components/schemas/PostSummary"},
                        {
                            "type": "object",
                            "required": ["content_html"],
                            "properties": {"content_html": {"type": "string"}},
                        },
                    ]
                },
                "PostListResponse": {
                    "type": "object",
                    "required": ["page", "page_size", "total", "items"],
                    "properties": {
                        "page": {"type": "integer"},
                        "page_size": {"type": "integer"},
                        "total": {"type": "integer"},
                        "items": {"type": "array", "items": {"$ref": "#/components/schemas/PostSummary"}},
                    },
                },
                "CreatePostRequest": {
                    "type": "object",
                    "required": ["title"],
                    "properties": {
                        "title": {"type": "string"},
                        "slug": {"type": "string"},
                        "description": {"type": "string"},
                        "content_html": {"type": "string"},
                        "tags": {"type": "array", "items": {"type": "string"}},
                    },
                },
                "UpdatePostRequest": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "content_html": {"type": "string"},
                        "tags": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
        },
        "paths": {
            "/api/posts": {
                "get": {
                    "summary": "List posts (summary only)",
                    "parameters": [
                        {"name": "page", "in": "query", "schema": {"type": "integer", "default": 1}},
                        {"name": "page_size", "in": "query", "schema": {"type": "integer", "default": 10}},
                        {"name": "q", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PostListResponse"}}},
                        }
                    },
                },
                "post": {
                    "summary": "Create post",
                    "security": [{"basicAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/CreatePostRequest"}}},
                    },
                    "responses": {
                        "201": {"description": "Created", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Post"}}}},
                        "400": {"description": "Bad Request"},
                        "401": {"description": "Unauthorized"},
                    },
                },
            },
            "/api/posts/{slug}": {
                "get": {
                    "summary": "Get full post",
                    "parameters": [{"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {
                        "200": {"description": "OK", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Post"}}}},
                        "404": {"description": "Not Found"},
                    },
                },
                "put": {
                    "summary": "Update post",
                    "security": [{"basicAuth": []}],
                    "parameters": [{"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UpdatePostRequest"}}},
                    },
                    "responses": {
                        "200": {"description": "OK", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Post"}}}},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
                "delete": {
                    "summary": "Delete post",
                    "security": [{"basicAuth": []}],
                    "parameters": [{"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {
                        "200": {"description": "OK"},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
            },
        },
    }


async def serve_openapi(request: Request) -> Response:
    return JSONResponse(openapi_schema(request))


async def swagger_ui(request: Request) -> Response:
    # Swagger UI from CDN (needs internet access)
    html_doc = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Swagger UI</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css">
  <style>
    body {{ margin: 0; }}
    .topbar {{ display:none; }}
  </style>
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    window.ui = SwaggerUIBundle({{
      url: "/openapi.json",
      dom_id: "#swagger-ui",
      presets: [SwaggerUIBundle.presets.apis],
      layout: "BaseLayout"
    }});
  </script>
</body>
</html>"""
    return HTMLResponse(html_doc)


# ----------------------------
# Routes: API
# ----------------------------

async def api_list_posts(request: Request) -> Response:
    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(request.query_params.get("page_size"), 10, 1, MAX_PAGE_SIZE)
    q = (request.query_params.get("q") or "").strip()

    posts_raw = [p for p in load_all_posts() if matches_query(p, q)]
    items_raw, total = paginate(posts_raw, page, page_size)

    # summary only (no content_html)
    items = []
    for p in items_raw:
        items.append(
            {
                "slug": p.get("slug", ""),
                "title": p.get("title", ""),
                "description": p.get("description", ""),
                "tags": p.get("tags", []) or [],
                "created_at": p.get("created_at", ""),
                "updated_at": p.get("updated_at", ""),
            }
        )

    return JSONResponse({"page": page, "page_size": page_size, "total": total, "items": items})


async def api_get_post(request: Request) -> Response:
    slug = request.path_params["slug"]
    post = get_post_or_none(slug)
    if not post:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse(post.to_dict())


async def api_create_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    data = await request.json()
    title = str(data.get("title") or "").strip()
    if not title:
        return JSONResponse({"error": "title_required"}, status_code=400)

    desired_slug = str(data.get("slug") or "").strip()
    slug = ensure_unique_slug(desired_slug or title)

    tags = data.get("tags") or []
    if not isinstance(tags, list):
        return JSONResponse({"error": "tags_must_be_list"}, status_code=400)
    tags = [str(t).strip() for t in tags if str(t).strip()]

    content_html = str(data.get("content_html") or "")
    description = str(data.get("description") or "").strip()
    if not description:
        description = strip_tags_keep_text(content_html).strip()[:160]

    now = utc_now_iso()
    post = Post(
        slug=slug,
        title=title,
        description=description,
        content_html=content_html,
        tags=tags,
        created_at=now,
        updated_at=now,
    )
    save_post(post)
    return JSONResponse(post.to_dict(), status_code=201)


async def api_update_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    post = get_post_or_none(slug)
    if not post:
        return JSONResponse({"error": "not_found"}, status_code=404)

    data = await request.json()
    if "title" in data:
        post.title = str(data["title"]).strip()
    if "description" in data:
        post.description = str(data["description"] or "").strip()
    if "content_html" in data:
        post.content_html = str(data["content_html"] or "")
    if "tags" in data:
        tags = data["tags"]
        if not isinstance(tags, list):
            return JSONResponse({"error": "tags_must_be_list"}, status_code=400)
        post.tags = [str(t).strip() for t in tags if str(t).strip()]

    if not post.description:
        post.description = strip_tags_keep_text(post.content_html).strip()[:160]

    post.updated_at = utc_now_iso()
    save_post(post)
    return JSONResponse(post.to_dict())


async def api_delete_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    ok = delete_post(slug)
    if not ok:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse({"deleted": True})


# ----------------------------
# App
# ----------------------------

routes = [
    Route("/", lambda request: RedirectResponse("/admin", status_code=303), methods=["GET"]),
    # UI
    Route("/admin", admin_list, methods=["GET"]),
    Route("/admin/new", admin_new, methods=["GET"]),
    Route("/admin/new", admin_new_post, methods=["POST"]),
    Route("/admin/edit/{slug:str}", admin_edit, methods=["GET"]),
    Route("/admin/edit/{slug:str}", admin_edit_post, methods=["POST"]),
    Route("/admin/delete/{slug:str}", admin_delete, methods=["GET"]),
    Route("/p/{slug:str}", view_post, methods=["GET"]),
    # Swagger/OpenAPI
    Route("/openapi.json", serve_openapi, methods=["GET"]),
    Route("/docs", swagger_ui, methods=["GET"]),
    # API
    Route("/api/posts", api_list_posts, methods=["GET"]),
    Route("/api/posts", api_create_post, methods=["POST"]),
    Route("/api/posts/{slug:str}", api_get_post, methods=["GET"]),
    Route("/api/posts/{slug:str}", api_update_post, methods=["PUT"]),
    Route("/api/posts/{slug:str}", api_delete_post, methods=["DELETE"]),
]

middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
]

app = Starlette(debug=True, routes=routes, middleware=middleware)

