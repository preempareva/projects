"""Smoke tests for the select_tool hot-path in SalesAssistantOrchestrator.

These tests verify the three routing tiers work in correct priority order:
  1. Memory  (remembered last tool call)
  2. Deterministic router  (keyword match, no LLM)
  3. LLM fallback
"""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from agent.deterministic_router import DeterministicRouter
from agent.orchestrator_v2 import SalesAssistantOrchestrator
from models.schemas import ToolCall


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_tool(name: str):
    t = SimpleNamespace()
    t.name = name
    return t


def _make_orchestrator(llm_generate_json=None):
    tool_registry = MagicMock()
    llm_service = MagicMock()
    if llm_generate_json is not None:
        llm_service.generate_json.return_value = llm_generate_json
    sales_repository = MagicMock()

    orch = SalesAssistantOrchestrator(
        tool_registry=tool_registry,
        llm_service=llm_service,
        sales_repository=sales_repository,
    )
    return orch


# ---------------------------------------------------------------------------
# Tier 2 — DeterministicRouter fires before LLM
# ---------------------------------------------------------------------------

class TestDeterministicPathInOrchestrator:
    def test_top_products_takes_deterministic_path(self):
        orch = _make_orchestrator(llm_generate_json={"tool_name": "getSalesSummary"})
        tools = [_make_tool("getTopProducts"), _make_tool("getSalesSummary")]
        parsed_ctx = SimpleNamespace(to_tool_arguments=lambda name: {})

        # Patch memory to return nothing
        with patch.object(orch, "_load_previous_tool_call", return_value=(None, None)):
            call, source = orch.select_tool("show top 5 products", parsed_ctx, tools, "sales")

        assert source == "deterministic"
        assert call.tool_name == "getTopProducts"
        orch.llm_service.generate_json.assert_not_called()

    def test_dataset_health_takes_deterministic_path(self):
        orch = _make_orchestrator()
        tools = [_make_tool("getDatasetHealth"), _make_tool("getSalesSummary")]
        parsed_ctx = SimpleNamespace(to_tool_arguments=lambda name: {})

        with patch.object(orch, "_load_previous_tool_call", return_value=(None, None)):
            call, source = orch.select_tool("dataset health check", parsed_ctx, tools, "sales")

        assert source == "deterministic"
        assert call.tool_name == "getDatasetHealth"
        orch.llm_service.generate_json.assert_not_called()

    def test_unknown_query_falls_through_to_llm(self):
        orch = _make_orchestrator(llm_generate_json={"tool_name": "getSalesSummary", "arguments": {}})
        tools = [_make_tool("getSalesSummary")]
        parsed_ctx = SimpleNamespace(to_tool_arguments=lambda name: {})

        with patch.object(orch, "_load_previous_tool_call", return_value=(None, None)):
            call, source = orch.select_tool("what is the meaning of life?", parsed_ctx, tools, "sales")

        assert source == "llm"
        orch.llm_service.generate_json.assert_called_once()


# ---------------------------------------------------------------------------
# Tier 1 — Memory beats deterministic
# ---------------------------------------------------------------------------

class TestMemoryPathInOrchestrator:
    def test_memory_call_returned_before_deterministic(self):
        orch = _make_orchestrator()
        remembered = ToolCall(tool_name="getRegionPerformance", arguments={"region": "north"}, module="sales")
        tools = [_make_tool("getRegionPerformance"), _make_tool("getTopProducts")]
        parsed_ctx = SimpleNamespace(to_tool_arguments=lambda name: {})

        with patch.object(orch, "_load_previous_tool_call", return_value=(remembered, "memory")):
            call, source = orch.select_tool("show top products", parsed_ctx, tools, "sales")

        # Memory wins even though "top products" would match deterministic router
        assert source == "memory"
        assert call.tool_name == "getRegionPerformance"
        orch.llm_service.generate_json.assert_not_called()


# ---------------------------------------------------------------------------
# Tier 3 — LLM fallback when no deterministic match
# ---------------------------------------------------------------------------

class TestLLMFallbackInOrchestrator:
    def test_llm_called_for_novel_query(self):
        orch = _make_orchestrator(llm_generate_json={"tool_name": "getSalesSummary", "arguments": {}})
        tools = [_make_tool("getSalesSummary")]
        parsed_ctx = SimpleNamespace(to_tool_arguments=lambda name: {})

        with patch.object(orch, "_load_previous_tool_call", return_value=(None, None)):
            call, source = orch.select_tool("quarterly revenue breakdown for last year", parsed_ctx, tools, "sales")

        assert source == "llm"
        assert call.tool_name == "getSalesSummary"

    def test_fallback_used_when_llm_returns_unknown_tool(self):
        orch = _make_orchestrator(llm_generate_json={"tool_name": "nonExistentTool", "arguments": {}})
        tools = [_make_tool("getSalesSummary")]
        parsed_ctx = SimpleNamespace(to_tool_arguments=lambda name: {})

        with patch.object(orch, "_load_previous_tool_call", return_value=(None, None)):
            with patch.object(orch, "_fallback_tool_selection",
                              return_value=ToolCall(tool_name="getSalesSummary", arguments={}, module="sales")):
                call, source = orch.select_tool("tell me something random", parsed_ctx, tools, "sales")

        assert source == "fallback"
        assert call.tool_name == "getSalesSummary"
