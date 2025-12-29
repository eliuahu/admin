from __future__ import annotations

import logging
from typing import Optional

import httpx
from starlette.datastructures import UploadFile

from .config import (
    MAX_FEEDBACK_FILE_SIZE,
    TELEGRAM_API_BASE,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_USER_ID,
)

logger = logging.getLogger(__name__)


class TelegramError(Exception):
    pass


def _ensure_configured() -> None:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_USER_ID:
        raise TelegramError("telegram_not_configured")


async def send_telegram_message(text: str) -> None:
    _ensure_configured()
    url = f"{TELEGRAM_API_BASE}/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(url, data={"chat_id": TELEGRAM_USER_ID, "text": text})
            resp.raise_for_status()
            payload = resp.json()
            if not payload.get("ok"):
                raise TelegramError("telegram_api_error")
    except httpx.HTTPError as exc:
        logger.exception("Failed to send Telegram message")
        raise TelegramError("telegram_http_error") from exc


async def send_telegram_document(upload: UploadFile, caption: Optional[str] = None) -> None:
    _ensure_configured()
    url = f"{TELEGRAM_API_BASE}/bot{TELEGRAM_BOT_TOKEN}/sendDocument"

    content = await upload.read()
    if len(content) > MAX_FEEDBACK_FILE_SIZE:
        raise TelegramError("file_too_large")

    files = {
        "document": (
            upload.filename or "attachment",
            content,
            upload.content_type or "application/octet-stream",
        )
    }
    data = {"chat_id": TELEGRAM_USER_ID}
    if caption:
        data["caption"] = caption

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(url, data=data, files=files)
            resp.raise_for_status()
            payload = resp.json()
            if not payload.get("ok"):
                raise TelegramError("telegram_api_error")
    except httpx.HTTPError as exc:
        logger.exception("Failed to send Telegram document")
        raise TelegramError("telegram_http_error") from exc


__all__ = ["send_telegram_message", "send_telegram_document", "TelegramError"]
