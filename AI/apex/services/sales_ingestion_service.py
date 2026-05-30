import os
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

_IST = ZoneInfo("Asia/Kolkata")

import pandas as pd

from services.document_service import DocumentService


class SalesIngestionService:
    REQUIRED_COLUMNS = ["product_name", "region", "quantity", "revenue", "date"]
    REGION_MAP = {
        "ncr": "North",
        "north zone": "North",
        "north india": "North",
        "south zone": "South",
        "south india": "South",
        "east zone": "East",
        "west zone": "West",
        "central zone": "Central",
    }
    PRODUCT_ALIASES = {
        "laptop a": "Laptop A",
        "laptop-a": "Laptop A",
        "pcd": "PCD",
    }

    def __init__(self, repo=None, document_service: DocumentService | None = None):
        self.repo = repo
        self.document_service = document_service or DocumentService()

    def normalize_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        df.columns = [
            re.sub(r"[^a-z0-9]+", "_", str(column).strip().lower()).strip("_")
            for column in df.columns
        ]
        return df

    def _normalize_region(self, value: str) -> tuple[str, bool]:
        raw = re.sub(r"\s+", " ", str(value or "").strip())
        key = re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()
        normalized = self.REGION_MAP.get(key)
        if normalized:
            return normalized, normalized.lower() != raw.lower()
        if not raw:
            return "", False
        title_cased = raw.title()
        return title_cased, title_cased != raw

    def _normalize_product(self, value: str) -> tuple[str, bool]:
        raw = re.sub(r"\s+", " ", str(value or "").strip())
        key = re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()
        normalized = self.PRODUCT_ALIASES.get(key)
        if normalized:
            return normalized, normalized != raw
        if not raw:
            return "", False
        canonical = " ".join(token.upper() if len(token) <= 3 and token.isalpha() else token.title() for token in raw.split(" "))
        return canonical, canonical != raw

    def _calculate_health_score(self, report: dict) -> tuple[int, str]:
        penalty = 0
        penalty += min(report["invalid_date_rows"] * 2, 15)
        penalty += min(report["future_date_rows"] * 2, 10)
        penalty += min(report["duplicate_rows"], 12)
        penalty += min(report["negative_value_rows"] * 3, 15)
        penalty += min(report["suspicious_value_rows"] * 2, 12)
        penalty += min(report["outlier_rows"], 10)
        score = max(25, 100 - penalty)

        if score >= 90:
            status = "healthy"
        elif score >= 75:
            status = "usable_with_warnings"
        else:
            status = "needs_review"
        return score, status

    def validate_and_transform(self, df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
        df = self.normalize_columns(df)
        original_columns = list(df.columns)

        missing = [c for c in self.REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns: {missing}")

        report = {
            "rows_received": len(df),
            "rows_loaded": 0,
            "rows_dropped": 0,
            "empty_rows_removed": 0,
            "invalid_date_rows": 0,
            "future_date_rows": 0,
            "duplicate_rows": 0,
            "corrected_regions": 0,
            "corrected_products": 0,
            "negative_value_rows": 0,
            "suspicious_value_rows": 0,
            "outlier_rows": 0,
            "warnings": [],
            "available_dimensions": [column for column in original_columns if column not in self.REQUIRED_COLUMNS and column != "id"],
        }

        empty_required_rows = (
            df[self.REQUIRED_COLUMNS]
            .astype(str)
            .apply(lambda column: column.map(lambda value: value.strip() == "" or value.strip().lower() == "nan"))
            .all(axis=1)
        )
        report["empty_rows_removed"] = int(empty_required_rows.sum())
        if report["empty_rows_removed"]:
            df = df.loc[~empty_required_rows].copy()

        if "id" not in df.columns:
            df["id"] = range(1, len(df) + 1)

        product_results = df["product_name"].apply(self._normalize_product)
        df["product_name"] = product_results.apply(lambda item: item[0])
        report["corrected_products"] = int(product_results.apply(lambda item: item[1]).sum())

        region_results = df["region"].apply(self._normalize_region)
        df["region"] = region_results.apply(lambda item: item[0])
        report["corrected_regions"] = int(region_results.apply(lambda item: item[1]).sum())

        df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0)
        df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0)

        parsed_dates = pd.to_datetime(df["date"], errors="coerce", dayfirst=True)
        report["invalid_date_rows"] = int(parsed_dates.isna().sum())
        df["date"] = parsed_dates.dt.date
        df = df.dropna(subset=["date"]).copy()

        today = datetime.now(tz=_IST).date()
        future_mask = df["date"].apply(lambda value: value and value > today)
        report["future_date_rows"] = int(future_mask.sum())
        if report["future_date_rows"]:
            df = df.loc[~future_mask].copy()

        negative_mask = (df["quantity"] < 0) | (df["revenue"] < 0)
        report["negative_value_rows"] = int(negative_mask.sum())

        suspicious_mask = ((df["quantity"] == 0) & (df["revenue"] > 0)) | ((df["quantity"] > 0) & (df["revenue"] == 0))
        report["suspicious_value_rows"] = int(suspicious_mask.sum())

        duplicate_mask = df.duplicated(subset=["product_name", "region", "quantity", "revenue", "date"], keep="first")
        report["duplicate_rows"] = int(duplicate_mask.sum())
        if report["duplicate_rows"]:
            df = df.loc[~duplicate_mask].copy()

        outlier_rows = 0
        for column in ("quantity", "revenue"):
            series = df[column]
            if series.empty:
                continue
            q1 = series.quantile(0.25)
            q3 = series.quantile(0.75)
            iqr = q3 - q1
            if iqr <= 0:
                continue
            upper_bound = q3 + (1.5 * iqr)
            outlier_rows += int((series > upper_bound).sum())
        report["outlier_rows"] = outlier_rows

        report["rows_loaded"] = len(df)
        report["rows_dropped"] = report["rows_received"] - report["rows_loaded"]
        score, status = self._calculate_health_score(report)
        report["health_score"] = score
        report["status"] = status

        if report["invalid_date_rows"]:
            report["warnings"].append(f"{report['invalid_date_rows']} row(s) had invalid dates and were skipped.")
        if report["future_date_rows"]:
            report["warnings"].append(f"{report['future_date_rows']} row(s) had future dates and were skipped.")
        if report["duplicate_rows"]:
            report["warnings"].append(f"{report['duplicate_rows']} duplicate row(s) were removed.")
        if report["corrected_regions"]:
            report["warnings"].append(f"{report['corrected_regions']} region label(s) were normalized.")
        if report["corrected_products"]:
            report["warnings"].append(f"{report['corrected_products']} product label(s) were normalized.")
        if report["negative_value_rows"]:
            report["warnings"].append(f"{report['negative_value_rows']} row(s) contain negative revenue or quantity.")
        if report["suspicious_value_rows"]:
            report["warnings"].append(f"{report['suspicious_value_rows']} row(s) have zero quantity or zero revenue mismatches.")
        if report["outlier_rows"]:
            report["warnings"].append(f"{report['outlier_rows']} high outlier row(s) were detected for quantity or revenue.")

        return df[["id", "product_name", "region", "quantity", "revenue", "date"]], report

    def load_csv(self, file_path: str) -> pd.DataFrame:
        return self.document_service.load_csv(file_path)

    def load_excel(self, file_path: str) -> pd.DataFrame:
        return self.document_service.load_excel(file_path)

    def detect_attachment_category(self, file_path: str) -> str:
        return self.document_service.detect_attachment_category(file_path)

    def ingest_file(self, file_path: str, file_format: str, repo=None, ml_service=None, tenant_id: str | None = None):
        target_repo = repo or self.repo
        if not target_repo:
            raise ValueError("No repository provided for ingestion.")

        if file_format == 'csv':
            df = self.load_csv(file_path)
        else:
            df = self.load_excel(file_path)

        normalized, report = self.validate_and_transform(df)
        target_repo.replace_sales_data_from_dataframe(normalized, dataset_name=os.path.basename(file_path))
        target_repo.set_business_memory("last_dataset_quality", report)
        if ml_service and tenant_id:
            try:
                ml_service.train_all(tenant_id)
            except Exception as _ml_exc:
                import logging
                logging.getLogger(__name__).warning("ML auto-train failed after ingest: %s", _ml_exc)
        dataset_status = target_repo.get_dataset_status()

        return {
            "row_count": len(normalized),
            "date_range": f"{normalized['date'].min()} to {normalized['date'].max()}" if not normalized.empty else "N/A",
            "dataset_name": dataset_status.get("dataset_name"),
            "uploaded_at": dataset_status.get("uploaded_at"),
            "quality_report": report,
        }

    def process_attachment(self, file_path: str, repo=None):
        target_repo = repo or self.repo
        if not target_repo:
            raise ValueError("No repository provided for attachment processing.")

        extension = os.path.splitext(file_path)[1].lower()
        if extension not in self.document_service.ATTACHMENT_EXTENSIONS:
            raise ValueError("Unsupported attachment type. Use CSV, Excel, PDF, DOCX, TXT, PPT, or PPTX.")

        extracted = self.document_service.extract_attachment(file_path)
        category = extracted["category"]
        preview = extracted["preview"]
        dataset_summary = None
        ingested_to_sales = False
        row_count = 0
        if extension in self.document_service.SPREADSHEET_EXTENSIONS:
            try:
                file_format = "csv" if extension == ".csv" else "excel"
                dataset_summary = self.ingest_file(file_path, file_format, target_repo)
                ingested_to_sales = True
                row_count = dataset_summary.get("row_count", 0)
            except Exception as error:
                dataset_summary = None
                extracted["warnings"].append(f"Spreadsheet attached, but sales ingestion failed: {error}")

        attachment_record = target_repo.record_attachment(
            file_name=os.path.basename(file_path),
            file_ext=extension,
            file_type=category,
            category=category,
            file_path=file_path,
            preview=preview,
            ingested_to_sales=ingested_to_sales,
            row_count=row_count,
            extraction_method=extracted["extraction_method"],
            ocr_used=extracted["ocr_used"],
            document_type=extracted["document_type"],
            warnings=extracted["warnings"],
        )
        target_repo.store_document_content(
            attachment_id=attachment_record["attachment_id"],
            file_name=os.path.basename(file_path),
            chunks=extracted["chunks"],
            content_type=category,
            extraction_method=extracted["extraction_method"],
        )
        target_repo.set_business_memory("last_attachment_profile", {
            "file_name": os.path.basename(file_path),
            "document_type": extracted["document_type"],
            "ocr_used": extracted["ocr_used"],
            "extraction_method": extracted["extraction_method"],
        })
        attachment_record["preview"] = re.sub(r"\s+", " ", preview).strip()[:220]
        attachment_record["dataset_summary"] = dataset_summary
        attachment_record["category"] = category
        attachment_record["document_type"] = extracted["document_type"]
        attachment_record["classification_confidence"] = extracted["classification_confidence"]
        attachment_record["ocr_used"] = extracted["ocr_used"]
        attachment_record["extraction_method"] = extracted["extraction_method"]
        attachment_record["table_count"] = extracted["table_count"]
        attachment_record["warnings"] = extracted["warnings"]
        return attachment_record
