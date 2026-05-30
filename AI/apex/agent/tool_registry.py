from agent.permissions import ToolPermissionContext
from models.tool_definition import ToolDefinition


class ToolRegistry:
    def __init__(self, sales_tools, workspace_tools=None, ml_tools=None):
        self.sales_tools = sales_tools
        self.workspace_tools = workspace_tools
        self.ml_tools = ml_tools
        self.tools = {}
        self.register(
            ToolDefinition(
                name="getTopProducts",
                display_name="Top Products",
                description="Get top-selling products by revenue and quantity.",
                module="sales",
                category="sales.product",
                handler=self.sales_tools.get_top_products,
                priority=10,
                supports_follow_up=True,
                allowed_arguments=("limit", "start_date", "end_date", "region"),
            )
        )
        self.register(
            ToolDefinition(
                name="getBottomProducts",
                display_name="Bottom Products",
                description="Get the weakest products by revenue for a selected period or region.",
                module="sales",
                category="sales.product",
                handler=self.sales_tools.get_bottom_products,
                priority=15,
                supports_follow_up=True,
                allowed_arguments=("limit", "start_date", "end_date", "region"),
            )
        )
        self.register(
            ToolDefinition(
                name="getDecliningProducts",
                display_name="Declining Products",
                description="Find products with declining month-over-month revenue.",
                module="sales",
                category="sales.trends",
                handler=self.sales_tools.get_declining_products,
                priority=20,
                allowed_arguments=("limit", "start_date", "end_date"),
            )
        )
        self.register(
            ToolDefinition(
                name="getRegionPerformance",
                display_name="Region Performance",
                description="Compare performance across regions.",
                module="sales",
                category="sales.region",
                handler=self.sales_tools.get_region_performance,
                priority=30,
                supports_follow_up=True,
                allowed_arguments=("start_date", "end_date", "product_name", "regions"),
            )
        )
        self.register(
            ToolDefinition(
                name="getSalesSummary",
                display_name="Sales Summary",
                description="Summarize sales coverage, total revenue, and date span.",
                module="sales",
                category="sales.kpi",
                handler=self.sales_tools.get_sales_summary,
                priority=40,
            )
        )
        if self.workspace_tools:
            self.register(
                ToolDefinition(
                    name="getDatasetHealth",
                    display_name="Dataset Health",
                    description="Check data completeness, coverage, and zero-value rows in the uploaded sales dataset.",
                    module="sales",
                    category="sales.dataset",
                    handler=self.workspace_tools.get_dataset_health,
                    priority=25,
                )
            )
            self.register(
                ToolDefinition(
                    name="getProjectStatus",
                    display_name="Project Status",
                    description="Summarize implemented work, in-progress items, and next steps for the Apex rollout.",
                    module="projects",
                    category="projects.status",
                    handler=self.workspace_tools.get_project_status,
                    priority=10,
                )
            )
            self.register(
                ToolDefinition(
                    name="getProjectPortfolio",
                    display_name="Project Portfolio",
                    description="Show the uploaded project tracker portfolio and the highest-value use cases.",
                    module="projects",
                    category="projects.portfolio",
                    handler=self.workspace_tools.get_project_portfolio,
                    priority=12,
                )
            )
            self.register(
                ToolDefinition(
                    name="getProjectROISummary",
                    display_name="Project ROI Summary",
                    description="Roll up monthly hours saved by department from the use-case tracker.",
                    module="projects",
                    category="projects.roi",
                    handler=self.workspace_tools.get_project_roi_summary,
                    priority=14,
                )
            )
            self.register(
                ToolDefinition(
                    name="getProjectOCRNeeded",
                    display_name="Project OCR Needed",
                    description="List tracked use cases that are likely to need OCR or scanned-document handling.",
                    module="projects",
                    category="projects.ocr",
                    handler=self.workspace_tools.get_project_ocr_needed,
                    priority=16,
                )
            )
            self.register(
                ToolDefinition(
                    name="getReusableEngines",
                    display_name="Reusable Engines",
                    description="Suggest reusable platform engines based on repeated use-case patterns.",
                    module="projects",
                    category="projects.reuse",
                    handler=self.workspace_tools.get_reusable_engines,
                    priority=18,
                )
            )
            self.register(
                ToolDefinition(
                    name="getAttachmentSummary",
                    display_name="Attachment Summary",
                    description="List recent workspace attachments and their categories.",
                    module="documents",
                    category="documents.attachments",
                    handler=self.workspace_tools.get_attachment_summary,
                    priority=10,
                )
            )
            self.register(
                ToolDefinition(
                    name="getWorkspaceStatus",
                    display_name="Workspace Status",
                    description="Show the active workspace, dataset state, attachment count, and last assistant action.",
                    module="documents",
                    category="workspace.status",
                    handler=self.workspace_tools.getWorkspaceStatus,
                    priority=20,
                )
            )
            self.register(
                ToolDefinition(
                    name="getDocumentExceptions",
                    display_name="Document Exceptions",
                    description="Show attachment warnings, OCR-heavy files, and extraction review items.",
                    module="documents",
                    category="documents.exceptions",
                    handler=self.workspace_tools.get_document_exceptions,
                    priority=25,
                )
            )
            self.register(
                ToolDefinition(
                    name="listProjectFiles",
                    display_name="Project Files",
                    description="List files stored in the active project.",
                    module="files",
                    category="files.library",
                    handler=self.workspace_tools.list_project_files,
                    priority=10,
                )
            )
            self.register(
                ToolDefinition(
                    name="listProjectOutputs",
                    display_name="Project Outputs",
                    description="List generated outputs and artifacts stored in the active project.",
                    module="files",
                    category="files.outputs",
                    handler=self.workspace_tools.list_project_outputs,
                    priority=20,
                )
            )
            self.register(
                ToolDefinition(
                    name="compareRecentSpreadsheets",
                    display_name="Compare Recent Spreadsheets",
                    description="Compare the latest two spreadsheet attachments in the workspace.",
                    module="excel",
                    category="excel.compare",
                    handler=self.workspace_tools.compare_recent_spreadsheets,
                    priority=10,
                )
            )
            self.register(
                ToolDefinition(
                    name="getExcelValidation",
                    display_name="Excel Validation",
                    description="Show validation and health checks for the active spreadsheet dataset.",
                    module="excel",
                    category="excel.validate",
                    handler=self.workspace_tools.get_excel_validation,
                    priority=20,
                )
            )
            self.register(
                ToolDefinition(
                    name="getExcelExceptions",
                    display_name="Excel Exceptions",
                    description="Show the active spreadsheet warnings and exception summary.",
                    module="excel",
                    category="excel.exceptions",
                    handler=self.workspace_tools.get_excel_exceptions,
                    priority=30,
                )
            )
            self.register(
                ToolDefinition(
                    name="listWorkspaceTools",
                    display_name="Workspace Tool Catalog",
                    description="List curated Python tools registered for this workspace.",
                    module="tools",
                    category="tools.catalog",
                    handler=self.workspace_tools.list_workspace_tools,
                    priority=10,
                )
            )
            self.register(
                ToolDefinition(
                    name="listToolRuns",
                    display_name="Tool Run History",
                    description="Show recent curated tool runs, including status and artifacts.",
                    module="tools",
                    category="tools.runs",
                    handler=self.workspace_tools.list_tool_runs,
                    priority=20,
                )
            )
            self.register(
                ToolDefinition(
                    name="listPowerBIReports",
                    display_name="Power BI Reports",
                    description="List Power BI reports connected to the active project.",
                    module="powerbi",
                    category="powerbi.reports",
                    handler=self.workspace_tools.list_powerbi_reports,
                    priority=10,
                )
            )
            self.register(
                ToolDefinition(
                    name="listPowerBIQueryRuns",
                    display_name="Power BI Query Runs",
                    description="Show recent controlled Power BI dataset query runs for the active project.",
                    module="powerbi",
                    category="powerbi.queries",
                    handler=self.workspace_tools.list_powerbi_query_runs,
                    priority=20,
                )
            )
        if self.ml_tools:
            self.register(
                ToolDefinition(
                    name="forecastRevenue",
                    display_name="Revenue Forecast",
                    description="Forecast total revenue for the next N months using machine learning. Supports product/region filters.",
                    module="sales",
                    category="sales.ml",
                    handler=self.ml_tools.forecast_revenue,
                    priority=5,
                    allowed_arguments=("periods", "product", "region"),
                )
            )
            self.register(
                ToolDefinition(
                    name="predictDemand",
                    display_name="Demand Prediction",
                    description="Predict next-month revenue and quantity for a specific product and region.",
                    module="sales",
                    category="sales.ml",
                    handler=self.ml_tools.predict_demand,
                    priority=6,
                    allowed_arguments=("product", "region", "target_month"),
                )
            )
            self.register(
                ToolDefinition(
                    name="detectAnomalies",
                    display_name="Regional Anomaly Detection",
                    description="Detect regions with abnormal revenue vs their own historical baseline using Z-score analysis.",
                    module="sales",
                    category="sales.ml",
                    handler=self.ml_tools.detect_anomalies,
                    priority=7,
                )
            )
            self.register(
                ToolDefinition(
                    name="segmentProducts",
                    display_name="Product Lifecycle Segments",
                    description="Classify products into lifecycle segments: star, growing, stable, or declining.",
                    module="sales",
                    category="sales.ml",
                    handler=self.ml_tools.segment_products,
                    priority=8,
                )
            )
            self.register(
                ToolDefinition(
                    name="getMLInsights",
                    display_name="Predictive Analytics Brief",
                    description="Combined AI insights: revenue forecast, product segments, and regional anomalies.",
                    module="sales",
                    category="sales.ml",
                    handler=self.ml_tools.get_ml_insights,
                    priority=9,
                )
            )
            self.register(
                ToolDefinition(
                    name="trainModels",
                    display_name="Train ML Models",
                    description="Retrain all machine learning models on the current sales dataset.",
                    module="sales",
                    category="sales.ml",
                    handler=self.ml_tools.train_models,
                    priority=50,
                )
            )
            self.register(
                ToolDefinition(
                    name="getModelStatus",
                    display_name="ML Model Status",
                    description="Show which ML models are trained, when they were trained, and on how many rows.",
                    module="sales",
                    category="sales.ml",
                    handler=self.ml_tools.get_model_status,
                    priority=51,
                )
            )

    def register(self, tool_definition: ToolDefinition):
        self.tools[tool_definition.name] = tool_definition

    def get_tool(self, name: str):
        return self.tools.get(name)

    def get_available_tools(
        self,
        role: str | None = None,
        enabled_modules: list[str] | tuple[str, ...] | None = None,
        permission_context: ToolPermissionContext | None = None,
        module: str | None = None,
    ):
        if permission_context is None:
            permission_context = ToolPermissionContext(
                role=role,
                enabled_modules=tuple(enabled_modules or []),
            )

        available = []
        for tool_definition in self.tools.values():
            if module and tool_definition.module != module:
                continue
            if permission_context.allows(tool_definition):
                available.append(tool_definition)
        return sorted(available, key=lambda tool: (tool.priority, tool.name))

    def list_tools(
        self,
        module: str | None = None,
        permission_context: ToolPermissionContext | None = None,
    ):
        return [
            tool_definition.to_public_dict()
            for tool_definition in self.get_available_tools(
                permission_context=permission_context,
                module=module,
            )
        ]
