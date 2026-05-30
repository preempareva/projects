"""JBL Tracker Service — reads the JBL TRACKER REPORT.XLSX as temp SO/PO data.

Column map (from actual file):
  Plant, Name, Customer Code, Customer Name, PO No., PO Date, PO Expiry,
  Pur.Grp., Material, Desc., Sales Order, SO Date, SO Qty, SO unit Price,
  Total SO Value, Invoice No., Invoice date, Invoice Qty., Inv Unit Price,
  Total Inv Value, Pending Qty., Total Pending Value, Status
"""
from __future__ import annotations

import logging
import os
from datetime import date, datetime
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

_IST = ZoneInfo("Asia/Kolkata")


def _today_ist() -> date:
    return datetime.now(tz=_IST).date()

logger = logging.getLogger("apex.jbl_tracker")

_TRACKER_PATH = os.getenv(
    "JBL_TRACKER_PATH",
    r"C:\Users\preemp\Downloads\JBL TRACKER REPORT.XLSX",
)


def _to_date(val) -> str:
    if val is None:
        return ""
    if isinstance(val, (datetime, date)):
        return val.strftime("%d %b %Y")
    s = str(val).strip()
    if not s:
        return ""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s.split(" ")[0], fmt.split(" ")[0]).strftime("%d %b %Y")
        except Exception:
            pass
    return s


def _safe_float(val) -> float:
    try:
        return float(val or 0)
    except Exception:
        return 0.0


def _safe_int(val) -> int:
    try:
        return int(float(val or 0))
    except Exception:
        return 0


@lru_cache(maxsize=1)
def _load_rows() -> list[dict]:
    """Load and cache JBL tracker rows from the Excel file."""
    try:
        import openpyxl
    except ImportError:
        logger.warning("openpyxl not installed — JBL tracker unavailable")
        return []

    if not os.path.exists(_TRACKER_PATH):
        logger.warning("JBL tracker file not found: %s", _TRACKER_PATH)
        return []

    try:
        wb = openpyxl.load_workbook(_TRACKER_PATH, read_only=True, data_only=True)
        ws = wb.active
        raw = list(ws.iter_rows(values_only=True))
        wb.close()
    except Exception as exc:
        logger.error("Failed to read JBL tracker: %s", exc)
        return []

    if not raw:
        return []

    headers = [str(h or "").strip() for h in raw[0]]
    rows = []
    for r in raw[1:]:
        if all(v is None for v in r):
            continue
        rows.append(dict(zip(headers, r)))
    return rows


def _invalidate_cache():
    _load_rows.cache_clear()


# ── Public API ─────────────────────────────────────────────────────────────────

def get_po_table_rows() -> list[dict]:
    """Return rows formatted for /inventory/api/po-table."""
    from data.master_data import get_brand_name, get_branch_name
    rows = _load_rows()
    out = []
    today = _today_ist()
    for r in rows:
        plant = str(r.get("Plant") or "").strip()
        pur_grp = str(r.get("Pur.Grp.") or "").strip()
        material = str(r.get("Material") or "").strip()
        pending_qty = _safe_int(r.get("Pending Qty."))
        so_qty = _safe_int(r.get("SO Qty"))
        invoice_qty = _safe_int(r.get("Invoice Qty."))

        po_expiry_raw = r.get("PO Expiry")
        po_expiry_str = _to_date(po_expiry_raw)

        coverage = invoice_qty / so_qty if so_qty > 0 else 1.0
        if coverage >= 0.9:
            status = "COVERED"
        elif pending_qty == 0:
            status = "COVERED"
        elif coverage >= 0.5:
            status = "PARTIAL"
        else:
            status = "CRITICAL"

        out.append({
            "name": str(r.get("Name") or "").strip(),
            "customer": str(r.get("Customer Name") or "").strip(),
            "po_number": str(r.get("PO No.") or "").strip(),
            "po_date": _to_date(r.get("PO Date")),
            "po_expiry": po_expiry_str,
            "pur_grp": pur_grp,
            "brand": get_brand_name(pur_grp) if pur_grp else pur_grp,
            "material": material,
            "material_desc": str(r.get("Desc.") or "").strip(),
            "so_qty": so_qty,
            "invoice_qty": invoice_qty,
            "invoice_date": _to_date(r.get("Invoice date")),
            "pending_qty": pending_qty,
            "pending_value": _safe_float(r.get("Total Pending Value")),
            "status": status,
            "plant": plant,
            "branch": get_branch_name(plant) if plant else plant,
            "stock": 0,
            "transit": 0,
        })
    return out


def get_ageing_rows() -> list[dict]:
    """Return rows enriched with ageing days for the ageing report."""
    from data.master_data import get_brand_name, get_branch_name
    rows = _load_rows()
    today = _today_ist()
    out = []
    for r in rows:
        po_date_raw = r.get("PO Date")
        invoice_date_raw = r.get("Invoice date")
        pending_qty = _safe_int(r.get("Pending Qty."))
        plant = str(r.get("Plant") or "").strip()
        pur_grp = str(r.get("Pur.Grp.") or "").strip()
        material = str(r.get("Material") or "").strip()
        status = str(r.get("Status") or "OPEN").strip().upper()

        # PO age = days since PO date
        po_age_days = 0
        if po_date_raw:
            try:
                if isinstance(po_date_raw, (datetime, date)):
                    po_dt = po_date_raw.date() if isinstance(po_date_raw, datetime) else po_date_raw
                else:
                    po_dt = datetime.strptime(str(po_date_raw).split(" ")[0], "%Y-%m-%d").date()
                po_age_days = (today - po_dt).days
            except Exception:
                pass

        # Invoice age = days since invoice (for invoiced qty)
        inv_age_days = 0
        if invoice_date_raw:
            try:
                if isinstance(invoice_date_raw, (datetime, date)):
                    inv_dt = invoice_date_raw.date() if isinstance(invoice_date_raw, datetime) else invoice_date_raw
                else:
                    inv_dt = datetime.strptime(str(invoice_date_raw).split(" ")[0], "%Y-%m-%d").date()
                inv_age_days = (today - inv_dt).days
            except Exception:
                pass

        # Ageing bucket
        if po_age_days <= 30:
            bucket = "0-30"
        elif po_age_days <= 60:
            bucket = "31-60"
        elif po_age_days <= 90:
            bucket = "61-90"
        else:
            bucket = "90+"

        out.append({
            "plant": plant,
            "branch": get_branch_name(plant) if plant else plant,
            "pur_grp": pur_grp,
            "brand": get_brand_name(pur_grp) if pur_grp else pur_grp,
            "material": material,
            "material_desc": str(r.get("Desc.") or "").strip(),
            "customer": str(r.get("Customer Name") or "").strip(),
            "po_date": _to_date(po_date_raw),
            "po_age_days": po_age_days,
            "invoice_date": _to_date(invoice_date_raw),
            "invoice_age_days": inv_age_days,
            "so_qty": _safe_int(r.get("SO Qty")),
            "invoice_qty": _safe_int(r.get("Invoice Qty.")),
            "pending_qty": pending_qty,
            "pending_value": _safe_float(r.get("Total Pending Value")),
            "status": status,
            "bucket": bucket,
        })
    return out


def _days_between(d1, d2):
    """Return days from d1 to d2; None if either is missing or result is negative."""
    def _parse(v):
        if v is None:
            return None
        if isinstance(v, (datetime, date)):
            return v.date() if isinstance(v, datetime) else v
        s = str(v).strip().split(" ")[0]
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
            try:
                return datetime.strptime(s, fmt).date()
            except Exception:
                pass
        return None
    a, b = _parse(d1), _parse(d2)
    if a is None or b is None:
        return None
    diff = (b - a).days
    return float(diff) if diff >= 0 else None


def get_fill_days_rows() -> list[dict]:
    """Compute avg fill-day pipeline per branch from JBL tracker (PO→SO, SO→Invoice)."""
    from data.master_data import get_branch_name
    rows = _load_rows()
    by_branch: dict[str, dict] = {}
    for r in rows:
        plant = str(r.get("Plant") or "").strip()
        branch = get_branch_name(plant) if plant else plant
        if not branch:
            continue
        po_so = _days_between(r.get("PO Date"), r.get("SO Date"))
        so_inv = _days_between(r.get("SO Date"), r.get("Invoice date"))
        if branch not in by_branch:
            by_branch[branch] = {"po_so": [], "so_inv": [], "plant": plant}
        if po_so is not None:
            by_branch[branch]["po_so"].append(po_so)
        if so_inv is not None:
            by_branch[branch]["so_inv"].append(so_inv)
    result = []
    for branch, d in sorted(by_branch.items()):
        po_so_avg = round(sum(d["po_so"]) / len(d["po_so"]), 1) if d["po_so"] else 0
        so_inv_avg = round(sum(d["so_inv"]) / len(d["so_inv"]), 1) if d["so_inv"] else 0
        result.append({
            "branch": branch,
            "plant": d["plant"],
            "po_so_days": po_so_avg,
            "so_invoice_days": so_inv_avg,
            "invoice_delivery_days": 0,
            "total_days": round(po_so_avg + so_inv_avg, 1),
        })
    result.sort(key=lambda x: -x["total_days"])
    return result


def get_wos_rows(branch_filter: str = "", brand_filter: str = "") -> list[dict]:
    """Return WOS-style rows for InventIQ dashboard from tracker data."""
    rows = get_ageing_rows()
    out = []
    # Aggregate by material+branch
    agg: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        if branch_filter and r["plant"] != branch_filter and r["branch"] != branch_filter:
            continue
        if brand_filter and r["pur_grp"] != brand_filter and r["brand"] != brand_filter:
            continue
        key = (r["material"], r["plant"])
        if key not in agg:
            agg[key] = {
                "material": r["material"],
                "material_desc": r["material_desc"],
                "branch": r["branch"],
                "plant": r["plant"],
                "brand": r["brand"],
                "pur_grp": r["pur_grp"],
                "so_qty": 0,
                "invoice_qty": 0,
                "pending_qty": 0,
                "pending_value": 0.0,
                "avg_po_age": [],
            }
        agg[key]["so_qty"] += r["so_qty"]
        agg[key]["invoice_qty"] += r["invoice_qty"]
        agg[key]["pending_qty"] += r["pending_qty"]
        agg[key]["pending_value"] += r["pending_value"]
        agg[key]["avg_po_age"].append(r["po_age_days"])

    for key, d in agg.items():
        ages = d.pop("avg_po_age")
        avg_age = round(sum(ages) / len(ages), 1) if ages else 0
        # WOS: treat pending_qty as stock, avg daily demand = so_qty / 90
        avg_daily = d["so_qty"] / 90 if d["so_qty"] > 0 else 0
        wos = round(d["pending_qty"] / avg_daily / 7, 1) if avg_daily > 0 else 0
        if wos < 2:
            wos_status = "LOW"
        elif wos > 8:
            wos_status = "EXCESS"
        else:
            wos_status = "OK"
        out.append({
            **d,
            "avg_po_age_days": avg_age,
            "avg_daily_demand": round(avg_daily, 2),
            "wos": wos,
            "wos_status": wos_status,
        })
    return out


def get_invoice_aggregates() -> dict:
    """Aggregate invoice/SO/pending monetary values by brand, material, customer, branch.

    Uses 'Total Inv Value', 'Total SO Value', 'Total Pending Value' columns from the tracker.
    """
    from data.master_data import get_brand_name, get_branch_name
    rows = _load_rows()

    by_brand: dict = {}
    by_material: dict = {}
    by_customer: dict = {}
    by_branch: dict = {}

    def _acc(d: dict, iv, sv, pv, iq, sq, pq) -> None:
        d["inv_val"]  += iv
        d["so_val"]   += sv
        d["pend_val"] += pv
        d["inv_qty"]  += iq
        d["so_qty"]   += sq
        d["pend_qty"] += pq

    for r in rows:
        plant    = str(r.get("Plant") or "").strip()
        pur_grp  = str(r.get("Pur.Grp.") or "").strip()
        material = str(r.get("Material") or "").strip()
        desc     = str(r.get("Desc.") or "")[:35]
        customer = str(r.get("Customer Name") or "").strip() or "Unknown"
        brand    = get_brand_name(pur_grp) if pur_grp else (pur_grp or "Other")
        branch   = get_branch_name(plant)  if plant   else (plant  or "Other")

        iv = _safe_float(r.get("Total Inv Value"))
        sv = _safe_float(r.get("Total SO Value"))
        pv = _safe_float(r.get("Total Pending Value"))
        iq = _safe_int(r.get("Invoice Qty."))
        sq = _safe_int(r.get("SO Qty"))
        pq = _safe_int(r.get("Pending Qty."))

        if brand not in by_brand:
            by_brand[brand] = dict(inv_val=0.0, so_val=0.0, pend_val=0.0, inv_qty=0, so_qty=0, pend_qty=0)
        _acc(by_brand[brand], iv, sv, pv, iq, sq, pq)

        if material not in by_material:
            by_material[material] = dict(desc=desc, brand=brand,
                                         inv_val=0.0, so_val=0.0, pend_val=0.0,
                                         inv_qty=0, so_qty=0, pend_qty=0)
        _acc(by_material[material], iv, sv, pv, iq, sq, pq)

        if customer not in by_customer:
            by_customer[customer] = dict(inv_val=0.0, so_val=0.0, pend_val=0.0, inv_qty=0, so_qty=0, pend_qty=0)
        _acc(by_customer[customer], iv, sv, pv, iq, sq, pq)

        if branch not in by_branch:
            by_branch[branch] = dict(inv_val=0.0, so_val=0.0, pend_val=0.0, inv_qty=0, so_qty=0, pend_qty=0)
        _acc(by_branch[branch], iv, sv, pv, iq, sq, pq)

    return {
        "by_brand":       by_brand,
        "by_material":    by_material,
        "by_customer":    by_customer,
        "by_branch":      by_branch,
        "total_rows":     len(rows),
        "total_inv_val":  sum(v["inv_val"]  for v in by_brand.values()),
        "total_so_val":   sum(v["so_val"]   for v in by_brand.values()),
        "total_pend_val": sum(v["pend_val"] for v in by_brand.values()),
    }

