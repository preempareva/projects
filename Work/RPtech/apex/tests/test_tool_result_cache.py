"""Unit tests for ToolResultCache."""
import pytest

from services.tool_result_cache import ToolResultCache


@pytest.fixture
def cache(fake_redis):
    return ToolResultCache(redis_client=fake_redis, default_ttl=300)


# ---------------------------------------------------------------------------
# Basic get / set round-trip
# ---------------------------------------------------------------------------

def test_miss_returns_none(cache):
    result = cache.get("tenant1", "getTopProducts", {"limit": 5})
    assert result is None


def test_set_then_get(cache):
    payload = [{"product": "Widget", "revenue": 10000}]
    cache.set("tenant1", "getTopProducts", {"limit": 5}, payload)
    result = cache.get("tenant1", "getTopProducts", {"limit": 5})
    assert result == payload


def test_different_args_different_keys(cache):
    cache.set("tenant1", "getTopProducts", {"limit": 5}, ["five"])
    cache.set("tenant1", "getTopProducts", {"limit": 10}, ["ten"])
    assert cache.get("tenant1", "getTopProducts", {"limit": 5}) == ["five"]
    assert cache.get("tenant1", "getTopProducts", {"limit": 10}) == ["ten"]


def test_different_tenants_isolated(cache):
    cache.set("tenantA", "getSalesSummary", {}, {"total": 100})
    cache.set("tenantB", "getSalesSummary", {}, {"total": 999})
    assert cache.get("tenantA", "getSalesSummary", {})["total"] == 100
    assert cache.get("tenantB", "getSalesSummary", {})["total"] == 999


def test_argument_order_invariant(cache):
    """Same args in different insertion order should hit the same key."""
    cache.set("t1", "getTool", {"b": 2, "a": 1}, "value")
    result = cache.get("t1", "getTool", {"a": 1, "b": 2})
    assert result == "value"


# ---------------------------------------------------------------------------
# Invalidation
# ---------------------------------------------------------------------------

def test_invalidate_clears_matching_keys(cache):
    cache.set("tenant1", "getTopProducts", {"limit": 5}, ["data"])
    cache.invalidate("tenant1", "getTopProducts")
    assert cache.get("tenant1", "getTopProducts", {"limit": 5}) is None


def test_invalidate_does_not_affect_other_tools(cache):
    cache.set("tenant1", "getTopProducts", {}, ["top"])
    cache.set("tenant1", "getSalesSummary", {}, ["summary"])
    cache.invalidate("tenant1", "getTopProducts")
    assert cache.get("tenant1", "getSalesSummary", {}) == ["summary"]


# ---------------------------------------------------------------------------
# Resilience — Redis errors should not propagate
# ---------------------------------------------------------------------------

def test_broken_redis_get_returns_none():
    class BrokenRedis:
        def get(self, k): raise ConnectionError("redis down")
        def set(self, *a, **kw): raise ConnectionError("redis down")
        def setex(self, *a, **kw): raise ConnectionError("redis down")
        def keys(self, p): raise ConnectionError("redis down")
        def delete(self, *a): raise ConnectionError("redis down")

    cache = ToolResultCache(redis_client=BrokenRedis(), default_ttl=60)
    assert cache.get("t", "tool", {}) is None  # no exception raised


def test_broken_redis_set_is_silent():
    class BrokenRedis:
        def set(self, *a, **kw): raise ConnectionError("redis down")
        def setex(self, *a, **kw): raise ConnectionError("redis down")
        def get(self, k): raise ConnectionError()
        def keys(self, p): return []
        def delete(self, *a): pass

    cache = ToolResultCache(redis_client=BrokenRedis(), default_ttl=60)
    cache.set("t", "tool", {}, "data")  # should not raise
