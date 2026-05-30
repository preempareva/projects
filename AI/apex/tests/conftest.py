"""Shared pytest fixtures for Apex unit tests."""
import sys
import os
import types

import pytest

# ---------------------------------------------------------------------------
# Ensure apex/ root is on sys.path so imports like `from agent.x import X`
# resolve without installing the package.
# ---------------------------------------------------------------------------
APEX_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if APEX_ROOT not in sys.path:
    sys.path.insert(0, APEX_ROOT)

# ---------------------------------------------------------------------------
# Stub heavy optional dependencies before any apex module is imported so
# tests run in lightweight CI environments without HANA / Redis / torch.
# ---------------------------------------------------------------------------

def _stub_module(name: str, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules.setdefault(name, mod)
    return mod


# hdbcli
_stub_module("hdbcli")
_stub_module("hdbcli.dbapi", connect=lambda *a, **kw: None)

# redis
class _FakeRedis:
    def __init__(self, *a, **kw): self._store = {}
    def get(self, k): return self._store.get(k)
    def set(self, k, v, ex=None): self._store[k] = v
    def setex(self, k, t, v): self._store[k] = v
    def delete(self, *keys):
        for k in keys: self._store.pop(k, None)
    def keys(self, pattern="*"): return list(self._store.keys())
    def ping(self): return True
    def exists(self, k): return k in self._store
    def expire(self, k, t): pass
    def hset(self, n, k=None, v=None, mapping=None): pass
    def hget(self, n, k): return None
    def hgetall(self, n): return {}
    def lrange(self, k, s, e): return []
    def rpush(self, k, *v): pass
    def ltrim(self, k, s, e): pass

_redis_mod = _stub_module("redis")
_redis_mod.Redis = _FakeRedis
_redis_mod.StrictRedis = _FakeRedis

class _FakeConnectionError(Exception): pass
_redis_mod.ConnectionError = _FakeConnectionError
_stub_module("redis.exceptions", ConnectionError=_FakeConnectionError)

# sentence_transformers
class _FakeEncoder:
    def encode(self, texts, **kw):
        import numpy as np
        n = len(texts) if isinstance(texts, list) else 1
        return np.zeros((n, 384))

_st_mod = _stub_module("sentence_transformers")
_st_mod.SentenceTransformer = lambda *a, **kw: _FakeEncoder()

# numpy (lightweight stub if not installed)
try:
    import numpy  # noqa: F401
except ImportError:
    np_mod = _stub_module("numpy")
    np_mod.zeros = lambda shape: [[0.0] * shape[-1]]
    np_mod.array = lambda x: x
    np_mod.dot = lambda a, b: 0.0
    np_mod.linalg = types.SimpleNamespace(norm=lambda x: 1.0)

# openpyxl / pandas (only needed for xlsx loading in user_service)
_stub_module("openpyxl")
_stub_module("pandas")


@pytest.fixture
def fake_redis():
    return _FakeRedis()
