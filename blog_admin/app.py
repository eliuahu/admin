from __future__ import annotations

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import RedirectResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .db import init_db
from . import config
from .utils import migrate_local_uploads_to_s3

init_db()
from . import routes

routes_list = [
    Route("/", lambda request: RedirectResponse("/admin", status_code=303), methods=["GET"]),
    Route("/admin/login", routes.admin_login, methods=["GET", "POST"]),
    Route("/admin/logout", routes.admin_logout, methods=["GET"]),
    Route("/admin", routes.admin_list, methods=["GET"]),
    Route("/admin/uploads", routes.admin_uploads, methods=["GET"]),
    Route("/admin/uploads", routes.admin_uploads_post, methods=["POST"]),
    Route("/admin/new", routes.admin_new, methods=["GET"]),
    Route("/admin/new", routes.admin_new_post, methods=["POST"]),
    Route("/admin/edit/{slug:str}", routes.admin_edit, methods=["GET"]),
    Route("/admin/edit/{slug:str}", routes.admin_edit_post, methods=["POST"]),
    Route("/admin/edit/{slug:str}/download", routes.admin_download_post_html, methods=["GET"]),
    Route("/admin/portfolio", routes.admin_portfolio_list, methods=["GET"]),
    Route("/admin/portfolio/new", routes.admin_portfolio_new, methods=["GET"]),
    Route("/admin/portfolio/new", routes.admin_portfolio_new_post, methods=["POST"]),
    Route("/admin/portfolio/{slug:str}", routes.admin_portfolio_edit, methods=["GET"]),
    Route("/admin/portfolio/{slug:str}", routes.admin_portfolio_edit_post, methods=["POST"]),
    Route(
        "/admin/portfolio/{slug:str}/download",
        routes.admin_download_portfolio_html,
        methods=["GET"],
    ),
    Route("/admin/portfolio/{slug:str}/delete", routes.admin_portfolio_delete, methods=["GET"]),
    Route("/admin/delete/{slug:str}", routes.admin_delete, methods=["GET"]),
    Route("/p/{slug:str}", routes.view_post, methods=["GET"]),
    Route("/openapi.json", routes.serve_openapi, methods=["GET"]),
    Route("/docs", routes.swagger_ui, methods=["GET"]),
    Route("/api/feedback", routes.api_feedback, methods=["POST"]),
    Route("/api/auth/token", routes.api_issue_token, methods=["POST"]),
    Route("/api/search", routes.api_search_posts, methods=["GET"]),
    Route("/api/posts", routes.api_list_posts, methods=["GET"]),
    Route("/api/posts", routes.api_create_post, methods=["POST"]),
    Route("/api/posts/{slug:str}", routes.api_get_post, methods=["GET"]),
    Route("/api/posts/{slug:str}", routes.api_update_post, methods=["PUT"]),
    Route("/api/posts/{slug:str}", routes.api_delete_post, methods=["DELETE"]),
    Route("/api/uploads", routes.api_list_uploads, methods=["GET"]),
    Route("/api/uploads", routes.api_create_upload, methods=["POST"]),
    Route("/api/portfolio-materials", routes.api_list_portfolio_materials, methods=["GET"]),
    Route("/api/portfolio-materials", routes.api_create_portfolio_material, methods=["POST"]),
    Route("/api/portfolio-materials/{slug:str}", routes.api_get_portfolio_material, methods=["GET"]),
    Route("/api/portfolio-materials/{slug:str}", routes.api_update_portfolio_material, methods=["PUT"]),
    Route("/api/portfolio-materials/{slug:str}", routes.api_delete_portfolio_material, methods=["DELETE"]),
    Route("/api/lists/industries", routes.api_list_industries, methods=["GET"]),
    Route("/api/lists/technologies", routes.api_list_technologies, methods=["GET"]),
    Route("/api/lists/solutions", routes.api_list_solutions, methods=["GET"]),
    Route("/api/lists/services", routes.api_list_services, methods=["GET"]),
    Mount(
        f"/{config.UPLOAD_DIR.name}",
        app=StaticFiles(directory=config.UPLOAD_DIR),
        name="uploads",
    ),
]

middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ALLOWED_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )
]

startup = [migrate_local_uploads_to_s3] if config.S3_ENABLED else []
app = Starlette(debug=True, routes=routes_list, middleware=middleware, on_startup=startup)
