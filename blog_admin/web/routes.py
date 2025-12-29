from __future__ import annotations

from starlette.routing import Route

from . import admin_handlers, api_handlers, docs


ROUTES = [
    Route("/admin/login", admin_handlers.admin_login, methods=["GET", "POST"]),
    Route("/admin/logout", admin_handlers.admin_logout, methods=["GET"]),
    Route("/admin", admin_handlers.admin_list, methods=["GET"]),
    Route("/admin/new", admin_handlers.admin_new, methods=["GET"]),
    Route("/admin/new", admin_handlers.admin_new_post, methods=["POST"]),
    Route("/admin/edit/{slug:str}", admin_handlers.admin_edit, methods=["GET"]),
    Route("/admin/edit/{slug:str}", admin_handlers.admin_edit_post, methods=["POST"]),
    Route("/admin/delete/{slug:str}", admin_handlers.admin_delete, methods=["GET"]),
    Route("/p/{slug:str}", admin_handlers.view_post, methods=["GET"]),
    Route("/openapi.json", docs.serve_openapi, methods=["GET"]),
    Route("/docs", docs.swagger_ui, methods=["GET"]),
    Route("/api/search", api_handlers.api_search_posts, methods=["GET"]),
    Route("/api/posts", api_handlers.api_list_posts, methods=["GET"]),
    Route("/api/posts", api_handlers.api_create_post, methods=["POST"]),
    Route("/api/posts/{slug:str}", api_handlers.api_get_post, methods=["GET"]),
    Route("/api/posts/{slug:str}", api_handlers.api_update_post, methods=["PUT"]),
    Route("/api/posts/{slug:str}", api_handlers.api_delete_post, methods=["DELETE"]),
]


__all__ = ["ROUTES"]
