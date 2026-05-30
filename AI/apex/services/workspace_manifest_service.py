from models.workspace_manifest import ModuleManifest, ModuleViewManifest


class WorkspaceManifestService:
    def __init__(self):
        self._manifests = {
            "sales": ModuleManifest(
                name="sales",
                label="Sales",
                description="Revenue, branch, target, and product mix analysis.",
                icon="bi-graph-up-arrow",
                default_view="summary",
                local_chat_prompt="Ask about revenue movement, branch performance, targets, or product mix.",
                home_summary="Track sales and data insights from one workspace.",
                views=(
                    ModuleViewManifest(
                        name="summary",
                        label="Summary",
                        path="/workspace/sales/summary",
                        description="High-level sales picture for the active workspace.",
                        prompts=(
                            "Give me a clean sales summary for this month",
                            "Check dataset health",
                            "Which products are driving revenue right now?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="branch-performance",
                        label="Branch Performance",
                        path="/workspace/sales/branch-performance",
                        description="Compare branch and region performance side by side.",
                        prompts=(
                            "Which branch is underperforming and what is dragging it down?",
                            "Compare north vs south performance this month",
                            "Which region should we review first this week?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="targets",
                        label="Targets",
                        path="/workspace/sales/targets",
                        description="Compare targets against current sales progress.",
                        prompts=(
                            "Show target vs actual for this dataset",
                            "Which branches are missing target by the widest gap?",
                            "Summarize target attainment in one view",
                        ),
                    ),
                    ModuleViewManifest(
                        name="product-mix",
                        label="Product Mix",
                        path="/workspace/sales/product-mix",
                        description="See top products, weak products, and category balance.",
                        prompts=(
                            "Show the top 5 products by revenue this month",
                            "Which products are declining and need attention?",
                            "Give me a simple product mix summary",
                        ),
                    ),
                ),
            ),
            "projects": ModuleManifest(
                name="projects",
                label="Projects",
                description="Use-case tracker intelligence, status, ROI, and reuse opportunities.",
                icon="bi-kanban",
                default_view="portfolio",
                local_chat_prompt="Ask about use-case status, ROI, OCR candidates, or reusable engines.",
                home_summary="Turn the use-case sheet into a live delivery and ROI workspace.",
                views=(
                    ModuleViewManifest(
                        name="portfolio",
                        label="Portfolio",
                        path="/workspace/projects/portfolio",
                        description="Cross-portfolio overview of all tracked use cases.",
                        prompts=(
                            "Summarize the current Apex project status",
                            "Which use cases need OCR and document AI?",
                            "Show the highest-priority automation opportunities",
                        ),
                    ),
                    ModuleViewManifest(
                        name="status",
                        label="Status",
                        path="/workspace/projects/status",
                        description="Progress buckets, owners, and current execution focus.",
                        prompts=(
                            "What has already been completed?",
                            "What is pending before the next demo?",
                            "Which owners have the most active work?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="roi",
                        label="ROI",
                        path="/workspace/projects/roi",
                        description="Time-saved and productivity rollups by department and owner.",
                        prompts=(
                            "Which departments save the most time?",
                            "Which team is getting the highest time savings?",
                            "Give me a leadership-ready ROI summary",
                        ),
                    ),
                    ModuleViewManifest(
                        name="reusable-engines",
                        label="Reusable Engines",
                        path="/workspace/projects/reusable-engines",
                        description="Identify patterns that can become platform engines.",
                        prompts=(
                            "Which completed use cases can become reusable tools?",
                            "Which use cases can be grouped into one engine?",
                            "Show the best reusable automation patterns",
                        ),
                    ),
                ),
            ),
            "documents": ModuleManifest(
                name="documents",
                label="Files & Docs",
                description="Attachments, previews, spreadsheets, and review work in one place.",
                icon="bi-folder2-open",
                status="hidden",
                default_view="inbox",
                local_chat_prompt="Ask about uploaded files, spreadsheets, extraction readiness, OCR usage, or document exceptions.",
                home_summary="Keep documents, general files, and spreadsheets together in one guided workspace.",
                views=(
                    ModuleViewManifest(
                        name="inbox",
                        label="Inbox",
                        path="/workspace/documents/inbox",
                        description="Recent attachments and document categories in this workspace.",
                        prompts=(
                            "Show the attached files in this workspace",
                            "What landed in the workspace most recently?",
                            "Summarize the current document inbox",
                        ),
                    ),
                    ModuleViewManifest(
                        name="library",
                        label="Library",
                        path="/workspace/documents/library",
                        description="Browse the file library for this project.",
                        prompts=(
                            "Show all files in this project",
                            "What are the latest uploads in this project?",
                            "List the project file library",
                        ),
                    ),
                    ModuleViewManifest(
                        name="previews",
                        label="Previews",
                        path="/workspace/documents/previews",
                        description="Quick previews for files, PDFs, and documents.",
                        prompts=(
                            "Show file previews for this project",
                            "Which files have previews ready?",
                            "Summarize the uploaded file previews",
                        ),
                    ),
                    ModuleViewManifest(
                        name="extract",
                        label="Extract",
                        path="/workspace/documents/extract",
                        description="Preview extracted text, tables, and classification results.",
                        prompts=(
                            "Which files have extracted text and tables?",
                            "Which documents already have tables extracted?",
                            "Show extraction readiness by file",
                        ),
                    ),
                    ModuleViewManifest(
                        name="spreadsheets",
                        label="Spreadsheets",
                        path="/workspace/documents/spreadsheets",
                        description="Compare and validate the active spreadsheet files.",
                        prompts=(
                            "Compare the latest two spreadsheets in this workspace",
                            "Validate the active spreadsheet",
                            "Show spreadsheet exceptions and warnings",
                        ),
                    ),
                    ModuleViewManifest(
                        name="review",
                        label="Review",
                        path="/workspace/documents/review",
                        description="Warnings, OCR flags, and spreadsheet issues that need attention.",
                        prompts=(
                            "Show document exceptions in this workspace",
                            "What should be reviewed first in documents?",
                            "List files with warnings and OCR usage",
                        ),
                    ),
                ),
            ),
            "files": ModuleManifest(
                name="files",
                label="Files",
                description="Project file library, previews, and generated outputs.",
                icon="bi-folder",
                default_view="library",
                status="hidden",
                local_chat_prompt="Ask about uploaded files, reusable outputs, previews, or what changed in this project.",
                home_summary="Keep every uploaded file and generated output visible inside the active project.",
                views=(
                    ModuleViewManifest(
                        name="library",
                        label="Library",
                        path="/workspace/files/library",
                        description="All files stored in the active project.",
                        prompts=(
                            "Show all files in this project",
                            "What are the latest uploads in this project?",
                            "List the project file library",
                        ),
                    ),
                    ModuleViewManifest(
                        name="previews",
                        label="Previews",
                        path="/workspace/files/previews",
                        description="Quick previews for spreadsheets, PDFs, and documents.",
                        prompts=(
                            "Show file previews for this project",
                            "Which files have previews ready?",
                            "Summarize the uploaded file previews",
                        ),
                    ),
                    ModuleViewManifest(
                        name="outputs",
                        label="Outputs",
                        path="/workspace/files/outputs",
                        description="Generated tool outputs, exports, and saved artifacts.",
                        prompts=(
                            "Show project outputs and artifacts",
                            "Which files were generated by tools?",
                            "List saved outputs for this project",
                        ),
                    ),
                ),
            ),
            "excel": ModuleManifest(
                name="excel",
                label="Excel",
                description="Spreadsheet comparison, mapping, validation, and exception analysis.",
                icon="bi-file-earmark-spreadsheet",
                default_view="compare",
                status="hidden",
                local_chat_prompt="Ask about spreadsheet validation, recent comparisons, mapping gaps, or exceptions.",
                home_summary="Treat spreadsheet work as a guided flow instead of one-off file handling.",
                views=(
                    ModuleViewManifest(
                        name="compare",
                        label="Compare",
                        path="/workspace/excel/compare",
                        description="Compare the most recent spreadsheet attachments.",
                        prompts=(
                            "Compare the latest two spreadsheets in this workspace",
                            "Which columns do these two files not share?",
                            "Show me the biggest spreadsheet differences",
                        ),
                    ),
                    ModuleViewManifest(
                        name="mapping",
                        label="Mapping",
                        path="/workspace/excel/mapping",
                        description="Review column coverage and mapping readiness.",
                        prompts=(
                            "Show mapping readiness for the active spreadsheet",
                            "Which mappings are missing for the active spreadsheet?",
                            "Summarize column coverage for this file",
                        ),
                    ),
                    ModuleViewManifest(
                        name="validate",
                        label="Validate",
                        path="/workspace/excel/validate",
                        description="Run validation and health checks on the active dataset.",
                        prompts=(
                            "Validate the active spreadsheet",
                            "What are the main validation issues in this dataset?",
                            "Give me a spreadsheet health summary",
                        ),
                    ),
                    ModuleViewManifest(
                        name="exceptions",
                        label="Exceptions",
                        path="/workspace/excel/exceptions",
                        description="Surface warnings and exception rows from ingestion.",
                        prompts=(
                            "Show spreadsheet exceptions and warnings",
                            "Which warnings should be fixed before processing?",
                            "List the exception issues in simple language",
                        ),
                    ),
                ),
            ),
            "tools": ModuleManifest(
                name="tools",
                label="Tools",
                description="Curated internal tools, recent runs, and saved outputs.",
                icon="bi-cpu",
                status="hidden",
                default_view="catalog",
                local_chat_prompt="Ask about available tools, recent runs, or saved outputs.",
                home_summary="Browse the tool catalog and recent runs without managing code inside Apex.",
                views=(
                    ModuleViewManifest(
                        name="catalog",
                        label="Catalog",
                        path="/workspace/tools/catalog",
                        description="Curated tools already registered for this project.",
                        prompts=(
                            "Show the registered tools in this workspace",
                            "Which tool is best for a workspace snapshot?",
                            "Summarize what each tool can do",
                        ),
                    ),
                    ModuleViewManifest(
                        name="runs",
                        label="Runs",
                        path="/workspace/tools/runs",
                        description="Recent execution history across curated tools.",
                        prompts=(
                            "Show recent tool runs",
                            "Which tool runs failed most recently?",
                            "Summarize the latest tool activity",
                        ),
                    ),
                ),
            ),
            "powerbi": ModuleManifest(
                name="powerbi",
                label="Power BI",
                description="Fetched Power BI reports, connected datasets, and saved snapshots.",
                icon="bi-bar-chart",
                status="hidden",
                default_view="connected-reports",
                local_chat_prompt="Ask about fetched Power BI reports, datasets, weak branches, or report summaries.",
                home_summary="Fetch project-linked Power BI sources and browse them inside Apex without manual setup forms.",
                views=(
                    ModuleViewManifest(
                        name="connected-reports",
                        label="Connected Reports",
                        path="/workspace/powerbi/connected-reports",
                        description="Reports already linked to the active project.",
                        prompts=(
                            "Show the Power BI reports linked to this project",
                            "Which Power BI report is connected for branch analysis?",
                            "Summarize the connected report sources",
                        ),
                    ),
                    ModuleViewManifest(
                        name="datasets",
                        label="Datasets",
                        path="/workspace/powerbi/datasets",
                        description="Connected datasets and recent controlled DAX queries.",
                        prompts=(
                            "Show the connected Power BI datasets",
                            "What are the recent Power BI query runs?",
                            "Which dataset should I use for branch analysis?",
                        ),
                    ),
                ),
            ),
            "sap_reports": ModuleManifest(
                name="sap_reports",
                label="SAP Reports",
                description="Direct RP Tech SAP API report runners with editable parameters and tabular output.",
                icon="bi-diagram-3",
                default_view="ageing_branch",
                local_chat_prompt="Ask about SAP report filters, report purpose, or how to adjust the current API parameters.",
                home_summary="Run the provided SAP report APIs & view the result inside Apex.",
                views=(
                    ModuleViewManifest(
                        name="ageing_branch",
                        label="Ageing Branch",
                        path="/workspace/sap_reports/ageing_branch",
                        description="Branch ageing API with date, brand, material, company, and RMA parameters.",
                        prompts=(
                            "Which filter should I change for the branch ageing report?",
                            "Explain the current branch ageing parameters",
                            "What does the inrma filter control in this report?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="ageing_vendor",
                        label="Ageing Vendor",
                        path="/workspace/sap_reports/ageing_vendor",
                        description="Vendor ageing report for company, brand, date, material, and RMA filters.",
                        prompts=(
                            "Explain the vendor ageing filter set",
                            "Should I widen the vendor ageing date range?",
                            "What does this vendor ageing report return?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="ageing_vendor_lpd",
                        label="Ageing Vendor LPD",
                        path="/workspace/sap_reports/ageing_vendor_lpd",
                        description="Vendor ageing LPD variant with the blank RMA filter preserved.",
                        prompts=(
                            "Explain the LPD ageing variant",
                            "Which parameters differ from vendor ageing?",
                            "How should I use the blank inrma filter here?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="exim_order_transit",
                        label="EXIM Order Transit",
                        path="/workspace/sap_reports/exim_order_transit",
                        description="EXIM order and transit report by date, brand, and company.",
                        prompts=(
                            "Explain the EXIM order transit parameters",
                            "Which brands are selected in this EXIM report?",
                            "How do I change the EXIM date filter?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="exim_transit_report",
                        label="EXIM Transit",
                        path="/workspace/sap_reports/exim_transit_report",
                        description="EXIM transit report using company and precise date parameters.",
                        prompts=(
                            "Explain the EXIM transit parameters",
                            "How should I change the EXIM transit date range?",
                            "What company filter is applied here?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="transit",
                        label="Transit",
                        path="/workspace/sap_reports/transit",
                        description="Transit report with SAP client, date, brand, material, company, and RMA fields.",
                        prompts=(
                            "Explain the transit report parameters",
                            "Which fields are mandatory in the transit report?",
                            "How should I filter transit by brand?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="zva05",
                        label="ZVA05",
                        path="/workspace/sap_reports/zva05",
                        description="Open order report with company, distribution channel, division, and open-order filters.",
                        prompts=(
                            "Explain the ZVA05 filters",
                            "Which distribution channels are active here?",
                            "How should I adjust the open order filter?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="rebate",
                        label="Rebate",
                        path="/workspace/sap_reports/rebate",
                        description="Rebate report with plant, brand, billing dates, and optional material filters.",
                        prompts=(
                            "Explain the rebate report parameters",
                            "How do I change the rebate billing date range?",
                            "What plant is selected in the rebate API?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="stock",
                        label="Stock",
                        path="/workspace/sap_reports/stock",
                        description="Stock report using date, brand, company, zero-stock, RMA, and INS flags.",
                        prompts=(
                            "Explain the stock report parameters",
                            "What do zerostk and ins mean here?",
                            "How do I switch the stock brand filter?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="sales_brandwise",
                        label="Sales Brandwise",
                        path="/workspace/sap_reports/sales_brandwise",
                        description="Brandwise sales report based on date range, brand, company, and no-CN/DN flag.",
                        prompts=(
                            "Explain the brandwise sales parameters",
                            "How do I change the sales brand filter?",
                            "What does nocndn mean in this report?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="sales_plantwise",
                        label="Sales Plantwise",
                        path="/workspace/sap_reports/sales_plantwise",
                        description="Plantwise sales report using period, plant, company, and no-CN/DN filters.",
                        prompts=(
                            "Explain the plantwise sales parameters",
                            "How do I change the plant or period filter?",
                            "What period syntax is expected here?",
                        ),
                    ),
                    ModuleViewManifest(
                        name="zme3l",
                        label="ZME3L",
                        path="/workspace/sap_reports/zme3l",
                        description="ZME3L report with date, plant, and document type parameters.",
                        prompts=(
                            "Explain the ZME3L parameters",
                            "How do I change the plant in ZME3L?",
                            "What document type is being requested here?",
                        ),
                    ),
                ),
            ),
        }

    def list_manifests(self, enabled_modules: tuple[str, ...] | list[str] | None = None) -> list[ModuleManifest]:
        enabled_set = set(enabled_modules or self._manifests.keys())
        return [
            manifest
            for key, manifest in self._manifests.items()
            if key in enabled_set and manifest.status != "hidden"
        ]

    def get_manifest(self, module_name: str) -> ModuleManifest | None:
        return self._manifests.get(module_name)
