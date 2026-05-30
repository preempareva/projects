from dataclasses import dataclass, field


@dataclass(frozen=True)
class ModuleConfig:
    client_name: str
    enabled_modules: tuple[str, ...] = field(default_factory=tuple)
    enabled_tools: tuple[str, ...] = field(default_factory=tuple)
    assistant_mode: str = "sales_manager"
    company_name: str = "Rashi Peripherals"

    def is_module_enabled(self, module_name: str) -> bool:
        return not self.enabled_modules or module_name in self.enabled_modules

    def is_tool_enabled(self, tool_name: str) -> bool:
        return not self.enabled_tools or tool_name in self.enabled_tools
