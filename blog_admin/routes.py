from __future__ import annotations

from .web.admin_handlers import (
    admin_delete,
    admin_edit,
    admin_edit_post,
    admin_list,
    admin_login,
    admin_logout,
    admin_new,
    admin_new_post,
    view_post,
)
from .web.api_handlers import (
    api_create_post,
    api_delete_post,
    api_get_post,
    api_list_posts,
    api_search_posts,
    api_update_post,
)
from .web.docs import openapi_schema, serve_openapi, swagger_ui, swagger_ui_html

__all__ = [
    "admin_list",
    "admin_new",
    "admin_new_post",
    "admin_edit",
    "admin_edit_post",
    "admin_delete",
    "view_post",
    "admin_login",
    "admin_logout",
    "api_list_posts",
    "api_get_post",
    "api_create_post",
    "api_update_post",
    "api_delete_post",
    "api_search_posts",
    "openapi_schema",
    "swagger_ui_html",
    "serve_openapi",
    "swagger_ui",
]
