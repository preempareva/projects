from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import uuid


@dataclass
class ToolCall:
    tool_name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    module: Optional[str] = None


@dataclass
class ToolExecutionResult:
    tool_name: str
    success: bool
    data: Any = None
    error: Optional[str] = None
    rows_returned: int = 0
    elapsed_ms: Optional[int] = None
    arguments_used: Dict[str, Any] = field(default_factory=dict)
    step_label: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult(ToolExecutionResult):
    @classmethod
    def error(cls, tool_name: str, message: str, **kwargs) -> "ToolResult":
        return cls(tool_name=tool_name, success=False, error=message, data=[], **kwargs)


@dataclass
class VisualizationPayload:
    visualization_type: Optional[str] = None
    title: Optional[str] = None
    chart_config: Optional[Dict[str, Any]] = None
    recommendation: Optional[str] = None
    confidence: Optional[str] = None
    explanation: Optional[str] = None


@dataclass
class ChatResponse:
    answer: str
    tool_used: Optional[str] = None
    data: Any = None
    raw_tool_data: Any = None
    visualization_type: Optional[str] = None
    title: Optional[str] = None
    recommendation: Optional[str] = None
    confidence: Optional[str] = None
    explanation: Optional[str] = None
    visualization_config: Optional[Dict[str, Any]] = None
    module: Optional[str] = None
    module_label: Optional[str] = None
    assistant_mode: Optional[str] = None
    execution_trace: Dict[str, Any] = field(default_factory=dict)
    data_status: Dict[str, Any] = field(default_factory=dict)
    planner_steps: List[Dict[str, Any]] = field(default_factory=list)
    follow_up_suggestions: List[str] = field(default_factory=list)
    attachments: List[Dict[str, Any]] = field(default_factory=list)
    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    view: Optional[str] = None
    artifacts: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    next_actions: List[str] = field(default_factory=list)
    no_data: bool = False

    def __post_init__(self):
        if self.data is None:
            self.data = self.raw_tool_data
        if self.raw_tool_data is None:
            self.raw_tool_data = self.data
