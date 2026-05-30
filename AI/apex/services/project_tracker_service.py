import os
import re

import pandas as pd


class ProjectTrackerService:
    REQUIRED_SIGNAL_COLUMNS = ("department", "progress", "use_case_name")
    TRACKER_COLUMNS = (
        "use_case_id",
        "department",
        "it_owner",
        "business_owner",
        "progress",
        "use_case_name",
        "description",
        "priority",
        "trigger_frequency",
        "current_pain",
        "business_objective",
        "it_objective",
        "inputs",
        "outputs",
        "requirements_to_be",
        "suggested_automation",
        "solution_found",
        "user_volume",
        "urs_update",
        "task_update",
        "technology_used",
        "roi_notes",
        "productivity_enhancement",
        "monthly_hours_saved",
    )

    COLUMN_ALIASES = {
        "use case id": "use_case_id",
        "use case name": "use_case_name",
        "usecase name": "use_case_name",
        "use case": "use_case_name",
        "it owner": "it_owner",
        "business owner": "business_owner",
        "trigger frequency": "trigger_frequency",
        "current pain": "current_pain",
        "business objective": "business_objective",
        "it objective": "it_objective",
        "requirements to be": "requirements_to_be",
        "suggested automation": "suggested_automation",
        "solution found": "solution_found",
        "user volume": "user_volume",
        "urs update": "urs_update",
        "task update": "task_update",
        "technology used": "technology_used",
        "roi notes": "roi_notes",
        "productivity enhancement": "productivity_enhancement",
        "monthly hours saved": "monthly_hours_saved",
    }

    ENGINE_PATTERNS = (
        ("Email Engine", ("mail", "email", "attachment")),
        ("Document Engine", ("pdf", "invoice", "claim", "agreement", "serial", "document")),
        ("Excel Engine", ("excel", "sheet", "mapping", "compare", "dedupe", "validation")),
        ("OCR Engine", ("ocr", "scan", "scanned", "image")),
        ("Reporting Engine", ("report", "dashboard", "kpi", "summary", "analysis")),
        ("Compliance Engine", ("bis", "expiry", "lookup", "compliance", "customs")),
    )

    SAMPLE_TRACKER_ROWS = (
        {
            "use_case_id": "AICOE26-015",
            "department": "BOS",
            "it_owner": "Prarthana, Preem",
            "business_owner": "Nipun Choudari",
            "progress": "Completed",
            "use_case_name": "Serial No. to Rashi Partcode Mapping",
            "description": "Maps the Serial Number to the corresponding Rashi Partcode Number in the master file.",
            "priority": "High",
            "trigger_frequency": "Daily",
            "current_pain": "Manual lookup of partcode mapping slows processing and introduces avoidable errors.",
            "business_objective": "Ensure accurate and efficient mapping of serial numbers to the corresponding Rashi Partcode with minimal manual effort.",
            "it_objective": "Develop automated mapping logic that reads serial numbers from the input and maps them to the master file reliably.",
            "inputs": "Serial number input data and master file",
            "outputs": "Mapped Rashi Partcode output",
            "requirements_to_be": "Automated lookup, low error rate, and reusable mapping logic",
            "suggested_automation": "Python / Excel mapping logic",
            "solution_found": "YES",
            "user_volume": "20",
            "urs_update": "",
            "task_update": "Completed",
            "technology_used": "Python / Excel Mapping Logic",
            "roi_notes": "Saves about 30-45 minutes daily and removes lookup errors.",
            "productivity_enhancement": "Eliminates lookup dependency for partcode mapping.",
            "monthly_hours_saved": 20.0,
        },
        {
            "use_case_id": "AICOE26-016",
            "department": "Marketing",
            "it_owner": "Preem, Prarthana, Naina, Shreya",
            "business_owner": "Vaishali Shinde",
            "progress": "Completed",
            "use_case_name": "Product Master Creation",
            "description": "Consolidate multiple product sheets into one clean and standardized product master dataset.",
            "priority": "High",
            "trigger_frequency": "As needed / Periodic",
            "current_pain": "Multiple product sheets arrive in inconsistent formats with duplicate rows and no single source of truth.",
            "business_objective": "Create one reliable product master dataset for downstream processes and better data consistency.",
            "it_objective": "Merge source sheets, deduplicate records, validate fields, and maintain a reusable master template.",
            "inputs": "Multiple Excel product sheets from different teams",
            "outputs": "Single consolidated product master Excel file",
            "requirements_to_be": "Merge sheets, standardize formats, remove duplicates, and validate mandatory fields.",
            "suggested_automation": "Excel Power Query plus Python/VBA validation",
            "solution_found": "YES",
            "user_volume": "20",
            "urs_update": "4+",
            "task_update": "Done",
            "technology_used": "Excel / Data Processing Tools",
            "roi_notes": "Saves about 2-3 hours during master creation and improves data consistency.",
            "productivity_enhancement": "Creates a single source of truth for product data.",
            "monthly_hours_saved": 20.0,
        },
        {
            "use_case_id": "AICOE26-024",
            "department": "Import-Export",
            "it_owner": "Preem",
            "business_owner": "Sachin Naik",
            "progress": "Completed",
            "use_case_name": "Power BI Reporting and Insight Deck Automation",
            "description": "Build an interactive Power BI dashboard with KPI drill-downs and automate a presentation-ready insight deck.",
            "priority": "High",
            "trigger_frequency": "Weekly / Monthly",
            "current_pain": "Reporting depends on static PPTs, manual refresh, inconsistent KPI logic, and weak exception tracking.",
            "business_objective": "Enable faster and more insight-led business reviews through a single source of truth and standardized presentation pack.",
            "it_objective": "Create a semantic model, redesign dashboard pages, automate refresh, and generate reusable insight deck outputs.",
            "inputs": "Master dataset, transactional files, KPI mappings, and business rules",
            "outputs": "Power BI dashboard and presentation-ready insight PPT",
            "requirements_to_be": "Finalized KPI definitions, agreed layouts, defined exception logic, and controlled refresh ownership.",
            "suggested_automation": "Power BI semantic model plus insight PPT automation",
            "solution_found": "YES",
            "user_volume": "25",
            "urs_update": "",
            "task_update": "Awaiting confirmation from their end",
            "technology_used": "Power BI + Data Modeling + Automation",
            "roi_notes": "Saves about 5-6 hours per report and improves decision speed.",
            "productivity_enhancement": "Improves insight quality and reduces reporting effort.",
            "monthly_hours_saved": 25.0,
        },
        {
            "use_case_id": "AICOE26-025",
            "department": "BOS",
            "it_owner": "Prarthana",
            "business_owner": "Nipun Choudari",
            "progress": "Completed",
            "use_case_name": "Automated Plant-Wise Email Dispatch with Excel Data",
            "description": "A Python script reads plant-wise rows from Excel, matches recipients, and sends formatted emails automatically.",
            "priority": "Medium",
            "trigger_frequency": "Daily",
            "current_pain": "Manual filtering and drafting plant-specific emails is slow, repetitive, and error-prone.",
            "business_objective": "Ensure timely and accurate communication to plant stakeholders without manual filtering effort.",
            "it_objective": "Automate plant-wise filtering and email sending directly from Excel inputs and email configuration sheets.",
            "inputs": "Plant-wise input data and email configuration sheets",
            "outputs": "Automated plant-level emails with filtered data",
            "requirements_to_be": "Dynamic plant matching, formatted emails, and reliable dispatch workflow.",
            "suggested_automation": "Python SMTP plus Excel processing",
            "solution_found": "YES",
            "user_volume": "30",
            "urs_update": "2",
            "task_update": "Done",
            "technology_used": "Python (SMTP + Excel Processing)",
            "roi_notes": "Saves about 1-2 hours daily and removes repetitive email effort.",
            "productivity_enhancement": "Automates plant-wise communication with consistent timing.",
            "monthly_hours_saved": 30.0,
        },
        {
            "use_case_id": "AICOE26-029",
            "department": "BOS",
            "it_owner": "Shreya, Mridul",
            "business_owner": "Akshay Ambekar",
            "progress": "Completed",
            "use_case_name": "Automated Invoice Data Extraction",
            "description": "Automatically download invoice PDFs and Excel attachments from vendor emails, extract data, and update the master file.",
            "priority": "High",
            "trigger_frequency": "On new vendor email",
            "current_pain": "Manual invoice extraction is time-consuming, error-prone, and leads to duplicate entries.",
            "business_objective": "Reduce manual effort and improve financial accuracy with faster invoice processing.",
            "it_objective": "Build a Power Automate and Python pipeline that downloads, extracts, validates, deduplicates, and maps invoice data.",
            "inputs": "Invoice PDFs and Excel attachments from vendor emails",
            "outputs": "Structured and deduplicated master invoice dataset",
            "requirements_to_be": "Attachment download, extraction, validation, duplicate handling, and schema mapping.",
            "suggested_automation": "Power Automate plus Python invoice extraction pipeline",
            "solution_found": "In Progress",
            "user_volume": "60",
            "urs_update": "2+",
            "task_update": "Implemented",
            "technology_used": "Power Automate + Python + Excel",
            "roi_notes": "Reduces manual effort by roughly 70-90 percent and shortens processing from hours to minutes.",
            "productivity_enhancement": "Speeds up invoice processing and improves financial accuracy.",
            "monthly_hours_saved": 60.0,
        },
    )

    def __init__(self, repo):
        self.repo = repo

    def ensure_sample_tracker(self, force: bool = False) -> dict:
        existing_count = self.repo.count_usecases()
        if existing_count and not force:
            return self.get_workspace_summary(seed_if_empty=False)

        df = pd.DataFrame(self.SAMPLE_TRACKER_ROWS)
        for column in self.TRACKER_COLUMNS:
            if column not in df.columns:
                df[column] = None
        df = df[list(self.TRACKER_COLUMNS)].copy()
        df["monthly_hours_saved"] = pd.to_numeric(df["monthly_hours_saved"], errors="coerce").fillna(0.0)
        self.repo.replace_usecase_tracker_from_dataframe(df, dataset_name="apex_sample_usecases.xlsx")
        return self.get_workspace_summary(seed_if_empty=False)

    def _normalize_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        normalized = []
        for column in df.columns:
            cleaned = re.sub(r"[^a-z0-9]+", "_", str(column).strip().lower()).strip("_")
            cleaned = self.COLUMN_ALIASES.get(cleaned.replace("_", " "), cleaned)
            normalized.append(cleaned)
        df.columns = normalized
        return df

    def is_tracker_dataframe(self, df: pd.DataFrame) -> bool:
        candidate = self._normalize_columns(df.copy())
        available = set(candidate.columns)
        return all(column in available for column in self.REQUIRED_SIGNAL_COLUMNS)

    def ingest_tracker_file(self, file_path: str) -> dict:
        extension = os.path.splitext(file_path)[1].lower()
        if extension == ".csv":
            df = pd.read_csv(file_path)
        else:
            df = pd.read_excel(file_path)

        df = self._normalize_columns(df)
        if not self.is_tracker_dataframe(df):
            raise ValueError("This spreadsheet does not look like a project tracker.")

        for column in self.TRACKER_COLUMNS:
            if column not in df.columns:
                df[column] = None

        df = df[list(self.TRACKER_COLUMNS)].copy()
        df["monthly_hours_saved"] = pd.to_numeric(df["monthly_hours_saved"], errors="coerce").fillna(0.0)
        df["use_case_id"] = df["use_case_id"].fillna("").astype(str)
        df["use_case_name"] = df["use_case_name"].fillna("").astype(str)
        df["department"] = df["department"].fillna("").astype(str)
        df["progress"] = df["progress"].fillna("").astype(str)
        df = df[df["use_case_name"].str.strip() != ""].copy()

        self.repo.replace_usecase_tracker_from_dataframe(df, dataset_name=os.path.basename(file_path))
        return self.get_workspace_summary()

    def get_workspace_summary(self, seed_if_empty: bool = True) -> dict:
        if seed_if_empty and not self.repo.count_usecases():
            self.ensure_sample_tracker(force=True)

        status = self.repo.get_usecase_dataset_status()
        roi_rows = self.repo.get_usecase_roi_rollup()
        status_rows = self.repo.get_usecase_status_breakdown()
        ocr_rows = self.repo.get_usecases_needing_ocr()
        owner_rows = self.repo.get_usecase_owner_summary()
        department_rows = self.repo.get_usecase_department_breakdown()

        total_hours = sum(row["total_hours_saved"] for row in roi_rows)
        top_department = roi_rows[0]["department"] if roi_rows else "Not available"
        completed = next((row["count"] for row in status_rows if "complete" in row["progress"].lower()), 0)
        remaining = max(int(status.get("row_count", 0) or 0) - int(completed or 0), 0)

        return {
            "status": status,
            "summary_cards": [
                {"label": "Tracked Use Cases", "value": status.get("row_count", 0), "tone": "teal"},
                {"label": "Completed", "value": completed, "tone": "emerald"},
                {"label": "Remaining", "value": remaining, "tone": "amber"},
                {"label": "Hours Saved / Month", "value": round(total_hours, 1), "tone": "blue"},
            ],
            "top_departments": roi_rows[:6],
            "department_breakdown": department_rows[:6],
            "progress_breakdown": status_rows,
            "ocr_needed": ocr_rows[:8],
            "owner_summary": owner_rows[:8],
            "top_department": top_department,
        }

    def get_reusable_engine_candidates(self) -> list[dict]:
        if not self.repo.count_usecases():
            self.ensure_sample_tracker(force=True)
        usecases = self.repo.list_usecases(limit=250)
        rollups = {}
        for usecase in usecases:
            haystack = " ".join(
                str(usecase.get(key, "") or "")
                for key in ("use_case_name", "description", "technology_used", "suggested_automation")
            ).lower()
            matched_engine = "General Automation"
            for engine_name, keywords in self.ENGINE_PATTERNS:
                if any(keyword in haystack for keyword in keywords):
                    matched_engine = engine_name
                    break

            bucket = rollups.setdefault(
                matched_engine,
                {"engine_family": matched_engine, "use_case_count": 0, "monthly_hours_saved": 0.0, "examples": []},
            )
            bucket["use_case_count"] += 1
            bucket["monthly_hours_saved"] += float(usecase.get("monthly_hours_saved") or 0)
            if len(bucket["examples"]) < 3 and usecase.get("use_case_name"):
                bucket["examples"].append(usecase["use_case_name"])

        return sorted(
            rollups.values(),
            key=lambda item: (-item["monthly_hours_saved"], -item["use_case_count"], item["engine_family"]),
        )
