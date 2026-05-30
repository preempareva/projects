"""ML Service — predictive analytics engine for Apex.

Models trained on each tenant's DuckDB sales_data:
  • Revenue Forecaster   — Holt-Winters Exponential Smoothing (3-month ahead)
  • Demand Predictor     — Gradient Boosting Regressor with lag features
  • Regional Anomaly     — Z-score comparison of last month vs historical baseline
  • Product Segmenter    — K-Means clustering (declining / stable / growing / star)

All models are persisted to disk with joblib and refreshed automatically whenever
new data is ingested (triggered from SalesIngestionService).
"""
import json
import logging
import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

MIN_MONTHS_FORECAST = 3
MIN_ROWS_ML = 30


class MLService:
    """Machine-learning engine for sales analytics and predictive intelligence."""

    def __init__(self, db_root: str, model_dir: str | None = None):
        self.db_root = db_root
        self.model_dir = Path(model_dir or os.path.join(db_root, "ml_models"))
        self.model_dir.mkdir(parents=True, exist_ok=True)
        self._repo_cache: dict = {}

    # ── Internal helpers ──────────────────────────────────────────────────

    def _tenant_db_path(self, tenant_id: str) -> str:
        safe = tenant_id.replace(":", "-").replace("/", "-").replace("\\", "-")
        return os.path.join(self.db_root, f"{safe}.duckdb")

    def _get_repo(self, tenant_id: str):
        if tenant_id not in self._repo_cache:
            from repositories.ml_repository import MLRepository
            path = self._tenant_db_path(tenant_id)
            self._repo_cache[tenant_id] = MLRepository(db_path=path, tenant_id=tenant_id)
        return self._repo_cache[tenant_id]

    def _model_path(self, tenant_id: str, model_name: str) -> Path:
        safe = tenant_id.replace(":", "-").replace("/", "-").replace("\\", "-")
        d = self.model_dir / safe
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{model_name}.joblib"

    def _save(self, obj, tenant_id: str, model_name: str) -> str:
        import joblib
        path = self._model_path(tenant_id, model_name)
        joblib.dump(obj, path)
        return str(path)

    def _load(self, tenant_id: str, model_name: str):
        import joblib
        path = self._model_path(tenant_id, model_name)
        return joblib.load(path) if path.exists() else None

    # ── Training ──────────────────────────────────────────────────────────

    def train_all(self, tenant_id: str) -> dict:
        """Train all models for a tenant. Safe to call after every data upload."""
        repo = self._get_repo(tenant_id)
        row_count = repo.get_data_row_count()

        if row_count < MIN_ROWS_ML:
            return {
                "status": "skipped",
                "reason": f"Need at least {MIN_ROWS_ML} rows (have {row_count}).",
                "row_count": row_count,
            }

        results: dict = {}
        results["forecaster"] = self._train_forecaster(tenant_id, repo)
        results["demand_predictor"] = self._train_demand_predictor(tenant_id, repo)
        results["anomaly_detector"] = self._train_anomaly_detector(tenant_id, repo)
        results["product_segmenter"] = self._train_product_segmenter(tenant_id, repo)
        results["row_count"] = row_count
        results["status"] = "trained"
        results["trained_at"] = datetime.utcnow().isoformat()
        return results

    def _train_forecaster(self, tenant_id: str, repo) -> dict:
        try:
            from statsmodels.tsa.holtwinters import ExponentialSmoothing

            monthly = self._monthly_total(repo)
            if len(monthly) < MIN_MONTHS_FORECAST:
                return {"status": "skipped", "reason": f"Only {len(monthly)} months of data"}

            seasonal = "add" if len(monthly) >= 6 else None
            sp = min(12, len(monthly) // 2) if seasonal else None

            fit = ExponentialSmoothing(
                monthly,
                trend="add",
                seasonal=seasonal,
                seasonal_periods=sp,
                initialization_method="estimated",
            ).fit(optimized=True, use_brute=False)

            path = self._save({"fit": fit, "last_date": monthly.index[-1]}, tenant_id, "forecaster")
            repo.save_model_meta("forecaster", "ExponentialSmoothing",
                                 len(monthly), f"aic={fit.aic:.2f}", path)
            return {"status": "ok", "months": len(monthly)}
        except Exception as exc:
            logger.warning("Forecaster training failed: %s", exc)
            return {"status": "error", "error": str(exc)}

    def _train_demand_predictor(self, tenant_id: str, repo) -> dict:
        try:
            from sklearn.ensemble import GradientBoostingRegressor
            from sklearn.preprocessing import LabelEncoder

            df = repo.get_training_features()
            if len(df) < MIN_ROWS_ML:
                return {"status": "skipped", "reason": f"Only {len(df)} rows"}

            df["month"] = pd.to_datetime(df["month"])
            df = df.sort_values(["product_name", "region", "month"])

            le_p = LabelEncoder().fit(df["product_name"])
            le_r = LabelEncoder().fit(df["region"])
            df["p_enc"] = le_p.transform(df["product_name"])
            df["r_enc"] = le_r.transform(df["region"])
            df["mnum"] = df["month"].dt.month
            df["qtr"] = df["month"].dt.quarter

            for lag in (1, 2, 3):
                df[f"rev_lag{lag}"] = df.groupby(["product_name", "region"])["revenue"].shift(lag)
            df["qty_lag1"] = df.groupby(["product_name", "region"])["quantity"].shift(1)

            FEAT = ["p_enc", "r_enc", "mnum", "qtr", "rev_lag1", "rev_lag2", "rev_lag3", "qty_lag1"]
            df = df.dropna(subset=FEAT)
            X = df[FEAT].values

            gbr_rev = GradientBoostingRegressor(n_estimators=150, max_depth=4, learning_rate=0.1)
            gbr_rev.fit(X, df["revenue"].values)

            gbr_qty = GradientBoostingRegressor(n_estimators=150, max_depth=4, learning_rate=0.1)
            gbr_qty.fit(X, df["quantity"].values)

            bundle = {"gbr_rev": gbr_rev, "gbr_qty": gbr_qty,
                      "le_p": le_p, "le_r": le_r, "features": FEAT}
            path = self._save(bundle, tenant_id, "demand_predictor")
            repo.save_model_meta("demand_predictor", "GradientBoostingRegressor",
                                 len(df), "fitted", path)
            return {"status": "ok", "rows": len(df)}
        except Exception as exc:
            logger.warning("Demand predictor training failed: %s", exc)
            return {"status": "error", "error": str(exc)}

    def _train_anomaly_detector(self, tenant_id: str, repo) -> dict:
        """Stores per-region historical stats for Z-score comparison at inference time."""
        try:
            df = repo.get_region_monthly_matrix()
            if df.empty or len(df) < 6:
                return {"status": "skipped", "reason": "Insufficient regional data"}

            df["month"] = pd.to_datetime(df["month"])
            stats = {}
            for region, grp in df.groupby("region"):
                revs = grp.sort_values("month")["revenue"].values
                stats[region] = {
                    "mean": float(np.mean(revs)),
                    "std": float(np.std(revs) + 1e-6),
                    "history": revs.tolist(),
                }

            path = self._save({"stats": stats}, tenant_id, "anomaly_detector")
            repo.save_model_meta("anomaly_detector", "ZScore",
                                 len(df), "contamination=z>1.5", path)
            return {"status": "ok", "regions": list(stats.keys())}
        except Exception as exc:
            logger.warning("Anomaly detector training failed: %s", exc)
            return {"status": "error", "error": str(exc)}

    def _train_product_segmenter(self, tenant_id: str, repo) -> dict:
        try:
            from sklearn.cluster import KMeans
            from sklearn.preprocessing import StandardScaler

            df = repo.get_product_monthly_matrix()
            n_products = df["product_name"].nunique() if not df.empty else 0
            if n_products < 2:
                return {"status": "skipped", "reason": "Need at least 2 products"}

            df["month"] = pd.to_datetime(df["month"])
            feat = df.groupby("product_name").agg(
                total_rev=("revenue", "sum"),
                avg_rev=("revenue", "mean"),
                std_rev=("revenue", "std"),
                total_qty=("quantity", "sum"),
                months=("revenue", "count"),
            ).fillna(0)

            recent = df.sort_values("month").groupby("product_name").tail(3)
            old = df.sort_values("month").groupby("product_name").head(3)
            growth = (
                recent.groupby("product_name")["revenue"].mean()
                - old.groupby("product_name")["revenue"].mean()
            ) / (old.groupby("product_name")["revenue"].mean() + 1)
            feat["growth_rate"] = growth.fillna(0)

            k = min(4, n_products)
            scaler = StandardScaler()
            X = scaler.fit_transform(feat.fillna(0))
            km = KMeans(n_clusters=k, random_state=42, n_init=10)
            feat["cluster"] = km.fit_predict(X)

            # Label clusters: rank by composite score (revenue + growth)
            cmeans = feat.groupby("cluster")[["total_rev", "growth_rate"]].mean()
            cmeans["score"] = cmeans["total_rev"].rank() + cmeans["growth_rate"].rank()
            rank_map = cmeans["score"].rank(method="first").astype(int).to_dict()
            labels = {1: "declining", 2: "stable", 3: "growing", 4: "star"}
            c2seg = {c: labels.get(rank_map[c], "stable") for c in rank_map}
            feat["segment"] = feat["cluster"].map(c2seg)

            bundle = {
                "km": km, "scaler": scaler,
                "c2seg": c2seg,
                "product_segments": feat["segment"].to_dict(),
            }
            path = self._save(bundle, tenant_id, "product_segmenter")
            repo.save_model_meta("product_segmenter", "KMeans",
                                 len(df), f"k={k}", path)
            return {"status": "ok", "products": n_products, "k": k}
        except Exception as exc:
            logger.warning("Product segmenter training failed: %s", exc)
            return {"status": "error", "error": str(exc)}

    # ── Inference ─────────────────────────────────────────────────────────

    def forecast_revenue(
        self,
        tenant_id: str,
        periods: int = 3,
        product: str | None = None,
        region: str | None = None,
    ) -> dict:
        """Forecast total (or filtered) revenue for the next N months."""
        from statsmodels.tsa.holtwinters import ExponentialSmoothing

        repo = self._get_repo(tenant_id)

        # Auto-train if no model on disk yet
        if self._load(tenant_id, "forecaster") is None:
            result = self._train_forecaster(tenant_id, repo)
            if result["status"] != "ok":
                return {"error": "Forecaster not ready. Upload more data.", "details": result}

        try:
            monthly = self._monthly_series(repo, product=product, region=region)
            if len(monthly) < MIN_MONTHS_FORECAST:
                return {"error": f"Need at least {MIN_MONTHS_FORECAST} months for this filter."}

            seasonal = "add" if len(monthly) >= 6 else None
            sp = min(12, len(monthly) // 2) if seasonal else None
            fit = ExponentialSmoothing(
                monthly, trend="add", seasonal=seasonal,
                seasonal_periods=sp, initialization_method="estimated",
            ).fit(optimized=True, use_brute=False)

            fcast = fit.forecast(periods)
            last_actual = float(monthly.iloc[-1])
            rows = []
            for i, (idx, val) in enumerate(fcast.items()):
                predicted = max(0.0, float(val))
                rows.append({
                    "month": idx.strftime("%Y-%m"),
                    "predicted_revenue": round(predicted, 2),
                    "change_pct": round((predicted - last_actual) / (last_actual + 1) * 100, 1),
                })

            result = {
                "filter": {"product": product, "region": region},
                "periods": periods,
                "last_actual_revenue": round(last_actual, 2),
                "forecast": rows,
                "trend": "up" if rows[-1]["predicted_revenue"] > last_actual else "down",
                "model": "ExponentialSmoothing",
            }
            fkey = f"{product or 'all'}_{region or 'all'}_{periods}"
            repo.save_prediction("forecast", fkey, json.dumps(result))
            return result
        except Exception as exc:
            logger.error("Forecast failed: %s", exc)
            return {"error": f"Forecast failed: {exc}"}

    def predict_demand(
        self,
        tenant_id: str,
        product: str,
        region: str,
        target_month: str | None = None,
    ) -> dict:
        """Predict next month's revenue and quantity for a product-region pair."""
        repo = self._get_repo(tenant_id)
        bundle = self._load(tenant_id, "demand_predictor")
        if bundle is None:
            res = self._train_demand_predictor(tenant_id, repo)
            if res["status"] != "ok":
                return {"error": "Demand predictor not available.", "details": res}
            bundle = self._load(tenant_id, "demand_predictor")

        try:
            le_p, le_r = bundle["le_p"], bundle["le_r"]
            if product not in le_p.classes_:
                return {"error": f"Product '{product}' not seen in training data."}
            if region not in le_r.classes_:
                return {"error": f"Region '{region}' not seen in training data."}

            df = repo.get_training_features()
            df["month"] = pd.to_datetime(df["month"])
            hist = df[(df["product_name"] == product) & (df["region"] == region)].sort_values("month")
            if len(hist) < 3:
                return {"error": f"Need at least 3 months of history for {product}/{region}."}

            last3_rev = hist["revenue"].tail(3).values
            last1_qty = float(hist["quantity"].tail(1).values[0])
            tgt = pd.to_datetime(target_month) if target_month else (hist["month"].max() + pd.DateOffset(months=1))

            X = np.array([[
                le_p.transform([product])[0],
                le_r.transform([region])[0],
                tgt.month,
                (tgt.month - 1) // 3 + 1,
                float(last3_rev[-1]),
                float(last3_rev[-2] if len(last3_rev) >= 2 else last3_rev[-1]),
                float(last3_rev[-3] if len(last3_rev) >= 3 else last3_rev[-1]),
                last1_qty,
            ]])

            pred_rev = max(0.0, float(bundle["gbr_rev"].predict(X)[0]))
            pred_qty = max(0.0, float(bundle["gbr_qty"].predict(X)[0]))
            return {
                "product": product,
                "region": region,
                "target_month": tgt.strftime("%Y-%m"),
                "predicted_revenue": round(pred_rev, 2),
                "predicted_quantity": round(pred_qty, 2),
                "last_actual_revenue": round(float(last3_rev[-1]), 2),
                "change_pct": round((pred_rev - last3_rev[-1]) / (last3_rev[-1] + 1) * 100, 1),
            }
        except Exception as exc:
            logger.error("Demand prediction failed: %s", exc)
            return {"error": f"Prediction failed: {exc}"}

    def detect_anomalies(self, tenant_id: str) -> dict:
        """Return Z-score risk levels for each region vs its own historical baseline."""
        repo = self._get_repo(tenant_id)
        bundle = self._load(tenant_id, "anomaly_detector")
        if bundle is None:
            res = self._train_anomaly_detector(tenant_id, repo)
            if res["status"] != "ok":
                return {"error": "Anomaly detector not available.", "details": res}
            bundle = self._load(tenant_id, "anomaly_detector")

        try:
            df = repo.get_region_monthly_matrix()
            df["month"] = pd.to_datetime(df["month"])
            stats = bundle["stats"]
            results = []
            for region, grp in df.groupby("region"):
                revs = grp.sort_values("month")["revenue"].values
                if len(revs) == 0:
                    continue
                last_rev = float(revs[-1])
                prev_rev = float(revs[-2]) if len(revs) >= 2 else last_rev
                hist_stats = stats.get(region, {"mean": last_rev, "std": 1.0})
                z = (last_rev - hist_stats["mean"]) / hist_stats["std"]
                mom = (last_rev - prev_rev) / (prev_rev + 1) * 100

                risk = "high" if z < -1.5 else ("medium" if z < -0.5 else "normal")
                results.append({
                    "region": region,
                    "last_month_revenue": round(last_rev, 2),
                    "historical_avg": round(hist_stats["mean"], 2),
                    "z_score": round(z, 2),
                    "mom_change_pct": round(mom, 1),
                    "risk_level": risk,
                })
            results.sort(key=lambda x: x["z_score"])
            return {
                "regions": results,
                "flagged": [r for r in results if r["risk_level"] != "normal"],
                "method": "z_score_vs_historical",
            }
        except Exception as exc:
            logger.error("Anomaly detection failed: %s", exc)
            return {"error": f"Anomaly detection failed: {exc}"}

    def segment_products(self, tenant_id: str) -> dict:
        """Return product lifecycle segments (declining / stable / growing / star)."""
        repo = self._get_repo(tenant_id)
        bundle = self._load(tenant_id, "product_segmenter")
        if bundle is None:
            res = self._train_product_segmenter(tenant_id, repo)
            if res["status"] != "ok":
                return {"error": "Product segmenter not available.", "details": res}
            bundle = self._load(tenant_id, "product_segmenter")

        segs = bundle.get("product_segments", {})
        by_seg: dict = {}
        for prod, seg in segs.items():
            by_seg.setdefault(seg, []).append(prod)

        return {
            "segments": segs,
            "by_segment": by_seg,
            "summary": {s: len(ps) for s, ps in by_seg.items()},
        }

    def get_model_status(self, tenant_id: str) -> dict:
        repo = self._get_repo(tenant_id)
        return {
            "data_rows": repo.get_data_row_count(),
            "models_trained": repo.get_model_registry(),
            "can_train": repo.get_data_row_count() >= MIN_ROWS_ML,
            "min_rows_required": MIN_ROWS_ML,
        }

    def get_ml_insights(self, tenant_id: str) -> dict:
        """Combined insights payload for the chat assistant."""
        out: dict = {}
        for key, fn, kwargs in [
            ("revenue_forecast", self.forecast_revenue, {"periods": 3}),
            ("product_segments", self.segment_products, {}),
            ("regional_anomalies", self.detect_anomalies, {}),
        ]:
            result = fn(tenant_id, **kwargs)
            if "error" not in result:
                out[key] = result
        out["model_status"] = self.get_model_status(tenant_id)
        return out

    # ── Private helpers ───────────────────────────────────────────────────

    def _monthly_total(self, repo) -> pd.Series:
        df = repo.get_training_features()
        if df.empty:
            return pd.Series(dtype=float)
        df["month"] = pd.to_datetime(df["month"])
        return df.groupby("month")["revenue"].sum().sort_index()

    def _monthly_series(self, repo, product=None, region=None) -> pd.Series:
        df = repo.get_monthly_revenue(product=product, region=region)
        if df.empty:
            return pd.Series(dtype=float)
        df["ds"] = pd.to_datetime(df["ds"])
        return df.set_index("ds")["y"].sort_index()


    def train_from_sap_data(
        self,
        tenant_id: str,
        monthly_trend: list,
        top_products: list | None = None,
        top_states: list | None = None,
    ) -> dict:
        """Train revenue forecaster from SAP HANA live monthly trend data."""
        try:
            if not monthly_trend or len(monthly_trend) < MIN_MONTHS_FORECAST:
                return {"status": "skipped", "reason": f"Need ≥{MIN_MONTHS_FORECAST} months of SAP data"}

            from datetime import datetime as _dt
            rows = []
            for r in monthly_trend:
                try:
                    ym = str(r.get("MONTH", ""))
                    rev = float(r.get("REVENUE_CR") or 0)
                    rows.append({"ds": _dt.strptime(ym, "%Y%m"), "y": rev})
                except Exception:
                    continue

            if len(rows) < MIN_MONTHS_FORECAST:
                return {"status": "skipped", "reason": "Could not parse enough date entries from SAP data"}

            from statsmodels.tsa.holtwinters import ExponentialSmoothing

            series = pd.DataFrame(rows).set_index("ds")["y"].sort_index()
            seasonal = "add" if len(series) >= 6 else None
            sp = min(12, len(series) // 2) if seasonal else None

            fit = ExponentialSmoothing(
                series,
                trend="add",
                seasonal=seasonal,
                seasonal_periods=sp,
                initialization_method="estimated",
            ).fit(optimized=True, use_brute=False)

            path = self._save({"fit": fit, "last_date": series.index[-1]}, tenant_id, "forecaster")
            logger.info("SAP-trained forecaster for %s: %d months, aic=%.2f", tenant_id, len(series), fit.aic)
            return {"status": "ok", "months_used": len(series), "model": str(path)}
        except Exception as exc:
            logger.warning("SAP ML training failed for %s: %s", tenant_id, exc)
            return {"status": "error", "error": str(exc)}
