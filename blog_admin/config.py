from __future__ import annotations

import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("BLOG_DATA_DIR", "./posts")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)

UPLOAD_DIR = Path(os.environ.get("BLOG_UPLOAD_DIR", DATA_DIR / "uploads")).resolve()
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ADMIN_USER = os.environ.get("BLOG_ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("BLOG_ADMIN_PASS", "admin")

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 10
DEFAULT_PORT = 8001

# Base URL for building public links to uploaded assets (e.g. "https://api.example.com").
# If unset, upload links will remain relative (e.g. "/uploads/abc.png").
PUBLIC_BASE_URL = os.environ.get("BLOG_PUBLIC_BASE_URL", "").rstrip("/")

S3_ENDPOINT_URL = os.environ.get("BLOG_S3_ENDPOINT_URL", "").rstrip("/")
S3_BUCKET = os.environ.get("BLOG_S3_BUCKET", "")
S3_ACCESS_KEY = os.environ.get("BLOG_S3_ACCESS_KEY", "")
S3_SECRET_KEY = os.environ.get("BLOG_S3_SECRET_KEY", "")
S3_REGION = os.environ.get("BLOG_S3_REGION", "")
S3_PUBLIC_BASE_URL = os.environ.get("BLOG_S3_PUBLIC_BASE_URL", "").rstrip("/")
S3_UPLOAD_PREFIX = os.environ.get("BLOG_S3_UPLOAD_PREFIX", UPLOAD_DIR.name).strip("/")
S3_ENABLED = all([S3_ENDPOINT_URL, S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY])

JWT_SECRET = os.environ.get("BLOG_JWT_SECRET", "change-me")
JWT_EXPIRES_SECONDS = int(os.environ.get("BLOG_JWT_EXPIRES", 60 * 60))

CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "BLOG_CORS_ORIGINS",
        "https://tevenix.ru,https://www.tevenix.ru,https://tevenix.com,https://www.tevenix.com,https://api.tevenix.com",
    ).split(",")
    if origin.strip()
]

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_USER_ID = os.environ.get("TELEGRAM_USER_ID")
TELEGRAM_API_BASE = os.environ.get("TELEGRAM_API_BASE", "https://api.telegram.org")
MAX_FEEDBACK_FILE_SIZE = 30 * 1024 * 1024
MAX_UPLOAD_PART_SIZE = int(os.environ.get("BLOG_MAX_PART_SIZE", 30 * 1024 * 1024))
