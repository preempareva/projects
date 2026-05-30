"""Unit tests for DeterministicRouter."""
import pytest

from agent.deterministic_router import DeterministicRouter


@pytest.fixture
def router():
    return DeterministicRouter()


# ---------------------------------------------------------------------------
# Basic routing
# ---------------------------------------------------------------------------

def test_routes_dataset_health(router):
    call, source = router.route("show me dataset health", None, None), "deterministic"
    assert call is not None
    assert call.tool_name == "getDatasetHealth"


def test_routes_top_products(router):
    call = router.route("what are the top 10 products by revenue", None, None)
    assert call is not None
    assert call.tool_name == "getTopProducts"
    assert call.arguments.get("limit") == 10


def test_routes_top_products_default_limit(router):
    call = router.route("show top products", None, None)
    assert call is not None
    assert call.tool_name == "getTopProducts"
    assert call.arguments.get("limit") == 5


def test_routes_declining_products(router):
    call = router.route("which products are declining in sales", None, None)
    assert call is not None
    assert call.tool_name == "getDecliningProducts"


def test_routes_region_performance(router):
    call = router.route("compare region performance across zones", None, None)
    assert call is not None
    assert call.tool_name == "getRegionPerformance"


def test_routes_sales_summary(router):
    call = router.route("give me an overall sales summary", None, None)
    assert call is not None
    assert call.tool_name == "getSalesSummary"


def test_routes_list_attachments(router):
    call = router.route("list all attachments in workspace", None, None)
    assert call is not None
    assert call.tool_name == "listAttachments"


def test_routes_project_status(router):
    call = router.route("show project status update", None, "projects")
    assert call is not None
    assert call.tool_name == "getProjectStatus"


# ---------------------------------------------------------------------------
# Tool name filtering
# ---------------------------------------------------------------------------

def test_returns_none_when_tool_not_available(router):
    call = router.route("show top products", {"getSalesSummary"}, None)
    # getTopProducts not in available set → should return None
    assert call is None


def test_returns_call_when_tool_available(router):
    call = router.route("show top products", {"getTopProducts", "getSalesSummary"}, None)
    assert call is not None
    assert call.tool_name == "getTopProducts"


def test_no_match_returns_none(router):
    call = router.route("tell me a joke", {"getSalesSummary"}, None)
    assert call is None


# ---------------------------------------------------------------------------
# Limit extraction
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected_limit", [
    ("top 3 products", 3),
    ("show top 20 items", 20),
    ("top 100 products", 100),
    ("top products",  5),  # no number → default
])
def test_limit_extraction(router, text, expected_limit):
    call = router.route(text, None, None)
    if call and call.tool_name in {"getTopProducts", "getDecliningProducts"}:
        assert call.arguments.get("limit") == expected_limit


# ---------------------------------------------------------------------------
# Case insensitivity
# ---------------------------------------------------------------------------

def test_case_insensitive(router):
    call = router.route("DATASET HEALTH CHECK", None, None)
    assert call is not None
    assert call.tool_name == "getDatasetHealth"
