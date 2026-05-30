import logging

import duckdb
import pandas as pd

logger = logging.getLogger(__name__)


class MLRepository:
    """DuckDB feature-extraction layer for the ML service.

    Shares the same .duckdb file as SalesRepository — no separate DB needed.
    All methods return pandas DataFrames or primitive types for easy consumption.
    """

    def __init__(self, db_path: str, tenant_id: str):
        self.db_path = db_path
        self.tenant_id = tenant_id
        self._ensure_ml_tables()

    def _conn(self):
        return duckdb.connect(self.db_path)

    def _ensure_ml_tables(self):
        with self._conn() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS ml_model_registry (
                    tenant_id   VARCHAR,
                    model_name  VARCHAR,
                    model_type  VARCHAR,
                    trained_at  TIMESTAMP,
                    data_rows   INTEGER,
                    metrics     VARCHAR,
                    model_path  VARCHAR
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS ml_predictions_cache (
                    tenant_id       VARCHAR,
                    prediction_type VARCHAR,
                    filter_key      VARCHAR,
                    payload         VARCHAR,
                    generated_at    TIMESTAMP
                )
            """)

    # ── Feature Extraction ────────────────────────────────────────────────

    def get_monthly_revenue(self, product: str | None = None, region: str | None = None) -> pd.DataFrame:
        """Monthly revenue series: columns [ds (date), y (float)]."""
        filters = ["tenant_id = ?"]
        params: list = [self.tenant_id]
        if product:
            filters.append("product_name = ?")
            params.append(product)
        if region:
            filters.append("region = ?")
            params.append(region)
        where = " AND ".join(filters)
        sql = f"""
            SELECT DATE_TRUNC('month', date)::DATE AS ds,
                   SUM(revenue) AS y
            FROM   sales_data
            WHERE  {where}
            GROUP  BY 1
            ORDER  BY 1
        """
        with self._conn() as con:
            return con.execute(sql, params).df()

    def get_product_monthly_matrix(self) -> pd.DataFrame:
        """All products × months: product_name, month, revenue, quantity."""
        sql = """
            SELECT product_name,
                   DATE_TRUNC('month', date)::DATE AS month,
                   SUM(revenue)  AS revenue,
                   SUM(quantity) AS quantity
            FROM   sales_data
            WHERE  tenant_id = ?
            GROUP  BY 1, 2
            ORDER  BY 1, 2
        """
        with self._conn() as con:
            return con.execute(sql, [self.tenant_id]).df()

    def get_region_monthly_matrix(self) -> pd.DataFrame:
        """All regions × months: region, month, revenue, quantity."""
        sql = """
            SELECT region,
                   DATE_TRUNC('month', date)::DATE AS month,
                   SUM(revenue)  AS revenue,
                   SUM(quantity) AS quantity
            FROM   sales_data
            WHERE  tenant_id = ?
            GROUP  BY 1, 2
            ORDER  BY 1, 2
        """
        with self._conn() as con:
            return con.execute(sql, [self.tenant_id]).df()

    def get_training_features(self) -> pd.DataFrame:
        """Product × region × month aggregates — used as supervised-learning features."""
        sql = """
            SELECT product_name, region,
                   DATE_TRUNC('month', date)::DATE AS month,
                   SUM(revenue)  AS revenue,
                   SUM(quantity) AS quantity
            FROM   sales_data
            WHERE  tenant_id = ?
            GROUP  BY 1, 2, 3
            ORDER  BY 1, 2, 3
        """
        with self._conn() as con:
            return con.execute(sql, [self.tenant_id]).df()

    def get_data_row_count(self) -> int:
        with self._conn() as con:
            result = con.execute(
                "SELECT COUNT(*) FROM sales_data WHERE tenant_id = ?",
                [self.tenant_id],
            ).fetchone()
            return int(result[0]) if result else 0

    def get_unique_products(self) -> list[str]:
        with self._conn() as con:
            return [
                r[0] for r in con.execute(
                    "SELECT DISTINCT product_name FROM sales_data WHERE tenant_id = ? ORDER BY 1",
                    [self.tenant_id],
                ).fetchall()
            ]

    def get_unique_regions(self) -> list[str]:
        with self._conn() as con:
            return [
                r[0] for r in con.execute(
                    "SELECT DISTINCT region FROM sales_data WHERE tenant_id = ? ORDER BY 1",
                    [self.tenant_id],
                ).fetchall()
            ]

    # ── Model Registry ────────────────────────────────────────────────────

    def save_model_meta(
        self,
        model_name: str,
        model_type: str,
        data_rows: int,
        metrics: str,
        model_path: str,
    ) -> None:
        with self._conn() as con:
            con.execute(
                "DELETE FROM ml_model_registry WHERE tenant_id = ? AND model_name = ?",
                [self.tenant_id, model_name],
            )
            con.execute(
                """INSERT INTO ml_model_registry
                   (tenant_id, model_name, model_type, trained_at, data_rows, metrics, model_path)
                   VALUES (?, ?, ?, CURRENT_TIMESTAMP, ?, ?, ?)""",
                [self.tenant_id, model_name, model_type, data_rows, metrics, model_path],
            )

    def get_model_registry(self) -> list[dict]:
        with self._conn() as con:
            rows = con.execute(
                """SELECT model_name, model_type, trained_at, data_rows, metrics
                   FROM   ml_model_registry
                   WHERE  tenant_id = ?
                   ORDER  BY trained_at DESC""",
                [self.tenant_id],
            ).fetchall()
        return [
            {
                "model": r[0],
                "type": r[1],
                "trained_at": str(r[2]),
                "rows_used": r[3],
                "metrics": r[4],
            }
            for r in rows
        ]

    # ── Prediction Cache ──────────────────────────────────────────────────

    def save_prediction(self, prediction_type: str, filter_key: str, payload: str) -> None:
        with self._conn() as con:
            con.execute(
                """DELETE FROM ml_predictions_cache
                   WHERE tenant_id = ? AND prediction_type = ? AND filter_key = ?""",
                [self.tenant_id, prediction_type, filter_key],
            )
            con.execute(
                """INSERT INTO ml_predictions_cache
                   (tenant_id, prediction_type, filter_key, payload, generated_at)
                   VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)""",
                [self.tenant_id, prediction_type, filter_key, payload],
            )

    def get_prediction(self, prediction_type: str, filter_key: str = "") -> str | None:
        with self._conn() as con:
            result = con.execute(
                """SELECT payload FROM ml_predictions_cache
                   WHERE tenant_id = ? AND prediction_type = ? AND filter_key = ?""",
                [self.tenant_id, prediction_type, filter_key],
            ).fetchone()
        return result[0] if result else None
