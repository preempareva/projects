import os

import pandas as pd

from services.sap_api_service import SapApiService


class WorkspaceStateService:
    def __init__(
        self,
        repo,
        manifest_service,
        project_tracker_service,
        tool_runner_service,
        static_root: str,
        sap_api_service: SapApiService | None = None,
        powerbi_service=None,
        project_registry_service=None,
        owner_key: str | None = None,
        ml_service=None,
    ):
        self.repo = repo
        self.manifest_service = manifest_service
        self.project_tracker_service = project_tracker_service
        self.tool_runner_service = tool_runner_service
        self.static_root = static_root
        self.sap_api_service = sap_api_service
        self.powerbi_service = powerbi_service
        self.project_registry_service = project_registry_service
        self.owner_key = owner_key
        self.ml_service = ml_service

    def build_home_snapshot(self, enabled_modules: tuple[str, ...]) -> dict:
        self.project_tracker_service.get_workspace_summary()
        manifests = [manifest.to_dict() for manifest in self.manifest_service.list_manifests(enabled_modules)]
        recent_runs = self.tool_runner_service.list_runs(limit=5)
        dataset_health = self.repo.get_dataset_health_report()
        attachment_summary = self.repo.get_attachment_summary()
        project_status = self.repo.get_usecase_dataset_status()
        pending_exceptions = {
            "dataset_warnings": len(dataset_health.get("warnings", [])),
            "document_warnings": sum(len(item.get("warnings", [])) for item in self.repo.list_attachments(limit=50)),
            "failed_runs": len([run for run in recent_runs if run.get("run_status") == "failed"]),
        }
        return {
            "modules": manifests,
            "recent_runs": recent_runs,
            "pending_exceptions": pending_exceptions,
            "overview_cards": [
                {"label": "Rows Loaded", "value": self.repo.get_dataset_status().get("row_count", 0), "tone": "teal", "desc": "Records in sales dataset"},
                {"label": "Attachments", "value": attachment_summary.get("total_attachments", 0), "tone": "blue", "desc": "Uploaded documents"},
                {"label": "Tracked Use Cases", "value": project_status.get("row_count", 0), "tone": "amber", "desc": "Active AI initiatives"},
                {"label": "Recent Tool Runs", "value": len(recent_runs), "tone": "slate", "desc": "Last 5 tool executions"},
            ],
        }

    def get_workspace_state(self, module_name: str, view_name: str | None = None) -> dict:
        manifest = self.manifest_service.get_manifest(module_name)
        if not manifest:
            raise ValueError(f"Unknown module: {module_name}")

        view_manifest = manifest.resolve_view(view_name)
        base_payload = {
            "module": manifest.to_dict(),
            "module_name": manifest.name,
            "module_label": manifest.label,
            "view": view_manifest.to_dict(),
            "view_name": view_manifest.name,
            "module_nav": [item.to_dict() for item in self.manifest_service.list_manifests()],
            "view_nav": [item.to_dict() for item in manifest.views],
            "local_chat_prompt": manifest.local_chat_prompt,
            "view_note": self._view_note(manifest.name, view_manifest.name),
            "guide_steps": self._guide_steps(manifest.name, view_manifest.name),
            "highlights": [],
            "warnings": [],
            "artifacts": [],
            "run_trace": self._build_run_trace(),
            "next_actions": list(view_manifest.prompts),
            "suggested_prompts": self._suggested_prompts(manifest.name, view_manifest.name, view_manifest.prompts),
            "table": {"title": "", "rows": [], "columns": []},
            "overview_cards": [],
            "spotlight_cards": [],
            "workspace_actions": [],
            "upload_context": self._upload_context(module_name),
        }

        builder = getattr(self, f"_build_{module_name}_state", None)
        if not builder:
            return base_payload

        module_payload = builder(view_manifest.name)
        base_payload.update(module_payload)
        base_payload["table"] = self._table_payload(
            module_payload.get("table", {}).get("title", ""),
            module_payload.get("table", {}).get("rows", []),
        )
        base_payload["suggested_prompts"] = self._merge_prompts(
            base_payload.get("suggested_prompts", []),
            module_payload.get("next_actions", []),
            module_payload.get("suggested_prompts", []),
        )
        return base_payload

    def handle_action(self, module_name: str, action_name: str, payload: dict | None = None) -> dict:
        payload = payload or {}
        if module_name == "tools" and action_name == "run_tool":
            run = self.tool_runner_service.run_tool(
                payload.get("tool_name", "workspace_snapshot"),
                workspace_id=self.repo.tenant_id,
                input_payload=payload.get("input_payload") or {},
            )
            return {
                "message": f"Started and completed tool run for {run.get('tool_name')}.",
                "run": run,
                "artifacts": [item for item in [run.get("output_file_path")] if item],
                "warnings": [run.get("stderr_text")] if run.get("stderr_text") else [],
            }

        if module_name == "excel" and action_name == "compare_recent":
            return self._build_excel_state("compare")
        if module_name == "excel" and action_name == "validate_current":
            return self._build_excel_state("validate")
        if module_name == "documents" and action_name == "refresh":
            return self._build_documents_state("inbox")
        if module_name == "files" and action_name == "refresh":
            return self._build_files_state("library")
        if module_name == "projects" and action_name == "refresh":
            return self._build_projects_state("portfolio")
        if module_name == "sales" and action_name == "refresh":
            return self._build_sales_state("summary")
        if module_name == "powerbi" and action_name == "refresh":
            return self._build_powerbi_state("connected-reports")
        if module_name == "sap_reports" and action_name == "refresh":
            return self._build_sap_reports_state((payload.get("report_key") or payload.get("view_name") or "ageing_branch"))

        return {"message": f"No handler is configured for {module_name}:{action_name}.", "warnings": []}

    def _build_run_trace(self) -> list[dict]:
        last_call = self.repo.get_business_memory("last_tool_call", default={}) or {}
        last_runs = self.tool_runner_service.list_runs(limit=1)
        latest_run = last_runs[0] if last_runs else {}
        return [
            {"label": "Last Assistant Tool", "value": last_call.get("tool_name") or "Not available"},
            {"label": "Last Assistant Module", "value": last_call.get("module") or "Not available"},
            {"label": "Latest Tool Run", "value": latest_run.get("tool_name") or "No runs yet"},
            {"label": "Latest Run Status", "value": latest_run.get("run_status") or "Not available"},
        ]

    def _upload_context(self, module_name: str) -> dict:
        hints = {
            "sales": "Attach a sales spreadsheet to refresh the analysis workspace.",
            "projects": "Attach the use-case tracker sheet to load project intelligence views.",
            "documents": "Attach PDFs, spreadsheets, DOCX, TXT, or PPT files for extraction and review.",
            "files": "Attach any working file you want to keep available inside this project library.",
            "excel": "Attach spreadsheets to compare, map, validate, and generate exception views.",
            "tools": "Attach source files or datasets that curated tools can use as inputs.",
            "powerbi": "Power BI sources are connected by report or dataset metadata, not by file upload.",
            "sap_reports": "SAP report workspaces run against configured APIs, so they do not need file uploads.",
        }
        labels = {
            "files": "Add to project",
            "tools": "Attach input file",
            "powerbi": "Connect via report",
            "sap_reports": "Run SAP API",
        }
        return {
            "label": labels.get(module_name, "Attach a file"),
            "hint": hints.get(module_name, "Attach a file to this workspace."),
            "accept": ".csv,.xlsx,.xls,.pdf,.docx,.txt,.ppt,.pptx,.png,.jpg,.jpeg",
            "enabled": module_name not in {"powerbi", "sap_reports"},
        }

    def _merge_prompts(self, *prompt_groups) -> list[str]:
        merged = []
        seen = set()
        for group in prompt_groups:
            for item in group or []:
                prompt = str(item or "").strip()
                if not prompt:
                    continue
                key = prompt.casefold()
                if key in seen:
                    continue
                seen.add(key)
                merged.append(prompt)
        return merged[:8]

    def _suggested_prompts(self, module_name: str, view_name: str, view_prompts: tuple[str, ...]) -> list[str]:
        module_prompts = {
            "sales": [
                "Give me a clean sales summary for this month",
                "Which branch is underperforming and what is dragging it down?",
                "Show target vs actual for this dataset",
            ],
            "projects": [
                "Summarize the current Apex project status",
                "Which departments save the most time?",
                "Which completed use cases can become reusable tools?",
            ],
            "documents": [
                "Show the attached files in this workspace",
                "Show the latest files, spreadsheets, and previews in this workspace",
                "Compare the latest two spreadsheets in this workspace",
                "Show the review queue for this workspace",
            ],
            "files": [
                "Show all files in this project",
                "Show file previews for this project",
                "Show project outputs and artifacts",
            ],
            "excel": [
                "Compare the latest two spreadsheets in this workspace",
                "Validate the active spreadsheet",
                "Show spreadsheet exceptions and warnings",
            ],
            "tools": [
                "Show the registered tools in this workspace",
                "Show recent tool runs",
                "Show the latest tool log",
            ],
            "powerbi": [
                "Show the Power BI reports linked to this project",
                "Show the connected Power BI datasets",
                "Show exported Power BI snapshots",
            ],
            "sap_reports": [
                "Explain the current SAP report parameters",
                "Which filters should I change before running this API?",
                "What does the current SAP report return?",
            ],
        }
        view_specific = {
            ("sales", "summary"): ["Which products are driving revenue right now?"],
            ("sales", "branch-performance"): ["Which region should we review first this week?"],
            ("sales", "targets"): ["Which branches are missing target by the widest gap?"],
            ("sales", "product-mix"): ["Which products are declining and need attention?"],
            ("projects", "portfolio"): ["Which use cases need OCR and document AI?"],
            ("projects", "status"): ["What is pending before the next demo?"],
            ("projects", "roi"): ["Which team is getting the highest time savings?"],
            ("projects", "reusable-engines"): ["Which use cases can be grouped into one engine?"],
            ("documents", "inbox"): ["What landed in the workspace most recently?"],
            ("documents", "library"): ["What are the latest uploads in this project?"],
            ("documents", "previews"): ["Which files have previews ready?"],
            ("documents", "extract"): ["Which documents already have tables extracted?"],
            ("documents", "spreadsheets"): ["What is the quickest spreadsheet comparison for this workspace?"],
            ("documents", "review"): ["What should be reviewed first in this workspace?"],
            ("files", "library"): ["What are the latest uploads in this project?"],
            ("files", "previews"): ["Which files have previews ready?"],
            ("files", "outputs"): ["Which files were generated by tools?"],
            ("excel", "compare"): ["Which columns do these two files not share?"],
            ("excel", "mapping"): ["Which mappings are missing for the active spreadsheet?"],
            ("excel", "validate"): ["What are the main validation issues in this dataset?"],
            ("excel", "exceptions"): ["Which warnings should be fixed before processing?"],
            ("tools", "catalog"): ["Which tool is best for a workspace snapshot?"],
            ("tools", "run"): ["Run the workspace snapshot tool"],
            ("tools", "runs"): ["Which tool runs failed most recently?"],
            ("tools", "logs"): ["What output did the latest tool generate?"],
            ("powerbi", "connected-reports"): ["Which Power BI report is connected for branch analysis?"],
            ("powerbi", "datasets"): ["What are the recent Power BI query runs?"],
            ("powerbi", "exports"): ["What Power BI exports are available for this project?"],
            ("sap_reports", "ageing_branch"): ["What does the branch ageing report return?"],
            ("sap_reports", "ageing_vendor"): ["How is vendor ageing different from branch ageing?"],
            ("sap_reports", "ageing_vendor_lpd"): ["Why is the LPD inrma filter blank here?"],
            ("sap_reports", "exim_order_transit"): ["Which brands are selected in the EXIM order transit report?"],
            ("sap_reports", "exim_transit_report"): ["How should I change the EXIM transit date filter?"],
            ("sap_reports", "transit"): ["What does the transit report inrma filter do?"],
            ("sap_reports", "zva05"): ["Which distribution channels are active in ZVA05?"],
            ("sap_reports", "rebate"): ["How should I change the rebate billing dates?"],
            ("sap_reports", "stock"): ["What do zerostk and ins mean in the stock report?"],
            ("sap_reports", "sales_brandwise"): ["How do I change the brandwise sales report brand filter?"],
            ("sap_reports", "sales_plantwise"): ["How do I change the plantwise sales period?"],
            ("sap_reports", "zme3l"): ["What document type is requested in ZME3L?"],
        }
        return self._merge_prompts(view_prompts, module_prompts.get(module_name, []), view_specific.get((module_name, view_name), []))

    def _guide_steps(self, module_name: str, view_name: str) -> list[str]:
        module_steps = {
            "sales": [
                "Upload the latest sales sheet if you want fresh numbers.",
                "Use the view tabs to move between summary, targets, and product mix.",
                "Use the centered assistant dock below for the fastest follow-up question.",
            ],
            "projects": [
                "Upload the latest use-case tracker workbook.",
                "Open a status or ROI view to narrow the analysis.",
                "Use the assistant to ask owner, OCR, or reuse questions.",
            ],
            "documents": [
                "Upload files into the inbox first.",
                "Use library or previews to inspect what is in the workspace.",
                "Use spreadsheets and review when Excel files or warnings need attention.",
            ],
            "tools": [
                "Review the curated catalog before running anything.",
                "Use the run view for controlled execution only.",
                "Check runs and logs to confirm outputs and errors.",
            ],
            "powerbi": [
                "Connect or review the project-linked Power BI reports.",
                "Use datasets for controlled query-based analysis instead of guessing.",
                "Keep exports inside the project so snapshots are reusable later.",
            ],
            "sap_reports": [
                "Choose the SAP report tab you want to run.",
                "Review or edit the default parameter blocks before sending the API request.",
                "Run the report and use the table below to inspect the returned rows.",
            ],
        }
        view_steps = {
            ("sales", "targets"): ["Open this page after uploading the latest target-ready sales data."],
            ("projects", "roi"): ["Use this view when you need a business-value summary for leadership."],
            ("documents", "previews"): ["Use this page when you want a quick visual check before opening a file."],
            ("documents", "spreadsheets"): ["This page compares and validates the latest spreadsheet work in one place."],
            ("documents", "review"): ["This page is your cleanup queue for OCR and spreadsheet issues."],
            ("tools", "logs"): ["Use this page to inspect stdout, stderr, and artifact paths."],
            ("powerbi", "datasets"): ["Use this page for controlled dataset queries and recent Power BI runs."],
            ("sap_reports", "ageing_vendor_lpd"): ["This variant preserves the blank inrma field exactly as requested."],
            ("sap_reports", "rebate"): ["This report expects billing dates in DD-MM-YYYY format."],
            ("sap_reports", "sales_plantwise"): ["This report uses a period token instead of a date range."],
        }
        return self._merge_prompts(view_steps.get((module_name, view_name), []), module_steps.get(module_name, []))

    def _view_note(self, module_name: str, view_name: str) -> str:
        notes = {
            ("sales", "summary"): "Start broad here, then move into branch, target, or product detail once you know where to drill down.",
            ("sales", "branch-performance"): "This view is best when you want a quick answer on where sales momentum is strong or weak.",
            ("sales", "targets"): "Use this page for target tracking conversations and branch-level accountability reviews.",
            ("sales", "product-mix"): "This page helps you separate what is growing, what is dragging, and what needs action.",
            ("projects", "portfolio"): "Portfolio keeps the whole automation pipeline visible without forcing you into tracker rows first.",
            ("projects", "status"): "Status is the operational view for owners, blockers, and delivery follow-up.",
            ("projects", "roi"): "ROI is the leadership summary view for time saved, department value, and prioritization.",
            ("projects", "reusable-engines"): "Reusable engines turns scattered use cases into platform building blocks.",
            ("documents", "inbox"): "Inbox is the landing zone for files, spreadsheets, and documents in this project.",
            ("documents", "library"): "Library keeps the permanent project file catalog visible inside the same module.",
            ("documents", "previews"): "Previews helps you inspect what is inside a file before asking for deeper analysis.",
            ("documents", "extract"): "Extraction shows what Apex already pulled from documents before any manual review.",
            ("documents", "spreadsheets"): "Spreadsheets combines comparison and validation without sending you to a separate module.",
            ("documents", "review"): "Review is the single queue for document warnings, OCR flags, and spreadsheet issues.",
            ("files", "library"): "Files is the permanent project library for uploads, references, reusable outputs, and anything you want to reopen later.",
            ("files", "previews"): "Previews helps users inspect what is inside a file before asking for deeper analysis.",
            ("files", "outputs"): "Outputs keeps generated artifacts visible so nothing disappears after a run.",
            ("excel", "compare"): "Compare is the best starting point when two spreadsheets need a fast side-by-side check.",
            ("excel", "mapping"): "Mapping helps you verify structure before you transform or merge files.",
            ("excel", "validate"): "Validate keeps the quality issues visible before downstream automation runs.",
            ("excel", "exceptions"): "Exceptions helps you focus on the rows and warnings that need cleanup first.",
            ("tools", "catalog"): "Catalog is the simplest way to understand what curated automations Apex can run today.",
            ("tools", "run"): "Run is intentionally controlled so users can execute trusted tools without extra setup.",
            ("tools", "runs"): "Runs keeps recent execution history visible for follow-up and troubleshooting.",
            ("tools", "logs"): "Logs is the audit surface for what happened, what failed, and what was produced.",
            ("powerbi", "connected-reports"): "Connected reports are the project-safe way to keep Power BI sources visible inside Apex.",
            ("powerbi", "datasets"): "Datasets view is where Power BI queryable sources and recent runs stay traceable.",
            ("powerbi", "exports"): "Exports keeps report snapshots tied to the same project as your insights and files.",
            ("sap_reports", "ageing_branch"): "This tab starts from the branch ageing API exactly as shared and lets you edit the raw parameter strings before execution.",
            ("sap_reports", "ageing_vendor"): "Vendor ageing keeps the raw company, brand, date, and material blocks editable in one place.",
            ("sap_reports", "ageing_vendor_lpd"): "The LPD view preserves the blank inrma parameter so the request matches the supplied API format.",
            ("sap_reports", "exim_order_transit"): "Use this EXIM page when you want the order-and-transit API rather than a sales dataset analysis.",
            ("sap_reports", "exim_transit_report"): "This tab is the direct EXIM transit report runner with the exact date filter syntax preserved.",
            ("sap_reports", "transit"): "Transit keeps the SAP client, date, brand, material, company, and RMA parameters visible before the call is made.",
            ("sap_reports", "zva05"): "ZVA05 is ready for open-order style reporting with editable distribution channel, division, and open-order flags.",
            ("sap_reports", "rebate"): "Rebate uses the dedicated rebate endpoint and keeps billing date fields separate from the other SAP report formats.",
            ("sap_reports", "stock"): "Stock preserves the zerostk, inrma, and ins flags so the request stays faithful to the original API.",
            ("sap_reports", "sales_brandwise"): "Brandwise sales runs the sales API with the exact date and brand parameter syntax you provided.",
            ("sap_reports", "sales_plantwise"): "Plantwise sales uses a period filter instead of a date range, so keep the period token format intact.",
            ("sap_reports", "zme3l"): "ZME3L keeps the date, plant, and document type filters editable before execution.",
        }
        return notes.get((module_name, view_name), "")

    def _table_payload(self, title: str, rows: list[dict]) -> dict:
        columns = []
        if rows:
            seen = []
            for row in rows:
                for key in row.keys():
                    if key not in seen:
                        seen.append(key)
            columns = seen
        return {"title": title, "rows": rows, "columns": columns}

    def _read_branch_targets(self) -> list[dict]:
        target_path = os.path.join(self.static_root, "Monthly Target (Branch).xlsx")
        if not os.path.exists(target_path):
            return []
        dataframe = pd.read_excel(target_path, sheet_name="Data")
        dataframe.columns = [str(column).strip() for column in dataframe.columns]
        grouped = (
            dataframe.groupby("Branch Name", dropna=True)["Monthly Plan"]
            .sum()
            .reset_index()
            .rename(columns={"Branch Name": "branch_name", "Monthly Plan": "target_value"})
        )
        return grouped.to_dict(orient="records")

    def _run_hana_query_safe(self, sql: str) -> list:
        """Execute a SAP HANA query safely, returning [] on any error."""
        try:
            host = os.getenv("HANA_HOST", "")
            port = int(os.getenv("HANA_PORT", "30015"))
            user = os.getenv("HANA_USER", "")
            password = os.getenv("HANA_PASSWORD", "")
            if not host or not user:
                return []
            from hdbcli import dbapi
            conn = dbapi.connect(address=host, port=port, user=user, password=password)
            cur = conn.cursor()
            cur.execute(sql)
            result = []
            if cur.description:
                cols = [c[0] for c in cur.description]
                result = [dict(zip(cols, row)) for row in cur.fetchall()]
            cur.close()
            conn.close()
            return result
        except Exception:
            return []

    def _build_sap_sales_summary(self, view_name: str) -> dict:
        """Build a PowerBI-style sales summary from SAP HANA live data."""
        from datetime import datetime
        from zoneinfo import ZoneInfo
        now = datetime.now(tz=ZoneInfo("Asia/Kolkata"))
        # BILLINGDATE stored as YYYYMMDD string in SAP HANA — use matching format
        today = now.strftime("%Y%m%d")
        mtd_start = now.replace(day=1).strftime("%Y%m%d")
        ytd_start = now.replace(month=1, day=1).strftime("%Y%m%d")
        # 6 months back (first of that month)
        mo6 = now.month - 6
        yr6 = now.year
        while mo6 <= 0:
            mo6 += 12
            yr6 -= 1
        six_months_ago = f"{yr6:04d}{mo6:02d}01"

        # Totals
        totals = self._run_hana_query_safe(
            f"SELECT ROUND(SUM(NETVALUE)/10000000, 2) AS REVENUE_CR, COUNT(*) AS TOTAL_ROWS, "
            f"COUNT(DISTINCT STATENAME) AS UNIQUE_STATES, COUNT(DISTINCT BRANDCODE) AS UNIQUE_BRANDS, "
            f"COUNT(DISTINCT PARTNERCODE) AS UNIQUE_PARTNERS "
            f"FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE >= '{ytd_start}' AND BILLINGDATE <= '{today}'"
        )
        ytd_row = totals[0] if totals else {}
        ytd_revenue = float(ytd_row.get("REVENUE_CR") or 0)
        total_rows = int(ytd_row.get("TOTAL_ROWS") or 0)

        mtd_totals = self._run_hana_query_safe(
            f"SELECT ROUND(SUM(NETVALUE)/10000000, 2) AS MTD_CR "
            f"FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE >= '{mtd_start}' AND BILLINGDATE <= '{today}'"
        )
        mtd_revenue = float((mtd_totals[0] if mtd_totals else {}).get("MTD_CR") or 0)

        # Top states — TOP N syntax (SAP HANA does not support LIMIT); aliases uppercase
        top_states = self._run_hana_query_safe(
            f"SELECT TOP 10 STATENAME AS REGION, ROUND(SUM(NETVALUE)/10000000, 2) AS TOTAL_REVENUE "
            f"FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE >= '{ytd_start}' AND BILLINGDATE <= '{today}' "
            f"GROUP BY STATENAME ORDER BY SUM(NETVALUE) DESC"
        )

        # Top brands
        top_brands = self._run_hana_query_safe(
            f"SELECT TOP 10 BRANDCODE AS BRAND, ROUND(SUM(NETVALUE)/10000000, 2) AS TOTAL_REVENUE "
            f"FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE >= '{ytd_start}' AND BILLINGDATE <= '{today}' "
            f"GROUP BY BRANDCODE ORDER BY SUM(NETVALUE) DESC"
        )

        # Top product groups
        top_products = self._run_hana_query_safe(
            f"SELECT TOP 10 MAT_GRP_NAME AS PRODUCT_GROUP, ROUND(SUM(NETVALUE)/10000000, 2) AS TOTAL_REVENUE "
            f"FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE >= '{ytd_start}' AND BILLINGDATE <= '{today}' "
            f"GROUP BY MAT_GRP_NAME ORDER BY SUM(NETVALUE) DESC"
        )

        # Monthly trend (last 6 months) — SUBSTRING since BILLINGDATE is YYYYMMDD string
        monthly_trend = self._run_hana_query_safe(
            f"SELECT TOP 6 SUBSTRING(BILLINGDATE, 1, 6) AS MONTH, "
            f"ROUND(SUM(NETVALUE)/10000000, 2) AS REVENUE_CR "
            f"FROM sapabap1.ztab_salesv1 "
            f"WHERE BILLINGDATE >= '{six_months_ago}' AND BILLINGDATE <= '{today}' "
            f"GROUP BY SUBSTRING(BILLINGDATE, 1, 6) ORDER BY MONTH"
        )

        # Top partners
        top_partners = self._run_hana_query_safe(
            f"SELECT TOP 10 PARTNERNAME AS PARTNER, ROUND(SUM(NETVALUE)/10000000, 2) AS TOTAL_REVENUE "
            f"FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE >= '{mtd_start}' AND BILLINGDATE <= '{today}' "
            f"GROUP BY PARTNERCODE, PARTNERNAME ORDER BY SUM(NETVALUE) DESC"
        )

        # Last year YTD revenue — same calendar window one year back
        ly_ytd_start = f"{now.year - 1}0101"
        ly_today = f"{now.year - 1}{now.month:02d}{now.day:02d}"
        ly_totals = self._run_hana_query_safe(
            f"SELECT ROUND(SUM(NETVALUE)/10000000, 2) AS LY_REVENUE_CR "
            f"FROM sapabap1.ztab_salesv1 WHERE BILLINGDATE >= '{ly_ytd_start}' AND BILLINGDATE <= '{ly_today}'"
        )
        ly_revenue = float((ly_totals[0] if ly_totals else {}).get("LY_REVENUE_CR") or 0)

        best_state = top_states[0].get("REGION", "N/A") if top_states else "N/A"
        best_brand = top_brands[0].get("BRAND", "N/A") if top_brands else "N/A"
        mom_growth_str = "N/A"
        if len(monthly_trend) >= 2:
            curr = float(monthly_trend[-1].get("REVENUE_CR", 0))
            prev = float(monthly_trend[-2].get("REVENUE_CR", 0))
            if prev > 0:
                pct = round((curr - prev) / prev * 100, 1)
                mom_growth_str = f"{'+'if pct >= 0 else ''}{pct}%"
        yoy_growth_str = "N/A"
        if ly_revenue > 0:
            yoy_pct = round((ytd_revenue - ly_revenue) / ly_revenue * 100, 1)
            yoy_growth_str = f"{'+'if yoy_pct >= 0 else ''}{yoy_pct}%"
        best_product = top_products[0].get("PRODUCT_GROUP", "N/A") if top_products else "N/A"
        if self.ml_service and self.owner_key and monthly_trend:
            try:
                self.ml_service.train_from_sap_data(self.owner_key, monthly_trend, top_products, top_states)
            except Exception:
                pass

        def _fmt_month(ym):
            try:
                from datetime import datetime as _dt
                return _dt.strptime(str(ym), "%Y%m").strftime("%b %y")
            except Exception:
                return str(ym)

        trend_parts = [
            f"{_fmt_month(r.get('MONTH', ''))} ₹{r.get('REVENUE_CR', 0)}Cr"
            for r in monthly_trend
        ]

        spark_values = [float(r.get("REVENUE_CR", 0)) for r in monthly_trend[-6:]]
        _view_cards = {
            "branch-performance": [
                {"label": "YTD Revenue (Cr)", "value": f"₹{ytd_revenue:,.2f}", "tone": "teal", "icon": "bi-currency-rupee", "spark": spark_values, "desc": "Year to Date"},
                {"label": "MTD Revenue (Cr)", "value": f"₹{mtd_revenue:,.2f}", "tone": "blue", "icon": "bi-calendar2-month", "desc": "Month to Date"},
                {"label": "Top State", "value": best_state, "tone": "amber", "icon": "bi-geo-alt-fill", "desc": "Highest revenue state"},
                {"label": "Active States", "value": ytd_row.get("UNIQUE_STATES", 0), "tone": "green", "icon": "bi-diagram-3", "desc": "States with recorded sales"},
            ],
            "product-mix": [
                {"label": "YTD Revenue (Cr)", "value": f"₹{ytd_revenue:,.2f}", "tone": "teal", "icon": "bi-currency-rupee", "spark": spark_values, "desc": "Year to Date"},
                {"label": "Top Brand", "value": best_brand, "tone": "amber", "icon": "bi-tag-fill", "desc": "Best selling brand"},
                {"label": "Unique Brands", "value": ytd_row.get("UNIQUE_BRANDS", 0), "tone": "blue", "icon": "bi-boxes", "desc": "Total distinct brands sold"},
                {"label": "Product Groups", "value": len(top_products), "tone": "green", "icon": "bi-grid-3x3", "desc": "Active product categories"},
            ],
            "targets": [
                {"label": "MTD Revenue (Cr)", "value": f"₹{mtd_revenue:,.2f}", "tone": "teal", "icon": "bi-calendar2-month", "desc": "Month to Date"},
                {"label": "YTD Revenue (Cr)", "value": f"₹{ytd_revenue:,.2f}", "tone": "blue", "icon": "bi-currency-rupee", "spark": spark_values, "desc": "Year to Date"},
                {"label": "Top Partner", "value": top_partners[0].get("PARTNER", "N/A") if top_partners else "N/A", "tone": "amber", "icon": "bi-people-fill", "desc": "Best performing channel partner"},
                {"label": "Active Partners", "value": ytd_row.get("UNIQUE_PARTNERS", 0), "tone": "green", "icon": "bi-person-lines-fill", "desc": "Partners with transactions"},
            ],
        }
        overview_cards = _view_cards.get(view_name) or [
            {"label": "YTD Revenue (Cr)", "value": f"₹{ytd_revenue:,.2f}", "tone": "teal", "icon": "bi-currency-rupee", "spark": spark_values, "desc": "Year to Date"},
            {"label": "LY Revenue (Cr)", "value": f"₹{ly_revenue:,.2f}", "tone": "slate", "icon": "bi-calendar-check", "desc": "Last Year Revenue"},
            {"label": "YoY Growth", "value": yoy_growth_str, "tone": "green", "icon": "bi-graph-up-arrow", "desc": "Year over Year"},
            {"label": "MTD Revenue (Cr)", "value": f"₹{mtd_revenue:,.2f}", "tone": "blue", "icon": "bi-calendar2-month", "desc": "Month to Date"},
            {"label": "MoM Growth", "value": mom_growth_str, "tone": "amber", "icon": "bi-arrow-up-right", "desc": "Month over Month"},
        ]
        highlights = []
        if trend_parts:
            highlights = ["Monthly trend: " + " → ".join(trend_parts) + "."]

        if view_name == "branch-performance":
            state_rows = [{"State": r.get("REGION", ""), "Revenue (Cr)": r.get("TOTAL_REVENUE", 0)} for r in top_states]
            return {
                "overview_cards": overview_cards,
                "highlights": highlights,
                "warnings": [],
                "table": {"title": "State / Branch Performance (YTD — SAP Live)", "rows": state_rows},
                "workspace_actions": [{"label": "Refresh from SAP", "action": "refresh"}],
                "data_source": "sap_hana_live",
            }

        if view_name == "product-mix":
            brand_rows = [{"Segment": "Brand", "Name": r.get("BRAND", ""), "Revenue (Cr)": r.get("TOTAL_REVENUE", 0)} for r in top_brands]
            product_rows = [{"Segment": "Product Group", "Name": r.get("PRODUCT_GROUP", ""), "Revenue (Cr)": r.get("TOTAL_REVENUE", 0)} for r in top_products]
            return {
                "overview_cards": overview_cards,
                "highlights": highlights,
                "warnings": [],
                "table": {"title": "Brand & Product Mix (YTD — SAP Live)", "rows": brand_rows + product_rows},
                "workspace_actions": [{"label": "Refresh from SAP", "action": "refresh"}],
                "data_source": "sap_hana_live",
            }

        if view_name == "targets":
            partner_rows = [{"Partner": r.get("PARTNER", ""), "MTD Revenue (Cr)": r.get("TOTAL_REVENUE", 0)} for r in top_partners]
            return {
                "overview_cards": overview_cards,
                "highlights": highlights + ["Partner data shown as proxy — upload a target file to compare actuals."],
                "warnings": [],
                "table": {"title": "Top Partners MTD (SAP Live)", "rows": partner_rows},
                "workspace_actions": [{"label": "Refresh from SAP", "action": "refresh"}],
                "data_source": "sap_hana_live",
            }

        # Default summary view
        summary_rows = [
            {"metric": "Data Source", "value": "SAP HANA Live"},
            {"metric": "YTD Revenue", "value": f"₹{ytd_revenue:,.2f} Cr"},
            {"metric": "MTD Revenue", "value": f"₹{mtd_revenue:,.2f} Cr"},
            {"metric": "Unique States", "value": ytd_row.get("UNIQUE_STATES", 0)},
            {"metric": "Unique Brands", "value": ytd_row.get("UNIQUE_BRANDS", 0)},
            {"metric": "Unique Partners", "value": ytd_row.get("UNIQUE_PARTNERS", 0)},
        ]
        for i, row in enumerate(top_states[:5], 1):
            summary_rows.append({"metric": f"#{i} State", "value": f"{row.get('REGION')} — ₹{row.get('TOTAL_REVENUE')} Cr"})
        for i, row in enumerate(top_brands[:5], 1):
            summary_rows.append({"metric": f"#{i} Brand", "value": f"{row.get('BRAND')} — ₹{row.get('TOTAL_REVENUE')} Cr"})
        for r in monthly_trend:
            summary_rows.append({"metric": _fmt_month(r.get("MONTH", "")), "value": f"₹{r.get('REVENUE_CR', 0)} Cr"})

        return {
            "overview_cards": overview_cards,
            "highlights": highlights,
            "warnings": [] if total_rows else ["No SAP HANA data available for this period."],
            "table": {"title": "Sales Summary — SAP HANA Live", "rows": summary_rows},
            "workspace_actions": [{"label": "Refresh from SAP", "action": "refresh"}],
            "data_source": "sap_hana_live",
            "spotlight_cards": [
                {"eyebrow": "Top State", "title": top_states[0].get("REGION", "") if top_states else "N/A", "description": f"₹{top_states[0].get('TOTAL_REVENUE', 0)} Cr YTD", "badges": ["SAP Live"]},
                {"eyebrow": "Top Brand", "title": top_brands[0].get("BRAND", "") if top_brands else "N/A", "description": f"₹{top_brands[0].get('TOTAL_REVENUE', 0)} Cr YTD", "badges": ["SAP Live"]},
            ],
        }

    def _build_sales_state(self, view_name: str) -> dict:
        dataset_status = self.repo.get_dataset_status()
        # If no uploaded data, fall back to SAP HANA live data
        if not dataset_status.get("row_count"):
            sap_data = self._build_sap_sales_summary(view_name)
            if sap_data.get("table", {}).get("rows") or sap_data.get("overview_cards"):
                return sap_data
        health_report = self.repo.get_dataset_health_report()
        top_products = self.repo.get_top_products(limit=5)
        region_rows = self.repo.get_region_performance()
        warnings = list(health_report.get("warnings", []))
        strongest_region = region_rows[0] if region_rows else {}
        weakest_region = region_rows[-1] if len(region_rows) > 1 else strongest_region
        revenue_value = dataset_status.get("total_revenue", 0)
        overview_cards = [
            {"label": "Rows Loaded", "value": dataset_status.get("row_count", 0), "tone": "teal", "icon": "bi-database-fill", "desc": "Total records in dataset"},
            {"label": "Revenue", "value": revenue_value, "tone": "blue", "icon": "bi-currency-rupee", "desc": "Total recorded revenue"},
            {"label": "Top Product", "value": top_products[0]["product_name"] if top_products else "Not available", "tone": "amber", "icon": "bi-tag-fill", "desc": "Best performing SKU"},
            {"label": "Focus Region", "value": weakest_region.get("region") or "Not available", "tone": "slate", "icon": "bi-geo-alt", "desc": "Region needing attention"},
        ]

        if view_name == "branch-performance":
            rows = region_rows
            return {
                "overview_cards": overview_cards,
                "highlights": [
                    f"Strongest region right now: {strongest_region.get('region', 'Not available')}",
                    f"Region needing attention: {weakest_region.get('region', 'Not available')}",
                    "Branch and region performance is calculated directly from the active uploaded dataset.",
                ],
                "warnings": warnings,
                "table": {"title": "Branch / Region Performance", "rows": rows},
                "workspace_actions": [{"label": "Refresh region view", "action": "refresh"}],
            }

        if view_name == "targets":
            target_rows = self._read_branch_targets()
            actuals = {row["region"]: row["total_revenue"] for row in self.repo.get_region_performance()}
            rows = []
            for item in target_rows:
                actual_value = float(actuals.get(item["branch_name"], 0))
                target_value = float(item["target_value"] or 0)
                achievement_pct = round((actual_value / target_value) * 100, 2) if target_value else 0
                rows.append(
                    {
                        "branch_name": item["branch_name"],
                        "target_value": target_value,
                        "actual_value": actual_value,
                        "achievement_pct": achievement_pct,
                    }
                )
            return {
                "overview_cards": overview_cards,
                "highlights": [
                    "Target data is sourced from the bundled branch target workbook.",
                    f"Branches in target file: {len(rows)}",
                    "Use this view when you need target versus actual review, not a general sales summary.",
                ],
                "warnings": warnings if rows else warnings + ["Branch target file is not available or has no rows."],
                "table": {"title": "Target vs Actual", "rows": rows},
                "workspace_actions": [{"label": "Refresh target view", "action": "refresh"}],
            }

        if view_name == "product-mix":
            bottom_rows = self.repo.get_bottom_products(limit=5)
            rows = [{"segment": "Top Product", **row} for row in top_products] + [
                {"segment": "Bottom Product", **row} for row in bottom_rows
            ]
            return {
                "overview_cards": overview_cards,
                "highlights": [
                    f"Best product right now: {top_products[0]['product_name']}" if top_products else "Upload a dataset to identify leading products.",
                    f"Weakest product right now: {bottom_rows[0]['product_name']}" if bottom_rows else "Bottom-product analysis will appear when data is available.",
                    "Use this view to decide what to push harder and what to troubleshoot.",
                ],
                "warnings": warnings,
                "table": {"title": "Product Mix and Momentum", "rows": rows},
                "workspace_actions": [{"label": "Refresh product mix", "action": "refresh"}],
            }

        summary_rows = [
            {"metric": "Dataset", "value": dataset_status.get("dataset_name") or "Not uploaded"},
            {"metric": "Date Range", "value": dataset_status.get("date_range") or "N/A"},
            {"metric": "Revenue", "value": dataset_status.get("total_revenue", 0)},
            {"metric": "Attachments", "value": dataset_status.get("attachment_count", 0)},
        ]
        summary_rows.extend(
            {"metric": row["metric"], "value": row["value"], "status": row["status"]}
            for row in self.repo.get_dataset_health()[:5]
        )
        return {
            "overview_cards": overview_cards,
            "highlights": [
                f"Revenue loaded: {dataset_status.get('total_revenue', 0)} across {dataset_status.get('unique_regions', 0)} region(s).",
                f"Top product right now: {top_products[0]['product_name']}" if top_products else "Upload a dataset to unlock top-product analysis.",
                f"Strongest region: {strongest_region.get('region', 'Not available')}; review focus: {weakest_region.get('region', 'Not available')}.",
                f"Health warning count: {len(warnings)}" if warnings else "Dataset health checks are currently clean.",
            ],
            "warnings": warnings,
            "table": {"title": "Sales Summary", "rows": summary_rows},
            "workspace_actions": [{"label": "Refresh sales summary", "action": "refresh"}],
        }

    def _build_projects_state(self, view_name: str) -> dict:
        project_summary = self.project_tracker_service.get_workspace_summary()
        status = project_summary.get("status", {})
        warnings = [] if status.get("row_count") else ["Upload the use-case tracker to unlock project intelligence views."]
        overview_cards = project_summary.get("summary_cards", [])
        progress_rows = project_summary.get("progress_breakdown", [])
        top_departments = project_summary.get("top_departments", [])
        owner_rows = project_summary.get("owner_summary", [])
        spotlight_cards = [
            {
                "eyebrow": row.get("department", "Department"),
                "title": f"{row.get('total_hours_saved', 0)} hrs/month",
                "description": f"{row.get('use_case_count', 0)} active use case(s)",
                "meta": "Top ROI department",
                "badges": ["Projects", "ROI"],
            }
            for row in top_departments[:3]
        ]

        if view_name == "status":
            rows = self.repo.get_usecase_status_breakdown()
            rows.extend(self.repo.get_usecase_owner_summary()[:6])
            return {
                "overview_cards": overview_cards,
                "spotlight_cards": [
                    {
                        "eyebrow": "Owner Load",
                        "title": row.get("owner", "Unassigned"),
                        "description": f"{row.get('use_case_count', 0)} use case(s)",
                        "meta": f"{row.get('total_hours_saved', 0)} hrs/month saved",
                        "badges": ["Owner"],
                    }
                    for row in owner_rows[:4]
                ],
                "highlights": [
                    f"Completed use cases: {next((row['count'] for row in progress_rows if 'complete' in row['progress'].lower()), 0)}",
                    f"Still open or in follow-up: {max(int(status.get('row_count', 0) or 0) - next((row['count'] for row in progress_rows if 'complete' in row['progress'].lower()), 0), 0)}",
                    "Status view surfaces progress buckets and the people carrying the highest workload.",
                ],
                "warnings": warnings,
                "table": {"title": "Project Status Rollup", "rows": rows},
                "workspace_actions": [{"label": "Refresh project status", "action": "refresh"}],
            }

        if view_name == "roi":
            return {
                "overview_cards": overview_cards,
                "spotlight_cards": spotlight_cards,
                "highlights": [
                    f"Top ROI department: {project_summary.get('top_department', 'Not available')}",
                    f"Tracked hours saved per month: {sum(row.get('total_hours_saved', 0) for row in top_departments):.1f}",
                    "ROI view uses monthly hours saved from the uploaded tracker.",
                ],
                "warnings": warnings,
                "table": {"title": "ROI by Department", "rows": self.repo.get_usecase_roi_rollup()},
                "workspace_actions": [{"label": "Refresh ROI view", "action": "refresh"}],
            }

        if view_name == "reusable-engines":
            return {
                "overview_cards": overview_cards,
                "spotlight_cards": [
                    {
                        "eyebrow": "Reusable Engine",
                        "title": row.get("engine_family", "General Automation"),
                        "description": ", ".join(row.get("examples", [])[:2]) or "Reusable automation cluster",
                        "meta": f"{row.get('use_case_count', 0)} use case(s) | {row.get('monthly_hours_saved', 0)} hrs/month",
                        "badges": ["Reusable"],
                    }
                    for row in self.project_tracker_service.get_reusable_engine_candidates()[:4]
                ],
                "highlights": ["These engine candidates point to reusable platform building blocks."],
                "warnings": warnings,
                "table": {"title": "Reusable Engine Candidates", "rows": self.project_tracker_service.get_reusable_engine_candidates()},
                "workspace_actions": [{"label": "Refresh engine view", "action": "refresh"}],
            }

        tracker_rows = self.repo.list_usecases(limit=12)
        registry_rows = []
        if self.project_registry_service and self.owner_key:
            for p in self.project_registry_service.list_projects(self.owner_key):
                registry_rows.append({
                    "Use Case ID": p.get("project_id", ""),
                    "Name": p.get("project_name", ""),
                    "Department": p.get("department", ""),
                    "Assigned To": p.get("assigned_to", ""),
                    "Business Owner": p.get("assigned_by", ""),
                    "Status": p.get("status", ""),
                    "Priority": p.get("priority", ""),
                    "Frequency": p.get("trigger_frequency", ""),
                })
        table_rows = registry_rows if registry_rows else tracker_rows
        return {
            "overview_cards": overview_cards,
            "spotlight_cards": [
                {
                    "eyebrow": row.get("department", "Department"),
                    "title": row.get("use_case_name", "Use case"),
                    "description": row.get("description", ""),
                    "meta": f"{row.get('progress', 'Not started')} | {row.get('monthly_hours_saved', 0)} hrs/month",
                    "badges": [row.get("priority", "Normal"), row.get("progress", "Active")],
                }
                for row in tracker_rows[:4]
            ],
            "highlights": [
                f"Completed: {next((row['count'] for row in progress_rows if 'complete' in row['progress'].lower()), 0)} | Remaining: {max(int(status.get('row_count', 0) or 0) - next((row['count'] for row in progress_rows if 'complete' in row['progress'].lower()), 0), 0)}",
                f"Total registered use cases: {len(registry_rows)}",
                "Portfolio view brings together department spread, ROI, and reusable patterns.",
            ],
            "warnings": warnings,
            "table": {"title": "All AI Use Cases", "rows": table_rows},
            "workspace_actions": [{"label": "Refresh portfolio", "action": "refresh"}],
        }

    def _build_documents_state(self, view_name: str) -> dict:
        attachments = self.repo.list_attachments(limit=40)
        summary = self.repo.get_attachment_summary()
        warnings = [warning for attachment in attachments for warning in attachment.get("warnings", [])][:6]
        shortcut_cards = [
            {
                "eyebrow": "Library",
                "title": "Workspace Library",
                "description": "Open the full project file library.",
                "meta": "Includes uploads and reusable references",
                "badges": ["Library"],
                "link_url": "/workspace/documents/library",
                "link_label": "Open library",
            },
            {
                "eyebrow": "Previews",
                "title": "File Previews",
                "description": "Review generated previews without leaving the workspace.",
                "meta": "Helpful for PDF and document checks",
                "badges": ["Preview"],
                "link_url": "/workspace/documents/previews",
                "link_label": "Open previews",
            },
            {
                "eyebrow": "Sheets",
                "title": "Spreadsheet Compare",
                "description": "Compare the latest spreadsheets in one click.",
                "meta": "Uses the two most recent spreadsheet attachments",
                "badges": ["Compare"],
                "link_url": "/workspace/documents/spreadsheets",
                "link_label": "Open compare",
            },
            {
                "eyebrow": "Review",
                "title": "Review Queue",
                "description": "See OCR flags and spreadsheet warnings together.",
                "meta": "Best for cleanup and follow-up",
                "badges": ["Review"],
                "link_url": "/workspace/documents/review",
                "link_label": "Open review",
            },
        ]
        overview_cards = [
            {"label": "Attachments", "value": summary.get("total_attachments", 0), "tone": "teal"},
            {"label": "OCR Used", "value": summary.get("ocr_processed_count", 0), "tone": "blue"},
            {"label": "Document Types", "value": len(summary.get("by_document_type", {})), "tone": "amber"},
            {"label": "Latest Attachment", "value": summary.get("latest_attachment") or "None", "tone": "slate"},
        ]

        if view_name == "library":
            payload = self._build_files_state("library")
            payload["spotlight_cards"] = shortcut_cards
            payload["highlights"] = ["Library keeps files, references, and working assets together under one module."]
            return payload

        if view_name == "previews":
            payload = self._build_files_state("previews")
            payload["spotlight_cards"] = shortcut_cards
            payload["highlights"] = ["Previews gives you a fast look inside uploaded files without leaving this module."]
            return payload

        if view_name == "extract":
            rows = [
                {
                    "file_name": item["file_name"],
                    "document_type": item["document_type"],
                    "extraction_method": item["extraction_method"],
                    "table_count": item["table_count"],
                    "preview": item["preview"][:160],
                }
                for item in attachments
            ]
            return {
                "overview_cards": overview_cards,
                "spotlight_cards": shortcut_cards,
                "highlights": ["Extraction view shows what text and table signal is already available."],
                "warnings": warnings,
                "table": {"title": "Extraction Status", "rows": rows},
                "workspace_actions": [{"label": "Refresh extraction view", "action": "refresh"}],
            }

        if view_name == "spreadsheets":
            spreadsheet_payload = self._build_excel_state("compare")
            compare_rows = spreadsheet_payload.get("table", {}).get("rows", [])
            validation_rows = self.repo.get_dataset_health()[:8]
            rows = compare_rows or validation_rows
            return {
                "overview_cards": spreadsheet_payload.get("overview_cards", overview_cards),
                "spotlight_cards": shortcut_cards,
                "highlights": [
                    "Spreadsheets combines recent comparison and validation in the same module.",
                    "Use this view when Excel work should stay with the rest of the project files.",
                ],
                "warnings": spreadsheet_payload.get("warnings", []),
                "table": {"title": "Spreadsheet Workspace", "rows": rows},
                "workspace_actions": [{"label": "Refresh spreadsheets", "action": "refresh"}],
            }

        if view_name == "review":
            rows = [
                {
                    "source": "Document",
                    "item": item["file_name"],
                    "detail": " | ".join(item.get("warnings", [])) or "OCR review",
                    "flag": "OCR" if item.get("ocr_used") else "Warning",
                }
                for item in attachments
                if item.get("warnings") or item.get("ocr_used")
            ]
            rows.extend(
                {
                    "source": "Spreadsheet",
                    "item": "Dataset health",
                    "detail": warning,
                    "flag": "Validation",
                }
                for warning in (self.repo.get_dataset_health_report().get("warnings", [])[:8])
            )
            return {
                "overview_cards": overview_cards,
                "spotlight_cards": shortcut_cards,
                "highlights": ["Review brings document warnings, OCR flags, and spreadsheet issues into one queue."],
                "warnings": warnings,
                "table": {"title": "Review Queue", "rows": rows},
                "workspace_actions": [{"label": "Refresh review", "action": "refresh"}],
            }

        rows = [
            {
                "file_name": item["file_name"],
                "category": item["category"],
                "document_type": item["document_type"],
                "attached_at": item["attached_at"],
                "ingested_to_sales": item["ingested_to_sales"],
            }
            for item in attachments
        ]
        return {
            "overview_cards": overview_cards,
            "spotlight_cards": shortcut_cards,
            "highlights": ["Inbox is the document landing zone for all workspace uploads."],
            "warnings": warnings,
            "table": {"title": "Document Inbox", "rows": rows},
            "workspace_actions": [{"label": "Refresh inbox", "action": "refresh"}],
        }

    def _build_files_state(self, view_name: str) -> dict:
        attachments = self.repo.list_attachments(limit=60)
        runs = self.tool_runner_service.list_runs(limit=20)
        overview_cards = [
            {"label": "Project Files", "value": len(attachments), "tone": "teal"},
            {"label": "Generated Outputs", "value": len([run for run in runs if run.get("output_file_path")]), "tone": "blue"},
            {"label": "File Types", "value": len({item.get("category") for item in attachments if item.get("category")}), "tone": "amber"},
            {"label": "Recent Runs", "value": len(runs), "tone": "slate"},
        ]

        if view_name == "previews":
            rows = [
                {
                    "file_name": item.get("file_name"),
                    "category": item.get("category"),
                    "document_type": item.get("document_type"),
                    "preview": (item.get("preview") or "")[:160],
                }
                for item in attachments
            ]
            return {
                "overview_cards": overview_cards,
                "highlights": ["Previews help users inspect uploaded content before running deeper analysis."],
                "warnings": [],
                "table": {"title": "Project File Previews", "rows": rows},
                "workspace_actions": [{"label": "Refresh file previews", "action": "refresh"}],
            }

        if view_name == "outputs":
            rows = [
                {
                    "tool_name": run.get("tool_name"),
                    "status": run.get("run_status"),
                    "artifact_path": run.get("output_file_path"),
                    "finished_at": run.get("finished_at"),
                }
                for run in runs
                if run.get("output_file_path")
            ]
            return {
                "overview_cards": overview_cards,
                "highlights": ["Outputs keeps every generated file visible inside the active project."],
                "warnings": [] if rows else ["No generated outputs are stored for this project yet."],
                "artifacts": [row.get("artifact_path") for row in rows if row.get("artifact_path")],
                "table": {"title": "Project Outputs", "rows": rows},
                "workspace_actions": [{"label": "Refresh outputs", "action": "refresh"}],
            }

        _ICONS = {
            "spreadsheet": "📊", "pdf": "📄", "presentation": "📑",
            "image": "🖼", "word": "📝", "text": "📃",
        }

        def _fmt_date(iso):
            if not iso:
                return ""
            try:
                from datetime import datetime
                return datetime.fromisoformat(str(iso)).strftime("%d %b %Y, %H:%M")
            except Exception:
                return str(iso)[:16]

        rows = [
            {
                "type": _ICONS.get(item.get("category", ""), "📁"),
                "file_name": item.get("file_name"),
                "category": (item.get("category") or "").title(),
                "document_type": item.get("document_type") or "",
                "rows_loaded": item.get("row_count") or "",
                "uploaded": _fmt_date(item.get("attached_at")),
            }
            for item in attachments
        ]
        return {
            "overview_cards": overview_cards,
            "highlights": [f"{len(rows)} file(s) in this project."],
            "warnings": [] if rows else ["No files have been uploaded into this project yet."],
            "table": {"title": "Project File Library", "rows": rows},
            "workspace_actions": [{"label": "Refresh files", "action": "refresh"}],
        }

    def _recent_spreadsheets(self) -> list[dict]:
        return [item for item in self.repo.list_attachments(limit=20) if item.get("category") == "spreadsheet" and item.get("file_path")]

    def _build_excel_compare_rows(self) -> list[dict]:
        spreadsheets = self._recent_spreadsheets()[:2]
        if len(spreadsheets) < 2:
            return []

        rows = []
        loaded = []
        for item in spreadsheets:
            path = item["file_path"]
            if path.lower().endswith(".csv"):
                dataframe = pd.read_csv(path)
            else:
                dataframe = pd.read_excel(path)
            loaded.append((item, dataframe))

        first_item, first_df = loaded[0]
        second_item, second_df = loaded[1]
        first_columns = set(str(column) for column in first_df.columns)
        second_columns = set(str(column) for column in second_df.columns)
        rows.append(
            {
                "comparison": "Row Count",
                first_item["file_name"]: len(first_df),
                second_item["file_name"]: len(second_df),
                "delta": len(first_df) - len(second_df),
            }
        )
        rows.append(
            {
                "comparison": "Common Columns",
                first_item["file_name"]: len(first_columns),
                second_item["file_name"]: len(second_columns),
                "delta": len(first_columns.intersection(second_columns)),
            }
        )
        rows.append(
            {
                "comparison": "First-Only Columns",
                first_item["file_name"]: ", ".join(sorted(first_columns - second_columns)[:10]) or "None",
                second_item["file_name"]: "",
                "delta": len(first_columns - second_columns),
            }
        )
        rows.append(
            {
                "comparison": "Second-Only Columns",
                first_item["file_name"]: "",
                second_item["file_name"]: ", ".join(sorted(second_columns - first_columns)[:10]) or "None",
                "delta": len(second_columns - first_columns),
            }
        )
        return rows

    def _build_excel_state(self, view_name: str) -> dict:
        spreadsheets = self._recent_spreadsheets()
        health_report = self.repo.get_dataset_health_report()
        overview_cards = [
            {"label": "Spreadsheet Files", "value": len(spreadsheets), "tone": "teal"},
            {"label": "Health Score", "value": health_report.get("health_score", 0), "tone": "blue"},
            {"label": "Warnings", "value": len(health_report.get("warnings", [])), "tone": "amber"},
            {"label": "Rows Loaded", "value": self.repo.get_dataset_status().get("row_count", 0), "tone": "slate"},
        ]
        warnings = list(health_report.get("warnings", []))

        if view_name == "mapping":
            mapping_path = os.path.join(self.static_root, "column_mapping.xlsx")
            mapping_rows = []
            if os.path.exists(mapping_path):
                mapping_rows = pd.read_excel(mapping_path).head(25).fillna("").to_dict(orient="records")
            return {
                "overview_cards": overview_cards,
                "highlights": ["Mapping readiness starts with the current column mapping reference sheet."],
                "warnings": warnings,
                "table": {"title": "Column Mapping Reference", "rows": mapping_rows},
                "workspace_actions": [{"label": "Refresh mapping", "action": "refresh"}],
            }

        if view_name == "validate":
            rows = self.repo.get_dataset_health()
            return {
                "overview_cards": overview_cards,
                "highlights": ["Validation view mirrors ingestion health checks on the active dataset."],
                "warnings": warnings,
                "table": {"title": "Spreadsheet Validation", "rows": rows},
                "workspace_actions": [{"label": "Run validation", "action": "validate_current"}],
            }

        if view_name == "exceptions":
            rows = [
                {"warning": warning}
                for warning in warnings
            ]
            if not rows:
                rows = [{"warning": "No spreadsheet exceptions are active right now."}]
            return {
                "overview_cards": overview_cards,
                "highlights": ["Exception view keeps validation issues visible after upload."],
                "warnings": warnings,
                "table": {"title": "Spreadsheet Exceptions", "rows": rows},
                "workspace_actions": [{"label": "Refresh exceptions", "action": "refresh"}],
            }

        compare_rows = self._build_excel_compare_rows()
        extra_warning = [] if compare_rows else ["Attach at least two spreadsheet files to compare them here."]
        return {
            "overview_cards": overview_cards,
            "highlights": ["Compare view uses the latest two spreadsheet attachments in this workspace."],
            "warnings": warnings + extra_warning,
            "table": {"title": "Spreadsheet Comparison", "rows": compare_rows},
            "workspace_actions": [{"label": "Compare recent spreadsheets", "action": "compare_recent"}],
        }

    def _build_tools_state(self, view_name: str) -> dict:
        catalog = self.tool_runner_service.list_catalog()
        runs = self.tool_runner_service.list_runs(limit=20)
        cleaned_catalog = [self._tool_catalog_row(item) for item in catalog]
        overview_cards = [
            {"label": "Python Tools", "value": len(cleaned_catalog), "tone": "teal"},
            {"label": "Runs Logged", "value": len(runs), "tone": "blue"},
            {"label": "Failed Runs", "value": len([run for run in runs if run.get("run_status") == "failed"]), "tone": "amber"},
            {"label": "Latest Artifact", "value": runs[0].get("output_file_path") if runs else "None", "tone": "slate"},
        ]
        spotlight_cards = [
            {
                "eyebrow": row.get("category", "Python Tool"),
                "title": row.get("tool_name", "Tool"),
                "description": row.get("summary", row.get("description", "")),
                "meta": f"Used by: {row.get('used_by', 'Project users')}",
                "badges": [row.get("execution_type", "python"), row.get("module_name", "tools")],
                "link_url": row.get("download_url"),
                "link_label": "Download",
            }
            for row in cleaned_catalog[:6]
        ]

        if view_name == "run":
            return {
                "overview_cards": overview_cards,
                "spotlight_cards": spotlight_cards,
                "highlights": [
                    "Tools are managed outside Apex, so this workspace stays focused on the shared catalog and run results.",
                    "Use GitHub or the registered automation pipeline when a tool definition needs to change.",
                ],
                "warnings": [],
                "table": {"title": "Tool Catalog for Execution", "rows": cleaned_catalog},
                "workspace_actions": [],
            }

        if view_name == "runs":
            return {
                "overview_cards": overview_cards,
                "spotlight_cards": spotlight_cards[:3],
                "highlights": ["Runs view shows execution history across the curated tool set."],
                "warnings": [],
                "table": {"title": "Tool Run History", "rows": runs},
                "workspace_actions": [{"label": "Refresh runs", "action": "refresh"}],
            }

        if view_name == "logs":
            latest_run = runs[0] if runs else {}
            rows = []
            if latest_run:
                rows = [
                    {"field": "Run ID", "value": latest_run.get("run_id")},
                    {"field": "Tool", "value": latest_run.get("tool_name")},
                    {"field": "Status", "value": latest_run.get("run_status")},
                    {"field": "Stdout", "value": latest_run.get("stdout_text") or "None"},
                    {"field": "Stderr", "value": latest_run.get("stderr_text") or "None"},
                    {"field": "Artifact", "value": latest_run.get("output_file_path") or "None"},
                ]
            return {
                "overview_cards": overview_cards,
                "spotlight_cards": spotlight_cards[:2],
                "highlights": ["Logs view keeps stdout, stderr, and artifact paths visible after each run."],
                "warnings": [],
                "artifacts": [latest_run.get("output_file_path")] if latest_run and latest_run.get("output_file_path") else [],
                "table": {"title": "Latest Tool Log", "rows": rows},
                "workspace_actions": [{"label": "Refresh logs", "action": "refresh"}],
            }

        return {
            "overview_cards": overview_cards,
            "spotlight_cards": spotlight_cards,
            "highlights": [
                "Catalog is the read-only view of curated tools already available to this project.",
                "Tool source stays managed outside this workspace, while Apex keeps the metadata and recent activity visible.",
            ],
            "warnings": [],
            "table": {"title": "Curated Tool Catalog", "rows": cleaned_catalog},
            "workspace_actions": [],
        }

    def _build_powerbi_state(self, view_name: str) -> dict:
        connected_reports = self.repo.list_powerbi_reports()
        query_runs = self.repo.list_powerbi_query_runs(limit=20)
        exports = self.repo.list_powerbi_exports(limit=20)
        available_reports = self._available_powerbi_reports()
        preview_cards = [
            {
                "eyebrow": "Connected" if any(
                    connected.get("report_id") == report.get("report_id") or connected.get("dataset_id") == report.get("dataset_id")
                    for connected in connected_reports
                ) else "Available",
                "title": report.get("report_name") or "Power BI Report",
                "description": report.get("workspace_name") or "Workspace",
                "meta": f"Dataset: {report.get('dataset_id') or 'Not available'}",
                "badges": ["Power BI", "Preview"],
                "link_url": report.get("embed_url"),
                "link_label": "Open report",
            }
            for report in (connected_reports or available_reports)[:6]
        ]
        overview_cards = [
            {"label": "Connected Reports", "value": len(connected_reports), "tone": "teal"},
            {"label": "Available Reports", "value": len(available_reports), "tone": "blue"},
            {"label": "Exports", "value": len(exports), "tone": "amber"},
            {"label": "Status", "value": "Connected" if connected_reports else "Ready", "tone": "slate"},
        ]

        if view_name == "datasets":
            rows = query_runs if query_runs else [
                {
                    "dataset_id": item.get("dataset_id"),
                    "status": "connected",
                    "dax_query": "",
                    "row_count": 0,
                    "created_at": item.get("connected_at"),
                }
                for item in connected_reports
            ]
            return {
                "overview_cards": overview_cards,
                "spotlight_cards": preview_cards[:3],
                "highlights": ["Datasets view keeps fetched dataset IDs and recent controlled query runs visible."],
                "warnings": [] if rows else ["No Power BI datasets or query runs are stored for this project yet."],
                "table": {"title": "Power BI Datasets and Query Runs", "rows": rows},
                "workspace_actions": [{"label": "Refresh Power BI datasets", "action": "refresh"}],
            }

        if view_name == "exports":
            return {
                "overview_cards": overview_cards,
                "spotlight_cards": preview_cards[:3],
                "highlights": ["Exports view stores project-linked report snapshots and downstream presentation files."],
                "warnings": [] if exports else ["No Power BI exports are available for this project yet."],
                "artifacts": [item.get("artifact_path") for item in exports if item.get("artifact_path")],
                "table": {"title": "Power BI Exports", "rows": exports},
                "workspace_actions": [{"label": "Refresh Power BI exports", "action": "refresh"}],
            }

        return {
            "overview_cards": overview_cards,
            "spotlight_cards": preview_cards,
            "highlights": [
                "Connected reports are fetched into this project view so the same sources are available every time you reopen it.",
                "Use the cards to open a report directly when an embed URL is available.",
            ],
            "warnings": [] if (connected_reports or available_reports) else ["No Power BI reports are linked or available in this project yet."],
            "table": {"title": "Connected Power BI Reports", "rows": connected_reports or available_reports},
            "workspace_actions": [{"label": "Refresh Power BI reports", "action": "refresh"}],
        }

    def _build_sap_reports_state(self, view_name: str) -> dict:
        if not self.sap_api_service:
            return {
                "overview_cards": [
                    {"label": "SAP Reports", "value": 0, "tone": "teal"},
                    {"label": "Status", "value": "Unavailable", "tone": "amber"},
                ],
                "highlights": ["The SAP report service is not configured in this environment yet."],
                "warnings": ["SAP report execution is not available because the service was not initialized."],
                "table": {"title": "SAP Report Output", "rows": []},
                "workspace_actions": [],
            }

        report = self.sap_api_service.get_report(view_name)
        if not report:
            return {
                "overview_cards": [
                    {"label": "SAP Reports", "value": len(self.sap_api_service.list_reports()), "tone": "teal"},
                    {"label": "Status", "value": "Unknown report", "tone": "amber"},
                ],
                "highlights": ["The requested SAP report tab is not available."],
                "warnings": [f"Unknown SAP report view: {view_name}"],
                "table": {"title": "SAP Report Output", "rows": []},
                "workspace_actions": [],
            }

        last_run = self.repo.get_business_memory(f"sap_report:{view_name}", default={}) or {}
        rows = last_run.get("rows") or []
        overview_cards = [
            {"label": "Report", "value": report.label, "tone": "teal"},
            {"label": "Rows Returned", "value": last_run.get("row_count", 0), "tone": "blue"},
            {"label": "Last Fetch", "value": last_run.get("fetched_at") or "Not run yet", "tone": "amber"},
        ]

        default_url, default_parameters = self.sap_api_service.build_request_url(view_name)
        warnings = list(last_run.get("warnings") or [])
        if not rows:
            warnings = warnings or ["Set the parameters and click Run to fetch live data from SAP."]

        return {
            "overview_cards": overview_cards,
            "highlights": [],
            "warnings": warnings,
            "row_notice": last_run.get("row_notice"),
            "table": {"title": last_run.get("title") or report.label, "rows": rows},
            "workspace_actions": [],
            "sap_report": report.to_dict(resolved_defaults=dict(default_parameters)),
            "sap_last_run": {
                "request_url": last_run.get("request_url") or default_url,
                "parameters": last_run.get("parameters") or default_parameters,
                "fetched_at": last_run.get("fetched_at"),
            },
        }

    def _tool_catalog_row(self, tool_meta: dict) -> dict:
        dependencies = tool_meta.get("dependencies") or {}
        summary = dependencies.get("summary") or tool_meta.get("description") or ""
        uploaded_path = dependencies.get("uploaded_path") or tool_meta.get("entrypoint") or ""
        download_url = f"/tools/download/{tool_meta.get('tool_name')}" if uploaded_path and os.path.exists(uploaded_path) else ""
        return {
            "tool_name": tool_meta.get("tool_name"),
            "summary": summary,
            "used_by": dependencies.get("used_by") or "Project users",
            "category": tool_meta.get("category") or "automation",
            "module_name": tool_meta.get("module_name") or "tools",
            "execution_type": tool_meta.get("execution_type") or "python_function",
            "source_file": uploaded_path,
            "download_url": download_url,
            "primary_output": dependencies.get("primary_output") or "Tool output",
            "version": tool_meta.get("version") or "1.0.0",
        }

    def _available_powerbi_reports(self) -> list[dict]:
        cached = self.repo.get_business_memory("powerbi_available_reports", default={}) or {}
        if cached.get("reports"):
            return cached.get("reports") or []

        if not self.powerbi_service:
            return []

        try:
            payload = self.powerbi_service.list_available_reports()
            reports = payload.get("reports") or []
            self.repo.set_business_memory("powerbi_available_reports", {"reports": reports})
            return reports
        except Exception:
            return []
