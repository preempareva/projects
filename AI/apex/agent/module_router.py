from dataclasses import dataclass
from typing import Iterable, Optional


@dataclass(frozen=True)
class ModuleRoute:
    module: str
    label: str
    reason: str
    confidence: str
    available: bool


class ModuleRouter:
    MODULE_KEYWORDS = {
        "projects": (
            "project",
            "roadmap",
            "pending",
            "next step",
            "implemented",
            "completed",
            "demo readiness",
            "readiness",
            "rollout",
            "status",
        ),
        "documents": (
            "document",
            "documents",
            "attachment",
            "attachments",
            "pdf",
            "ppt",
            "pptx",
            "slide",
            "deck",
            "file",
            "files",
        ),
        "files": (
            "file library",
            "project files",
            "uploaded files",
            "outputs",
            "artifacts",
            "preview file",
        ),
        "inventory": (
            "inventory",
            "stock",
            "aging stock",
            "slow moving",
            "dead stock",
            "fast moving",
        ),
        "excel": (
            "excel",
            "spreadsheet",
            "mapping",
            "compare sheet",
            "compare excel",
            "validation",
            "exception sheet",
        ),
        "tools": (
            "tool",
            "tools",
            "run history",
            "logs",
            "catalog",
            "python tool",
        ),
        "powerbi": (
            "power bi",
            "powerbi",
            "report",
            "dataset query",
            "dax",
            "embed url",
        ),
        "partners": (
            "partner",
            "dealer",
            "channel",
            "partner risk",
        ),
        "finance": (
            "finance",
            "credit",
            "exposure",
            "collections",
            "risk",
        ),
        "sales": (
            "sales",
            "revenue",
            "product",
            "region",
            "top",
            "declining",
        ),
    }
    MODULE_LABELS = {
        "sales": "Sales",
        "projects": "Projects",
        "documents": "Documents",
        "files": "Files",
        "excel": "Excel",
        "tools": "Tools",
        "powerbi": "Power BI",
        "inventory": "Inventory",
        "partners": "Partners",
        "finance": "Finance",
    }

    def route(
        self,
        user_input: str,
        preferred_module: Optional[str] = None,
        enabled_modules: Optional[Iterable[str]] = None,
    ) -> ModuleRoute:
        lowered = user_input.lower()
        enabled_set = set(enabled_modules or ())

        if preferred_module:
            preferred_available = not enabled_set or preferred_module in enabled_set
            return ModuleRoute(
                module=preferred_module,
                label=self.MODULE_LABELS.get(preferred_module, preferred_module.title()),
                reason=f"Selected {self.MODULE_LABELS.get(preferred_module, preferred_module.title())} in the UI module picker.",
                confidence="high",
                available=preferred_available,
            )

        for module, keywords in self.MODULE_KEYWORDS.items():
            if any(keyword in lowered for keyword in keywords):
                available = not enabled_set or module in enabled_set
                return ModuleRoute(
                    module=module,
                    label=self.MODULE_LABELS.get(module, module.title()),
                    reason=f"Matched module keywords for {module}.",
                    confidence="high",
                    available=available,
                )

        return ModuleRoute(
            module="sales",
            label=self.MODULE_LABELS["sales"],
            reason="Defaulted to the active sales assistant module.",
            confidence="low",
            available=True,
        )
