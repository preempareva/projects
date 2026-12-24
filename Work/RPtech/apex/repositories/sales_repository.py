import json
import os
import uuid
from datetime import datetime
from typing import List, Dict, Optional

import duckdb


class SalesRepository:
    def __init__(self, db_path: str = "data/sales.duckdb", tenant_id: str = "default"):
        self.db_path = db_path
        self.tenant_id = tenant_id
        db_dir = os.path.dirname(db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        self._ensure_schema()

    def _get_conn(self):
        return duckdb.connect(self.db_path)

    def _active_tenant(self, tenant_id: Optional[str] = None) -> str:
        return tenant_id or self.tenant_id

    def _ensure_schema(self):
        conn = self._get_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sales_data (
                tenant_id VARCHAR,
                id BIGINT,
                product_name VARCHAR,
                region VARCHAR,
                quantity DOUBLE,
                revenue DOUBLE,
                date DATE
            )
        """)
        conn.execute("ALTER TABLE sales_data ADD COLUMN IF NOT EXISTS tenant_id VARCHAR")
        conn.execute("UPDATE sales_data SET tenant_id = ? WHERE tenant_id IS NULL", [self.tenant_id])
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sales_dataset_metadata (
                tenant_id VARCHAR PRIMARY KEY,
                dataset_name VARCHAR,
                row_count BIGINT,
                uploaded_at TIMESTAMP,
                start_date DATE,
                end_date DATE
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS workspace_memory (
                tenant_id VARCHAR,
                memory_key VARCHAR,
                value_json VARCHAR,
                updated_at TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS workspace_attachments (
                tenant_id VARCHAR,
                attachment_id VARCHAR,
                file_name VARCHAR,
                file_ext VARCHAR,
                file_type VARCHAR,
                category VARCHAR,
                file_path VARCHAR,
                attached_at TIMESTAMP,
                extracted_preview VARCHAR,
                ingested_to_sales BOOLEAN,
                row_count BIGINT
            )
        """)
        conn.execute("ALTER TABLE workspace_attachments ADD COLUMN IF NOT EXISTS extraction_method VARCHAR")
        conn.execute("ALTER TABLE workspace_attachments ADD COLUMN IF NOT EXISTS ocr_used BOOLEAN")
        conn.execute("ALTER TABLE workspace_attachments ADD COLUMN IF NOT EXISTS document_type VARCHAR")
        conn.execute("ALTER TABLE workspace_attachments ADD COLUMN IF NOT EXISTS warnings_json VARCHAR")
        conn.execute("ALTER TABLE workspace_attachments ADD COLUMN IF NOT EXISTS classification_confidence DOUBLE")
        conn.execute("ALTER TABLE workspace_attachments ADD COLUMN IF NOT EXISTS table_count BIGINT")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS workspace_document_content (
                tenant_id VARCHAR,
                attachment_id VARCHAR,
                file_name VARCHAR,
                chunk_index BIGINT,
                content_type VARCHAR,
                extraction_method VARCHAR,
                extracted_text VARCHAR,
                created_at TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS usecase_tracker (
                tenant_id VARCHAR,
                use_case_id VARCHAR,
                department VARCHAR,
                it_owner VARCHAR,
                business_owner VARCHAR,
                progress VARCHAR,
                use_case_name VARCHAR,
                description VARCHAR,
                priority VARCHAR,
                trigger_frequency VARCHAR,
                current_pain VARCHAR,
                business_objective VARCHAR,
                it_objective VARCHAR,
                inputs VARCHAR,
                outputs VARCHAR,
                requirements_to_be VARCHAR,
                suggested_automation VARCHAR,
                solution_found VARCHAR,
                user_volume VARCHAR,
                urs_update VARCHAR,
                task_update VARCHAR,
                technology_used VARCHAR,
                roi_notes VARCHAR,
                productivity_enhancement VARCHAR,
                monthly_hours_saved DOUBLE,
                tracker_dataset_name VARCHAR,
                uploaded_at TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS workspace_tools (
                tenant_id VARCHAR,
                tool_name VARCHAR,
                module_name VARCHAR,
                category VARCHAR,
                description VARCHAR,
                entrypoint VARCHAR,
                execution_type VARCHAR,
                input_schema_json VARCHAR,
                output_schema_json VARCHAR,
                dependency_json VARCHAR,
                is_enabled BOOLEAN,
                version VARCHAR,
                created_at TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tool_runs (
                run_id VARCHAR,
                tenant_id VARCHAR,
                workspace_id VARCHAR,
                tool_name VARCHAR,
                module_name VARCHAR,
                run_status VARCHAR,
                input_payload_json VARCHAR,
                output_payload_json VARCHAR,
                stdout_text VARCHAR,
                stderr_text VARCHAR,
                output_file_path VARCHAR,
                started_at TIMESTAMP,
                finished_at TIMESTAMP,
                elapsed_ms DOUBLE
            )
        """)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS project_powerbi_reports (
                tenant_id VARCHAR,
                report_name VARCHAR,
                workspace_name VARCHAR,
                workspace_id VARCHAR,
                dataset_id VARCHAR,
                report_id VARCHAR,
                embed_url VARCHAR,
                connected_at TIMESTAMP,
                metadata_json VARCHAR
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS powerbi_query_runs (
                run_id VARCHAR,
                tenant_id VARCHAR,
                dataset_id VARCHAR,
                dax_query VARCHAR,
                status VARCHAR,
                row_count BIGINT,
                result_json VARCHAR,
                error_text VARCHAR,
                created_at TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS powerbi_exports (
                export_id VARCHAR,
                tenant_id VARCHAR,
                report_id VARCHAR,
                report_name VARCHAR,
                status VARCHAR,
                artifact_path VARCHAR,
                metadata_json VARCHAR,
                created_at TIMESTAMP
            )
            """
        )
        conn.close()

    def replace_sales_data_from_dataframe(self, df, dataset_name: str = "uploaded_dataset", tenant_id: Optional[str] = None):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        conn.execute("DELETE FROM sales_data WHERE COALESCE(tenant_id, ?) = ?", [self.tenant_id, active_tenant])
        conn.register("df_view", df)
        conn.execute("""
            INSERT INTO sales_data (tenant_id, id, product_name, region, quantity, revenue, date)
            SELECT
                ?,
                id,
                product_name,
                region,
                quantity,
                revenue,
                date
            FROM df_view
        """, [active_tenant])
        conn.execute("DELETE FROM sales_dataset_metadata WHERE tenant_id = ?", [active_tenant])
        conn.execute("""
            INSERT INTO sales_dataset_metadata (tenant_id, dataset_name, row_count, uploaded_at, start_date, end_date)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [
            active_tenant,
            dataset_name,
            len(df),
            datetime.utcnow(),
            df["date"].min() if not df.empty else None,
            df["date"].max() if not df.empty else None,
        ])
        conn.close()

    def set_business_memory(self, memory_key: str, value, tenant_id: Optional[str] = None):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        conn.execute("DELETE FROM workspace_memory WHERE tenant_id = ? AND memory_key = ?", [active_tenant, memory_key])
        conn.execute(
            """
            INSERT INTO workspace_memory (tenant_id, memory_key, value_json, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            [active_tenant, memory_key, json.dumps(value), datetime.utcnow()],
        )
        conn.close()

    def get_business_memory(self, memory_key: str, tenant_id: Optional[str] = None, default=None):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        row = conn.execute(
            """
            SELECT value_json
            FROM workspace_memory
            WHERE tenant_id = ? AND memory_key = ?
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            [active_tenant, memory_key],
        ).fetchone()
        conn.close()
        if not row or row[0] is None:
            return default
        try:
            return json.loads(row[0])
        except json.JSONDecodeError:
            return default

    def record_attachment(
        self,
        *,
        file_name: str,
        file_ext: str,
        file_type: str,
        category: str,
        file_path: str,
        preview: str = "",
        ingested_to_sales: bool = False,
        row_count: int = 0,
        extraction_method: str = "",
        ocr_used: bool = False,
        document_type: str = "",
        warnings: list[str] | None = None,
        classification_confidence: float = 0.0,
        table_count: int = 0,
        tenant_id: Optional[str] = None,
    ) -> Dict:
        active_tenant = self._active_tenant(tenant_id)
        attached_at = datetime.utcnow()
        attachment_id = uuid.uuid4().hex[:12]
        conn = self._get_conn()
        conn.execute(
            """
            INSERT INTO workspace_attachments (
                tenant_id,
                attachment_id,
                file_name,
                file_ext,
                file_type,
                category,
                file_path,
                attached_at,
                extracted_preview,
                ingested_to_sales,
                row_count,
                extraction_method,
                ocr_used,
                document_type,
                warnings_json,
                classification_confidence,
                table_count
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                active_tenant,
                attachment_id,
                file_name,
                file_ext,
                file_type,
                category,
                file_path,
                attached_at,
                preview[:1000],
                bool(ingested_to_sales),
                int(row_count or 0),
                extraction_method,
                bool(ocr_used),
                document_type,
                json.dumps(warnings or []),
                float(classification_confidence or 0),
                int(table_count or 0),
            ],
        )
        conn.close()
        return {
            "attachment_id": attachment_id,
            "file_name": file_name,
            "file_ext": file_ext,
            "file_type": file_type,
            "category": category,
            "attached_at": attached_at.isoformat(),
            "ingested_to_sales": bool(ingested_to_sales),
            "row_count": int(row_count or 0),
            "extraction_method": extraction_method,
            "ocr_used": bool(ocr_used),
            "document_type": document_type,
            "warnings": warnings or [],
            "classification_confidence": float(classification_confidence or 0),
            "table_count": int(table_count or 0),
        }

    def list_attachments(self, limit: int = 10, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT
                attachment_id,
                file_name,
                file_ext,
                file_type,
                category,
                file_path,
                attached_at,
                ingested_to_sales,
                row_count,
                extraction_method,
                ocr_used,
                document_type,
                warnings_json,
                classification_confidence,
                table_count,
                extracted_preview
            FROM workspace_attachments
            WHERE tenant_id = ?
            ORDER BY attached_at DESC
            LIMIT ?
            """,
            [active_tenant, limit],
        ).fetchall()
        conn.close()
        return [
            {
                "attachment_id": row[0],
                "file_name": row[1],
                "file_ext": row[2],
                "file_type": row[3],
                "category": row[4],
                "file_path": row[5],
                "attached_at": row[6].isoformat() if row[6] else None,
                "ingested_to_sales": bool(row[7]),
                "row_count": int(row[8] or 0),
                "extraction_method": row[9] or "",
                "ocr_used": bool(row[10]),
                "document_type": row[11] or row[4],
                "warnings": json.loads(row[12]) if row[12] else [],
                "classification_confidence": float(row[13] or 0),
                "table_count": int(row[14] or 0),
                "preview": row[15] or "",
            }
            for row in rows
        ]

    def store_document_content(
        self,
        *,
        attachment_id: str,
        file_name: str,
        chunks: List[str],
        content_type: str,
        extraction_method: str,
        tenant_id: Optional[str] = None,
    ):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        conn.execute(
            "DELETE FROM workspace_document_content WHERE tenant_id = ? AND attachment_id = ?",
            [active_tenant, attachment_id],
        )
        for chunk_index, chunk in enumerate(chunks):
            conn.execute(
                """
                INSERT INTO workspace_document_content (
                    tenant_id,
                    attachment_id,
                    file_name,
                    chunk_index,
                    content_type,
                    extraction_method,
                    extracted_text,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    active_tenant,
                    attachment_id,
                    file_name,
                    chunk_index,
                    content_type,
                    extraction_method,
                    chunk,
                    datetime.utcnow(),
                ],
            )
        conn.close()

    def get_attachment_summary(self, tenant_id: Optional[str] = None) -> Dict:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        category_rows = conn.execute(
            """
            SELECT category, COUNT(*)
            FROM workspace_attachments
            WHERE tenant_id = ?
            GROUP BY category
            ORDER BY COUNT(*) DESC, category ASC
            """,
            [active_tenant],
        ).fetchall()
        total = conn.execute(
            "SELECT COUNT(*) FROM workspace_attachments WHERE tenant_id = ?",
            [active_tenant],
        ).fetchone()[0]
        latest = conn.execute(
            """
            SELECT file_name, attached_at
            FROM workspace_attachments
            WHERE tenant_id = ?
            ORDER BY attached_at DESC
            LIMIT 1
            """,
            [active_tenant],
        ).fetchone()
        ocr_count = conn.execute(
            "SELECT COUNT(*) FROM workspace_attachments WHERE tenant_id = ? AND ocr_used = TRUE",
            [active_tenant],
        ).fetchone()[0]
        doc_type_rows = conn.execute(
            """
            SELECT document_type, COUNT(*)
            FROM workspace_attachments
            WHERE tenant_id = ?
            GROUP BY document_type
            ORDER BY COUNT(*) DESC, document_type ASC
            """,
            [active_tenant],
        ).fetchall()
        conn.close()
        return {
            "total_attachments": int(total or 0),
            "by_category": {row[0]: int(row[1] or 0) for row in category_rows},
            "by_document_type": {row[0] or "attachment": int(row[1] or 0) for row in doc_type_rows},
            "latest_attachment": latest[0] if latest else None,
            "latest_attached_at": latest[1].isoformat() if latest and latest[1] else None,
            "ocr_processed_count": int(ocr_count or 0),
        }

    def has_data(self, tenant_id: Optional[str] = None) -> bool:
        return self.count_rows(tenant_id=tenant_id) > 0

    def _build_filters(
        self,
        tenant_id: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        region: Optional[str] = None,
        regions: Optional[list[str]] = None,
        product_name: Optional[str] = None,
    ) -> tuple[list[str], list]:
        active_tenant = self._active_tenant(tenant_id)
        where_clauses = []
        params = []

        where_clauses.append("COALESCE(tenant_id, ?) = ?")
        params.extend([self.tenant_id, active_tenant])

        if start_date:
            where_clauses.append("date >= ?")
            params.append(start_date)
        if end_date:
            where_clauses.append("date <= ?")
            params.append(end_date)
        if region:
            where_clauses.append("LOWER(region) = ?")
            params.append(region.lower())
        if regions:
            placeholders = ", ".join(["?"] * len(regions))
            where_clauses.append(f"LOWER(region) IN ({placeholders})")
            params.extend([value.lower() for value in regions])
        if product_name:
            where_clauses.append("LOWER(product_name) = ?")
            params.append(product_name.lower())

        return where_clauses, params

    def get_top_products(
        self,
        limit: int = 5,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        region: Optional[str] = None,
        tenant_id: Optional[str] = None,
        ascending: bool = False,
    ) -> List[Dict]:
        conn = self._get_conn()
        where_clauses, params = self._build_filters(
            tenant_id=tenant_id,
            start_date=start_date,
            end_date=end_date,
            region=region,
        )
        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        order_direction = "ASC" if ascending else "DESC"

        query = f"""
            SELECT
                product_name,
                SUM(quantity) AS total_quantity,
                SUM(revenue) AS total_revenue
            FROM sales_data
            {where_sql}
            GROUP BY product_name
            ORDER BY total_revenue {order_direction}, product_name ASC
            LIMIT ?
        """
        params.append(limit)

        rows = conn.execute(query, params).fetchall()
        conn.close()

        return [
            {
                "product_name": r[0],
                "total_quantity": float(r[1] or 0),
                "total_revenue": float(r[2] or 0),
            }
            for r in rows
        ]

    def get_bottom_products(
        self,
        limit: int = 5,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        region: Optional[str] = None,
        tenant_id: Optional[str] = None,
    ) -> List[Dict]:
        return self.get_top_products(
            limit=limit,
            start_date=start_date,
            end_date=end_date,
            region=region,
            tenant_id=tenant_id,
            ascending=True,
        )

    def get_region_performance(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        product_name: Optional[str] = None,
        regions: Optional[list[str]] = None,
        tenant_id: Optional[str] = None,
    ) -> List[Dict]:
        conn = self._get_conn()
        where_clauses, params = self._build_filters(
            tenant_id=tenant_id,
            start_date=start_date,
            end_date=end_date,
            product_name=product_name,
            regions=regions,
        )

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        query = f"""
            SELECT
                region,
                SUM(quantity) AS total_quantity,
                SUM(revenue) AS total_revenue
            FROM sales_data
            {where_sql}
            GROUP BY region
            ORDER BY total_revenue DESC, region ASC
        """
        rows = conn.execute(query, params).fetchall()
        conn.close()

        return [
            {
                "region": r[0],
                "total_quantity": float(r[1] or 0),
                "total_revenue": float(r[2] or 0),
            }
            for r in rows
        ]

    def get_declining_products(
        self,
        limit: int = 5,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        tenant_id: Optional[str] = None,
    ) -> List[Dict]:
        conn = self._get_conn()
        where_clauses, params = self._build_filters(
            tenant_id=tenant_id,
            start_date=start_date,
            end_date=end_date,
        )
        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        query = f"""
            WITH monthly AS (
                SELECT
                    product_name,
                    DATE_TRUNC('month', date) AS month,
                    SUM(revenue) AS monthly_revenue
                FROM sales_data
                {where_sql}
                GROUP BY product_name, DATE_TRUNC('month', date)
            ),
            ranked AS (
                SELECT
                    product_name,
                    month,
                    monthly_revenue,
                    LAG(monthly_revenue) OVER (
                        PARTITION BY product_name
                        ORDER BY month
                    ) AS prev_month_revenue
                FROM monthly
            ),
            declines AS (
                SELECT
                    product_name,
                    month,
                    monthly_revenue,
                    prev_month_revenue,
                    (monthly_revenue - prev_month_revenue) AS revenue_change
                FROM ranked
                WHERE prev_month_revenue IS NOT NULL
            )
            SELECT
                product_name,
                CAST(month AS VARCHAR) AS month,
                prev_month_revenue,
                monthly_revenue,
                revenue_change
            FROM declines
            ORDER BY revenue_change ASC, product_name ASC
            LIMIT ?
        """

        rows = conn.execute(query, [*params, limit]).fetchall()
        conn.close()

        return [
            {
                "product_name": r[0],
                "month": r[1],
                "prev_month_revenue": float(r[2] or 0),
                "current_month_revenue": float(r[3] or 0),
                "revenue_change": float(r[4] or 0),
            }
            for r in rows
        ]

    def count_rows(self, tenant_id: Optional[str] = None) -> int:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        count = conn.execute(
            "SELECT COUNT(*) FROM sales_data WHERE COALESCE(tenant_id, ?) = ?",
            [self.tenant_id, active_tenant],
        ).fetchone()[0]
        conn.close()
        return count

    def get_sales_summary(self, tenant_id: Optional[str] = None) -> Dict:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        query = """
            SELECT 
                COUNT(*) as total_rows,
                COUNT(DISTINCT product_name) as unique_products,
                COUNT(DISTINCT region) as unique_regions,
                SUM(revenue) as total_revenue,
                MIN(date) as min_date,
                MAX(date) as max_date
            FROM sales_data
            WHERE COALESCE(tenant_id, ?) = ?
        """
        row = conn.execute(query, [self.tenant_id, active_tenant]).fetchone()
        conn.close()
        return {
            "total_rows": row[0],
            "unique_products": row[1],
            "unique_regions": row[2],
            "total_revenue": float(row[3] or 0),
            "date_range": f"{row[4]} to {row[5]}" if row[4] else "N/A"
        }

    def get_dataset_health(self, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        quality_report = self.get_business_memory("last_dataset_quality", tenant_id=active_tenant, default={}) or {}
        summary = self.get_sales_summary(tenant_id=active_tenant)
        if not summary["total_rows"]:
            return [
                {"metric": "Dataset status", "value": "No uploaded sales dataset", "status": "Action needed"},
                {"metric": "Suggestion", "value": "Attach a CSV or Excel file with product, region, quantity, revenue, and date columns.", "status": "Action needed"},
            ]

        conn = self._get_conn()
        stats = conn.execute(
            """
            SELECT
                SUM(CASE WHEN product_name IS NULL OR TRIM(product_name) = '' THEN 1 ELSE 0 END) AS blank_product_rows,
                SUM(CASE WHEN region IS NULL OR TRIM(region) = '' THEN 1 ELSE 0 END) AS blank_region_rows,
                SUM(CASE WHEN quantity = 0 THEN 1 ELSE 0 END) AS zero_quantity_rows,
                SUM(CASE WHEN revenue = 0 THEN 1 ELSE 0 END) AS zero_revenue_rows,
                COUNT(DISTINCT DATE_TRUNC('month', date)) AS months_covered
            FROM sales_data
            WHERE COALESCE(tenant_id, ?) = ?
            """,
            [self.tenant_id, active_tenant],
        ).fetchone()
        conn.close()

        def status_for_count(value):
            return "Healthy" if not value else "Review"

        return [
            {"metric": "Health score", "value": int(quality_report.get("health_score", 0)), "status": quality_report.get("status", "Review").replace("_", " ").title()},
            {"metric": "Rows loaded", "value": int(summary["total_rows"]), "status": "Healthy"},
            {"metric": "Coverage period", "value": summary["date_range"], "status": "Healthy"},
            {"metric": "Months covered", "value": int(stats[4] or 0), "status": "Healthy" if (stats[4] or 0) >= 2 else "Review"},
            {"metric": "Unique products", "value": int(summary["unique_products"]), "status": "Healthy"},
            {"metric": "Unique regions", "value": int(summary["unique_regions"]), "status": "Healthy"},
            {"metric": "Blank product rows", "value": int(stats[0] or 0), "status": status_for_count(stats[0] or 0)},
            {"metric": "Blank region rows", "value": int(stats[1] or 0), "status": status_for_count(stats[1] or 0)},
            {"metric": "Zero quantity rows", "value": int(stats[2] or 0), "status": status_for_count(stats[2] or 0)},
            {"metric": "Zero revenue rows", "value": int(stats[3] or 0), "status": status_for_count(stats[3] or 0)},
            {"metric": "Duplicate rows removed", "value": int(quality_report.get("duplicate_rows", 0)), "status": status_for_count(quality_report.get("duplicate_rows", 0))},
            {"metric": "Outlier rows detected", "value": int(quality_report.get("outlier_rows", 0)), "status": status_for_count(quality_report.get("outlier_rows", 0))},
            {"metric": "Corrected regions", "value": int(quality_report.get("corrected_regions", 0)), "status": "Healthy"},
        ]

    def get_dataset_health_report(self, tenant_id: Optional[str] = None) -> Dict:
        active_tenant = self._active_tenant(tenant_id)
        quality_report = self.get_business_memory("last_dataset_quality", tenant_id=active_tenant, default={}) or {}
        metrics = self.get_dataset_health(tenant_id=active_tenant)
        if not self.count_rows(tenant_id=active_tenant):
            return {
                "health_score": 0,
                "status": "action_needed",
                "warnings": ["No uploaded sales dataset is active yet."],
                "metrics": metrics,
                "correction_report": quality_report,
            }
        warnings = quality_report.get("warnings", [])
        return {
            "health_score": int(quality_report.get("health_score", 0)),
            "status": quality_report.get("status", "needs_review" if warnings else "healthy"),
            "warnings": warnings,
            "metrics": metrics,
            "correction_report": quality_report,
        }

    def get_dataset_status(self, tenant_id: Optional[str] = None) -> Dict:
        active_tenant = self._active_tenant(tenant_id)
        quality_report = self.get_business_memory("last_dataset_quality", tenant_id=active_tenant, default={}) or {}
        conn = self._get_conn()
        row = conn.execute("""
            SELECT dataset_name, row_count, uploaded_at, start_date, end_date
            FROM sales_dataset_metadata
            WHERE tenant_id = ?
        """, [active_tenant]).fetchone()
        conn.close()

        summary = self.get_sales_summary(tenant_id=active_tenant)
        attachment_summary = self.get_attachment_summary(tenant_id=active_tenant)
        if not row:
            return {
                "tenant_id": active_tenant,
                "dataset_name": None,
                "row_count": summary["total_rows"],
                "uploaded_at": None,
                "date_range": summary["date_range"],
                "total_revenue": summary["total_revenue"],
                "unique_products": summary["unique_products"],
                "unique_regions": summary["unique_regions"],
                "attachment_count": attachment_summary["total_attachments"],
                "health_score": int(quality_report.get("health_score", 0)),
            }

        return {
            "tenant_id": active_tenant,
            "dataset_name": row[0],
            "row_count": int(row[1] or 0),
            "uploaded_at": row[2].isoformat() if row[2] else None,
            "date_range": f"{row[3]} to {row[4]}" if row[3] else "N/A",
            "total_revenue": summary["total_revenue"],
            "unique_products": summary["unique_products"],
            "unique_regions": summary["unique_regions"],
            "attachment_count": attachment_summary["total_attachments"],
            "health_score": int(quality_report.get("health_score", 0)),
        }

    def get_workspace_status_rows(self, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        dataset_status = self.get_dataset_status(tenant_id=active_tenant)
        attachment_summary = self.get_attachment_summary(tenant_id=active_tenant)
        last_tool = self.get_business_memory("last_tool_call", tenant_id=active_tenant, default={}) or {}
        health_report = self.get_dataset_health_report(tenant_id=active_tenant)
        return [
            {"metric": "Workspace", "value": active_tenant},
            {"metric": "Dataset", "value": dataset_status.get("dataset_name") or "Not uploaded"},
            {"metric": "Rows loaded", "value": dataset_status.get("row_count", 0)},
            {"metric": "Attachments", "value": attachment_summary.get("total_attachments", 0)},
            {"metric": "Health score", "value": health_report.get("health_score", 0)},
            {"metric": "Latest attachment", "value": attachment_summary.get("latest_attachment") or "None"},
            {"metric": "Last tool", "value": last_tool.get("tool_name") or "Not available"},
            {"metric": "Last module", "value": last_tool.get("module") or "Not available"},
        ]

    def get_workspace_engagement(self, tenant_id: Optional[str] = None) -> Dict:
        active_tenant = self._active_tenant(tenant_id)
        return self.get_business_memory(
            "workspace_engagement",
            tenant_id=active_tenant,
            default={
                "query_count": 0,
                "upload_count": 0,
                "active_modules": {},
                "last_active_at": None,
            },
        ) or {
            "query_count": 0,
            "upload_count": 0,
            "active_modules": {},
            "last_active_at": None,
        }

    def replace_usecase_tracker_from_dataframe(self, df, dataset_name: str, tenant_id: Optional[str] = None):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        conn.execute("DELETE FROM usecase_tracker WHERE tenant_id = ?", [active_tenant])
        conn.register("usecase_df_view", df)
        conn.execute(
            """
            INSERT INTO usecase_tracker (
                tenant_id,
                use_case_id,
                department,
                it_owner,
                business_owner,
                progress,
                use_case_name,
                description,
                priority,
                trigger_frequency,
                current_pain,
                business_objective,
                it_objective,
                inputs,
                outputs,
                requirements_to_be,
                suggested_automation,
                solution_found,
                user_volume,
                urs_update,
                task_update,
                technology_used,
                roi_notes,
                productivity_enhancement,
                monthly_hours_saved,
                tracker_dataset_name,
                uploaded_at
            )
            SELECT
                ?,
                use_case_id,
                department,
                it_owner,
                business_owner,
                progress,
                use_case_name,
                description,
                priority,
                trigger_frequency,
                current_pain,
                business_objective,
                it_objective,
                inputs,
                outputs,
                requirements_to_be,
                suggested_automation,
                solution_found,
                user_volume,
                urs_update,
                task_update,
                technology_used,
                roi_notes,
                productivity_enhancement,
                monthly_hours_saved,
                ?,
                ?
            FROM usecase_df_view
            """,
            [active_tenant, dataset_name, datetime.utcnow()],
        )
        conn.close()
        self.set_business_memory(
            "last_usecase_tracker_upload",
            {
                "dataset_name": dataset_name,
                "row_count": int(len(df)),
                "uploaded_at": datetime.utcnow().isoformat(),
            },
            tenant_id=active_tenant,
        )

    def get_usecase_dataset_status(self, tenant_id: Optional[str] = None) -> Dict:
        active_tenant = self._active_tenant(tenant_id)
        upload_meta = self.get_business_memory("last_usecase_tracker_upload", tenant_id=active_tenant, default={}) or {}
        conn = self._get_conn()
        row = conn.execute(
            """
            SELECT COUNT(*), MAX(uploaded_at)
            FROM usecase_tracker
            WHERE tenant_id = ?
            """,
            [active_tenant],
        ).fetchone()
        conn.close()
        return {
            "dataset_name": upload_meta.get("dataset_name"),
            "row_count": int((row[0] if row else 0) or 0),
            "uploaded_at": upload_meta.get("uploaded_at") or (row[1].isoformat() if row and row[1] else None),
        }

    def count_usecases(self, tenant_id: Optional[str] = None) -> int:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        row = conn.execute("SELECT COUNT(*) FROM usecase_tracker WHERE tenant_id = ?", [active_tenant]).fetchone()
        conn.close()
        return int((row[0] if row else 0) or 0)

    def list_usecases(self, limit: int = 100, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT
                use_case_id,
                department,
                it_owner,
                business_owner,
                progress,
                use_case_name,
                priority,
                technology_used,
                productivity_enhancement,
                monthly_hours_saved,
                suggested_automation,
                description
            FROM usecase_tracker
            WHERE tenant_id = ?
            ORDER BY COALESCE(monthly_hours_saved, 0) DESC, use_case_name ASC
            LIMIT ?
            """,
            [active_tenant, limit],
        ).fetchall()
        conn.close()
        return [
            {
                "use_case_id": row[0],
                "department": row[1] or "",
                "it_owner": row[2] or "",
                "business_owner": row[3] or "",
                "progress": row[4] or "",
                "use_case_name": row[5] or "",
                "priority": row[6] or "",
                "technology_used": row[7] or "",
                "productivity_enhancement": row[8] or "",
                "monthly_hours_saved": float(row[9] or 0),
                "suggested_automation": row[10] or "",
                "description": row[11] or "",
            }
            for row in rows
        ]

    def update_usecase_fields(
        self,
        use_case_id: str,
        use_case_name: Optional[str] = None,
        description: Optional[str] = None,
        progress: Optional[str] = None,
        it_owner: Optional[str] = None,
        business_owner: Optional[str] = None,
        department: Optional[str] = None,
        tenant_id: Optional[str] = None,
    ) -> Optional[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        sets, params = [], []
        if use_case_name  is not None: sets.append("use_case_name = ?");  params.append(use_case_name)
        if description    is not None: sets.append("description = ?");     params.append(description)
        if progress       is not None: sets.append("progress = ?");        params.append(progress)
        if it_owner       is not None: sets.append("it_owner = ?");        params.append(it_owner)
        if business_owner is not None: sets.append("business_owner = ?"); params.append(business_owner)
        if department     is not None: sets.append("department = ?");      params.append(department)
        if not sets:
            conn.close()
            return None
        params += [use_case_id, active_tenant]
        conn.execute(
            f"UPDATE usecase_tracker SET {', '.join(sets)} WHERE use_case_id = ? AND tenant_id = ?",
            params,
        )
        conn.close()
        conn2 = self._get_conn()
        rows = conn2.execute(
            "SELECT use_case_id, department, it_owner, business_owner, progress, use_case_name, "
            "priority, technology_used, productivity_enhancement, monthly_hours_saved, "
            "suggested_automation, description FROM usecase_tracker "
            "WHERE use_case_id = ? AND tenant_id = ?",
            [use_case_id, active_tenant],
        ).fetchall()
        conn2.close()
        if not rows:
            return None
        r = rows[0]
        return {
            "project_id": f"uc-{r[0]}",
            "project_name": r[5] or "",
            "description": r[11] or "",
            "status": r[4] or "planned",
            "assigned_to": r[2] or "",
            "assigned_by": r[3] or "",
            "department": r[1] or "",
        }

    def get_usecase_status_breakdown(self, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT COALESCE(NULLIF(TRIM(progress), ''), 'Not specified') AS progress_label, COUNT(*)
            FROM usecase_tracker
            WHERE tenant_id = ?
            GROUP BY 1
            ORDER BY COUNT(*) DESC, progress_label ASC
            """,
            [active_tenant],
        ).fetchall()
        conn.close()
        return [{"progress": row[0], "count": int(row[1] or 0)} for row in rows]

    def get_usecase_department_breakdown(self, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT COALESCE(NULLIF(TRIM(department), ''), 'Unassigned') AS department_label, COUNT(*)
            FROM usecase_tracker
            WHERE tenant_id = ?
            GROUP BY 1
            ORDER BY COUNT(*) DESC, department_label ASC
            """,
            [active_tenant],
        ).fetchall()
        conn.close()
        return [{"department": row[0], "count": int(row[1] or 0)} for row in rows]

    def get_usecase_owner_summary(self, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT
                COALESCE(NULLIF(TRIM(it_owner), ''), NULLIF(TRIM(business_owner), ''), 'Unassigned') AS owner_name,
                COUNT(*) AS use_case_count,
                SUM(COALESCE(monthly_hours_saved, 0)) AS total_hours_saved
            FROM usecase_tracker
            WHERE tenant_id = ?
            GROUP BY 1
            ORDER BY total_hours_saved DESC, use_case_count DESC, owner_name ASC
            LIMIT 12
            """,
            [active_tenant],
        ).fetchall()
        conn.close()
        return [
            {
                "owner": row[0],
                "use_case_count": int(row[1] or 0),
                "total_hours_saved": float(row[2] or 0),
            }
            for row in rows
        ]

    def get_usecase_roi_rollup(self, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT
                COALESCE(NULLIF(TRIM(department), ''), 'Unassigned') AS department_label,
                COUNT(*) AS use_case_count,
                SUM(COALESCE(monthly_hours_saved, 0)) AS total_hours_saved
            FROM usecase_tracker
            WHERE tenant_id = ?
            GROUP BY 1
            ORDER BY total_hours_saved DESC, use_case_count DESC, department_label ASC
            """
            ,
            [active_tenant],
        ).fetchall()
        conn.close()
        return [
            {
                "department": row[0],
                "use_case_count": int(row[1] or 0),
                "total_hours_saved": float(row[2] or 0),
            }
            for row in rows
        ]

    def get_usecases_needing_ocr(self, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT
                use_case_name,
                department,
                progress,
                technology_used,
                monthly_hours_saved
            FROM usecase_tracker
            WHERE tenant_id = ?
              AND LOWER(
                    COALESCE(use_case_name, '') || ' ' ||
                    COALESCE(description, '') || ' ' ||
                    COALESCE(inputs, '') || ' ' ||
                    COALESCE(suggested_automation, '') || ' ' ||
                    COALESCE(technology_used, '')
                ) SIMILAR TO '%(ocr|scan|scanned|pdf|agreement|invoice|claim)%'
            ORDER BY COALESCE(monthly_hours_saved, 0) DESC, use_case_name ASC
            LIMIT 25
            """,
            [active_tenant],
        ).fetchall()
        conn.close()
        return [
            {
                "use_case_name": row[0] or "",
                "department": row[1] or "",
                "progress": row[2] or "",
                "technology_used": row[3] or "",
                "monthly_hours_saved": float(row[4] or 0),
            }
            for row in rows
        ]

    def upsert_workspace_tool(
        self,
        *,
        tool_name: str,
        module_name: str,
        category: str,
        description: str,
        entrypoint: str,
        execution_type: str = "python_function",
        input_schema: Optional[Dict] = None,
        output_schema: Optional[Dict] = None,
        dependency_json: Optional[Dict] = None,
        is_enabled: bool = True,
        version: str = "1.0.0",
        tenant_id: Optional[str] = None,
    ):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        conn.execute(
            "DELETE FROM workspace_tools WHERE tenant_id = ? AND tool_name = ?",
            [active_tenant, tool_name],
        )
        conn.execute(
            """
            INSERT INTO workspace_tools (
                tenant_id,
                tool_name,
                module_name,
                category,
                description,
                entrypoint,
                execution_type,
                input_schema_json,
                output_schema_json,
                dependency_json,
                is_enabled,
                version,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                active_tenant,
                tool_name,
                module_name,
                category,
                description,
                entrypoint,
                execution_type,
                json.dumps(input_schema or {}),
                json.dumps(output_schema or {}),
                json.dumps(dependency_json or {}),
                bool(is_enabled),
                version,
                datetime.utcnow(),
            ],
        )
        conn.close()

    def list_workspace_tools(self, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT
                tool_name,
                module_name,
                category,
                description,
                entrypoint,
                execution_type,
                input_schema_json,
                output_schema_json,
                dependency_json,
                is_enabled,
                version,
                created_at
            FROM workspace_tools
            WHERE tenant_id = ?
            ORDER BY module_name ASC, tool_name ASC
            """,
            [active_tenant],
        ).fetchall()
        conn.close()
        return [
            {
                "tool_name": row[0],
                "module_name": row[1],
                "category": row[2],
                "description": row[3],
                "entrypoint": row[4],
                "execution_type": row[5],
                "input_schema": json.loads(row[6]) if row[6] else {},
                "output_schema": json.loads(row[7]) if row[7] else {},
                "dependencies": json.loads(row[8]) if row[8] else {},
                "is_enabled": bool(row[9]),
                "version": row[10],
                "created_at": row[11].isoformat() if row[11] else None,
            }
            for row in rows
        ]

    def get_workspace_tool(self, tool_name: str, tenant_id: Optional[str] = None) -> Optional[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        row = conn.execute(
            """
            SELECT
                tool_name,
                module_name,
                category,
                description,
                entrypoint,
                execution_type,
                input_schema_json,
                output_schema_json,
                dependency_json,
                is_enabled,
                version,
                created_at
            FROM workspace_tools
            WHERE tenant_id = ? AND tool_name = ?
            LIMIT 1
            """,
            [active_tenant, tool_name],
        ).fetchone()
        conn.close()
        if not row:
            return None
        return {
            "tool_name": row[0],
            "module_name": row[1],
            "category": row[2],
            "description": row[3],
            "entrypoint": row[4],
            "execution_type": row[5],
            "input_schema": json.loads(row[6]) if row[6] else {},
            "output_schema": json.loads(row[7]) if row[7] else {},
            "dependencies": json.loads(row[8]) if row[8] else {},
            "is_enabled": bool(row[9]),
            "version": row[10],
            "created_at": row[11].isoformat() if row[11] else None,
        }

    def create_tool_run(
        self,
        *,
        run_id: str,
        workspace_id: str,
        tool_name: str,
        module_name: str,
        input_payload: Optional[Dict] = None,
        run_status: str = "running",
        tenant_id: Optional[str] = None,
    ):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        conn.execute(
            """
            INSERT INTO tool_runs (
                run_id,
                tenant_id,
                workspace_id,
                tool_name,
                module_name,
                run_status,
                input_payload_json,
                output_payload_json,
                stdout_text,
                stderr_text,
                output_file_path,
                started_at,
                finished_at,
                elapsed_ms
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                run_id,
                active_tenant,
                workspace_id,
                tool_name,
                module_name,
                run_status,
                json.dumps(input_payload or {}),
                json.dumps({}),
                "",
                "",
                "",
                datetime.utcnow(),
                None,
                None,
            ],
        )
        conn.close()

    def finalize_tool_run(
        self,
        *,
        run_id: str,
        run_status: str,
        output_payload: Optional[Dict] = None,
        stdout_text: str = "",
        stderr_text: str = "",
        output_file_path: str = "",
        elapsed_ms: float | None = None,
        tenant_id: Optional[str] = None,
    ):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        conn.execute(
            """
            UPDATE tool_runs
            SET
                run_status = ?,
                output_payload_json = ?,
                stdout_text = ?,
                stderr_text = ?,
                output_file_path = ?,
                finished_at = ?,
                elapsed_ms = ?
            WHERE tenant_id = ? AND run_id = ?
            """,
            [
                run_status,
                json.dumps(output_payload or {}),
                stdout_text,
                stderr_text,
                output_file_path,
                datetime.utcnow(),
                elapsed_ms,
                active_tenant,
                run_id,
            ],
        )
        conn.close()

    def list_tool_runs(self, limit: int = 20, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT
                run_id,
                workspace_id,
                tool_name,
                module_name,
                run_status,
                input_payload_json,
                output_payload_json,
                stdout_text,
                stderr_text,
                output_file_path,
                started_at,
                finished_at,
                elapsed_ms
            FROM tool_runs
            WHERE tenant_id = ?
            ORDER BY started_at DESC
            LIMIT ?
            """,
            [active_tenant, limit],
        ).fetchall()
        conn.close()
        return [
            {
                "run_id": row[0],
                "workspace_id": row[1],
                "tool_name": row[2],
                "module_name": row[3],
                "run_status": row[4],
                "input_payload": json.loads(row[5]) if row[5] else {},
                "output_payload": json.loads(row[6]) if row[6] else {},
                "stdout_text": row[7] or "",
                "stderr_text": row[8] or "",
                "output_file_path": row[9] or "",
                "started_at": row[10].isoformat() if row[10] else None,
                "finished_at": row[11].isoformat() if row[11] else None,
                "elapsed_ms": float(row[12] or 0),
            }
            for row in rows
        ]

    def get_tool_run(self, run_id: str, tenant_id: Optional[str] = None) -> Optional[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        row = conn.execute(
            """
            SELECT
                run_id,
                workspace_id,
                tool_name,
                module_name,
                run_status,
                input_payload_json,
                output_payload_json,
                stdout_text,
                stderr_text,
                output_file_path,
                started_at,
                finished_at,
                elapsed_ms
            FROM tool_runs
            WHERE tenant_id = ? AND run_id = ?
            LIMIT 1
            """,
            [active_tenant, run_id],
        ).fetchone()
        conn.close()
        if not row:
            return None
        return {
            "run_id": row[0],
            "workspace_id": row[1],
            "tool_name": row[2],
            "module_name": row[3],
            "run_status": row[4],
            "input_payload": json.loads(row[5]) if row[5] else {},
            "output_payload": json.loads(row[6]) if row[6] else {},
            "stdout_text": row[7] or "",
            "stderr_text": row[8] or "",
            "output_file_path": row[9] or "",
            "started_at": row[10].isoformat() if row[10] else None,
            "finished_at": row[11].isoformat() if row[11] else None,
            "elapsed_ms": float(row[12] or 0),
        }

    def upsert_powerbi_report(self, record: Dict, tenant_id: Optional[str] = None):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        conn.execute(
            """
            DELETE FROM project_powerbi_reports
            WHERE tenant_id = ? AND COALESCE(report_id, '') = COALESCE(?, '') AND COALESCE(dataset_id, '') = COALESCE(?, '')
            """,
            [active_tenant, record.get("report_id"), record.get("dataset_id")],
        )
        conn.execute(
            """
            INSERT INTO project_powerbi_reports (
                tenant_id,
                report_name,
                workspace_name,
                workspace_id,
                dataset_id,
                report_id,
                embed_url,
                connected_at,
                metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                active_tenant,
                record.get("report_name") or "",
                record.get("workspace_name") or "",
                record.get("workspace_id") or "",
                record.get("dataset_id") or "",
                record.get("report_id") or "",
                record.get("embed_url") or "",
                datetime.utcnow(),
                json.dumps(record or {}),
            ],
        )
        conn.close()

    def list_powerbi_reports(self, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT
                report_name,
                workspace_name,
                workspace_id,
                dataset_id,
                report_id,
                embed_url,
                connected_at,
                metadata_json
            FROM project_powerbi_reports
            WHERE tenant_id = ?
            ORDER BY connected_at DESC, report_name ASC
            """,
            [active_tenant],
        ).fetchall()
        conn.close()
        return [
            {
                "report_name": row[0],
                "workspace_name": row[1],
                "workspace_id": row[2],
                "dataset_id": row[3],
                "report_id": row[4],
                "embed_url": row[5],
                "connected_at": row[6].isoformat() if row[6] else None,
                "metadata": json.loads(row[7]) if row[7] else {},
            }
            for row in rows
        ]

    def record_powerbi_query_run(self, record: Dict, tenant_id: Optional[str] = None):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        conn.execute(
            """
            INSERT INTO powerbi_query_runs (
                run_id,
                tenant_id,
                dataset_id,
                dax_query,
                status,
                row_count,
                result_json,
                error_text,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                record.get("run_id"),
                active_tenant,
                record.get("dataset_id") or "",
                record.get("dax_query") or "",
                record.get("status") or "success",
                int(record.get("row_count") or 0),
                json.dumps(record.get("result_preview") or []),
                record.get("error_text") or "",
                datetime.utcnow(),
            ],
        )
        conn.close()

    def list_powerbi_query_runs(self, limit: int = 20, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT
                run_id,
                dataset_id,
                dax_query,
                status,
                row_count,
                result_json,
                error_text,
                created_at
            FROM powerbi_query_runs
            WHERE tenant_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            [active_tenant, limit],
        ).fetchall()
        conn.close()
        return [
            {
                "run_id": row[0],
                "dataset_id": row[1],
                "dax_query": row[2],
                "status": row[3],
                "row_count": int(row[4] or 0),
                "result_preview": json.loads(row[5]) if row[5] else [],
                "error_text": row[6] or "",
                "created_at": row[7].isoformat() if row[7] else None,
            }
            for row in rows
        ]

    def record_powerbi_export(self, record: Dict, tenant_id: Optional[str] = None):
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        conn.execute(
            """
            INSERT INTO powerbi_exports (
                export_id,
                tenant_id,
                report_id,
                report_name,
                status,
                artifact_path,
                metadata_json,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                record.get("export_id"),
                active_tenant,
                record.get("report_id") or "",
                record.get("report_name") or "",
                record.get("status") or "queued",
                record.get("artifact_path") or "",
                json.dumps(record.get("metadata") or {}),
                datetime.utcnow(),
            ],
        )
        conn.close()

    def list_powerbi_exports(self, limit: int = 20, tenant_id: Optional[str] = None) -> List[Dict]:
        active_tenant = self._active_tenant(tenant_id)
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT
                export_id,
                report_id,
                report_name,
                status,
                artifact_path,
                metadata_json,
                created_at
            FROM powerbi_exports
            WHERE tenant_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            [active_tenant, limit],
        ).fetchall()
        conn.close()
        return [
            {
                "export_id": row[0],
                "report_id": row[1],
                "report_name": row[2],
                "status": row[3],
                "artifact_path": row[4] or "",
                "metadata": json.loads(row[5]) if row[5] else {},
                "created_at": row[6].isoformat() if row[6] else None,
            }
            for row in rows
        ]
