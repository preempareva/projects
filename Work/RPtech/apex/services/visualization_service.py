from models.schemas import VisualizationPayload


class VisualizationService:
    BAR_PALETTE = [
        "#0f766e",
        "#1d4ed8",
        "#b45309",
        "#047857",
        "#7c3aed",
        "#be123c",
    ]

    def build(self, tool_name: str, data, arguments: dict | None = None, parsed_context=None) -> VisualizationPayload:
        arguments = arguments or {}

        if tool_name == "getTopProducts":
            return self._build_top_products(data, arguments, parsed_context)

        if tool_name == "getBottomProducts":
            return self._build_bottom_products(data, arguments, parsed_context)

        if tool_name == "getRegionPerformance":
            return self._build_region_performance(data, arguments, parsed_context)

        if tool_name == "getDecliningProducts":
            return self._build_declining_products(data, arguments, parsed_context)

        if tool_name == "getSalesSummary":
            return self._build_sales_summary(data)

        if tool_name == "getDatasetHealth":
            return self._build_dataset_health(data)

        if tool_name == "getProjectStatus":
            return self._build_project_status()

        if tool_name in {"getAttachmentSummary", "getWorkspaceStatus"}:
            return self._build_attachment_summary(tool_name)

        return VisualizationPayload(
            visualization_type=None,
            title="Sales insight",
            recommendation="Review the returned rows directly for the next action.",
            confidence="Derived from the loaded sales dataset.",
            explanation="No specialized visualization mapping exists for this tool yet.",
        )

    def _build_top_products(self, data, arguments: dict, parsed_context) -> VisualizationPayload:
        period_suffix = self._period_suffix(parsed_context)
        region_suffix = f" in {arguments['region'].replace('-', ' ').title()}" if arguments.get("region") else ""
        title = f"Top Products by Revenue{region_suffix}{period_suffix}"
        labels = [row["product_name"] for row in data]
        revenue = [row["total_revenue"] for row in data]
        top_product = data[0]["product_name"] if data else "the leading product"

        return VisualizationPayload(
            visualization_type="bar",
            title=title,
            chart_config=self._horizontal_bar_config(labels, revenue, "Revenue"),
            recommendation=f"Double down on {top_product} while validating margin and stock cover before pushing additional demand.",
            confidence="High confidence: aggregated revenue was computed directly from the loaded sales rows.",
            explanation="This view groups sales by product and ranks them by total revenue.",
        )

    def _build_bottom_products(self, data, arguments: dict, parsed_context) -> VisualizationPayload:
        period_suffix = self._period_suffix(parsed_context)
        region_suffix = f" in {arguments['region'].replace('-', ' ').title()}" if arguments.get("region") else ""
        title = f"Lowest Revenue Products{region_suffix}{period_suffix}"
        labels = [row["product_name"] for row in data]
        revenue = [row["total_revenue"] for row in data]
        focus_product = data[0]["product_name"] if data else "the weakest product"

        return VisualizationPayload(
            visualization_type="bar",
            title=title,
            chart_config=self._horizontal_bar_config(labels, revenue, "Revenue"),
            recommendation=f"Review {focus_product} first to understand whether the issue is mix, coverage, or stock availability.",
            confidence="High confidence: the ranking is based on aggregated revenue totals from the uploaded sales rows.",
            explanation="This view groups sales by product and surfaces the lowest revenue performers.",
        )

    def _build_region_performance(self, data, arguments: dict, parsed_context) -> VisualizationPayload:
        period_suffix = self._period_suffix(parsed_context)
        title = f"Region Performance by Revenue{period_suffix}"
        labels = [row["region"] for row in data]
        revenue = [row["total_revenue"] for row in data]

        if data:
            leader = data[0]["region"]
            laggard = data[-1]["region"]
            recommendation = f"Protect momentum in {leader} and review pricing, coverage, or channel execution in {laggard}."
        else:
            recommendation = "Expand the date range or remove comparison filters to surface regional trends."

        explanation = "This view aggregates quantity and revenue at the region level for the selected period."
        if arguments.get("regions"):
            explanation = "This view compares only the requested regions using aggregated revenue."

        return VisualizationPayload(
            visualization_type="bar",
            title=title,
            chart_config=self._horizontal_bar_config(labels, revenue, "Revenue"),
            recommendation=recommendation,
            confidence="High confidence: the comparison is based on grouped regional totals from the dataset.",
            explanation=explanation,
        )

    def _build_declining_products(self, data, arguments: dict, parsed_context) -> VisualizationPayload:
        period_suffix = self._period_suffix(parsed_context)
        title = f"Products with the Sharpest Revenue Drop{period_suffix}"

        if data:
            recommendation = (
                f"Investigate {data[0]['product_name']} first because it shows the steepest month-over-month revenue decline."
            )
        else:
            recommendation = "Load a longer monthly history so the assistant can compare revenue across months."

        return VisualizationPayload(
            visualization_type="table",
            title=title,
            chart_config=None,
            recommendation=recommendation,
            confidence="Medium to high confidence: the drop is computed from month-over-month revenue deltas.",
            explanation="This view compares each product's monthly revenue against the previous month and surfaces the largest declines.",
        )

    def _build_sales_summary(self, data) -> VisualizationPayload:
        return VisualizationPayload(
            visualization_type="metric_grid",
            title="Sales Dataset Summary",
            chart_config=None,
            recommendation="Use this snapshot to confirm data readiness before drilling into products or regional performance.",
            confidence="High confidence: the summary comes directly from the loaded dataset.",
            explanation="This view reports the dataset footprint, coverage, and total revenue.",
        )

    def _build_dataset_health(self, data) -> VisualizationPayload:
        return VisualizationPayload(
            visualization_type="table",
            title="Dataset Health",
            chart_config=None,
            recommendation="Fix any rows marked for review before relying on the assistant for sharper comparisons.",
            confidence="High confidence: these checks are computed directly from the uploaded sales dataset.",
            explanation="This view summarizes coverage, empty fields, and zero-value rows that can affect business answers.",
        )

    def _build_project_status(self) -> VisualizationPayload:
        return VisualizationPayload(
            visualization_type="table",
            title="Project Status",
            chart_config=None,
            recommendation="Use this status view to align demos and the next delivery batch around the most visible unfinished work.",
            confidence="Program-level context prepared for the active client workspace.",
            explanation="This view groups completed work, in-progress items, and the next planned moves.",
        )

    def _build_attachment_summary(self, tool_name: str) -> VisualizationPayload:
        title = "Workspace Attachments" if tool_name == "getAttachmentSummary" else "Workspace Status"
        explanation = "This view shows the current file inventory in the workspace." if tool_name == "getAttachmentSummary" else "This view summarizes the active workspace state."
        return VisualizationPayload(
            visualization_type="table",
            title=title,
            chart_config=None,
            recommendation="Keep the right source files attached so follow-up requests stay grounded in the same workspace context.",
            confidence="Workspace metadata is read directly from the assistant storage layer.",
            explanation=explanation,
        )

    def _horizontal_bar_config(self, labels: list[str], values: list[float], label: str) -> dict:
        colors = [self.BAR_PALETTE[index % len(self.BAR_PALETTE)] for index in range(len(labels))]
        return {
            "type": "bar",
            "data": {
                "labels": labels,
                "datasets": [
                    {
                        "label": label,
                        "data": values,
                        "backgroundColor": colors,
                        "borderRadius": 8,
                    }
                ],
            },
            "options": {
                "indexAxis": "y",
                "responsive": True,
                "maintainAspectRatio": False,
                "plugins": {
                    "legend": {"display": False},
                },
                "scales": {
                    "x": {"beginAtZero": True},
                },
            },
        }

    def _period_suffix(self, parsed_context) -> str:
        if not parsed_context or not parsed_context.period_label:
            return ""
        return f" for {parsed_context.period_label}"
