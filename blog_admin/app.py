from __future__ import annotations

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import RedirectResponse
from starlette.routing import Route

from .db import init_db
from . import config

init_db()
from . import routes

routes_list = [
    Route("/", lambda request: RedirectResponse("/admin", status_code=303), methods=["GET"]),
    Route("/admin/login", routes.admin_login, methods=["GET", "POST"]),
    Route("/admin/logout", routes.admin_logout, methods=["GET"]),
    Route("/admin", routes.admin_list, methods=["GET"]),
    Route("/admin/new", routes.admin_new, methods=["GET"]),
    Route("/admin/new", routes.admin_new_post, methods=["POST"]),
    Route("/admin/edit/{slug:str}", routes.admin_edit, methods=["GET"]),
    Route("/admin/edit/{slug:str}", routes.admin_edit_post, methods=["POST"]),
    Route("/admin/delete/{slug:str}", routes.admin_delete, methods=["GET"]),
    Route("/admin/materials", routes.admin_material_list, methods=["GET"]),
    Route("/admin/materials/new", routes.admin_material_new, methods=["GET"]),
    Route("/admin/materials/new", routes.admin_material_new_post, methods=["POST"]),
    Route(
        "/admin/materials/edit/{slug:str}", routes.admin_material_edit, methods=["GET"]
    ),
    Route(
        "/admin/materials/edit/{slug:str}", routes.admin_material_edit_post, methods=["POST"]
    ),
    Route(
        "/admin/materials/delete/{slug:str}", routes.admin_material_delete, methods=["GET"]
    ),
    Route("/admin/taxonomies", routes.admin_taxonomy_list, methods=["GET"]),
    Route("/admin/taxonomies/new", routes.admin_taxonomy_new, methods=["GET"]),
    Route("/admin/taxonomies/new", routes.admin_taxonomy_new_post, methods=["POST"]),
    Route(
        "/admin/taxonomies/edit/{slug:str}", routes.admin_taxonomy_edit, methods=["GET"]
    ),
    Route(
        "/admin/taxonomies/edit/{slug:str}", routes.admin_taxonomy_edit_post, methods=["POST"]
    ),
    Route(
        "/admin/taxonomies/delete/{slug:str}", routes.admin_taxonomy_delete, methods=["GET"]
    ),
    Route("/p/{slug:str}", routes.view_post, methods=["GET"]),
    Route("/openapi.json", routes.serve_openapi, methods=["GET"]),
    Route("/docs", routes.swagger_ui, methods=["GET"]),
    Route("/api/feedback", routes.api_feedback, methods=["POST"]),
    Route("/api/search", routes.api_search_posts, methods=["GET"]),
    Route("/api/posts", routes.api_list_posts, methods=["GET"]),
    Route("/api/posts", routes.api_create_post, methods=["POST"]),
    Route("/api/posts/{slug:str}", routes.api_get_post, methods=["GET"]),
    Route("/api/posts/{slug:str}", routes.api_update_post, methods=["PUT"]),
    Route("/api/posts/{slug:str}", routes.api_delete_post, methods=["DELETE"]),
    Route("/media/{slug:str}", routes.api_get_material, methods=["GET"]),
]

middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ALLOWED_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )
]

app = Starlette(debug=True, routes=routes_list, middleware=middleware)
