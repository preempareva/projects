import json

from agent.input_parser import InputParser
from agent.module_router import ModuleRouter
from agent.permissions import ToolPermissionContext
from agent.planner import PlannerLite
from agent.deterministic_router import DeterministicRouter
from agent.prompts import SUMMARIZATION_PROMPT, TOOL_SELECTION_PROMPT
from models.schemas import ChatResponse, ToolCall
from services.visualization_service import VisualizationService


class SalesAssistantOrchestrator:
    HEALTH_KEYWORDS = ("dataset health", "data quality", "coverage", "missing", "quality")
    MEMORY_KEYWORDS = ("same", "that", "show more", "show again", "compare with", "what about")

    def __init__(
        self,
        tool_registry,
        llm_service,
        sales_repository,
        input_parser=None,
        module_router=None,
        visualization_service=None,
        planner=None,
        deterministic_router=None,
        tool_result_cache=None,
        tenant_id: str = "",
    ):
        self.tool_registry = tool_registry
        self.llm_service = llm_service
        self.sales_repository = sales_repository
        self.input_parser = input_parser or InputParser()
        self.module_router = module_router or ModuleRouter()
        self.visualization_service = visualization_service or VisualizationService()
        self.planner = planner or PlannerLite()
        self.deterministic_router = deterministic_router or DeterministicRouter()
        self._cache = tool_result_cache
        self._tenant_id = tenant_id

    def _fallback_tool_selection(self, user_input: str, parsed_context, available_tool_names: set[str], module_name: str) -> ToolCall:
        text = (user_input or "").lower()

        if module_name == "projects" and "getProjectStatus" in available_tool_names:
            if any(keyword in text for keyword in ("roi", "hours saved", "productivity")) and "getProjectROISummary" in available_tool_names:
                return ToolCall(tool_name="getProjectROISummary", arguments={}, module="projects")
            if any(keyword in text for keyword in ("ocr", "scan", "scanned", "pdf")) and "getProjectOCRNeeded" in available_tool_names:
                return ToolCall(tool_name="getProjectOCRNeeded", arguments={}, module="projects")
            if any(keyword in text for keyword in ("reusable", "engine", "reuse")) and "getReusableEngines" in available_tool_names:
                return ToolCall(tool_name="getReusableEngines", arguments={}, module="projects")
            if any(keyword in text for keyword in ("portfolio", "use case", "tracker")) and "getProjectPortfolio" in available_tool_names:
                return ToolCall(tool_name="getProjectPortfolio", arguments={}, module="projects")
            return ToolCall(tool_name="getProjectStatus", arguments={}, module="projects")

        if module_name == "documents":
            if any(keyword in text for keyword in ("exception", "warning", "ocr")) and "getDocumentExceptions" in available_tool_names:
                return ToolCall(tool_name="getDocumentExceptions", arguments={}, module="documents")
            if any(keyword in text for keyword in ("workspace", "status", "active dataset")) and "getWorkspaceStatus" in available_tool_names:
                return ToolCall(tool_name="getWorkspaceStatus", arguments={}, module="documents")
            if "getAttachmentSummary" in available_tool_names:
                return ToolCall(tool_name="getAttachmentSummary", arguments={}, module="documents")

        if module_name == "files":
            if any(keyword in text for keyword in ("output", "artifact", "generated", "result")) and "listProjectOutputs" in available_tool_names:
                return ToolCall(tool_name="listProjectOutputs", arguments={}, module="files")
            if "listProjectFiles" in available_tool_names:
                return ToolCall(tool_name="listProjectFiles", arguments={}, module="files")

        if module_name == "excel":
            if any(keyword in text for keyword in ("compare", "difference", "match")) and "compareRecentSpreadsheets" in available_tool_names:
                return ToolCall(tool_name="compareRecentSpreadsheets", arguments={}, module="excel")
            if any(keyword in text for keyword in ("exception", "warning")) and "getExcelExceptions" in available_tool_names:
                return ToolCall(tool_name="getExcelExceptions", arguments={}, module="excel")
            if "getExcelValidation" in available_tool_names:
                return ToolCall(tool_name="getExcelValidation", arguments={}, module="excel")

        if module_name == "tools":
            if any(keyword in text for keyword in ("run", "history", "log")) and "listToolRuns" in available_tool_names:
                return ToolCall(tool_name="listToolRuns", arguments={}, module="tools")
            if "listWorkspaceTools" in available_tool_names:
                return ToolCall(tool_name="listWorkspaceTools", arguments={}, module="tools")

        if module_name == "powerbi":
            if any(keyword in text for keyword in ("query", "dataset", "dax")) and "listPowerBIQueryRuns" in available_tool_names:
                return ToolCall(tool_name="listPowerBIQueryRuns", arguments={}, module="powerbi")
            if "listPowerBIReports" in available_tool_names:
                return ToolCall(tool_name="listPowerBIReports", arguments={}, module="powerbi")

        if any(keyword in text for keyword in self.HEALTH_KEYWORDS) and "getDatasetHealth" in available_tool_names:
            return ToolCall(tool_name="getDatasetHealth", arguments={}, module="sales")

        if parsed_context.intent_hint and parsed_context.intent_hint in available_tool_names:
            return ToolCall(
                tool_name=parsed_context.intent_hint,
                arguments=parsed_context.to_tool_arguments(parsed_context.intent_hint),
                module=module_name,
            )

        if any(keyword in text for keyword in ["summary", "overview", "snapshot", "health"]) and "getSalesSummary" in available_tool_names:
            return ToolCall(tool_name="getSalesSummary", arguments={}, module=module_name)

        if any(keyword in text for keyword in ["declining", "falling", "drop", "downward", "losing momentum"]) and "getDecliningProducts" in available_tool_names:
            return ToolCall(tool_name="getDecliningProducts", arguments={"limit": parsed_context.limit or 5}, module=module_name)

        if any(keyword in text for keyword in ["weakest", "bottom", "lowest", "lagging"]) and "getBottomProducts" in available_tool_names:
            arguments = {"limit": parsed_context.limit or 5}
            arguments.update(parsed_context.to_tool_arguments("getTopProducts"))
            return ToolCall(tool_name="getBottomProducts", arguments=arguments, module=module_name)

        if any(keyword in text for keyword in ["region", "regional", "area", "zone", "state", "branch"]) and "getRegionPerformance" in available_tool_names:
            return ToolCall(tool_name="getRegionPerformance", arguments=parsed_context.to_tool_arguments("getRegionPerformance"), module=module_name)

        default_tool = "getTopProducts" if "getTopProducts" in available_tool_names else next(iter(available_tool_names), None)
        default_arguments = {"limit": parsed_context.limit or 5}
        default_arguments.update(parsed_context.to_tool_arguments("getTopProducts"))
        return ToolCall(tool_name=default_tool, arguments=default_arguments if default_tool == "getTopProducts" else {}, module=module_name)

    def _build_tool_selection_prompt(self, user_input: str, parsed_context, available_tools: list) -> str:
        tool_lines = [
            f"- {tool.name}: {tool.description}. Allowed arguments: {', '.join(tool.allowed_arguments) or 'none'}"
            for tool in available_tools
        ]
        return TOOL_SELECTION_PROMPT.format(
            user_input=user_input,
            available_tools="\n".join(tool_lines),
            parsed_context=json.dumps(parsed_context.to_dict(), indent=2),
        )

    def _coerce_arguments(self, tool_name: str, arguments: dict, allowed_arguments: tuple[str, ...]) -> dict:
        cleaned = {key: value for key, value in arguments.items() if key in allowed_arguments}

        if "limit" in cleaned:
            try:
                cleaned["limit"] = min(max(int(cleaned["limit"]), 1), 25)
            except (TypeError, ValueError):
                cleaned["limit"] = 5

        if tool_name == "getRegionPerformance" and "regions" in cleaned and isinstance(cleaned["regions"], str):
            cleaned["regions"] = [cleaned["regions"]]

        return cleaned

    def _load_previous_tool_call(self, user_input: str, module_name: str):
        lowered = (user_input or "").lower().strip()
        previous = self.sales_repository.get_business_memory("last_tool_call", default={}) or {}
        if not previous:
            return None, None
        if previous.get("module") != module_name:
            return None, None
        if not any(keyword in lowered for keyword in self.MEMORY_KEYWORDS):
            return None, None
        return (
            ToolCall(
                tool_name=previous.get("tool_name"),
                arguments=previous.get("arguments") or {},
                module=previous.get("module") or module_name,
            ),
            "memory",
        )

    def select_tool(self, user_input: str, parsed_context, available_tools: list, module_name: str):
        remembered_call, memory_source = self._load_previous_tool_call(user_input, module_name)
        if remembered_call and remembered_call.tool_name in {tool.name for tool in available_tools}:
            return remembered_call, memory_source

        available_tool_names = {tool.name for tool in available_tools}

        # Fast deterministic path — no LLM call needed for common queries
        det_call = self.deterministic_router.route(user_input, available_tool_names, module_name)
        if det_call:
            return det_call, "deterministic"

        prompt = self._build_tool_selection_prompt(user_input, parsed_context, available_tools)

        try:
            result = self.llm_service.generate_json(prompt)
            tool_name = result.get("tool_name")
            if tool_name not in available_tool_names:
                fallback = self._fallback_tool_selection(user_input, parsed_context, available_tool_names, module_name)
                return fallback, "fallback"

            return ToolCall(
                tool_name=tool_name,
                arguments=result.get("arguments") or {},
                module=module_name,
            ), "llm"
        except Exception:
            fallback = self._fallback_tool_selection(user_input, parsed_context, available_tool_names, module_name)
            return fallback, "fallback"

    def _merge_arguments(self, tool_name: str, tool_meta, selected_arguments: dict, parsed_context) -> dict:
        merged = self._coerce_arguments(tool_name, selected_arguments, tool_meta.allowed_arguments)
        parsed_args = parsed_context.to_tool_arguments(tool_name)
        if tool_meta.allowed_arguments:
            parsed_args = {k: v for k, v in parsed_args.items() if k in tool_meta.allowed_arguments}
        else:
            parsed_args = {}
        merged.update(parsed_args)

        if tool_name in {"getTopProducts", "getBottomProducts", "getDecliningProducts"} and "limit" not in merged:
            merged["limit"] = 5

        return merged

    def _build_no_data_answer(self, tool_name: str, parsed_context, module_name: str) -> str:
        if module_name == "projects":
            return "Project tracker data is not available yet for this workspace."
        if module_name == "documents":
            return "No attachments are available in this workspace yet."
        if module_name == "files":
            return "No project files or outputs are available in this workspace yet."
        if module_name == "excel":
            return "No spreadsheet comparison or validation data is available yet for this workspace."
        if module_name == "tools":
            return "No curated tool data is available yet for this workspace."
        if module_name == "powerbi":
            return "No Power BI reports, datasets, or exports are linked to this project yet."

        scope_parts = []
        if parsed_context.region:
            scope_parts.append(parsed_context.region.replace("-", " ").title())
        if parsed_context.period_label:
            scope_parts.append(parsed_context.period_label)

        scope_text = f" for {' and '.join(scope_parts)}" if scope_parts else ""

        if tool_name == "getDecliningProducts":
            return f"I couldn't find enough month-over-month sales history{scope_text} to identify declining products."
        if tool_name == "getDatasetHealth":
            return "No uploaded sales dataset is available yet, so there is no dataset health view to show."

        return f"No matching result was found{scope_text}. Try widening the period or removing a filter."

    def _currency(self, value) -> str:
        try:
            return f"{float(value):,.0f}"
        except (TypeError, ValueError):
            return "0"

    def _fallback_answer(self, tool_name: str, data) -> str:
        if tool_name == "getTopProducts" and data:
            lead = data[0]
            return f"{lead['product_name']} is the top product in the returned set at {self._currency(lead['total_revenue'])} revenue."

        if tool_name == "getBottomProducts" and data:
            laggard = data[0]
            return f"{laggard['product_name']} is the weakest product in the returned set at {self._currency(laggard['total_revenue'])} revenue."

        if tool_name == "getRegionPerformance" and data:
            leader = data[0]
            laggard = data[-1]
            return f"{leader['region']} leads the region view, while {laggard['region']} is the weakest region in the returned set."

        if tool_name == "getDecliningProducts" and data:
            worst = data[0]
            return f"{worst['product_name']} shows the sharpest month-over-month revenue decline in the returned set."

        if tool_name == "getSalesSummary" and data:
            return f"The uploaded sales dataset covers {data['total_rows']} rows across {data['date_range']} with total revenue of {self._currency(data['total_revenue'])}."

        if tool_name == "getDatasetHealth" and data:
            flagged = [item for item in data if str(item.get("status", "")).lower() == "review"]
            if flagged:
                return f"The dataset is usable, but {flagged[0]['metric'].lower()} should be reviewed before deeper analysis."
            return "The uploaded dataset looks healthy and ready for analysis."

        if tool_name == "getProjectStatus" and data:
            return "The project status view is ready with completed work, in-progress items, and next steps."

        if tool_name == "getProjectPortfolio" and data:
            return "The uploaded project tracker is ready with the highest-value use cases and ownership details."

        if tool_name == "getProjectROISummary" and data:
            return "The ROI rollup is ready with department-level hours saved from the tracker."

        if tool_name == "getProjectOCRNeeded" and data:
            return "These are the tracked use cases that most likely need OCR or scanned-document handling."

        if tool_name == "getReusableEngines" and data:
            return "I grouped the tracker into reusable engine patterns that can become platform modules."

        if tool_name == "getAttachmentSummary" and data:
            return f"There are {len(data)} recent attachments in this workspace."

        if tool_name == "getWorkspaceStatus" and data:
            return "Here is the current workspace status, including the dataset, attachments, and last assistant action."

        if tool_name == "getDocumentExceptions" and data:
            return "These documents need review because of warnings, OCR usage, or lower extraction confidence."

        if tool_name == "listProjectFiles" and data:
            return f"There are {len(data)} files available inside the active project."

        if tool_name == "listProjectOutputs" and data:
            return "These are the generated files and reusable outputs available in the active project."

        if tool_name == "compareRecentSpreadsheets" and data:
            return "I compared the latest two spreadsheet attachments and highlighted their row and column differences."

        if tool_name == "getExcelValidation" and data:
            return "The active spreadsheet validation report is ready with health and warning checks."

        if tool_name == "getExcelExceptions" and data:
            return "These are the active spreadsheet warnings and exception points."

        if tool_name == "listWorkspaceTools" and data:
            return "These are the curated Python tools registered in this workspace."

        if tool_name == "listToolRuns" and data:
            return "Here is the recent curated tool run history for this workspace."

        if tool_name == "listPowerBIReports" and data:
            return "These are the Power BI reports currently linked to the active project."

        if tool_name == "listPowerBIQueryRuns" and data:
            return "Here are the recent controlled Power BI dataset queries for this project."

        return "I analyzed the request and returned the closest business result available in the current workspace."

    def _build_explanation(self, tool_name: str, arguments: dict, selection_source: str, module_route, result_rows: int) -> str:
        filters = []
        if arguments.get("region"):
            filters.append(f"region={arguments['region'].replace('-', ' ').title()}")
        if arguments.get("regions"):
            readable = ", ".join(region.replace("-", " ").title() for region in arguments["regions"])
            filters.append(f"regions={readable}")
        if arguments.get("start_date") or arguments.get("end_date"):
            filters.append(f"period={arguments.get('start_date', '?')} to {arguments.get('end_date', '?')}")
        if arguments.get("limit"):
            filters.append(f"limit={arguments['limit']}")

        filter_text = ", ".join(filters) if filters else "no explicit filters"
        return (
            f"{module_route.label} routed to {tool_name} via {selection_source}. "
            f"Applied {filter_text}. Returned {result_rows} row(s)."
        )

    def _build_filter_context(self, arguments: dict) -> str:
        parts = []
        if arguments.get("region"):
            parts.append(f"region: {arguments['region'].replace('-', ' ').title()}")
        if arguments.get("start_date") or arguments.get("end_date"):
            parts.append(f"period: {arguments.get('start_date', '?')} to {arguments.get('end_date', '?')}")
        if arguments.get("limit"):
            parts.append(f"limit: {arguments['limit']}")
        return ", ".join(parts) if parts else "none"

    def _build_follow_up_suggestions(self, tool_name: str, module_name: str) -> list[str]:
        suggestions = {
            "getSalesSummary": ["Show top 5 products", "Compare branches", "Check dataset health"],
            "getTopProducts": ["Show bottom products", "Compare with last month", "Check branch performance"],
            "getBottomProducts": ["Show top products", "Check declining products", "Compare branches"],
            "getRegionPerformance": ["Show weakest products", "Compare with last month", "Check dataset health"],
            "getDecliningProducts": ["Show the detailed rows", "Compare branches", "Show top products"],
            "getDatasetHealth": ["Show sales summary", "List top products", "Show recent attachments"],
            "getProjectStatus": ["What is pending next?", "Show workspace status", "List attached files"],
            "getProjectPortfolio": ["Show ROI summary", "Which use cases need OCR?", "Suggest reusable engines"],
            "getProjectROISummary": ["Show project portfolio", "Which use cases need OCR?", "Suggest reusable engines"],
            "getProjectOCRNeeded": ["Show project portfolio", "Show ROI summary", "Suggest reusable engines"],
            "getReusableEngines": ["Show project portfolio", "Show ROI summary", "Which use cases need OCR?"],
            "getAttachmentSummary": ["Show workspace status", "What files are attached?", "Show project status"],
            "getWorkspaceStatus": ["Show attached files", "Check project status", "Show dataset health"],
            "getDocumentExceptions": ["Show attached files", "Show workspace status", "Check dataset health"],
            "listProjectFiles": ["Show file previews", "Show project outputs", "Show workspace status"],
            "listProjectOutputs": ["Show project files", "Show recent tool runs", "Show workspace status"],
            "compareRecentSpreadsheets": ["Validate the active spreadsheet", "Show spreadsheet exceptions", "Show workspace status"],
            "getExcelValidation": ["Compare recent spreadsheets", "Show spreadsheet exceptions", "Show workspace status"],
            "getExcelExceptions": ["Validate the active spreadsheet", "Compare recent spreadsheets", "Show workspace status"],
            "listWorkspaceTools": ["Show recent tool runs", "Show workspace status", "Check project status"],
            "listToolRuns": ["Show registered tools", "Show workspace status", "Check project status"],
            "listPowerBIReports": ["Show Power BI datasets", "Show exported Power BI snapshots", "Summarize the connected report sources"],
            "listPowerBIQueryRuns": ["Show connected Power BI reports", "Show exported Power BI snapshots", "Show workspace status"],
        }
        if tool_name in suggestions:
            return suggestions[tool_name]
        if module_name == "documents":
            return ["Show workspace status", "List attached files", "Show project status"]
        if module_name == "files":
            return ["Show project files", "Show project outputs", "Show workspace status"]
        if module_name == "projects":
            return ["What is pending next?", "Show workspace status", "List attached files"]
        if module_name == "excel":
            return ["Validate the active spreadsheet", "Compare recent spreadsheets", "Show spreadsheet exceptions"]
        if module_name == "tools":
            return ["Show registered tools", "Show recent tool runs", "Show workspace status"]
        if module_name == "powerbi":
            return ["Show connected Power BI reports", "Show recent Power BI query runs", "Show exported Power BI snapshots"]
        return ["Show top 5 products", "Compare branches", "Check dataset health"]

    def _execute_plan(self, plan, parsed_context):
        from models.schemas import ToolResult
        results = []
        weakest_region = None
        tenant_id = self._tenant_id or ""
        for step in plan.steps:
            tool_meta = self.tool_registry.get_tool(step.tool_name)
            if not tool_meta:
                continue
            arguments = self._merge_arguments(tool_meta.name, tool_meta, step.arguments, parsed_context)
            if tool_meta.name == "getBottomProducts" and weakest_region and "region" not in arguments:
                arguments["region"] = weakest_region

            # Check cache first
            cached_data = None
            if self._cache and tenant_id:
                cached_data = self._cache.get(tenant_id, tool_meta.name, arguments)

            if cached_data is not None:
                result = ToolResult(
                    tool_name=tool_meta.name,
                    success=True,
                    data=cached_data,
                    rows_returned=len(cached_data) if isinstance(cached_data, list) else (1 if cached_data else 0),
                )
            else:
                result = tool_meta.handler(**arguments)
                if self._cache and tenant_id and result.success:
                    self._cache.set(tenant_id, tool_meta.name, arguments, result.data)

            result.arguments_used = arguments
            result.step_label = step.step_label or step.tool_name
            if tool_meta.name == "getRegionPerformance" and result.success and isinstance(result.data, list) and result.data:
                weakest_region = result.data[-1].get("region")
            results.append((tool_meta, result))
        return results, weakest_region

    def _compose_multi_step_answer(self, execution_results, weakest_region: str | None) -> str:
        if not execution_results:
            return "I could not complete the multi-step request."

        first_meta, first_result = execution_results[0]
        final_meta, final_result = execution_results[-1]

        if first_meta.name == "getRegionPerformance" and weakest_region:
            weakest_region_row = first_result.data[-1] if first_result.success and first_result.data else {}
            weakest_region_revenue = weakest_region_row.get("total_revenue")
            if final_meta.name == "getBottomProducts" and final_result.success and final_result.data:
                weakest_product = final_result.data[0]
                return (
                    f"{weakest_region} is the weakest region in the returned set at {self._currency(weakest_region_revenue)} revenue. "
                    f"Inside {weakest_region}, {weakest_product['product_name']} is the lowest revenue product shown, so that is the first review point."
                )
            return f"{weakest_region} is the weakest region in the returned set. I could not isolate the weakest products inside it with the current filters."

        return self._fallback_answer(final_meta.name, final_result.data)

    def _build_answer(self, user_input: str, tool_name: str, result_data, data_status: dict, arguments: dict, parsed_context, planner_mode: str, execution_results, weakest_region: str | None, selection_source: str = "llm", context_hint: str | None = None) -> str:
        if planner_mode == "multi_step":
            return self._compose_multi_step_answer(execution_results, weakest_region)

        # Fast path: deterministic/memory/planner routing already picked the right tool.
        # Skip the second LLM call — the fallback answer is crisp and data-driven.
        if selection_source in ("deterministic", "memory", "fallback", "planner"):
            answer = self._fallback_answer(tool_name, result_data)
            if answer:
                return answer

        # Cap data rows sent to the model to keep the prompt small and fast.
        data_preview = result_data[:8] if isinstance(result_data, list) else result_data
        filter_context = self._build_filter_context(arguments)

        base_prompt = SUMMARIZATION_PROMPT.format(
            user_input=user_input,
            tool_name=tool_name,
            filter_context=filter_context,
            tool_result=data_preview,
        )
        # Prepend conversation history context when available
        prompt = f"{context_hint}\n\n{base_prompt}" if context_hint else base_prompt

        try:
            answer = self.llm_service.generate_text(prompt, temperature=0.1, max_tokens=120)
            if not answer or "Offline Mode" in answer:
                raise ValueError("LLM summary unavailable")
            return answer.strip()
        except Exception:
            return self._fallback_answer(tool_name, result_data)

    def run(
        self,
        user_input: str,
        permission_context: ToolPermissionContext | None = None,
        module_hint: str | None = None,
        context_hint: str | None = None,
    ) -> ChatResponse:
        permission_context = permission_context or ToolPermissionContext(
            enabled_modules=("sales", "projects", "documents", "files", "excel", "tools", "powerbi")
        )
        data_status = self.sales_repository.get_dataset_status()
        attachments = self.sales_repository.list_attachments(limit=5)

        module_route = self.module_router.route(
            user_input,
            preferred_module=module_hint,
            enabled_modules=permission_context.enabled_modules,
        )

        if not module_route.available:
            return ChatResponse(
                answer=f"{module_route.label} is planned in the platform, but it is not enabled in this workspace yet.",
                tool_used=None,
                data=[],
                module=module_route.module,
                module_label=module_route.label,
                assistant_mode=permission_context.assistant_mode,
                data_status=data_status,
                attachments=attachments,
                no_data=True,
                explanation=module_route.reason,
                execution_trace={
                    "module_route": module_route.module,
                    "module_label": module_route.label,
                    "module_route_reason": module_route.reason,
                    "module_route_confidence": module_route.confidence,
                },
            )

        available_tools = self.tool_registry.get_available_tools(
            permission_context=permission_context,
            module=module_route.module,
        )
        if not available_tools:
            return ChatResponse(
                answer=f"No tools are enabled for the {module_route.label} module in this workspace.",
                tool_used=None,
                data=[],
                module=module_route.module,
                module_label=module_route.label,
                assistant_mode=permission_context.assistant_mode,
                data_status=data_status,
                attachments=attachments,
                no_data=True,
                explanation="The current permission context filtered out every tool in this module.",
            )

        parsed_context = self.input_parser.parse(user_input)
        selected_call, selection_source = self.select_tool(user_input, parsed_context, available_tools, module_route.module)
        plan = self.planner.plan(
            user_input,
            module_route,
            parsed_context,
            {tool.name for tool in available_tools},
            selected_call=selected_call,
        )
        # Planner defaults selection_source to "llm" — restore the actual source
        # so the fast-path in _build_answer fires correctly.
        if selection_source in ("deterministic", "memory") and plan.selection_source in ("llm", "fallback"):
            plan.selection_source = selection_source
        if not plan.steps and selected_call.tool_name:
            plan.steps = [type("PlanStep", (), {"tool_name": selected_call.tool_name, "arguments": selected_call.arguments, "step_label": "Primary tool"})()]
            plan.selection_source = selection_source

        execution_results, weakest_region = self._execute_plan(plan, parsed_context)
        if not execution_results:
            return ChatResponse(
                answer="I could not map this request to an enabled assistant tool.",
                tool_used=None,
                data=[],
                module=module_route.module,
                module_label=module_route.label,
                assistant_mode=permission_context.assistant_mode,
                data_status=data_status,
                attachments=attachments,
                no_data=True,
                explanation="The planner did not produce any executable steps.",
            )

        for tool_meta, result in execution_results:
            if not result.success:
                return ChatResponse(
                    answer=f"Tool execution failed: {result.error}",
                    tool_used=tool_meta.name,
                    data=[],
                    module=module_route.module,
                    module_label=module_route.label,
                    assistant_mode=permission_context.assistant_mode,
                    data_status=data_status,
                    attachments=attachments,
                    no_data=True,
                    explanation="The tool raised an exception before a result could be returned.",
                    execution_trace={
                        "module_route": module_route.module,
                        "module_label": module_route.label,
                        "selection_source": plan.selection_source or selection_source,
                        "tool_selection": tool_meta.name,
                    },
                )

        final_tool_meta, final_result = execution_results[-1]
        visualization = self.visualization_service.build(
            final_tool_meta.name,
            final_result.data,
            arguments=final_result.arguments_used,
            parsed_context=parsed_context,
        )

        result_rows = len(final_result.data) if isinstance(final_result.data, list) else (1 if final_result.data else 0)
        execution_trace = {
            "module_route": module_route.module,
            "module_label": module_route.label,
            "module_route_reason": module_route.reason,
            "module_route_confidence": module_route.confidence,
            "tool_selection": final_tool_meta.name,
            "selection_source": plan.selection_source or selection_source,
            "arguments": final_result.arguments_used,
            "dataset_rows_loaded": data_status.get("row_count", 0),
            "attachment_count": len(attachments),
            "tenant_id": permission_context.client_id,
            "assistant_mode": permission_context.assistant_mode,
            "rows_returned": result_rows,
            "parsed_context": parsed_context.to_dict(),
            "planner_mode": plan.mode,
            "planner_steps": [
                {
                    "tool": tool_meta.name,
                    "label": result.step_label or tool_meta.display_name or tool_meta.name,
                    "rows_returned": result.rows_returned or (len(result.data) if isinstance(result.data, list) else 0),
                    "elapsed_ms": result.elapsed_ms,
                    "arguments": result.arguments_used,
                }
                for tool_meta, result in execution_results
            ],
        }

        if final_result.data is None or final_result.data == []:
            answer = self._build_no_data_answer(final_tool_meta.name, parsed_context, module_route.module)
        else:
            answer = self._build_answer(
                user_input,
                final_tool_meta.name,
                final_result.data,
                data_status,
                final_result.arguments_used,
                parsed_context,
                plan.mode,
                execution_results,
                weakest_region,
                selection_source=plan.selection_source or selection_source,
                context_hint=context_hint,
            )

        self.sales_repository.set_business_memory(
            "last_tool_call",
            {
                "tool_name": final_tool_meta.name,
                "module": module_route.module,
                "arguments": final_result.arguments_used,
                "rows_returned": result_rows,
            },
        )

        return ChatResponse(
            answer=answer,
            tool_used=final_tool_meta.name,
            data=final_result.data or [],
            raw_tool_data=final_result.data,
            module=module_route.module,
            module_label=module_route.label,
            assistant_mode=permission_context.assistant_mode,
            data_status=data_status,
            attachments=attachments,
            visualization_type=visualization.visualization_type,
            title=visualization.title,
            recommendation=visualization.recommendation,
            confidence=visualization.confidence,
            explanation=self._build_explanation(
                final_tool_meta.name,
                final_result.arguments_used,
                plan.selection_source or selection_source,
                module_route,
                result_rows,
            ),
            visualization_config=visualization.chart_config,
            execution_trace=execution_trace,
            planner_steps=execution_trace["planner_steps"],
            follow_up_suggestions=self._build_follow_up_suggestions(final_tool_meta.name, module_route.module),
            no_data=(final_result.data is None or final_result.data == []),
        )
