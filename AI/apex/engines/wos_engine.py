"""Weeks-of-Stock (WOS) Analytics Engine."""
import logging

logger = logging.getLogger("apex.inventiq")

LOW_WOS = 2.0
EXCESS_WOS = 8.0


def compute_wos(stock_qty: float, avg_daily_sales: float) -> float:
    if avg_daily_sales <= 0:
        return 0.0
    return (stock_qty / avg_daily_sales) / 7.0


def classify_wos(wos: float) -> str:
    if wos < LOW_WOS:
        return "LOW"
    elif wos > EXCESS_WOS:
        return "EXCESS"
    return "OK"


class WOSEngine:
    def analyze(self, inventory_rows: list) -> dict:
        """
        inventory_rows: list of dicts with keys:
            sku, location, category, stock_qty, transit_qty, avg_daily_sales
        """
        results = []
        for row in inventory_rows:
            try:
                stock = float(row.get("stock_qty", 0) or 0)
                transit = float(row.get("transit_qty", 0) or 0)
                ads = float(row.get("avg_daily_sales", 1) or 1)
                
                # Total available = current + incoming
                total_qty = stock + transit
                wos = compute_wos(total_qty, ads)
                status = classify_wos(wos)
                
                results.append({
                    **row,
                    "wos": round(wos, 2),
                    "status": status,
                })
            except Exception as e:
                logger.warning(f"WOS row error: {e} — row: {row}")
        counts = {"LOW": 0, "OK": 0, "EXCESS": 0}
        for r in results:
            counts[r["status"]] += 1
        avg_wos = (sum(r["wos"] for r in results) / len(results)) if results else 0
        return {
            "status": "success",
            "summary": {**counts, "total": len(results), "avg_wos": round(avg_wos, 2)},
            "data": results,
        }
