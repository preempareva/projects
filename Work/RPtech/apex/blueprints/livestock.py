"""LiveStock MIS blueprint — real-time brand/model stock tracking + dispatch."""
import hashlib
import logging

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

import extensions as ext
from data.master_data import BRANCHES, get_branch_name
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
    if r := _require_auth():
        return r
    from helpers import get_sales_stack
    sales_stack = get_sales_stack()
    module_manifests = [
        item.to_dict()
        for item in sales_stack["manifest_service"].list_manifests(
            sales_stack["module_config"].enabled_modules
        )
    ]
    return render_template("livestock/index.html", module_manifests=module_manifests)


@livestock_bp.route("/api/stock", methods=["GET"])
def api_get_stock():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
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
    except Exception as e:
        logger.error(f"api_get_stock failed: {e}")
        return jsonify({"error": str(e)}), 500


@livestock_bp.route("/api/stock/upsert", methods=["POST"])
def api_upsert_stock():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    body = request.get_json(silent=True) or {}
    required = ["brand", "model", "category", "qty"]
    if not all(k in body for k in required):
        return jsonify({"error": f"Required fields: {required}"}), 400
    try:
        monitor = _get_monitor()
        result = monitor.upsert_stock(
            brand=body["brand"], model=body["model"],
            category=body["category"], qty=float(body["qty"]),
            threshold=float(body.get("threshold", 10)),
        )
        return jsonify(result)
    except Exception as e:
        logger.error(f"api_upsert_stock failed: {e}")
        return jsonify({"error": str(e)}), 500


@livestock_bp.route("/api/dispatch-update", methods=["POST"])
def api_dispatch_update():
    """Webhook endpoint for warehouse dispatch events.
    Body: { brand, model, qty, location, status }
    """
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    body = request.get_json(silent=True) or {}
    required = ["brand", "model", "qty", "location", "status"]
    if not all(k in body for k in required):
        return jsonify({"error": f"Required fields: {required}"}), 400
    try:
        monitor = _get_monitor()
        result = monitor.process_dispatch(
            brand=body["brand"], model=body["model"],
            qty_dispatched=float(body["qty"]),
            location=body["location"], dispatch_status=body["status"],
        )
        return jsonify(result)
    except Exception as e:
        logger.error(f"api_dispatch_update failed: {e}")
        return jsonify({"error": str(e)}), 500


@livestock_bp.route("/api/alerts", methods=["GET"])
def api_alerts():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        monitor = _get_monitor()
        stock = monitor.get_all()
        alerter = AlertEngine()
        return jsonify(alerter.evaluate_live_stock(stock))
    except Exception as e:
        logger.error(f"api_alerts failed: {e}")
        return jsonify({"error": str(e)}), 500


@livestock_bp.route("/api/sap-refresh", methods=["POST"])
def api_sap_refresh():
    """Pull current material stock from SAP report and upsert into StockMonitor."""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        from integrations.sap_connector import SapConnector, SIMULATE, _SIM_STOCK
        import extensions as ext
        
        monitor = _get_monitor()
        alerter = AlertEngine()
        synced = 0
        source = "SAP_SIMULATED"
        
        # Check for live SAP report data
        if not SIMULATE and ext.sap_api_service:
            try:
                stock_report = ext.sap_api_service.execute_report("stock")
                transit_report = ext.sap_api_service.execute_report("transit")
                
                # Aggregate data by material
                merged = {}
                for row in stock_report.get("rows", []):
                    mat = row.get("Material", "")
                    merged[mat] = {"stock": float(row.get("Quantity", 0)), "transit": 0.0}
                
                for row in transit_report.get("rows", []):
                    mat = row.get("Material", "")
                    if mat not in merged:
                        merged[mat] = {"stock": 0.0, "transit": 0.0}
                    merged[mat]["transit"] += float(row.get("Quantity", 0))
                
                for mat, vals in merged.items():
                    monitor.upsert_stock(
                        brand="SAP", 
                        model=mat, 
                        category="Inventory",
                        qty=vals["stock"], 
                        transit_qty=vals["transit"],
                        threshold=10
                    )
                    synced += 1
                    
                source = "SAP_LIVE"
            except Exception as e:
                logger.warning(f"Live SAP refresh failed, falling back: {e}")

        if synced == 0:
            # Fallback to simulation
            import random
            for mat, stock_data in _SIM_STOCK.items():
                qty = float(stock_data.get("unrestricted", 0))
                transit = float(stock_data.get("transit", random.randint(0, 80)))
                monitor.upsert_stock(
                    brand="SAP_SIM", model=mat, category="Material",
                    qty=qty, transit_qty=transit, threshold=10,
                )
                synced += 1
        
        stock = monitor.get_all()
        alerts = alerter.evaluate_live_stock(stock)
        return jsonify({
            "status": "success",
            "source": source,
            "synced": synced,
            "message": f"Refreshed {synced} items from {source}",
            "alert_count": len(alerts),
        })
    except Exception as e:
        logger.error(f"api_sap_refresh failed: {e}")
        return jsonify({"error": str(e)}), 500


# Branch/plant name mapping (plant code → branch display name) — sourced from SAP master
def _build_plant_branches():
    try:
        from data.master_data import BRANCHES
        return {b["plant"]: b["name"] for b in BRANCHES}
    except Exception:
        return {}

_PLANT_BRANCHES = _build_plant_branches()

def _sim_stock_for(plant: str) -> tuple[int, int]:
    """Deterministic simulated stock+transit from plant code hash."""
    h = int(hashlib.md5(plant.encode()).hexdigest(), 16)
    stock = 50 + (h % 4950)
    transit = 5 + ((h >> 8) % 295)
    return stock, transit

def _build_sim_branch_stock() -> list[dict]:
    seen: set = set()
    rows = []
    for b in BRANCHES:
        p = b["plant"]
        if p in seen:
            continue
        seen.add(p)
        stock, transit = _sim_stock_for(p)
        rows.append({"plant": p, "stock": stock, "transit": transit})
    return sorted(rows, key=lambda x: x["stock"], reverse=True)

_SIM_BRANCH_STOCK = _build_sim_branch_stock()


@livestock_bp.route("/api/branch-stock", methods=["GET"])
def api_branch_stock():
    """Returns branch (plant) wise stock + in-transit + total."""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        from integrations.sap_connector import SIMULATE
        branches = []
        source = "simulated"

        if not SIMULATE and ext.sap_api_service:
            try:
                stock_report  = ext.sap_api_service.execute_report("stock")
                transit_report = ext.sap_api_service.execute_report("transit")

                plant_map: dict = {}
                for row in stock_report.get("rows", []):
                    plant = str(row.get("Plant", row.get("PLANT", "")))
                    qty   = float(row.get("Quantity", row.get("QTY", 0)) or 0)
                    if plant not in plant_map:
                        plant_map[plant] = {"stock": 0.0, "transit": 0.0}
                    plant_map[plant]["stock"] += qty

                for row in transit_report.get("rows", []):
                    plant = str(row.get("Plant", row.get("PLANT", "")))
                    qty   = float(row.get("Quantity", row.get("QTY", 0)) or 0)
                    if plant not in plant_map:
                        plant_map[plant] = {"stock": 0.0, "transit": 0.0}
                    plant_map[plant]["transit"] += qty

                for plant, vals in plant_map.items():
                    total = vals["stock"] + vals["transit"]
                    branches.append({
                        "plant":   plant,
                        "branch":  _PLANT_BRANCHES.get(plant, plant),
                        "stock":   round(vals["stock"]),
                        "transit": round(vals["transit"]),
                        "total":   round(total),
                    })
                source = "sap_live"
            except Exception as sap_err:
                logger.warning(f"Branch stock SAP fetch failed: {sap_err}")

        if not branches:
            for row in _SIM_BRANCH_STOCK:
                total = row["stock"] + row["transit"]
                branches.append({
                    "plant":   row["plant"],
                    "branch":  _PLANT_BRANCHES.get(row["plant"], row["plant"]),
                    "stock":   row["stock"],
                    "transit": row["transit"],
                    "total":   total,
                })
            source = "simulated"

        branches.sort(key=lambda x: x["total"], reverse=True)
        return jsonify({
            "status": "success",
            "source": source,
            "branches": branches,
            "totals": {
                "stock":   sum(b["stock"]   for b in branches),
                "transit": sum(b["transit"] for b in branches),
                "total":   sum(b["total"]   for b in branches),
            },
        })
    except Exception as e:
        logger.error(f"api_branch_stock failed: {e}")
        return jsonify({"error": str(e)}), 500
