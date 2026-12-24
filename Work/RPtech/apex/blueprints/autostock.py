"""AutoStock blueprint — PO ↔ Stock Mapping with gap analysis."""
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
    return render_template("autostock/index.html", module_manifests=module_manifests)


@autostock_bp.route("/api/map-all", methods=["GET"])
def api_map_all():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        sap, mapper, alerter = _get_engines()
        
        # Check if we should use bulk SAP API reports
        from integrations.sap_connector import SIMULATE
        if not SIMULATE and ext.sap_api_service:
            try:
                # 1. Fetch bulk reports — use FY-start date so POs from prior months are included
                from datetime import datetime
                from zoneinfo import ZoneInfo
                _today = datetime.now(tz=ZoneInfo("Asia/Kolkata"))
                _fy_start = datetime(_today.year, 4, 1) if _today.month >= 4 else datetime(_today.year - 1, 4, 1)
                _date_override = f"[{{date:{_fy_start.strftime('%Y%m%d')},{_today.strftime('%Y%m%d')}}}]"
                po_report = ext.sap_api_service.execute_report("zme3l", {"date": _date_override})
                if not po_report.get("rows"):
                    raise ValueError("ZME3L returned no rows — falling back to simulation")
                stock_report = ext.sap_api_service.execute_report("stock")
                transit_report = ext.sap_api_service.execute_report("transit")
                
                # 2. Convert stock and transit reports to lookup dicts
                stock_lookup = {}
                for row in stock_report.get("rows", []):
                    mat = row.get("Material", "")
                    qty = float(row.get("Quantity", 0))
                    stock_lookup[mat] = stock_lookup.get(mat, 0) + qty
                
                transit_lookup = {}
                for row in transit_report.get("rows", []):
                    mat = row.get("Material", "")
                    qty = float(row.get("Quantity", 0))
                    transit_lookup[mat] = transit_lookup.get(mat, 0) + qty
                
                # 3. Perform mapping from PO report
                successful = []
                for row in po_report.get("rows", []):
                    po_num = str(row.get("Purchase Order", ""))
                    if not po_num: continue
                    
                    mat = row.get("Material", "")
                    po_qty = float(row.get("Quantity", 0))
                    stock = stock_lookup.get(mat, 0.0)
                    transit = transit_lookup.get(mat, 0.0)
                    
                    # Total available = Sellable + Transit
                    total_available = stock + transit
                    mapped = min(po_qty, total_available)
                    coverage = (mapped / po_qty) if po_qty > 0 else 0.0
                    
                    if coverage >= mapper.COVERED_THRESHOLD:
                        status = "COVERED"
                    elif coverage >= mapper.CRITICAL_THRESHOLD:
                        status = "PARTIAL"
                    else:
                        status = "CRITICAL"
                        
                    successful.append({
                        "po_number": po_num,
                        "material": mat,
                        "plant": row.get("Plant", ""),
                        "description": row.get("Material Name", ""),
                        "po_qty": po_qty,
                        "stock": stock,
                        "transit_qty": transit,
                        "mapped_qty": mapped,
                        "gap": max(0.0, po_qty - total_available),
                        "coverage": round(coverage, 4),
                        "status": status,
                        "owner": row.get("Owner", "")
                    })
                
                summary = {
                    "total": len(successful),
                    "covered": sum(1 for r in successful if r["status"] == "COVERED"),
                    "partial": sum(1 for r in successful if r["status"] == "PARTIAL"),
                    "critical": sum(1 for r in successful if r["status"] == "CRITICAL"),
                }
                
                mapping = {"status": "success", "summary": summary, "data": successful}
                alerts = alerter.evaluate_po_mapping(successful)
                
                return jsonify({
                    "status": "success",
                    "mapping": mapping,
                    "alerts": alerts,
                    "sync_info": {"source": "SAP_LIVE", "po_count": len(successful)},
                })
            except Exception as e:
                logger.warning(f"Bulk SAP mapping failed, falling back: {e}")
        
        # Fallback to standard engine (Simulation or single-call fallback)
        po_numbers = sap.list_open_pos()
        mapping = mapper.map_all(po_numbers)
        alerts = alerter.evaluate_po_mapping(mapping.get("data", []))
        return jsonify({
            "status": "success",
            "mapping": mapping,
            "alerts": alerts,
            "sync_info": {"source": "SAP_SIMULATED" if SIMULATE else "SAP_LIVE_INDIVIDUAL", "po_count": len(po_numbers)},
        })
    except Exception as e:
        logger.error(f"api_map_all failed: {e}")
        return jsonify({"error": str(e)}), 500


@autostock_bp.route("/api/map-single/<po_number>", methods=["GET"])
def api_map_single(po_number: str):
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        sap, mapper, alerter = _get_engines()
        result = mapper.map_single(po_number)
        if result["status"] == "success":
            result["alerts"] = alerter.evaluate_po_mapping([result["data"]])
        return jsonify(result)
    except Exception as e:
        logger.error(f"api_map_single failed for {po_number}: {e}")
        return jsonify({"error": str(e)}), 500


@autostock_bp.route("/api/material-stock", methods=["GET"])
def api_material_stock():
    """Returns material-wise aggregated stock + PO demand + coverage."""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        from integrations.sap_connector import SIMULATE, _SIM_STOCK, _SIM_PO
        materials = {}

        if not SIMULATE and ext.sap_api_service:
            try:
                stock_report  = ext.sap_api_service.execute_report("stock")
                transit_report = ext.sap_api_service.execute_report("transit")
                po_report      = ext.sap_api_service.execute_report("zme3l")

                for row in stock_report.get("rows", []):
                    mat = row.get("Material", "")
                    if mat not in materials:
                        materials[mat] = {"material": mat, "description": "", "stock": 0.0, "transit": 0.0, "po_demand": 0.0}
                    materials[mat]["stock"] += float(row.get("Quantity", 0) or 0)

                for row in transit_report.get("rows", []):
                    mat = row.get("Material", "")
                    if mat not in materials:
                        materials[mat] = {"material": mat, "description": "", "stock": 0.0, "transit": 0.0, "po_demand": 0.0}
                    materials[mat]["transit"] += float(row.get("Quantity", 0) or 0)

                for row in po_report.get("rows", []):
                    mat = row.get("Material", "")
                    if mat not in materials:
                        materials[mat] = {"material": mat, "description": "", "stock": 0.0, "transit": 0.0, "po_demand": 0.0}
                    materials[mat]["po_demand"] += float(row.get("Quantity", 0) or 0)
                    if not materials[mat]["description"]:
                        materials[mat]["description"] = row.get("Material Name", "")
            except Exception as e:
                logger.warning(f"Material stock SAP fetch failed: {e}")

        if not materials:
            # Simulation: aggregate from _SIM_STOCK and _SIM_PO
            for mat, stock_data in _SIM_STOCK.items():
                import random
                stock = float(stock_data.get("unrestricted", 0))
                transit = float(stock_data.get("transit", random.randint(0, 60)))
                materials[mat] = {"material": mat, "description": "", "stock": stock, "transit": transit, "po_demand": 0.0}
            for po_num, po_data in _SIM_PO.items():
                mat = po_data["material"]
                if mat not in materials:
                    materials[mat] = {"material": mat, "description": "", "stock": 0.0, "transit": 0.0, "po_demand": 0.0}
                materials[mat]["po_demand"] += float(po_data.get("quantity", 0))
                if not materials[mat]["description"]:
                    materials[mat]["description"] = po_data.get("description", "")

        rows = []
        for mat, m in materials.items():
            total_avail = m["stock"] + m["transit"]
            gap = max(0.0, m["po_demand"] - total_avail)
            coverage = min(1.0, total_avail / m["po_demand"]) if m["po_demand"] > 0 else 1.0
            if coverage >= 0.90:
                status = "COVERED"
            elif coverage >= 0.20:
                status = "PARTIAL"
            else:
                status = "CRITICAL"
            rows.append({
                "material": mat,
                "description": m["description"],
                "stock": round(m["stock"]),
                "transit": round(m["transit"]),
                "total_available": round(total_avail),
                "po_demand": round(m["po_demand"]),
                "gap": round(gap),
                "coverage": round(coverage, 4),
                "status": status,
            })

        rows.sort(key=lambda x: x["po_demand"], reverse=True)
        return jsonify({"status": "success", "materials": rows, "count": len(rows)})
    except Exception as e:
        logger.error(f"api_material_stock failed: {e}")
        return jsonify({"error": str(e)}), 500


@autostock_bp.route("/api/alerts", methods=["GET"])
def api_alerts():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        sap, mapper, alerter = _get_engines()
        pos = sap.list_open_pos()
        mapping = mapper.map_all(pos)
        alerts = alerter.evaluate_po_mapping(mapping.get("data", []))
        return jsonify(alerts)
    except Exception as e:
        logger.error(f"api_alerts failed: {e}")
        return jsonify({"error": str(e)}), 500
