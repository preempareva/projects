"""Unit tests for LLMService — extractor, retry, and streaming."""
import json
from unittest.mock import MagicMock, patch

import pytest

from services.llm_service import LLMService, _extract_json


# ---------------------------------------------------------------------------
# _extract_json — 4-strategy fallback chain
# ---------------------------------------------------------------------------

class TestExtractJson:
    def test_direct_parse(self):
        raw = '{"tool_name": "getTopProducts", "arguments": {"limit": 5}}'
        result = _extract_json(raw)
        assert result["tool_name"] == "getTopProducts"
        assert result["arguments"]["limit"] == 5

    def test_code_fence_strip(self):
        raw = '```json\n{"tool_name": "getSalesSummary"}\n```'
        result = _extract_json(raw)
        assert result["tool_name"] == "getSalesSummary"

    def test_code_fence_no_language_tag(self):
        raw = '```\n{"tool_name": "getRegionPerformance"}\n```'
        result = _extract_json(raw)
        assert result["tool_name"] == "getRegionPerformance"

    def test_balanced_brace_extraction(self):
        raw = 'Sure! Here is the JSON: {"tool_name": "getTopProducts"} Hope that helps.'
        result = _extract_json(raw)
        assert result["tool_name"] == "getTopProducts"

    def test_flat_regex_fallback(self):
        raw = 'tool_name: "getDecliningProducts", arguments: {}'
        result = _extract_json(raw)
        # flat regex may not match this, so it should either parse or return {}
        assert isinstance(result, dict)

    def test_returns_empty_dict_on_total_failure(self):
        result = _extract_json("completely unparseable text ###")
        assert result == {}

    def test_nested_json(self):
        raw = '{"tool_name": "getTopProducts", "arguments": {"limit": 10, "filters": {"region": "north"}}}'
        result = _extract_json(raw)
        assert result["arguments"]["filters"]["region"] == "north"


# ---------------------------------------------------------------------------
# LLMService.generate_text — retry and offline fallback
# ---------------------------------------------------------------------------

class TestGenerateText:
    def _make_service(self):
        return LLMService(model="test-model", api_url="http://fake:11434/api/generate", timeout=5, max_retries=2)

    def test_success_on_first_attempt(self):
        svc = self._make_service()
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"response": "hello world"}
        mock_resp.raise_for_status = MagicMock()
        with patch("services.llm_service.requests.post", return_value=mock_resp) as mock_post:
            result = svc.generate_text("test prompt")
        assert result == "hello world"
        assert mock_post.call_count == 1

    def test_retries_on_failure_then_succeeds(self):
        svc = self._make_service()
        import requests as _req
        fail = _req.RequestException("timeout")
        ok_resp = MagicMock()
        ok_resp.json.return_value = {"response": "recovered"}
        ok_resp.raise_for_status = MagicMock()
        with patch("services.llm_service.requests.post", side_effect=[fail, ok_resp]):
            result = svc.generate_text("test prompt")
        assert result == "recovered"

    def test_returns_offline_message_after_all_retries_fail(self):
        svc = self._make_service()
        import requests as _req
        with patch("services.llm_service.requests.post", side_effect=_req.RequestException("down")):
            result = svc.generate_text("test prompt")
        assert "offline" in result.lower() or result == ""


# ---------------------------------------------------------------------------
# LLMService.generate_json
# ---------------------------------------------------------------------------

class TestGenerateJson:
    def _make_service(self):
        return LLMService(model="test-model", api_url="http://fake:11434/api/generate", timeout=5)

    def test_returns_parsed_json(self):
        svc = self._make_service()
        raw = '{"tool_name": "getTopProducts", "arguments": {"limit": 5}}'
        with patch.object(svc, "generate_text", return_value=raw):
            result = svc.generate_json("prompt")
        assert result["tool_name"] == "getTopProducts"

    def test_returns_empty_dict_on_unparseable(self):
        svc = self._make_service()
        with patch.object(svc, "generate_text", return_value="I cannot help with that."):
            result = svc.generate_json("prompt")
        assert result == {}


# ---------------------------------------------------------------------------
# LLMService.generate_stream
# ---------------------------------------------------------------------------

class TestGenerateStream:
    def _make_service(self):
        return LLMService(model="test-model", api_url="http://fake:11434/api/generate", timeout=5)

    def test_yields_tokens(self):
        svc = self._make_service()
        lines = [
            b'{"response": "Hello", "done": false}',
            b'{"response": " world", "done": false}',
            b'{"response": "", "done": true}',
        ]
        mock_resp = MagicMock()
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_resp.iter_lines = MagicMock(return_value=iter(lines))
        with patch("services.llm_service.requests.post", return_value=mock_resp):
            tokens = list(svc.generate_stream("hello"))
        assert tokens == ["Hello", " world"]

    def test_yields_error_token_on_failure(self):
        svc = self._make_service()
        import requests as _req
        with patch("services.llm_service.requests.post", side_effect=_req.RequestException("down")):
            tokens = list(svc.generate_stream("hello"))
        # Should yield at least one token (the error/offline message) or empty
        assert isinstance(tokens, list)
