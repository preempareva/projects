"""Quick Actions — user-pinned/saved queries stored in Redis."""
from __future__ import annotations

import json
import logging
import time
import uuid

logger = logging.getLogger("apex")

_MAX_ACTIONS = 20
_TTL_SECONDS = 2592000  # 30 days


def _key(user_key: str) -> str:
    return f"qa:{user_key}:list"


class QuickActionsService:
    """Persist and retrieve a user's saved quick-action queries."""

    def __init__(self, redis_client):
        self._redis = redis_client

    # ── helpers ────────────────────────────────────────────────────────────

    def _load(self, user_key: str) -> list[dict]:
        try:
            raw = self._redis.get(_key(user_key))
            if raw:
                return json.loads(raw)
        except Exception as exc:
            logger.warning("[QA] load error: %s", exc)
        return []

    def _save(self, user_key: str, actions: list[dict]) -> None:
        try:
            self._redis.set(
                _key(user_key),
                json.dumps(actions, ensure_ascii=False),
                ex=_TTL_SECONDS,
            )
        except Exception as exc:
            logger.warning("[QA] save error: %s", exc)

    # ── public API ─────────────────────────────────────────────────────────

    def list_actions(self, user_key: str) -> list[dict]:
        """Return all saved quick actions for a user."""
        return self._load(user_key)

    def save_action(self, user_key: str, label: str, query: str, module: str = "sales") -> dict:
        """Save a new quick action. Caps at _MAX_ACTIONS."""
        actions = self._load(user_key)
        if len(actions) >= _MAX_ACTIONS:
            return {"error": f"Maximum {_MAX_ACTIONS} quick actions reached."}

        action = {
            "id": uuid.uuid4().hex[:12],
            "label": label[:80],
            "query": query[:400],
            "module": module,
            "created_at": int(time.time()),
        }
        actions.append(action)
        self._save(user_key, actions)
        return action

    def delete_action(self, user_key: str, action_id: str) -> bool:
        """Delete a quick action by id. Returns True if found and removed."""
        actions = self._load(user_key)
        new_actions = [a for a in actions if a.get("id") != action_id]
        if len(new_actions) == len(actions):
            return False
        self._save(user_key, new_actions)
        return True

    def reorder(self, user_key: str, ordered_ids: list[str]) -> list[dict]:
        """Reorder actions to match the supplied id list."""
        actions = self._load(user_key)
        index = {a["id"]: a for a in actions}
        reordered = [index[i] for i in ordered_ids if i in index]
        # append any not in the list at the end
        seen = set(ordered_ids)
        reordered += [a for a in actions if a["id"] not in seen]
        self._save(user_key, reordered)
        return reordered
