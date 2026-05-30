"""Deterministic keyword router — selects tools in <5ms without an LLM call.

Falls back to ``None`` when no rule matches, allowing the orchestrator to
call the LLM only for ambiguous queries.
"""
import re
from typing import Optional

from models.schemas import ToolCall


# ── keyword rule table ────────────────────────────────────────────────────────
# Each entry: (tool_name, module, required_keywords, optional_keywords)
# A rule fires when ALL required keywords are present in the lowercased input.
# optional_keywords are used for scoring when multiple rules could fire.

_RULES: list[tuple[str, str, tuple[str, ...], tuple[str, ...]]] = [
    # Health / dataset checks — high priority
    ("getDatasetHealth", "sales",
     ("dataset", "health"),
     ("quality", "coverage", "missing", "check")),
    ("getDatasetHealth", "sales",
     ("data", "quality"),
     ("score", "issues")),

    # Sales summary / KPI
    ("getSalesSummary", "sales",
     ("sales", "summary"),
     ("overview", "kpi", "snapshot")),
    ("getSalesSummary", "sales",
     ("sales", "overview"),
     ()),
    ("getSalesSummary", "sales",
     ("snapshot",),
     ("sales", "kpi")),

    # Top products
    ("getTopProducts", "sales",
     ("top",),
     ("products", "product", "items", "materials", "selling", "revenue")),
    ("getTopProducts", "sales",
     ("best",),
     ("product", "products", "selling", "performing")),
    ("getTopProducts", "sales",
     ("highest", "product"),
     ("revenue", "sales")),

    # Declining products
    ("getDecliningProducts", "sales",
     ("declining", "product"),
     ("sales", "revenue", "falling")),
    ("getDecliningProducts", "sales",
     ("falling",),
     ("product", "products", "sales")),
    ("getDecliningProducts", "sales",
     ("worst",),
     ("product", "products", "sales", "performing")),

    # Region / geographic analysis
    ("getRegionPerformance", "sales",
     ("region",),
     ("performance", "compare", "top", "best")),
    ("getRegionPerformance", "sales",
     ("state", "performance"),
     ("top", "compare")),
    ("getRegionPerformance", "sales",
     ("zone",),
     ("performance", "compare", "top")),

    # Attachment / file listing
    ("listAttachments", "documents",
     ("attachment",),
     ("list", "show", "files")),
    ("listAttachments", "documents",
     ("files", "uploaded"),
     ("list", "show", "workspace")),

    # Project tracker
    ("getProjectStatus", "projects",
     ("project", "status"),
     ("current", "tracker", "roadmap")),
    ("getProjectStatus", "projects",
     ("project", "progress"),
     ("track", "milestone")),
]


class DeterministicRouter:
    """Route common queries to tools in O(keywords) time."""

    def route(
        self,
        user_input: str,
        available_tool_names: set[str],
        module_hint: str = "sales",
    ) -> Optional[ToolCall]:
        lower = re.sub(r"\s+", " ", (user_input or "").lower().strip())
        words = set(re.findall(r"\w+", lower))

        best_tool: Optional[str] = None
        best_module: Optional[str] = None
        best_score = -1

        for tool_name, module, required, optional in _RULES:
            if tool_name not in available_tool_names:
                continue
            if not all(kw in lower for kw in required):
                continue
            score = len(required) + sum(1 for kw in optional if kw in words)
            if score > best_score:
                best_score = score
                best_tool = tool_name
                best_module = module

        if best_tool is None:
            return None

        # Build minimal arguments from parsed input
        arguments: dict = {}
        limit_match = re.search(r"\btop\s+(\d+)\b", lower)
        if limit_match:
            arguments["limit"] = int(limit_match.group(1))
        elif best_tool in ("getTopProducts", "getDecliningProducts"):
            arguments["limit"] = 5

        return ToolCall(tool_name=best_tool, arguments=arguments, module=best_module or module_hint)
