# APEX — Inventory Intelligence Platform Integration Prompt
## Instructions for Claude Code

You are working inside an existing production Flask project called **APEX** — an AI-powered orchestration engine built for Rashi Peripherals. Your job is to extend it by adding three new inventory intelligence modules. You must NOT rewrite anything that already exists. Only add and extend.

---

## UNDERSTAND THE EXISTING CODEBASE FIRST

Before writing a single line of code, read and understand:

1. `app.py` — the Flask application factory, blueprint registration pattern
2. `extensions.py` — the global service singletons (Redis, DuckDB, LLM, etc.)
3. `blueprints/sap.py` — how an existing blueprint is structured
4. `blueprints/home.py` — how templates and session auth are used
5. `services/sap_api_service.py` — how an existing service class is structured
6. `tools/sales_tools.py` — how a tool class wraps a service and returns `ToolResult`
7. `models/schemas.py` — the `ToolResult` schema
8. `templates/base.html` — the full base template (Bootstrap 5, dark/light mode, apex-topbar, sidebar nav structure)
9. `static/css/main.css` — existing CSS variables and component classes

The existing stack: Flask + DuckDB + Redis + Bootstrap 5 + Chart.js + Ollama LLM. Existing auth uses `session['user']` and `session['user_type']`. All protected routes must check `if 'user' not in session: return redirect(url_for('auth.login'))`.

---

## WHAT YOU ARE BUILDING

Three new modules integrated as Flask blueprints into APEX:

### Module 1 — AutoStock (PO ↔ Stock Mapping)
### Module 2 — InventIQ (Inventory Analytics — WOS, Fill Days, Transfers)
### Module 3 — LiveStock MIS (Real-time Stock Monitor + Dispatch)

Plus: a **Universal PDF Extractor** module (see Section 6).

---

## SECTION 1: FOLDER STRUCTURE TO CREATE

Create these new files/folders. Do not touch any existing file except the ones listed in Section 7 (integration points).

```
apex/
├── engines/                          ← NEW: pure business logic, no Flask
│   ├── __init__.py
│   ├── po_mapping_engine.py
│   ├── wos_engine.py
│   ├── transfer_engine.py
│   ├── alert_engine.py
│   └── stock_monitor.py
│
├── integrations/                     ← NEW: external system connectors
│   ├── __init__.py
│   ├── sap_connector.py              ← SAP RFC simulation layer
│   └── data_ingestion.py            ← CSV/Excel upload parser
│
├── blueprints/
│   ├── autostock.py                  ← NEW blueprint
│   ├── inventiq.py                   ← NEW blueprint
│   ├── livestock.py                  ← NEW blueprint
│   └── pdf_extractor.py             ← NEW blueprint (see Section 6)
│
├── templates/
│   ├── autostock/
│   │   └── index.html
│   ├── inventiq/
│   │   └── index.html
│   ├── livestock/
│   │   └── index.html
│   └── pdf_extractor/
│       └── index.html
│
└── static/
    ├── js/
    │   ├── autostock.js
    │   ├── inventiq.js
    │   └── livestock.js
    └── css/
        └── inventory.css             ← shared dark-theme CSS for all 3 modules
```

---

## SECTION 2: ENGINE IMPLEMENTATIONS

### `engines/po_mapping_engine.py`

```python
"""PO ↔ Stock Mapping Engine — pure business logic, no Flask dependencies."""
import logging
from dataclasses import dataclass, asdict
from typing import Optional
from integrations.sap_connector import SapConnector

logger = logging.getLogger("apex.autostock")

@dataclass
class MappingResult:
    po_number: str
    material: str
    plant: str
    description: str
    po_qty: float
    stock: float          # unrestricted (sellable) only
    mapped_qty: float
    gap: float
    coverage: float       # 0.0 – 1.0
    status: str           # "COVERED" | "PARTIAL" | "CRITICAL"
    owner: str            # PM/BM name

class POMappingEngine:
    COVERED_THRESHOLD = 0.90
    CRITICAL_THRESHOLD = 0.20

    def __init__(self, sap: SapConnector):
        self.sap = sap

    def map_single(self, po_number: str) -> dict:
        try:
            po = self.sap.get_po_details(po_number)
            stock_data = self.sap.get_material_stock(po["material"], po["plant"])
            stock = stock_data.get("unrestricted", 0.0)
            po_qty = po.get("quantity", 0.0)
            mapped = min(po_qty, stock)
            gap = max(0.0, po_qty - stock)
            coverage = (mapped / po_qty) if po_qty > 0 else 0.0
            if coverage >= self.COVERED_THRESHOLD:
                status = "COVERED"
            elif coverage >= self.CRITICAL_THRESHOLD:
                status = "PARTIAL"
            else:
                status = "CRITICAL"
            result = MappingResult(
                po_number=po_number,
                material=po["material"],
                plant=po["plant"],
                description=po.get("description", ""),
                po_qty=po_qty,
                stock=stock,
                mapped_qty=mapped,
                gap=gap,
                coverage=round(coverage, 4),
                status=status,
                owner=po.get("owner", ""),
            )
            logger.info(f"Mapped PO {po_number}: {status} ({coverage:.0%})")
            return {"status": "success", "data": asdict(result)}
        except Exception as e:
            logger.error(f"map_single failed for {po_number}: {e}")
            return {"status": "error", "error": str(e)}

    def map_all(self, po_numbers: list[str]) -> dict:
        results = [self.map_single(po) for po in po_numbers]
        successful = [r["data"] for r in results if r["status"] == "success"]
        summary = {
            "total": len(po_numbers),
            "covered": sum(1 for r in successful if r["status"] == "COVERED"),
            "partial": sum(1 for r in successful if r["status"] == "PARTIAL"),
            "critical": sum(1 for r in successful if r["status"] == "CRITICAL"),
        }
        return {"status": "success", "summary": summary, "data": successful}
```

### `engines/wos_engine.py`

```python
"""Weeks-of-Stock (WOS) Analytics Engine."""
import logging
from typing import Optional

logger = logging.getLogger("apex.inventiq")

LOW_WOS = 2.0
EXCESS_WOS = 8.0

def compute_wos(stock_qty: float, avg_daily_sales: float) -> float:
    if avg_daily_sales <= 0:
        return 0.0
    return (stock_qty / avg_daily_sales) / 7.0

def classify_wos(wos: float) -> str:
    if wos < LOW_WOS:
        return "LOW"
    elif wos > EXCESS_WOS:
        return "EXCESS"
    return "OK"

class WOSEngine:
    def analyze(self, inventory_rows: list[dict]) -> dict:
        """
        inventory_rows: list of dicts with keys:
            sku, location, category, stock_qty, avg_daily_sales
        """
        results = []
        for row in inventory_rows:
            try:
                stock = float(row.get("stock_qty", 0) or 0)
                ads = float(row.get("avg_daily_sales", 1) or 1)
                wos = compute_wos(stock, ads)
                status = classify_wos(wos)
                results.append({
                    **row,
                    "wos": round(wos, 2),
                    "status": status,
                })
            except Exception as e:
                logger.warning(f"WOS row error: {e} — row: {row}")
        counts = {"LOW": 0, "OK": 0, "EXCESS": 0}
        for r in results:
            counts[r["status"]] += 1
        avg_wos = (sum(r["wos"] for r in results) / len(results)) if results else 0
        return {
            "status": "success",
            "summary": {**counts, "total": len(results), "avg_wos": round(avg_wos, 2)},
            "data": results,
        }
```

### `engines/transfer_engine.py`

```python
"""Smart Transfer Recommendation Engine."""
import logging

logger = logging.getLogger("apex.inventiq")

TARGET_WOS = 4.0  # target weeks after transfer

class TransferEngine:
    def recommend(self, wos_results: list[dict]) -> dict:
        """
        Takes output of WOSEngine.analyze()['data'].
        Finds EXCESS → LOW matches per SKU and suggests transfer quantities.
        """
        from engines.wos_engine import compute_wos
        by_sku: dict[str, dict] = {}
        for row in wos_results:
            sku = row["sku"]
            if sku not in by_sku:
                by_sku[sku] = {"excess": [], "low": []}
            if row["status"] == "EXCESS":
                by_sku[sku]["excess"].append(row)
            elif row["status"] == "LOW":
                by_sku[sku]["low"].append(row)

        recommendations = []
        for sku, groups in by_sku.items():
            for src in groups["excess"]:
                for dst in groups["low"]:
                    ads = float(src.get("avg_daily_sales", 1) or 1)
                    ideal_stock = ads * 7 * TARGET_WOS
                    surplus = float(src.get("stock_qty", 0)) - ideal_stock
                    needed = ads * 7 * TARGET_WOS - float(dst.get("stock_qty", 0))
                    qty = int(min(surplus, needed))
                    if qty > 0:
                        recommendations.append({
                            "sku": sku,
                            "from_location": src["location"],
                            "to_location": dst["location"],
                            "transfer_qty": qty,
                            "from_wos": src["wos"],
                            "to_wos": dst["wos"],
                        })
        return {
            "status": "success",
            "total_recommendations": len(recommendations),
            "data": recommendations,
        }
```

### `engines/alert_engine.py`

```python
"""Alert Engine — evaluates mapping/stock results and produces actionable alerts."""
import logging
from datetime import datetime

logger = logging.getLogger("apex.alerts")

class AlertEngine:
    def evaluate_po_mapping(self, mapping_results: list[dict]) -> dict:
        alerts = []
        for r in mapping_results:
            if r.get("status") == "CRITICAL":
                alerts.append({
                    "alert_type": "PO_COVERAGE",
                    "severity": "CRITICAL",
                    "entity": r.get("po_number"),
                    "material": r.get("material"),
                    "coverage_pct": round(r.get("coverage", 0) * 100, 1),
                    "recommended_action": "RAISE_PR",
                    "message": f"PO {r.get('po_number')} for {r.get('material')} is critically understocked ({r.get('coverage',0):.0%} coverage). Raise PR immediately.",
                    "timestamp": datetime.now().isoformat(),
                })
            elif r.get("status") == "PARTIAL":
                alerts.append({
                    "alert_type": "PO_COVERAGE",
                    "severity": "WARNING",
                    "entity": r.get("po_number"),
                    "material": r.get("material"),
                    "coverage_pct": round(r.get("coverage", 0) * 100, 1),
                    "recommended_action": "REALLOCATE",
                    "message": f"PO {r.get('po_number')} has partial stock ({r.get('coverage',0):.0%} coverage). Consider reallocation.",
                    "timestamp": datetime.now().isoformat(),
                })
        return {
            "status": "success",
            "critical_count": sum(1 for a in alerts if a["severity"] == "CRITICAL"),
            "warning_count": sum(1 for a in alerts if a["severity"] == "WARNING"),
            "data": alerts,
        }

    def evaluate_live_stock(self, stock_rows: list[dict]) -> dict:
        alerts = []
        for row in stock_rows:
            qty = float(row.get("qty", 0) or 0)
            threshold = float(row.get("threshold", 10) or 10)
            if qty == 0:
                alerts.append({
                    "alert_type": "LIVE_STOCK",
                    "severity": "ZERO",
                    "entity": f"{row.get('brand')} – {row.get('model')}",
                    "qty": 0,
                    "threshold": threshold,
                    "recommended_action": "IMMEDIATE_REPLENISHMENT",
                    "message": f"{row.get('brand')} {row.get('model')} is at ZERO stock. Immediate action required.",
                    "timestamp": datetime.now().isoformat(),
                })
            elif qty <= threshold:
                alerts.append({
                    "alert_type": "LIVE_STOCK",
                    "severity": "LOW",
                    "entity": f"{row.get('brand')} – {row.get('model')}",
                    "qty": qty,
                    "threshold": threshold,
                    "recommended_action": "REORDER",
                    "message": f"{row.get('brand')} {row.get('model')} is at {int(qty)} units (threshold: {int(threshold)}).",
                    "timestamp": datetime.now().isoformat(),
                })
        return {
            "status": "success",
            "zero_count": sum(1 for a in alerts if a["severity"] == "ZERO"),
            "low_count": sum(1 for a in alerts if a["severity"] == "LOW"),
            "data": alerts,
        }
```

### `engines/stock_monitor.py`

```python
"""LiveStock MIS — in-memory stock state tracker with threshold alerting."""
import json
import logging
from datetime import datetime
from typing import Optional

logger = logging.getLogger("apex.livestock")

class StockMonitor:
    """
    Maintains a live registry of SKU/model stock levels.
    Backed by Redis when available; falls back to in-memory dict.
    """
    REDIS_KEY = "livestock:stock_state"
    DISPATCH_KEY = "livestock:dispatch_log"

    def __init__(self, redis_client=None):
        self._mem: dict = {}
        self._dispatch_log: list = []
        self.redis = redis_client

    def _load(self) -> dict:
        if self.redis:
            try:
                raw = self.redis.get(self.REDIS_KEY)
                if raw:
                    return json.loads(raw)
            except Exception:
                pass
        return self._mem

    def _save(self, state: dict):
        self._mem = state
        if self.redis:
            try:
                self.redis.set(self.REDIS_KEY, json.dumps(state), ex=86400)
            except Exception:
                pass

    def upsert_stock(self, brand: str, model: str, category: str, qty: float, threshold: float = 10.0) -> dict:
        state = self._load()
        key = f"{brand}::{model}"
        state[key] = {
            "brand": brand, "model": model, "category": category,
            "qty": qty, "threshold": threshold,
            "updated_at": datetime.now().strftime("%H:%M:%S"),
        }
        self._save(state)
        status = "zero" if qty == 0 else ("low" if qty <= threshold else "ok")
        return {"key": key, "status": status, "qty": qty}

    def get_all(self) -> list[dict]:
        return list(self._load().values())

    def process_dispatch(self, brand: str, model: str, qty_dispatched: float, location: str, dispatch_status: str) -> dict:
        state = self._load()
        key = f"{brand}::{model}"
        if key in state:
            state[key]["qty"] = max(0.0, state[key]["qty"] - qty_dispatched)
            state[key]["updated_at"] = datetime.now().strftime("%H:%M:%S")
            self._save(state)
        log_entry = {
            "brand": brand, "model": model,
            "qty": qty_dispatched, "location": location,
            "status": dispatch_status,
            "timestamp": datetime.now().strftime("%H:%M:%S"),
        }
        self._dispatch_log.append(log_entry)
        if self.redis:
            try:
                existing = json.loads(self.redis.get(self.DISPATCH_KEY) or "[]")
                existing.insert(0, log_entry)
                self.redis.set(self.DISPATCH_KEY, json.dumps(existing[:50]), ex=86400)
            except Exception:
                pass
        return {"status": "success", "log": log_entry}

    def get_dispatch_log(self) -> list[dict]:
        if self.redis:
            try:
                return json.loads(self.redis.get(self.DISPATCH_KEY) or "[]")
            except Exception:
                pass
        return self._dispatch_log[-20:]
```

---

## SECTION 3: INTEGRATION LAYER

### `integrations/sap_connector.py`

```python
"""SAP RFC Connector — simulates BAPI calls when real SAP is unavailable.
When REAL_SAP=true in env, attempts pyrfc connection; otherwise uses simulation.
"""
import os
import logging
import random
from datetime import datetime

logger = logging.getLogger("apex.sap_connector")

SIMULATE = os.getenv("REAL_SAP", "false").lower() != "true"

# Simulated master data — replace with real RFC calls when SAP access is provisioned
_SIM_STOCK = {
    "MAT-0042": {"unrestricted": 0,    "blocked": 0,   "quality": 0},
    "MAT-0088": {"unrestricted": 8,    "blocked": 5,   "quality": 2},
    "MAT-0033": {"unrestricted": 82,   "blocked": 10,  "quality": 5},
    "MAT-0076": {"unrestricted": 310,  "blocked": 20,  "quality": 0},
    "MAT-0021": {"unrestricted": 210,  "blocked": 0,   "quality": 15},
    "MAT-0055": {"unrestricted": 95,   "blocked": 5,   "quality": 0},
    "MAT-0067": {"unrestricted": 620,  "blocked": 30,  "quality": 10},
    "MAT-0014": {"unrestricted": 25,   "blocked": 0,   "quality": 0},
    "MAT-0029": {"unrestricted": 75,   "blocked": 5,   "quality": 0},
    "MAT-0038": {"unrestricted": 140,  "blocked": 0,   "quality": 0},
}

_SIM_PO = {
    "PO-2024-1189": {"material": "MAT-0042", "plant": "1000", "quantity": 200, "description": "Servo Motor 3kW",       "owner": "PM: Rajesh Kumar"},
    "PO-2024-1201": {"material": "MAT-0088", "plant": "1000", "quantity": 50,  "description": "Control Panel Unit",    "owner": "PM: Anita Sharma"},
    "PO-2024-1198": {"material": "MAT-0033", "plant": "1000", "quantity": 500, "description": "Hydraulic Seal Kit",    "owner": "BM: Suresh Pillai"},
    "PO-2024-1175": {"material": "MAT-0076", "plant": "1000", "quantity": 1200,"description": "Bearing 6205-ZZ",       "owner": "PM: Vikram Nair"},
    "PO-2024-1144": {"material": "MAT-0021", "plant": "1000", "quantity": 300, "description": "Gasket Set",            "owner": "BM: Divya Menon"},
    "PO-2024-1153": {"material": "MAT-0055", "plant": "1000", "quantity": 150, "description": "Cable Tray 3m",         "owner": "PM: Kiran Joshi"},
    "PO-2024-1160": {"material": "MAT-0067", "plant": "1000", "quantity": 800, "description": "Filter Cartridge",      "owner": "BM: Arjun Das"},
    "PO-2024-1112": {"material": "MAT-0014", "plant": "1000", "quantity": 25,  "description": "Electrical Panel Board","owner": "PM: Priya Iyer"},
    "PO-2024-1120": {"material": "MAT-0029", "plant": "1000", "quantity": 60,  "description": "Safety Relay Module",   "owner": "BM: Ravi Nath"},
    "PO-2024-1131": {"material": "MAT-0038", "plant": "1000", "quantity": 100, "description": "Lubrication Oil 5L",    "owner": "PM: Meera Rao"},
}

class SapConnector:
    """
    Wraps SAP RFC calls. Currently in simulation mode.
    To enable real SAP: set REAL_SAP=true and configure
    SAP_HOST, SAP_SYSNR, SAP_CLIENT, SAP_USER, SAP_PASSWORD env vars.
    BAPIs used:
      - BAPI_MATERIAL_STOCK_REQ_LIST (stock levels)
      - BAPI_PO_GETDETAIL (PO line items)
    """

    def get_material_stock(self, material: str, plant: str) -> dict:
        """Returns unrestricted (sellable) stock + blocked + QI for a material/plant."""
        if SIMULATE:
            base = _SIM_STOCK.get(material, {"unrestricted": random.randint(0, 500), "blocked": 0, "quality": 0})
            logger.debug(f"[SIM] Stock for {material}@{plant}: {base}")
            return {**base, "material": material, "plant": plant, "timestamp": datetime.now().isoformat()}
        # Real RFC path — implement when pyrfc is available
        try:
            import pyrfc
            conn = pyrfc.Connection(
                ashost=os.getenv("SAP_HOST"), sysnr=os.getenv("SAP_SYSNR"),
                client=os.getenv("SAP_CLIENT"), user=os.getenv("SAP_USER"),
                passwd=os.getenv("SAP_PASSWORD")
            )
            result = conn.call("BAPI_MATERIAL_STOCK_REQ_LIST", MATNR=material, WERKS=plant)
            labst = float(result.get("MSTOCKL", [{}])[0].get("LABST", 0))
            return {"unrestricted": labst, "material": material, "plant": plant}
        except Exception as e:
            logger.error(f"SAP RFC failed: {e}")
            raise

    def get_po_details(self, po_number: str) -> dict:
        """Returns PO header + line item details."""
        if SIMULATE:
            data = _SIM_PO.get(po_number, {
                "material": "MAT-UNKNOWN", "plant": "1000",
                "quantity": 0, "description": "Unknown", "owner": ""
            })
            return {**data, "po_number": po_number}
        try:
            import pyrfc
            conn = pyrfc.Connection(
                ashost=os.getenv("SAP_HOST"), sysnr=os.getenv("SAP_SYSNR"),
                client=os.getenv("SAP_CLIENT"), user=os.getenv("SAP_USER"),
                passwd=os.getenv("SAP_PASSWORD")
            )
            result = conn.call("BAPI_PO_GETDETAIL", PURCHASEORDER=po_number)
            item = result.get("POITEM", [{}])[0]
            return {
                "po_number": po_number,
                "material": item.get("MATERIAL", ""),
                "plant": item.get("PLANT", ""),
                "quantity": float(item.get("QUANTITY", 0)),
                "description": item.get("SHORT_TEXT", ""),
            }
        except Exception as e:
            logger.error(f"SAP RFC failed: {e}")
            raise

    def list_open_pos(self) -> list[str]:
        """Returns list of all open PO numbers to process."""
        if SIMULATE:
            return list(_SIM_PO.keys())
        raise NotImplementedError("Real SAP PO listing not yet implemented")
```

### `integrations/data_ingestion.py`

```python
"""CSV/Excel ingestion for InventIQ — Stock Master, Orders, Open SO."""
import io
import logging
from typing import Optional

logger = logging.getLogger("apex.inventiq")

STOCK_MASTER_COLS = {"sku", "location", "stock_qty", "avg_daily_sales", "category"}
ORDERS_COLS = {"sku", "branch", "po_date", "so_date", "invoice_date", "delivery_date", "qty"}
OPEN_SO_COLS = {"sku", "location", "open_qty", "customer", "priority"}

def _normalize_header(h: str) -> str:
    return h.strip().lower().replace(" ", "_").replace("-", "_")

def parse_csv_bytes(data: bytes, expected_cols: set) -> tuple[list[dict], list[str]]:
    """Returns (rows, warnings)."""
    import csv
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return [], ["Empty or unreadable file"]
    norm_fields = {_normalize_header(f): f for f in reader.fieldnames}
    missing = expected_cols - set(norm_fields.keys())
    warnings = [f"Missing columns: {', '.join(missing)}"] if missing else []
    rows = []
    for row in reader:
        norm_row = {_normalize_header(k): v for k, v in row.items()}
        if any(v.strip() for v in norm_row.values()):
            rows.append(norm_row)
    return rows, warnings

def parse_excel_bytes(data: bytes, expected_cols: set) -> tuple[list[dict], list[str]]:
    """Returns (rows, warnings)."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.active
    rows_raw = list(ws.iter_rows(values_only=True))
    if not rows_raw:
        return [], ["Empty spreadsheet"]
    headers = [_normalize_header(str(h or "")) for h in rows_raw[0]]
    missing = expected_cols - set(headers)
    warnings = [f"Missing columns: {', '.join(missing)}"] if missing else []
    rows = []
    for raw_row in rows_raw[1:]:
        row = dict(zip(headers, [str(v or "") for v in raw_row]))
        if any(v.strip() for v in row.values()):
            rows.append(row)
    return rows, warnings

def ingest_file(filename: str, data: bytes, file_type: str) -> dict:
    """
    file_type: "stock_master" | "orders" | "open_so"
    Returns: { status, rows, warnings, file_type }
    """
    col_map = {
        "stock_master": STOCK_MASTER_COLS,
        "orders": ORDERS_COLS,
        "open_so": OPEN_SO_COLS,
    }
    expected = col_map.get(file_type, set())
    try:
        if filename.lower().endswith((".xlsx", ".xls")):
            rows, warnings = parse_excel_bytes(data, expected)
        else:
            rows, warnings = parse_csv_bytes(data, expected)
        return {"status": "success", "file_type": file_type, "rows": rows, "warnings": warnings, "count": len(rows)}
    except Exception as e:
        logger.error(f"Ingestion failed for {filename}: {e}")
        return {"status": "error", "error": str(e), "file_type": file_type}
```

---

## SECTION 4: BLUEPRINT IMPLEMENTATIONS

### `blueprints/autostock.py`

```python
"""AutoStock blueprint — PO ↔ Stock Mapping with gap analysis."""
import json
import logging

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

import extensions as ext
from engines.po_mapping_engine import POMappingEngine
from engines.alert_engine import AlertEngine
from integrations.sap_connector import SapConnector

logger = logging.getLogger("apex.autostock")

autostock_bp = Blueprint("autostock", __name__, url_prefix="/autostock")

def _require_auth():
    if "user" not in session:
        return redirect(url_for("auth.login"))

def _get_engines():
    sap = SapConnector()
    mapper = POMappingEngine(sap)
    alerter = AlertEngine()
    return sap, mapper, alerter

@autostock_bp.route("/")
def index():
    if r := _require_auth(): return r
    return render_template("autostock/index.html")

@autostock_bp.route("/api/map-all", methods=["GET"])
def api_map_all():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    sap, mapper, alerter = _get_engines()
    po_numbers = sap.list_open_pos()
    mapping = mapper.map_all(po_numbers)
    alerts = alerter.evaluate_po_mapping(mapping.get("data", []))
    return jsonify({
        "status": "success",
        "mapping": mapping,
        "alerts": alerts,
        "sync_info": {"source": "SAP_SIMULATED", "po_count": len(po_numbers)},
    })

@autostock_bp.route("/api/map-single/<po_number>", methods=["GET"])
def api_map_single(po_number: str):
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    sap, mapper, alerter = _get_engines()
    result = mapper.map_single(po_number)
    if result["status"] == "success":
        alerts = alerter.evaluate_po_mapping([result["data"]])
        result["alerts"] = alerts
    return jsonify(result)

@autostock_bp.route("/api/alerts", methods=["GET"])
def api_alerts():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    sap, mapper, alerter = _get_engines()
    pos = sap.list_open_pos()
    mapping = mapper.map_all(pos)
    alerts = alerter.evaluate_po_mapping(mapping.get("data", []))
    return jsonify(alerts)
```

### `blueprints/inventiq.py`

```python
"""InventIQ blueprint — WOS Analytics, Fill Days, Transfer Planner."""
import logging

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from engines.wos_engine import WOSEngine
from engines.transfer_engine import TransferEngine
from integrations.data_ingestion import ingest_file

logger = logging.getLogger("apex.inventiq")

inventiq_bp = Blueprint("inventiq", __name__, url_prefix="/inventiq")

def _require_auth():
    if "user" not in session:
        return redirect(url_for("auth.login"))

@inventiq_bp.route("/")
def index():
    if r := _require_auth(): return r
    return render_template("inventiq/index.html")

@inventiq_bp.route("/api/upload", methods=["POST"])
def api_upload():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    file_type = request.form.get("file_type")  # "stock_master" | "orders" | "open_so"
    if "file" not in request.files or not file_type:
        return jsonify({"error": "file and file_type required"}), 400
    f = request.files["file"]
    result = ingest_file(f.filename, f.read(), file_type)
    return jsonify(result)

@inventiq_bp.route("/api/wos-analysis", methods=["POST"])
def api_wos():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    body = request.get_json(silent=True) or {}
    rows = body.get("inventory", [])
    if not rows:
        return jsonify({"error": "inventory rows required"}), 400
    engine = WOSEngine()
    return jsonify(engine.analyze(rows))

@inventiq_bp.route("/api/transfer-recommendations", methods=["POST"])
def api_transfers():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    body = request.get_json(silent=True) or {}
    wos_data = body.get("wos_data", [])
    if not wos_data:
        return jsonify({"error": "wos_data required"}), 400
    engine = TransferEngine()
    return jsonify(engine.recommend(wos_data))

@inventiq_bp.route("/api/fill-days", methods=["POST"])
def api_fill_days():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    body = request.get_json(silent=True) or {}
    orders = body.get("orders", [])
    if not orders:
        return jsonify({"error": "orders data required"}), 400
    # Aggregate fill days by branch
    by_branch: dict = {}
    for o in orders:
        branch = o.get("branch", "Unknown")
        if branch not in by_branch:
            by_branch[branch] = {"po2so": [], "so2inv": [], "inv2del": [], "total": []}
        try:
            by_branch[branch]["po2so"].append(float(o.get("po_to_so", 0) or 0))
            by_branch[branch]["so2inv"].append(float(o.get("so_to_inv", 0) or 0))
            by_branch[branch]["inv2del"].append(float(o.get("inv_to_del", 0) or 0))
            by_branch[branch]["total"].append(float(o.get("total_days", 0) or 0))
        except Exception:
            pass
    def avg(lst): return round(sum(lst)/len(lst), 1) if lst else 0
    result = {branch: {k: avg(v) for k, v in d.items()} for branch, d in by_branch.items()}
    all_totals = [v for d in by_branch.values() for v in d["total"]]
    return jsonify({
        "status": "success",
        "by_branch": result,
        "global_avg": avg(all_totals),
        "min_fill": round(min(all_totals), 1) if all_totals else 0,
        "max_fill": round(max(all_totals), 1) if all_totals else 0,
    })
```

### `blueprints/livestock.py`

```python
"""LiveStock MIS blueprint — real-time brand/model stock tracking + dispatch."""
import logging

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

import extensions as ext
from engines.stock_monitor import StockMonitor
from engines.alert_engine import AlertEngine

logger = logging.getLogger("apex.livestock")

livestock_bp = Blueprint("livestock", __name__, url_prefix="/livestock")

def _require_auth():
    if "user" not in session:
        return redirect(url_for("auth.login"))

def _get_monitor() -> StockMonitor:
    redis = getattr(ext, "redis_client", None)
    return StockMonitor(redis_client=redis)

@livestock_bp.route("/")
def index():
    if r := _require_auth(): return r
    return render_template("livestock/index.html")

@livestock_bp.route("/api/stock", methods=["GET"])
def api_get_stock():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    monitor = _get_monitor()
    stock = monitor.get_all()
    alerter = AlertEngine()
    alerts = alerter.evaluate_live_stock(stock)
    return jsonify({
        "status": "success",
        "stock": stock,
        "alerts": alerts,
        "dispatch_log": monitor.get_dispatch_log(),
    })

@livestock_bp.route("/api/stock/upsert", methods=["POST"])
def api_upsert_stock():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    body = request.get_json(silent=True) or {}
    required = ["brand", "model", "category", "qty"]
    if not all(k in body for k in required):
        return jsonify({"error": f"Required: {required}"}), 400
    monitor = _get_monitor()
    result = monitor.upsert_stock(
        brand=body["brand"], model=body["model"],
        category=body["category"], qty=float(body["qty"]),
        threshold=float(body.get("threshold", 10)),
    )
    return jsonify(result)

@livestock_bp.route("/api/dispatch-update", methods=["POST"])
def api_dispatch_update():
    """
    Webhook endpoint for warehouse dispatch events.
    Body: { brand, model, qty, location, status }
    """
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    body = request.get_json(silent=True) or {}
    required = ["brand", "model", "qty", "location", "status"]
    if not all(k in body for k in required):
        return jsonify({"error": f"Required: {required}"}), 400
    monitor = _get_monitor()
    result = monitor.process_dispatch(
        brand=body["brand"], model=body["model"],
        qty_dispatched=float(body["qty"]),
        location=body["location"], dispatch_status=body["status"],
    )
    return jsonify(result)

@livestock_bp.route("/api/alerts", methods=["GET"])
def api_alerts():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    monitor = _get_monitor()
    stock = monitor.get_all()
    alerter = AlertEngine()
    return jsonify(alerter.evaluate_live_stock(stock))
```

---

## SECTION 5: TEMPLATES

For all three templates, **extend `base.html`** using `{% extends "base.html" %}`. Do NOT create standalone HTML files — they must be fully integrated into the existing APEX shell (topbar, auth, dark mode toggle, Bootstrap 5).

### Design Language for all three modules

Use the following CSS variable theme (add to `static/css/inventory.css`):

```css
/* inventory.css — Shared dark theme for AutoStock, InventIQ, LiveStock */
.inv-page { padding: 24px; }

.inv-kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 16px; margin-bottom: 28px; }

.inv-kpi {
    background: var(--bs-dark, #111827);
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 14px;
    padding: 20px 22px;
    position: relative;
    overflow: hidden;
}
.inv-kpi::before { content:''; position:absolute; top:0; left:0; right:0; height:3px; }
.inv-kpi.blue::before   { background: linear-gradient(90deg, #00d4ff, transparent); }
.inv-kpi.green::before  { background: linear-gradient(90deg, #10b981, transparent); }
.inv-kpi.orange::before { background: linear-gradient(90deg, #f59e0b, transparent); }
.inv-kpi.red::before    { background: linear-gradient(90deg, #ef4444, transparent); }
.inv-kpi.purple::before { background: linear-gradient(90deg, #7c3aed, transparent); }

.inv-kpi-label { font-size: 10px; font-weight: 600; text-transform: uppercase; letter-spacing: 1px; color: #64748b; margin-bottom: 10px; font-family: monospace; }
.inv-kpi-value { font-size: 30px; font-weight: 800; line-height: 1; letter-spacing: -1px; margin-bottom: 6px; }
.inv-kpi-value.blue   { color: #00d4ff; }
.inv-kpi-value.green  { color: #10b981; }
.inv-kpi-value.orange { color: #f59e0b; }
.inv-kpi-value.red    { color: #ef4444; }
.inv-kpi-value.purple { color: #7c3aed; }
.inv-kpi-sub { font-size: 12px; color: #64748b; }

.inv-card { background: var(--bs-dark, #111827); border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; padding: 24px; margin-bottom: 20px; }
.inv-card-title { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 1px; color: #64748b; margin-bottom: 16px; font-family: monospace; }

.inv-tag { display:inline-flex; align-items:center; gap:5px; font-size:11px; font-weight:600; padding:3px 9px; border-radius:20px; font-family:monospace; }
.inv-tag.covered { background:rgba(16,185,129,.15); color:#10b981; border:1px solid rgba(16,185,129,.3); }
.inv-tag.partial  { background:rgba(245,158,11,.15); color:#f59e0b; border:1px solid rgba(245,158,11,.3); }
.inv-tag.critical { background:rgba(239,68,68,.15);  color:#ef4444; border:1px solid rgba(239,68,68,.3); }
.inv-tag.low    { background:rgba(255,77,106,.12); color:#ff4d6a; border:1px solid rgba(255,77,106,.3); }
.inv-tag.excess { background:rgba(255,184,0,.12);  color:#ffb800; border:1px solid rgba(255,184,0,.3); }
.inv-tag.ok     { background:rgba(0,229,160,.12);  color:#00e5a0; border:1px solid rgba(0,229,160,.3); }
.inv-tag.zero   { background:rgba(255,59,59,.12);  color:#ff3b3b; border:1px solid rgba(255,59,59,.3); }

.inv-table table { width:100%; border-collapse:collapse; font-size:13px; }
.inv-table th { padding:10px 14px; font-size:10px; font-weight:700; color:#64748b; text-transform:uppercase; letter-spacing:.8px; border-bottom:1px solid rgba(255,255,255,0.08); font-family:monospace; }
.inv-table td { padding:12px 14px; border-bottom:1px solid rgba(255,255,255,0.04); vertical-align:middle; }
.inv-table tr:hover td { background:rgba(255,255,255,0.02); }
.inv-table .mono { font-family:monospace; font-size:12px; }

.inv-progress-bar { height:6px; background:rgba(255,255,255,0.08); border-radius:3px; overflow:hidden; min-width:80px; }
.inv-progress-fill { height:100%; border-radius:3px; transition:width .4s ease; }

.inv-gap-alert { background:rgba(239,68,68,0.08); border:1px solid rgba(239,68,68,0.25); border-left:3px solid #ef4444; border-radius:10px; padding:14px 18px; margin-bottom:12px; display:flex; align-items:center; justify-content:space-between; gap:12px; }

.inv-filter-bar { display:flex; gap:8px; margin-bottom:20px; flex-wrap:wrap; align-items:center; }
.inv-filter-btn { padding:6px 14px; border-radius:8px; font-size:12px; font-weight:500; cursor:pointer; border:1px solid rgba(255,255,255,0.1); background:transparent; color:#64748b; transition:all .15s; }
.inv-filter-btn:hover, .inv-filter-btn.active { border-color:#00d4ff; color:#00d4ff; background:rgba(0,212,255,0.06); }

/* Sidebar nav items for the 3 new modules */
.inv-nav-section { padding:8px 12px; font-size:10px; font-weight:700; text-transform:uppercase; letter-spacing:1px; color:#64748b; margin-top:12px; }
```

### Template structure for each module

**`templates/autostock/index.html`** — must contain:
- `{% extends "base.html" %}` and `{% block title %}AutoStock — APEX{% endblock %}`
- KPI cards grid: Open POs, Covered, Partial Gaps, Critical Gaps (fetched via JS from `/autostock/api/map-all`)
- Sync status bar showing last sync time
- PO Mapping table with filter buttons (All / Covered / Partial / Critical) + search input
- Gap Alerts section with "Raise PR" action buttons for critical items
- All chart/table rendering done in JavaScript via `fetch('/autostock/api/map-all')` on page load
- Use `inv-*` CSS classes from `inventory.css`
- Include Bootstrap 5 (already in base.html via CDN)

**`templates/inventiq/index.html`** — must contain:
- `{% extends "base.html" %}` with 4 tabs: Data Upload, WOS Dashboard, Fill Days, Transfer Planner
- **Data Upload tab**: 3 drag-drop file cards (Stock Master, Orders, Open SO) + "Load Sample Data" button
  - On upload: POST to `/inventiq/api/upload` with `file_type` form field
  - On "Load Sample Data": generate JS sample data (same logic as InventIQ prototype), then POST to `/inventiq/api/wos-analysis`
- **WOS Dashboard tab**: KPI row + filterable table, populated from API response
- **Fill Days tab**: Branch timeline cards
- **Transfer Planner tab**: Approve/Dismiss recommendation cards
- All 4 tabs shown/hidden via JS — no page reloads

**`templates/livestock/index.html`** — must contain:
- `{% extends "base.html" %}` with live auto-refresh every 30 seconds
- 4 KPI cards: Total Models, Low Stock, Zero Stock, Dispatches Today
- Brand/Model stock table with editable threshold inputs (PUT to `/livestock/api/stock/upsert` on change)
- Filter dropdowns: by Brand, by Status
- Dispatch feed section (last 20 entries from `/livestock/api/stock`)
- Alert log section (from `/livestock/api/alerts`)
- `setInterval` refresh every 30s

---

## SECTION 6: PDF EXTRACTOR MODULE

The uploaded `universal-pdf-extractor.zip` contains a standalone Flask app. Integrate it as a blueprint.

### Files to copy from the zip:
- `extractor.py` → `services/pdf_extractor/extractor.py`
- `ai_client.py` → `services/pdf_extractor/ai_client.py`
- `excel_builder.py` → `services/pdf_extractor/excel_builder.py`
- `config.py` (only `OUTPUT_COLS`, `EXTRACT_PROMPT`, `groq_client`) → `services/pdf_extractor/config.py`

**Do NOT copy** the standalone `app.py` or `run.py` from the zip — replace with a blueprint.

### `blueprints/pdf_extractor.py`

```python
"""Universal Invoice PDF Extractor blueprint."""
import io
import logging

from flask import Blueprint, jsonify, redirect, render_template, request, send_file, session, url_for

logger = logging.getLogger("apex.pdf_extractor")

pdf_extractor_bp = Blueprint("pdf_extractor", __name__, url_prefix="/pdf-extractor")

def _require_auth():
    if "user" not in session:
        return redirect(url_for("auth.login"))

@pdf_extractor_bp.route("/")
def index():
    if r := _require_auth(): return r
    return render_template("pdf_extractor/index.html")

@pdf_extractor_bp.route("/extract", methods=["POST"])
def extract():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    pdf_file = request.files.get("pdf")
    if not pdf_file:
        return jsonify({"error": "No file uploaded"}), 400
    try:
        from services.pdf_extractor.extractor import extract_text_from_pdf
        from services.pdf_extractor.ai_client import call_ai
        text = extract_text_from_pdf(pdf_file)
        if isinstance(text, dict):
            text = text.get("full_text", "")
        if not text.strip():
            return jsonify({"error": "No text found in PDF"}), 400
        data = call_ai(text)
        return jsonify({"status": "success", "data": data})
    except Exception as e:
        logger.error(f"PDF extraction failed: {e}")
        return jsonify({"error": str(e)}), 500

@pdf_extractor_bp.route("/download-excel", methods=["POST"])
def download_excel():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    body = request.get_json(silent=True) or {}
    all_data = body.get("all_data")
    if not all_data:
        return jsonify({"error": "all_data required"}), 400
    try:
        from services.pdf_extractor.excel_builder import build_excel
        buf = build_excel(all_data)
        return send_file(buf, as_attachment=True,
                         download_name="extracted_invoices.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except Exception as e:
        return jsonify({"error": str(e)}), 500
```

### `templates/pdf_extractor/index.html`

Must `{% extends "base.html" %}`. Port the full UI from the original `universal-pdf-extractor/templates/index.html` but:
- Remove the standalone `<html>/<head>/<body>` wrapper — it extends base.html
- Remove the IP limit pill / rate limit UI (APEX has its own auth)
- Keep the drag-drop upload zone, the results table, the company grouping logic, and the Excel download button
- Use `fetch('/pdf-extractor/extract', ...)` and `fetch('/pdf-extractor/download-excel', ...)`
- Style to match APEX (dark theme, Bootstrap 5 for layout structure, keep the original's card/table aesthetic)

---

## SECTION 7: INTEGRATION POINTS (FILES TO MODIFY)

### `app.py` — add 4 blueprint imports and registrations

In the `create_app()` function, add after the existing blueprint imports:

```python
from blueprints.autostock import autostock_bp
from blueprints.inventiq import inventiq_bp
from blueprints.livestock import livestock_bp
from blueprints.pdf_extractor import pdf_extractor_bp
```

And in the `for bp in (...)` registration loop, add all four.

### `templates/base.html` — add sidebar/nav links

In the existing sidebar navigation (wherever `sap`, `workspace`, `assistant` links are), add:

```html
<!-- Inventory Intelligence -->
<div class="inv-nav-section">Inventory</div>
<a href="{{ url_for('autostock.index') }}" class="nav-link ...">
  <i class="bi bi-diagram-3"></i> AutoStock
</a>
<a href="{{ url_for('inventiq.index') }}" class="nav-link ...">
  <i class="bi bi-bar-chart-line"></i> InventIQ
</a>
<a href="{{ url_for('livestock.index') }}" class="nav-link ...">
  <i class="bi bi-activity"></i> LiveStock MIS
</a>
<a href="{{ url_for('pdf_extractor.index') }}" class="nav-link ...">
  <i class="bi bi-file-earmark-pdf"></i> PDF Extractor
</a>
```

Use the exact same CSS classes as existing nav links in base.html — match the style precisely.

### `static/css/main.css` — append `@import`

At the top or bottom of `main.css`, add:
```css
/* Inventory Platform modules */
/* inventory.css is loaded per-page via {% block head %} in each template */
```

Each inventory template loads `inventory.css` via `{% block head %}<link rel="stylesheet" href="{{ url_for('static', filename='css/inventory.css') }}">{% endblock %}`.

### `requirements.txt` — add if not present

Check if these are already there. Add only what's missing:
```
groq
pdfplumber
```

(`pdfplumber` is likely already there from the original apex. `groq` is new.)

---

## SECTION 8: STATIC JS FILES

### `static/js/autostock.js`

Full JS for AutoStock page:
- `loadData()` → `fetch('/autostock/api/map-all')` → populate KPIs and table
- `filterByStatus(status)` → client-side filter on cached data
- `searchTable(val)` → client-side search on PO#, material, description
- `renderKPIs(summary)` → update the 4 KPI card values
- `renderTable(rows)` → build table HTML
- `renderAlerts(alerts)` → build gap alert HTML
- Coverage progress bars colored: green ≥90%, amber 20-89%, red <20%
- Call `loadData()` on `DOMContentLoaded`

### `static/js/inventiq.js`

Full JS for InventIQ page:
- Tab switching: `switchTab(name)` — show/hide panel divs
- `handleFileUpload(inputEl, fileType)` → FormData POST to `/inventiq/api/upload`
- `loadSampleData()` → generate sample data in-browser (same logic as original InventIQ prototype), then call `analyzeWOS(data)` and `computeTransfers(wosData)`
- `analyzeWOS(rows)` → POST to `/inventiq/api/wos-analysis` → render WOS table + KPIs
- `computeTransfers(wosData)` → POST to `/inventiq/api/transfer-recommendations` → render transfer cards
- `approveTransfer(idx)` / `dismissTransfer(idx)` → visual state only
- `exportWOS()` → client-side CSV download
- Fill days: POST orders to `/inventiq/api/fill-days` → render branch timeline cards

### `static/js/livestock.js`

Full JS for LiveStock MIS page:
- `loadStock()` → `fetch('/livestock/api/stock')` → populate table, KPIs, dispatch feed, alert log
- `filterTable()` → client-side filter by brand + status
- `updateThreshold(brand, model, newThreshold)` → `fetch('/livestock/api/stock/upsert', {method:'POST', ...})`
- `setInterval(loadStock, 30000)` — auto-refresh every 30 seconds
- `updateSyncTime()` → update "Last sync: X" display
- `renderKPIs(data)`, `renderStockTable(rows)`, `renderDispatchFeed(log)`, `renderAlertLog(alerts)`
- For each stock row: color-code qty cell (red=zero, amber=low, green=ok)

---

## SECTION 9: SAMPLE/SEED DATA

Create `seed_inventory.py` in the apex root (alongside `seed_projects.py`):

```python
"""Seed initial LiveStock MIS data into the Redis-backed StockMonitor."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from engines.stock_monitor import StockMonitor

SEED_STOCK = [
    {"brand": "Alpha", "model": "A1", "category": "Tractor",   "qty": 0,  "threshold": 20},
    {"brand": "Alpha", "model": "A3", "category": "Tractor",   "qty": 45, "threshold": 25},
    {"brand": "Alpha", "model": "A7", "category": "Harvester", "qty": 8,  "threshold": 15},
    {"brand": "Bravo", "model": "B2", "category": "Cultivator","qty": 60, "threshold": 10},
    {"brand": "Bravo", "model": "B3", "category": "Cultivator","qty": 8,  "threshold": 15},
    {"brand": "Bravo", "model": "B7", "category": "Tiller",    "qty": 30, "threshold": 10},
    {"brand": "Delta", "model": "D2", "category": "Sprayer",   "qty": 0,  "threshold": 10},
    {"brand": "Delta", "model": "D4", "category": "Sprayer",   "qty": 22, "threshold": 10},
    {"brand": "Delta", "model": "D5", "category": "Harvester", "qty": 0,  "threshold": 15},
    {"brand": "Omega", "model": "O4", "category": "Tractor",   "qty": 5,  "threshold": 20},
    {"brand": "Omega", "model": "O9", "category": "Plough",    "qty": 18, "threshold": 10},
    {"brand": "Omega", "model": "O12","category": "Plough",    "qty": 74, "threshold": 15},
]

if __name__ == "__main__":
    monitor = StockMonitor()  # in-memory if Redis not available
    for row in SEED_STOCK:
        result = monitor.upsert_stock(**row)
        print(f"Seeded {row['brand']}-{row['model']}: {result['status']}")
    print(f"\nSeeded {len(SEED_STOCK)} stock items.")
```

---

## SECTION 10: ENVIRONMENT VARIABLES

Add these to `.env` (do NOT overwrite existing vars):

```
# SAP Connector (simulation mode by default)
REAL_SAP=false
SAP_HOST=
SAP_SYSNR=00
SAP_CLIENT=100
SAP_USER=
SAP_PASSWORD=

# Groq AI (for PDF Extractor)
GROQ_API_KEY=your_groq_key_here
```

---

## SECTION 11: QUALITY REQUIREMENTS

1. **No orphan routes** — every blueprint route must have a corresponding template or return JSON
2. **Auth on every route** — every route checks `if "user" not in session`
3. **Error handling** — all `/api/` routes return `{"error": "..."}` with appropriate HTTP status codes on failure, never crash with 500
4. **Logging** — every engine and blueprint uses `logging.getLogger("apex.<module_name>")`
5. **Clean JSON** — all API responses follow `{"status": "success"|"error", "data": ..., "summary": ...}` structure
6. **No hardcoded secrets** — all keys via `os.getenv()`
7. **Decouple engines from Flask** — `engines/` and `integrations/` must have zero Flask imports
8. **Template inheritance** — ALL templates must `{% extends "base.html" %}` — no standalone pages
9. **Responsive** — all new UIs must work on mobile (Bootstrap 5 grid, `col-md-*` classes)
10. **Consistent nav** — active state on sidebar link should match current blueprint (use `request.endpoint`)

---

## SECTION 12: VERIFICATION STEPS

After building, verify:

1. `python app.py` starts without import errors
2. `/autostock/` loads, KPIs populate from `/autostock/api/map-all`
3. `/inventiq/` loads, sample data button works, WOS table renders
4. `/livestock/` loads, stock table shows seeded data, alerts fire correctly for zero/low items
5. `/pdf-extractor/` loads, can upload a PDF, returns JSON data
6. All 4 nav links appear in sidebar and highlight correctly when active
7. Logout redirect works from all new pages
8. Dark mode toggle from base.html affects all new pages (they inherit CSS vars)
9. `python seed_inventory.py` runs cleanly

---

## FINAL NOTES

- The existing `services/sap_api_service.py` is for the HANA SQL analytics module — do NOT confuse it with the new `integrations/sap_connector.py` which is specifically for RFC/BAPI calls in the AutoStock module. They serve different purposes.
- The `extensions.py` `redis_client` is already initialized — `StockMonitor` should use it via `ext.redis_client` passed in from the blueprint.
- DuckDB (`ext.db` or however it's accessed in `extensions.py`) is NOT required for these new modules — they use Redis + in-memory state. Only use DuckDB if you want to persist WOS history for trend analysis (optional enhancement).
- The `groq` library for the PDF extractor must be installed: `pip install groq --break-system-packages` if needed.
- Keep the `DAILY_LIMIT` / `ip_usage` rate limiting from the original PDF extractor — remove it since APEX already handles auth.
