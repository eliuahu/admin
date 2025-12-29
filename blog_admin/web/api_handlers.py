from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ..config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from ..services.posts import create_post, delete_post, ensure_unique_slug, get_post_by_slug, list_posts, update_post
from ..utils import parse_int, require_admin, slugify, strip_tags_keep_text


async def api_search_posts(request: Request) -> Response:
    query = (request.query_params.get("query") or "").strip()
    tags = [t.strip() for t in request.query_params.getlist("tags") if t.strip()]
    if not tags:
        tags_raw = (request.query_params.get("tags") or "").strip()
        tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(
        request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE
    )

    page_items, total = list_posts(page, page_size, query, tags)
    body = {
        "query": query,
        "page": page,
        "page_size": page_size,
        "total": total,
        "items": [p.to_summary() for p in page_items],
    }
    return JSONResponse(body)


async def api_list_posts(request: Request) -> Response:
    q = (request.query_params.get("q") or "").strip()
    tags = [t.strip() for t in request.query_params.getlist("tags") if t.strip()]
    slugs = [s.strip() for s in request.query_params.getlist("slugs") if s.strip()]
    if not tags:
        tags_raw = (request.query_params.get("tags") or "").strip()
        tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
    if not slugs:
        slugs_raw = (request.query_params.get("slugs") or "").strip()
        slugs = [s.strip() for s in slugs_raw.split(",") if s.strip()]

    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(
        request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE
    )

    page_items, total = list_posts(page, page_size, q, tags, slugs)
    body = {
        "query": q,
        "page": page,
        "page_size": page_size,
        "total": total,
        "items": [p.to_summary() for p in page_items],
    }
    return JSONResponse(body)


async def api_get_post(request: Request) -> Response:
    slug = request.path_params["slug"]
    post = get_post_by_slug(slug)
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

    created = create_post(
        slug=slug,
        title=title,
        description=description,
        content_html=content_html,
        tags=tags,
    )
    return JSONResponse(created.to_dict(), status_code=201)


async def api_update_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    post = get_post_by_slug(slug)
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
        tags_val = data["tags"]
        if not isinstance(tags_val, list):
            return JSONResponse({"error": "tags_must_be_list"}, status_code=400)
        post.tags = [str(t).strip() for t in tags_val if str(t).strip()]

    if not post.description:
        post.description = strip_tags_keep_text(post.content_html).strip()[:160]

    updated = update_post(
        slug,
        title=post.title,
        description=post.description,
        content_html=post.content_html,
        tags=post.tags,
    )
    if not updated:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse(updated.to_dict())


async def api_delete_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    ok = delete_post(slug)
    if not ok:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse({"deleted": True})


__all__ = [
    "api_list_posts",
    "api_get_post",
    "api_create_post",
    "api_update_post",
    "api_delete_post",
    "api_search_posts",
]
