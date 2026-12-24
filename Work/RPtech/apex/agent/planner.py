from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class PlannerStep:
    tool_name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    step_label: str = ""


@dataclass
class PlannerPlan:
    mode: str = "single"
    selection_source: str = "fallback"
    steps: List[PlannerStep] = field(default_factory=list)


class PlannerLite:
    ROOT_CAUSE_KEYWORDS = (
        "underperform",
        "drag",
        "dragging",
        "root cause",
        "weakest",
        "lagging",
        "why is",
    )

    DATASET_HEALTH_KEYWORDS = (
        "dataset health",
        "data quality",
        "coverage",
        "missing values",
        "data integrity",
        "trust the data",
    )

    PROJECT_STATUS_KEYWORDS = (
        "project status",
        "what is pending",
        "what is left",
        "what has been built",
        "what is completed",
        "roadmap",
        "demo readiness",
        "implementation status",
        "planned",
        "next steps",
    )

    def plan(
        self,
        user_input: str,
        module_route,
        parsed_context,
        available_tool_names: set[str],
        selected_call=None,
    ) -> PlannerPlan:
        lowered = (user_input or "").lower()

        if module_route.module == "projects" and "getProjectStatus" in available_tool_names:
            return PlannerPlan(
                mode="single",
                selection_source="planner",
                steps=[
                    PlannerStep(
                        tool_name="getProjectStatus",
                        arguments={},
                        reason="Project status questions should go to the project roadmap tool.",
                        step_label="Project status",
                    )
                ],
            )

        if module_route.module == "documents" and "getAttachmentSummary" in available_tool_names:
            return PlannerPlan(
                mode="single",
                selection_source="planner",
                steps=[
                    PlannerStep(
                        tool_name="getAttachmentSummary",
                        arguments={},
                        reason="Document questions should start from the attachment inventory.",
                        step_label="Attachment summary",
                    )
                ],
            )

        if any(keyword in lowered for keyword in self.DATASET_HEALTH_KEYWORDS) and "getDatasetHealth" in available_tool_names:
            return PlannerPlan(
                mode="single",
                selection_source="planner",
                steps=[
                    PlannerStep(
                        tool_name="getDatasetHealth",
                        arguments={},
                        reason="The user is asking for trust or data-quality visibility.",
                        step_label="Dataset health",
                    )
                ],
            )

        if any(keyword in lowered for keyword in self.PROJECT_STATUS_KEYWORDS) and "getProjectStatus" in available_tool_names:
            return PlannerPlan(
                mode="single",
                selection_source="planner",
                steps=[
                    PlannerStep(
                        tool_name="getProjectStatus",
                        arguments={},
                        reason="The user asked about delivery status, roadmap, or pending work.",
                        step_label="Project status",
                    )
                ],
            )

        if (
            any(keyword in lowered for keyword in self.ROOT_CAUSE_KEYWORDS)
            and "getRegionPerformance" in available_tool_names
            and "getBottomProducts" in available_tool_names
        ):
            return PlannerPlan(
                mode="multi_step",
                selection_source="planner",
                steps=[
                    PlannerStep(
                        tool_name="getRegionPerformance",
                        arguments=parsed_context.to_tool_arguments("getRegionPerformance"),
                        reason="First identify the weakest region.",
                        step_label="Weakest region",
                    ),
                    PlannerStep(
                        tool_name="getBottomProducts",
                        arguments={"limit": parsed_context.limit or 5},
                        reason="Then inspect the weakest products inside that region.",
                        step_label="Weakest products",
                    ),
                ],
            )

        if selected_call:
            return PlannerPlan(
                mode="single",
                selection_source="llm" if selected_call.tool_name else "fallback",
                steps=[
                    PlannerStep(
                        tool_name=selected_call.tool_name,
                        arguments=selected_call.arguments or {},
                        reason="Standard single-tool execution path.",
                        step_label="Primary tool",
                    )
                ],
            )

        return PlannerPlan()
