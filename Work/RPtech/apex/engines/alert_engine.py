"""Alert Engine — evaluates mapping/stock results and produces actionable alerts."""
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

_IST = ZoneInfo("Asia/Kolkata")

logger = logging.getLogger("apex.alerts")


class AlertEngine:
    def evaluate_po_mapping(self, mapping_results: list) -> dict:
        alerts = []
        for r in mapping_results:
            if r.get("status") == "CRITICAL":
                alerts.append({
                    "alert_type": "PO_COVERAGE",
                    "severity": "CRITICAL",
                    "entity": r.get("po_number"),
                    "material": r.get("material"),
                    "coverage_pct": round(r.get("coverage", 0) * 100, 1),
                    "recommended_action": "RAISE_PR",
                    "message": (
                        f"PO {r.get('po_number')} for {r.get('material')} is critically "
                        f"understocked ({r.get('coverage', 0):.0%} coverage). Raise PR immediately."
                    ),
                    "timestamp": datetime.now(tz=_IST).isoformat(),
                })
            elif r.get("status") == "PARTIAL":
                alerts.append({
                    "alert_type": "PO_COVERAGE",
                    "severity": "WARNING",
                    "entity": r.get("po_number"),
                    "material": r.get("material"),
                    "coverage_pct": round(r.get("coverage", 0) * 100, 1),
                    "recommended_action": "REALLOCATE",
                    "message": (
                        f"PO {r.get('po_number')} has partial stock "
                        f"({r.get('coverage', 0):.0%} coverage). Consider reallocation."
                    ),
                    "timestamp": datetime.now(tz=_IST).isoformat(),
                })
        return {
            "status": "success",
            "critical_count": sum(1 for a in alerts if a["severity"] == "CRITICAL"),
            "warning_count": sum(1 for a in alerts if a["severity"] == "WARNING"),
            "data": alerts,
        }

    def evaluate_live_stock(self, stock_rows: list) -> dict:
        alerts = []
        for row in stock_rows:
            qty = float(row.get("qty", 0) or 0)
            threshold = float(row.get("threshold", 10) or 10)
            if qty == 0:
                alerts.append({
                    "alert_type": "LIVE_STOCK",
                    "severity": "ZERO",
                    "entity": f"{row.get('brand')} – {row.get('model')}",
                    "qty": 0,
                    "threshold": threshold,
                    "recommended_action": "IMMEDIATE_REPLENISHMENT",
                    "message": (
                        f"{row.get('brand')} {row.get('model')} is at ZERO stock. "
                        "Immediate action required."
                    ),
                    "timestamp": datetime.now(tz=_IST).isoformat(),
                })
            elif qty <= threshold:
                alerts.append({
                    "alert_type": "LIVE_STOCK",
                    "severity": "LOW",
                    "entity": f"{row.get('brand')} – {row.get('model')}",
                    "qty": qty,
                    "threshold": threshold,
                    "recommended_action": "REORDER",
                    "message": (
                        f"{row.get('brand')} {row.get('model')} is at {int(qty)} units "
                        f"(threshold: {int(threshold)})."
                    ),
                    "timestamp": datetime.now(tz=_IST).isoformat(),
                })
        return {
            "status": "success",
            "zero_count": sum(1 for a in alerts if a["severity"] == "ZERO"),
            "low_count": sum(1 for a in alerts if a["severity"] == "LOW"),
            "data": alerts,
        }
