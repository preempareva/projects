# AI Workspace — Claude Code Project Guide

This is the root workspace for all AI/agent development. The primary project is **apex** (Sales Intelligence Assistant built with Flask + DuckDB + Redis + SAP HANA + ML).

## Folder Structure

```
AI/
├── apps/                   ← ACTIVE DEVELOPMENT WEB APPLICATIONS & SERVICES
│   ├── apex/               ← Flask Sales Intelligence app (Flask + DuckDB + Redis + SAP HANA + ML)
│   │   ├── app.py          ← Application factory (create_app), registers all blueprints
│   │   ├── config.py       ← Config class (env-based)
│   │   ├── extensions.py   ← Service singletons: Redis, LLM, DuckDB, limiter, digest_scheduler, ml_service, rbac_service, quick_actions_service, error_logger
│   │   ├── helpers.py      ← get_sales_stack(), _display_name_from_email(), _get_project_owner_identity()
│   │   ├── errors.py       ← register_error_handlers()
│   │   ├── date_filters.py ← Jinja date filter helpers
│   │   │
│   │   ├── blueprints/     ← Flask route handlers
│   │   │   ├── assistant.py   ← /assistant/* — chat routing, SAP HANA flow, workspace LLM
│   │   │   ├── auth.py        ← /auth/* — OTP login + RBAC register/approve flow; /api/me, /set-password/<token>
│   │   │   ├── home.py        ← / — index, project payload builder, designations
│   │   │   ├── projects.py    ← /projects/* — CRUD for projects
│   │   │   ├── workspace.py   ← /workspace/* — state API, file upload/attach, module views
│   │   │   ├── sap.py         ← /sap/* — SAP HANA report execution (API only, no templates)
│   │   │   ├── tools_bp.py    ← /tools/* — Python tool runner endpoints
│   │   │   ├── ml.py          ← /ml/* — ML REST API (train, status, forecast, demand, anomalies, segments, insights)
│   │   │   ├── inventory.py   ← /inventory/* — UNIFIED hub: AutoStock+InventIQ+LiveStock tabs
│   │   │   │                     APIs: /api/po-table, /api/predictive, /api/master/brands, /api/master/branches
│   │   │   ├── autostock.py   ← /autostock/* — PO↔stock mapping; /api/map-all, /api/map-single, /api/material-stock
│   │   │   ├── inventiq.py    ← /inventiq/* — WOS analytics; /api/wos-analysis, /api/sap-inventory, /api/fill-days
│   │   │   ├── livestock.py   ← /livestock/* — real-time stock monitor; /api/stock, /api/sap-refresh, /api/branch-stock
│   │   │   ├── pdf_extractor.py ← /pdf-extractor/* — AI invoice extraction via Groq; /extract, /download-excel
│   │   │   ├── tickets.py       ← /tickets/* — Service Ticket System (create/view/assign/resolve; JSON-file persistence)
│   │   │   └── admin.py       ← /admin/* — RBAC admin panel; /users, /users/pending, /users/<id>/approve, /audit, /system/health
│   │   │
│   │   ├── agent/          ← LLM orchestration layer
│   │   │   ├── orchestrator_v2.py    ← Main: select_tool() → PlannerLite → execute → format
│   │   │   ├── planner.py            ← PlannerLite: keyword-based tool override after select_tool()
│   │   │   ├── deterministic_router.py ← Fast keyword→tool routing (no LLM)
│   │   │   ├── module_router.py      ← Routes query to active module (sales/projects/files…)
│   │   │   ├── tool_registry.py      ← All registered tool definitions (sales + workspace + ML tools)
│   │   │   ├── input_parser.py       ← Pre-processes user input
│   │   │   ├── permissions.py        ← Permission context for tools
│   │   │   └── prompts.py            ← System prompt builders (table-first output rules + ML routing)
│   │   │
│   │   ├── services/       ← Business logic & integrations
│   │   │   ├── workspace_state_service.py  ← Builds overview_cards, spotlight_cards, highlights, table per module+view
│   │   │   ├── ml_service.py               ← ML predictive engine: 4 models trained per tenant on DuckDB data
│   │   │   ├── sap_api_service.py          ← SAP HANA queries via hdbcli. Columns come back UPPERCASE.
│   │   │   ├── sales_context_service.py    ← SalesContextFactory — assembles full sales_stack dict
│   │   │   ├── llm_service.py              ← Ollama wrapper (LLMService): generate(), stream(), ensure_ollama_running()
│   │   │   ├── conversation_store.py       ← Redis-backed per-session conversation history
│   │   │   ├── project_registry_service.py ← Project CRUD
│   │   │   ├── project_tracker_service.py  ← Use-case tracker (from uploaded Excel)
│   │   │   ├── project_context_service.py  ← Active project context assembly
│   │   │   ├── workspace_manifest_service.py ← Module/view manifest loading
│   │   │   ├── visualization_service.py    ← Chart/table rendering helpers
│   │   │   ├── sales_ingestion_service.py  ← Excel/CSV upload → DuckDB ingestion + auto ML retrain
│   │   │   ├── document_service.py         ← File attachment management
│   │   │   ├── hybrid_rag.py               ← Redis vector search + BM25 retrieval
│   │   │   ├── ocr_service.py              ← OCR for uploaded documents
│   │   │   ├── powerbi_*.py                ← Power BI embed/query/service wrappers
│   │   │   ├── python_runner_service.py    ← Sandboxed Python tool execution
│   │   │   ├── tool_runner_service.py      ← Tool run history tracking
│   │   │   ├── telemetry_service.py        ← Query telemetry logging
│   │   │   ├── daily_digest_service.py     ← Daily digest email builder
│   │   │   ├── digest_scheduler.py         ← Threading-based daily digest scheduler (9am IST, no APScheduler)
│   │   │   ├── email_service.py            ← Shared SMTP email helpers
│   │   │   ├── error_logger.py             ← StructuredErrorLogger: JSON log + recent_errors(limit=N)
│   │   │   ├── context_builder.py          ← Chat context assembly utilities
│   │   │   ├── formatter.py                ← Response formatting helpers
│   │   │   ├── quick_actions_service.py    ← Quick-action shortcuts (Redis-backed)
│   │   │   ├── user_service.py             ← User management helpers
│   │   │   ├── tool_import_service.py      ← Dynamic tool import utilities
│   │   │   ├── table_extraction_service.py ← Table data extraction helpers
│   │   │   └── rbac_service.py            ← RBAC: SQLite3 user/permission store. Module-level (not class-based)
│   │   │
│   │   ├── repositories/
│   │   │   ├── sales_repository.py    ← DuckDB queries: dataset_status, health, usecases, etc.
│   │   │   └── ml_repository.py       ← DuckDB ML tables: ml_model_registry, ml_predictions_cache
│   │   │
│   │   ├── models/
│   │   │   ├── module_config.py       ← ModuleConfig (enabled_modules, client_name)
│   │   │   ├── workspace_manifest.py  ← WorkspaceManifest / ViewManifest dataclasses
│   │   │   ├── schemas.py             ← Pydantic request/response schemas
│   │   │   └── tool_definition.py     ← ToolDefinition model
│   │   │
│   │   ├── tools/
│   │   │   ├── sales_tools.py         ← getSalesSummary, getDatasetHealth, getTopProducts, etc.
│   │   │   ├── workspace_tools.py     ← Workspace-level tools
│   │   │   └── ml_tools.py            ← LLM-callable ML tools: forecastRevenue, predictDemand, etc.
│   │   │
│   │   ├── data/
│   │   │   ├── master_data.py         ← 185 SAP Purchasing Groups (brands) + all branch/plant codes
│   │   │   └── rbac.db                ← SQLite3 RBAC database: users, permissions, audit_log, etc.
│   │   │
│   │   ├── engines/
│   │   │   ├── po_mapping_engine.py   ← POMappingEngine: map_single(), map_all()
│   │   │   ├── wos_engine.py          ← WOSEngine: weeks-of-stock analysis
│   │   │   ├── transfer_engine.py     ← TransferEngine: inter-branch transfer recommendations
│   │   │   ├── stock_monitor.py       ← StockMonitor: in-memory stock state (Redis-backed)
│   │   │   └── alert_engine.py        ← AlertEngine: evaluate_po_mapping(), evaluate_live_stock()
│   │   │
│   │   ├── integrations/
│   │   │   ├── sap_connector.py       ← SapConnector; SIMULATE flag (True unless REAL_SAP=true env var)
│   │   │   └── data_ingestion.py      ← ingest_file() for InventIQ uploads
│   │   │
│   │   ├── templates/
│   │   │   ├── base.html              ← Base layout (shared nav, theme toggle, meta)
│   │   │   ├── workspace.html         ← Main workspace shell (project grid, overlay, tabs, JS IIFE)
│   │   │   ├── index_v2.html          ← Home page (updated) — Inventory Hub + module links
│   │   │   ├── login.html             ← Login page
│   │   │   ├── signup.html            ← Registration / signup page
│   │   │   ├── inventory/             ← UNIFIED inventory hub templates (3 tabs)
│   │   │   ├── autostock/             ← Standalone AutoStock page (3 tabs: PO/Material/Branch)
│   │   │   ├── inventiq/              ← Standalone InventIQ page
│   │   │   ├── livestock/             ← Standalone LiveStock page
│   │   │   ├── pdf_extractor/         ← Invoice extractor UI
│   │   │   ├── tickets/               ← Service Ticket System templates
│   │   │   ├── set_password.html      ← Token-based password setup
│   │   │   ├── 403.html               ← Access denied
│   │   │   └── admin/                 ← Admin panel templates (5 tabs)
│   │   │
│   │   ├── static/
│   │   │   ├── css/main.css           ← All styles (~8055 lines). Tone variants, spotlight cards, etc.
│   │   │   ├── css/inventory.css      ← Inventory hub styles (:root + body.dark-mode tokens)
│   │   │   ├── css/tickets.css        ← Service ticket system styles
│   │   │   ├── js/workspaceShellV2.js ← Frontend: renderCards, renderSpotlights, renderTable, markdownTableToHtml
│   │   │   ├── js/salesAssistantV2.js ← Sales assistant chat UI (streaming, voice, quick actions)
│   │   │   ├── js/aiLoader.js         ← AI loading animation helper
│   │   │   ├── js/theme.js            ← Dark/light theme toggle
│   │   │   ├── js/voice.js            ← Voice input helper
│   │   │   └── js/reports.js          ← SAP report launcher
│   │   │
│   │   ├── .env                   ← Local env vars (JBL_TRACKER_PATH, REAL_SAP=false, REDIS_URL). Loaded by config.py at startup.
│   │   ├── start.sh               ← Quick-start: starts Redis (if not running) then Gunicorn on PORT (default 5000) with gevent workers
│   │   ├── Dockerfile             ← Container image (python:3.10-slim, port 8005, /app/data/storage for DuckDB)
│   │   ├── Procfile               ← Heroku/render process definition (web: gunicorn app:app)
│   │   ├── DEPLOYMENT_GUIDE.md    ← Step-by-step AWS deployment guide
│   │   ├── deploy/                ← AWS deployment assets
│   │   │   ├── deploy.sh          ← Interactive full deployment script: prompts secrets, writes .env, installs systemd+nginx (USE THIS)
│   │   │   ├── setup_aws.sh       ← Legacy one-shot provisioning script (no secrets prompting)
│   │   │   ├── apex.service       ← systemd unit template (__APEX_DIR__ / __APEX_USER__ placeholders)
│   │   │   ├── nginx.conf         ← Nginx reverse proxy (port 80 → 127.0.0.1:5000)
│   │   │   └── aws_env_template.env ← Template for all required AWS env vars
│   │   └── tests/                 ← pytest suite (chat_flow, deterministic_router, llm, etc.)
│   │
│   ├── n8n-mcp/                ← n8n MCP server (full n8n integration)
│   └── universal-pdf-extractor/ ← PDF Invoice extractor tool (Groq LLM backend)
│
├── services/                   ← GLOBAL CORE & LAUNCHED SERVICES
│   └── redis/                  ← Local Redis server executable and configuration for Windows
│
├── reference/                  ← REFERENCE IMPLEMENTATIONS, EXPERIMENTAL REPOS, & ARCHIVES
│   ├── Code 1/                 ← Claude Code TypeScript source (reference + bundled skills)
│   ├── Code 2/                 ← claw-code Python+Rust port (reference)
│   ├── Jarvis/                 ← Stanford's personal AI agent (local-first desktop companion)
│   ├── Kimi-K2/                ← Technical reports and papers framework
│   └── zips/                   ← Reference ZIP archives (Code 1.zip, Code 2.zip, askme.zip)
│
├── _agents/                    ← SYSTEM & MODEL AGENT LIBRARIES
│   ├── claude-code-skills/     ← 100+ LN skills (Agile task management, audit, bootstrap)
│   │   ├── skills-catalog/     ← ln-001 through ln-900+ skills
│   │   └── mcp/                ← hex-line-mcp + hex-graph-mcp (built)
│   ├── superpowers/            ← Dev workflow skills (brainstorming, TDD, debugging, etc.)
│   ├── gstack/                 ← Full-stack agent orchestration system
│   └── claude-mem/             ← Alternative memory system
│
├── data/                       ← Core data store, logs, outputs, and uploads
├── .mcp.json                   ← Active model context protocol configuration
├── start_redis.bat             ← Launcher script for Windows Redis (now points to services/redis)
└── CLAUDE.md                   ← This workspace navigation guide
```

## Active MCP Servers

Configured in `.mcp.json` at root and `apex/.mcp.json`:

| Server | Purpose |
|--------|---------|
| `StitchMCP` | Google Stitch design-to-code |
| `supabase-mcp-server` | Supabase database operations |
| `code-review-graph` | Code knowledge graph (8x token reduction) |
| `hex-line` | Hash-verified file editing with token efficiency |
| `hex-graph` | Deterministic code graph for architecture queries |

## Installed Skills (Global ~/.claude/skills/)

**n8n Skills:** n8n-code-javascript, n8n-code-python, n8n-expression-syntax, n8n-mcp-tools-expert, n8n-node-configuration, n8n-validation-expert, n8n-workflow-patterns

**Stitch/Design Skills:** design-md, enhance-prompt, react-components, remotion, stitch-design, stitch-loop, shadcn-ui

**Superpowers Dev Skills:** brainstorming, dispatching-parallel-agents, executing-plans, finishing-a-development-branch, receiving-code-review, requesting-code-review, subagent-driven-development, systematic-debugging, test-driven-development, using-git-worktrees, using-superpowers, verification-before-completion, writing-plans, writing-skills

## Apex Project Stack

- **Framework:** Flask (Python), app factory pattern (`create_app`)
- **Database:** DuckDB (local analytics), Redis (cache + vector search + session)
- **AI:** Ollama local LLM (qwen2.5:7b default) via LLMService; SentenceTransformer embeddings. Set `OLLAMA_MODEL` / `OLLAMA_API_URL` env vars to change model. `ANTHROPIC_API_KEY` is provisioned in the deploy env template for future use.
- **ML:** scikit-learn, statsmodels, xgboost, joblib, scipy (see ML section below)
- **Data Sources:** SAP HANA (via hdbcli), Excel/CSV uploads → DuckDB ingestion, JBL Tracker Excel → temp SO/PO data source (`services/jbl_tracker_service.py`)
- **Auth:** OTP email-based login + RBAC registration/approval flow (set-password token, 24hr TTL); session stored in Redis
- **Key Services:** LLMService, SalesContextFactory, WorkspaceStateService, VisualizationService, SapApiService, MLService, rbac_service (module), QuickActionsService, StructuredErrorLogger

### Running Apex

```bash
cd apex
pip install -r requirements.txt
# .env is already present at apex/.env — edit JBL_TRACKER_PATH if the Excel moves
python app.py            # dev: runs on port 8005
# OR for production-like gunicorn:
bash start.sh            # starts Redis + gunicorn on PORT (default 5000)
```

**AWS deployment (Ubuntu 22.04 EC2):**
```bash
# From within the apex/ directory on the server:
bash deploy/deploy.sh    # interactive: prompts secrets, writes .env, installs systemd + nginx
sudo systemctl status apex
```

---

## Architecture: Chat Routing

The chat pipeline in `blueprints/assistant.py → _handle_business_assistant_request()`:

```
Frontend POST /assistant/chat
  → active_module + query_mode from request
  → if active_module == "system_auto": module_router.route(input) → active_module
  → AUTO-FALLBACK: if sales + workspace mode + DuckDB row_count==0 + sap_api_service → sap_hana mode
  → if query_mode == "sap_hana": execute_hana_query_flow()
  → if query_mode == "general": _execute_general_chat_once()
  → else (workspace): orchestrator_v2.run() → DuckDB/ML tools
```

**Critical gotcha — PlannerLite override:** `orchestrator_v2.py` calls `select_tool()` (deterministic router) first, then `PlannerLite` in `planner.py` runs AFTER and can override the tool selection via `plan.steps`. `DATASET_HEALTH_KEYWORDS` in `planner.py` was previously too broad (contained "clean", "missing", etc.) — now uses multi-word precise phrases only.

**SAP HANA column names always come back UPPERCASE** regardless of SQL alias casing. The rename map in `workspace_state_service._build_sap_sales_summary()` handles the known columns.

**SAP date format:** Use `YYYYMMDD` (not `YYYY-MM-DD`) for SAP HANA date filters.

**Table-first chat:** SYSTEM_PROMPT and SUMMARIZATION_PROMPT instruct the LLM to always format multi-row data as a markdown table (`| col | col |`). The frontend `markdownTableToHtml()` parses that and renders a styled HTML table inline — no user prompt needed. Single-fact answers stay as prose.

---

## Architecture: ML Predictive System

`MLService` in `services/ml_service.py` — trains 4 models per tenant on their DuckDB sales data.

### Models

| Model | Algorithm | Purpose |
|-------|-----------|---------|
| `forecaster` | Holt-Winters ExponentialSmoothing | 3-month revenue forecast |
| `demand_predictor` | GradientBoostingRegressor (lag features) | Per-product/region demand prediction |
| `anomaly_detector` | Z-score vs historical baseline | Regional revenue anomaly detection |
| `product_segmenter` | KMeans (k=4) | Product lifecycle: declining/stable/growing/star |

### Training Triggers

1. **Excel/CSV upload** → `sales_ingestion_service.ingest_file()` calls `ml_service.train_all(tenant_id)` automatically after ingestion (requires MIN_ROWS_ML = 30 rows)
2. **SAP HANA workspace load** → `workspace_state_service._build_sap_sales_summary()` calls `ml_service.train_from_sap_data(tenant_id, monthly_trend, ...)` — trains the forecaster from SAP monthly revenue trend data (requires ≥ 3 months)

### Model Persistence

Models saved to disk via joblib: `{SALES_DB_ROOT}/ml_models/{safe_tenant_id}/{model_name}.joblib`

ML metadata tables in same DuckDB file as sales data: `ml_model_registry`, `ml_predictions_cache`

### LLM-Callable ML Tools (registered in ToolRegistry)

| Tool | Trigger keywords |
|------|-----------------|
| `forecastRevenue` | forecast, future revenue, projected sales, next quarter |
| `predictDemand` | demand prediction, expected demand, stock planning |
| `detectAnomalies` | anomalies, unusual patterns, outliers, unexpected drops/spikes |
| `segmentProducts` | product segments, star products, declining SKUs, lifecycle |
| `getMLInsights` | AI insights, predictive overview, intelligent analysis |
| `trainModels` | retrain, refresh models |
| `getModelStatus` | model status, trained, last trained |

### ML REST API (`blueprints/ml.py`)

```
POST /ml/train          — trigger training for current tenant
GET  /ml/status         — model registry status
GET  /ml/forecast       — revenue forecast (?periods=3&product=X&region=Y)
GET  /ml/demand         — demand prediction (?product=X&region=Y)
GET  /ml/anomalies      — regional anomaly detection
GET  /ml/segments       — product segmentation
GET  /ml/insights       — combined ML brief
```

---

## Architecture: Inventory Intelligence

Four modules share `inventory.css` and the `engines/` layer. All can be accessed individually or via the unified hub at `/inventory`.

### Entry Points

| URL | Blueprint | Description |
|-----|-----------|-------------|
| `/inventory` | `inventory_bp` | **Unified hub** — all three modules as tabs |
| `/autostock` | `autostock_bp` | Standalone AutoStock page |
| `/inventiq` | `inventiq_bp` | Standalone InventIQ page |
| `/livestock` | `livestock_bp` | Standalone LiveStock page |
| `/pdf-extractor` | `pdf_extractor_bp` | Invoice PDF extractor |

### Simulation Mode

`integrations/sap_connector.py` has `SIMULATE = os.getenv("REAL_SAP", "false").lower() != "true"`. `apex/.env` sets `REAL_SAP=false`, so **all inventory APIs always run in simulation mode** using `_SIM_STOCK` and `_SIM_PO` dicts. Set `REAL_SAP=true` and configure SAP HANA credentials to go live. **Exception:** PO table, WOS, Ageing, and Fill-days come from the real JBL tracker Excel (5,726 rows), not from simulation — see JBL tracker notes below.

### AutoStock (`/autostock`)

- **`/api/map-all`** — bulk PO mapping using `POMappingEngine`; uses SAP live if available
- **`/api/map-single/<po>`** — single PO coverage check
- **`/api/material-stock`** — material-wise aggregated stock+transit+PO demand+gap

**`/inventory/api/po-table`** — SAP-format PO table (Name, Customer, PO No, PO Expiry, Material, Pur.Grp, Brand, SO Qty, Invoice Qty, Invoice Date, Pending Qty, Status, Stock, Transit). PO integration link from SAP deferred — currently simulated.

**`/inventory/api/predictive`** — per-material: avg monthly demand, months of cover, 2-month safety stock target, surplus/deficit. Health bands: HEALTHY ≥3mo · LOW 1-3mo · CRITICAL <1mo · STOCKOUT.

### InventIQ (`/inventiq`)

- **`/api/sap-inventory`** — pulls stock+transit from SAP reports, formats as inventory rows
- **`/api/wos-analysis`** — weeks-of-stock per SKU via `WOSEngine`
- **`/api/fill-days`** — branch-average fill days (PO→SO→Invoice→Delivery)
- **`/api/transfer-recommendations`** — inter-branch transfer plan via `TransferEngine`
- Template auto-initialises: `autoInit()` IIFE calls `loadWOSData()` which fetches from JBL tracker

**`/inventory/api/wos-data`** — WOS rows from JBL tracker (`?branch=&brand=`). Returns per-material: so_qty, invoice_qty, pending_qty, avg_daily_demand, wos, wos_status (LOW/OK/EXCESS).

**`/inventory/api/wos-export`** — Excel download of WOS data (same filters). Headers: Material, Description, Branch, Brand, SO Qty, Invoice Qty, Pending Qty, Pending Value, Avg PO Age, Avg Daily Demand, WOS, Status.

**`/inventory/api/ageing`** — Ageing report from JBL tracker (`?view=vendor|branch&branch=&brand=`). Vendor view: per material/brand with avg_age_days and bucket. Branch view: per plant with counts per bucket (0-30/31-60/61-90/90+ days).

**`/inventory/api/ageing-export`** — Excel download of ageing data.

**`/inventory/api/alerts/email`** (POST) — Sends inventory alert emails. Body: `{type, recipients, message}`. Reads `SMTP_HOST/PORT/USER/PASS` from env; returns `{status:"skipped"}` gracefully if SMTP not configured.

### LiveStock (`/livestock`)

- **`/api/stock`** — returns `{stock: [...], alerts, dispatch_log}` from `StockMonitor`
- **`/api/sap-refresh`** (POST) — pulls SAP stock/transit and upserts into `StockMonitor`
- **`/api/branch-stock`** — plant-wise stock+transit from SAP or `_SIM_BRANCH_STOCK`
- `_autoRefreshed` flag in template triggers one SAP refresh automatically when stock is empty on first load
- `_PLANT_BRANCHES` dict built from `data/master_data.py` at import time — real SAP plant codes
- **Hide BOXD filter** — `#lsHideBoxd` checkbox in UI; filters client-side via `lsFilterBrand()` by matching `BOXD` in model/SKU field

### PDF Invoice Extractor (`/pdf-extractor`)

- **`/extract`** (POST) — accepts PDF file; extracts text via `pdfplumber` (fallback: `PyPDF2`); calls Groq API (`llama-3.3-70b-versatile` → `llama3-8b-8192`) to extract line items as JSON
- **`/download-excel`** (POST) — builds `.xlsx` from extracted data via `excel_builder`
- Requires `GROQ_API_KEY` in `.env` and `groq`, `pdfplumber`, `PyPDF2` packages installed
- `services/pdf_extractor/config.py → get_groq_client()` — returns `None` silently if key missing → falls back to regex

### Master Data (`data/master_data.py`)

```python
PURCHASING_GROUPS  # dict: pgr_code → brand_name (185 entries from SAP)
BRANCHES           # list of {plant, code, name} (all India branches + warehouses)
get_brand_name(pgr_code)      # lookup helper
get_branch_name(plant_code)   # lookup helper
brands_as_options()           # [{value, label}] for <select> dropdowns
branches_as_options()         # [{value, label}] for <select> dropdowns
```

Used in `inventory.py` template context and `/api/master/brands`, `/api/master/branches` endpoints.

### Smart Chat (Inventory Context)

`blueprints/assistant.py` detects inventory queries via `_is_inventory_query()` keyword list and calls `_get_inventory_context()` which:
1. Pulls PO mapping summary (total/covered/partial/critical counts + critical PO list)
2. Checks StockMonitor for zero/low stock
3. Reads `_SIM_BRANCH_STOCK` for branch totals
4. Injects snapshot into Ollama prompt as context
5. Falls back to returning raw inventory data as answer if Ollama unavailable

---

## Architecture: Workspace State

`WorkspaceStateService.build_view_state(module_name, view_name)` returns a dict with:
- `overview_cards` → rendered by `renderCards()` as tone-colored KPI cards
- `spotlight_cards` → rendered by `renderSpotlights()` as gradient article cards
- `highlights` → rendered by `renderList("workspaceHighlights")` as teal dot-bullet pills
- `table` → rendered by `renderTable()` (auto-hides panel when empty)
- `warnings`, `artifacts`, `guide_steps`, `workspace_actions`

When DuckDB has no data and SAP HANA is configured, `_build_sap_sales_summary()` is called automatically to serve live SAP data. This also fires `ml_service.train_from_sap_data()` silently to keep the forecaster current from live data.

`WorkspaceStateService` constructor now accepts `ml_service=` kwarg (passed from `helpers.py → get_sales_stack()` via `ext.ml_service`).

---

## Architecture: Project & Use-Case Grid

`blueprints/home.py → _build_project_payload(sales_stack)` returns:
- `projects` — from `sales_stack["projects"]` (registry)
- `use_cases` — from `repo.list_usecases(limit=50)` (uploaded tracker Excel)
- `current_project`, `project_count`, `project_owner_key`

In `templates/workspace.html`, the project grid (`#projectList`) renders:
1. Regular `.proj-card` for each project
2. `.proj-card.proj-card--usecase` for each use case (purple left border, violet gradient, 💡 eyebrow)

Clicking any card opens the overlay (`#projOverlay`). `populateViewMode()` checks `card.dataset.cardType === 'usecase'` and hides Edit/Delete/Make-Active buttons for use-case cards. The eyebrow reads "AI Use Case" instead of "Project".

Tab data (`overview`, `portfolio`, `roi`, `engines`) is fetched fresh on each card open — `tabDataLoaded` cache is cleared at the top of `populateViewMode()`.

---

## Frontend Key Files

### `templates/workspace.html`
- Project card grid + use-case cards (Jinja)
- Overlay: view mode → edit form (project only)
- Tab system: overview / portfolio / ROI / engines — lazy-loaded via `/workspace/projects/state?view=X&project_id=Y`
- All logic in a `<script>` IIFE at bottom of file

### `static/js/workspaceShellV2.js`
- `renderCards(cards)` — KPI stat cards, hides `#workspaceCards` when empty
- `renderSpotlights(cards)` — spotlight article cards
- `renderList(id, items)` — generic list (highlights, warnings)
- `renderTable({title, rows})` — table with `#workspaceTablePanel` hide-when-empty
- `renderAnswer(payload)` — chat response rendering; calls `markdownTableToHtml(answer)` so LLM markdown tables render as styled HTML automatically
- `markdownTableToHtml(text)` — parses `| col |` markdown tables in answer text → HTML `<table class="md-table">`. Falls back to `escapeHtml` for prose.
- `renderGuideSteps`, `renderViewNav`, `renderWarnings`

**Auto-table logic in `renderAnswer`:**
1. `payload.data` array → `renderTable()` (tool data)
2. `payload.result` array → `renderTable()` (SAP HANA data)
3. `payload.data` object → key/value summary table
4. LLM `answer` string with `|` markdown → `markdownTableToHtml()` inline table

**`submitSapReport` order:** `renderSapReportMeta` → `loadState` → `renderAnswer`. Critical: `renderAnswer` must come last so `loadState`→`renderState`→`renderTable({})` doesn't wipe the result table.

### `static/css/main.css`
- **Tone variants** (`.tone-teal/blue/amber/green/slate`) on `.workspace-stat-card` — gradient bg + colored value/label
- **Spotlight cards** (`#workspaceShell .workspace-spotlight-card`) — 20px radius, teal gradient, hover lift, eyebrow pill
- **Highlights list** (`#workspaceShell #workspaceHighlights .workspace-list-item`) — teal-tinted with `::before` dot bullet
- **Use-case cards** (`.proj-card--usecase`) — purple left border, violet gradient, hover shadow
- **Status badges** for `in-progress`, `complete`, `live`, `planned` (in addition to `active`, `completed`, `on-hold`)
- **Workspace-page stat card overrides** — larger values (1.25rem 800wt), uppercase labels, hover lift
- **`.md-table`** inside `.workspace-answer-copy` — teal header bg, row hover, dark-mode variants; used for LLM-generated markdown tables

### `agent/prompts.py`
- `SYSTEM_PROMPT` — table-first data output rules: "When presenting multiple data points, ALWAYS format as a markdown table. Never present tabular data as bullet points."
- `TOOL_SELECTION_PROMPT` — routes to sales tools + 5 ML tools (forecastRevenue, predictDemand, detectAnomalies, segmentProducts, getMLInsights)
- `SUMMARIZATION_PROMPT` — "If data has multiple rows, format it as a markdown table."

---

## Architecture: RBAC & Access Control

`services/rbac_service.py` — SQLite3-backed role/permission system. Module-level (not a class). `init_rbac(db_path)` sets `_DB_PATH` and creates all tables on startup.

### Database Tables

| Table | Purpose |
|-------|--------|
| `users` | email, full_name, department, role, status (pending/active/rejected/suspended), hashed_password |
| `permissions` | user_id → module permission string (e.g. `inventory.view`, `sales.edit`) |
| `audit_log` | actor_email, action, target_email, detail, created_at |
| `approval_tokens` | user_id → urlsafe 32-byte token, expires_at (24hr TTL); for set-password link |

### Auth Flow

```
User → /auth/register → status='pending'
Admin → /admin → approve_user() → generates token → set-password email sent
User → /auth/set-password/<token> → sets password → status='active'
User → /auth/login → session['user']=email, session['sales_role']=role
```

### Decorators (`services/rbac_decorators.py`)

| Decorator | Effect |
|-----------|--------|
| `@login_required` | Redirects to login if no session |
| `@admin_required` | Returns 403 if `session['sales_role'] != 'admin'` |
| `@require_permission('x.y')` | Returns 403 if user lacks that permission string |

### Admin Panel (`/admin`)

`admin_bp` registered via `app.register_blueprint(admin_bp, url_prefix='/admin')` — NO prefix in blueprint constructor.

| Route | Description |
|-------|-------------|
| `GET /admin/` | Admin panel HTML (`@admin_required`) |
| `GET /admin/users` | All users list (`{users: [...]}`) |
| `GET /admin/users/pending` | Pending approval queue |
| `POST /admin/users/<id>/approve` | Approve + emit set-password URL |
| `POST /admin/users/<id>/reject` | Reject user |
| `POST /admin/users/<id>/deactivate` | Suspend active user |
| `POST /admin/users/create` | Admin-create user (status=active immediately) |
| `GET/PUT /admin/users/<id>/permissions` | Read/write permission strings |
| `GET /admin/audit` | Last 60 audit entries; keys: action, performed_by, target_user, details, created_at |
| `GET /admin/system/health` | `{rbac: {pending_users, active_users, total_users, total_permissions}, checks: {...}}` |

### New Auth Routes (`/auth`)

| Route | Description |
|-------|-------------|
| `GET /auth/set-password/<token>` | Password setup page; passes `expired=True` context if token expired |
| `POST /auth/set-password/<token>` | Sets hashed password, marks user active, deletes token |
| `GET /auth/api/me` | Returns `{email, full_name, role, department, status}` for session user |
| `GET /auth/api/me/permissions` | Returns permission strings for session user |

### extensions.py Wiring

`rbac_service` is the **module** itself (there is no `RBACService` class to instantiate):
```python
import services.rbac_service as _rbac
rbac_db = getattr(config, 'RBAC_DB', None) or os.path.join(app.root_path, 'data', 'rbac.db')
_rbac.init_rbac(db_path=rbac_db)
rbac_service = _rbac

# error_logger — StructuredErrorLogger writes JSON log to logs/apex_errors.log
# Also exposed on /health → checks["recent_errors"]
error_logger = StructuredErrorLogger(log_file=os.path.join(app.root_path, "logs", "apex_errors.log"))
```

---

## Known Quirks & Gotchas

| Area | Gotcha |
|------|--------|
| SAP HANA | Column names always UPPERCASE in results |
| SAP HANA | Date filter format must be `YYYYMMDD` |
| PlannerLite | Runs AFTER deterministic router and can override tool selection — keywords must be multi-word precise phrases |
| Tab cache | `tabDataLoaded` is per-session; cleared at top of `populateViewMode()` on every card open |
| Use-case overlay | `data-card-type="usecase"` attribute gates Edit/Delete/MakeActive buttons |
| DuckDB empty | Auto-fallback to SAP HANA in `assistant.py` when `row_count == 0` and `sap_api_service` configured |
| ML training | Skipped silently if DuckDB has < 30 rows (MIN_ROWS_ML). SAP training skipped if < 3 months trend data. |
| ML models | Stored at `{SALES_DB_ROOT}/ml_models/{safe_tenant_id}/` — safe_tenant replaces `:`, `/`, `\` with `-` |
| ML repo cache | `MLService._repo_cache` keeps one `MLRepository` per tenant in memory — no reconnect overhead |
| hex-line edits | Always use anchors from fresh `read_file` or `grep_search(edit_ready=true)` — hashes change after every edit |
| `set_line` | Dangerous in templates — use `replace_between` with both start+end anchors for precision |
| Dockerfile Python version | Dockerfile uses `python:3.10-slim`; `setup_aws.sh` / `deploy.sh` install Python 3.11. Keep in sync if rebuilding the image. |
| Tickets data path | `blueprints/tickets.py` stores tickets at `data/tickets.json` relative to apex root — auto-created on first write. Excluded from `deploy.sh` rsync so prod data persists across redeploys. |
| LLM requires Ollama | `LLMService` calls `http://localhost:11434` (Ollama). On AWS, install Ollama separately (`curl -fsSL https://ollama.ai/install.sh | sh`), then `ollama pull qwen2.5:7b`. |
| `ensure_ollama_running()` | Called at startup from `extensions.py`. On Linux it spawns `ollama serve` if not already running — harmless if Ollama not installed (just logs a warning). |
| Tools & Power BI modules | Marked `status="hidden"` in `workspace_manifest_service.py` — removed from nav/home. Services still exist in `services/` if needed later. |
| Inventory app theme | `inventory.css` uses `:root` for light and `body.dark-mode` for dark tokens — matches apex toggle automatically |
| Inventory simulation | Stock/transit/predictive use `_SIM_STOCK`/`_SIM_PO` by default (`REAL_SAP=false` in `.env`). PO table, WOS, Ageing, Fill-days use the **real JBL tracker Excel** (5,726 rows). Set `REAL_SAP=true` to switch stock/transit to live SAP. |
| Branch stock field names | `/livestock/api/branch-stock` returns `stock`/`transit`/`total` (NOT `stock_qty`/`transit_qty`) |
| `_PLANT_BRANCHES` | Built at import time from `data/master_data.py` — real SAP codes (1100=Delhi, 1200=Chandigarh, etc.) |
| PDF Extractor silently fails | If `groq` package not installed or `GROQ_API_KEY` missing, `get_groq_client()` returns `None` with no error — falls to regex; install: `pip install groq pdfplumber PyPDF2` |
| PO table format | `/inventory/api/po-table` now serves **real JBL tracker data** (5,726 rows, all `Pur.Grp.=JBL`). SAP live PO integration deferred. **Roadmap:** JBL Excel will be replaced with a live all-brand PO release API — only `_load_rows()` in `jbl_tracker_service.py` needs to change; all blueprints and templates stay untouched. |
| Predictive months_cover | 99 returned when `avg_monthly_demand == 0` (no PO history) — treat as "sufficient" in UI |
| Chart.js timing | All inventory templates use `whenChart(fn)` polling wrapper — inline scripts run before Chart.js CDN loads; `whenChart` retries every 40ms |
| InventIQ auto-init | `autoInit()` calls `loadWOSData()` which fetches `/inventory/api/wos-data` (JBL tracker); old SAP init via `/inventiq/api/sap-inventory` still exists for standalone page |
| LiveStock auto-seed | `_autoRefreshed` flag prevents infinite loop — triggers one SAP refresh when `_allStock.length === 0` on first load |
| JBL tracker path | Hard-coded fallback in `jbl_tracker_service.py` → `C:\Users\preemp\Downloads\JBL TRACKER REPORT.XLSX`. Also set via `JBL_TRACKER_PATH` in `apex/.env` (takes priority if env differs). File has 5,726 rows, all brand `JBL`, 47 plant codes. Cached with `@lru_cache(maxsize=1)` — call `jbl_tracker_service._load_rows.cache_clear()` after updating the file. **Future:** replace `_load_rows()` with live all-brand PO API call; no other code changes needed. |
| WOS from tracker | `get_wos_rows()` aggregates by (material, plant), computes `avg_daily = so_qty/90`, `wos = pending_qty/(avg_daily*7)`. Status: LOW <2, OK 2-8, EXCESS >8. |
| Ageing buckets | 0-30 / 31-60 / 61-90 / 90+ days since PO date. Applied by `get_ageing_rows()` in jbl_tracker_service. |
| Email alert SMTP | Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS` in `.env`. Returns `{status:"skipped"}` gracefully when unconfigured — safe in dev. |
| Standalone inventory nav | AutoStock/InventIQ/LiveStock standalone pages now each have cross-module nav links (Inventory Hub + the other two standalone modules). |
| Chat table fix | `submitSapReport` in `workspaceShellV2.js` calls `renderAnswer` AFTER `loadState` — prevents `renderState` → `renderTable({})` from wiping the just-rendered SAP result table. |
| InventIQ Transfer Planner | Race condition: `buildTransferPlan()` ran before async `loadWOSData()` finished → empty UI. Fixed with `loadWOSData(afterLoad)` callback — tab handler passes `buildTransferPlan` as callback when `_allWOS` is empty. |
| InventIQ Fill Days | `renderFillTimeline` skipped zero-total branches → blank bars. Fixed with `hasData` flag + "No date data" placeholder bar. Empty message includes "Check JBL Tracker file path" hint. |
| RBAC: module not class | `rbac_service` in `extensions.py` is the raw module, not an instance. Pattern: `import services.rbac_service as _rbac; rbac_service = _rbac`. There is no `RBACService()` to instantiate. |
| RBAC: admin_bp prefix | `admin_bp` constructor has NO url_prefix. Prefix `/admin` is applied only in `app.py → register_blueprint(admin_bp, url_prefix='/admin')`. Flask replaces, does not append. |
| RBAC: set-password token | 24hr TTL in `approval_tokens` table. Blueprint passes `expired=True` context when token expired; `set_password.html` renders expiry state via Jinja. |
| RBAC: admin JS paths | Admin JS `api(path)` prepends `/admin`: `fetch('/admin' + path)`. Blueprint routes have NO `/api/` prefix — they are `/users`, `/users/pending`, `/audit` etc. |

---

## Code Review Graph

Build the knowledge graph for apex:

```bash
cd apex
code-review-graph build
code-review-graph watch   # auto-update on changes
code-review-graph status  # check graph stats
```

---

## Agent Libraries

### claude-code-skills (LN Skills Catalog)

Full Agile development pipeline. Key workflows:
- `ln-700` → project bootstrap
- `ln-100` → documentation pipeline
- `ln-200` → scope/epic decomposition
- `ln-1000` → pipeline orchestration

Uses `hex-line` MCP for all code edits, `hex-graph` for architecture analysis.

### superpowers

Development workflow skills available as `/brainstorming`, `/systematic-debugging`, etc.

### gstack

Full-stack agent system with conductor, design, review, ship, and deploy agents.

---

## Key Reference Files

### Sales / Workspace
- `apex/agent/orchestrator_v2.py` — Main LLM pipeline entry point
- `apex/agent/planner.py` — PlannerLite (DATASET_HEALTH_KEYWORDS — keep multi-word only)
- `apex/agent/prompts.py` — SYSTEM_PROMPT (table-first), TOOL_SELECTION_PROMPT (ML tools), SUMMARIZATION_PROMPT
- `apex/blueprints/assistant.py` — Chat routing + SAP HANA fallback + `_get_inventory_context()` for smart chat
- `apex/blueprints/home.py` — `_build_project_payload` (projects + use_cases)
- `apex/services/ml_service.py` — ML engine: train_all, forecast_revenue, predict_demand, detect_anomalies, segment_products
- `apex/services/workspace_state_service.py` — All module/view state builders; SAP→ML training hook
- `apex/services/sap_api_service.py` — SAP HANA integration (columns always UPPERCASE)
- `apex/repositories/sales_repository.py` — DuckDB queries (list_usecases, get_dataset_status…)
- `apex/templates/workspace.html` — Project grid, overlay, tab system JS
- `apex/static/js/workspaceShellV2.js` — Frontend render functions + markdownTableToHtml
- `apex/static/css/main.css` — All styles incl. .md-table

### Inventory Intelligence
- `apex/data/master_data.py` — 185 brands (PURCHASING_GROUPS) + all branch/plant codes (BRANCHES)
- `apex/services/jbl_tracker_service.py` — JBL tracker Excel parser: `get_po_table_rows()`, `get_ageing_rows()`, `get_wos_rows(branch_filter, brand_filter)`. Temp data source until SAP API live.
- `apex/blueprints/inventory.py` — Unified hub: `/api/po-table`, `/api/predictive`, `/api/master/*`, `/api/wos-data`, `/api/wos-export`, `/api/ageing`, `/api/ageing-export`, `/api/alerts/email`
- `apex/blueprints/autostock.py` — `/autostock/api/map-all`, `/api/material-stock`
- `apex/blueprints/inventiq.py` — `/inventiq/api/sap-inventory`, `/api/wos-analysis`, `/api/fill-days`
- `apex/blueprints/livestock.py` — `/livestock/api/stock`, `/api/sap-refresh`, `/api/branch-stock`
- `apex/blueprints/pdf_extractor.py` — `/pdf-extractor/extract`, `/download-excel`
- `apex/engines/po_mapping_engine.py` — POMappingEngine + MappingResult dataclass (has transit_qty)
- `apex/engines/stock_monitor.py` — StockMonitor in-memory state
- `apex/engines/alert_engine.py` — AlertEngine (evaluate_po_mapping, evaluate_live_stock)
- `apex/services/pdf_extractor/config.py` — get_groq_client(), MODELS, EXTRACT_PROMPT
- `apex/services/pdf_extractor/ai_client.py` — call_ai() with chunking, dedup, validation
- `apex/templates/inventory/index.html` — Unified hub template (AutoStock+InventIQ+LiveStock tabs)
- `apex/static/css/inventory.css` — Shared inventory styles (`:root` + `body.dark-mode` tokens)

### RBAC & Admin
- `apex/services/rbac_service.py` — Module-level RBAC: init_rbac(), register_user(), approve_user(), get_user(), get_permissions(), create_user_by_admin(), set_user_status(), get_audit_log()
- `apex/services/rbac_decorators.py` — @login_required, @admin_required, @require_permission('perm') Flask decorators
- `apex/blueprints/admin.py` — Admin REST API at /admin (no /api/ prefix on routes; registered via app.py url_prefix)
- `apex/blueprints/auth.py` — OTP login + RBAC register/set-password/api/me endpoints
- `apex/templates/set_password.html` — Token-based password setup (purple gradient, strength meter, rule checklist)
- `apex/templates/403.html` — Access denied; uses `{{ permission }}` Jinja var + `session['user']`/`session['sales_role']`
- `apex/templates/admin/index.html` — Admin panel (5-tab sidebar: Pending Users / All Users / Permissions / Audit Log / Health)
- `apex/data/rbac.db` — SQLite3 RBAC database (auto-created by init_rbac; path via RBAC_DB env var or apex/data/rbac.db default)

### Tickets System
- `apex/blueprints/tickets.py` — Service ticket CRUD; JSON-file persistence at `data/tickets.json`; `@login_required`
- `apex/templates/tickets/index.html` — Ticket system UI
- `apex/static/css/tickets.css` — Ticket system styles

### Agent Libraries
- `Code 1/skills/bundled/` — All bundled Claude Code skill source (TypeScript)
- `_agents/claude-code-skills/CLAUDE.md` — LN skills architecture guide
- `_agents/superpowers/CLAUDE.md` — Superpowers usage guide

## graphify

This project has a graphify knowledge graph at graphify-out/.

Rules:
- Before answering architecture or codebase questions, read graphify-out/GRAPH_REPORT.md for god nodes and community structure
- If graphify-out/wiki/index.md exists, navigate it instead of reading raw files
- For cross-module "how does X relate to Y" questions, prefer `graphify query "<question>"`, `graphify path "<A>" "<B>"`, or `graphify explain "<concept>"` over grep — these traverse the graph's EXTRACTED + INFERRED edges instead of scanning files
- After modifying code files in this session, run `graphify update .` to keep the graph current (AST-only, no API cost)
