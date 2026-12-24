from dataclasses import dataclass, field
from typing import Callable


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    module: str
    handler: Callable
    enabled: bool = True
    category: str = ""
    display_name: str = ""
    priority: int = 100
    supports_follow_up: bool = False
    allowed_roles: tuple[str, ...] = field(default_factory=tuple)
    allowed_arguments: tuple[str, ...] = field(default_factory=tuple)

    def to_public_dict(self) -> dict:
        return {
            "name": self.name,
            "display_name": self.display_name or self.name,
            "description": self.description,
            "module": self.module,
            "category": self.category,
            "priority": self.priority,
            "supports_follow_up": self.supports_follow_up,
            "enabled": self.enabled,
            "allowed_roles": list(self.allowed_roles),
            "allowed_arguments": list(self.allowed_arguments),
        }
