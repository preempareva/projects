"""Redis-backed tool result cache with in-memory fallback.

Cache key: ``tcache:{tenant_id}:{tool_name}:{args_hash}``
TTL: configurable, default 300 seconds (5 minutes).
"""
import hashlib
import json
import logging
from typing import Any, Optional

logger = logging.getLogger("apex")

_CACHE_PREFIX = "tcache"


def _args_hash(arguments: dict) -> str:
    """Stable hash of tool arguments dict."""
    canonical = json.dumps(arguments, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def _cache_key(tenant_id: str, tool_name: str, arguments: dict) -> str:
    return f"{_CACHE_PREFIX}:{tenant_id}:{tool_name}:{_args_hash(arguments)}"


class ToolResultCache:
    def __init__(self, redis_client, default_ttl: int = 300):
        self._redis = redis_client
        self.default_ttl = default_ttl

    def get(self, tenant_id: str, tool_name: str, arguments: dict) -> Optional[Any]:
        key = _cache_key(tenant_id, tool_name, arguments)
        try:
            raw = self._redis.get(key)
            if raw is None:
                return None
            result = json.loads(raw)
            logger.debug("[Cache] HIT  %s/%s", tool_name, key[-8:])
            return result
        except Exception as exc:
            logger.warning("[Cache] Get error for %s: %s", tool_name, exc)
            return None

    def set(self, tenant_id: str, tool_name: str, arguments: dict,
            result: Any, ttl: Optional[int] = None) -> None:
        key = _cache_key(tenant_id, tool_name, arguments)
        effective_ttl = ttl if ttl is not None else self.default_ttl
        try:
            self._redis.set(key, json.dumps(result, default=str), ex=effective_ttl)
            logger.debug("[Cache] SET  %s/%s (ttl=%ds)", tool_name, key[-8:], effective_ttl)
        except Exception as exc:
            logger.warning("[Cache] Set error for %s: %s", tool_name, exc)

    def invalidate(self, tenant_id: str, tool_name: str | None = None) -> None:
        pattern = f"{_CACHE_PREFIX}:{tenant_id}:{tool_name or '*'}:*"
        try:
            keys = self._redis.keys(pattern)
            for key in keys:
                self._redis.delete(key)
            if keys:
                logger.info("[Cache] Invalidated %d key(s) matching %s", len(keys), pattern)
        except Exception as exc:
            logger.warning("[Cache] Invalidate error: %s", exc)
