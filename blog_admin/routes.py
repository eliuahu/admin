from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from typing import Any, Dict, List
from urllib.parse import quote

from starlette.datastructures import FormData, UploadFile
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response

from .config import (
    ADMIN_PASS,
    ADMIN_USER,
    DEFAULT_PAGE_SIZE,
    MAX_FEEDBACK_FILE_SIZE,
    MAX_PAGE_SIZE,
)
from .models import Post
from .repository import (
    create_post,
    delete_post,
    create_material,
    create_taxonomy,
    delete_material,
    delete_taxonomy,
    ensure_unique_slug,
    ensure_unique_material_slug,
    ensure_unique_taxonomy_slug,
    get_post_by_slug,
    get_material,
    get_material_by_slug,
    get_taxonomy,
    list_materials,
    list_posts,
    list_taxonomies,
    update_post,
    update_material,
    update_taxonomy,
)
from .templates import (
    ADMIN_EDIT_BODY,
    ADMIN_MATERIAL_EDIT_BODY,
    ADMIN_MATERIAL_LIST_BODY,
    ADMIN_MATERIAL_LIST_ROW,
    ADMIN_LIST_BODY,
    ADMIN_LIST_ROW,
    ADMIN_LOGIN_BODY,
    ADMIN_TAXONOMY_EDIT_BODY,
    ADMIN_TAXONOMY_LIST_BODY,
    ADMIN_TAXONOMY_LIST_ROW,
    BASE_HTML,
    POST_VIEW_BODY,
    TINYMCE_HEAD,
)
from .utils import (
    is_session_valid,
    make_session_cookie,
    parse_int,
    require_admin,
    split_csv,
    slugify,
    strip_tags_keep_text,
    utc_now_iso,
    is_basic_auth_valid,
)
from .telegram import TelegramError, send_telegram_document, send_telegram_message

MATERIAL_STATUSES = ["draft", "published", "archived"]
TAXONOMY_STATUSES = ["draft", "published", "archived"]


def _safe_next(next_path: str) -> str:
    if next_path.startswith("/") and not next_path.startswith("//"):
        return next_path
    return "/admin"


def _status_options(current: str, statuses: List[str]) -> str:
    opts = []
    for status in statuses:
        selected = " selected" if status == current else ""
        label = status.capitalize()
        opts.append(f"<option value=\"{html.escape(status)}\"{selected}>{label}</option>")
    return "".join(opts)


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


async def admin_delete(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    delete_post(slug)
    return RedirectResponse(url="/admin", status_code=303)


async def admin_material_list(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(
        request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE
    )
    page_items, total = list_materials(
        page=page,
        page_size=page_size,
        include_unpublished=True,
        include_deleted=False,
    )
    page_count = max(1, (total + page_size - 1) // page_size)

    rows = ""
    for material in page_items:
        taxonomy_labels = material.industries + material.solutions + material.technologies + material.services
        taxonomies = "".join(
            f'<span class="pill">{html.escape(slug)}</span>' for slug in taxonomy_labels[:8]
        )
        rows += ADMIN_MATERIAL_LIST_ROW.format(
            title=html.escape(material.title),
            type=html.escape(material.type),
            seo_title=html.escape(material.meta_title),
            taxonomies=taxonomies or "<span class=\"muted\">No taxonomies</span>",
            status=html.escape(material.status),
            published_at=html.escape(material.published_at),
            updated_at=html.escape(material.updated_at),
            slug=html.escape(material.slug),
        )

    def qs(new_page: int) -> str:
        qp: List[str] = []
        qp.append(f"page={new_page}")
        qp.append(f"page_size={page_size}")
        return "&".join(qp)

    body = ADMIN_MATERIAL_LIST_BODY.format(
        rows=rows,
        page=page,
        page_count=page_count,
        total=total,
        prev_qs=qs(max(1, page - 1)),
        next_qs=qs(min(page_count, page + 1)),
    )
    return HTMLResponse(BASE_HTML.format(title="Portfolio materials", head_extra="", body=body))


async def admin_material_new(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    body = ADMIN_MATERIAL_EDIT_BODY.format(
        flash="",
        action="/admin/materials/new",
        title="",
        slug="",
        excerpt="",
        industries="",
        solutions="",
        technologies="",
        services="",
        content_html="",
        meta_title="",
        meta_description="",
        canonical="",
        og_image="",
        status_options=_status_options("draft", MATERIAL_STATUSES),
        published_at=html.escape(utc_now_iso()),
        created_at_display="(not saved yet)",
        updated_at="(not saved yet)",
        type_case_selected="selected",
        type_solution_selected="",
        cover_image="",
        cover_alt="",
        results="",
        client_name="",
        project_duration="",
        team_size="",
        client_hidden_checked="",
    )
    return HTMLResponse(
        BASE_HTML.format(title="New material", head_extra=TINYMCE_HEAD, body=body)
    )


async def admin_material_new_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    form: FormData = await request.form()
    payload = {
        "title": (form.get("title") or "").strip(),
        "slug": (form.get("slug") or "").strip(),
        "type": (form.get("type") or "").strip() or "case_study",
        "excerpt": (form.get("excerpt") or "").strip(),
        "industries": split_csv(form.get("industries") or ""),
        "solutions": split_csv(form.get("solutions") or ""),
        "technologies": split_csv(form.get("technologies") or ""),
        "services": split_csv(form.get("services") or ""),
        "content_html": str(form.get("content_html") or ""),
        "meta_title": (form.get("meta_title") or "").strip(),
        "meta_description": (form.get("meta_description") or "").strip(),
        "canonical": (form.get("canonical") or "").strip(),
        "og_image": (form.get("og_image") or "").strip(),
        "status": (form.get("status") or "draft").strip(),
        "published_at": (form.get("published_at") or "").strip(),
        "cover_image": (form.get("cover_image") or "").strip(),
        "cover_alt": (form.get("cover_alt") or "").strip(),
        "client_name": (form.get("client_name") or "").strip(),
        "project_duration": (form.get("project_duration") or "").strip(),
        "team_size": (form.get("team_size") or "").strip(),
        "client_hidden": form.get("client_hidden") == "on",
    }

    results_raw = (form.get("results") or "").strip()
    if results_raw:
        try:
            payload["results"] = json.loads(results_raw)
        except json.JSONDecodeError:
            payload["results"] = []
            flash = '<div class="flash danger">Results must be valid JSON.</div>'
            body = ADMIN_MATERIAL_EDIT_BODY.format(
                flash=flash,
                action="/admin/materials/new",
                type_case_selected="selected" if payload["type"] == "case_study" else "",
                type_solution_selected="selected" if payload["type"] == "solution" else "",
                status_options=_status_options(payload["status"], MATERIAL_STATUSES),
                created_at_display="(not saved yet)",
                updated_at="(not saved yet)",
                **{k: html.escape(str(v or "")) for k, v in payload.items()},
                results=html.escape(results_raw),
                client_hidden_checked="checked" if payload["client_hidden"] else "",
            )
            return HTMLResponse(
                BASE_HTML.format(title="New material", head_extra=TINYMCE_HEAD, body=body),
                status_code=400,
            )

    try:
        material = create_material(**payload)
    except ValueError as exc:
        flash = '<div class="flash danger">' + html.escape(str(exc)) + "</div>"
        body = ADMIN_MATERIAL_EDIT_BODY.format(
            flash=flash,
            action="/admin/materials/new",
            type_case_selected="selected" if payload["type"] == "case_study" else "",
            type_solution_selected="selected" if payload["type"] == "solution" else "",
            status_options=_status_options(payload["status"], MATERIAL_STATUSES),
            created_at_display="(not saved yet)",
            updated_at="(not saved yet)",
            **{k: html.escape(str(v or "")) for k, v in payload.items()},
            results=html.escape(results_raw),
            client_hidden_checked="checked" if payload["client_hidden"] else "",
        )
        return HTMLResponse(
            BASE_HTML.format(title="New material", head_extra=TINYMCE_HEAD, body=body),
            status_code=400,
        )

    return RedirectResponse(url=f"/admin/materials/edit/{quote(material.slug)}?saved=1", status_code=303)


async def admin_material_edit(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    material = get_material_by_slug(slug)
    if not material:
        return PlainTextResponse("Not found", status_code=404)

    flash = ""
    if request.query_params.get("saved") == "1":
        flash = '<div class="flash">Saved.</div>'

    body = ADMIN_MATERIAL_EDIT_BODY.format(
        flash=flash,
        action=f"/admin/materials/edit/{html.escape(slug)}",
        title=html.escape(material.title),
        slug=html.escape(material.slug),
        excerpt=html.escape(material.excerpt),
        industries=html.escape(", ".join(material.industries or [])),
        solutions=html.escape(", ".join(material.solutions or [])),
        technologies=html.escape(", ".join(material.technologies or [])),
        services=html.escape(", ".join(material.services or [])),
        content_html=material.content_html,
        meta_title=html.escape(material.meta_title),
        meta_description=html.escape(material.meta_description),
        canonical=html.escape(material.canonical or ""),
        og_image=html.escape(material.og_image or ""),
        status_options=_status_options(material.status, MATERIAL_STATUSES),
        published_at=html.escape(material.published_at or ""),
        created_at_display=html.escape(material.created_at),
        updated_at=html.escape(material.updated_at),
        type_case_selected="selected" if material.type == "case_study" else "",
        type_solution_selected="selected" if material.type == "solution" else "",
        cover_image=html.escape(material.cover_image or ""),
        cover_alt=html.escape(material.cover_alt or ""),
        results=html.escape(json.dumps(material.results or [])),
        client_name=html.escape(material.client_name or ""),
        project_duration=html.escape(material.project_duration or ""),
        team_size=html.escape(str(material.team_size or "")),
        client_hidden_checked="checked" if material.client_hidden else "",
    )
    return HTMLResponse(
        BASE_HTML.format(title=f"Edit material {slug}", head_extra=TINYMCE_HEAD, body=body)
    )


async def admin_material_edit_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    old_slug = request.path_params["slug"]
    material = get_material_by_slug(old_slug)
    if not material:
        return PlainTextResponse("Not found", status_code=404)

    form: FormData = await request.form()
    payload = {
        "title": (form.get("title") or "").strip(),
        "slug": (form.get("slug") or "").strip(),
        "type": (form.get("type") or material.type).strip(),
        "excerpt": (form.get("excerpt") or "").strip(),
        "industries": split_csv(form.get("industries") or ""),
        "solutions": split_csv(form.get("solutions") or ""),
        "technologies": split_csv(form.get("technologies") or ""),
        "services": split_csv(form.get("services") or ""),
        "content_html": str(form.get("content_html") or ""),
        "meta_title": (form.get("meta_title") or "").strip(),
        "meta_description": (form.get("meta_description") or "").strip(),
        "canonical": (form.get("canonical") or "").strip(),
        "og_image": (form.get("og_image") or "").strip(),
        "status": (form.get("status") or material.status).strip(),
        "published_at": (form.get("published_at") or "").strip() or material.published_at,
        "cover_image": (form.get("cover_image") or "").strip(),
        "cover_alt": (form.get("cover_alt") or "").strip(),
        "client_name": (form.get("client_name") or "").strip(),
        "project_duration": (form.get("project_duration") or "").strip(),
        "team_size": (form.get("team_size") or "").strip(),
        "client_hidden": form.get("client_hidden") == "on",
        "new_slug": (form.get("slug") or "").strip(),
    }

    results_raw = (form.get("results") or "").strip()
    if results_raw:
        try:
            payload["results"] = json.loads(results_raw)
        except json.JSONDecodeError:
            payload["results"] = material.results or []
            flash = '<div class="flash danger">Results must be valid JSON.</div>'
            body = ADMIN_MATERIAL_EDIT_BODY.format(
                flash=flash,
                action=f"/admin/materials/edit/{html.escape(old_slug)}",
                type_case_selected="selected" if payload["type"] == "case_study" else "",
                type_solution_selected="selected" if payload["type"] == "solution" else "",
                status_options=_status_options(payload["status"], MATERIAL_STATUSES),
                created_at_display=html.escape(material.created_at),
                updated_at=html.escape(material.updated_at),
                **{k: html.escape(str(v or "")) for k, v in payload.items()},
                results=html.escape(results_raw),
                client_hidden_checked="checked" if payload["client_hidden"] else "",
            )
            return HTMLResponse(
                BASE_HTML.format(title=f"Edit material {old_slug}", head_extra=TINYMCE_HEAD, body=body),
                status_code=400,
            )

    try:
        updated = update_material(old_slug, **payload)
    except ValueError as exc:
        flash = '<div class="flash danger">' + html.escape(str(exc)) + "</div>"
        body = ADMIN_MATERIAL_EDIT_BODY.format(
            flash=flash,
            action=f"/admin/materials/edit/{html.escape(old_slug)}",
            type_case_selected="selected" if payload["type"] == "case_study" else "",
            type_solution_selected="selected" if payload["type"] == "solution" else "",
            status_options=_status_options(payload["status"], MATERIAL_STATUSES),
            created_at_display=html.escape(material.created_at),
            updated_at=html.escape(material.updated_at),
            **{k: html.escape(str(v or "")) for k, v in payload.items()},
            results=html.escape(results_raw or json.dumps(material.results or [])),
            client_hidden_checked="checked" if payload["client_hidden"] else "",
        )
        return HTMLResponse(
            BASE_HTML.format(title=f"Edit material {old_slug}", head_extra=TINYMCE_HEAD, body=body),
            status_code=400,
        )

    if not updated:
        return PlainTextResponse("Not found", status_code=404)

    return RedirectResponse(
        url=f"/admin/materials/edit/{quote(updated.slug)}?saved=1", status_code=303
    )


async def admin_material_delete(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    delete_material(slug)
    return RedirectResponse(url="/admin/materials", status_code=303)


async def admin_taxonomy_list(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    taxonomies = list_taxonomies()
    rows = ""
    for tax in taxonomies:
        rows += ADMIN_TAXONOMY_LIST_ROW.format(
            name=html.escape(tax.name),
            slug=html.escape(tax.slug),
            seo_title=html.escape(tax.seo_title),
            status=html.escape(tax.status),
            updated_at=html.escape(tax.updated_at),
        )

    body = ADMIN_TAXONOMY_LIST_BODY.format(rows=rows)
    return HTMLResponse(BASE_HTML.format(title="Taxonomies", head_extra="", body=body))


async def admin_taxonomy_new(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    body = ADMIN_TAXONOMY_EDIT_BODY.format(
        flash="",
        action="/admin/taxonomies/new",
        type_industry_selected="selected",
        type_solution_selected="",
        type_technology_selected="",
        type_service_selected="",
        sort_order="0",
        is_active_checked="checked",
        name="",
        slug="",
        description="",
        seo_title="",
        seo_description="",
        seo_h1="",
        canonical="",
        status_options=_status_options("draft", TAXONOMY_STATUSES),
        updated_at="(not saved yet)",
    )
    return HTMLResponse(BASE_HTML.format(title="New taxonomy", head_extra="", body=body))


async def admin_taxonomy_new_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    form: FormData = await request.form()
    type_val = (form.get("type") or "industry").strip()
    name = (form.get("name") or "").strip()
    slug_raw = (form.get("slug") or "").strip()
    description = (form.get("description") or "").strip()
    seo_title = (form.get("seo_title") or "").strip()
    seo_description = (form.get("seo_description") or "").strip()
    seo_h1 = (form.get("seo_h1") or "").strip()
    canonical = (form.get("canonical") or "").strip()
    sort_order = parse_int(form.get("sort_order"), 0, -1000000, 1000000)
    is_active = form.get("is_active") == "on"
    status = (form.get("status") or "").strip()

    errors: List[str] = []
    if not name:
        errors.append("Name is required")
    if not slug_raw:
        errors.append("Slug is required")
    if not description:
        errors.append("Description is required")
    if not seo_title:
        errors.append("SEO title is required")
    if not seo_description:
        errors.append("SEO description is required")
    if status not in TAXONOMY_STATUSES:
        errors.append("Status must be draft, published, or archived")

    if errors:
        flash = '<div class="flash"><div class="error">' + ". ".join(errors) + "</div></div>"
        body = ADMIN_TAXONOMY_EDIT_BODY.format(
            flash=flash,
            action="/admin/taxonomies/new",
            type_industry_selected="selected" if type_val == "industry" else "",
            type_solution_selected="selected" if type_val == "solution" else "",
            type_technology_selected="selected" if type_val == "technology" else "",
            type_service_selected="selected" if type_val == "service" else "",
            sort_order=sort_order,
            is_active_checked="checked" if is_active else "",
            name=html.escape(name),
            slug=html.escape(slug_raw),
            description=html.escape(description),
            seo_title=html.escape(seo_title),
            seo_description=html.escape(seo_description),
            seo_h1=html.escape(seo_h1),
            canonical=html.escape(canonical),
            status_options=_status_options(status, TAXONOMY_STATUSES),
            updated_at="(not saved yet)",
        )
        return HTMLResponse(
            BASE_HTML.format(title="New taxonomy", head_extra="", body=body),
            status_code=400,
        )

    slug = ensure_unique_taxonomy_slug(slug_raw or name, type_=type_val)
    create_taxonomy(
        type=type_val,
        slug=slug,
        name=name,
        description=description,
        seo_title=seo_title,
        seo_description=seo_description,
        seo_h1=seo_h1,
        canonical=canonical,
        sort_order=sort_order,
        is_active=is_active,
        status=status,
    )
    return RedirectResponse(url=f"/admin/taxonomies/edit/{quote(slug)}?saved=1", status_code=303)


async def admin_taxonomy_edit(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    taxonomy = get_taxonomy(slug)
    if not taxonomy:
        return PlainTextResponse("Not found", status_code=404)

    flash = ""
    if request.query_params.get("saved") == "1":
        flash = '<div class="flash">Saved.</div>'

    body = ADMIN_TAXONOMY_EDIT_BODY.format(
        flash=flash,
        action=f"/admin/taxonomies/edit/{html.escape(slug)}",
        type_industry_selected="selected" if taxonomy.type == "industry" else "",
        type_solution_selected="selected" if taxonomy.type == "solution" else "",
        type_technology_selected="selected" if taxonomy.type == "technology" else "",
        type_service_selected="selected" if taxonomy.type == "service" else "",
        sort_order=taxonomy.sort_order,
        is_active_checked="checked" if taxonomy.is_active else "",
        name=html.escape(taxonomy.name),
        slug=html.escape(taxonomy.slug),
        description=html.escape(taxonomy.description),
        seo_title=html.escape(taxonomy.seo_title),
        seo_description=html.escape(taxonomy.seo_description),
        seo_h1=html.escape(taxonomy.seo_h1 or ""),
        canonical=html.escape(taxonomy.canonical or ""),
        status_options=_status_options(taxonomy.status, TAXONOMY_STATUSES),
        updated_at=html.escape(taxonomy.updated_at),
    )
    return HTMLResponse(BASE_HTML.format(title=f"Edit taxonomy {slug}", head_extra="", body=body))


async def admin_taxonomy_edit_post(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    old_slug = request.path_params["slug"]
    taxonomy = get_taxonomy(old_slug)
    if not taxonomy:
        return PlainTextResponse("Not found", status_code=404)

    form: FormData = await request.form()
    type_val = (form.get("type") or taxonomy.type).strip()
    name = (form.get("name") or "").strip()
    slug_raw = (form.get("slug") or "").strip()
    description = (form.get("description") or "").strip()
    seo_title = (form.get("seo_title") or "").strip()
    seo_description = (form.get("seo_description") or "").strip()
    seo_h1 = (form.get("seo_h1") or "").strip()
    canonical = (form.get("canonical") or "").strip()
    sort_order = parse_int(form.get("sort_order"), taxonomy.sort_order, -1000000, 1000000)
    is_active = form.get("is_active") == "on"
    status = (form.get("status") or "").strip()

    errors: List[str] = []
    if not name:
        errors.append("Name is required")
    if not slug_raw:
        errors.append("Slug is required")
    if not description:
        errors.append("Description is required")
    if not seo_title:
        errors.append("SEO title is required")
    if not seo_description:
        errors.append("SEO description is required")
    if status not in TAXONOMY_STATUSES:
        errors.append("Status must be draft, published, or archived")

    if errors:
        flash = '<div class="flash"><div class="error">' + ". ".join(errors) + "</div></div>"
        body = ADMIN_TAXONOMY_EDIT_BODY.format(
            flash=flash,
            action=f"/admin/taxonomies/edit/{html.escape(old_slug)}",
            type_industry_selected="selected" if type_val == "industry" else "",
            type_solution_selected="selected" if type_val == "solution" else "",
            type_technology_selected="selected" if type_val == "technology" else "",
            type_service_selected="selected" if type_val == "service" else "",
            sort_order=sort_order,
            is_active_checked="checked" if is_active else "",
            name=html.escape(name),
            slug=html.escape(slug_raw),
            description=html.escape(description),
            seo_title=html.escape(seo_title),
            seo_description=html.escape(seo_description),
            seo_h1=html.escape(seo_h1),
            canonical=html.escape(canonical),
            status_options=_status_options(status, TAXONOMY_STATUSES),
            updated_at=html.escape(taxonomy.updated_at),
        )
        return HTMLResponse(
            BASE_HTML.format(title=f"Edit taxonomy {old_slug}", head_extra="", body=body),
            status_code=400,
        )

    new_slug = slugify(slug_raw) if slug_raw else slugify(name)
    if new_slug != old_slug:
        new_slug = ensure_unique_taxonomy_slug(new_slug, type_=type_val, exclude_slug=old_slug)

    updated = update_taxonomy(
        old_slug,
        new_slug=new_slug,
        type=type_val,
        name=name,
        description=description,
        seo_title=seo_title,
        seo_description=seo_description,
        seo_h1=seo_h1,
        canonical=canonical,
        sort_order=sort_order,
        is_active=is_active,
        status=status,
    )
    if not updated:
        return PlainTextResponse("Not found", status_code=404)

    return RedirectResponse(url=f"/admin/taxonomies/edit/{quote(new_slug)}?saved=1", status_code=303)


async def admin_taxonomy_delete(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp

    slug = request.path_params["slug"]
    delete_taxonomy(slug)
    return RedirectResponse(url="/admin/taxonomies", status_code=303)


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


async def api_get_material(request: Request) -> Response:
    slug = request.path_params["slug"]
    material = get_material_by_slug(slug)
    if not material:
        return JSONResponse({"error": "not_found"}, status_code=404)

    if material.status != "published" and not (
        is_basic_auth_valid(request) or is_session_valid(request)
    ):
        return JSONResponse({"error": "unauthorized"}, status_code=401)

    return JSONResponse(material.to_dict())


def _ensure_text(value: Any) -> str:
    return str(value or "").strip()


def _parse_consent(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return _ensure_text(value).lower() in {"1", "true", "yes", "y", "да", "on"}


async def api_feedback(request: Request) -> Response:
    raw_data: Dict[str, Any] = {}
    uploads: list[UploadFile] = []
    content_type = request.headers.get("content-type", "")

    if "multipart/form-data" in content_type:
        form = await request.form()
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
            "securitySchemes": {"basicAuth": {"type": "http", "scheme": "basic"}},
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
                "MaterialSummary": {
                    "type": "object",
                    "required": [
                        "slug",
                        "title",
                        "description",
                        "tags",
                        "taxonomy_slugs",
                        "created_at",
                        "updated_at",
                    ],
                    "properties": {
                        "slug": {"type": "string"},
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "tags": {"type": "array", "items": {"type": "string"}},
                        "taxonomy_slugs": {"type": "array", "items": {"type": "string"}},
                        "cover_url": {"type": "string", "format": "uri"},
                        "created_at": {"type": "string"},
                        "updated_at": {"type": "string"},
                    },
                },
                "Material": {
                    "allOf": [
                        {"$ref": "#/components/schemas/MaterialSummary"},
                        {
                            "type": "object",
                            "properties": {
                                "content_html": {"type": "string"},
                                "media": {
                                    "type": "array",
                                    "items": {"$ref": "#/components/schemas/Media"},
                                },
                            },
                        },
                    ]
                },
                "PortfolioMaterial": {
                    "type": "object",
                    "required": [
                        "slug",
                        "title",
                        "summary",
                        "content_html",
                        "taxonomy_slugs",
                        "seo_title",
                        "seo_description",
                        "status",
                        "published_at",
                        "created_at",
                        "updated_at",
                    ],
                    "properties": {
                        "slug": {"type": "string"},
                        "title": {"type": "string"},
                        "summary": {"type": "string"},
                        "content_html": {"type": "string"},
                        "taxonomy_slugs": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Associated taxonomy slugs",
                        },
                        "seo_title": {"type": "string"},
                        "seo_description": {"type": "string"},
                        "status": {
                            "type": "string",
                            "enum": ["draft", "published", "archived"],
                        },
                        "published_at": {"type": "string"},
                        "created_at": {"type": "string"},
                        "updated_at": {"type": "string"},
                    },
                },
                "PostListResponse": {
                    "type": "object",
                    "required": [
                        "slug",
                        "title",
                        "summary",
                        "content_html",
                        "taxonomy_slugs",
                        "seo_title",
                        "seo_description",
                        "status",
                        "published_at",
                        "created_at",
                        "updated_at",
                    ],
                    "properties": {
                        "slug": {"type": "string"},
                        "title": {"type": "string"},
                        "summary": {"type": "string"},
                        "content_html": {"type": "string"},
                        "taxonomy_slugs": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Associated taxonomy slugs",
                        },
                        "seo_title": {"type": "string"},
                        "seo_description": {"type": "string"},
                        "status": {
                            "type": "string",
                            "enum": ["draft", "published", "archived"],
                        },
                        "published_at": {"type": "string"},
                        "created_at": {"type": "string"},
                        "updated_at": {"type": "string"},
                    },
                },
                "PostListResponse": {
                    "type": "object",
                    "required": ["slug", "title"],
                    "properties": {
                        "slug": {"type": "string"},
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "parent_slug": {"type": "string", "description": "Parent taxonomy slug"},
                    },
                },
                "Media": {
                    "type": "object",
                    "required": ["slug", "title", "url", "created_at"],
                    "properties": {
                        "slug": {"type": "string"},
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "url": {"type": "string", "format": "uri"},
                        "mime_type": {"type": "string"},
                        "created_at": {"type": "string"},
                        "updated_at": {"type": "string"},
                    },
                },
                "MaterialListResponse": {
                    "type": "object",
                    "required": ["page", "page_size", "total", "items"],
                    "properties": {
                        "page": {"type": "integer"},
                        "page_size": {"type": "integer"},
                        "total": {"type": "integer"},
                        "items": {"type": "array", "items": {"$ref": "#/components/schemas/MaterialSummary"}},
                    },
                },
                "MaterialDetailResponse": {
                    "type": "object",
                    "required": ["item"],
                    "properties": {"item": {"$ref": "#/components/schemas/Material"}},
                },
                "TaxonomyListResponse": {
                    "type": "object",
                    "required": ["page", "page_size", "total", "items"],
                    "properties": {
                        "page": {"type": "integer"},
                        "page_size": {"type": "integer"},
                        "total": {"type": "integer"},
                        "items": {"type": "array", "items": {"$ref": "#/components/schemas/Taxonomy"}},
                    },
                },
                "TaxonomyDetailResponse": {
                    "type": "object",
                    "required": ["item"],
                    "properties": {"item": {"$ref": "#/components/schemas/Taxonomy"}},
                },
                "MediaListResponse": {
                    "type": "object",
                    "required": ["page", "page_size", "total", "items"],
                    "properties": {
                        "page": {"type": "integer"},
                        "page_size": {"type": "integer"},
                        "total": {"type": "integer"},
                        "items": {"type": "array", "items": {"$ref": "#/components/schemas/Media"}},
                    },
                },
                "MediaDetailResponse": {
                    "type": "object",
                    "required": ["item"],
                    "properties": {"item": {"$ref": "#/components/schemas/Media"}},
                },
                "CreateMaterialRequest": {
                    "type": "object",
                    "required": ["title"],
                    "properties": {
                        "title": {"type": "string"},
                        "slug": {"type": "string"},
                        "description": {"type": "string"},
                        "content_html": {"type": "string"},
                        "tags": {"type": "array", "items": {"type": "string"}},
                        "taxonomy_slugs": {"type": "array", "items": {"type": "string"}},
                        "cover_url": {"type": "string", "format": "uri"},
                        "media_slugs": {"type": "array", "items": {"type": "string"}},
                    },
                },
                "UpdateMaterialRequest": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "slug": {"type": "string"},
                        "description": {"type": "string"},
                        "content_html": {"type": "string"},
                        "tags": {"type": "array", "items": {"type": "string"}},
                        "taxonomy_slugs": {"type": "array", "items": {"type": "string"}},
                        "cover_url": {"type": "string", "format": "uri"},
                        "media_slugs": {"type": "array", "items": {"type": "string"}},
                    },
                },
                "CreateTaxonomyRequest": {
                    "type": "object",
                    "required": ["title", "slug"],
                    "properties": {
                        "title": {"type": "string"},
                        "slug": {"type": "string"},
                        "description": {"type": "string"},
                        "parent_slug": {"type": "string"},
                    },
                },
                "UpdateTaxonomyRequest": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "slug": {"type": "string"},
                        "description": {"type": "string"},
                        "parent_slug": {"type": "string"},
                    },
                },
                "CreateMediaRequest": {
                    "type": "object",
                    "required": ["title", "url"],
                    "properties": {
                        "title": {"type": "string"},
                        "slug": {"type": "string"},
                        "description": {"type": "string"},
                        "url": {"type": "string", "format": "uri"},
                        "mime_type": {"type": "string"},
                    },
                },
                "UpdateMediaRequest": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "slug": {"type": "string"},
                        "description": {"type": "string"},
                        "url": {"type": "string", "format": "uri"},
                        "mime_type": {"type": "string"},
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
                "PortfolioMaterial": {
                    "type": "object",
                    "required": [
                        "slug",
                        "title",
                        "summary",
                        "content_html",
                        "taxonomy_slugs",
                        "seo_title",
                        "seo_description",
                        "status",
                        "published_at",
                        "created_at",
                        "updated_at",
                    ],
                    "properties": {
                        "slug": {"type": "string"},
                        "title": {"type": "string"},
                        "summary": {"type": "string"},
                        "content_html": {"type": "string"},
                        "taxonomy_slugs": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Associated taxonomy slugs",
                        },
                        "seo_title": {"type": "string"},
                        "seo_description": {"type": "string"},
                        "status": {
                            "type": "string",
                            "enum": ["draft", "published", "archived"],
                        },
                        "published_at": {"type": "string"},
                        "created_at": {"type": "string"},
                        "updated_at": {"type": "string"},
                    },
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
            },
        },
        "paths": {
            "/api/portfolio/materials": {
                "get": {
                    "summary": "List public portfolio materials",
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
                            "name": "tags",
                            "in": "query",
                            "description": "Optional tag filter (comma separated or repeated). Matches any tag provided.",
                            "schema": {"type": "string"},
                        },
                        {
                            "name": "taxonomy",
                            "in": "query",
                            "description": "Limit to a specific taxonomy slug (comma separated or repeated).",
                            "schema": {"type": "string"},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MaterialListResponse"}
                                }
                            },
                        }
                    },
                }
            },
            "/api/portfolio/materials/{slug}": {
                "get": {
                    "summary": "Get public portfolio material",
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MaterialDetailResponse"}
                                }
                            },
                        },
                        "404": {"description": "Not Found"},
                    },
                }
            },
            "/api/portfolio/taxonomies": {
                "get": {
                    "summary": "List public portfolio taxonomies",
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
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/TaxonomyListResponse"}
                                }
                            },
                        }
                    },
                }
            },
            "/api/portfolio/taxonomies/{slug}": {
                "get": {
                    "summary": "Get public portfolio taxonomy",
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/TaxonomyDetailResponse"}
                                }
                            },
                        },
                        "404": {"description": "Not Found"},
                    },
                }
            },
            "/api/portfolio/media": {
                "get": {
                    "summary": "List public media assets",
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
                            "name": "tags",
                            "in": "query",
                            "description": "Optional tag filter (comma separated or repeated). Matches any tag provided.",
                            "schema": {"type": "string"},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MediaListResponse"}
                                }
                            },
                        }
                    },
                }
            },
            "/api/portfolio/media/{slug}": {
                "get": {
                    "summary": "Get public media asset",
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MediaDetailResponse"}
                                }
                            },
                        },
                        "404": {"description": "Not Found"},
                    },
                }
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
            "/media/{slug}": {
                "get": {
                    "summary": "Get portfolio material by slug",
                    "description": "Returns published portfolio material content. Draft and archived items are available with Basic Auth.",
                    "parameters": [
                        {
                            "name": "slug",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PortfolioMaterial"}}},
                        },
                        "404": {"description": "Not found"},
                    },
                    "security": [{"basicAuth": []}],
                }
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
                    "responses": {"200": {"description": "OK"}, "401": {"description": "Unauthorized"}, "404": {"description": "Not Found"}},
                },
            },
            "/api/admin/portfolio/materials": {
                "get": {
                    "summary": "List portfolio materials (admin)",
                    "security": [{"basicAuth": []}],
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
                            "description": "Search by title, description, or slug.",
                            "schema": {"type": "string"},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MaterialListResponse"}
                                }
                            },
                        },
                        "401": {"description": "Unauthorized"},
                    },
                },
                "post": {
                    "summary": "Create portfolio material",
                    "security": [{"basicAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/CreateMaterialRequest"}}},
                    },
                    "responses": {
                        "201": {
                            "description": "Created",
                            "content": {
                                "application/json": {"schema": {"$ref": "#/components/schemas/MaterialDetailResponse"}}
                            },
                        },
                        "400": {"description": "Bad Request"},
                        "401": {"description": "Unauthorized"},
                    },
                },
            },
            "/api/admin/portfolio/materials/{slug}": {
                "get": {
                    "summary": "Get portfolio material (admin)",
                    "security": [{"basicAuth": []}],
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MaterialDetailResponse"}
                                }
                            },
                        },
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
                "put": {
                    "summary": "Update portfolio material",
                    "security": [{"basicAuth": []}],
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UpdateMaterialRequest"}}},
                    },
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MaterialDetailResponse"}
                                }
                            },
                        },
                        "400": {"description": "Bad Request"},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
                "delete": {
                    "summary": "Delete portfolio material",
                    "security": [{"basicAuth": []}],
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {"description": "OK"},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
            },
            "/api/admin/portfolio/taxonomies": {
                "get": {
                    "summary": "List portfolio taxonomies (admin)",
                    "security": [{"basicAuth": []}],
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
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/TaxonomyListResponse"}
                                }
                            },
                        },
                        "401": {"description": "Unauthorized"},
                    },
                },
                "post": {
                    "summary": "Create portfolio taxonomy",
                    "security": [{"basicAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/CreateTaxonomyRequest"}}},
                    },
                    "responses": {
                        "201": {
                            "description": "Created",
                            "content": {
                                "application/json": {"schema": {"$ref": "#/components/schemas/TaxonomyDetailResponse"}}
                            },
                        },
                        "400": {"description": "Bad Request"},
                        "401": {"description": "Unauthorized"},
                    },
                },
            },
            "/api/admin/portfolio/taxonomies/{slug}": {
                "get": {
                    "summary": "Get portfolio taxonomy (admin)",
                    "security": [{"basicAuth": []}],
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/TaxonomyDetailResponse"}
                                }
                            },
                        },
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
                "put": {
                    "summary": "Update portfolio taxonomy",
                    "security": [{"basicAuth": []}],
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UpdateTaxonomyRequest"}}},
                    },
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/TaxonomyDetailResponse"}
                                }
                            },
                        },
                        "400": {"description": "Bad Request"},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
                "delete": {
                    "summary": "Delete portfolio taxonomy",
                    "security": [{"basicAuth": []}],
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {"description": "OK"},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
            },
            "/api/admin/portfolio/media": {
                "get": {
                    "summary": "List media assets (admin)",
                    "security": [{"basicAuth": []}],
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
                            "description": "Search by title or slug.",
                            "schema": {"type": "string"},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MediaListResponse"}
                                }
                            },
                        },
                        "401": {"description": "Unauthorized"},
                    },
                },
                "post": {
                    "summary": "Create media asset",
                    "security": [{"basicAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/CreateMediaRequest"}}},
                    },
                    "responses": {
                        "201": {
                            "description": "Created",
                            "content": {
                                "application/json": {"schema": {"$ref": "#/components/schemas/MediaDetailResponse"}}
                            },
                        },
                        "400": {"description": "Bad Request"},
                        "401": {"description": "Unauthorized"},
                    },
                },
            },
            "/media/{slug}": {
                "get": {
                    "summary": "Get portfolio material by slug",
                    "description": "Returns published portfolio material content. Draft and archived items are available with Basic Auth.",
                    "parameters": [
                        {
                            "name": "slug",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PortfolioMaterial"}}},
                        },
                        "404": {"description": "Not found"},
                    },
                    "security": [{"basicAuth": []}],
                }
            },
            "/api/posts/{slug}": {
                "get": {
                    "summary": "Get media asset (admin)",
                    "security": [{"basicAuth": []}],
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MediaDetailResponse"}
                                }
                            },
                        },
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
                "put": {
                    "summary": "Update media asset",
                    "security": [{"basicAuth": []}],
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UpdateMediaRequest"}}},
                    },
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MediaDetailResponse"}
                                }
                            },
                        },
                        "400": {"description": "Bad Request"},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
                "delete": {
                    "summary": "Delete media asset",
                    "security": [{"basicAuth": []}],
                    "parameters": [
                        {"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {"description": "OK"},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Not Found"},
                    },
                },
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


def _material_filters_from_request(request: Request) -> Dict[str, Any]:
    filters: Dict[str, Any] = {}

    def _collect_values(*names: str) -> List[str]:
        collected: List[str] = []
        for name in names:
            collected.extend([t.strip() for t in request.query_params.getlist(name) if t.strip()])
            raw = (request.query_params.get(name) or "").strip()
            collected.extend([part.strip() for part in raw.split(",") if part.strip()])
        return [val for val in collected if val]

    taxonomy_filters: List[str] = []
    # Support both singular and plural query params (with or without [] suffix)
    for names in (
        ("industry", "industries", "industries[]"),
        ("solution", "solutions", "solutions[]"),
        ("technology", "technologies", "technologies[]"),
        ("service", "services", "services[]"),
    ):
        values = _collect_values(*names)
        if values:
            taxonomy_filters.extend(values)

    tags = _collect_values("tags")
    taxonomy_filters.extend(tags)

    explicit_taxonomy = _collect_values("taxonomy")
    taxonomy_filters.extend(explicit_taxonomy)

    if taxonomy_filters:
        filters["taxonomy_slugs"] = taxonomy_filters

    q_type = _collect_values("type")
    if q_type:
        filters["type"] = q_type if len(q_type) > 1 else q_type[0]

    return filters


async def api_public_taxonomies(request: Request) -> Response:
    type_param = (request.query_params.get("type") or "").strip() or None
    items = list_taxonomies(active_only=True, type_=type_param)
    return JSONResponse([t.to_dict() for t in items])


async def api_public_materials(request: Request) -> Response:
    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE)
    q = (request.query_params.get("q") or "").strip()
    filters = _material_filters_from_request(request)
    items, total = list_materials(page=page, page_size=page_size, filters=filters, include_unpublished=False, q=q)
    body = {
        "page": page,
        "page_size": page_size,
        "total": total,
        "items": [m.to_summary() for m in items],
    }
    return JSONResponse(body)


async def api_public_material_detail(request: Request) -> Response:
    slug = request.path_params["slug"]
    material = get_material(slug, published_only=True)
    if not material:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse(material.to_dict())


async def api_public_taxonomy_detail(request: Request) -> Response:
    type_ = request.path_params["type"]
    slug = request.path_params["slug"]
    item = get_taxonomy(slug)
    if not item or (type_ and not item.slug.startswith(f"{type_}-")) or not item.is_active:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse(item.to_dict())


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


async def api_admin_create_material(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp
    data = await request.json()
    try:
        material = create_material(data)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(material.to_dict(), status_code=201)


async def api_admin_update_material(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp
    data = await request.json()
    slug = request.path_params["slug"]
    try:
        updated = update_material(slug, data)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if not updated:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse(updated.to_dict())


async def api_admin_delete_material(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp
    slug = request.path_params["slug"]
    deleted = delete_material(slug)
    if not deleted:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse({"ok": True})


async def api_admin_list_materials(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp
    page = parse_int(request.query_params.get("page"), 1, 1, 10_000)
    page_size = parse_int(request.query_params.get("page_size"), DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE)
    filters = _material_filters_from_request(request)
    q = (request.query_params.get("q") or "").strip()
    items, total = list_materials(page=page, page_size=page_size, filters=filters, include_unpublished=True, q=q)
    return JSONResponse({"page": page, "page_size": page_size, "total": total, "items": [m.to_dict() for m in items]})


async def api_admin_create_taxonomy(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp
    data = await request.json()
    try:
        item = create_taxonomy(data)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(item.to_dict(), status_code=201)


async def api_admin_update_taxonomy(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp
    data = await request.json()
    taxonomy_id = parse_int(request.path_params["taxonomy_id"], 0, 0, 1_000_000)
    try:
        item = update_taxonomy(taxonomy_id, data)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if not item:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse(item.to_dict())


async def api_admin_delete_taxonomy(request: Request) -> Response:
    auth_resp = require_admin(request)
    if auth_resp:
        return auth_resp
    taxonomy_id = parse_int(request.path_params["taxonomy_id"], 0, 0, 1_000_000)
    try:
        deleted = delete_taxonomy(taxonomy_id)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if not deleted:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse({"ok": True})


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
    "admin_list",
    "admin_new",
    "admin_new_post",
    "admin_edit",
    "admin_edit_post",
    "admin_delete",
    "view_post",
    "openapi_schema",
    "swagger_ui_html",
    "serve_openapi",
    "swagger_ui",
    "api_feedback",
    "api_list_posts",
    "api_get_post",
    "api_create_post",
    "api_update_post",
    "api_delete_post",
]
