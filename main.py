"""Entrypoint for the Mini Blog admin app.

The Starlette application now lives in :mod:`blog_admin`. Run it with
``uvicorn blog_admin:app`` or use ``make run``. See README.md for details.
"""

from blog_admin import app

__all__ = ["app"]
