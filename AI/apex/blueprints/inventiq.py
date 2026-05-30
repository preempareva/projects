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
    return render_template("inventiq/index.html", module_manifests=module_manifests)


@inventiq_bp.route("/api/upload", methods=["POST"])
def api_upload():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    file_type = request.form.get("file_type")
    if "file" not in request.files or not file_type:
        return jsonify({"error": "file and file_type required"}), 400
    try:
        f = request.files["file"]
        result = ingest_file(f.filename, f.read(), file_type)
        return jsonify(result)
    except Exception as e:
        logger.error(f"api_upload failed: {e}")
        return jsonify({"error": str(e)}), 500


@inventiq_bp.route("/api/wos-analysis", methods=["POST"])
def api_wos():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        body = request.get_json(silent=True) or {}
        rows = body.get("inventory", [])
        if not rows:
            return jsonify({"error": "inventory rows required"}), 400
        engine = WOSEngine()
        return jsonify(engine.analyze(rows))
    except Exception as e:
        logger.error(f"api_wos failed: {e}")
        return jsonify({"error": str(e)}), 500


@inventiq_bp.route("/api/transfer-recommendations", methods=["POST"])
def api_transfers():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        body = request.get_json(silent=True) or {}
        wos_data = body.get("wos_data", [])
        if not wos_data:
            return jsonify({"error": "wos_data required"}), 400
        engine = TransferEngine()
        return jsonify(engine.recommend(wos_data))
    except Exception as e:
        logger.error(f"api_transfers failed: {e}")
        return jsonify({"error": str(e)}), 500


@inventiq_bp.route("/api/fill-days", methods=["POST"])
def api_fill_days():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        body = request.get_json(silent=True) or {}
        orders = body.get("orders", [])
        if not orders:
            return jsonify({"error": "orders data required"}), 400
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

        def avg(lst):
            return round(sum(lst) / len(lst), 1) if lst else 0

        result = {branch: {k: avg(v) for k, v in d.items()} for branch, d in by_branch.items()}
        all_totals = [v for d in by_branch.values() for v in d["total"]]
        return jsonify({
            "status": "success",
            "by_branch": result,
            "global_avg": avg(all_totals),
            "min_fill": round(min(all_totals), 1) if all_totals else 0,
            "max_fill": round(max(all_totals), 1) if all_totals else 0,
        })
    except Exception as e:
        logger.error(f"api_fill_days failed: {e}")
        return jsonify({"error": str(e)}), 500


@inventiq_bp.route("/api/sap-inventory", methods=["GET"])
def api_sap_inventory():
    """Pull live material stock from SAP report and format as inventory rows."""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        from integrations.sap_connector import SapConnector, SIMULATE, _SIM_PO, _SIM_STOCK
        import extensions as ext
        
        inventory = []
        source = "SAP_SIMULATED"
        
        if not SIMULATE and ext.sap_api_service:
            try:
                stock_report = ext.sap_api_service.execute_report("stock")
                transit_report = ext.sap_api_service.execute_report("transit")
                
                # Combine stock and transit
                combined = {}
                for row in stock_report.get("rows", []):
                    mat = row.get("Material", "")
                    combined[mat] = {
                        "sku": mat,
                        "location": row.get("Plant", "SAP"),
                        "stock_qty": float(row.get("Quantity", 0)),
                        "transit_qty": 0.0,
                        "avg_daily_sales": 1.0,
                        "category": "SAP_LIVE"
                    }
                
                for row in transit_report.get("rows", []):
                    mat = row.get("Material", "")
                    qty = float(row.get("Quantity", 0))
                    if mat in combined:
                        combined[mat]["transit_qty"] += qty
                    else:
                        combined[mat] = {
                            "sku": mat,
                            "location": "TRANSIT",
                            "stock_qty": 0.0,
                            "transit_qty": qty,
                            "avg_daily_sales": 1.0,
                            "category": "SAP_LIVE_TRANSIT"
                        }
                
                inventory = list(combined.values())
                source = "SAP_LIVE"
            except Exception as e:
                logger.warning(f"Live SAP inventory fetch failed, falling back: {e}")

        if not inventory:
            # Fallback to simulation
            for mat, stock in _SIM_STOCK.items():
                qty = float(stock.get("unrestricted", 0))
                blocked = float(stock.get("blocked", 0))
                po_qty = next(
                    (v["quantity"] for v in _SIM_PO.values() if v["material"] == mat), 0
                )
                avg_daily = round(po_qty / 90, 2) if po_qty else 1.0
                inventory.append({
                    "sku": mat,
                    "location": "Plant-1000",
                    "stock_qty": qty + blocked,
                    "avg_daily_sales": avg_daily,
                    "category": "SAP_SIM",
                })

        return jsonify({
            "status": "success",
            "source": source,
            "inventory": inventory,
            "orders": [],
            "count": len(inventory),
        })
    except Exception as e:
        logger.error(f"api_sap_inventory failed: {e}")
        return jsonify({"error": str(e)}), 500
