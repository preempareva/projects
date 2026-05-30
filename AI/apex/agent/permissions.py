from dataclasses import dataclass, field
from typing import Optional

from models.module_config import ModuleConfig
from models.tool_definition import ToolDefinition


@dataclass(frozen=True)
class ToolPermissionContext:
    client_id: Optional[str] = None
    role: Optional[str] = None
    assistant_mode: Optional[str] = None
    enabled_modules: tuple[str, ...] = field(default_factory=tuple)
    enabled_tools: tuple[str, ...] = field(default_factory=tuple)

    @classmethod
    def from_module_config(
        cls,
        module_config: ModuleConfig,
        client_id: Optional[str] = None,
        role: Optional[str] = None,
    ) -> "ToolPermissionContext":
        return cls(
            client_id=client_id,
            role=role,
            assistant_mode=module_config.assistant_mode,
            enabled_modules=module_config.enabled_modules,
            enabled_tools=module_config.enabled_tools,
        )

    def allows(self, tool_definition: ToolDefinition) -> bool:
        if not tool_definition.enabled:
            return False

        if self.enabled_modules and tool_definition.module not in self.enabled_modules:
            return False

        if self.enabled_tools and tool_definition.name not in self.enabled_tools:
            return False

        if tool_definition.allowed_roles:
            if not self.role or self.role not in tool_definition.allowed_roles:
                return False

        return True
