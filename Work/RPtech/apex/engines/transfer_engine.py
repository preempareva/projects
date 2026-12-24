"""Smart Transfer Recommendation Engine."""
import logging

logger = logging.getLogger("apex.inventiq")

TARGET_WOS = 4.0  # target weeks after transfer


class TransferEngine:
    def recommend(self, wos_results: list) -> dict:
        """
        Takes output of WOSEngine.analyze()['data'].
        Finds EXCESS → LOW matches per SKU and suggests transfer quantities.
        """
        from engines.wos_engine import compute_wos
        by_sku: dict = {}
        for row in wos_results:
            sku = row["sku"]
            if sku not in by_sku:
                by_sku[sku] = {"excess": [], "low": []}
            if row["status"] == "EXCESS":
                by_sku[sku]["excess"].append(row)
            elif row["status"] == "LOW":
                by_sku[sku]["low"].append(row)

        recommendations = []
        for sku, groups in by_sku.items():
            for src in groups["excess"]:
                for dst in groups["low"]:
                    ads = float(src.get("avg_daily_sales", 1) or 1)
                    ideal_stock = ads * 7 * TARGET_WOS
                    surplus = float(src.get("stock_qty", 0)) - ideal_stock
                    needed = ads * 7 * TARGET_WOS - float(dst.get("stock_qty", 0))
                    qty = int(min(surplus, needed))
                    if qty > 0:
                        recommendations.append({
                            "sku": sku,
                            "from_location": src["location"],
                            "to_location": dst["location"],
                            "transfer_qty": qty,
                            "from_wos": src["wos"],
                            "to_wos": dst["wos"],
                        })
        return {
            "status": "success",
            "total_recommendations": len(recommendations),
            "data": recommendations,
        }
