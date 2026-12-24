from dataclasses import dataclass, field


@dataclass(frozen=True)
class ModuleViewManifest:
    name: str
    label: str
    path: str
    description: str
    prompts: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "label": self.label,
            "path": self.path,
            "description": self.description,
            "prompts": list(self.prompts),
        }


@dataclass(frozen=True)
class ModuleManifest:
    name: str
    label: str
    description: str
    icon: str
    default_view: str
    status: str = "active"
    views: tuple[ModuleViewManifest, ...] = field(default_factory=tuple)
    local_chat_prompt: str = ""
    home_summary: str = ""

    def resolve_view(self, requested_view: str | None = None) -> ModuleViewManifest:
        if requested_view:
            for view in self.views:
                if view.name == requested_view:
                    return view
        for view in self.views:
            if view.name == self.default_view:
                return view
        return self.views[0]

    def to_dict(self) -> dict:
        default_view = self.resolve_view(self.default_view)
        return {
            "name": self.name,
            "label": self.label,
            "description": self.description,
            "icon": self.icon,
            "default_view": self.default_view,
            "status": self.status,
            "views": [view.to_dict() for view in self.views],
            "local_chat_prompt": self.local_chat_prompt,
            "home_summary": self.home_summary,
            "workspace_path": f"/workspace/{self.name}/{default_view.name}",
        }
