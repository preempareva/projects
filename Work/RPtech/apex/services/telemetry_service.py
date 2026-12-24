"""Usage telemetry — per-session query counts, response times, model calls."""
from __future__ import annotations

import json
import logging
import time

logger = logging.getLogger("apex")

_TTL_SECONDS = 86400  # 24 hours — stats expire after a day
_GLOBAL_TTL = 2592000  # 30 days for aggregate totals


def _session_key(session_token: str) -> str:
    return f"telem:session:{session_token}"


def _global_key(tenant_id: str) -> str:
    return f"telem:global:{tenant_id}"


class TelemetryService:
    """Record and surface assistant usage metrics."""

    def __init__(self, redis_client):
        self._redis = redis_client

    # ── internal ───────────────────────────────────────────────────────────

    def _load(self, key: str) -> dict:
        try:
            raw = self._redis.get(key)
            if raw:
                return json.loads(raw)
        except Exception as exc:
            logger.warning("[Telemetry] load error: %s", exc)
        return {}

    def _save(self, key: str, data: dict, ttl: int) -> None:
        try:
            self._redis.set(key, json.dumps(data, ensure_ascii=False), ex=ttl)
        except Exception as exc:
            logger.warning("[Telemetry] save error: %s", exc)

    # ── public API ─────────────────────────────────────────────────────────

    def record_query(
        self,
        session_token: str,
        tenant_id: str,
        response_ms: float,
        model_called: bool = True,
        tool_used: str | None = None,
    ) -> None:
        """Record one query event at both session and global scope."""
        now = time.time()

        # Session-level stats
        s = self._load(_session_key(session_token))
        s.setdefault("query_count", 0)
        s.setdefault("model_calls", 0)
        s.setdefault("total_ms", 0.0)
        s.setdefault("tools_used", {})
        s.setdefault("first_query_at", now)
        s["query_count"] += 1
        s["model_calls"] += 1 if model_called else 0
        s["total_ms"] += response_ms
        s["last_query_at"] = now
        if tool_used:
            s["tools_used"][tool_used] = s["tools_used"].get(tool_used, 0) + 1
        self._save(_session_key(session_token), s, _TTL_SECONDS)

        # Global tenant totals
        g = self._load(_global_key(tenant_id))
        g.setdefault("query_count", 0)
        g.setdefault("model_calls", 0)
        g.setdefault("total_ms", 0.0)
        g["query_count"] += 1
        g["model_calls"] += 1 if model_called else 0
        g["total_ms"] += response_ms
        g["last_query_at"] = now
        self._save(_global_key(tenant_id), g, _GLOBAL_TTL)

    def get_session_stats(self, session_token: str) -> dict:
        s = self._load(_session_key(session_token))
        count = s.get("query_count", 0)
        return {
            "query_count": count,
            "model_calls": s.get("model_calls", 0),
            "avg_response_ms": round(s.get("total_ms", 0) / count, 1) if count else 0,
            "tools_used": s.get("tools_used", {}),
        }

    def get_global_stats(self, tenant_id: str) -> dict:
        g = self._load(_global_key(tenant_id))
        count = g.get("query_count", 0)
        return {
            "total_queries": count,
            "total_model_calls": g.get("model_calls", 0),
            "avg_response_ms": round(g.get("total_ms", 0) / count, 1) if count else 0,
            "last_query_at": g.get("last_query_at"),
        }
