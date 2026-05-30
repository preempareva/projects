"""Assistant blueprint — workspace AI chat, health endpoint, and tools list."""
import json
import logging
import os
import re
import traceback
import time
import uuid

import requests
from flask import Blueprint, Response, jsonify, request, session, stream_with_context

from blueprints.sap import execute_hana_query_flow
from blueprints.workspace import build_workspace_overview, _touch_workspace_engagement
from helpers import get_sales_stack

logger = logging.getLogger("apex")

assistant_bp = Blueprint("assistant", __name__)

_OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "mistral:7b-instruct-q4_K_M")
_OLLAMA_API_URL = os.getenv("OLLAMA_API_URL", "http://localhost:11434/api/generate")

# Max rows sent to LLM context and returned as table data — kept identical so
# LLM-computed totals always match what the frontend renders.
_CHAT_MAX_ROWS = 50


def _get_services():
    """Lazy-import new services to avoid circular import at module load."""
    from extensions import conversation_store, telemetry_service, quick_actions_service, daily_digest_service
    return conversation_store, telemetry_service, quick_actions_service, daily_digest_service


# ── helpers ───────────────────────────────────────────────────────────────────

def _serialize_assistant_response(result, sales_stack: dict, response_mode: str,
                                   use_sales_panel: bool, view_name: str | None = None) -> dict:
    return {
        "answer": result.answer,
        "data": result.data,
        "raw_tool_data": result.raw_tool_data,
        "tool_used": result.tool_used,
        "module": result.module,
        "module_label": result.module_label,
        "assistant_mode": result.assistant_mode,
        "title": result.title,
        "visualization_type": result.visualization_type,
        "visualization_config": result.visualization_config,
        "recommendation": result.recommendation,
        "confidence": result.confidence,
        "explanation": result.explanation,
        "execution_trace": result.execution_trace,
        "data_status": result.data_status,
        "dataset_health": sales_stack["repo"].get_dataset_health_report(),
        "planner_steps": result.planner_steps,
        "follow_up_suggestions": result.follow_up_suggestions,
        "attachments": result.attachments,
        "no_data": result.no_data,
        "tenant_id": sales_stack["tenant_id"],
        "workspace_label": sales_stack["workspace_label"],
        "project": sales_stack.get("project") or {},
        "client_name": sales_stack["module_config"].client_name,
        "data_source": "assistant_workspace",
        "response_mode": response_mode,
        "use_sales_panel": use_sales_panel,
        "workspace_engagement": sales_stack["repo"].get_workspace_engagement(),
        "workspace_overview": build_workspace_overview(sales_stack),
        "source_badges": [
            result.module_label or result.module or response_mode,
            result.tool_used or "Assistant",
            result.data_status.get("dataset_name") or sales_stack["workspace_label"],
        ],
        "trace_id": result.trace_id,
        "view": view_name or result.view,
        "artifacts": result.artifacts,
        "warnings": result.warnings,
        "next_actions": result.next_actions or result.follow_up_suggestions,
    }


_INVENTORY_KEYWORDS = [
    "stock", "inventory", "po", "purchase order", "branch", "transit",
    "material", "sku", "low stock", "alert", "coverage", "gap", "quantity",
    "warehouse", "autostock", "livestock", "inventiq", "wos", "weeks",
    "plant", "delhi", "mumbai", "bangalore", "dispatch", "reorder",
]


def _is_inventory_query(text: str) -> bool:
    lo = text.lower()
    return any(kw in lo for kw in _INVENTORY_KEYWORDS)


# ── intent / context — delegated to context_builder service ─────────────────
from services.context_builder import build_context as _build_context

def _get_inventory_context() -> str:
    """Pull a live snapshot from all inventory engines — no HTTP calls, direct engine access."""
    try:
        from integrations.sap_connector import SapConnector, _SIM_STOCK, _SIM_PO, SIMULATE
        from engines.po_mapping_engine import POMappingEngine
        from engines.stock_monitor import StockMonitor
        from engines.alert_engine import AlertEngine
        import extensions as ext

        parts = ["=== RASHI PERIPHERALS — LIVE INVENTORY SNAPSHOT ==="]

        # ── PO mapping ──────────────────────────────────────
        sap = SapConnector()
        mapper = POMappingEngine(sap)
        alerter = AlertEngine()
        pos = sap.list_open_pos()
        mapping = mapper.map_all(pos)
        sm = mapping.get("summary", {})
        data = mapping.get("data", [])
        parts.append(
            f"\nPurchase Orders: {sm.get('total', 0)} open POs — "
            f"{sm.get('covered', 0)} covered, {sm.get('partial', 0)} partial, "
            f"{sm.get('critical', 0)} critical"
        )
        critical_pos = [d for d in data if d.get("status") == "CRITICAL"]
        if critical_pos:
            parts.append("Critical POs needing action: " +
                         ", ".join(f"{d['po_number']} ({d['material']})" for d in critical_pos[:5]))

        # ── Live stock monitor ───────────────────────────────
        monitor = StockMonitor(redis_client=getattr(ext, "redis_client", None))
        stock = monitor.get_all()
        if stock:
            zero_items = [s for s in stock if (s.get("qty") or 0) == 0]
            low_items  = [s for s in stock if 0 < (s.get("qty") or 0) <= (s.get("threshold") or 10)]
            parts.append(
                f"\nLive Stock Monitor: {len(stock)} SKUs — "
                f"{len(zero_items)} zero-stock, {len(low_items)} low-stock"
            )
            if zero_items:
                parts.append("Zero stock: " + ", ".join(f"{s['brand']} {s['model']}" for s in zero_items[:4]))
        else:
            parts.append("\nLive Stock Monitor: not yet seeded (run SAP Refresh in LiveStock MIS)")

        # ── Branch-wise stock ────────────────────────────────
        try:
            from blueprints.livestock import _SIM_BRANCH_STOCK, _PLANT_BRANCHES
            total_stock   = sum(r["stock"]   for r in _SIM_BRANCH_STOCK)
            total_transit = sum(r["transit"] for r in _SIM_BRANCH_STOCK)
            parts.append(
                f"\nBranch Stock ({len(_SIM_BRANCH_STOCK)} branches): "
                f"{total_stock:,} units in warehouse, {total_transit:,} in transit"
            )
            top = sorted(_SIM_BRANCH_STOCK, key=lambda x: x["stock"], reverse=True)[:4]
            for r in top:
                branch = _PLANT_BRANCHES.get(r["plant"], r["plant"])
                parts.append(f"  {branch}: {r['stock']:,} stock + {r['transit']:,} transit = {r['stock']+r['transit']:,} total")
        except Exception:
            pass

        # ── Material-wise demand vs stock ────────────────────
        mat_summary = {}
        for po_num, po in _SIM_PO.items():
            mat = po["material"]
            if mat not in mat_summary:
                stock_row = _SIM_STOCK.get(mat, {})
                mat_summary[mat] = {
                    "desc": po.get("description", ""),
                    "demand": 0,
                    "stock": stock_row.get("unrestricted", 0),
                }
            mat_summary[mat]["demand"] += po.get("quantity", 0)

        parts.append(f"\nTop Materials by PO Demand:")
        for mat, info in sorted(mat_summary.items(), key=lambda x: x[1]["demand"], reverse=True)[:5]:
            gap = max(0, info["demand"] - info["stock"])
            parts.append(
                f"  {mat} ({info['desc']}): "
                f"demand={info['demand']:,}, stock={info['stock']:,}, gap={gap:,}"
            )

        # ── JBL Tracker: WOS + Ageing summary ──────────────────
        try:
            from services import jbl_tracker_service as _jbl
            wos_rows = _jbl.get_wos_rows()
            if wos_rows:
                low_wos  = [r for r in wos_rows if r.get("wos_status") == "LOW"]
                ok_wos   = [r for r in wos_rows if r.get("wos_status") == "OK"]
                excess   = [r for r in wos_rows if r.get("wos_status") == "EXCESS"]
                parts.append(
                    f"\nWeeks-of-Stock (JBL Tracker, {len(wos_rows)} SKUs): "
                    f"{len(low_wos)} LOW (<2 wks), {len(ok_wos)} OK, {len(excess)} EXCESS"
                )
                if low_wos:
                    parts.append("Critical WOS (action needed): " +
                                 ", ".join(f"{r['material']} @ {r.get('plant','?')} ({r['wos']:.1f}w)"
                                           for r in sorted(low_wos, key=lambda x: x.get('wos', 99))[:5]))
            ageing_rows = _jbl.get_ageing_rows()
            if ageing_rows:
                aged_90  = [r for r in ageing_rows if r.get("age_days", 0) > 90]
                aged_60  = [r for r in ageing_rows if 60 < r.get("age_days", 0) <= 90]
                total_pending_val = sum(r.get("pending_value", 0) or 0 for r in ageing_rows)
                parts.append(
                    f"\nPO Ageing ({len(ageing_rows)} rows): "
                    f"{len(aged_90)} overdue 90+ days, {len(aged_60)} overdue 60-90 days. "
                    f"Total pending value: ₹{total_pending_val:,.0f}"
                )
        except Exception:
            pass

        return "\n".join(parts)
    except Exception as exc:
        logger.debug("Inventory context error: %s", exc)
        return ""


def _fmt_cr(val: float) -> str:
    """Format rupee value as Cr string."""
    cr = val / 1e7
    if cr >= 0.01:
        return f"₹{cr:.2f} Cr"
    return f"₹{val:,.0f}"


def _wrap_ans(answer: str) -> dict:
    return {
        "answer": answer,
        "data": [], "module": "home", "module_label": "Home",
        "trace_id": uuid.uuid4().hex[:12],
        "artifacts": [], "warnings": [], "next_actions": [],
    }


def _execute_general_chat_once(user_input: str) -> dict:
    """Multi-source data answers: JBL Tracker + DuckDB sales data + stock monitor."""
    q = user_input.lower()

    # ── Shared data helpers ─────────────────────────────────────────────────────
    def _repo_summary():
        """Returns (repo, summary_dict) if DuckDB has rows, else (None, None)."""
        try:
            from helpers import get_sales_stack
            stack = get_sales_stack()
            repo = stack.get("repo")
            if repo:
                s = repo.get_sales_summary()
                if s and s.get("total_rows", 0) > 0:
                    return repo, s
        except Exception:
            pass
        return None, None

    def _jbl():
        from services import jbl_tracker_service as _j
        return _j

    try:
        # ── Low Stock / WOS ──────────────────────────────────────────────────────
        if any(kw in q for kw in ("low stock", "low wos", "weeks of stock", "critical stock",
                                   "zero stock", "wos", "low week", "critically low")):
            wos = sorted(_jbl().get_wos_rows(), key=lambda x: x.get("wos", 99))
            low = [r for r in wos if r.get("wos_status") == "LOW"]

            # supplement with stock monitor zero-stock items
            try:
                import extensions as _ext
                sm_zero = []
                if _ext.stock_monitor:
                    sm_zero = [s for s in _ext.stock_monitor.get_all() if s.get("status") == "zero"]
            except Exception:
                sm_zero = []

            if low:
                lines = [
                    f"**{len(low)} materials critically low (< 2 weeks stock)** — JBL Tracker\n",
                    "| # | Material | Description | Branch | WOS (wks) | Pending Qty |",
                    "|---|----------|-------------|--------|-----------|-------------|" ,
                ]
                for i, r in enumerate(low[:25], 1):
                    lines.append(
                        f"| {i} | {r['material']} | {r.get('material_desc','')[:28]}"
                        f" | {r.get('branch','')[:18]} | {r['wos']:.1f} | {r['pending_qty']:,} |"
                    )
                if sm_zero:
                    lines.append(f"\n**Zero-stock SKUs (Stock Monitor — all brands):** {len(sm_zero)} items")
                    for s in sm_zero[:8]:
                        lines.append(f"- {s.get('key','')} — qty: {s.get('qty',0):,}")
                return _wrap_ans("\n".join(lines))
            msg = "✅ All JBL materials above 2-week stock cover."
            if sm_zero:
                msg += f" However, **{len(sm_zero)} SKUs** show zero stock in the Stock Monitor."
            return _wrap_ans(msg)

        # ── Pending POs ──────────────────────────────────────────────────────────
        if any(kw in q for kw in ("pending po", "pending purchase", "open po", "critical po",
                                   "po status", "purchase order", "show pending")):
            pos = _jbl().get_po_table_rows()
            crit = [r for r in pos if r.get("status") in ("CRITICAL", "PARTIAL")]
            total_pend_val = sum(r.get("pending_value", 0) or 0 for r in pos)
            if crit:
                lines = [
                    f"**{len(crit)} critical/partial POs** of {len(pos):,} total"
                    f" | Pending value: {_fmt_cr(total_pend_val)}\n",
                    "| PO No | Material | Branch | SO Qty | Invoice Qty | Pending Qty | Pending Value | Status |",
                    "|-------|----------|--------|--------|-------------|-------------|---------------|--------|" ,
                ]
                for r in crit[:25]:
                    lines.append(
                        f"| {r['po_number']} | {r['material']} | {r.get('branch','')[:16]}"
                        f" | {r['so_qty']:,} | {r['invoice_qty']:,} | {r['pending_qty']:,}"
                        f" | {_fmt_cr(r.get('pending_value', 0))} | {r['status']} |"
                    )
                return _wrap_ans("\n".join(lines))
            return _wrap_ans(
                f"All {len(pos):,} JBL POs are fully covered. Total pending value: {_fmt_cr(total_pend_val)}"
            )

        # ── Ageing / Overdue ──────────────────────────────────────────────────────
        if any(kw in q for kw in ("ageing", "overdue", "old po", "delayed po", "aging")):
            aged = sorted(_jbl().get_ageing_rows(), key=lambda x: x.get("po_age_days", 0), reverse=True)
            top = [r for r in aged if r.get("po_age_days", 0) > 60][:25]
            if top:
                total_val = sum(r.get("pending_value", 0) or 0 for r in top)
                lines = [
                    f"**{len(top)} overdue POs (>60 days)** | Total value: {_fmt_cr(total_val)}\n",
                    "| Material | Branch | Age (days) | Pending Qty | Pending Value |",
                    "|----------|--------|-----------|-------------|---------------|" ,
                ]
                for r in top:
                    lines.append(
                        f"| {r['material']} | {r.get('branch','')[:18]}"
                        f" | {r.get('po_age_days', 0)} | {r['pending_qty']:,}"
                        f" | {_fmt_cr(r.get('pending_value', 0))} |"
                    )
                return _wrap_ans("\n".join(lines))
            return _wrap_ans("No POs overdue by more than 60 days at this time.")

        # ── Top Products ─────────────────────────────────────────────────────────
        if any(kw in q for kw in ("top product", "best product", "best selling", "top selling",
                                   "product by revenue", "product revenue", "highest product",
                                   "top 5 product", "top 10 product")):
            lines = []

            # Source 1: DuckDB uploaded sales data (all brands)
            repo, summary = _repo_summary()
            if repo:
                db_top = repo.get_top_products(limit=10)
                if db_top:
                    lines.append(f"### 📊 Uploaded Sales Data — All Brands ({summary['total_rows']:,} rows, {summary['date_range']})\n")
                    lines += [
                        "| # | Product | Revenue | Qty Sold |",
                        "|---|---------|---------|----------|",
                    ]
                    for i, p in enumerate(db_top, 1):
                        lines.append(f"| {i} | {p['product_name'][:32]} | {_fmt_cr(p['total_revenue'])} | {int(p['total_quantity']):,} |")
                    lines.append("")

            # Source 2: JBL Tracker (invoice revenue by material)
            agg = _jbl().get_invoice_aggregates()
            jbl_top = sorted(agg["by_material"].items(), key=lambda x: x[1]["inv_val"], reverse=True)[:10]
            lines.append(f"### 📝 JBL Tracker — Top Materials by Invoice Revenue ({agg['total_rows']:,} PO rows)\n")
            lines += [
                "| # | Material | Description | Brand | Invoiced | Invoice Qty | Pending |",
                "|---|----------|-------------|-------|---------|-------------|---------|" ,
            ]
            for i, (mat, a) in enumerate(jbl_top, 1):
                lines.append(
                    f"| {i} | {mat} | {a.get('desc','')[:26]} | {a.get('brand','')[:12]}"
                    f" | {_fmt_cr(a['inv_val'])} | {a['inv_qty']:,} | {_fmt_cr(a['pend_val'])} |"
                )
            return _wrap_ans("\n".join(lines))

        # ── Top Customers ────────────────────────────────────────────────────────
        if any(kw in q for kw in ("top customer", "best customer", "customer revenue",
                                   "customer by revenue", "key customer", "top client",
                                   "top 10 customer", "top 5 customer")):
            agg = _jbl().get_invoice_aggregates()
            top = sorted(agg["by_customer"].items(), key=lambda x: x[1]["inv_val"], reverse=True)[:15]
            lines = [
                f"### 🧑‍💼 Top Customers by Invoice Revenue — JBL Tracker"
                f" (Total invoiced: {_fmt_cr(agg['total_inv_val'])})\n",
                "| # | Customer | Invoiced Revenue | Invoice Qty | SO Qty | Pending Value |",
                "|---|----------|-----------------|-------------|--------|---------------|" ,
            ]
            for i, (cust, a) in enumerate(top, 1):
                lines.append(
                    f"| {i} | {cust[:32]} | {_fmt_cr(a['inv_val'])}"
                    f" | {a['inv_qty']:,} | {a['so_qty']:,} | {_fmt_cr(a['pend_val'])} |"
                )
            # Add DuckDB region context if available
            repo, summary = _repo_summary()
            if repo:
                regions = repo.get_region_performance()
                if regions:
                    lines.append(f"\n### 📊 Region Performance — Uploaded Sales Data ({summary['date_range']})\n")
                    lines += ["| Region | Revenue | Qty |", "|--------|---------|-----|"]
                    for r in regions[:8]:
                        lines.append(f"| {r['region']} | {_fmt_cr(r['total_revenue'])} | {int(r['total_quantity']):,} |")
            return _wrap_ans("\n".join(lines))

        # ── Branch / Region Trends ────────────────────────────────────────────────
        if any(kw in q for kw in ("branch trend", "branch performance", "branch underperform",
                                   "branch revenue", "branch sales", "which branch",
                                   "underperforming", "branch compare", "branch result",
                                   "region trend", "region performance", "regional")):
            lines = []

            # Source 1: DuckDB region performance (all brands)
            repo, summary = _repo_summary()
            if repo:
                regions = repo.get_region_performance()
                if regions:
                    lines.append(f"### 📊 Region Performance — Uploaded Sales Data ({summary['total_rows']:,} rows)\n")
                    lines += ["| # | Region | Revenue | Qty |", "|---|--------|---------|-----|"]
                    for i, r in enumerate(regions[:12], 1):
                        lines.append(f"| {i} | {r['region']} | {_fmt_cr(r['total_revenue'])} | {int(r['total_quantity']):,} |")
                    lines.append("")

            # Source 2: JBL Tracker branch breakdown
            agg = _jbl().get_invoice_aggregates()
            branches = sorted(agg["by_branch"].items(), key=lambda x: x[1]["inv_val"], reverse=True)
            under = [b for b in branches if b[1]["inv_qty"] == 0]
            lines.append(
                f"### 📍 JBL Branch Performance — {len(branches)} branches"
                f" | Total invoiced: {_fmt_cr(agg['total_inv_val'])}\n"
            )
            lines += [
                "| # | Branch | Invoiced | Invoice Qty | SO Qty | Pending |",
                "|---|--------|---------|-------------|--------|---------|" ,
            ]
            for i, (br, a) in enumerate(branches[:15], 1):
                lines.append(
                    f"| {i} | {br[:24]} | {_fmt_cr(a['inv_val'])}"
                    f" | {a['inv_qty']:,} | {a['so_qty']:,} | {_fmt_cr(a['pend_val'])} |"
                )
            if under:
                lines.append(f"\n⚠️ **Zero-invoice branches:** {', '.join(b[0] for b in under[:6])}")
            return _wrap_ans("\n".join(lines))

        # ── Revenue / Sales Summary ───────────────────────────────────────────────
        if any(kw in q for kw in ("revenue", "sales summary", "total sales", "monthly sales",
                                   "sales this month", "overall sales", "brand performance",
                                   "brand revenue", "top brand", "sales snapshot")):
            lines = []

            # Source 1: DuckDB uploaded sales data (multi-brand)
            repo, summary = _repo_summary()
            if repo:
                db_top = repo.get_top_products(limit=8)
                regions = repo.get_region_performance()
                lines.append(
                    f"### 📊 Uploaded Sales Dataset\n"
                    f"Period: **{summary['date_range']}** | Rows: **{summary['total_rows']:,}**"
                    f" | Products: **{summary['unique_products']}** | Regions: **{summary['unique_regions']}**"
                    f" | Total Revenue: **{_fmt_cr(summary['total_revenue'])}**\n"
                )
                if db_top:
                    lines += ["**Top Products:**", "| Product | Revenue | Qty |", "|---------|---------|-----|"]
                    for p in db_top:
                        lines.append(f"| {p['product_name'][:30]} | {_fmt_cr(p['total_revenue'])} | {int(p['total_quantity']):,} |")
                if regions:
                    lines.append("\n**Region Breakdown:**")
                    lines += ["| Region | Revenue |", "|--------|---------|"]
                    for r in regions[:6]:
                        lines.append(f"| {r['region']} | {_fmt_cr(r['total_revenue'])} |")
                lines.append("")

            # Source 2: JBL Tracker brand breakdown
            agg = _jbl().get_invoice_aggregates()
            brands = sorted(agg["by_brand"].items(), key=lambda x: x[1]["inv_val"], reverse=True)[:10]
            lines.append(
                f"### 📝 JBL Tracker Summary\n"
                f"Total Invoiced: **{_fmt_cr(agg['total_inv_val'])}**"
                f" | SO Value: {_fmt_cr(agg['total_so_val'])}"
                f" | Pending: {_fmt_cr(agg['total_pend_val'])}\n"
            )
            lines += [
                "| Brand | Invoiced | Invoice Qty | SO Qty | Pending |",
                "|-------|---------|-------------|--------|---------|" ,
            ]
            for brand, a in brands:
                lines.append(
                    f"| {brand[:22]} | {_fmt_cr(a['inv_val'])}"
                    f" | {a['inv_qty']:,} | {a['so_qty']:,} | {_fmt_cr(a['pend_val'])} |"
                )
            return _wrap_ans("\n".join(lines))

    except Exception as exc:
        logger.warning("[General chat] data error: %s", exc)

    # ── Fallback: LLM for creative tasks (email, analysis) ───────────────────────
    inv_context = _get_inventory_context()
    prompt = (
        "You are Apex, the internal business assistant for Rashi Peripherals Limited.\n"
        "FORMATTING: When presenting multiple data points, use a markdown table.\n"
    )
    if inv_context:
        prompt += f"\n{inv_context}\n"
    prompt += f"\nUser question: {user_input}\n\nAnswer:"
    try:
        import extensions as _ext
        if _ext.sales_llm:
            answer = _ext.sales_llm.generate_text(prompt, temperature=0.3, max_tokens=600)
            if answer and "Offline Mode" not in answer and len(answer) > 20:
                return _wrap_ans(answer)
    except Exception:
        pass

    # Email template fallback (LLM offline)
    if any(kw in q for kw in ("email", "draft", "write", "compose", "message", "follow")):
        return _wrap_ans(
            "**Follow-up Email Template:**\n\n"
            "**Subject:** Follow-up on Outstanding Payment — Invoice [No.]\n\n"
            "Dear [Partner Name],\n\n"
            "I hope this message finds you well. I'm writing to follow up on Invoice "
            "No. [XXX] dated [Date], amounting to ₹[Amount], which remains pending as of today.\n\n"
            "Could you please confirm the expected payment date at your earliest convenience? "
            "If there are any concerns with the invoice, we'd be happy to address them promptly.\n\n"
            "We value our partnership and look forward to your response.\n\n"
            "Warm regards,\n[Your Name] | Rashi Peripherals Limited"
        )

    if inv_context:
        return _wrap_ans(
            "Here is the latest inventory snapshot:\n\n"
            + inv_context.replace("=== RASHI PERIPHERALS — LIVE INVENTORY SNAPSHOT ===\n", "")
        )
    return _wrap_ans(
        "Ask me about: WOS, pending POs, top products, top customers, "
        "branch/region performance, or sales summary."
    )


# ── SAP REST API chat ─────────────────────────────────────────────────────────────────────────────


def _intent_matches(keywords: list[str], text: str) -> bool:
    for kw in keywords:
        if kw.startswith("re:"):
            if re.search(kw[3:], text):
                return True
        elif kw in text:
            return True
    return False


_SAP_INTENT_MAP = [
    (["stock", "inventory", "available", "unrestricted", "warehouse", "on hand"],
     "stock", {"brand": "[{brand:}]", "plant": "", "zerostk": ""}),
    (["transit", "in transit", "incoming", "pipeline", "on the way"],
     "transit", {"brand": "[{brand:}]", "plant": ""}),
    (["purchase order", "procurement", "zme3l", "open po", "pending po", "re:\\bpo\\b"],
     "zme3l", {"plant": ""}),
    (["sales", "revenue", "sold", "billing", "performance", "brand", "sell"],
     "sales_brandwise", {"brand": "[{brand:}]", "plant": ""}),
    (["open order", "sales order", "zva05", "order status", "re:\\bso\\b"],
     "zva05", {}),
    (["ageing", "aging", "old stock", "dead stock", "stale"],
     "ageing_vendor", {"brand": "[{brand:}]"}),
]

_DEFAULT_SAP_REPORTS_FOR_CHAT = [
    ("stock",   {"brand": "[{brand:}]", "plant": "", "zerostk": ""}),
    ("transit", {"brand": "[{brand:}]", "plant": ""}),
]


def _execute_sap_api_chat(user_input: str, sap_svc) -> dict:
    """Query SAP REST API based on intent; answer via LLM or as a formatted table."""
    lo = user_input.lower()
    reports_to_run: list[tuple[str, dict]] = []
    seen: set[str] = set()
    for keywords, report_key, overrides in _SAP_INTENT_MAP:
        if _intent_matches(keywords, lo) and report_key not in seen:
            reports_to_run.append((report_key, overrides))
            seen.add(report_key)
    if not reports_to_run:
        reports_to_run = list(_DEFAULT_SAP_REPORTS_FOR_CHAT)

    report_data: dict[str, list] = {}
    warn: list[str] = []
    for report_key, overrides in reports_to_run:
        try:
            result = sap_svc.execute_report(report_key, overrides)
            if result.get("stale"):
                warn.append(
                    f"[{report_key}] Showing cached data"
                    f" (fetched {result.get('_fetched_at', 'earlier')}) — SAP temporarily unreachable."
                )
            rows = result.get("rows") or []
            if rows:
                label = result.get("report_label") or report_key
                report_data[label] = rows
        except Exception as exc:
            warn.append(f"{report_key}: {exc}")
            logger.warning("[SAP API Chat] %s failed: %s", report_key, exc)

    if not report_data:
        logger.info("[SAP API Chat] All SAP reports empty — falling back to general chat")
        return _execute_general_chat_once(user_input)

    primary_label, primary_rows = next(iter(report_data.items()))
    table_rows = primary_rows[:_CHAT_MAX_ROWS]
    _SKIP_COLS = {"Sap-Client", "Inrma", "Ins", "Zerostk"}
    ctx_parts = ["=== RASHI PERIPHERALS — LIVE SAP DATA ==="]
    for label, rows in report_data.items():
        ctx_parts.append(f"\n{label.upper()} ({len(rows)} records):")
        cols = [c for c in rows[0].keys() if c not in _SKIP_COLS][:12]
        ctx_parts.append(" | ".join(cols))
        ctx_parts.append("-" * 60)
        for row in rows[:_CHAT_MAX_ROWS]:
            ctx_parts.append(" | ".join(str(row.get(c, "")) for c in cols))
        if len(rows) > _CHAT_MAX_ROWS:
            ctx_parts.append(f"... ({len(rows) - _CHAT_MAX_ROWS} more rows)")
    sap_context = "\n".join(ctx_parts)

    prompt = (
        "You are Apex, the business assistant for Rashi Peripherals Limited.\n"
        "Use ONLY the SAP live data below to answer the user's question. "
        "Show numbers with commas. Format multi-row data as a markdown table.\n\n"
        f"{sap_context}\n\n"
        f"User question: {user_input}\n\nAnswer:"
    )
    try:
        import extensions as _ext
        if _ext.sales_llm:
            answer = _ext.sales_llm.generate_text(prompt, temperature=0.2, max_tokens=800)
            if answer:
                return {
                    "answer": answer, "data": table_rows,
                    "module": "sales", "module_label": "SAP Live",
                    "trace_id": uuid.uuid4().hex[:12],
                    "artifacts": [], "warnings": warn, "next_actions": [],
                    "response_mode": "sap_api",
                }
    except Exception:
        pass

    cols = [c for c in primary_rows[0].keys() if c not in _SKIP_COLS][:12]
    lines = [
        f"Here is the live SAP **{primary_label}** data ({len(primary_rows)} records):\n",
        "| " + " | ".join(cols) + " |",
        "| " + " | ".join(["---"] * len(cols)) + " |",
    ]
    for row in table_rows:
        lines.append("| " + " | ".join(str(row.get(c, "")) for c in cols) + " |")
    if len(primary_rows) > _CHAT_MAX_ROWS:
        lines.append(f"\n*({len(primary_rows) - _CHAT_MAX_ROWS} more rows not shown)*")
    return {
        "answer": "\n".join(lines), "data": table_rows,
        "module": "sales", "module_label": "SAP Live",
        "trace_id": uuid.uuid4().hex[:12],
        "artifacts": [], "warnings": warn, "next_actions": [],
        "response_mode": "sap_api",
    }


def _handle_business_assistant_request(data: dict, use_sales_panel: bool = True):


    conv_store, telem, _qa, _digest = _get_services()
    sales_stack = get_sales_stack()
    user_input = data.get("input", "")
    active_module = data.get("active_module") or data.get("module") or "sales"
    active_view = data.get("view")
    query_mode = data.get("query_mode") or "workspace"
    # Frontend sends active_module="system_auto" without a query_mode key;
    # treat it as auto-routing rather than workspace mode.
    if active_module == "system_auto" and query_mode == "workspace":
        query_mode = "system_auto"
        active_module = "sales"
    session_token = session.get("user", "anon")
    tenant_id = sales_stack["tenant_id"]

    if not user_input:
        return {"error": "No input provided"}, 400

    t_start = time.time()
    try:
        if query_mode == "system_auto":
            route = sales_stack["assistant"].module_router.route(user_input)
            if route.confidence == "low":
                query_mode = "workspace"
                active_module = "sales"
            else:
                active_module = route.module
                query_mode = "workspace"
        # Auto-route based on data availability
        row_count = 0
        if active_module == "sales" and query_mode == "workspace":
            try:
                row_count = sales_stack["repo"].get_dataset_status().get("row_count", 0) or 0
            except Exception:
                row_count = 0
            if not row_count:
                if os.getenv("HANA_HOST"):
                    query_mode = "sap_hana"
                else:
                    # No DuckDB data, no HANA → pull from SAP REST API
                    import extensions as _ext
                    if _ext.sap_api_service:
                        logger.info("[Assistant] DuckDB empty, no HANA — routing to SAP REST API chat")
                        payload = _execute_sap_api_chat(user_input, _ext.sap_api_service)
                        payload.update({"tenant_id": tenant_id, "workspace_label": sales_stack["workspace_label"], "view": active_view})
                        _record_telem(telem, session_token, tenant_id, t_start, model_called=True)
                        return payload, 200

        if query_mode == "sap_hana":
            try:
                row_count = sales_stack["repo"].get_dataset_status().get("row_count", 0) or 0
            except Exception:
                row_count = 0
            hana_payload, status_code = execute_hana_query_flow(user_input)
            if status_code >= 400 or hana_payload.get("error"):
                if not row_count:
                    # HANA failed and no DuckDB data → fall to SAP REST API
                    import extensions as _ext
                    if _ext.sap_api_service:
                        logger.info("[Assistant] HANA unavailable, routing to SAP REST API chat")
                        payload = _execute_sap_api_chat(user_input, _ext.sap_api_service)
                        payload.update({"tenant_id": tenant_id, "workspace_label": sales_stack["workspace_label"], "view": active_view})
                        _record_telem(telem, session_token, tenant_id, t_start, model_called=True)
                        return payload, 200
                logger.info("[Assistant] HANA unavailable (%s), falling back to general chat", hana_payload.get("error", status_code))
                query_mode = "general"
            else:
                hana_rows = hana_payload.get("result") or []
                hana_payload.update({
                    "response_mode": "sap_hana",
                    "tenant_id": tenant_id,
                    "workspace_label": sales_stack["workspace_label"],
                    "module": active_module,
                    "module_label": "SAP HANA",
                    "title": "SAP HANA Query Results",
                    "view": active_view,
                    "trace_id": uuid.uuid4().hex[:12],
                    "artifacts": [], "warnings": [], "next_actions": [],
                    "use_sales_panel": use_sales_panel,
                    "data": hana_rows,
                })
                _record_telem(telem, session_token, tenant_id, t_start, model_called=True)
                return hana_payload, status_code


        if query_mode == "general":
            payload = _execute_general_chat_once(user_input)
            payload.update({
                "tenant_id": tenant_id,
                "workspace_label": sales_stack["workspace_label"],
                "view": active_view,
            })
            _record_telem(telem, session_token, tenant_id, t_start, model_called=True)
            return payload, 200

        # Workspace mode — build structured context via context_builder
        history_text = conv_store.format_for_prompt(session_token) if conv_store else ""
        built_ctx = _build_context(
            user_input,
            sales_stack=sales_stack,
            history_text=history_text,
            active_module=active_module,
            active_view=active_view,
        )
        context_hint = built_ctx.as_prompt_prefix()
        extra_hint = data.get("context_hint", "")
        if extra_hint:
            context_hint = f"{context_hint}\n\n{extra_hint}".strip()

        sales_repo = sales_stack["repo"]
        result = sales_stack["assistant"].run(
            user_input,
            permission_context=sales_stack["permission_context"],
            module_hint=active_module,
            context_hint=context_hint or None,
        )

        # Persist this turn
        if conv_store:
            conv_store.add_turn(session_token, user_input, result.answer or "")

        engagement = _touch_workspace_engagement(sales_repo, active_module, action="query")
        payload = _serialize_assistant_response(result, sales_stack, active_module, use_sales_panel, view_name=active_view)
        payload["workspace_engagement"] = engagement
        _record_telem(telem, session_token, tenant_id, t_start, model_called=True, tool_used=result.tool_used)
        return payload, 200

    except Exception as exc:
        logger.error("[Assistant] Chat error: %s\n%s", exc, traceback.format_exc())
        return {"error": f"Assistant error: {type(exc).__name__}: {exc}"}, 500


# ── routes ────────────────────────────────────────────────────────────────────

@assistant_bp.route("/assistant/chat", methods=["POST"])
def assistant_chat():
    payload, status_code = _handle_business_assistant_request(request.get_json() or {}, use_sales_panel=False)
    return jsonify(payload), status_code


@assistant_bp.route("/sales/chat", methods=["POST"])
def sales_chat():
    payload, status_code = _handle_business_assistant_request(request.get_json() or {}, use_sales_panel=True)
    return jsonify(payload), status_code


@assistant_bp.route("/sales/health")
def sales_health():
    _conv, telem, _qa, _digest = _get_services()
    sales_stack = get_sales_stack()
    repo = sales_stack["repo"]
    return jsonify({
        "status": "ok",
        "row_count": repo.get_dataset_status().get("row_count", 0),
        "data_status": repo.get_dataset_status(),
        "attachments": repo.list_attachments(limit=8),
        "attachment_summary": repo.get_attachment_summary(),
        "dataset_health": repo.get_dataset_health_report(),
        "workspace_engagement": repo.get_workspace_engagement(),
        "workspace_overview": build_workspace_overview(sales_stack),
        "tools": sales_stack["tool_registry"].list_tools(permission_context=sales_stack["permission_context"]),
        "modules": [item.to_dict() for item in sales_stack["manifest_service"].list_manifests(
            sales_stack["module_config"].enabled_modules
        )],
        "module_prompts": {
            "sales": ["Give me a clean sales summary for this month", "Show the top 5 products by revenue this month",
                      "Which branch is underperforming?", "Check dataset health"],
            "projects": ["Summarize the current Apex project status", "What is pending before the next demo?",
                         "What has already been completed?"],
            "documents": ["Show the attached files in this workspace", "Compare the latest two spreadsheets",
                          "Validate the active spreadsheet", "Show spreadsheet exceptions"],
            "tools": ["Show the registered tools in this workspace", "Show recent tool runs"],
            "powerbi": ["Show the Power BI reports linked to this project",
                        "Show the connected Power BI datasets"],
        },
        "module_config": {
            "client_name": sales_stack["module_config"].client_name,
            "enabled_modules": list(sales_stack["module_config"].enabled_modules),
            "enabled_tools": list(sales_stack["module_config"].enabled_tools),
            "assistant_mode": sales_stack["module_config"].assistant_mode,
            "company_name": sales_stack["module_config"].company_name,
        },
        "tenant_id": sales_stack["tenant_id"],
        "workspace_label": sales_stack["workspace_label"],
        "telemetry": telem.get_global_stats(sales_stack["tenant_id"]) if telem else {},
    })


@assistant_bp.route("/sales/tools")
def sales_tools_list():
    sales_stack = get_sales_stack()
    module_name = request.args.get("module")
    return jsonify({
        "tools": sales_stack["tool_registry"].list_tools(
            module=module_name,
            permission_context=sales_stack["permission_context"],
        ),
        "module_config": {
            "client_name": sales_stack["module_config"].client_name,
            "enabled_modules": list(sales_stack["module_config"].enabled_modules),
            "enabled_tools": list(sales_stack["module_config"].enabled_tools),
            "assistant_mode": sales_stack["module_config"].assistant_mode,
            "company_name": sales_stack["module_config"].company_name,
        },
        "tenant_id": sales_stack["tenant_id"],
        "workspace_label": sales_stack["workspace_label"],
    })


@assistant_bp.route("/assistant/stream", methods=["POST"])
def assistant_stream():
    """SSE endpoint — streams Ollama tokens directly to the client.

    Request body (JSON):
        message  : str  — user question (required)
        module   : str  — module hint (optional)
        context  : str  — extra context to prepend (optional)
    """
    body = request.get_json(silent=True) or {}
    user_message = (body.get("message") or "").strip()
    if not user_message:
        return jsonify({"error": "message is required"}), 400

    extra_context = (body.get("context") or "").strip()
    prompt_parts = []
    if extra_context:
        prompt_parts.append(extra_context)
    prompt_parts.append(user_message)
    full_prompt = "\n\n".join(prompt_parts)

    sales_stack = get_sales_stack()
    llm = sales_stack.get("llm_service")

    def _generate():
        try:
            if llm and hasattr(llm, "generate_stream"):
                for token in llm.generate_stream(full_prompt):
                    yield f"data: {json.dumps({'token': token})}\n\n"
            else:
                # Fallback: plain requests stream to Ollama
                payload = {"model": _OLLAMA_MODEL, "prompt": full_prompt, "stream": True}
                with requests.post(_OLLAMA_API_URL, json=payload, stream=True, timeout=60) as resp:
                    for line in resp.iter_lines():
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                            token = chunk.get("response", "")
                            if token:
                                yield f"data: {json.dumps({'token': token})}\n\n"
                            if chunk.get("done"):
                                break
                        except json.JSONDecodeError:
                            continue
        except Exception as exc:
            logger.error("SSE stream error: %s", exc)
            yield f"data: {json.dumps({'error': str(exc)})}\n\n"
        finally:
            yield "data: [DONE]\n\n"

    return Response(
        stream_with_context(_generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ── telemetry helper ──────────────────────────────────────────────────────────

def _record_telem(telem, session_token, tenant_id, t_start, model_called=True, tool_used=None):
    if not telem:
        return
    try:
        telem.record_query(
            session_token=session_token,
            tenant_id=tenant_id,
            response_ms=(time.time() - t_start) * 1000,
            model_called=model_called,
            tool_used=tool_used,
        )
    except Exception as exc:
        logger.warning("[Telemetry] record error: %s", exc)


# ── quick actions endpoints ───────────────────────────────────────────────────

@assistant_bp.route("/quick_actions", methods=["GET"])
def list_quick_actions():
    _conv, _telem, qa, _digest = _get_services()
    user_key = session.get("user", "anon")
    return jsonify({"actions": qa.list_actions(user_key) if qa else []})


@assistant_bp.route("/quick_actions/save", methods=["POST"])
def save_quick_action():
    _conv, _telem, qa, _digest = _get_services()
    body = request.get_json(silent=True) or {}
    user_key = session.get("user", "anon")
    label = (body.get("label") or "").strip()
    query = (body.get("query") or "").strip()
    module = (body.get("module") or "sales").strip()
    if not label or not query:
        return jsonify({"error": "label and query are required"}), 400
    result = qa.save_action(user_key, label, query, module) if qa else {}
    return jsonify(result)


@assistant_bp.route("/quick_actions/<action_id>", methods=["DELETE"])
def delete_quick_action(action_id: str):
    _conv, _telem, qa, _digest = _get_services()
    user_key = session.get("user", "anon")
    removed = qa.delete_action(user_key, action_id) if qa else False
    return jsonify({"removed": removed})


# ── daily digest endpoint ─────────────────────────────────────────────────────

@assistant_bp.route("/sales/daily_digest", methods=["GET"])
def sales_daily_digest():
    _conv, _telem, _qa, digest_svc = _get_services()
    sales_stack = get_sales_stack()
    tenant_id = sales_stack["tenant_id"]
    digest = digest_svc.get_digest(tenant_id) if digest_svc else {}
    text = digest_svc.format_digest_text(digest) if digest_svc else ""
    return jsonify({"digest": digest, "summary": text, "tenant_id": tenant_id})


# ── telemetry endpoint ────────────────────────────────────────────────────────

@assistant_bp.route("/sales/telemetry", methods=["GET"])
def sales_telemetry():
    _conv, telem, _qa, _digest = _get_services()
    sales_stack = get_sales_stack()
    tenant_id = sales_stack["tenant_id"]
    session_token = session.get("user", "anon")
    return jsonify({
        "session": telem.get_session_stats(session_token) if telem else {},
        "global": telem.get_global_stats(tenant_id) if telem else {},
        "tenant_id": tenant_id,
    })


# ── conversation history endpoint ─────────────────────────────────────────────

@assistant_bp.route("/sales/history", methods=["GET"])
def sales_history():
    conv_store, _telem, _qa, _digest = _get_services()
    session_token = session.get("user", "anon")
    turns = conv_store.get_history(session_token) if conv_store else []
    return jsonify({"history": turns, "count": len(turns)})


@assistant_bp.route("/sales/history", methods=["DELETE"])
def clear_sales_history():
    conv_store, _telem, _qa, _digest = _get_services()
    session_token = session.get("user", "anon")
    if conv_store:
        conv_store.clear(session_token)
    return jsonify({"cleared": True})

