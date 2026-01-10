from __future__ import annotations

import html
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import quote, urlparse

from starlette.datastructures import FormData, UploadFile
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response

from .config import (
    ADMIN_PASS,
    ADMIN_USER,
    DEFAULT_PAGE_SIZE,
    JWT_EXPIRES_SECONDS,
    MAX_FEEDBACK_FILE_SIZE,
    MAX_UPLOAD_PART_SIZE,
    MAX_PAGE_SIZE,
    UPLOAD_DIR,
)
from .models import PortfolioMaterial, Post
from .repository import (
    create_post,
    create_portfolio_material,
    delete_post,
    delete_portfolio_material,
    ensure_unique_slug,
    ensure_unique_portfolio_seo_slug,
    ensure_unique_portfolio_slug,
    get_post_by_slug,
    get_portfolio_by_slug,
    list_posts,
    list_portfolio_materials,
    list_portfolio_taxonomy,
    update_post,
    update_portfolio_material,
)
from .templates import (
    ADMIN_EDIT_BODY,
    ADMIN_LIST_BODY,
    ADMIN_LIST_ROW,
    ADMIN_LOGIN_BODY,
    BASE_HTML,
    ADMIN_UPLOADS_BODY_GALLERY,
    ADMIN_UPLOADS_BODY_UPLOAD,
    ADMIN_UPLOADS_GALLERY_CARD,
    ADMIN_UPLOADS_ROW,
    ADMIN_UPLOADS_TABS,
    PORTFOLIO_EDIT_BODY,
    PORTFOLIO_LIST_BODY,
    PORTFOLIO_LIST_ROW,
    POST_VIEW_BODY,
    TINYMCE_HEAD,
)
from .utils import (
    client_upload_path,
    create_jwt,
    ensure_list_of_strings,
    is_s3_enabled,
    is_session_valid,
    list_s3_uploads,
    make_session_cookie,
    parse_int,
    require_admin,
    resolve_public_base,
    resolve_upload_base,
    save_upload_content,
    slugify,
    strip_tags_keep_text,
    utc_now_iso,
)
from .telegram import TelegramError, send_telegram_document, send_telegram_message


logger = logging.getLogger(__name__)

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}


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
        form: FormData = await request.form(max_part_size=MAX_UPLOAD_PART_SIZE)
        username = (form.get("username") or "").strip()
        password = (form.get("password") or "").strip()
        next_path = _safe_next(form.get("next") or next_path)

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
        tags = "".join(f'<span class="pill">{html.escape(t)}</span>' for t in (p.tags or [])[:8])
        rows += ADMIN_LIST_ROW.format(
            title=html.escape(p.title),
            description=html.escape((p.description or "")[:220]),
            tags=tags,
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


async def admin_uploads(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    tab = (request.query_params.get("tab") or "upload").strip().lower()
    tab = "gallery" if tab == "gallery" else "upload"
    flash_text = (request.query_params.get("flash") or "").strip()
    flash = f'<div class="flash">{html.escape(flash_text)}</div>' if flash_text else ""

    uploads, _ = _paged_uploads(page=1, page_size=200)
    rows = ""
    cards = ""
    for upload in uploads:
        escaped_url = html.escape(upload["url"])
        escaped_name = html.escape(upload["name"])
        escaped_size = html.escape(upload["size"])
        escaped_updated = html.escape(upload["updated_at"])

        rows += ADMIN_UPLOADS_ROW.format(
            filename=escaped_name,
            size=escaped_size,
            url=escaped_url,
            updated_at=escaped_updated,
        )
        cards += ADMIN_UPLOADS_GALLERY_CARD.format(
            filename=escaped_name,
            size=escaped_size,
            url=escaped_url,
            updated_at=escaped_updated,
        )

    rows = rows or "<tr><td colspan='3' class='muted'>No uploads yet.</td></tr>"
    tabs = ADMIN_UPLOADS_TABS.format(
        upload_active="active" if tab == "upload" else "",
        gallery_active="active" if tab == "gallery" else "",
    )

    if tab == "gallery":
        body = ADMIN_UPLOADS_BODY_GALLERY.format(
            tabs=tabs,
            flash=flash,
            maybe_empty="<div class='muted'>No uploads yet.</div>" if not cards else "",
            items=cards,
        )
    else:
        body = ADMIN_UPLOADS_BODY_UPLOAD.format(tabs=tabs, flash=flash, rows=rows)
    return HTMLResponse(BASE_HTML.format(title="Uploads", head_extra="", body=body))


async def admin_uploads_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    form: FormData = await request.form(max_part_size=MAX_UPLOAD_PART_SIZE)
    upload = form.get("upload")
    prefix = (form.get("prefix") or "").strip()

    saved, error = await _handle_upload(upload, prefix=prefix or None)
    if error:
        return HTMLResponse(error, status_code=400)

    flash = quote(f"Uploaded {saved['name']}. URL: {saved['url']}")
    return RedirectResponse(f"/admin/uploads?flash={flash}", status_code=303)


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
        download_link="",
        created_at_input=html.escape(utc_now_iso()),
        created_at_display="(not saved yet)",
        updated_at="(not saved yet)",
        maybe_view="",
    )
    return HTMLResponse(BASE_HTML.format(title="New post", head_extra=TINYMCE_HEAD, body=body))


async def admin_new_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    form: FormData = await request.form(max_part_size=MAX_UPLOAD_PART_SIZE)
    title = (form.get("title") or "").strip()
    if not title:
        return HTMLResponse("Title is required", status_code=400)

    desired_slug = (form.get("slug") or "").strip()
    slug = ensure_unique_slug(desired_slug or title)

    tags_raw = (form.get("tags") or "").strip()
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

    html_upload = form.get("content_html_file")
    content_html = str(form.get("content_html") or "")
    if isinstance(html_upload, UploadFile) and html_upload.filename:
        content_html = await _read_upload_text(html_upload)
    description = (form.get("description") or "").strip()
    if not description:
        description = strip_tags_keep_text(content_html).strip()[:160]

    created_at_input = (form.get("created_at") or "").strip()
    created_at_iso: str | None = None
    if created_at_input:
        try:
            parsed_created = datetime.fromisoformat(created_at_input)
        except ValueError:
            return PlainTextResponse("Invalid created_at format", status_code=400)
        if parsed_created.tzinfo is None:
            parsed_created = parsed_created.replace(tzinfo=timezone.utc)
        created_at_iso = parsed_created.isoformat()

    now = utc_now_iso()
    create_post(
        slug=slug,
        title=title,
        description=description,
        content_html=content_html,
        tags=tags,
        created_at=created_at_iso or now,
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
        download_link=f'<a href="/admin/edit/{html.escape(slug)}/download"><button type="button" class="secondary" style="margin-top:8px;">Download current HTML</button></a>',
        created_at_input=html.escape(post.created_at),
        created_at_display=html.escape(post.created_at),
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

    form: FormData = await request.form(max_part_size=MAX_UPLOAD_PART_SIZE)
    title = (form.get("title") or "").strip()
    if not title:
        return PlainTextResponse("Title is required", status_code=400)

    desired_slug = (form.get("slug") or "").strip()
    new_slug = slugify(desired_slug) if desired_slug else slugify(title)

    if new_slug != old_slug:
        new_slug = ensure_unique_slug(new_slug, exclude_slug=old_slug)

    tags_raw = (form.get("tags") or "").strip()
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

    html_upload = form.get("content_html_file")
    content_html = str(form.get("content_html") or "")
    if isinstance(html_upload, UploadFile) and html_upload.filename:
        content_html = await _read_upload_text(html_upload)
    description = (form.get("description") or "").strip()
    if not description:
        description = strip_tags_keep_text(content_html).strip()[:160]

    created_at_input = (form.get("created_at") or "").strip()
    created_at_iso: str | None = None
    if created_at_input:
        try:
            parsed_created = datetime.fromisoformat(created_at_input)
        except ValueError:
            return PlainTextResponse("Invalid created_at format", status_code=400)
        if parsed_created.tzinfo is None:
            parsed_created = parsed_created.replace(tzinfo=timezone.utc)
        created_at_iso = parsed_created.isoformat()

    updated = update_post(
        old_slug,
        new_slug=new_slug,
        title=title,
        description=description,
        content_html=content_html,
        tags=tags,
        created_at=created_at_iso,
    )
    if not updated:
        return PlainTextResponse("Not found", status_code=404)

    return RedirectResponse(url=f"/admin/edit/{new_slug}?saved=1", status_code=303)


async def admin_download_post_html(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    post = get_post_by_slug(slug)
    if not post:
        return PlainTextResponse("Not found", status_code=404)

    return Response(
        post.content_html or "",
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{slug}.html"'},
    )


async def admin_portfolio_list(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(
        request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE
    )
    status = (request.query_params.get("status") or "").strip().lower()
    industry = (request.query_params.get("industry") or "").strip()
    technology = (request.query_params.get("technology") or "").strip()
    solution = (request.query_params.get("solution") or "").strip()
    service = (request.query_params.get("service") or "").strip()

    items, total = list_portfolio_materials(
        page,
        page_size,
        status=status or None,
        industry=industry or None,
        technology=technology or None,
        solution=solution or None,
        service=service or None,
    )
    page_count = max(1, (total + page_size - 1) // page_size)

    rows = ""
    for m in items:
        industries = ", ".join(m.industries or []) or "(not set)"
        rows += PORTFOLIO_LIST_ROW.format(
            title=html.escape(m.title),
            industries=html.escape(industries),
            status=html.escape(m.status),
            publish_date=html.escape(m.publish_date),
            slug=html.escape(m.slug),
        )

    def qs(new_page: int) -> str:
        qp: List[str] = []
        if status:
            qp.append(f"status={html.escape(status)}")
        if industry:
            qp.append(f"industry={html.escape(industry)}")
        if technology:
            qp.append(f"technology={html.escape(technology)}")
        if solution:
            qp.append(f"solution={html.escape(solution)}")
        if service:
            qp.append(f"service={html.escape(service)}")
        qp.append(f"page={new_page}")
        qp.append(f"page_size={page_size}")
        return "&".join(qp)

    body = PORTFOLIO_LIST_BODY.format(
        industry=html.escape(industry),
        technology=html.escape(technology),
        solution=html.escape(solution),
        service=html.escape(service),
        status_active="selected" if status == "active" else "",
        status_inactive="selected" if status == "inactive" else "",
        rows=rows
        or "<tr><td colspan='5' class='muted'>No portfolio materials yet.</td></tr>",
        page=page,
        page_count=page_count,
        total=total,
        prev_qs=qs(max(1, page - 1)),
        next_qs=qs(min(page_count, page + 1)),
    )
    return HTMLResponse(BASE_HTML.format(title="Portfolio", head_extra="", body=body))


async def admin_portfolio_new(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    now = utc_now_iso()
    body = PORTFOLIO_EDIT_BODY.format(
        flash="",
        action="/admin/portfolio/new",
        title="",
        slug="",
        description="",
        status_active="selected",
        status_inactive="",
        publish_date=html.escape(now),
        content_html="",
        industries="",
        technologies="",
        solutions="",
        services="",
        image_current="(none)",
        image_alt="",
        seo_image_current="(none)",
        seo_image_alt="",
        seo_title="",
        seo_description="",
        seo_keywords="",
        seo_slug="",
        download_link="",
        created_at_display="(not saved yet)",
        updated_at="(not saved yet)",
    )
    return HTMLResponse(BASE_HTML.format(title="New portfolio item", head_extra=TINYMCE_HEAD, body=body))


async def admin_portfolio_new_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    payload = await _portfolio_payload_from_request(request)
    if not payload.get("title"):
        return PlainTextResponse("Title is required", status_code=400)

    slug = ensure_unique_portfolio_slug(payload.get("slug") or payload.get("seo_slug") or payload["title"])
    seo_slug = ensure_unique_portfolio_seo_slug(payload.get("seo_slug") or slug)

    material = create_portfolio_material(
        slug=slug,
        title=payload["title"],
        description=payload["description"],
        content_html=payload["content_html"],
        image_path=payload.get("image_path"),
        image_alt=payload.get("image_alt"),
        publish_date=payload["publish_date"],
        status=payload["status"],
        industries=payload["industries"],
        technologies=payload["technologies"],
        solutions=payload["solutions"],
        services=payload["services"],
        seo_title=payload.get("seo_title"),
        seo_description=payload.get("seo_description"),
        seo_keywords=payload.get("seo_keywords"),
        seo_slug=seo_slug,
        seo_image_path=payload.get("seo_image_path"),
        seo_image_alt=payload.get("seo_image_alt"),
    )
    logger.info("Portfolio material created", extra={"slug": material.slug})
    return RedirectResponse(url=f"/admin/portfolio/{slug}?saved=1", status_code=303)


async def admin_portfolio_edit(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    material = get_portfolio_by_slug(slug)
    if not material:
        return PlainTextResponse("Not found", status_code=404)

    flash = ""
    if request.query_params.get("saved") == "1":
        flash = '<div class="flash">Saved.</div>'

    body = PORTFOLIO_EDIT_BODY.format(
        flash=flash,
        action=f"/admin/portfolio/{html.escape(slug)}",
        title=html.escape(material.title),
        slug=html.escape(material.slug),
        description=html.escape(material.description),
        status_active="selected" if material.status == "active" else "",
        status_inactive="selected" if material.status != "active" else "",
        publish_date=html.escape(material.publish_date),
        content_html=html.escape(material.content_html),
        industries=html.escape(", ".join(material.industries or [])),
        technologies=html.escape(", ".join(material.technologies or [])),
        solutions=html.escape(", ".join(material.solutions or [])),
        services=html.escape(", ".join(material.services or [])),
        image_current=html.escape(material.image_path or "(none)"),
        image_alt=html.escape(material.image_alt or ""),
        seo_image_current=html.escape(material.seo_image_path or "(none)"),
        seo_image_alt=html.escape(material.seo_image_alt or ""),
        seo_title=html.escape(material.seo_title or ""),
        seo_description=html.escape(material.seo_description or ""),
        seo_keywords=html.escape(material.seo_keywords or ""),
        seo_slug=html.escape(material.seo_slug or material.slug),
        download_link=f'<a href="/admin/portfolio/{html.escape(slug)}/download"><button type="button" class="secondary" style="margin-top:8px;">Download current HTML</button></a>',
        created_at_display=html.escape(material.created_at),
        updated_at=html.escape(material.updated_at),
    )
    return HTMLResponse(BASE_HTML.format(title=f"Edit {slug}", head_extra=TINYMCE_HEAD, body=body))


async def admin_portfolio_edit_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    old_slug = request.path_params["slug"]
    material = get_portfolio_by_slug(old_slug)
    if not material:
        return PlainTextResponse("Not found", status_code=404)

    payload = await _portfolio_payload_from_request(request, existing=material)
    new_slug = slugify(payload.get("slug") or material.slug)
    if new_slug != old_slug:
        new_slug = ensure_unique_portfolio_slug(new_slug, exclude_slug=old_slug)
    seo_slug = ensure_unique_portfolio_seo_slug(payload.get("seo_slug") or new_slug, exclude_slug=material.seo_slug)

    updated = update_portfolio_material(
        old_slug,
        new_slug=new_slug,
        title=payload.get("title"),
        description=payload.get("description"),
        content_html=payload.get("content_html"),
        image_path=payload.get("image_path"),
        image_alt=payload.get("image_alt"),
        publish_date=payload.get("publish_date"),
        status=payload.get("status"),
        industries=payload.get("industries"),
        technologies=payload.get("technologies"),
        solutions=payload.get("solutions"),
        services=payload.get("services"),
        seo_title=payload.get("seo_title"),
        seo_description=payload.get("seo_description"),
        seo_keywords=payload.get("seo_keywords"),
        seo_slug=seo_slug,
        seo_image_path=payload.get("seo_image_path"),
        seo_image_alt=payload.get("seo_image_alt"),
    )
    if not updated:
        return PlainTextResponse("Not found", status_code=404)
    logger.info("Portfolio material updated", extra={"slug": updated.slug})
    return RedirectResponse(url=f"/admin/portfolio/{updated.slug}?saved=1", status_code=303)


async def admin_download_portfolio_html(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    material = get_portfolio_by_slug(slug)
    if not material:
        return PlainTextResponse("Not found", status_code=404)

    return Response(
        material.content_html or "",
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{slug}.html"'},
    )


async def admin_portfolio_delete(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    delete_portfolio_material(slug)
    logger.info("Portfolio material deleted", extra={"slug": slug})
    return RedirectResponse(url="/admin/portfolio", status_code=303)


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

    tags = ", ".join(post.tags) if post.tags else "(none)"
    body = POST_VIEW_BODY.format(
        title=html.escape(post.title),
        description=html.escape(post.description),
        created_at=html.escape(post.created_at),
        tags=html.escape(tags),
        content_html=post.content_html,
    )
    return HTMLResponse(BASE_HTML.format(title=post.title, head_extra="", body=body))


def _ensure_text(value: Any) -> str:
    return str(value or "").strip()


def _parse_consent(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return _ensure_text(value).lower() in {"1", "true", "yes", "y", "да", "on"}


def _parse_iso_datetime(value: str | None, fallback: str) -> str:
    if not value:
        return fallback
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return fallback
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.isoformat()


async def _read_upload_text(upload: UploadFile) -> str:
    content = await upload.read()
    if isinstance(content, str):
        return content
    try:
        return content.decode("utf-8")
    except Exception:
        return content.decode("utf-8", errors="replace")


def _format_size(num_bytes: int) -> str:
    units = ["B", "KB", "MB", "GB"]
    size = float(num_bytes)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{num_bytes} B"


def _is_allowed_image(upload: UploadFile | None) -> bool:
    if not upload or not upload.filename:
        return False
    ext = Path(upload.filename).suffix.lower()
    if ext in ALLOWED_IMAGE_EXTENSIONS:
        return True
    content_type = (upload.content_type or "").lower()
    return content_type.startswith("image/")


async def _handle_upload(upload: UploadFile | None, *, prefix: str | None = None) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(upload, UploadFile) or not upload.filename:
        return None, "Please select a file to upload."

    if not _is_allowed_image(upload):
        return None, "Only image uploads are allowed (.png, .jpg, .gif, .webp, .svg)."

    content = await upload.read()
    if not content:
        return None, "Uploaded file is empty."

    if len(content) > MAX_FEEDBACK_FILE_SIZE:
        return None, "File is too large. Please upload files under 30 MB."

    saved_url = save_upload_content(upload.filename, content, prefix=prefix or None)
    name = Path(urlparse(saved_url).path).name
    if is_s3_enabled():
        updated_at = datetime.now(timezone.utc).isoformat()
        size_bytes = len(content)
    else:
        path = UPLOAD_DIR / name
        try:
            stat = path.stat()
            updated_at = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
            size_bytes = stat.st_size
        except Exception:
            updated_at = datetime.now(timezone.utc).isoformat()
            size_bytes = len(content)

    upload_dict = {
        "name": name,
        "url": saved_url,
        "size": _format_size(size_bytes),
        "size_bytes": size_bytes,
        "updated_at": updated_at,
    }
    return upload_dict, None


def _recent_uploads(limit: int = 200) -> list[dict[str, Any]]:
    if is_s3_enabled():
        return list_s3_uploads()[:limit]
    uploads: list[dict[str, Any]] = []
    files = _sorted_upload_paths()
    base_url = resolve_upload_base()
    for path in files[:limit]:
        meta = _upload_dict_from_path(path, base_url=base_url)
        if meta:
            uploads.append(meta)

    return uploads


def _upload_dict_from_path(path: Path, *, base_url: str | None = None) -> dict[str, Any] | None:
    try:
        stat = path.stat()
        updated = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
    except Exception:
        return None

    return {
        "name": path.name,
        "url": client_upload_path(str(path), base_url=base_url) or f"/{UPLOAD_DIR.name}/{path.name}",
        "size": _format_size(stat.st_size),
        "size_bytes": stat.st_size,
        "updated_at": updated,
    }


def _sorted_upload_paths() -> list[Path]:
    try:
        files = sorted(
            (p for p in UPLOAD_DIR.iterdir() if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except Exception:
        return []
    return files


def _paged_uploads(page: int, page_size: int) -> tuple[list[dict[str, Any]], int]:
    if is_s3_enabled():
        uploads = list_s3_uploads()
        total = len(uploads)
        start = max(0, (page - 1) * page_size)
        end = start + page_size
        return uploads[start:end], total

    files = _sorted_upload_paths()
    total = len(files)
    start = max(0, (page - 1) * page_size)
    end = start + page_size

    base_url = resolve_upload_base()
    items: list[dict[str, Any]] = []
    for path in files[start:end]:
        meta = _upload_dict_from_path(path, base_url=base_url)
        if meta:
            items.append(meta)
    return items, total


async def _maybe_save_upload(upload: UploadFile | None, slug: str, *, prefix: str) -> str | None:
    if not upload or not upload.filename:
        return None
    content = await upload.read()
    if not content:
        return None
    return save_upload_content(upload.filename, content, prefix=f"{prefix}-{slug}")


async def _portfolio_payload_from_request(request: Request, existing: PortfolioMaterial | None = None) -> Dict[str, Any]:
    content_type = request.headers.get("content-type", "")
    raw: Dict[str, Any] = {}
    uploads: Dict[str, UploadFile] = {}
    if "multipart/form-data" in content_type:
        form = await request.form(max_part_size=MAX_UPLOAD_PART_SIZE)
        raw = {k: v for k, v in form.items() if not isinstance(v, UploadFile)}
        uploads = {k: v for k, v in form.items() if isinstance(v, UploadFile)}
    else:
        try:
            raw = await request.json()
        except Exception:
            raw = {}

    base_slug = str(raw.get("slug") or raw.get("seo_slug") or raw.get("title") or (existing.slug if existing else "")).strip()
    slug = slugify(base_slug) or (existing.slug if existing else "")
    seo_slug = str(raw.get("seo_slug") or slug or "").strip()

    industries = ensure_list_of_strings(raw.get("industry") or raw.get("industries"))
    technologies = ensure_list_of_strings(raw.get("technology") or raw.get("technologies"))
    solutions = ensure_list_of_strings(raw.get("solution") or raw.get("solutions"))
    services = ensure_list_of_strings(raw.get("service") or raw.get("services"))

    now_iso = utc_now_iso()
    publish_date = _parse_iso_datetime(str(raw.get("publish_date") or "") or None, existing.publish_date if existing else now_iso)

    status = str(raw.get("status") or existing.status if existing else "inactive").lower()
    if status not in {"active", "inactive"}:
        status = "inactive"

    description = str(raw.get("description") or (existing.description if existing else "")).strip()
    title = str(raw.get("title") or (existing.title if existing else "")).strip()
    content_html = str(raw.get("content_html") or (existing.content_html if existing else "")).strip()

    html_upload = uploads.get("content_html_file")
    if html_upload and html_upload.filename:
        content_html = await _read_upload_text(html_upload)

    if not description:
        description = strip_tags_keep_text(content_html).strip()[:300]

    image_path: str | None = raw.get("image") or raw.get("image_path") or existing.image_path if existing else None
    seo_image_path: str | None = raw.get("seo_image") or raw.get("seo_image_path") or existing.seo_image_path if existing else None

    if uploads.get("image"):
        saved = await _maybe_save_upload(uploads.get("image"), slug or seo_slug, prefix="portfolio-image")
        if saved:
            image_path = saved
    if uploads.get("seo_image"):
        saved_seo = await _maybe_save_upload(uploads.get("seo_image"), slug or seo_slug, prefix="portfolio-seo-image")
        if saved_seo:
            seo_image_path = saved_seo

    return {
        "slug": slug,
        "seo_slug": seo_slug,
        "title": title,
        "description": description,
        "content_html": content_html,
        "image_path": image_path,
        "image_alt": str(raw.get("image_alt") or existing.image_alt if existing else "").strip() or None,
        "publish_date": publish_date,
        "status": status,
        "industries": industries,
        "technologies": technologies,
        "solutions": solutions,
        "services": services,
        "seo_title": str(raw.get("seo_title") or existing.seo_title if existing else "").strip() or None,
        "seo_description": str(raw.get("seo_description") or existing.seo_description if existing else "").strip() or None,
        "seo_keywords": str(raw.get("seo_keywords") or existing.seo_keywords if existing else "").strip() or None,
        "seo_image_path": seo_image_path,
        "seo_image_alt": str(raw.get("seo_image_alt") or existing.seo_image_alt if existing else "").strip() or None,
        "created_at": existing.created_at if existing else now_iso,
    }


async def api_feedback(request: Request) -> Response:
    raw_data: Dict[str, Any] = {}
    uploads: list[UploadFile] = []
    content_type = request.headers.get("content-type", "")

    if "multipart/form-data" in content_type:
        form = await request.form(max_part_size=MAX_UPLOAD_PART_SIZE)
        raw_data = {k: v for k, v in form.items() if not isinstance(v, UploadFile)}
        for field in ("file", "attachment"):
            for maybe_file in form.getlist(field):
                if isinstance(maybe_file, UploadFile) and maybe_file.filename:
                    uploads.append(maybe_file)
    else:
        try:
            raw_data = await request.json()
        except Exception:
            raw_data = {}

    full_name = _ensure_text(raw_data.get("full_name") or raw_data.get("name"))
    email = _ensure_text(raw_data.get("email"))
    message = _ensure_text(raw_data.get("message"))
    phone = _ensure_text(raw_data.get("phone") or raw_data.get("phone_number"))
    call_permission = _ensure_text(
        raw_data.get("call_permission") or raw_data.get("call_allowed") or raw_data.get("allow_call")
    )
    consent_provided = _parse_consent(raw_data.get("personal_data_consent") or raw_data.get("consent"))

    if not full_name or not email or not message:
        return JSONResponse({"error": "missing_fields"}, status_code=400)
    if not consent_provided:
        return JSONResponse({"error": "consent_required"}, status_code=400)

    lines = [
        "Новое сообщение обратной связи:",
        f"Имя и фамилия: {full_name}",
        f"Электронная почта: {email}",
    ]
    if call_permission:
        lines.append(f"Можно перезвонить: {call_permission}")
    if phone:
        lines.append(f"Телефон для связи: {phone}")
    lines.append("Сообщение:")
    lines.append(message)
    lines.append("Согласие на обработку персональных данных: получено")

    text = "\n".join(lines)

    attachments: list[dict[str, Any]] = []
    total_upload_size = 0
    for upload in uploads:
        content = await upload.read()
        total_upload_size += len(content)
        if len(content) > MAX_FEEDBACK_FILE_SIZE:
            return JSONResponse({"error": "file_too_large"}, status_code=400)
        attachments.append(
            {
                "filename": upload.filename or "attachment",
                "content": content,
                "content_type": upload.content_type,
            }
        )

    if total_upload_size > MAX_FEEDBACK_FILE_SIZE:
        return JSONResponse({"error": "files_too_large"}, status_code=400)

    try:
        await send_telegram_message(text)
        for idx, attachment in enumerate(attachments, start=1):
            caption_suffix = f" #{idx}" if len(attachments) > 1 else ""
            caption_lines = [f"Вложение{caption_suffix} от {full_name}", f"Email: {email}"]
            caption_lines.append(f"Сообщение: {message}")
            if phone:
                caption_lines.append(f"Телефон: {phone}")
            if call_permission:
                caption_lines.append(f"Можно перезвонить: {call_permission}")
            await send_telegram_document(
                filename=attachment["filename"],
                content=attachment["content"],
                content_type=attachment["content_type"],
                caption="\n".join(caption_lines),
            )
    except TelegramError as exc:
        status = 400 if str(exc) == "file_too_large" else 503
        return JSONResponse({"error": str(exc)}, status_code=status)

    return JSONResponse({"ok": True})


def openapi_schema(request: Request) -> Dict[str, Any]:
    base = str(request.base_url).rstrip("/")
    return {
        "openapi": "3.0.3",
        "info": {"title": "Mini Blog API", "version": "1.0.0"},
        "servers": [{"url": base}],
        "components": {
            "securitySchemes": {
                "basicAuth": {"type": "http", "scheme": "basic"},
                "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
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
                "FeedbackRequest": {
                    "type": "object",
                    "required": [
                        "full_name",
                        "email",
                        "message",
                        "personal_data_consent",
                    ],
                    "properties": {
                        "full_name": {"type": "string", "description": "Имя и фамилия"},
                        "email": {"type": "string", "format": "email"},
                        "message": {"type": "string"},
                        "phone": {"type": "string", "description": "Необязательный телефон для связи"},
                        "call_permission": {
                            "type": "string",
                            "description": "Отметка о готовности принять звонок (если поле пришло)",
                        },
                        "personal_data_consent": {
                            "type": "boolean",
                            "description": "Согласие на обработку персональных данных",
                        },
                    },
                },
                "PortfolioSummary": {
                    "type": "object",
                    "required": [
                        "slug",
                        "title",
                        "description",
                        "status",
                        "publish_date",
                        "industries",
                        "technologies",
                        "solutions",
                        "services",
                        "seo_slug",
                    ],
                    "properties": {
                        "slug": {"type": "string"},
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "image": {"type": "string"},
                        "status": {"type": "string", "enum": ["active", "inactive"]},
                        "publish_date": {"type": "string", "format": "date-time"},
                        "industries": {"type": "array", "items": {"type": "string"}},
                        "technologies": {"type": "array", "items": {"type": "string"}},
                        "solutions": {"type": "array", "items": {"type": "string"}},
                        "services": {"type": "array", "items": {"type": "string"}},
                        "seo_slug": {"type": "string"},
                    },
                },
                "PortfolioMaterial": {
                    "allOf": [
                        {"$ref": "#/components/schemas/PortfolioSummary"},
                        {
                            "type": "object",
                            "required": ["content_html"],
                            "properties": {
                                "content_html": {"type": "string"},
                                "image_alt": {"type": "string"},
                                "seo_title": {"type": "string"},
                                "seo_description": {"type": "string"},
                                "seo_keywords": {"type": "string"},
                                "seo_image": {"type": "string"},
                                "seo_image_alt": {"type": "string"},
                                "created_at": {"type": "string"},
                                "updated_at": {"type": "string"},
                            },
                        },
                    ]
                },
                "PortfolioListResponse": {
                    "type": "object",
                    "required": ["page", "page_size", "total", "items"],
                    "properties": {
                        "page": {"type": "integer"},
                        "page_size": {"type": "integer"},
                        "total": {"type": "integer"},
                        "items": {"type": "array", "items": {"$ref": "#/components/schemas/PortfolioSummary"}},
                    },
                },
                "CreatePortfolioRequest": {
                    "type": "object",
                    "required": ["title", "content_html"],
                    "properties": {
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "slug": {"type": "string"},
                        "seo_slug": {"type": "string"},
                        "content_html": {"type": "string"},
                        "image": {"type": "string"},
                        "image_alt": {"type": "string"},
                        "publish_date": {"type": "string", "format": "date-time"},
                        "status": {"type": "string", "enum": ["active", "inactive"]},
                        "industries": {"type": "array", "items": {"type": "string"}},
                        "technologies": {"type": "array", "items": {"type": "string"}},
                        "solutions": {"type": "array", "items": {"type": "string"}},
                        "services": {"type": "array", "items": {"type": "string"}},
                        "seo_title": {"type": "string"},
                        "seo_description": {"type": "string"},
                        "seo_keywords": {"type": "string"},
                        "seo_image": {"type": "string"},
                        "seo_image_alt": {"type": "string"},
                    },
                },
                "UpdatePortfolioRequest": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "slug": {"type": "string"},
                        "seo_slug": {"type": "string"},
                        "content_html": {"type": "string"},
                        "image": {"type": "string"},
                        "image_alt": {"type": "string"},
                        "publish_date": {"type": "string", "format": "date-time"},
                        "status": {"type": "string", "enum": ["active", "inactive"]},
                        "industries": {"type": "array", "items": {"type": "string"}},
                        "technologies": {"type": "array", "items": {"type": "string"}},
                        "solutions": {"type": "array", "items": {"type": "string"}},
                        "services": {"type": "array", "items": {"type": "string"}},
                        "seo_title": {"type": "string"},
                        "seo_description": {"type": "string"},
                        "seo_keywords": {"type": "string"},
                        "seo_image": {"type": "string"},
                        "seo_image_alt": {"type": "string"},
                    },
                },
                "UploadItem": {
                    "type": "object",
                    "required": ["name", "url", "size", "size_bytes", "updated_at"],
                    "properties": {
                        "name": {"type": "string"},
                        "url": {"type": "string"},
                        "size": {"type": "string"},
                        "size_bytes": {"type": "integer"},
                        "updated_at": {"type": "string", "format": "date-time"},
                    },
                },
                "UploadListResponse": {
                    "type": "object",
                    "required": ["page", "page_size", "total", "items"],
                    "properties": {
                        "page": {"type": "integer"},
                        "page_size": {"type": "integer"},
                        "total": {"type": "integer"},
                        "items": {"type": "array", "items": {"$ref": "#/components/schemas/UploadItem"}},
                    },
                },
                "AuthTokenResponse": {
                    "type": "object",
                    "properties": {
                        "token": {"type": "string"},
                        "token_type": {"type": "string", "example": "bearer"},
                        "expires_in": {"type": "integer"},
                    },
                },
            },
        },
        "paths": {
            "/api/uploads": {
                "get": {
                    "summary": "List uploaded images",
                    "security": [{"bearerAuth": []}, {"basicAuth": []}],
                    "parameters": [
                        {"name": "page", "in": "query", "schema": {"type": "integer", "default": 1}},
                        {
                            "name": "page_size",
                            "in": "query",
                            "schema": {"type": "integer", "default": DEFAULT_PAGE_SIZE, "maximum": MAX_PAGE_SIZE},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UploadListResponse"}}},
                        },
                        "401": {"description": "Unauthorized"},
                    },
                },
                "post": {
                    "summary": "Upload an image",
                    "description": "Accepts multipart/form-data with an image file and optional prefix field.",
                    "security": [{"bearerAuth": []}, {"basicAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "multipart/form-data": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "upload": {"type": "string", "format": "binary"},
                                        "prefix": {"type": "string"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "201": {"description": "Created", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UploadItem"}}}},
                        "400": {"description": "Bad Request"},
                        "401": {"description": "Unauthorized"},
                    },
                },
            },
            "/api/search": {
                "get": {
                    "summary": "Search posts",
                    "description": "Optimized for the site frontend: contextual scoring across title, slug, summary, content, and tags with case-insensitive, keyboard-layout tolerant matching and higher weights for title/tag hits.",
                    "parameters": [
                        {
                            "name": "query",
                            "in": "query",
                            "description": "Free-text search across titles, tags, summaries, and full content (alias: q).",
                            "schema": {"type": "string"},
                        },
                        {
                            "name": "page",
                            "in": "query",
                            "description": "Page number (starts at 1).",
                            "schema": {"type": "integer", "default": 1, "minimum": 1},
                        },
                        {
                            "name": "page_size",
                            "in": "query",
                            "description": f"Items per page (max {MAX_PAGE_SIZE}).",
                            "schema": {
                                "type": "integer",
                                "default": DEFAULT_PAGE_SIZE,
                                "minimum": 1,
                                "maximum": MAX_PAGE_SIZE,
                            },
                        },
                        {
                            "name": "tags",
                            "in": "query",
                            "description": "Optional tag filter (comma separated or repeated). Matches any tag provided.",
                            "schema": {"type": "string"},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PostListResponse"}}},
                        }
                    },
                }
            },
            "/api/feedback": {
                "post": {
                    "summary": "Отправить сообщение обратной связи в Telegram",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/FeedbackRequest"}},
                            "multipart/form-data": {
                                "schema": {
                                    "allOf": [
                                        {"$ref": "#/components/schemas/FeedbackRequest"},
                                        {
                                            "type": "object",
                                            "properties": {
                                                "file": {
                                                    "oneOf": [
                                                        {"type": "string", "format": "binary"},
                                                        {
                                                            "type": "array",
                                                            "items": {"type": "string", "format": "binary"},
                                                        },
                                                    ],
                                                    "description": "Необязательные вложения до 30 МБ каждое",
                                                },
                                                "attachment": {
                                                    "oneOf": [
                                                        {"type": "string", "format": "binary"},
                                                        {
                                                            "type": "array",
                                                            "items": {"type": "string", "format": "binary"},
                                                        },
                                                    ],
                                                    "description": "Альтернативное имя поля для вложений",
                                                },
                                            },
                                        },
                                    ]
                                }
                            },
                        },
                    },
                    "responses": {
                        "200": {"description": "Сообщение отправлено"},
                        "400": {"description": "Некорректные данные или слишком большой файл"},
                        "503": {"description": "Не удалось отправить сообщение в Telegram"},
                    },
                }
            },
            "/api/posts": {
                "get": {
                    "summary": "List posts (summary only)",
                    "parameters": [
                        {
                            "name": "page",
                            "in": "query",
                            "description": "Page number (starts at 1).",
                            "schema": {"type": "integer", "default": 1, "minimum": 1},
                        },
                        {
                            "name": "page_size",
                            "in": "query",
                            "description": f"Items per page (max {MAX_PAGE_SIZE}).",
                            "schema": {
                                "type": "integer",
                                "default": DEFAULT_PAGE_SIZE,
                                "minimum": 1,
                                "maximum": MAX_PAGE_SIZE,
                            },
                        },
                        {
                            "name": "q",
                            "in": "query",
                            "description": "Contextual search terms matched across title, slug, summary, content, and tags with case-insensitive, keyboard-layout tolerant matching and higher weight for title/tag hits.",
                            "schema": {"type": "string"},
                        },
                        {
                            "name": "tags",
                            "in": "query",
                            "description": "Filter by tags (comma separated or repeated). Matches any tag provided.",
                            "schema": {"type": "string"},
                        },
                        {
                            "name": "slugs",
                            "in": "query",
                            "description": "Limit results to specific post slugs (comma separated or repeated).",
                            "schema": {"type": "string"},
                        },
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
                    "security": [{"bearerAuth": []}, {"basicAuth": []}],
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
                    "security": [{"bearerAuth": []}, {"basicAuth": []}],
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
                    "security": [{"bearerAuth": []}, {"basicAuth": []}],
                    "parameters": [{"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "OK"}, "401": {"description": "Unauthorized"}, "404": {"description": "Not Found"}},
                },
            },
            "/api/auth/token": {
                "post": {
                    "summary": "Issue JWT for admin APIs",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "username": {"type": "string"},
                                        "password": {"type": "string"},
                                    },
                                    "required": ["username", "password"],
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {"description": "OK", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/AuthTokenResponse"}}}},
                        "401": {"description": "Unauthorized"},
                    },
                }
            },
            "/api/portfolio-materials": {
                "get": {
                    "summary": "List portfolio materials",
                    "parameters": [
                        {"name": "page", "in": "query", "schema": {"type": "integer", "default": 1}},
                        {"name": "page_size", "in": "query", "schema": {"type": "integer", "default": DEFAULT_PAGE_SIZE, "maximum": MAX_PAGE_SIZE}},
                        {"name": "status", "in": "query", "schema": {"type": "string", "enum": ["active", "inactive"]}},
                        {"name": "industry", "in": "query", "schema": {"type": "string"}},
                        {"name": "technology", "in": "query", "schema": {"type": "string"}},
                        {"name": "solution", "in": "query", "schema": {"type": "string"}},
                        {"name": "service", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {
                        "200": {"description": "OK", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PortfolioListResponse"}}}},
                    },
                },
                "post": {
                    "summary": "Create portfolio material",
                    "security": [{"bearerAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/CreatePortfolioRequest"}}},
                    },
                    "responses": {
                        "201": {"description": "Created", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PortfolioMaterial"}}}},
                        "400": {"description": "Bad Request"},
                        "401": {"description": "Unauthorized"},
                    },
                },
            },
            "/api/portfolio-materials/{slug}": {
                "get": {
                    "summary": "Get portfolio material by slug",
                    "parameters": [{"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {
                        "200": {"description": "OK", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PortfolioMaterial"}}}},
                        "404": {"description": "Not Found"},
                    },
                },
                "put": {
                    "summary": "Update portfolio material",
                    "security": [{"bearerAuth": []}],
                    "parameters": [{"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UpdatePortfolioRequest"}}},
                    },
                    "responses": {
                        "200": {"description": "OK", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PortfolioMaterial"}}}},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
                "delete": {
                    "summary": "Delete portfolio material",
                    "security": [{"bearerAuth": []}],
                    "parameters": [{"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {
                        "200": {"description": "OK"},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
            },
            "/api/lists/industries": {
                "get": {
                    "summary": "List industries",
                    "responses": {"200": {"description": "OK", "content": {"application/json": {"schema": {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "string"}}}}}}}},
                }
            },
            "/api/lists/technologies": {
                "get": {
                    "summary": "List technologies",
                    "responses": {"200": {"description": "OK", "content": {"application/json": {"schema": {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "string"}}}}}}}},
                }
            },
            "/api/lists/solutions": {
                "get": {
                    "summary": "List solutions",
                    "responses": {"200": {"description": "OK", "content": {"application/json": {"schema": {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "string"}}}}}}}},
                }
            },
            "/api/lists/services": {
                "get": {
                    "summary": "List services",
                    "responses": {"200": {"description": "OK", "content": {"application/json": {"schema": {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "string"}}}}}}}},
                }
            },
        },
    }


def swagger_ui_html(request: Request) -> str:
    return f"""
    <!doctype html>
    <html>
    <head>
      <meta charset='utf-8' />
      <meta name="viewport" content="width=device-width, initial-scale=1" />
      <title>Mini Blog API Docs</title>
      <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
    </head>
    <body>
      <div id="swagger-ui"></div>
      <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
      <script>
        const ui = SwaggerUIBundle({{
          url: '/openapi.json',
          dom_id: '#swagger-ui'
        }});
      </script>
    </body>
    </html>
    """


def serve_openapi(request: Request) -> Response:
    return JSONResponse(openapi_schema(request))


def swagger_ui(request: Request) -> Response:
    return HTMLResponse(swagger_ui_html(request))


async def api_list_uploads(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE)

    items, total = _paged_uploads(page, page_size)
    body = {"page": page, "page_size": page_size, "total": total, "items": items}
    return JSONResponse(body)


async def api_create_upload(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    if "multipart/form-data" not in (request.headers.get("content-type") or "").lower():
        return JSONResponse({"error": "multipart_required"}, status_code=400)

    form = await request.form(max_part_size=MAX_UPLOAD_PART_SIZE)
    prefix = str(form.get("prefix") or form.get("label") or "").strip() or None

    upload: UploadFile | None = None
    for value in form.values():
        if isinstance(value, UploadFile) and value.filename:
            upload = value
            break

    saved, error = await _handle_upload(upload, prefix=prefix)
    if error or not saved:
        return JSONResponse({"error": error or "upload_failed"}, status_code=400)

    return JSONResponse(saved, status_code=201)


async def api_list_posts(request: Request) -> Response:
    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(
        request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE
    )
    q = (request.query_params.get("q") or "").strip()
    tags = [t.strip() for t in request.query_params.getlist("tags") if t.strip()]
    if not tags:
        tags_raw = (request.query_params.get("tags") or "").strip()
        tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
    slug_filters = request.query_params.getlist("slug") or request.query_params.getlist("slugs")
    slugs = [s.strip() for s in slug_filters if s.strip()]

    page_items, total = list_posts(page, page_size, q, tags, slugs)
    body = {
        "page": page,
        "page_size": page_size,
        "total": total,
        "items": [p.to_summary() for p in page_items],
    }
    return JSONResponse(body)


async def api_search_posts(request: Request) -> Response:
    query = (request.query_params.get("query") or request.query_params.get("q") or "").strip()
    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(
        request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE
    )

    tags = [t.strip() for t in request.query_params.getlist("tags") if t.strip()]
    if not tags:
        tags_raw = (request.query_params.get("tags") or "").strip()
        tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

    page_items, total = list_posts(page, page_size, query, tags)
    body = {
        "query": query,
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
        tags = data["tags"]
        if not isinstance(tags, list):
            return JSONResponse({"error": "tags_must_be_list"}, status_code=400)
        post.tags = [str(t).strip() for t in tags if str(t).strip()]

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


async def api_issue_token(request: Request) -> Response:
    try:
        data = await request.json()
    except Exception:
        data = {}

    username = str(data.get("username") or data.get("user") or "").strip()
    password = str(data.get("password") or data.get("pass") or "").strip()

    if username == ADMIN_USER and password == ADMIN_PASS:
        token = create_jwt(username)
        return JSONResponse({"token": token, "token_type": "bearer", "expires_in": JWT_EXPIRES_SECONDS})

    return JSONResponse({"error": "unauthorized"}, status_code=401)


async def api_list_portfolio_materials(request: Request) -> Response:
    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(
        request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE
    )
    status = (request.query_params.get("status") or "").strip().lower()
    industry = (request.query_params.get("industry") or "").strip()
    technology = (request.query_params.get("technology") or "").strip()
    solution = (request.query_params.get("solution") or "").strip()
    service = (request.query_params.get("service") or "").strip()

    items, total = list_portfolio_materials(
        page,
        page_size,
        status=status or None,
        industry=industry or None,
        technology=technology or None,
        solution=solution or None,
        service=service or None,
    )

    base_url = resolve_public_base(request)

    body = {
        "page": page,
        "page_size": page_size,
        "total": total,
        "items": [m.to_summary(request=request, base_url=base_url) for m in items],
    }
    return JSONResponse(body)


async def api_get_portfolio_material(request: Request) -> Response:
    slug = request.path_params["slug"]
    material = get_portfolio_by_slug(slug)
    if not material:
        return JSONResponse({"error": "not_found"}, status_code=404)
    base_url = resolve_public_base(request)
    return JSONResponse(material.to_dict(request=request, base_url=base_url))


async def api_create_portfolio_material(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    payload = await _portfolio_payload_from_request(request)
    if not payload.get("title"):
        return JSONResponse({"error": "title_required"}, status_code=400)

    slug = ensure_unique_portfolio_slug(payload.get("slug") or payload.get("seo_slug") or payload["title"])
    seo_slug = ensure_unique_portfolio_seo_slug(payload.get("seo_slug") or slug)

    created = create_portfolio_material(
        slug=slug,
        title=payload["title"],
        description=payload["description"],
        content_html=payload["content_html"],
        image_path=payload.get("image_path"),
        image_alt=payload.get("image_alt"),
        publish_date=payload["publish_date"],
        status=payload["status"],
        industries=payload["industries"],
        technologies=payload["technologies"],
        solutions=payload["solutions"],
        services=payload["services"],
        seo_title=payload.get("seo_title"),
        seo_description=payload.get("seo_description"),
        seo_keywords=payload.get("seo_keywords"),
        seo_slug=seo_slug,
        seo_image_path=payload.get("seo_image_path"),
        seo_image_alt=payload.get("seo_image_alt"),
    )
    logger.info("Portfolio material created via API", extra={"slug": created.slug})
    base_url = resolve_public_base(request)
    return JSONResponse(created.to_dict(request=request, base_url=base_url), status_code=201)


async def api_update_portfolio_material(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    material = get_portfolio_by_slug(slug)
    if not material:
        return JSONResponse({"error": "not_found"}, status_code=404)

    payload = await _portfolio_payload_from_request(request, existing=material)
    new_slug = slugify(payload.get("slug") or material.slug)
    if new_slug != slug:
        new_slug = ensure_unique_portfolio_slug(new_slug, exclude_slug=slug)
    seo_slug = ensure_unique_portfolio_seo_slug(payload.get("seo_slug") or new_slug, exclude_slug=material.seo_slug)

    updated = update_portfolio_material(
        slug,
        new_slug=new_slug,
        title=payload.get("title"),
        description=payload.get("description"),
        content_html=payload.get("content_html"),
        image_path=payload.get("image_path"),
        image_alt=payload.get("image_alt"),
        publish_date=payload.get("publish_date"),
        status=payload.get("status"),
        industries=payload.get("industries"),
        technologies=payload.get("technologies"),
        solutions=payload.get("solutions"),
        services=payload.get("services"),
        seo_title=payload.get("seo_title"),
        seo_description=payload.get("seo_description"),
        seo_keywords=payload.get("seo_keywords"),
        seo_slug=seo_slug,
        seo_image_path=payload.get("seo_image_path"),
        seo_image_alt=payload.get("seo_image_alt"),
    )
    if not updated:
        return JSONResponse({"error": "not_found"}, status_code=404)
    logger.info("Portfolio material updated via API", extra={"slug": updated.slug})
    base_url = resolve_public_base(request)
    return JSONResponse(updated.to_dict(request=request, base_url=base_url))


async def api_delete_portfolio_material(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    ok = delete_portfolio_material(slug)
    if not ok:
        return JSONResponse({"error": "not_found"}, status_code=404)
    logger.info("Portfolio material deleted via API", extra={"slug": slug})
    return JSONResponse({"deleted": True})


def _taxonomy_response(field: str) -> Response:
    items = list_portfolio_taxonomy(field)
    return JSONResponse({"items": items})


async def api_list_industries(request: Request) -> Response:
    return _taxonomy_response("industries")


async def api_list_technologies(request: Request) -> Response:
    return _taxonomy_response("technologies")


async def api_list_solutions(request: Request) -> Response:
    return _taxonomy_response("solutions")


async def api_list_services(request: Request) -> Response:
    return _taxonomy_response("services")


__all__ = [
    "admin_list",
    "admin_new",
    "admin_new_post",
    "admin_edit",
    "admin_edit_post",
    "admin_download_post_html",
    "admin_portfolio_list",
    "admin_portfolio_new",
    "admin_portfolio_new_post",
    "admin_portfolio_edit",
    "admin_portfolio_edit_post",
    "admin_download_portfolio_html",
    "admin_portfolio_delete",
    "admin_delete",
    "view_post",
    "openapi_schema",
    "swagger_ui_html",
    "serve_openapi",
    "swagger_ui",
    "api_feedback",
    "api_list_uploads",
    "api_create_upload",
    "api_list_posts",
    "api_get_post",
    "api_create_post",
    "api_update_post",
    "api_delete_post",
    "api_issue_token",
    "api_list_portfolio_materials",
    "api_get_portfolio_material",
    "api_create_portfolio_material",
    "api_update_portfolio_material",
    "api_delete_portfolio_material",
    "api_list_industries",
    "api_list_technologies",
    "api_list_solutions",
    "api_list_services",
]
