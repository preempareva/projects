"""ML tool handlers — LLM-callable wrappers around MLService.

Each function is registered in ToolRegistry and can be selected by the
orchestrator in response to natural-language queries like:
  "forecast sales next quarter"
  "which products are declining?"
  "are any regions underperforming?"
  "predict demand for Laptop A in North"
  "train the ML models"
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class MLTools:
    def __init__(self, ml_service, tenant_id_fn):
        """
        ml_service   — singleton MLService
        tenant_id_fn — callable() → current tenant_id (mirrors how other tools resolve tenant)
        """
        self.ml = ml_service
        self._get_tenant = tenant_id_fn

    # ── Forecasting ───────────────────────────────────────────────────────

    def forecast_revenue(
        self,
        periods: int = 3,
        product: str | None = None,
        region: str | None = None,
    ) -> dict:
        """Forecast total revenue for the next N months.

        Args:
            periods: Number of months to forecast (1–12, default 3).
            product: Optional product filter.
            region:  Optional region filter.
        """
        periods = max(1, min(int(periods), 12))
        result = self.ml.forecast_revenue(
            self._get_tenant(), periods=periods, product=product or None, region=region or None
        )
        if "error" in result:
            return {"status": "error", "message": result["error"]}

        fcast = result["forecast"]
        lines = [
            f"• {f['month']}: ₹{f['predicted_revenue']:,.0f} ({'+' if f['change_pct'] >= 0 else ''}{f['change_pct']}% vs last month)"
            for f in fcast
        ]
        trend_emoji = "📈" if result["trend"] == "up" else "📉"
        filter_note = ""
        if product or region:
            filter_note = f" (filter: {product or 'all products'} / {region or 'all regions'})"
        summary = (
            f"{trend_emoji} **Revenue Forecast — next {periods} month(s){filter_note}**\n\n"
            + "\n".join(lines)
            + f"\n\n*Last actual: ₹{result['last_actual_revenue']:,.0f}  |  Trend: {result['trend']}*"
        )
        return {
            "status": "ok",
            "summary": summary,
            "data": result,
        }

    # ── Demand Prediction ─────────────────────────────────────────────────

    def predict_demand(
        self,
        product: str,
        region: str,
        target_month: str | None = None,
    ) -> dict:
        """Predict next-month revenue and quantity for a specific product-region pair.

        Args:
            product:      Product name (must match dataset values).
            region:       Region name (must match dataset values).
            target_month: Optional YYYY-MM override (defaults to next month).
        """
        result = self.ml.predict_demand(
            self._get_tenant(), product=product, region=region, target_month=target_month or None
        )
        if "error" in result:
            return {"status": "error", "message": result["error"]}

        direction = "▲" if result["change_pct"] >= 0 else "▼"
        summary = (
            f"🔮 **Demand Prediction — {product} / {region} ({result['target_month']})**\n\n"
            f"• Predicted Revenue: ₹{result['predicted_revenue']:,.0f} "
            f"({direction}{abs(result['change_pct'])}% vs last actual)\n"
            f"• Predicted Quantity: {result['predicted_quantity']:,.0f} units\n"
            f"• Last Actual Revenue: ₹{result['last_actual_revenue']:,.0f}"
        )
        return {"status": "ok", "summary": summary, "data": result}

    # ── Anomaly Detection ─────────────────────────────────────────────────

    def detect_anomalies(self) -> dict:
        """Detect regions with abnormal revenue vs their own historical baseline."""
        result = self.ml.detect_anomalies(self._get_tenant())
        if "error" in result:
            return {"status": "error", "message": result["error"]}

        regions = result.get("regions", [])
        flagged = result.get("flagged", [])

        if not regions:
            return {"status": "ok", "summary": "No regional data available yet.", "data": result}

        lines = []
        for r in regions:
            icon = "🔴" if r["risk_level"] == "high" else ("🟡" if r["risk_level"] == "medium" else "🟢")
            lines.append(
                f"{icon} **{r['region']}**: ₹{r['last_month_revenue']:,.0f} "
                f"(avg ₹{r['historical_avg']:,.0f} | Z={r['z_score']:+.2f} | "
                f"MoM {'+' if r['mom_change_pct'] >= 0 else ''}{r['mom_change_pct']}%)"
            )

        alert = (
            f"⚠️ **{len(flagged)} region(s) flagged** as underperforming.\n\n"
            if flagged else "✅ All regions within normal performance range.\n\n"
        )
        summary = "📊 **Regional Anomaly Detection**\n\n" + alert + "\n".join(lines)
        return {"status": "ok", "summary": summary, "data": result}

    # ── Product Segmentation ──────────────────────────────────────────────

    def segment_products(self) -> dict:
        """Classify products into lifecycle segments: declining / stable / growing / star."""
        result = self.ml.segment_products(self._get_tenant())
        if "error" in result:
            return {"status": "error", "message": result["error"]}

        by_seg = result.get("by_segment", {})
        seg_icons = {"star": "⭐", "growing": "📈", "stable": "➡️", "declining": "📉"}
        lines = []
        for seg in ("star", "growing", "stable", "declining"):
            products = by_seg.get(seg, [])
            if products:
                icon = seg_icons.get(seg, "•")
                lines.append(f"{icon} **{seg.capitalize()}** ({len(products)}): {', '.join(products)}")

        summary = "🏷️ **Product Lifecycle Segments**\n\n" + ("\n".join(lines) or "No segments available.")
        return {"status": "ok", "summary": summary, "data": result}

    # ── Full Insights ─────────────────────────────────────────────────────

    def get_ml_insights(self) -> dict:
        """Return a combined predictive analytics brief: forecast + segments + anomalies."""
        result = self.ml.get_ml_insights(self._get_tenant())
        parts = []

        if "revenue_forecast" in result:
            fc = result["revenue_forecast"]
            fcast_rows = fc.get("forecast", [])
            if fcast_rows:
                parts.append(
                    f"📈 **3-Month Revenue Forecast** (trend: {fc.get('trend', '?')})\n"
                    + "\n".join(
                        f"  • {f['month']}: ₹{f['predicted_revenue']:,.0f}"
                        for f in fcast_rows
                    )
                )

        if "product_segments" in result:
            by_seg = result["product_segments"].get("by_segment", {})
            seg_lines = []
            for seg in ("star", "growing", "stable", "declining"):
                ps = by_seg.get(seg, [])
                if ps:
                    seg_lines.append(f"  • {seg.capitalize()}: {', '.join(ps)}")
            if seg_lines:
                parts.append("🏷️ **Product Segments**\n" + "\n".join(seg_lines))

        if "regional_anomalies" in result:
            flagged = result["regional_anomalies"].get("flagged", [])
            if flagged:
                parts.append(
                    "⚠️ **Regions at Risk**: "
                    + ", ".join(f"{r['region']} (Z={r['z_score']:+.2f})" for r in flagged)
                )

        ms = result.get("model_status", {})
        parts.append(
            f"🤖 *Models trained on {ms.get('data_rows', 0):,} rows | "
            f"{len(ms.get('models_trained', []))} model(s) active*"
        )

        summary = "**Predictive Analytics Brief**\n\n" + "\n\n".join(parts)
        return {"status": "ok", "summary": summary, "data": result}

    # ── Model Management ──────────────────────────────────────────────────

    def train_models(self) -> dict:
        """Trigger full ML model retraining on current data."""
        result = self.ml.train_all(self._get_tenant())
        if result.get("status") == "skipped":
            return {
                "status": "skipped",
                "summary": f"⚠️ Not enough data to train: {result.get('reason', '')}",
                "data": result,
            }
        if result.get("status") == "trained":
            trained = [k for k in ("forecaster", "demand_predictor", "anomaly_detector", "product_segmenter")
                       if result.get(k, {}).get("status") == "ok"]
            failed = [k for k in ("forecaster", "demand_predictor", "anomaly_detector", "product_segmenter")
                      if result.get(k, {}).get("status") == "error"]
            summary = (
                f"✅ **ML Training Complete** on {result.get('row_count', 0):,} rows\n\n"
                f"• Trained: {', '.join(trained) or 'none'}\n"
            )
            if failed:
                summary += f"• Errors: {', '.join(failed)}"
            return {"status": "ok", "summary": summary, "data": result}
        return {"status": "error", "summary": "Training failed.", "data": result}

    def get_model_status(self) -> dict:
        """Show which ML models are trained and when."""
        result = self.ml.get_model_status(self._get_tenant())
        registry = result.get("models_trained", [])
        if not registry:
            rows = result.get("data_rows", 0)
            min_req = result.get("min_rows_required", 30)
            msg = (
                f"No models trained yet. Upload at least {min_req} rows of sales data to enable ML. "
                f"Currently: {rows} rows."
                if rows < min_req
                else f"No models trained yet. Run /train-models or upload more data. Current rows: {rows}."
            )
            return {"status": "ok", "summary": f"🤖 {msg}", "data": result}

        lines = [
            f"• **{m['model']}** ({m['type']}) — trained {m['trained_at']} on {m['rows_used']} rows"
            for m in registry
        ]
        summary = (
            f"🤖 **ML Model Status** — {result['data_rows']:,} data rows\n\n"
            + "\n".join(lines)
        )
        return {"status": "ok", "summary": summary, "data": result}
