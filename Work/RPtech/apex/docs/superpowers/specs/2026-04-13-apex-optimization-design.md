# Apex Optimization — Design Spec
**Date:** 2026-04-13  
**Scope:** Option B — Full Layer Optimization  
**Constraint:** No paid external services. Ollama (local) remains the LLM backend.

---

## 1. Goals

| Goal | Metric |
|------|--------|
| Reduce chat response time | < 2s for cached, < 5s for fresh LLM summarization |
| Eliminate LLM routing latency | Tool selection deterministic (< 5ms) |
| Harden security | No credentials in code, SQL injection protection, OTP rate limiting |
| Reliable LLM output | Zero unhandled JSON parse failures |
| Maintainable codebase | app.py split into blueprints, test coverage on critical paths |
| Better error UX | No silent failures in chat or routes |

---

## 2. Architecture Changes

### 2.1 Blueprint Split (app.py → 6 blueprints)

Current: single `app.py` at 2,700 lines handling all routes, helpers, initialization.

Target structure:
```
apex/
├── app.py              # App factory only (~150 lines)
├── config.py           # Config class, env validation, secrets loading
├── extensions.py       # Redis, limiter, shared extension init
├── blueprints/
│   ├── auth.py         # /login, /logout, /send_otp
│   ├── projects.py     # /projects/*
│   ├── workspace.py    # /workspace/* routes
│   ├── assistant.py    # /assistant/chat, /sales/chat, /sales/upload
│   ├── sap.py          # /query, /stream, /workspace/sap_reports/*
│   └── tools_bp.py     # /tools/*
└── errors.py           # Global error handlers
```

**App factory pattern:**
```python
def create_app(config=None):
    app = Flask(__name__)
    app.config.from_object(config or Config())
    init_extensions(app)
    register_blueprints(app)
    register_error_handlers(app)
    return app
```

All service initialization (LLMService, SalesContextFactory, etc.) moves into `extensions.py` and is accessed via `current_app.extensions` or `g`. No global state outside factory.

### 2.2 Config & Secrets

New `config.py` with a `Config` class that:
- Loads all env vars at startup
- Validates required vars exist and are non-empty (fail fast with clear error, not silent None)
- Exposes typed properties (no raw `os.getenv()` scattered through 2,700 lines)

```python
class Config:
    FLASK_SECRET_KEY: str        # required
    REDIS_HOST: str              # default: localhost
    REDIS_PORT: int              # default: 6379
    HANA_HOST: str               # required
    HANA_PASSWORD: str           # required, never logged
    OLLAMA_API_URL: str          # default: http://localhost:11434/api/generate
    OLLAMA_MODEL: str            # default: qwen2.5:7b
    SMTP_HOST: str               # required for OTP
    JWT_EXPIRY: int              # default: 1382400
```

Validation on startup: if a required var is missing, print a clear error and exit — not a cryptic 500 at runtime.

---

## 3. Performance Optimization

### 3.1 Remove LLM from Tool Routing Hot Path

**Current flow (every chat message):**
1. InputParser.parse() — fast (~1ms)
2. ModuleRouter.route() — fast (~1ms)  
3. **Ollama tool selection** — slow (~1,000–3,000ms)
4. Tool execution — fast (~10–100ms)
5. **Ollama summarization** — slow (~1,000–3,000ms)

**Target flow:**
1. InputParser.parse() — fast
2. ModuleRouter.route() — fast
3. **DeterministicRouter.select()** — fast (~5ms), Ollama only on ambiguous fallback
4. Tool execution — fast
5. Ollama summarization — unavoidable (natural language), but cached if same query

**DeterministicRouter design:**

```python
class DeterministicRouter:
    """
    Selects tool without LLM.
    Returns (ToolCall, confidence: "high" | "low").
    If confidence == "low", caller may optionally invoke LLM as fallback.
    """
    def select(self, parsed_context: ParsedInputContext, 
               available_tools: list[ToolDefinition],
               module: str) -> tuple[ToolCall | None, str]:
        # 1. Honor parsed_context.intent_hint if present (already set by InputParser)
        # 2. Match against per-module keyword ruleset (expanded from existing fallback logic)
        # 3. Score all matching tools by keyword overlap + priority weight
        # 4. Return highest scorer if score > threshold, else (None, "low")
```

The existing keyword fallback in orchestrator_v2.py is promoted to the primary path. LLM tool selection becomes the rare fallback, not the default.

**When LLM tool selection still fires:**
- No keyword match and confidence == "low"
- Multi-step planner queries (root cause analysis, cross-module)
- Estimated: < 5% of production queries

### 3.2 Redis Result Cache

Cache layer sits between the orchestrator and tool execution:

```python
class ToolResultCache:
    def key(self, tenant_id, tool_name, arguments) -> str:
        args_hash = hashlib.md5(json.dumps(arguments, sort_keys=True).encode()).hexdigest()[:8]
        return f"tool:{tenant_id}:{tool_name}:{args_hash}"
    
    def get(self, key) -> ToolResult | None: ...
    def set(self, key, result, ttl=300): ...   # 5-minute TTL
    def invalidate_tenant(self, tenant_id): ...  # on data upload
```

**TTL strategy:**
- Sales tool results: 5 minutes (data rarely changes mid-session)
- Dataset health: 10 minutes
- Project status: 2 minutes (more dynamic)
- Invalidated on any `/sales/upload` for that tenant

**LLM summarization cache:**
- Key: `summary:{tenant_id}:{tool_name}:{args_hash}:{answer_hash}`
- TTL: 10 minutes
- Same query asked twice in a session → instant answer

### 3.3 Model Upgrade: qwen2.5:7b

Replace `mistral:7b-instruct-q4_K_M` with `qwen2.5:7b`.

Reasons:
- Better structured JSON output (fewer parse failures, critical for tool selection fallback)
- Better instruction following for the summarization prompt format
- Same hardware requirements, marginally faster on repeated prompts due to KV cache
- Still fully local, zero cost

Config: `OLLAMA_MODEL=qwen2.5:7b` in `.env`. No code change needed beyond config.

### 3.4 Streaming Response (Chat UX)

The `/assistant/chat` endpoint currently waits for full LLM response before returning.

Change: stream the summarization token-by-token via Server-Sent Events. Tool execution result (data, chart) is sent immediately as the first SSE event. LLM summary streams after.

```
SSE stream:
  event: tool_result   → {data, visualization_config, tool_used, elapsed_ms}
  event: token         → "Here are..." (repeated per token)
  event: done          → {follow_up_suggestions, warnings, next_actions}
```

Frontend `workspaceShellV2.js` already has partial SSE support — extend it to handle this event protocol.

---

## 4. Security Hardening

### 4.1 Input Sanitization for HANA Prompts

User input is currently embedded raw into LLM prompts that generate SQL. While the HANA WHERE clause filters by user, prompt injection is still a risk.

Fix: sanitize user input before embedding in any LLM prompt:

```python
def sanitize_for_prompt(user_input: str) -> str:
    # Remove prompt-breaking patterns
    cleaned = user_input.strip()
    cleaned = re.sub(r'\{[^}]*\}', '', cleaned)   # remove {template vars}
    cleaned = re.sub(r'[\r\n]+', ' ', cleaned)      # collapse newlines
    return cleaned[:500]                             # hard cap at 500 chars
```

Applied in: `execute_hana_query_flow()`, `TOOL_SELECTION_PROMPT`, `SUMMARIZATION_PROMPT`.

### 4.2 OTP Rate Limiting

`/send_otp` has no rate limiting. Brute-force risk.

Add Flask-Limiter (free, no external service):
```python
limiter = Limiter(get_remote_address, app=app, default_limits=["200/day"])

@auth_bp.route("/send_otp", methods=["POST"])
@limiter.limit("5/minute;20/hour")
def send_otp(): ...
```

Also add: `/login` limited to `10/minute` per IP.

### 4.3 TLS Fix

`sap_api_service.py` uses `verify=False` for SAP report requests. This silences SSL warnings and logs a security warning.

Fix: add `REQUESTS_CA_BUNDLE` config or allow explicit `verify=False` only when `SAP_VERIFY_TLS=false` is explicitly set in `.env`, with a startup warning logged.

### 4.4 Secrets Audit

Add startup check: if any credential (`HANA_PASSWORD`, `C4C_PASSWORD`, `FLASK_SECRET_KEY`) equals a known default or placeholder value, log a `CRITICAL` warning and optionally refuse to start in production mode.

```python
KNOWN_WEAK_SECRETS = {"super-secret-key", "password", "changeme", ""}
if Config.FLASK_SECRET_KEY in KNOWN_WEAK_SECRETS:
    logger.critical("FLASK_SECRET_KEY is a known weak value — rotate immediately")
```

---

## 5. LLM Reliability

### 5.1 Robust JSON Extractor

Replace the current naive parser in `llm_service.py`:

```python
# Current (fragile):
start = raw.find("{")
end = raw.rfind("}")
return json.loads(raw[start:end + 1])
```

New `extract_json(raw: str) -> dict` with fallback chain:

1. **Direct parse:** `json.loads(raw.strip())`
2. **First-object extraction:** find first `{...}` balanced block via brace counting
3. **Code fence extraction:** strip ` ```json ... ``` ` wrapper and retry
4. **Regex extraction:** `re.search(r'\{[^{}]+\}', raw)` for flat objects
5. **Raise `LLMParseError`** with full raw response logged at DEBUG level

Applied in `generate_json()`. All callers already handle exceptions — they get a proper typed error now instead of a cryptic `ValueError`.

### 5.2 Response Schema Validation

After JSON extraction, validate the tool selection response:

```python
@dataclass
class ToolSelectionResponse:
    tool_name: str
    arguments: dict = field(default_factory=dict)
    
def validate_tool_selection(raw: dict, available_tools: set[str]) -> ToolSelectionResponse:
    if "tool_name" not in raw:
        raise LLMParseError("missing tool_name")
    if raw["tool_name"] not in available_tools:
        raise LLMParseError(f"unknown tool: {raw['tool_name']}")
    return ToolSelectionResponse(**raw)
```

Unknown tool names → fallback to DeterministicRouter, not a 500 error.

### 5.3 Retry with Backoff

Ollama can be temporarily overloaded. Add one retry with 500ms backoff:

```python
def generate_text(self, prompt, temperature=0.0, max_tokens=400, retries=1) -> str:
    for attempt in range(retries + 1):
        try:
            response = requests.post(self.api_url, json=payload, timeout=10)
            response.raise_for_status()
            return response.json().get("response", "").strip()
        except requests.RequestException as e:
            if attempt < retries:
                time.sleep(0.5)
                continue
            return self._offline_fallback(prompt)
```

Timeout raised from 5s to 10s (qwen2.5:7b can be slower on first token).

---

## 6. Error Handling

### 6.1 Global Error Handler

New `errors.py`:

```python
@app.errorhandler(Exception)
def handle_exception(e):
    trace_id = str(uuid.uuid4())[:8]
    logger.error(f"[{trace_id}] Unhandled exception", exc_info=True)
    if request.path.startswith("/assistant") or request.path.startswith("/sales/chat"):
        return jsonify({
            "answer": "Something went wrong. Please try again.",
            "error": str(e) if app.debug else "internal_error",
            "trace_id": trace_id
        }), 500
    return jsonify({"error": "internal_error", "trace_id": trace_id}), 500
```

Chat endpoints return a user-friendly message instead of a raw 500. Non-chat endpoints return structured JSON. In debug mode, the real error is included.

### 6.2 Service-Level Error Wrapping

Wrap the most critical service calls (HANA query, Ollama call, DuckDB query) with try/except that return structured error results rather than raising:

```python
# In orchestrator
try:
    tool_result = self.execute_tool(tool_call)
except Exception as e:
    tool_result = ToolResult.error(tool_call.tool_name, str(e))
    
# ToolResult.error() is a new factory method:
@classmethod
def error(cls, tool_name, message) -> "ToolResult":
    return cls(tool_name=tool_name, success=False, data=[], 
               error=message, rows_returned=0, elapsed_ms=0)
```

---

## 7. Test Coverage

### 7.1 Target Test Files

```
tests/
├── unit/
│   ├── test_deterministic_router.py    # All keyword → tool mappings
│   ├── test_input_parser.py            # Date parsing, limit extraction, region detection
│   ├── test_module_router.py           # All module keyword mappings
│   ├── test_llm_service.py             # JSON extraction fallback chain (mocked Ollama)
│   └── test_tool_result_cache.py       # Cache key generation, TTL, invalidation
├── integration/
│   ├── test_chat_flow.py               # Full chat: input → route → tool → response
│   ├── test_sales_repository.py        # DuckDB queries (in-memory fixture)
│   ├── test_sap_api_service.py         # Existing — keep and extend
│   └── test_workspace_routes.py        # Existing — keep and extend
└── conftest.py                         # Shared fixtures: in-memory DuckDB, mock LLM
```

### 7.2 Test Fixtures

`conftest.py` provides:
- `in_memory_repo`: SalesRepository backed by `:memory:` DuckDB with seed data
- `mock_llm`: LLMService stub that returns configurable JSON without Ollama
- `test_client`: Flask test client using the app factory
- `tenant_id`: Fixed test tenant UUID

### 7.3 Coverage Targets

| Component | Target Coverage |
|-----------|----------------|
| DeterministicRouter | 95% (critical path, pure logic) |
| InputParser | 90% |
| ModuleRouter | 90% |
| LLMService JSON extraction | 100% (all fallback branches) |
| ToolResultCache | 90% |
| Chat flow (integration) | Core paths covered |

---

## 8. Implementation Sequence

Order matters — each phase is independently deployable:

| Phase | What | Why First |
|-------|------|-----------|
| 1 | Config.py + Blueprint split | Foundation — everything else builds on clean structure |
| 2 | DeterministicRouter + ToolResultCache | Biggest performance win, no dependencies on phase 1 details |
| 3 | Robust JSON extractor + retry | Reliability — fixes silent failures |
| 4 | Error handlers + global exception handler | Safety net before adding more features |
| 5 | Security (rate limiting, input sanitization, secrets audit) | Can run in parallel with 3-4 |
| 6 | Streaming SSE chat | Frontend UX improvement |
| 7 | Test suite | Written alongside each phase, formalized here |
| 8 | Model upgrade (qwen2.5:7b) | Last — validate behavior with new tests first |

---

## 9. What We Are NOT Doing

- No database migrations system (DuckDB schema is stable, not worth the overhead now)
- No async Flask / FastAPI rewrite (too much risk to SAP integrations)
- No frontend framework (vanilla JS stays, only SSE extension)
- No paid services, no external APIs beyond what already exists
- No pagination refactor (follow-up memory pattern is sufficient for now)
- No PowerBI service changes (low usage, stable)

---

## 10. Files Changed Summary

| File | Change Type |
|------|-------------|
| `app.py` | Shrink to factory (~150 lines) |
| `config.py` | New — config class + validation |
| `extensions.py` | New — shared extension init |
| `errors.py` | New — global error handlers |
| `blueprints/auth.py` | New — extracted from app.py |
| `blueprints/projects.py` | New — extracted from app.py |
| `blueprints/workspace.py` | New — extracted from app.py |
| `blueprints/assistant.py` | New — extracted from app.py |
| `blueprints/sap.py` | New — extracted from app.py |
| `blueprints/tools_bp.py` | New — extracted from app.py |
| `agent/deterministic_router.py` | New — promoted from orchestrator fallback |
| `agent/orchestrator_v2.py` | Modify — DeterministicRouter as primary |
| `services/llm_service.py` | Modify — robust JSON extractor, retry, streaming |
| `services/tool_result_cache.py` | New — Redis cache wrapper |
| `agent/prompts.py` | Modify — add sanitize_for_prompt() |
| `static/js/workspaceShellV2.js` | Modify — extend SSE event handling |
| `tests/unit/*.py` | New — 5 unit test files |
| `tests/integration/*.py` | New/extend — 4 integration test files |
| `tests/conftest.py` | New — shared fixtures |
| `.env` | Modify — add OLLAMA_MODEL, SAP_VERIFY_TLS |
