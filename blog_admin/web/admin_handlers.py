from __future__ import annotations

import html
from typing import List
from urllib.parse import quote

from starlette.datastructures import FormData
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from ..config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from ..services.posts import (
    create_post,
    delete_post,
    ensure_unique_slug,
    get_post_by_slug,
    list_posts,
    update_post,
)
from ..utils import is_session_valid, make_session_cookie, parse_int, require_admin, slugify, strip_tags_keep_text, utc_now_iso
from .templates import (
    ADMIN_EDIT_BODY,
    ADMIN_LIST_BODY,
    ADMIN_LIST_ROW,
    ADMIN_LOGIN_BODY,
    BASE_HTML,
    POST_VIEW_BODY,
    TINYMCE_HEAD,
)


def _safe_next(next_path: str) -> str:
    if next_path.startswith("/") and not next_path.startswith("//"):
        return next_path
    return "/admin"


async def admin_login(request: Request) -> Response:
    if is_session_valid(request):
        dest = _safe_next(request.query_params.get("next", "/admin"))
        return RedirectResponse(dest, status_code=303)

    flash = ""
    next_path = _safe_next(request.query_params.get("next", "/admin"))

    if request.method == "POST":
        form: FormData = await request.form()
        username = (form.get("username") or "").strip()
        password = (form.get("password") or "").strip()
        next_path = _safe_next(form.get("next") or next_path)

        from ..config import ADMIN_PASS, ADMIN_USER

        if username == ADMIN_USER and password == ADMIN_PASS:
            resp = RedirectResponse(next_path or "/admin", status_code=303)
            resp.set_cookie(
                "admin_session",
                make_session_cookie(),
                httponly=True,
                samesite="lax",
                secure=request.url.scheme == "https",
                max_age=60 * 60 * 24 * 7,
            )
            return resp

        flash = '<div class="flash">Invalid credentials. Please try again.</div>'

    body = ADMIN_LOGIN_BODY.format(flash=flash, next=html.escape(next_path))
    return HTMLResponse(BASE_HTML.format(title="Sign in", head_extra="", body=body))


async def admin_logout(request: Request) -> Response:
    resp = RedirectResponse("/admin/login", status_code=303)
    resp.delete_cookie("admin_session")
    return resp


async def admin_list(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    q = (request.query_params.get("q") or "").strip()
    tags = [t.strip() for t in request.query_params.getlist("tags") if t.strip()]
    if not tags:
        tags_raw = (request.query_params.get("tags") or "").strip()
        tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(
        request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE
    )

    page_items, total = list_posts(page, page_size, q, tags)
    page_count = max(1, (total + page_size - 1) // page_size)

    rows = ""
    for p in page_items:
        tag_pills = "".join(f'<span class="pill">{html.escape(t)}</span>' for t in (p.tags or [])[:8])
        rows += ADMIN_LIST_ROW.format(
            title=html.escape(p.title),
            description=html.escape((p.description or "")[:220]),
            tags=tag_pills,
            slug=html.escape(p.slug),
            updated_at=html.escape(p.updated_at),
        )

    def qs(new_page: int) -> str:
        qp: List[str] = []
        if q:
            qp.append(f"q={html.escape(q)}")
        if tags:
            qp.extend(f"tags={quote(t)}" for t in tags)
        qp.append(f"page={new_page}")
        qp.append(f"page_size={page_size}")
        return "&".join(qp)

    body = ADMIN_LIST_BODY.format(
        q=html.escape(q),
        tags=html.escape(", ".join(tags)),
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
    slug = ensure_unique_slug(desired_slug or title)

    tags_raw = (form.get("tags") or "").strip()
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

    content_html = str(form.get("content_html") or "")
    description = (form.get("description") or "").strip()
    if not description:
        description = strip_tags_keep_text(content_html).strip()[:160]

    now = utc_now_iso()
    create_post(
        slug=slug,
        title=title,
        description=description,
        content_html=content_html,
        tags=tags,
        created_at=now,
        updated_at=now,
    )
    return RedirectResponse(url=f"/admin/edit/{slug}?saved=1", status_code=303)


async def admin_edit(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    post = get_post_by_slug(slug)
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
    post = get_post_by_slug(old_slug)
    if not post:
        return PlainTextResponse("Not found", status_code=404)

    form: FormData = await request.form()
    title = (form.get("title") or "").strip()
    if not title:
        return PlainTextResponse("Title is required", status_code=400)

    desired_slug = (form.get("slug") or "").strip()
    new_slug = slugify(desired_slug) if desired_slug else slugify(title)

    if new_slug != old_slug:
        new_slug = ensure_unique_slug(new_slug, exclude_slug=old_slug)

    tags_raw = (form.get("tags") or "").strip()
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

    content_html = str(form.get("content_html") or "")
    description = (form.get("description") or "").strip()
    if not description:
        description = strip_tags_keep_text(content_html).strip()[:160]

    updated = update_post(
        old_slug,
        new_slug=new_slug,
        title=title,
        description=description,
        content_html=content_html,
        tags=tags,
    )
    if not updated:
        return PlainTextResponse("Not found", status_code=404)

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
    post = get_post_by_slug(slug)
    if not post:
        return PlainTextResponse("Not found", status_code=404)

    tags_str = ", ".join(post.tags) if post.tags else "(none)"
    body = POST_VIEW_BODY.format(
        title=html.escape(post.title),
        description=html.escape(post.description),
        created_at=html.escape(post.created_at),
        tags=html.escape(tags_str),
        content_html=post.content_html,
    )
    return HTMLResponse(BASE_HTML.format(title=post.title, head_extra="", body=body))


__all__ = [
    "admin_list",
    "admin_new",
    "admin_new_post",
    "admin_edit",
    "admin_edit_post",
    "admin_delete",
    "admin_login",
    "admin_logout",
    "view_post",
]
