"""LiveStock MIS — in-memory stock state tracker with threshold alerting."""
import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

_IST = ZoneInfo("Asia/Kolkata")


def _now_ist_str(fmt: str) -> str:
    return datetime.now(tz=_IST).strftime(fmt)

logger = logging.getLogger("apex.livestock")


class StockMonitor:
    """
    Maintains a live registry of SKU/model stock levels.
    Backed by Redis when available; falls back to in-memory dict.
    """
    REDIS_KEY = "livestock:stock_state"
    DISPATCH_KEY = "livestock:dispatch_log"

    def __init__(self, redis_client=None):
        self._mem: dict = {}
        self._dispatch_log: list = []
        self.redis = redis_client

    def _load(self) -> dict:
        if self.redis:
            try:
                raw = self.redis.get(self.REDIS_KEY)
                if raw:
                    return json.loads(raw)
            except Exception:
                pass
        return self._mem

    def _save(self, state: dict):
        self._mem = state
        if self.redis:
            try:
                self.redis.set(self.REDIS_KEY, json.dumps(state), ex=86400)
            except Exception:
                pass

    def upsert_stock(self, brand: str, model: str, category: str, qty: float, threshold: float = 10.0, transit_qty: float = 0.0) -> dict:
        state = self._load()
        key = f"{brand}::{model}"
        state[key] = {
            "brand": brand, "model": model, "category": category,
            "qty": qty, "transit_qty": transit_qty, "threshold": threshold,
            "updated_at": _now_ist_str("%H:%M:%S"),
        }
        self._save(state)
        # Status calculation based on total available
        total = qty + transit_qty
        status = "zero" if total == 0 else ("low" if total <= threshold else "ok")
        return {"key": key, "status": status, "qty": qty, "transit_qty": transit_qty}

    def get_all(self) -> list:
        items = list(self._load().values())
        # Add frontend-compatible aliases
        for item in items:
            item.setdefault("transit", item.get("transit_qty", 0))
            qty = item.get("qty", 0) or 0
            transit = item.get("transit", 0) or 0
            threshold = item.get("threshold", 10) or 10
            total = qty + transit
            if total == 0:
                item.setdefault("status", "ZERO")
            elif total <= threshold:
                item.setdefault("status", "LOW")
            else:
                item.setdefault("status", "OK")
        return items

    def process_dispatch(self, brand: str, model: str, qty_dispatched: float, location: str, dispatch_status: str) -> dict:
        state = self._load()
        key = f"{brand}::{model}"
        if key in state:
            state[key]["qty"] = max(0.0, state[key]["qty"] - qty_dispatched)
            state[key]["updated_at"] = _now_ist_str("%H:%M:%S")
            self._save(state)
        log_entry = {
            "brand": brand, "model": model,
            "qty": qty_dispatched, "location": location,
            "status": dispatch_status,
            "timestamp": _now_ist_str("%H:%M:%S"),
        }
        self._dispatch_log.append(log_entry)
        if self.redis:
            try:
                existing = json.loads(self.redis.get(self.DISPATCH_KEY) or "[]")
                existing.insert(0, log_entry)
                self.redis.set(self.DISPATCH_KEY, json.dumps(existing[:50]), ex=86400)
            except Exception:
                pass
        return {"status": "success", "log": log_entry}

    def get_dispatch_log(self) -> list:
        if self.redis:
            try:
                return json.loads(self.redis.get(self.DISPATCH_KEY) or "[]")
            except Exception:
                pass
        return self._dispatch_log[-20:]
