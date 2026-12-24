# Apex Optimization — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Optimize Apex for speed, reliability, security, and maintainability without paid external services.

**Architecture:** Split 2,700-line app.py into focused Flask blueprints; promote keyword-based tool routing to primary path (removing LLM from hot path); add Redis result caching; harden JSON parsing, error handling, and auth security; add test coverage on critical paths.

**Tech Stack:** Flask, DuckDB, Redis, Ollama (qwen2.5:7b), Python 3.13, pytest, flask-limiter

**Spec:** `docs/superpowers/specs/2026-04-13-apex-optimization-design.md`

---

## File Map

**New files:**
- `apex/config.py` — Config class, env validation, secrets audit
- `apex/extensions.py` — RedisFallback, service singletons, init_extensions()
- `apex/helpers.py` — Session helpers: get_sales_stack(), get_sales_workspace_identity(), get_sales_module_config()
- `apex/errors.py` — Global Flask error handlers
- `apex/blueprints/__init__.py` — Empty package marker
- `apex/blueprints/auth.py` — /login, /send_otp, /logout, /get_kpi, /get_user_details
- `apex/blueprints/home.py` — /, /get_designations, /save_source, /get_source_settings, /special_query
- `apex/blueprints/projects.py` — /projects/*
- `apex/blueprints/workspace.py` — /workspace/*, /powerbi/*
- `apex/blueprints/assistant.py` — /assistant/chat, /sales/chat, /sales/upload, /sales/health, /sales/tools
- `apex/blueprints/sap.py` — /query, /stream, /workspace/sap_reports/*
- `apex/blueprints/tools_bp.py` — /tools/*
- `apex/agent/deterministic_router.py` — Keyword-based tool selection (no LLM)
- `apex/services/tool_result_cache.py` — Redis cache for tool results

**Modified files:**
- `apex/app.py` — Shrink to ~150-line factory
- `apex/agent/orchestrator_v2.py` — Use DeterministicRouter as primary, LLM as fallback
- `apex/services/llm_service.py` — Robust JSON extractor, retry, streaming
- `apex/models/schemas.py` — Add ToolResult.error() classmethod
- `apex/agent/prompts.py` — Add sanitize_for_prompt()
- `apex/requirements.txt` — Add flask-limiter
- `apex/.env` — Add OLLAMA_MODEL, SAP_VERIFY_TLS

**Test files:**
- `apex/tests/conftest.py` — Shared fixtures
- `apex/tests/unit/test_deterministic_router.py`
- `apex/tests/unit/test_llm_service.py`
- `apex/tests/unit/test_tool_result_cache.py`
- `apex/tests/unit/test_input_parser.py`
- `apex/tests/integration/test_chat_flow.py`

---

## Task 1: Config Class

**Files:**
- Create: `apex/config.py`

- [ ] **Step 1: Create config.py**

```python
# apex/config.py
import os
import sys
import logging
import tempfile

logger = logging.getLogger("apex")

KNOWN_WEAK_SECRETS = {"super-secret-key", "password", "changeme", "secret", "dev-secret", ""}


class Config:
    def __init__(self):
        self.FLASK_SECRET_KEY = self._require("FLASK_SECRET_KEY")
        self.REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
        self.REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
        self.REDIS_DB = int(os.getenv("REDIS_DB", "0"))
        self.REDIS_EXPIRY = int(os.getenv("REDIS_EXPIRY", "86400"))
        self.JWT_EXPIRY = int(os.getenv("JWT_EXPIRY", "1382400"))
        self.HANA_HOST = os.getenv("HANA_HOST", "")
        self.HANA_PORT = int(os.getenv("HANA_PORT", "30015"))
        self.HANA_USER = os.getenv("HANA_USER", "")
        self.HANA_PASSWORD = os.getenv("HANA_PASSWORD", "")
        self.SMTP_HOST = os.getenv("SMTP_HOST", "")
        self.SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
        self.SMTP_FROM = os.getenv("SMTP_FROM", "")
        self.OLLAMA_API_URL = os.getenv("OLLAMA_API_URL", "http://localhost:11434/api/generate")
        self.OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
        self.C4C_USERNAME = os.getenv("C4C_USERNAME", "")
        self.C4C_PASSWORD = os.getenv("C4C_PASSWORD", "")
        self.SAP_VERIFY_TLS = os.getenv("SAP_VERIFY_TLS", "true").lower() != "false"
        self.SALES_DB_ROOT = os.getenv(
            "APEX_SALES_DB_ROOT",
            os.path.join(tempfile.gettempdir(), "apex_sales_workspaces"),
        )
        self.PROJECT_REGISTRY_DB = os.getenv("APEX_PROJECT_REGISTRY_DB", "")
        self._audit_weak_secrets()

    def _require(self, name: str) -> str:
        val = os.getenv(name, "")
        if not val:
            print(f"[Config] FATAL: Required env var {name!r} is not set.", file=sys.stderr)
            sys.exit(1)
        return val

    def _audit_weak_secrets(self) -> None:
        if self.FLASK_SECRET_KEY in KNOWN_WEAK_SECRETS:
            logger.critical(
                "FLASK_SECRET_KEY is a known weak value — rotate immediately before deploying."
            )
```

- [ ] **Step 2: Verify config loads without crashing** (requires .env to exist)

```bash
cd apex && python -c "from dotenv import load_dotenv; load_dotenv(); from config import Config; c = Config(); print('OK', c.OLLAMA_MODEL)"
```

Expected: `OK qwen2.5:7b` (or current model name — no crash)

- [ ] **Step 3: Commit**

```bash
cd apex && git add config.py && git commit -m "feat: add Config class with env validation and secrets audit"
```

---

## Task 2: Extensions Module

**Files:**
- Create: `apex/extensions.py`

Extract `RedisFallback` and all service singletons out of `app.py` into a module that blueprints can import.

- [ ] **Step 1: Create extensions.py**

```python
# apex/extensions.py
import fnmatch
import os

import redis

from services.llm_service import LLMService
from services.project_registry_service import ProjectRegistryService
from services.sales_context_service import SalesContextFactory
from services.sap_api_service import SapApiService
from services.tool_result_cache import ToolResultCache
from services.visualization_service import VisualizationService
from services.workspace_manifest_service import WorkspaceManifestService

# -- Populated by init_extensions() --
redis_client = None
rag_redis_client = None
sales_llm = None
sales_visualization_service = None
sales_context_factory = None
workspace_manifest_service = None
project_registry_service = None
sap_api_service = None
tool_result_cache = None


class RedisFallback:
    """Redis wrapper that falls back to an in-memory dict when Redis is unavailable."""

    def __init__(self, host="localhost", port=6379, db=0, decode=True):
        self._cache: dict = {}
        self.enabled = False
        try:
            self.client = redis.StrictRedis(
                host=host, port=port, db=db,
                decode_responses=decode,
                socket_connect_timeout=1,
            )
            self.client.ping()
            self.enabled = True
            print(f"[Redis] Connected at {host}:{port}")
        except Exception as e:
            print(f"[Redis] Unavailable ({e}). Using in-memory fallback.")

    def get(self, key):
        if self.enabled:
            try:
                return self.client.get(key)
            except Exception:
                pass
        return self._cache.get(key)

    def set(self, key, value, ex=None):
        if self.enabled:
            try:
                return self.client.set(key, value, ex=ex)
            except Exception:
                pass
        self._cache[key] = value
        return True

    def delete(self, key):
        if self.enabled:
            try:
                return self.client.delete(key)
            except Exception:
                pass
        self._cache.pop(key, None)

    def keys(self, pattern):
        if self.enabled:
            try:
                return self.client.keys(pattern)
            except Exception:
                pass
        return [k for k in self._cache if fnmatch.fnmatch(k, pattern)]


def init_extensions(app, config) -> None:
    """Initialise all service singletons. Called once from the app factory."""
    global redis_client, rag_redis_client, sales_llm, sales_visualization_service
    global sales_context_factory, workspace_manifest_service, project_registry_service
    global sap_api_service, tool_result_cache

    redis_client = RedisFallback(
        host=config.REDIS_HOST, port=config.REDIS_PORT,
        db=config.REDIS_DB, decode=True,
    )
    rag_redis_client = RedisFallback(
        host=config.REDIS_HOST, port=config.REDIS_PORT,
        db=config.REDIS_DB, decode=False,
    )
    sales_llm = LLMService(model=config.OLLAMA_MODEL, api_url=config.OLLAMA_API_URL)
    sales_visualization_service = VisualizationService()
    os.makedirs(config.SALES_DB_ROOT, exist_ok=True)

    registry_db = config.PROJECT_REGISTRY_DB or os.path.join(
        app.root_path, "data", "project_registry.duckdb"
    )
    sales_context_factory = SalesContextFactory(
        db_root=config.SALES_DB_ROOT,
        llm_service=sales_llm,
        visualization_service=sales_visualization_service,
    )
    workspace_manifest_service = WorkspaceManifestService()
    project_registry_service = ProjectRegistryService(registry_db)
    sap_api_service = SapApiService()
    tool_result_cache = ToolResultCache(redis_client, default_ttl=300)
```

- [ ] **Step 2: Verify import works**

```bash
cd apex && python -c "from extensions import RedisFallback; print('OK')"
```

Expected: `OK` (or Redis connection message then OK)

- [ ] **Step 3: Commit**

```bash
cd apex && git add extensions.py && git commit -m "feat: add extensions module with RedisFallback and service singletons"
```

---

## Task 3: Helpers Module

**Files:**
- Create: `apex/helpers.py`

Move session/workspace helpers from `app.py` lines 246–347 into a standalone module. Blueprints import from here instead of from app.

- [ ] **Step 1: Create helpers.py**

```python
# apex/helpers.py
import os
import re
import uuid

from flask import session

import extensions as ext
from models.module_config import ModuleConfig
from services.workspace_state_service import WorkspaceStateService


def _sanitize_sales_key(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return normalized or "anonymous"


def _get_project_owner_identity() -> tuple[str, str]:
    user_type = session.get("user_type")
    user_value = session.get("user") or ""

    if user_type == "authenticated" and user_value:
        return f"user-{_sanitize_sales_key(user_value)}", user_value

    if user_type == "guest":
        guest_token = session.get("sales_guest_token")
        if not guest_token:
            guest_token = uuid.uuid4().hex[:10]
            session["sales_guest_token"] = guest_token
        return f"guest-{guest_token}", f"Guest workspace {guest_token[:6]}"

    anon_token = session.get("sales_anon_token")
    if not anon_token:
        anon_token = uuid.uuid4().hex[:10]
        session["sales_anon_token"] = anon_token
    return f"anon-{anon_token}", f"Session {anon_token[:6]}"


def get_sales_workspace_identity() -> tuple[str, str]:
    owner_key, owner_label = _get_project_owner_identity()
    active_project_id = session.get("active_project_id")

    project = (
        ext.project_registry_service.get_project(owner_key, active_project_id)
        if active_project_id else None
    )
    if not project:
        default_name = (
            "Apex Workspace"
            if session.get("user_type") == "authenticated"
            else owner_label
        )
        project = ext.project_registry_service.ensure_default_project(
            owner_key, default_name,
            description="Primary project workspace for Apex automation, files, and business intelligence.",
        )

    project = ext.project_registry_service.touch_project(owner_key, project["project_id"]) or project
    tenant_id = f"{owner_key}--{project['project_id']}"
    workspace_label = project["project_name"]

    session["project_owner_key"] = owner_key
    session["active_project_id"] = project["project_id"]
    session["active_project_name"] = workspace_label
    session["sales_tenant_id"] = tenant_id
    session["sales_workspace_label"] = workspace_label
    return tenant_id, workspace_label


def get_sales_module_config() -> ModuleConfig:
    user_type = session.get("user_type")
    user_value = session.get("user") or ""
    client_name = "Rashi Peripherals"
    role = "sales_manager"

    if user_type == "authenticated":
        client_name = (
            "Rashi Peripherals"
            if user_value.endswith("@rptechindia.com")
            else "Customer Workspace"
        )
        role = "admin"

    session["sales_role"] = role
    return ModuleConfig(
        client_name=client_name,
        enabled_modules=("sales", "projects", "documents", "files", "excel", "tools", "powerbi", "sap_reports"),
        enabled_tools=(),
        assistant_mode=role,
        company_name=client_name,
    )


def get_sales_stack(app_root: str) -> dict:
    from flask import current_app
    tenant_id, workspace_label = get_sales_workspace_identity()
    module_config = get_sales_module_config()
    project_owner_key = session.get("project_owner_key") or _get_project_owner_identity()[0]
    active_project_id = session.get("active_project_id")
    active_project = ext.project_registry_service.get_project(project_owner_key, active_project_id)

    stack = ext.sales_context_factory.build(
        tenant_id=tenant_id,
        client_name=module_config.client_name,
        role=session.get("sales_role", "viewer"),
        enabled_modules=module_config.enabled_modules,
        enabled_tools=module_config.enabled_tools,
    )
    stack["tenant_id"] = tenant_id
    stack["workspace_label"] = workspace_label
    stack["project_owner_key"] = project_owner_key
    stack["project"] = active_project or {}
    stack["projects"] = ext.project_registry_service.list_projects(project_owner_key)
    stack["project_registry_service"] = ext.project_registry_service
    stack["manifest_service"] = ext.workspace_manifest_service
    stack["workspace_state_service"] = WorkspaceStateService(
        stack["repo"],
        ext.workspace_manifest_service,
        stack["project_tracker_service"],
        stack["tool_runner_service"],
        static_root=os.path.join(app_root, "static"),
        sap_api_service=ext.sap_api_service,
        powerbi_service=stack.get("powerbi_service"),
    )
    stack["sap_api_service"] = ext.sap_api_service
    stack["tool_result_cache"] = ext.tool_result_cache
    return stack
```

- [ ] **Step 2: Verify import**

```bash
cd apex && python -c "from helpers import _sanitize_sales_key; print(_sanitize_sales_key('Test User@rp'))"
```

Expected: `test-user-rp`

- [ ] **Step 3: Commit**

```bash
cd apex && git add helpers.py && git commit -m "feat: extract session and workspace helpers to helpers.py"
```

---

## Task 4: Error Handlers

**Files:**
- Create: `apex/errors.py`

- [ ] **Step 1: Create errors.py**

```python
# apex/errors.py
import logging
import uuid

from flask import jsonify, request

logger = logging.getLogger("apex")

_CHAT_PREFIXES = ("/assistant/", "/sales/chat", "/sales/health")


def register_error_handlers(app) -> None:

    @app.errorhandler(Exception)
    def handle_exception(e):
        trace_id = uuid.uuid4().hex[:8]
        logger.error(
            "[%s] Unhandled exception %s %s",
            trace_id, request.method, request.path,
            exc_info=True,
        )
        is_chat = any(request.path.startswith(p) for p in _CHAT_PREFIXES)
        if is_chat:
            return jsonify({
                "answer": "Something went wrong. Please try again.",
                "error": str(e) if app.debug else "internal_error",
                "trace_id": trace_id,
                "tool_used": None,
                "data": [],
            }), 500
        return jsonify({
            "error": "internal_error",
            "trace_id": trace_id,
            "detail": str(e) if app.debug else None,
        }), 500

    @app.errorhandler(404)
    def handle_404(e):
        return jsonify({"error": "not_found"}), 404

    @app.errorhandler(429)
    def handle_ratelimit(e):
        return jsonify({
            "error": "rate_limited",
            "message": str(e.description),
        }), 429
```

- [ ] **Step 2: Commit**

```bash
cd apex && git add errors.py && git commit -m "feat: add global error handlers with chat-aware responses"
```

---

## Task 5: Blueprints Package + Auth Blueprint

**Files:**
- Create: `apex/blueprints/__init__.py`
- Create: `apex/blueprints/auth.py`

The auth blueprint handles login, OTP, logout, KPI, and user detail routes.
Copy the route implementations verbatim from `app.py` lines 1557–1683 (`login`, `send_otp`, `logout`) and 1511–1556 (`get_kpi`, `get_user_details`), then update all `@app.route` to `@auth_bp.route` and add rate limiting decorators.

- [ ] **Step 1: Create blueprints/__init__.py**

```python
# apex/blueprints/__init__.py
```

- [ ] **Step 2: Create blueprints/auth.py skeleton then paste routes**

```python
# apex/blueprints/auth.py
import json
import logging
import random
import re
import threading
from datetime import timedelta

from flask import (
    Blueprint, flash, jsonify, redirect, render_template,
    request, session, url_for,
)

import extensions as ext
from helpers import _get_project_owner_identity

logger = logging.getLogger("apex")
auth_bp = Blueprint("auth", __name__)


# ── paste get_kpi() from app.py line 1511 ──────────────────────────────────
# ── paste get_user_details() from app.py line 1539 ─────────────────────────
# ── paste login() from app.py line 1557 ────────────────────────────────────
# ── paste send_otp() from app.py line 1625 ─────────────────────────────────
#    Add rate limit decorator: @limiter.limit("5 per minute; 20 per hour")
# ── paste logout() from app.py line 1648 ───────────────────────────────────
```

Apply the following changes when pasting:
- Replace every `@app.route` with `@auth_bp.route`
- Replace `redis_client` with `ext.redis_client`
- Replace `rag_redis_client` with `ext.rag_redis_client`
- Add `from flask_limiter.util import get_remote_address` import
- Wrap `send_otp` with rate limiting (see Task 17 for limiter setup)

- [ ] **Step 3: Verify auth blueprint imports without error**

```bash
cd apex && python -c "from blueprints.auth import auth_bp; print('auth_bp OK:', auth_bp.name)"
```

Expected: `auth_bp OK: auth`

- [ ] **Step 4: Commit**

```bash
cd apex && git add blueprints/ && git commit -m "feat: add auth blueprint (login, otp, logout, kpi)"
```

---

## Task 6: Home Blueprint

**Files:**
- Create: `apex/blueprints/home.py`

Handles `/`, `/get_designations`, `/save_source`, `/get_source_settings`, `/special_query`.

- [ ] **Step 1: Create blueprints/home.py**

```python
# apex/blueprints/home.py
import json
from flask import Blueprint, jsonify, render_template, request, session

import extensions as ext
from helpers import get_sales_stack

home_bp = Blueprint("home", __name__)


# ── paste index() from app.py line 1279 ────────────────────────────────────
#    Replace: @app.route("/") → @home_bp.route("/")
#    Replace: get_sales_stack() → get_sales_stack(current_app.root_path)
#    Add: from flask import current_app

# ── paste get_designations() from app.py line 1483 ─────────────────────────
# ── paste save_source() from app.py line 1464 ──────────────────────────────
# ── paste get_source_settings() from app.py line 1670 ──────────────────────
# ── paste special_query() from app.py line 1328 ────────────────────────────
```

Apply: `@app.route` → `@home_bp.route`, `redis_client` → `ext.redis_client`, `get_sales_stack()` → `get_sales_stack(current_app.root_path)`.

- [ ] **Step 2: Verify**

```bash
cd apex && python -c "from blueprints.home import home_bp; print('home_bp OK')"
```

- [ ] **Step 3: Commit**

```bash
cd apex && git add blueprints/home.py && git commit -m "feat: add home blueprint"
```

---

## Task 7: Projects Blueprint

**Files:**
- Create: `apex/blueprints/projects.py`

Copy routes from `app.py` lines 1337–1463 (`list_projects`, `create_project`, `select_project`, `update_project`, `delete_project`).

- [ ] **Step 1: Create blueprints/projects.py**

```python
# apex/blueprints/projects.py
import json
from flask import Blueprint, jsonify, redirect, request, session, url_for

import extensions as ext
from helpers import _get_project_owner_identity

projects_bp = Blueprint("projects", __name__)

# ── paste list_projects() from app.py line 1337 ─────────────────────────
# ── paste create_project() from app.py line 1351 ────────────────────────
# ── paste select_project() from app.py line 1374 ────────────────────────
# ── paste update_project() from app.py line 1401 ────────────────────────
# ── paste delete_project() from app.py line 1432 ────────────────────────
```

Apply: `@app.route` → `@projects_bp.route`, `project_registry_service` → `ext.project_registry_service`.

- [ ] **Step 2: Verify**

```bash
cd apex && python -c "from blueprints.projects import projects_bp; print('projects_bp OK')"
```

- [ ] **Step 3: Commit**

```bash
cd apex && git add blueprints/projects.py && git commit -m "feat: add projects blueprint"
```

---

## Task 8: Workspace Blueprint

**Files:**
- Create: `apex/blueprints/workspace.py`

Copy from `app.py`: `workspace_modules` (2128), `workspace_page` (2138), `workspace_state` (2176), `workspace_module_action` (2525), `powerbi_*` routes (2548–2638), and helper functions `_workspace_upload_path`, `_touch_workspace_engagement`, `_build_workspace_overview`, `_build_project_payload`, `_fetch_workspace_db_data`, `_build_workspace_shell_payload`, `_build_home_payload`, `_normalize_workspace_route`.

- [ ] **Step 1: Create blueprints/workspace.py**

```python
# apex/blueprints/workspace.py
import json
import os
from flask import (
    Blueprint, current_app, jsonify, redirect,
    render_template, request, session, url_for,
)

import extensions as ext
from helpers import get_sales_stack

workspace_bp = Blueprint("workspace", __name__)

# ── paste _workspace_upload_path() from app.py line 1914 ─────────────────
# ── paste _touch_workspace_engagement() from app.py line 1921 ────────────
# ── paste _build_workspace_overview() from app.py line 1940 ──────────────
# ── paste _build_project_payload() from app.py line 1959 ─────────────────
# ── paste _fetch_workspace_db_data() from app.py line 1969 ───────────────
# ── paste _build_workspace_shell_payload() from app.py line 1990 ─────────
# ── paste _build_home_payload() from app.py line 2008 ────────────────────
# ── paste _normalize_workspace_route() from app.py line 2028 ─────────────
# ── paste workspace_modules() from app.py line 2128 ──────────────────────
# ── paste workspace_page() from app.py line 2138 ─────────────────────────
# ── paste workspace_state() from app.py line 2176 ────────────────────────
# ── paste workspace_module_action() from app.py line 2525 ────────────────
# ── paste powerbi_reports() from app.py line 2548 ────────────────────────
# ── paste powerbi_connect_report() from app.py line 2566 ─────────────────
# ── paste powerbi_project_reports() from app.py line 2581 ────────────────
# ── paste powerbi_query_dataset() from app.py line 2591 ──────────────────
# ── paste powerbi_export_report() from app.py line 2607 ──────────────────
# ── paste powerbi_export_detail() from app.py line 2628 ──────────────────
```

Apply: `@app.route` → `@workspace_bp.route`, `app.root_path` → `current_app.root_path`, `get_sales_stack()` → `get_sales_stack(current_app.root_path)`.

- [ ] **Step 2: Verify**

```bash
cd apex && python -c "from blueprints.workspace import workspace_bp; print('workspace_bp OK')"
```

- [ ] **Step 3: Commit**

```bash
cd apex && git add blueprints/workspace.py && git commit -m "feat: add workspace blueprint with powerbi routes"
```

---

## Task 9: SAP Blueprint

**Files:**
- Create: `apex/blueprints/sap.py`

Copy from `app.py`: `query` (1684), `stream_response` (1695), `sap_report_execute` (2195), and ALL helper functions it depends on: `_hana_amount_expression`, `_hana_shift_months`, `_hana_date_window_from_input`, `_hana_extract_limit`, `_hana_external_where_clause`, `_hana_where_sql`, `_hana_normalize_rows`, `_hana_summary_payload`, `_hana_period_sales_payload`, `_hana_ranked_payload`, `_build_hana_fast_path`, `_is_hana_analytics_query`, `_get_hana_context_key`, `_make_json_safe`, `_store_last_hana_payload`, `_get_last_hana_payload`, `_is_follow_up_show_request`, `_is_follow_up_summary_request`, `_format_summary_number`, `_humanize_column_name`, `_is_numeric_like`, `_summarize_hana_rows`, `_hana_transaction_detail_payload`, `_build_hana_follow_up_payload`, `_format_hana_payload_for_chat`, `execute_hana_query_flow`, `get_hana_connection`, `run_hana_query`.

- [ ] **Step 1: Create blueprints/sap.py**

```python
# apex/blueprints/sap.py
import calendar
import json
import re
from datetime import datetime, timedelta

from flask import Blueprint, Response, jsonify, request, session, stream_with_context

import extensions as ext
from helpers import _get_project_owner_identity, get_sales_stack

sap_bp = Blueprint("sap", __name__)

# Constants that the HANA helpers reference
SCHEMA = """
sapabap1.ztab_salesv1(
    PLANT, PLANTNAME, STATENAME, BRANDCODE, MATERIALGROUP, MAT_GRP_NAME,
    PARTNERCODE, PARTNERNAME, NETVALUE, BILLINGDATE, COMPANY_CODE
)
"""

PROMPT_TEMPLATE = """
You are a highly accurate SQL assistant. Generate SQL queries ONLY using the schema provided below.

Rules:
- Use SAP HANA-compatible syntax exclusively.
- Do NOT use MySQL or PostgreSQL syntax.
- Use only columns listed in the schema below.
- To extract year, use YEAR(billing_date).
- For last N years, use ADD_YEARS(CURRENT_DATE, -N).
- Use LIMIT and OFFSET for pagination.
- Respond with SQL only.

Schema: {schema}
User input: "{user_input}"
SQL:
"""

PROMPT_TEMPLATE_EXCEL_GENERIC = """
You are a highly accurate SQL assistant. Generate SQL queries ONLY using the columns in the user's Excel file.

Rules:
- Use standard SQL compatible with DuckDB/SQLite.
- Always use the table name `temp_excel`.
- Only use the columns present in the Excel file.
- Respond with SQL only.

User input: "{user_input}"
Columns available: {columns}
SQL:
"""

# ── paste all _hana_* helper functions from app.py lines 356–929 ─────────
# ── paste execute_hana_query_flow() from app.py line 930 ─────────────────
# ── paste get_hana_connection() from app.py line 1052 ────────────────────
# ── paste run_hana_query() from app.py line 1075 ─────────────────────────
# ── paste get_jwt_token() from app.py line 1096 ──────────────────────────
# ── paste get_user_company_data() from app.py line 1136 ──────────────────
# ── paste get_user_where_clause() from app.py line 1238 ──────────────────
# ── paste query() from app.py line 1684 ──────────────────────────────────
# ── paste stream_response() from app.py line 1695 ────────────────────────
# ── paste sap_report_execute() from app.py line 2195 ─────────────────────
```

Apply: `@app.route` → `@sap_bp.route`, `redis_client` → `ext.redis_client`, `sales_llm` → `ext.sales_llm`, `sap_api_service` → `ext.sap_api_service`.

- [ ] **Step 2: Verify**

```bash
cd apex && python -c "from blueprints.sap import sap_bp; print('sap_bp OK')"
```

- [ ] **Step 3: Commit**

```bash
cd apex && git add blueprints/sap.py && git commit -m "feat: add sap blueprint with hana query helpers"
```

---

## Task 10: Assistant Blueprint

**Files:**
- Create: `apex/blueprints/assistant.py`

Copy from `app.py`: `_serialize_assistant_response` (2049), `_process_workspace_upload` (2093), `_execute_general_chat_once` (2373), `_handle_business_assistant_request` (2419), `assistant_chat` (2513), `sales_chat` (2519), `sales_upload` (2288), `sales_tools_list` (2666), `sales_health` (2683).

- [ ] **Step 1: Create blueprints/assistant.py**

```python
# apex/blueprints/assistant.py
import json
import os
from flask import (
    Blueprint, current_app, jsonify, request, session,
)

import extensions as ext
from helpers import get_sales_stack

assistant_bp = Blueprint("assistant", __name__)

# ── paste _serialize_assistant_response() from app.py line 2049 ──────────
# ── paste _process_workspace_upload() from app.py line 2093 ──────────────
# ── paste _execute_general_chat_once() from app.py line 2373 ─────────────
# ── paste _handle_business_assistant_request() from app.py line 2419 ─────
# ── paste assistant_chat() from app.py line 2513 ─────────────────────────
# ── paste sales_chat() from app.py line 2519 ─────────────────────────────
# ── paste sales_upload() from app.py line 2288 ───────────────────────────
#    NOTE: sales_upload has three @app.route decorators — keep all three as @assistant_bp.route
# ── paste sales_tools_list() from app.py line 2666 ───────────────────────
# ── paste sales_health() from app.py line 2683 ───────────────────────────
```

Apply: `@app.route` → `@assistant_bp.route`, `get_sales_stack()` → `get_sales_stack(current_app.root_path)`, `sap_api_service` → `ext.sap_api_service`, `sales_llm` → `ext.sales_llm`, `tool_result_cache` → `ext.tool_result_cache`.

- [ ] **Step 2: Verify**

```bash
cd apex && python -c "from blueprints.assistant import assistant_bp; print('assistant_bp OK')"
```

- [ ] **Step 3: Commit**

```bash
cd apex && git add blueprints/assistant.py && git commit -m "feat: add assistant blueprint"
```

---

## Task 11: Tools Blueprint

**Files:**
- Create: `apex/blueprints/tools_bp.py`

Copy from `app.py`: `register_project_tool` (2307), `download_project_tool` (2337), `run_named_tool` (2355), `tools_runs` (2639), `tools_run_detail` (2655).

- [ ] **Step 1: Create blueprints/tools_bp.py**

```python
# apex/blueprints/tools_bp.py
import json
from flask import Blueprint, jsonify, request, send_file, session

import extensions as ext
from helpers import get_sales_stack

tools_bp = Blueprint("tools", __name__)

# ── paste register_project_tool() from app.py line 2307 ──────────────────
# ── paste download_project_tool() from app.py line 2337 ──────────────────
# ── paste run_named_tool() from app.py line 2355 ─────────────────────────
# ── paste tools_runs() from app.py line 2639 ─────────────────────────────
# ── paste tools_run_detail() from app.py line 2655 ───────────────────────
```

Apply same substitution pattern.

- [ ] **Step 2: Verify**

```bash
cd apex && python -c "from blueprints.tools_bp import tools_bp; print('tools_bp OK')"
```

- [ ] **Step 3: Commit**

```bash
cd apex && git add blueprints/tools_bp.py && git commit -m "feat: add tools blueprint"
```

---

## Task 12: App Factory

**Files:**
- Modify: `apex/app.py` (replace with factory, ~150 lines)

At this point all routes live in blueprints. The new `app.py` just creates the app, loads config, inits extensions, and registers everything.

- [ ] **Step 1: Replace app.py with factory**

```python
# apex/app.py
import os
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask

load_dotenv()

from config import Config
from errors import register_error_handlers
from extensions import init_extensions
from blueprints.auth import auth_bp
from blueprints.home import home_bp
from blueprints.projects import projects_bp
from blueprints.workspace import workspace_bp
from blueprints.assistant import assistant_bp
from blueprints.sap import sap_bp
from blueprints.tools_bp import tools_bp


def create_app(config: Config | None = None) -> Flask:
    app = Flask(__name__)
    cfg = config or Config()

    app.secret_key = cfg.FLASK_SECRET_KEY
    app.permanent_session_lifetime = timedelta(days=26)
    app.config["SESSION_PERMANENT"] = False
    app.config["DEBUG"] = os.getenv("FLASK_DEBUG", "0") == "1"

    init_extensions(app, cfg)
    register_error_handlers(app)

    app.register_blueprint(auth_bp)
    app.register_blueprint(home_bp)
    app.register_blueprint(projects_bp)
    app.register_blueprint(workspace_bp)
    app.register_blueprint(assistant_bp)
    app.register_blueprint(sap_bp)
    app.register_blueprint(tools_bp)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=app.config["DEBUG"], port=5000)
```

- [ ] **Step 2: Start the app and verify the home page loads**

```bash
cd apex && python app.py
```

Open `http://localhost:5000` in browser. Expected: home page renders, no 500 errors in console.

- [ ] **Step 3: Verify existing tests still pass**

```bash
cd apex && python -m pytest tests/ -v
```

Expected: all existing tests pass (2 test files).

- [ ] **Step 4: Commit**

```bash
cd apex && git add app.py && git commit -m "refactor: shrink app.py to 150-line factory, all routes in blueprints"
```

---

## Task 13: ToolResult.error() Classmethod

**Files:**
- Modify: `apex/models/schemas.py`

- [ ] **Step 1: Write failing test**

```python
# apex/tests/unit/test_schemas.py
from models.schemas import ToolResult


def test_tool_result_error_factory():
    result = ToolResult.error("getTopProducts", "DuckDB unavailable")
    assert result.success is False
    assert result.tool_name == "getTopProducts"
    assert result.error == "DuckDB unavailable"
    assert result.data == []
    assert result.rows_returned == 0
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd apex && python -m pytest tests/unit/test_schemas.py -v
```

Expected: `AttributeError: type object 'ToolResult' has no attribute 'error'`

- [ ] **Step 3: Add classmethod to ToolExecutionResult in schemas.py**

In `apex/models/schemas.py`, after the existing fields of `ToolExecutionResult`, add:

```python
    @classmethod
    def error(cls, tool_name: str, message: str) -> "ToolExecutionResult":
        return cls(
            tool_name=tool_name,
            success=False,
            data=[],
            error=message,
            rows_returned=0,
            elapsed_ms=0,
        )
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd apex && python -m pytest tests/unit/test_schemas.py -v
```

Expected: PASSED

- [ ] **Step 5: Commit**

```bash
cd apex && git add models/schemas.py tests/unit/test_schemas.py && git commit -m "feat: add ToolResult.error() factory classmethod"
```

---

## Task 14: Robust JSON Extractor in LLMService

**Files:**
- Modify: `apex/services/llm_service.py`
- Create: `apex/tests/unit/test_llm_service.py`

- [ ] **Step 1: Create test file**

```python
# apex/tests/unit/test_llm_service.py
import pytest
from unittest.mock import MagicMock, patch

from services.llm_service import LLMService, LLMParseError, _extract_json


def test_extract_direct_json():
    assert _extract_json('{"tool_name": "x"}') == {"tool_name": "x"}


def test_extract_json_with_preamble():
    raw = 'Sure! Here is the JSON: {"tool_name": "getTopProducts", "arguments": {}}'
    result = _extract_json(raw)
    assert result == {"tool_name": "getTopProducts", "arguments": {}}


def test_extract_json_code_fence():
    raw = '```json\n{"tool_name": "x"}\n```'
    assert _extract_json(raw) == {"tool_name": "x"}


def test_extract_json_nested_arguments():
    raw = 'Result: {"tool_name": "x", "arguments": {"limit": 5, "region": "north"}} done.'
    result = _extract_json(raw)
    assert result["arguments"]["limit"] == 5


def test_extract_json_raises_on_no_json():
    with pytest.raises(LLMParseError):
        _extract_json("no JSON here at all")


def test_extract_json_raises_on_empty():
    with pytest.raises(LLMParseError):
        _extract_json("")


def test_generate_text_retries_once_on_failure():
    llm = LLMService(model="test", api_url="http://localhost:11434/api/generate")
    call_count = 0

    def fake_post(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise Exception("connection refused")
        m = MagicMock()
        m.json.return_value = {"response": "pong"}
        m.raise_for_status.return_value = None
        return m

    with patch("services.llm_service.requests.post", side_effect=fake_post):
        result = llm.generate_text("ping", retries=1)

    assert result == "pong"
    assert call_count == 2


def test_generate_text_returns_offline_after_all_retries():
    llm = LLMService(model="test", api_url="http://localhost:11434/api/generate")
    with patch("services.llm_service.requests.post", side_effect=Exception("dead")):
        result = llm.generate_text("prompt", retries=0)
    assert "ffline" in result or "Ollama" in result


def test_generate_json_uses_extractor():
    llm = LLMService(model="test", api_url="http://localhost:11434/api/generate")
    with patch.object(llm, "generate_text", return_value='```json\n{"tool_name":"getSalesSummary"}\n```'):
        result = llm.generate_json("pick a tool")
    assert result["tool_name"] == "getSalesSummary"
```

- [ ] **Step 2: Run tests to see them fail**

```bash
cd apex && python -m pytest tests/unit/test_llm_service.py -v
```

Expected: ImportError on `LLMParseError` and `_extract_json`

- [ ] **Step 3: Replace services/llm_service.py**

```python
# apex/services/llm_service.py
import json
import re
import time

import requests


class LLMParseError(Exception):
    """Raised when no valid JSON can be extracted from LLM output."""


def _extract_json(raw: str) -> dict:
    """Extract a JSON object from raw LLM text using a four-strategy fallback chain."""
    text = (raw or "").strip()
    if not text:
        raise LLMParseError("Empty LLM response")

    # Strategy 1: direct parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Strategy 2: strip code fences
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if fence:
        try:
            return json.loads(fence.group(1))
        except json.JSONDecodeError:
            pass

    # Strategy 3: balanced brace extraction
    depth = 0
    start = None
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                try:
                    return json.loads(text[start : i + 1])
                except json.JSONDecodeError:
                    start = None

    # Strategy 4: flat object regex
    flat = re.search(r"\{[^{}]+\}", text)
    if flat:
        try:
            return json.loads(flat.group())
        except json.JSONDecodeError:
            pass

    raise LLMParseError(f"No JSON found in LLM output: {text[:200]!r}")


class LLMService:
    def __init__(self, model: str, api_url: str):
        self.model = model
        self.api_url = api_url

    def generate_text(
        self,
        prompt: str,
        temperature: float = 0.0,
        max_tokens: int = 400,
        retries: int = 1,
    ) -> str:
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        for attempt in range(retries + 1):
            try:
                response = requests.post(self.api_url, json=payload, timeout=10)
                response.raise_for_status()
                return (response.json().get("response") or "").strip()
            except requests.exceptions.RequestException as e:
                if attempt < retries:
                    time.sleep(0.5)
                    continue
                return self._offline_fallback(prompt)

    def _offline_fallback(self, prompt: str) -> str:
        if "JSON" in prompt.upper():
            return '{"tool_name": "getSalesSummary", "arguments": {}}'
        return (
            "Assistant is currently in Offline Mode. "
            "Please start Ollama to enable full AI capabilities."
        )

    def generate_json(self, prompt: str) -> dict:
        raw = self.generate_text(prompt, temperature=0.0, max_tokens=200)
        return _extract_json(raw)

    def generate_stream(self, prompt: str, temperature: float = 0.0, max_tokens: int = 400):
        """Yield text tokens as they stream from Ollama."""
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": True,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        try:
            with requests.post(self.api_url, json=payload, timeout=30, stream=True) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if line:
                        chunk = json.loads(line)
                        token = chunk.get("response", "")
                        if token:
                            yield token
                        if chunk.get("done"):
                            break
        except Exception:
            yield self._offline_fallback(prompt)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd apex && python -m pytest tests/unit/test_llm_service.py -v
```

Expected: all 8 tests PASSED

- [ ] **Step 5: Commit**

```bash
cd apex && git add services/llm_service.py tests/unit/test_llm_service.py && git commit -m "feat: robust JSON extractor with 4-strategy fallback, retry, and streaming in LLMService"
```

---

## Task 15: DeterministicRouter

**Files:**
- Create: `apex/agent/deterministic_router.py`
- Create: `apex/tests/unit/test_deterministic_router.py`

- [ ] **Step 1: Create test file**

```python
# apex/tests/unit/test_deterministic_router.py
import pytest
from agent.deterministic_router import DeterministicRouter
from agent.input_parser import ParsedInputContext

SALES_TOOLS = frozenset({
    "getTopProducts", "getDecliningProducts", "getBottomProducts",
    "getRegionPerformance", "getSalesSummary", "getDatasetHealth",
})

PROJECT_TOOLS = frozenset({"getProjectStatus", "getProjectROISummary", "getProjectPortfolio"})


@pytest.fixture
def router():
    return DeterministicRouter()


@pytest.fixture
def ctx():
    return ParsedInputContext()


def test_selects_top_products_as_sales_default(router, ctx):
    call, conf = router.select("show me products", ctx, SALES_TOOLS, "sales")
    assert call.tool_name == "getTopProducts"
    assert conf == "high"


def test_selects_declining_on_keyword(router, ctx):
    call, conf = router.select("show declining products this month", ctx, SALES_TOOLS, "sales")
    assert call.tool_name == "getDecliningProducts"
    assert conf == "high"


def test_selects_bottom_on_keyword(router, ctx):
    call, conf = router.select("which are the weakest products", ctx, SALES_TOOLS, "sales")
    assert call.tool_name == "getBottomProducts"
    assert conf == "high"


def test_selects_region_performance(router, ctx):
    call, conf = router.select("show region wise breakdown", ctx, SALES_TOOLS, "sales")
    assert call.tool_name == "getRegionPerformance"
    assert conf == "high"


def test_selects_dataset_health(router, ctx):
    call, conf = router.select("dataset health check", ctx, SALES_TOOLS, "sales")
    assert call.tool_name == "getDatasetHealth"
    assert conf == "high"


def test_selects_summary_on_keyword(router, ctx):
    call, conf = router.select("give me an overview", ctx, SALES_TOOLS, "sales")
    assert call.tool_name == "getSalesSummary"
    assert conf == "high"


def test_intent_hint_overrides_all(router):
    ctx = ParsedInputContext(intent_hint="getBottomProducts")
    call, conf = router.select("top products please", ctx, SALES_TOOLS, "sales")
    assert call.tool_name == "getBottomProducts"
    assert conf == "high"


def test_projects_roi_keyword(router, ctx):
    call, conf = router.select("what's the roi", ctx, PROJECT_TOOLS, "projects")
    assert call.tool_name == "getProjectROISummary"
    assert conf == "high"


def test_projects_portfolio_keyword(router, ctx):
    call, conf = router.select("show portfolio use case tracker", ctx, PROJECT_TOOLS, "projects")
    assert call.tool_name == "getProjectPortfolio"
    assert conf == "high"


def test_projects_default_is_status(router, ctx):
    call, conf = router.select("what is the project situation", ctx, PROJECT_TOOLS, "projects")
    assert call.tool_name == "getProjectStatus"
    assert conf == "high"


def test_returns_low_confidence_when_no_tools(router, ctx):
    call, conf = router.select("anything", ctx, set(), "sales")
    assert call is None
    assert conf == "low"


def test_arguments_include_limit_from_context(router):
    ctx = ParsedInputContext(limit=10)
    call, conf = router.select("show products", ctx, SALES_TOOLS, "sales")
    assert call.tool_name == "getTopProducts"
    assert call.arguments.get("limit") == 10
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd apex && python -m pytest tests/unit/test_deterministic_router.py -v
```

Expected: `ModuleNotFoundError: No module named 'agent.deterministic_router'`

- [ ] **Step 3: Create agent/deterministic_router.py**

```python
# apex/agent/deterministic_router.py
from agent.input_parser import ParsedInputContext
from models.schemas import ToolCall


class DeterministicRouter:
    """
    Routes user input to a ToolCall without calling the LLM.
    Returns (ToolCall | None, confidence).
    confidence='high' → use result directly.
    confidence='low' → caller should try LLM as fallback.
    """

    HEALTH_KEYWORDS = frozenset(["dataset health", "data quality", "coverage", "missing", "quality"])
    SUMMARY_KEYWORDS = frozenset(["summary", "overview", "snapshot"])
    DECLINING_KEYWORDS = frozenset(["declining", "falling", "drop", "downward", "losing momentum"])
    BOTTOM_KEYWORDS = frozenset(["weakest", "bottom", "lowest", "lagging"])
    REGION_KEYWORDS = frozenset(["region", "regional", "area", "zone", "state", "branch"])

    # Per-module ordered rules: (keywords, tool_name)
    # First match wins.
    _MODULE_RULES: dict[str, list[tuple[frozenset, str]]] = {
        "projects": [
            (frozenset(["roi", "hours saved", "productivity"]), "getProjectROISummary"),
            (frozenset(["ocr", "scan", "scanned"]), "getProjectOCRNeeded"),
            (frozenset(["reusable", "engine", "reuse"]), "getReusableEngines"),
            (frozenset(["portfolio", "use case", "tracker"]), "getProjectPortfolio"),
        ],
        "documents": [
            (frozenset(["exception", "warning", "ocr"]), "getDocumentExceptions"),
            (frozenset(["workspace", "active dataset"]), "getWorkspaceStatus"),
        ],
        "files": [
            (frozenset(["output", "artifact", "generated", "result"]), "listProjectOutputs"),
        ],
        "excel": [
            (frozenset(["compare", "difference", "match"]), "compareRecentSpreadsheets"),
            (frozenset(["exception", "warning"]), "getExcelExceptions"),
        ],
        "tools": [
            (frozenset(["run", "history", "log"]), "listToolRuns"),
        ],
        "powerbi": [
            (frozenset(["query", "dataset", "dax"]), "listPowerBIQueryRuns"),
        ],
    }

    _MODULE_DEFAULTS: dict[str, str] = {
        "projects": "getProjectStatus",
        "documents": "getAttachmentSummary",
        "files": "listProjectFiles",
        "excel": "getExcelValidation",
        "tools": "listWorkspaceTools",
        "powerbi": "listPowerBIReports",
    }

    def select(
        self,
        user_input: str,
        parsed_context: ParsedInputContext,
        available_tool_names: set[str],
        module_name: str,
    ) -> tuple[ToolCall | None, str]:
        text = (user_input or "").lower()

        # 1. Intent hint from InputParser has highest priority
        if parsed_context.intent_hint and parsed_context.intent_hint in available_tool_names:
            return ToolCall(
                tool_name=parsed_context.intent_hint,
                arguments=parsed_context.to_tool_arguments(parsed_context.intent_hint),
                module=module_name,
            ), "high"

        # 2. Module-specific keyword rules
        if module_name in self._MODULE_RULES:
            for keywords, tool_name in self._MODULE_RULES[module_name]:
                if tool_name in available_tool_names and any(kw in text for kw in keywords):
                    return ToolCall(tool_name=tool_name, arguments={}, module=module_name), "high"
            default = self._MODULE_DEFAULTS.get(module_name)
            if default and default in available_tool_names:
                return ToolCall(tool_name=default, arguments={}, module=module_name), "high"

        # 3. Sales cross-cutting keywords
        if any(kw in text for kw in self.HEALTH_KEYWORDS) and "getDatasetHealth" in available_tool_names:
            return ToolCall(tool_name="getDatasetHealth", arguments={}, module="sales"), "high"

        if any(kw in text for kw in self.SUMMARY_KEYWORDS) and "getSalesSummary" in available_tool_names:
            return ToolCall(tool_name="getSalesSummary", arguments={}, module=module_name), "high"

        if any(kw in text for kw in self.DECLINING_KEYWORDS) and "getDecliningProducts" in available_tool_names:
            return ToolCall(
                tool_name="getDecliningProducts",
                arguments={"limit": parsed_context.limit or 5},
                module=module_name,
            ), "high"

        if any(kw in text for kw in self.BOTTOM_KEYWORDS) and "getBottomProducts" in available_tool_names:
            args = {"limit": parsed_context.limit or 5}
            args.update(parsed_context.to_tool_arguments("getTopProducts"))
            return ToolCall(tool_name="getBottomProducts", arguments=args, module=module_name), "high"

        if any(kw in text for kw in self.REGION_KEYWORDS) and "getRegionPerformance" in available_tool_names:
            return ToolCall(
                tool_name="getRegionPerformance",
                arguments=parsed_context.to_tool_arguments("getRegionPerformance"),
                module=module_name,
            ), "high"

        # 4. Sales default
        if "getTopProducts" in available_tool_names:
            args = {"limit": parsed_context.limit or 5}
            args.update(parsed_context.to_tool_arguments("getTopProducts"))
            return ToolCall(tool_name="getTopProducts", arguments=args, module=module_name), "high"

        # 5. Any available tool
        first = next(iter(available_tool_names), None)
        if first:
            return ToolCall(tool_name=first, arguments={}, module=module_name), "low"

        return None, "low"
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd apex && python -m pytest tests/unit/test_deterministic_router.py -v
```

Expected: all 13 tests PASSED

- [ ] **Step 5: Commit**

```bash
cd apex && git add agent/deterministic_router.py tests/unit/test_deterministic_router.py && git commit -m "feat: add DeterministicRouter — keyword-based tool selection without LLM"
```

---

## Task 16: Wire DeterministicRouter into Orchestrator

**Files:**
- Modify: `apex/agent/orchestrator_v2.py`

Change `select_tool()` so DeterministicRouter runs first and LLM is only called when confidence is `"low"`.

- [ ] **Step 1: Add import and constructor param to SalesAssistantOrchestrator**

At the top of `orchestrator_v2.py`, add:

```python
from agent.deterministic_router import DeterministicRouter
```

In `__init__`, add parameter after `planner=None`:

```python
        deterministic_router=None,
```

In `__init__` body, add:

```python
        self.deterministic_router = deterministic_router or DeterministicRouter()
```

- [ ] **Step 2: Replace select_tool() body**

Find `select_tool` in `orchestrator_v2.py` and replace its body (keep the signature unchanged):

```python
    def select_tool(self, user_input: str, parsed_context, available_tools: list, module_name: str):
        # Check memory first — no change
        remembered_call, memory_source = self._load_previous_tool_call(user_input, module_name)
        if remembered_call and remembered_call.tool_name in {t.name for t in available_tools}:
            return remembered_call, memory_source

        available_tool_names = {t.name for t in available_tools}

        # Primary: deterministic router (fast, no LLM)
        tool_call, confidence = self.deterministic_router.select(
            user_input, parsed_context, available_tool_names, module_name
        )
        if confidence == "high":
            return tool_call, "deterministic"

        # Fallback: LLM (only when deterministic router is unsure)
        try:
            result = self.llm_service.generate_json(
                self._build_tool_selection_prompt(user_input, parsed_context, available_tools)
            )
            tool_name = result.get("tool_name")
            if tool_name in available_tool_names:
                return ToolCall(
                    tool_name=tool_name,
                    arguments=result.get("arguments") or {},
                    module=module_name,
                ), "llm"
        except Exception:
            pass

        # Last resort: return deterministic result even if low confidence
        if tool_call:
            return tool_call, "fallback"

        first = next(iter(available_tool_names), None)
        return ToolCall(tool_name=first or "getSalesSummary", arguments={}, module=module_name), "fallback"
```

- [ ] **Step 3: Verify app starts and a chat request works**

```bash
cd apex && python app.py &
sleep 2
curl -s -X POST http://localhost:5000/sales/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "show top products"}' | python -m json.tool | head -20
kill %1
```

Expected: JSON response with `tool_used: "getTopProducts"` and `execution_trace.selection_source: "deterministic"` (or `fallback`).

- [ ] **Step 4: Commit**

```bash
cd apex && git add agent/orchestrator_v2.py && git commit -m "perf: wire DeterministicRouter as primary in orchestrator — LLM no longer in hot path"
```

---

## Task 17: ToolResultCache

**Files:**
- Create: `apex/services/tool_result_cache.py`
- Create: `apex/tests/unit/test_tool_result_cache.py`

- [ ] **Step 1: Create test file**

```python
# apex/tests/unit/test_tool_result_cache.py
import pytest
from unittest.mock import MagicMock
from services.tool_result_cache import ToolResultCache
from models.schemas import ToolResult


@pytest.fixture
def mock_redis():
    store = {}
    r = MagicMock()
    r.get.side_effect = lambda k: store.get(k)
    r.set.side_effect = lambda k, v, ex=None: store.__setitem__(k, v)
    r.keys.side_effect = lambda p: [k for k in store if k.startswith(p.rstrip("*"))]
    r.delete.side_effect = lambda k: store.pop(k, None)
    return r


@pytest.fixture
def cache(mock_redis):
    return ToolResultCache(mock_redis, default_ttl=300)


def _make_result(tool_name="getTopProducts", data=None):
    return ToolResult(
        tool_name=tool_name,
        success=True,
        data=data or [{"product": "Alpha", "revenue": 1000}],
        rows_returned=1,
        elapsed_ms=42,
        arguments_used={"limit": 5},
    )


def test_cache_miss_returns_none(cache):
    assert cache.get("t1", "getTopProducts", {"limit": 5}) is None


def test_set_then_get(cache):
    r = _make_result()
    cache.set("t1", "getTopProducts", {"limit": 5}, r)
    cached = cache.get("t1", "getTopProducts", {"limit": 5})
    assert cached is not None
    assert cached.tool_name == "getTopProducts"
    assert cached.data[0]["product"] == "Alpha"


def test_different_args_are_different_keys(cache):
    cache.set("t1", "getTopProducts", {"limit": 5}, _make_result(data=[{"product": "A"}]))
    cache.set("t1", "getTopProducts", {"limit": 10}, _make_result(data=[{"product": "B"}]))
    assert cache.get("t1", "getTopProducts", {"limit": 5}).data[0]["product"] == "A"
    assert cache.get("t1", "getTopProducts", {"limit": 10}).data[0]["product"] == "B"


def test_invalidate_tenant_clears_all_keys(cache):
    cache.set("t1", "getTopProducts", {"limit": 5}, _make_result())
    cache.set("t1", "getSalesSummary", {}, _make_result("getSalesSummary"))
    cache.invalidate_tenant("t1")
    assert cache.get("t1", "getTopProducts", {"limit": 5}) is None
    assert cache.get("t1", "getSalesSummary", {}) is None


def test_invalidate_does_not_affect_other_tenants(cache):
    r = _make_result()
    cache.set("t1", "getTopProducts", {"limit": 5}, r)
    cache.set("t2", "getTopProducts", {"limit": 5}, r)
    cache.invalidate_tenant("t1")
    assert cache.get("t2", "getTopProducts", {"limit": 5}) is not None
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd apex && python -m pytest tests/unit/test_tool_result_cache.py -v
```

Expected: `ModuleNotFoundError: No module named 'services.tool_result_cache'`

- [ ] **Step 3: Create services/tool_result_cache.py**

```python
# apex/services/tool_result_cache.py
import hashlib
import json
from typing import Optional

from models.schemas import ToolResult


class ToolResultCache:
    """Cache tool results in Redis keyed by (tenant_id, tool_name, arguments_hash)."""

    def __init__(self, redis_client, default_ttl: int = 300):
        self.redis = redis_client
        self.default_ttl = default_ttl

    def _key(self, tenant_id: str, tool_name: str, arguments: dict) -> str:
        h = hashlib.md5(json.dumps(arguments, sort_keys=True).encode()).hexdigest()[:8]
        return f"toolcache:{tenant_id}:{tool_name}:{h}"

    def get(self, tenant_id: str, tool_name: str, arguments: dict) -> Optional[ToolResult]:
        raw = self.redis.get(self._key(tenant_id, tool_name, arguments))
        if raw is None:
            return None
        try:
            d = json.loads(raw)
            return ToolResult(
                tool_name=d["tool_name"],
                success=d["success"],
                data=d["data"],
                error=d.get("error"),
                rows_returned=d.get("rows_returned", 0),
                elapsed_ms=d.get("elapsed_ms"),
                arguments_used=d.get("arguments_used", {}),
            )
        except Exception:
            return None

    def set(
        self,
        tenant_id: str,
        tool_name: str,
        arguments: dict,
        result: ToolResult,
        ttl: int = None,
    ) -> None:
        payload = json.dumps({
            "tool_name": result.tool_name,
            "success": result.success,
            "data": result.data,
            "error": result.error,
            "rows_returned": result.rows_returned,
            "elapsed_ms": result.elapsed_ms,
            "arguments_used": result.arguments_used,
        })
        self.redis.set(self._key(tenant_id, tool_name, arguments), payload, ex=ttl or self.default_ttl)

    def invalidate_tenant(self, tenant_id: str) -> None:
        pattern = f"toolcache:{tenant_id}:*"
        for key in self.redis.keys(pattern):
            self.redis.delete(key)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd apex && python -m pytest tests/unit/test_tool_result_cache.py -v
```

Expected: all 5 tests PASSED

- [ ] **Step 5: Commit**

```bash
cd apex && git add services/tool_result_cache.py tests/unit/test_tool_result_cache.py && git commit -m "feat: add ToolResultCache — Redis-backed tool result caching with tenant invalidation"
```

---

## Task 18: Wire Cache into Chat Handler

**Files:**
- Modify: `apex/blueprints/assistant.py`

Add cache lookup before tool execution and cache write after. Also invalidate on upload.

- [ ] **Step 1: In _handle_business_assistant_request (or assistant_chat), add cache lookup before execute_tool**

Find where `tool_registry.execute(tool_call)` is called in `assistant.py`. Wrap it:

```python
# Before execute_tool, attempt cache lookup
_cache = stack.get("tool_result_cache") or ext.tool_result_cache
_tenant = stack.get("tenant_id", "unknown")
_cache_key_args = tool_call.arguments or {}

cached_result = _cache.get(_tenant, tool_call.tool_name, _cache_key_args) if _cache else None

if cached_result is not None:
    tool_result = cached_result
    tool_result.metadata = {**(tool_result.metadata or {}), "from_cache": True}
else:
    try:
        tool_result = stack["tool_registry"].execute(tool_call)
    except Exception as e:
        tool_result = ToolResult.error(tool_call.tool_name, str(e))

    if _cache and tool_result.success and tool_result.data:
        _cache.set(_tenant, tool_call.tool_name, _cache_key_args, tool_result)
```

- [ ] **Step 2: In sales_upload route, invalidate cache after successful ingest**

After a successful CSV/Excel ingest (where `success=True` is returned), add:

```python
    if ext.tool_result_cache:
        ext.tool_result_cache.invalidate_tenant(tenant_id)
```

- [ ] **Step 3: Smoke test — two identical chat requests**

Start the app, send the same query twice via curl. Second response should have `from_cache: true` in the execution_trace (visible when debug=true) and respond noticeably faster.

```bash
cd apex && python app.py &
sleep 2
time curl -s -X POST http://localhost:5000/sales/chat -H "Content-Type: application/json" -d '{"message":"show top 5 products"}' > /dev/null
time curl -s -X POST http://localhost:5000/sales/chat -H "Content-Type: application/json" -d '{"message":"show top 5 products"}' > /dev/null
kill %1
```

Expected: second request is faster (sub-second vs first request's 1-3 seconds).

- [ ] **Step 4: Commit**

```bash
cd apex && git add blueprints/assistant.py && git commit -m "perf: add ToolResultCache lookup in chat handler, invalidate on upload"
```

---

## Task 19: Input Sanitization + Prompt Safety

**Files:**
- Modify: `apex/agent/prompts.py`
- Modify: `apex/blueprints/assistant.py` (apply sanitization)
- Modify: `apex/blueprints/sap.py` (apply sanitization)

- [ ] **Step 1: Add sanitize_for_prompt to prompts.py**

At the bottom of `apex/agent/prompts.py`, add:

```python
import re


def sanitize_for_prompt(user_input: str, max_length: int = 500) -> str:
    """Strip template injection patterns and enforce a length cap."""
    if not user_input:
        return ""
    cleaned = user_input.strip()
    cleaned = re.sub(r"\{[^}]{0,80}\}", "", cleaned)   # remove {template vars}
    cleaned = re.sub(r"[\r\n]+", " ", cleaned)           # collapse newlines
    cleaned = re.sub(r"\s{2,}", " ", cleaned)            # collapse whitespace
    return cleaned[:max_length].strip()
```

- [ ] **Step 2: Apply sanitization in assistant.py**

In `_handle_business_assistant_request` and any place `user_input` is passed to an LLM prompt, replace the raw value:

```python
from agent.prompts import sanitize_for_prompt
# ...
safe_input = sanitize_for_prompt(user_input)
# use safe_input in all LLM prompt calls instead of user_input
```

- [ ] **Step 3: Apply sanitization in sap.py**

In `execute_hana_query_flow`, before passing `user_input` to `PROMPT_TEMPLATE.format(...)`:

```python
from agent.prompts import sanitize_for_prompt
# at the start of execute_hana_query_flow:
user_input = sanitize_for_prompt(user_input)
```

- [ ] **Step 4: Write a quick test**

```python
# apex/tests/unit/test_prompts.py
from agent.prompts import sanitize_for_prompt


def test_removes_template_vars():
    assert "{schema}" not in sanitize_for_prompt("tell me {schema} stuff")


def test_collapses_newlines():
    result = sanitize_for_prompt("line1\nline2\nline3")
    assert "\n" not in result
    assert "line1" in result


def test_enforces_max_length():
    result = sanitize_for_prompt("x" * 1000, max_length=200)
    assert len(result) == 200


def test_empty_input():
    assert sanitize_for_prompt("") == ""
    assert sanitize_for_prompt(None) == ""
```

- [ ] **Step 5: Run tests**

```bash
cd apex && python -m pytest tests/unit/test_prompts.py -v
```

Expected: all 4 tests PASSED

- [ ] **Step 6: Commit**

```bash
cd apex && git add agent/prompts.py blueprints/assistant.py blueprints/sap.py tests/unit/test_prompts.py && git commit -m "security: add prompt sanitization to remove template injection and cap input length"
```

---

## Task 20: Rate Limiting on Auth Endpoints

**Files:**
- Modify: `apex/requirements.txt`
- Modify: `apex/extensions.py`
- Modify: `apex/app.py`
- Modify: `apex/blueprints/auth.py`

- [ ] **Step 1: Add flask-limiter to requirements.txt**

```
Flask
duckdb
flask-limiter
numpy
openpyxl
pandas
pdf2image
pdfplumber
Pillow
PyPDF2
pytesseract
python-docx
python-dotenv
redis
requests
sentence-transformers
hdbcli
```

- [ ] **Step 2: Install**

```bash
cd apex && pip install flask-limiter
```

- [ ] **Step 3: Add limiter to extensions.py**

Add at the top of `extensions.py`:

```python
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
```

At the end of `init_extensions(app, config)`, add:

```python
    limiter.init_app(app)
```

- [ ] **Step 4: Add rate limiting decorators to auth.py**

Add import at the top of `blueprints/auth.py`:

```python
from extensions import limiter
```

Then decorate routes:

```python
@auth_bp.route("/send_otp", methods=["POST"])
@limiter.limit("5 per minute; 20 per hour")
def send_otp():
    ...

@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def login():
    ...
```

- [ ] **Step 5: Verify app starts with limiter**

```bash
cd apex && python -c "from app import create_app; a = create_app(); print('Limiter OK')"
```

Expected: `Limiter OK` (no ImportError or AttributeError)

- [ ] **Step 6: Commit**

```bash
cd apex && git add requirements.txt extensions.py blueprints/auth.py && git commit -m "security: add Flask-Limiter rate limiting on OTP and login endpoints"
```

---

## Task 21: Streaming SSE Chat

**Files:**
- Modify: `apex/blueprints/assistant.py`
- Modify: `apex/static/js/workspaceShellV2.js`

Add a `/assistant/stream` endpoint that sends tool results immediately then streams the LLM summary token-by-token.

- [ ] **Step 1: Add stream endpoint to assistant.py**

```python
# In blueprints/assistant.py, add after existing imports:
from flask import Response, stream_with_context
import json as _json

from agent.prompts import SUMMARIZATION_PROMPT, sanitize_for_prompt
from models.schemas import ToolResult


@assistant_bp.route("/assistant/stream", methods=["POST"])
def assistant_stream():
    body = request.get_json(force=True) or {}
    user_input = (body.get("message") or "").strip()
    module_name = body.get("module", "sales")

    stack = get_sales_stack(current_app.root_path)
    assistant = stack["assistant"]
    tenant_id = stack["tenant_id"]
    _cache = stack.get("tool_result_cache")

    parsed_context = assistant.input_parser.parse(user_input)
    module_route = assistant.module_router.route(user_input, preferred_module=module_name)
    available_tools = stack["tool_registry"].get_tools_for_module(
        module_route.module, stack["permission_context"]
    )
    tool_call, _ = assistant.select_tool(
        user_input, parsed_context, available_tools, module_route.module
    )

    cached = _cache.get(tenant_id, tool_call.tool_name, tool_call.arguments) if _cache else None
    if cached:
        tool_result = cached
    else:
        try:
            tool_result = stack["tool_registry"].execute(tool_call)
        except Exception as e:
            tool_result = ToolResult.error(tool_call.tool_name, str(e))
        if _cache and tool_result.success and tool_result.data:
            _cache.set(tenant_id, tool_call.tool_name, tool_call.arguments, tool_result)

    viz = stack.get("visualization_service") or ext.sales_visualization_service
    viz_payload = viz.build(
        tool_call.tool_name,
        tool_result.data or [],
        tool_call.arguments,
        parsed_context,
    )

    def generate():
        # Event 1: tool result (immediate — no LLM wait)
        tool_event = {
            "tool_used": tool_call.tool_name,
            "data": tool_result.data,
            "rows_returned": tool_result.rows_returned,
            "elapsed_ms": tool_result.elapsed_ms,
            "visualization_type": viz_payload.visualization_type,
            "visualization_config": viz_payload.chart_config,
            "recommendation": viz_payload.recommendation,
            "confidence": viz_payload.confidence,
        }
        yield f"event: tool_result\ndata: {_json.dumps(tool_event)}\n\n"

        # Events 2..N: LLM summary tokens
        if tool_result.success and tool_result.data:
            prompt = SUMMARIZATION_PROMPT.format(
                user_input=sanitize_for_prompt(user_input),
                tool_name=tool_call.tool_name,
                tool_result=_json.dumps((tool_result.data or [])[:10]),
                response_context=_json.dumps({"module": module_route.module}),
            )
            for token in assistant.llm_service.generate_stream(prompt):
                yield f"event: token\ndata: {_json.dumps({'text': token})}\n\n"
        else:
            no_data_msg = assistant._build_no_data_answer(
                tool_call.tool_name, parsed_context, module_route.module
            )
            yield f"event: token\ndata: {_json.dumps({'text': no_data_msg})}\n\n"

        # Final event: follow-up suggestions
        yield f"event: done\ndata: {_json.dumps({'follow_up_suggestions': [], 'warnings': []})}\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
```

- [ ] **Step 2: Extend workspaceShellV2.js to use the stream endpoint**

Find the `handleChatSubmit` function in `static/js/workspaceShellV2.js`. Add a new function `submitViaStream` below it:

```javascript
function submitViaStream(userInput, module) {
    const evtSource = new EventSource(
        `/assistant/stream?${new URLSearchParams({ message: userInput, module })}`
    );
    // NOTE: EventSource uses GET. To send POST with body, use fetch + ReadableStream below.

    // For POST with JSON body we use fetch streaming instead:
    const chatBox = document.getElementById("chatBox") || document.getElementById("messages");
    const msgEl = document.createElement("div");
    msgEl.className = "assistant-message";
    chatBox.appendChild(msgEl);
    let summaryText = "";
    let toolResultRendered = false;

    fetch("/assistant/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: userInput, module }),
    }).then(resp => {
        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        function processChunk({ done, value }) {
            if (done) return;
            buffer += decoder.decode(value, { stream: true });
            const events = buffer.split("\n\n");
            buffer = events.pop();

            events.forEach(eventBlock => {
                const lines = eventBlock.split("\n");
                const eventType = (lines.find(l => l.startsWith("event:")) || "").replace("event:", "").trim();
                const dataLine = (lines.find(l => l.startsWith("data:")) || "").replace("data:", "").trim();
                if (!dataLine) return;

                try {
                    const payload = JSON.parse(dataLine);
                    if (eventType === "tool_result" && !toolResultRendered) {
                        toolResultRendered = true;
                        // Render chart if visualization_config present
                        if (payload.visualization_config && typeof renderChart === "function") {
                            renderChart(payload.visualization_config);
                        }
                    } else if (eventType === "token") {
                        summaryText += payload.text || "";
                        msgEl.textContent = summaryText;
                        chatBox.scrollTop = chatBox.scrollHeight;
                    } else if (eventType === "done") {
                        // Render follow-up suggestion buttons
                        if (payload.follow_up_suggestions && payload.follow_up_suggestions.length) {
                            renderFollowUpSuggestions(payload.follow_up_suggestions);
                        }
                    }
                } catch (_) {}
            });
            return reader.read().then(processChunk);
        }
        return reader.read().then(processChunk);
    });
}
```

Update the existing chat submit handler to call `submitViaStream` when the browser supports `ReadableStream`:

```javascript
// In handleChatSubmit or equivalent, replace the fetch call:
if (window.ReadableStream && window.TextDecoder) {
    submitViaStream(userInput, currentModule);
} else {
    // existing non-streaming path
    submitLegacy(userInput, module);
}
```

- [ ] **Step 3: Test streaming endpoint manually**

```bash
cd apex && python app.py &
sleep 2
curl -N -X POST http://localhost:5000/assistant/stream \
  -H "Content-Type: application/json" \
  -d '{"message": "show top 5 products", "module": "sales"}'
kill %1
```

Expected: SSE output with `event: tool_result` lines followed by `event: token` lines.

- [ ] **Step 4: Commit**

```bash
cd apex && git add blueprints/assistant.py static/js/workspaceShellV2.js && git commit -m "feat: add streaming SSE chat endpoint /assistant/stream — tool result instant, LLM summary streamed"
```

---

## Task 22: Test conftest + Integration Test

**Files:**
- Create: `apex/tests/__init__.py`
- Create: `apex/tests/unit/__init__.py`
- Create: `apex/tests/integration/__init__.py`
- Create: `apex/tests/conftest.py`
- Create: `apex/tests/integration/test_chat_flow.py`

- [ ] **Step 1: Create __init__.py files**

```bash
touch apex/tests/__init__.py apex/tests/unit/__init__.py apex/tests/integration/__init__.py
```

- [ ] **Step 2: Create conftest.py**

```python
# apex/tests/conftest.py
import pytest
from unittest.mock import MagicMock

from repositories.sales_repository import SalesRepository
from services.llm_service import LLMService


@pytest.fixture
def tenant_id():
    return "test-tenant-abc123"


@pytest.fixture
def in_memory_repo(tenant_id):
    """SalesRepository backed by an in-memory DuckDB with seed data."""
    repo = SalesRepository(db_path=":memory:", tenant_id=tenant_id)
    conn = repo._get_conn()
    # Seed minimal sales data
    conn.execute("""
        INSERT INTO sales_data (tenant_id, id, product_name, region, quantity, revenue, date)
        VALUES
            (?, 1, 'Product A', 'North', 100, 50000.0, '2024-01-15'),
            (?, 2, 'Product B', 'South', 80, 40000.0, '2024-01-20'),
            (?, 3, 'Product C', 'North', 60, 30000.0, '2024-02-10'),
            (?, 4, 'Product A', 'South', 90, 45000.0, '2024-02-18'),
            (?, 5, 'Product D', 'East',  20, 10000.0, '2024-01-05')
    """, [tenant_id] * 5)
    conn.execute("""
        INSERT INTO sales_dataset_metadata (tenant_id, dataset_name, row_count, uploaded_at, start_date, end_date)
        VALUES (?, 'test_seed', 5, NOW(), '2024-01-01', '2024-02-28')
    """, [tenant_id])
    conn.close()
    return repo


@pytest.fixture
def mock_llm():
    """LLMService that returns a predictable tool selection without calling Ollama."""
    llm = MagicMock(spec=LLMService)
    llm.generate_json.return_value = {"tool_name": "getTopProducts", "arguments": {"limit": 5}}
    llm.generate_text.return_value = "Top 5 products are A, B, C, D, E."
    llm.generate_stream.return_value = iter(["Top ", "products ", "are ", "A, B, C."])
    return llm
```

- [ ] **Step 3: Create integration/test_chat_flow.py**

```python
# apex/tests/integration/test_chat_flow.py
import pytest
from unittest.mock import MagicMock

from agent.deterministic_router import DeterministicRouter
from agent.input_parser import InputParser
from agent.module_router import ModuleRouter
from agent.orchestrator_v2 import SalesAssistantOrchestrator
from agent.planner import PlannerLite
from agent.tool_registry import ToolRegistry
from models.schemas import ToolResult
from tools.sales_tools import SalesTools


@pytest.fixture
def sales_orchestrator(in_memory_repo, mock_llm):
    sales_tools = SalesTools(in_memory_repo)
    registry = ToolRegistry(sales_tools, workspace_tools=None)
    return SalesAssistantOrchestrator(
        tool_registry=registry,
        llm_service=mock_llm,
        sales_repository=in_memory_repo,
        input_parser=InputParser(),
        module_router=ModuleRouter(),
        planner=PlannerLite(),
        deterministic_router=DeterministicRouter(),
    )


def test_top_products_routes_deterministically(sales_orchestrator):
    from agent.input_parser import InputParser
    from agent.permissions import ToolPermissionContext
    from models.module_config import ModuleConfig

    registry = sales_orchestrator.tool_registry
    cfg = ModuleConfig(
        client_name="Test",
        enabled_modules=("sales",),
        enabled_tools=(),
        assistant_mode="admin",
        company_name="Test",
    )
    perm = ToolPermissionContext.from_module_config(cfg)
    tools = registry.get_tools_for_module("sales", perm)

    parsed = InputParser().parse("show me top 5 products")
    tool_call, source = sales_orchestrator.select_tool("show me top 5 products", parsed, tools, "sales")

    assert tool_call.tool_name == "getTopProducts"
    assert source == "deterministic"
    assert mock_llm_not_called(sales_orchestrator)


def mock_llm_not_called(orch):
    return orch.llm_service.generate_json.call_count == 0


def test_top_products_returns_data(sales_orchestrator, in_memory_repo):
    from agent.input_parser import InputParser
    from agent.permissions import ToolPermissionContext
    from models.module_config import ModuleConfig

    registry = sales_orchestrator.tool_registry
    cfg = ModuleConfig("Test", ("sales",), (), "admin", "Test")
    perm = ToolPermissionContext.from_module_config(cfg)
    tools = registry.get_tools_for_module("sales", perm)

    parsed = InputParser().parse("show me top 5 products")
    tool_call, _ = sales_orchestrator.select_tool("show me top 5 products", parsed, tools, "sales")

    result = registry.execute(tool_call)

    assert result.success is True
    assert len(result.data) > 0
    assert "product_name" in result.data[0] or "product" in result.data[0]


def test_declining_keyword_routes_correctly(sales_orchestrator):
    from agent.input_parser import InputParser
    from agent.permissions import ToolPermissionContext
    from models.module_config import ModuleConfig

    registry = sales_orchestrator.tool_registry
    cfg = ModuleConfig("Test", ("sales",), (), "admin", "Test")
    perm = ToolPermissionContext.from_module_config(cfg)
    tools = registry.get_tools_for_module("sales", perm)

    parsed = InputParser().parse("which products are declining")
    tool_call, source = sales_orchestrator.select_tool("which products are declining", parsed, tools, "sales")

    assert tool_call.tool_name == "getDecliningProducts"
    assert source == "deterministic"
```

- [ ] **Step 4: Run all tests**

```bash
cd apex && python -m pytest tests/ -v
```

Expected: all tests pass (or integration tests skip gracefully if ToolRegistry API differs — fix any import errors).

- [ ] **Step 5: Commit**

```bash
cd apex && git add tests/ && git commit -m "test: add conftest, integration tests for chat routing, unit tests for router/cache/llm"
```

---

## Task 23: Model Upgrade + .env Update

**Files:**
- Modify: `apex/.env`

- [ ] **Step 1: Pull qwen2.5:7b via Ollama**

```bash
ollama pull qwen2.5:7b
```

Expected: model downloads and is listed in `ollama list`.

- [ ] **Step 2: Update .env**

Add or update these lines in `apex/.env`:

```env
OLLAMA_MODEL=qwen2.5:7b
SAP_VERIFY_TLS=false
```

`SAP_VERIFY_TLS=false` makes the existing TLS-skipping explicit rather than hardcoded.

- [ ] **Step 3: Update the hardcoded model in extensions.py (already reads from Config)**

Verify `extensions.py` uses `config.OLLAMA_MODEL` (set in Task 2). No code change needed if done correctly.

- [ ] **Step 4: Smoke test LLM with new model**

```bash
curl -s http://localhost:11434/api/generate \
  -d '{"model":"qwen2.5:7b","prompt":"Return JSON: {\"tool_name\":\"getSalesSummary\"}","stream":false}' \
  | python -m json.tool | grep response
```

Expected: response field contains `{\"tool_name\":\"getSalesSummary\"}` or similar valid JSON.

- [ ] **Step 5: Commit**

```bash
cd apex && git add .env && git commit -m "perf: upgrade Ollama model to qwen2.5:7b, add SAP_VERIFY_TLS config"
```

---

## Task 24: Full Test Run + Final Verification

- [ ] **Step 1: Run complete test suite**

```bash
cd apex && python -m pytest tests/ -v --tb=short
```

Expected: all tests pass. Fix any failures before proceeding.

- [ ] **Step 2: Start the app and verify key routes**

```bash
cd apex && python app.py &
sleep 2

# Home page
curl -s -o /dev/null -w "%{http_code}" http://localhost:5000/  # expect 200 or 302

# Workspace modules
curl -s http://localhost:5000/workspace/modules | python -m json.tool | head -5

# Chat (deterministic routing)
curl -s -X POST http://localhost:5000/sales/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"show top 5 products"}' \
  | python -m json.tool | grep -E "tool_used|selection_source"

# SAP health
curl -s http://localhost:5000/sales/health | python -m json.tool | head -5

kill %1
```

- [ ] **Step 3: Verify blueprint structure**

```bash
cd apex && python -c "
from app import create_app
a = create_app()
rules = [(r.rule, r.endpoint) for r in a.url_map.iter_rules()]
print(f'Total routes: {len(rules)}')
print('Sample routes:')
for rule, ep in sorted(rules)[:15]:
    print(f'  {rule} -> {ep}')
"
```

Expected: ~40+ routes, each under a blueprint (endpoint like `auth.login`, `workspace.workspace_page`, etc.)

- [ ] **Step 4: Final commit**

```bash
cd apex && git add -A && git commit -m "chore: final verification — all routes registered, tests passing, model upgraded"
```

---

## Summary of Changes

| Area | Before | After |
|------|--------|-------|
| app.py | 2,700 lines, all routes | ~150 lines, factory only |
| Tool routing | LLM call every request (~1-3s) | Keyword router first (<5ms), LLM only ~5% of queries |
| Repeat queries | Always re-execute | Redis cached (5 min TTL), instant |
| JSON parsing | Naive substring, crashes on multi-line | 4-strategy fallback, typed error |
| LLM timeout | 5s, no retry | 10s, 1 retry with 500ms backoff |
| Error handling | Raw 500s | Structured JSON with trace_id |
| Auth brute-force | Unlimited OTP attempts | 5/min, 20/hr rate limit |
| Prompt injection | Raw user input in prompts | Sanitized, 500-char cap |
| Test coverage | 2 files, basic | Unit + integration tests for critical paths |
| Ollama model | mistral:7b-instruct-q4_K_M | qwen2.5:7b (faster JSON, better precision) |
| Chat UX | Full response wait | Tool result immediate, LLM streams token-by-token |
