"""LLM service — Ollama wrapper with robust JSON extraction, retry, and streaming."""
import json
import logging
import re
import subprocess
import time
from typing import Generator

import requests

logger = logging.getLogger("apex")

OLLAMA_BASE = "http://localhost:11434"


def ensure_ollama_running(timeout: int = 15) -> bool:
    """Start Ollama if not running; wait up to *timeout* seconds for it to respond."""
    try:
        requests.get(f"{OLLAMA_BASE}/api/version", timeout=2)
        logger.info("[LLM] Ollama already running.")
        return True
    except requests.exceptions.RequestException:
        pass

    logger.info("[LLM] Ollama not detected — attempting to start 'ollama serve' ...")
    try:
        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
    except FileNotFoundError:
        logger.warning("[LLM] 'ollama' executable not found on PATH. Install Ollama to enable local AI.")
        return False
    except Exception as exc:  # noqa: BLE001
        logger.warning("[LLM] Could not start Ollama: %s", exc)
        return False

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            requests.get(f"{OLLAMA_BASE}/api/version", timeout=2)
            logger.info("[LLM] Ollama started successfully.")
            return True
        except requests.exceptions.RequestException:
            time.sleep(1)

    logger.warning("[LLM] Ollama did not become ready within %ds.", timeout)
    return False


# ── JSON extraction strategies ────────────────────────────────────────────────

def _extract_json(raw: str) -> dict:
    """4-strategy fallback chain: direct → code fence → balanced brace → flat regex."""
    raw = (raw or "").strip()

    # 1. Direct parse
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        pass

    # 2. Strip code fences
    fence_match = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", raw, re.IGNORECASE)
    if fence_match:
        try:
            return json.loads(fence_match.group(1))
        except (json.JSONDecodeError, ValueError):
            pass

    # 3. Balanced-brace extraction
    start = raw.find("{")
    if start != -1:
        depth = 0
        for i, ch in enumerate(raw[start:], start):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(raw[start : i + 1])
                    except (json.JSONDecodeError, ValueError):
                        break

    # 4. Flat key-value regex (last resort for simple {"k":"v"} patterns)
    flat_match = re.search(r'\{[^{}]*"tool_name"\s*:\s*"([^"]+)"[^{}]*\}', raw)
    if flat_match:
        try:
            return json.loads(flat_match.group(0))
        except (json.JSONDecodeError, ValueError):
            pass

    raise ValueError(f"Could not extract JSON from LLM output (len={len(raw)}): {raw[:300]}")


# ── LLMService ────────────────────────────────────────────────────────────────

class LLMService:
    def __init__(self, model: str, api_url: str, timeout: int = 30, max_retries: int = 2):
        self.model = model
        self.api_url = api_url
        self.timeout = timeout
        self.max_retries = max_retries

    # ── text generation ───────────────────────────────────────────────────────

    def generate_text(self, prompt: str, temperature: float = 0.0, max_tokens: int = 400) -> str:
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        for attempt in range(self.max_retries + 1):
            try:
                response = requests.post(self.api_url, json=payload, timeout=self.timeout)
                response.raise_for_status()
                return (response.json().get("response") or "").strip()
            except requests.exceptions.RequestException as exc:
                if attempt == self.max_retries:
                    logger.warning("[LLM] Unreachable after %d attempts: %s", attempt + 1, exc)
                    if "JSON" in prompt.upper() or "TOOL" in prompt.upper():
                        return '{"tool": "none", "reason": "offline"}'
                    return (
                        "Assistant is currently in Offline Mode (Ollama not detected). "
                        "Please start Ollama to enable full AI capabilities."
                    )
                wait = 0.5 * (attempt + 1)
                logger.debug("[LLM] Attempt %d failed, retrying in %.1fs", attempt + 1, wait)
                time.sleep(wait)
        return ""  # unreachable but satisfies type checker

    # ── JSON generation ───────────────────────────────────────────────────────

    def generate_json(self, prompt: str) -> dict:
        raw = self.generate_text(prompt, temperature=0.0, max_tokens=200)
        return _extract_json(raw)

    # ── streaming ─────────────────────────────────────────────────────────────

    def generate_stream(self, prompt: str, temperature: float = 0.7) -> Generator[str, None, None]:
        """Yield text tokens one at a time from Ollama's streaming API."""
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": True,
            "options": {"temperature": temperature},
        }
        try:
            with requests.post(self.api_url, json=payload, stream=True, timeout=60) as r:
                r.raise_for_status()
                for line in r.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                        token = data.get("response") or data.get("token") or ""
                        if token:
                            yield token
                    except (json.JSONDecodeError, ValueError):
                        continue
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            logger.warning("[LLM] Stream connection error: %s", exc)
            yield "[OFFLINE MODE] Ollama is offline. Please start Ollama on port 11434."
        except Exception as exc:
            logger.error("[LLM] Stream error: %s", exc)
            yield f"[Error] Streaming failed: {exc}"
