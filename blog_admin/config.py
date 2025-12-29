from __future__ import annotations

import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("BLOG_DATA_DIR", "./posts")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)

ADMIN_USER = os.environ.get("BLOG_ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("BLOG_ADMIN_PASS", "admin")

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 10
DEFAULT_PORT = 8001

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_USER_ID = os.environ.get("TELEGRAM_USER_ID")
TELEGRAM_API_BASE = os.environ.get("TELEGRAM_API_BASE", "https://api.telegram.org")
MAX_FEEDBACK_FILE_SIZE = 30 * 1024 * 1024
