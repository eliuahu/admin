from __future__ import annotations

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import RedirectResponse
from starlette.routing import Route

from .db import init_db
from .web import ROUTES

routes_list = [
    Route("/", lambda request: RedirectResponse("/admin", status_code=303), methods=["GET"]),
    *ROUTES,
]

middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
]

init_db()
app = Starlette(debug=True, routes=routes_list, middleware=middleware)
