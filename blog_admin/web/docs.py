from __future__ import annotations

from typing import Any, Dict

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from ..config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE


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


__all__ = ["openapi_schema", "swagger_ui_html", "serve_openapi", "swagger_ui"]
