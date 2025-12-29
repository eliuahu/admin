from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Dict, Optional

import redis

CACHE_URL = os.environ.get("BLOG_CACHE_URL", "")
CACHE_TTL = int(os.environ.get("BLOG_CACHE_TTL", "60"))


class CacheBackend:
    def get(self, key: str) -> Optional[Any]:
        raise NotImplementedError

    def set(self, key: str, value: Any, *, ttl: int) -> None:
        raise NotImplementedError

    def delete(self, key: str) -> None:
        raise NotImplementedError

    def invalidate_prefix(self, prefix: str) -> None:
        raise NotImplementedError


class MemoryCache(CacheBackend):
    def __init__(self) -> None:
        self._store: Dict[str, Any] = {}
        self._expirations: Dict[str, float] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            if key not in self._store:
                return None
            expires_at = self._expirations.get(key, 0)
            if expires_at and expires_at < time.time():
                self._store.pop(key, None)
                self._expirations.pop(key, None)
                return None
            return self._store[key]

    def set(self, key: str, value: Any, *, ttl: int) -> None:
        expires_at = time.time() + ttl if ttl else 0
        with self._lock:
            self._store[key] = value
            self._expirations[key] = expires_at

    def delete(self, key: str) -> None:
        with self._lock:
            self._store.pop(key, None)
            self._expirations.pop(key, None)

    def invalidate_prefix(self, prefix: str) -> None:
        with self._lock:
            for key in list(self._store.keys()):
                if key.startswith(prefix):
                    self._store.pop(key, None)
                    self._expirations.pop(key, None)


class RedisCache(CacheBackend):
    def __init__(self, url: str) -> None:
        self.client = redis.Redis.from_url(url)

    def get(self, key: str) -> Optional[Any]:
        raw = self.client.get(key)
        if raw is None:
            return None
        return json.loads(raw)

    def set(self, key: str, value: Any, *, ttl: int) -> None:
        payload = json.dumps(value)
        self.client.setex(key, ttl, payload)

    def delete(self, key: str) -> None:
        self.client.delete(key)

    def invalidate_prefix(self, prefix: str) -> None:
        cursor = 0
        pattern = f"{prefix}*"
        while True:
            cursor, keys = self.client.scan(cursor=cursor, match=pattern, count=500)
            if keys:
                self.client.delete(*keys)
            if cursor == 0:
                break


def _select_backend() -> CacheBackend:
    if CACHE_URL:
        return RedisCache(CACHE_URL)
    return MemoryCache()


cache: CacheBackend = _select_backend()

__all__ = ["cache", "CACHE_TTL", "CACHE_URL", "CacheBackend"]
