# AI Workspace — Claude Code Project Guide

This is the root workspace for all AI/agent development. The primary project is **apex** (Sales Intelligence Assistant built with Flask + DuckDB + Redis + SAP HANA + ML).

## Folder Structure

```
AI/
├── apex/               ← MAIN PROJECT — Flask Sales Intelligence app
│   ├── app.py          ← Application factory (create_app), registers all blueprints
│   ├── config.py       ← Config class (env-based)
│   ├── extensions.py   ← Service singletons: Redis, LLM, DuckDB, limiter, digest_scheduler, ml_service
│   ├── helpers.py      ← get_sales_stack(), _display_name_from_email(), _get_project_owner_identity()
│   ├── errors.py       ← register_error_handlers()
│   ├── date_filters.py ← Jinja date filter helpers
│   │
│   ├── blueprints/     ← Flask route handlers
│   │   ├── assistant.py   ← /assistant/* — chat routing, SAP HANA flow, workspace LLM
│   │   │                     also: _get_inventory_context(), _is_inventory_query() for smart chat
│   │   ├── auth.py        ← /auth/* — OTP login
│   │   ├── home.py        ← / — index, project payload builder, designations
│   │   ├── projects.py    ← /projects/* — CRUD for projects
│   │   ├── workspace.py   ← /workspace/* — state API, file upload/attach, module views
│   │   ├── sap.py         ← /sap/* — SAP HANA report execution (API only, no templates)
│   │   ├── tools_bp.py    ← /tools/* — Python tool runner endpoints
│   │   ├── ml.py          ← /ml/* — ML REST API (train, status, forecast, demand, anomalies, segments, insights)
│   │   ├── inventory.py   ← /inventory/* — UNIFIED hub: AutoStock+InventIQ+LiveStock tabs
│   │   │                     APIs: /api/po-table, /api/predictive, /api/master/brands, /api/master/branches
│   │   ├── autostock.py   ← /autostock/* — PO↔stock mapping; /api/map-all, /api/map-single, /api/material-stock
│   │   ├── inventiq.py    ← /inventiq/* — WOS analytics; /api/wos-analysis, /api/sap-inventory, /api/fill-days
│   │   ├── livestock.py   ← /livestock/* — real-time stock monitor; /api/stock, /api/sap-refresh, /api/branch-stock
│   │   └── pdf_extractor.py ← /pdf-extractor/* — AI invoice extraction via Groq; /extract, /download-excel
│   │
│   ├── agent/          ← LLM orchestration layer
│   │   ├── orchestrator_v2.py    ← Main: select_tool() → PlannerLite → execute → format
│   │   ├── orchestrator.py       ← Legacy orchestrator (still referenced)
│   │   ├── planner.py            ← PlannerLite: keyword-based tool override after select_tool()
│   │   ├── deterministic_router.py ← Fast keyword→tool routing (no LLM)
│   │   ├── module_router.py      ← Routes query to active module (sales/projects/files…)
│   │   ├── tool_registry.py      ← All registered tool definitions (sales + workspace + ML tools)
│   │   ├── input_parser.py       ← Pre-processes user input
│   │   ├── permissions.py        ← Permission context for tools
│   │   └── prompts.py            ← System prompt builders (table-first output rules + ML routing)
│   │
│   ├── services/       ← Business logic & integrations
│   │   ├── workspace_state_service.py  ← Builds overview_cards, spotlight_cards, highlights,
│   │   │                                  table per module+view. SAP HANA fallback when DuckDB empty.
│   │   │                                  Also fires ml_service.train_from_sap_data() on SAP load.
│   │   ├── ml_service.py               ← ML predictive engine: 4 models trained per tenant on DuckDB
│   │   │                                  data. Also trains from SAP monthly trend via train_from_sap_data().
│   │   ├── sap_api_service.py          ← SAP HANA queries via hdbcli. Columns come back UPPERCASE.
│   │   ├── sales_context_service.py    ← SalesContextFactory — assembles full sales_stack dict
│   │   ├── llm_service.py              ← Claude API wrapper (LLMService)
│   │   ├── conversation_store.py       ← Redis-backed per-session conversation history
│   │   ├── project_registry_service.py ← Project CRUD
│   │   ├── project_tracker_service.py  ← Use-case tracker (from uploaded Excel)
│   │   ├── project_context_service.py  ← Active project context assembly
│   │   ├── workspace_manifest_service.py ← Module/view manifest loading
│   │   ├── visualization_service.py    ← Chart/table rendering helpers
│   │   ├── sales_ingestion_service.py  ← Excel/CSV upload → DuckDB ingestion + auto ML retrain
│   │   ├── document_service.py         ← File attachment management
│   │   ├── hybrid_rag.py               ← Redis vector search + BM25 retrieval
│   │   ├── ocr_service.py              ← OCR for uploaded documents
│   │   ├── powerbi_*.py                ← Power BI embed/query/service wrappers
│   │   ├── python_runner_service.py    ← Sandboxed Python tool execution
│   │   ├── tool_runner_service.py      ← Tool run history tracking
│   │   ├── telemetry_service.py        ← Query telemetry logging
│   │   ├── daily_digest_service.py     ← Daily digest email builder
│   │   └── digest_scheduler.py        ← APScheduler for daily digest
│   │
│   ├── repositories/
│   │   ├── sales_repository.py    ← DuckDB queries: dataset_status, health, usecases,
│   │   │                             attachments, regions, products. list_usecases(limit).
│   │   └── ml_repository.py       ← DuckDB ML tables: ml_model_registry, ml_predictions_cache.
│   │                                 Methods: get_monthly_revenue, get_training_features,
│   │                                 save_model_meta, save_prediction, get_prediction.
│   │
│   ├── models/
│   │   ├── module_config.py       ← ModuleConfig (enabled_modules, client_name)
│   │   ├── workspace_manifest.py  ← WorkspaceManifest / ViewManifest dataclasses
│   │   ├── schemas.py             ← Pydantic request/response schemas
│   │   └── tool_definition.py     ← ToolDefinition model
│   │
│   ├── tools/
│   │   ├── sales_tools.py         ← getSalesSummary, getDatasetHealth, getTopProducts, etc.
│   │   ├── workspace_tools.py     ← Workspace-level tools
│   │   └── ml_tools.py            ← LLM-callable ML tools: forecastRevenue, predictDemand,
│   │                                 detectAnomalies, segmentProducts, getMLInsights,
│   │                                 trainModels, getModelStatus
│   │
│   ├── data/
│   │   └── master_data.py         ← 185 SAP Purchasing Groups (brands) + all branch/plant codes
│   │                                 Functions: get_brand_name(), get_branch_name(), brands_as_options(),
│   │                                 branches_as_options(). Used by inventory.py for filter dropdowns.
│   │
│   ├── engines/
│   │   ├── po_mapping_engine.py   ← POMappingEngine: map_single(), map_all(); MappingResult dataclass
│   │   │                             includes transit_qty field; coverage = (stock+transit)/po_qty
│   │   ├── wos_engine.py          ← WOSEngine: weeks-of-stock analysis
│   │   ├── transfer_engine.py     ← TransferEngine: inter-branch transfer recommendations
│   │   ├── stock_monitor.py       ← StockMonitor: in-memory stock state (Redis-backed)
│   │   └── alert_engine.py        ← AlertEngine: evaluate_po_mapping(), evaluate_live_stock()
│   │
│   ├── integrations/
│   │   ├── sap_connector.py       ← SapConnector; SIMULATE flag (True unless REAL_SAP=true env var)
│   │   │                             _SIM_STOCK, _SIM_PO — simulation data used when SIMULATE=True
│   │   └── data_ingestion.py      ← ingest_file() for InventIQ uploads
│   │
│   ├── templates/
│   │   ├── workspace.html         ← Main workspace shell (project grid, overlay, tabs, JS IIFE)
│   │   ├── index.html             ← Home page — includes Inventory Hub link + individual module links
│   │   ├── inventory/
│   │   │   └── index.html         ← UNIFIED inventory hub: 3 module tabs (AutoStock/InventIQ/LiveStock)
│   │   │                             AutoStock sub-tabs: PO Mapping | Predictive | By Material | By Branch
│   │   │                             InventIQ sub-tabs: WOS | Fill Days | Transfer Planner
│   │   │                             LiveStock sub-tabs: Brand/Model | By Branch
│   │   ├── autostock/
│   │   │   └── index.html         ← Standalone AutoStock page (3 tabs: PO/Material/Branch)
│   │   ├── inventiq/
│   │   │   └── index.html         ← Standalone InventIQ page; autoInit() fetches SAP on load
│   │   ├── livestock/
│   │   │   └── index.html         ← Standalone LiveStock page; _autoRefreshed flag seeds on first load
│   │   └── pdf_extractor/
│   │       └── index.html         ← Invoice extractor UI (drag-drop PDF, Groq LLM extraction)
│   │
│   ├── static/
│   │   ├── css/main.css           ← All styles (~8055 lines). Tone variants, spotlight cards,
│   │   │                            proj-card--usecase, highlights dot-bullets, .md-table styles.
│   │   └── js/workspaceShellV2.js ← Frontend: renderCards, renderSpotlights, renderList,
│   │                                 renderTable, renderAnswer, markdownTableToHtml (auto-table)
│   │
│   └── tests/                     ← pytest suite (chat_flow, deterministic_router, llm, etc.)
│
├── _agents/            ← Agent libraries & skill catalogs
│   ├── claude-code-skills/  ← 100+ LN skills (Agile task management, audit, bootstrap)
│   │   ├── skills-catalog/  ← ln-001 through ln-900+ skills
│   │   └── mcp/             ← hex-line-mcp + hex-graph-mcp (built)
│   ├── superpowers/    ← Dev workflow skills (brainstorming, TDD, debugging, etc.)
│   ├── gstack/         ← Full-stack agent orchestration system
│   └── claude-mem/     ← Alternative memory system
│
├── Code 1/             ← Claude Code TypeScript source (reference + bundled skills)
├── Code 2/             ← claw-code Python+Rust port (reference)
├── OG Code Zips/       ← Original code archives
├── data/               ← Workspace data, tool outputs, uploads
├── n8n-mcp/            ← n8n MCP server (full n8n integration)
├── .mcp.json           ← Root MCP config (all servers)
└── CLAUDE.md           ← This file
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
- **AI:** Claude via LLMService (Anthropic API), SentenceTransformer embeddings
- **ML:** scikit-learn, statsmodels, xgboost, joblib, scipy (see ML section below)
- **Data Sources:** SAP HANA (via hdbcli), Excel/CSV uploads → DuckDB ingestion
- **Auth:** OTP email-based login, session stored in Redis
- **Key Services:** LLMService, SalesContextFactory, WorkspaceStateService, VisualizationService, SapApiService, MLService

### Running Apex

```bash
cd apex
pip install -r requirements.txt
python app.py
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

`integrations/sap_connector.py` has `SIMULATE = os.getenv("REAL_SAP", "false").lower() != "true"`. Since `REAL_SAP` is not set in `.env`, **all inventory APIs always run in simulation mode** using `_SIM_STOCK` and `_SIM_PO` dicts. Set `REAL_SAP=true` and configure SAP HANA credentials to go live.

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
- Template auto-initialises: `autoInit()` IIFE fetches SAP inventory and runs WOS on page load

### LiveStock (`/livestock`)

- **`/api/stock`** — returns `{stock: [...], alerts, dispatch_log}` from `StockMonitor`
- **`/api/sap-refresh`** (POST) — pulls SAP stock/transit and upserts into `StockMonitor`
- **`/api/branch-stock`** — plant-wise stock+transit from SAP or `_SIM_BRANCH_STOCK`
- `_autoRefreshed` flag in template triggers one SAP refresh automatically when stock is empty on first load
- `_PLANT_BRANCHES` dict built from `data/master_data.py` at import time — real SAP plant codes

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
| Tools & Power BI modules | Marked `status="hidden"` in `workspace_manifest_service.py` — removed from nav/home. Services still exist in `services/` if needed later. |
| Inventory app theme | `inventory.css` uses `:root` for light and `body.dark-mode` for dark tokens — matches apex toggle automatically |
| Inventory simulation | All inventory APIs simulate by default (`SIMULATE=True`). Set `REAL_SAP=true` in env to go live. |
| Branch stock field names | `/livestock/api/branch-stock` returns `stock`/`transit`/`total` (NOT `stock_qty`/`transit_qty`) |
| `_PLANT_BRANCHES` | Built at import time from `data/master_data.py` — real SAP codes (1100=Delhi, 1200=Chandigarh, etc.) |
| PDF Extractor silently fails | If `groq` package not installed or `GROQ_API_KEY` missing, `get_groq_client()` returns `None` with no error — falls to regex; install: `pip install groq pdfplumber PyPDF2` |
| PO table format | `/inventory/api/po-table` simulates customer PO data. Real SAP PO integration link deferred — user will provide later. |
| Predictive months_cover | 99 returned when `avg_monthly_demand == 0` (no PO history) — treat as "sufficient" in UI |
| Chart.js timing | All inventory templates use `whenChart(fn)` polling wrapper — inline scripts run before Chart.js CDN loads; `whenChart` retries every 40ms |
| InventIQ auto-init | `autoInit()` IIFE at bottom of template fetches `/inventiq/api/sap-inventory` and runs WOS on page load; falls back to `iqLoadSample()` on error |
| LiveStock auto-seed | `_autoRefreshed` flag prevents infinite loop — triggers one SAP refresh when `_allStock.length === 0` on first load |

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
- `apex/blueprints/inventory.py` — Unified hub: `/inventory/api/po-table`, `/api/predictive`, `/api/master/*`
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

### Agent Libraries
- `Code 1/skills/bundled/` — All bundled Claude Code skill source (TypeScript)
- `_agents/claude-code-skills/CLAUDE.md` — LN skills architecture guide
- `_agents/superpowers/CLAUDE.md` — Superpowers usage guide
