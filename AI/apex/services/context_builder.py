"""
Context builder — assembles structured LLM context from intent, live data, and memory.

Replaces the ad-hoc _build_live_context_hint / intent-detection scattered in assistant.py.
Call build_context() once per request to get a ready-to-prepend context block.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

# ── Intent keyword sets ────────────────────────────────────────────────────────
_REVENUE_KW  = frozenset(["revenue", "sales", "crore", "lakh", "billing", "invoice",
                           "ytd", "mtd", "turnover", "income", "earning"])
_PRODUCT_KW  = frozenset(["product", "brand", "sku", "material", "category",
                           "selling", "item", "model"])
_REGION_KW   = frozenset(["region", "state", "territory", "zone",
                           "north", "south", "east", "west"])
_CUSTOMER_KW = frozenset(["customer", "partner", "dealer", "reseller",
                           "client", "buyer", "account"])
_TREND_KW    = frozenset(["trend", "growth", "decline", "month", "quarter", "year",
                           "increase", "decrease", "compare", "vs", "versus"])
_FORECAST_KW = frozenset(["forecast", "predict", "next", "future", "project",
                           "expected", "estimate"])
_INVENTORY_KW = frozenset(["stock", "inventory", "po", "purchase order", "wos",
                            "weeks of stock", "transfer", "fill days", "autostock",
                            "inventiq", "livestock"])


@dataclass
class ContextIntent:
    """Detected intent flags for a single user query."""
    revenue: bool = False
    product: bool = False
    region: bool = False
    customer: bool = False
    trend: bool = False
    forecast: bool = False
    inventory: bool = False

    @property
    def any_sales(self) -> bool:
        return any([self.revenue, self.product, self.region, self.customer, self.trend, self.forecast])


@dataclass
class BuiltContext:
    """Structured context ready for LLM consumption."""
    intent: ContextIntent = field(default_factory=ContextIntent)
    live_data_block: str = ""
    memory_block: str = ""
    active_view_block: str = ""

    def as_prompt_prefix(self) -> str:
        parts = []
        if self.active_view_block:
            parts.append(self.active_view_block)
        if self.live_data_block:
            parts.append(self.live_data_block)
        if self.memory_block:
            parts.append(self.memory_block)
        return "\n\n".join(parts)


# ── Public API ─────────────────────────────────────────────────────────────────

def detect_intent(user_input: str) -> ContextIntent:
    lo = user_input.lower()
    return ContextIntent(
        revenue=any(k in lo for k in _REVENUE_KW),
        product=any(k in lo for k in _PRODUCT_KW),
        region=any(k in lo for k in _REGION_KW),
        customer=any(k in lo for k in _CUSTOMER_KW),
        trend=any(k in lo for k in _TREND_KW),
        forecast=any(k in lo for k in _FORECAST_KW),
        inventory=any(k in lo for k in _INVENTORY_KW),
    )


def build_context(
    user_input: str,
    sales_stack: dict[str, Any] | None = None,
    history_text: str = "",
    active_module: str = "",
    active_view: str = "",
) -> BuiltContext:
    """
    Build full structured context for one LLM request.

    Args:
        user_input:    Raw user message.
        sales_stack:   Sales stack dict from get_sales_stack() (may be None).
        history_text:  Pre-formatted conversation history from ConversationStore.
        active_module: Current workspace module (e.g. "sales", "projects").
        active_view:   Current workspace view (e.g. "overview", "portfolio").
    """
    intent = detect_intent(user_input)
    ctx = BuiltContext(intent=intent)

    ctx.active_view_block = _build_view_block(active_module, active_view)
    ctx.live_data_block   = _build_live_data(intent, sales_stack) if sales_stack else ""
    ctx.memory_block      = _build_memory_block(history_text)

    return ctx


# ── Private helpers ────────────────────────────────────────────────────────────

def _build_view_block(module: str, view: str) -> str:
    if not module or module == "system_auto":
        return ""
    label = f"{module.replace('_', ' ').title()}"
    if view:
        label += f" › {view.replace('_', ' ').title()}"
    return f"[Active workspace: {label}]"


def _build_memory_block(history_text: str) -> str:
    if not history_text:
        return ""
    return f"Conversation context:\n{history_text}"


def _build_live_data(intent: ContextIntent, sales_stack: dict) -> str:
    if not intent.any_sales:
        return ""

    repo = sales_stack.get("repo")
    if not repo:
        return ""

    parts: list[str] = []

    try:
        ds = repo.get_dataset_status()
        row_count = int(ds.get("row_count") or 0)
    except Exception:
        row_count = 0

    if not row_count:
        return ""

    # Revenue / trend snapshot
    if intent.revenue or intent.trend or intent.forecast:
        try:
            s = repo.get_sales_summary()
            if s:
                rev = float(s.get("total_revenue_cr") or s.get("total_revenue") or 0)
                period = f"{s.get('start_date', '')} → {s.get('end_date', '')}".strip(" →")
                parts.append(
                    f"Revenue: ₹{rev:,.2f} Cr | Records: {row_count:,}"
                    + (f" | Period: {period}" if period else "")
                )
        except Exception:
            log.debug("context_builder: sales_summary failed", exc_info=True)

    # Top products
    if intent.product or intent.revenue:
        try:
            prods = repo.get_top_products(limit=5)
            if prods:
                items = ", ".join(
                    f"{p.get('product_name') or p.get('product', 'N/A')}: "
                    f"₹{float(p.get('total_revenue') or p.get('revenue_cr') or 0):,.1f} Cr"
                    for p in prods[:4]
                )
                parts.append(f"Top Products: {items}")
        except Exception:
            log.debug("context_builder: top_products failed", exc_info=True)

    # Top regions
    if intent.region:
        try:
            regions = repo.get_region_performance()
            if regions:
                items = ", ".join(
                    f"{r.get('region', 'N/A')}: "
                    f"₹{float(r.get('total_revenue') or r.get('revenue_cr') or 0):,.1f} Cr"
                    for r in regions[:4]
                )
                parts.append(f"Top Regions: {items}")
        except Exception:
            log.debug("context_builder: region_performance failed", exc_info=True)

    # Top customers
    if intent.customer:
        try:
            custs = repo.get_top_customers(limit=5) if hasattr(repo, "get_top_customers") else []
            if custs:
                items = ", ".join(
                    f"{c.get('customer_name') or c.get('customer', 'N/A')}: "
                    f"₹{float(c.get('total_revenue') or c.get('revenue_cr') or 0):,.1f} Cr"
                    for c in custs[:4]
                )
                parts.append(f"Top Customers: {items}")
        except Exception:
            log.debug("context_builder: top_customers failed", exc_info=True)

    if not parts:
        return ""

    return "Live business data (use these numbers in your answer):\n" + "\n".join(
        f"  • {p}" for p in parts
    )
