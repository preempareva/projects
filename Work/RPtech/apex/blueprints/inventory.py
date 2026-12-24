"""Unified Inventory Intelligence blueprint — AutoStock + InventIQ + LiveStock in one shell."""
import logging

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

import extensions as ext

logger = logging.getLogger("apex.inventory")

inventory_bp = Blueprint("inventory", __name__, url_prefix="/inventory")


def _require_auth():
    if "user" not in session:
        return redirect(url_for("auth.login"))


def _user_brand_filter() -> list[str] | None:
    """Return list of allowed brand codes for current user, or None if unrestricted."""
    email = session.get("user", "")
    role = session.get("sales_role", "")
    if role in ("admin", "manager"):
        return None  # no restriction
    import services.rbac_service as rbac
    brands = rbac.get_user_brands_by_email(email)
    return brands if brands else None  # empty list = no restriction assigned yet


@inventory_bp.route("/")
def index():
    if r := _require_auth():
        return r
    from data.master_data import brands_as_options, branches_as_options
    from helpers import get_sales_stack, _display_name_from_email
    sales_stack = get_sales_stack()
    module_manifests = [
        item.to_dict()
        for item in sales_stack["manifest_service"].list_manifests(
            sales_stack["module_config"].enabled_modules
        )
    ]
    display_name = _display_name_from_email(session.get("user", ""))
    allowed = _user_brand_filter()
    all_brands = brands_as_options()
    filtered_brands = [b for b in all_brands if b["value"] in allowed] if allowed else all_brands
    return render_template(
        "inventory/index.html",
        brands=filtered_brands,
        branches=branches_as_options(),
        module_manifests=module_manifests,
        display_name=display_name,
    )


@inventory_bp.route("/api/master/brands")
def api_brands():
    from data.master_data import brands_as_options
    allowed = _user_brand_filter()
    all_brands = brands_as_options()
    if allowed:
        return jsonify([b for b in all_brands if b["value"] in allowed])
    return jsonify(all_brands)


@inventory_bp.route("/api/master/branches")
def api_branches():
    from data.master_data import branches_as_options
    return jsonify(branches_as_options())


@inventory_bp.route("/api/po-table")
def api_po_table():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        from services.jbl_tracker_service import get_po_table_rows
        from integrations.sap_connector import SIMULATE

        if not SIMULATE and ext.sap_api_service:
            try:
                from data.master_data import get_brand_name
                po_report = ext.sap_api_service.execute_report("zme3l")
                stock_report = ext.sap_api_service.execute_report("stock")
                transit_report = ext.sap_api_service.execute_report("transit")
                stock_lkp = {r.get("Material", ""): float(r.get("Quantity", 0)) for r in stock_report.get("rows", [])}
                transit_lkp = {r.get("Material", ""): float(r.get("Quantity", 0)) for r in transit_report.get("rows", [])}
                rows = []
                for r in po_report.get("rows", []):
                    mat = r.get("Material", "")
                    pgr = r.get("Purchasing Group", "")
                    so_qty = float(r.get("Quantity", 0))
                    inv_qty = float(r.get("Invoice Qty", 0))
                    stock = stock_lkp.get(mat, 0.0)
                    transit = transit_lkp.get(mat, 0.0)
                    pending = max(0.0, so_qty - inv_qty)
                    coverage = min(1.0, stock / pending) if pending > 0 else 1.0
                    rows.append({
                        "name": r.get("Owner", ""), "customer": r.get("Customer Name", ""),
                        "po_number": str(r.get("Purchase Order", "")), "po_expiry": r.get("Delivery Date", ""),
                        "material": mat, "pur_grp": pgr, "brand": get_brand_name(pgr),
                        "so_qty": so_qty, "invoice_qty": inv_qty, "invoice_date": r.get("Invoice Date", ""),
                        "pending_qty": pending,
                        "status": "COVERED" if coverage >= 0.9 else ("PARTIAL" if coverage >= 0.2 else "CRITICAL"),
                        "stock": round(stock), "transit": round(transit),
                    })
                return jsonify({"status": "success", "rows": rows, "source": "SAP_LIVE"})
            except Exception as e:
                logger.warning("SAP PO table fetch failed, using JBL tracker: %s", e)

        # Use JBL tracker as temp data source
        rows = get_po_table_rows()
        allowed = _user_brand_filter()
        if allowed:
            rows = [r for r in rows if r.get("pur_grp") in allowed or r.get("brand") in allowed]
        return jsonify({"status": "success", "rows": rows, "source": "JBL_TRACKER"})
    except Exception as e:
        logger.error(f"api_po_table failed: {e}")
        return jsonify({"error": str(e)}), 500


@inventory_bp.route("/api/predictive")
def api_predictive():
    """Per-material predictive: avg monthly demand, months of stock, forecast status."""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        from integrations.sap_connector import SIMULATE, _SIM_PO, _SIM_STOCK
        import random

        materials = {}

        if not SIMULATE and ext.sap_api_service:
            try:
                po_rep = ext.sap_api_service.execute_report("zme3l")
                st_rep = ext.sap_api_service.execute_report("stock")
                tr_rep = ext.sap_api_service.execute_report("transit")
                for r in st_rep.get("rows", []):
                    m = r.get("Material", "")
                    if m not in materials:
                        materials[m] = {"stock": 0, "transit": 0, "po_total": 0, "po_months": 1, "desc": ""}
                    materials[m]["stock"] += float(r.get("Quantity", 0))
                for r in tr_rep.get("rows", []):
                    m = r.get("Material", "")
                    if m not in materials:
                        materials[m] = {"stock": 0, "transit": 0, "po_total": 0, "po_months": 1, "desc": ""}
                    materials[m]["transit"] += float(r.get("Quantity", 0))
                for r in po_rep.get("rows", []):
                    m = r.get("Material", "")
                    if m not in materials:
                        materials[m] = {"stock": 0, "transit": 0, "po_total": 0, "po_months": 3, "desc": ""}
                    materials[m]["po_total"] += float(r.get("Quantity", 0))
                    if not materials[m]["desc"]:
                        materials[m]["desc"] = r.get("Material Name", "")
            except Exception as e:
                logger.warning(f"Predictive SAP fetch failed, sim: {e}")

        if not materials:
            for mat, stock_data in _SIM_STOCK.items():
                stock   = float(stock_data.get("unrestricted", 0))
                transit = float(stock_data.get("transit", random.randint(0, 60)))
                po_qty  = sum(
                    float(v.get("quantity", 0))
                    for v in _SIM_PO.values()
                    if v["material"] == mat
                )
                materials[mat] = {
                    "stock": stock, "transit": transit,
                    "po_total": po_qty, "po_months": 3,
                    "desc": stock_data.get("description", mat),
                }

        rows = []
        for mat, d in materials.items():
            avg_monthly = d["po_total"] / max(d["po_months"], 1)
            total_avail = d["stock"] + d["transit"]
            months_cover = round(total_avail / avg_monthly, 1) if avg_monthly > 0 else 99
            should_have  = round(avg_monthly * 2, 0)   # 2 months safety stock
            surplus_deficit = round(total_avail - should_have, 0)
            if months_cover >= 3:
                health = "HEALTHY"
            elif months_cover >= 1:
                health = "LOW"
            elif months_cover > 0:
                health = "CRITICAL"
            else:
                health = "STOCKOUT"
            rows.append({
                "material":       mat,
                "description":    d.get("desc", mat),
                "stock":          round(d["stock"]),
                "transit":        round(d["transit"]),
                "total_available":round(total_avail),
                "avg_monthly_demand": round(avg_monthly, 1),
                "months_cover":   months_cover,
                "should_have":    should_have,
                "surplus_deficit":surplus_deficit,
                "health":         health,
            })

        rows.sort(key=lambda x: x["months_cover"])
        return jsonify({"status": "success", "rows": rows})
    except Exception as e:
        logger.error(f"api_predictive failed: {e}")
        return jsonify({"error": str(e)}), 500


@inventory_bp.route("/api/ageing")
def api_ageing():
    """Ageing report from JBL tracker. ?view=vendor|branch&branch=&brand="""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        from services.jbl_tracker_service import get_ageing_rows
        view = request.args.get("view", "vendor")
        branch_filter = request.args.get("branch", "")
        brand_filter = request.args.get("brand", "")

        # enforce user's brand access restriction
        _allowed = _user_brand_filter()
        if _allowed and not brand_filter:
            # no specific filter requested — restrict to allowed brands
            rows = get_ageing_rows()
            if branch_filter:
                rows = [r for r in rows if r["plant"] == branch_filter or r["branch"] == branch_filter]
            rows = [r for r in rows if r.get("pur_grp") in _allowed or r.get("brand") in _allowed]
        else:
            rows = get_ageing_rows()
            if branch_filter:
                rows = [r for r in rows if r["plant"] == branch_filter or r["branch"] == branch_filter]
            if brand_filter:
                rows = [r for r in rows if r["pur_grp"] == brand_filter or r["brand"] == brand_filter]

        if view == "branch":
            agg: dict[str, dict] = {}
            for r in rows:
                key = r["branch"] or r["plant"]
                if key not in agg:
                    agg[key] = {
                        "branch": key, "plant": r["plant"],
                        "total_rows": 0, "pending_qty": 0, "pending_value": 0.0,
                        "_ages": [], "bucket_0_30": 0, "bucket_31_60": 0,
                        "bucket_61_90": 0, "bucket_90plus": 0,
                    }
                d = agg[key]
                d["total_rows"] += 1
                d["pending_qty"] += r["pending_qty"]
                d["pending_value"] += r["pending_value"]
                d["_ages"].append(r["po_age_days"])
                b = r["bucket"]
                if b == "0-30":
                    d["bucket_0_30"] += 1
                elif b == "31-60":
                    d["bucket_31_60"] += 1
                elif b == "61-90":
                    d["bucket_61_90"] += 1
                else:
                    d["bucket_90plus"] += 1
            result = []
            for d in agg.values():
                ages = d.pop("_ages")
                d["avg_age_days"] = round(sum(ages) / len(ages), 1) if ages else 0
                d["pending_value"] = round(d["pending_value"], 2)
                result.append(d)
            result.sort(key=lambda x: x["avg_age_days"], reverse=True)
            return jsonify({"status": "success", "view": "branch", "rows": result})

        # vendor/material view
        agg_v: dict[tuple, dict] = {}
        for r in rows:
            key = (r["material"], r["pur_grp"])
            if key not in agg_v:
                agg_v[key] = {
                    "material": r["material"], "material_desc": r["material_desc"],
                    "pur_grp": r["pur_grp"], "brand": r["brand"], "customer": r["customer"],
                    "pending_qty": 0, "pending_value": 0.0, "_ages": [],
                }
            d = agg_v[key]
            d["pending_qty"] += r["pending_qty"]
            d["pending_value"] += r["pending_value"]
            d["_ages"].append(r["po_age_days"])
        result_v = []
        for d in agg_v.values():
            ages = d.pop("_ages")
            avg = round(sum(ages) / len(ages), 1) if ages else 0
            d["avg_age_days"] = avg
            d["pending_value"] = round(d["pending_value"], 2)
            d["bucket"] = "0-30" if avg <= 30 else "31-60" if avg <= 60 else "61-90" if avg <= 90 else "90+"
            result_v.append(d)
        result_v.sort(key=lambda x: x["avg_age_days"], reverse=True)
        return jsonify({"status": "success", "view": "vendor", "rows": result_v})
    except Exception as e:
        logger.error("api_ageing failed: %s", e)
        return jsonify({"error": str(e)}), 500


@inventory_bp.route("/api/wos-data")
def api_wos_data():
    """WOS rows: JBL tracker (primary) + SAP stock/transit for full brand coverage."""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        from services.jbl_tracker_service import get_wos_rows
        from data.master_data import get_brand_name
        req_brand = request.args.get("brand", "")
        req_branch = request.args.get("branch", "")
        _allowed = _user_brand_filter()

        rows = get_wos_rows(branch_filter=req_branch, brand_filter=req_brand)
        if _allowed and not req_brand:
            rows = [r for r in rows if r.get("pur_grp") in _allowed or r.get("brand") in _allowed]

        # Supplement with SAP stock+transit for materials not covered by JBL tracker
        from integrations.sap_connector import SIMULATE
        if not SIMULATE and ext.sap_api_service:
            try:
                jbl_keys = {(r.get("material", ""), r.get("branch", "")) for r in rows}
                sap_overrides = {}
                if req_branch:
                    sap_overrides["plant"] = f"[{{plant:{req_branch}}}]"
                if req_brand:
                    sap_overrides["brand"] = req_brand

                stock_rep = ext.sap_api_service.execute_report("stock", sap_overrides)
                transit_rep = ext.sap_api_service.execute_report("transit", sap_overrides)

                transit_lkp: dict = {}
                for tr in transit_rep.get("rows", []):
                    key = (tr.get("Material", ""), tr.get("Plant", ""))
                    transit_lkp[key] = transit_lkp.get(key, 0.0) + float(tr.get("Quantity", 0) or 0)

                for sr in stock_rep.get("rows", []):
                    mat = sr.get("Material", "")
                    plant = sr.get("Plant", "")
                    if not mat or (mat, plant) in jbl_keys:
                        continue
                    pgr = sr.get("Purchasing Group", "")
                    brand_label = sr.get("Brand Name", "") or sr.get("Brand", "") or get_brand_name(pgr) or pgr
                    if _allowed and pgr not in _allowed and brand_label not in _allowed:
                        continue
                    stock_qty = float(sr.get("Quantity", 0) or 0)
                    transit_qty = transit_lkp.get((mat, plant), 0.0)
                    # Rough WOS: (stock + transit) / estimated daily demand of 1 unit/day
                    cover = round((stock_qty + transit_qty) / 7, 1)
                    status = "EXCESS" if cover > 8 else ("OK" if cover >= 2 else "LOW")
                    rows.append({
                        "material": mat,
                        "desc": sr.get("Material Name", ""),
                        "branch": plant,
                        "brand": brand_label,
                        "pur_grp": pgr,
                        "so_qty": 0,
                        "invoice_qty": 0,
                        "pending_qty": 0,
                        "avg_daily_demand": 0,
                        "wos": cover,
                        "wos_status": status,
                        "stock": round(stock_qty),
                        "transit": round(transit_qty),
                        "source": "SAP_STOCK",
                    })
            except Exception as sap_err:
                logger.warning("SAP stock supplement for WOS failed: %s", sap_err)

        return jsonify({"status": "success", "rows": rows})
    except Exception as e:
        logger.error("api_wos_data failed: %s", e)
        return jsonify({"error": str(e)}), 500


@inventory_bp.route("/api/wos-export")
def api_wos_export():
    """Excel export of WOS data. ?branch=&brand="""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        import io
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from services.jbl_tracker_service import get_wos_rows
        from flask import send_file

        branch = request.args.get("branch", "")
        brand = request.args.get("brand", "")
        rows = get_wos_rows(branch_filter=branch, brand_filter=brand)

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "WOS Analysis"
        headers = ["Material", "Description", "Branch", "Brand", "SO Qty",
                   "Invoice Qty", "Pending Qty", "Pending Value (INR)",
                   "Avg PO Age (days)", "Avg Daily Demand", "WOS", "Status"]
        hfill = PatternFill("solid", fgColor="0D7377")
        hfont = Font(bold=True, color="FFFFFF")
        for col, h in enumerate(headers, 1):
            c = ws.cell(row=1, column=col, value=h)
            c.fill = hfill; c.font = hfont; c.alignment = Alignment(horizontal="center")
        for ri, r in enumerate(rows, 2):
            ws.cell(ri, 1, r.get("material", ""))
            ws.cell(ri, 2, r.get("material_desc", ""))
            ws.cell(ri, 3, r.get("branch", ""))
            ws.cell(ri, 4, r.get("brand", ""))
            ws.cell(ri, 5, r.get("so_qty", 0))
            ws.cell(ri, 6, r.get("invoice_qty", 0))
            ws.cell(ri, 7, r.get("pending_qty", 0))
            ws.cell(ri, 8, round(r.get("pending_value", 0), 2))
            ws.cell(ri, 9, r.get("avg_po_age_days", 0))
            ws.cell(ri, 10, r.get("avg_daily_demand", 0))
            ws.cell(ri, 11, r.get("wos", 0))
            ws.cell(ri, 12, r.get("wos_status", ""))
        for col in ws.columns:
            w = max((len(str(c.value or "")) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(w + 4, 40)
        buf = io.BytesIO()
        wb.save(buf); buf.seek(0)
        fname = "wos_analysis" + (f"_{branch}" if branch else "") + (f"_{brand}" if brand else "") + ".xlsx"
        return send_file(buf, as_attachment=True, download_name=fname,
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except Exception as e:
        logger.error("api_wos_export failed: %s", e)
        return jsonify({"error": str(e)}), 500


@inventory_bp.route("/api/ageing-export")
def api_ageing_export():
    """Excel export of ageing data. ?view=vendor|branch&branch=&brand="""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        import io
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from services.jbl_tracker_service import get_ageing_rows
        from flask import send_file

        view = request.args.get("view", "vendor")
        branch_filter = request.args.get("branch", "")
        brand_filter = request.args.get("brand", "")
        rows = get_ageing_rows()
        if branch_filter:
            rows = [r for r in rows if r["plant"] == branch_filter or r["branch"] == branch_filter]
        if brand_filter:
            rows = [r for r in rows if r["pur_grp"] == brand_filter or r["brand"] == brand_filter]

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Ageing Report"
        headers = ["Branch", "Plant", "Total POs", "Pending Qty", "Pending Value (INR)",
                   "Avg Age (days)", "0-30 days", "31-60 days", "61-90 days", "90+ days"] \
            if view == "branch" else \
            ["Material", "Description", "Brand", "Customer",
             "Pending Qty", "Pending Value (INR)", "Avg Age (days)", "Bucket"]
        hfill = PatternFill("solid", fgColor="0D7377")
        hfont = Font(bold=True, color="FFFFFF")
        for col, h in enumerate(headers, 1):
            c = ws.cell(row=1, column=col, value=h)
            c.fill = hfill; c.font = hfont; c.alignment = Alignment(horizontal="center")
        for ri, r in enumerate(rows, 2):
            if view == "branch":
                ws.cell(ri, 1, r.get("branch", "")); ws.cell(ri, 2, r.get("plant", ""))
                ws.cell(ri, 3, r.get("total_rows", 0)); ws.cell(ri, 4, r.get("pending_qty", 0))
                ws.cell(ri, 5, round(r.get("pending_value", 0), 2))
                ws.cell(ri, 6, r.get("avg_age_days", 0))
                ws.cell(ri, 7, r.get("bucket_0_30", 0)); ws.cell(ri, 8, r.get("bucket_31_60", 0))
                ws.cell(ri, 9, r.get("bucket_61_90", 0)); ws.cell(ri, 10, r.get("bucket_90plus", 0))
            else:
                ws.cell(ri, 1, r.get("material", "")); ws.cell(ri, 2, r.get("material_desc", ""))
                ws.cell(ri, 3, r.get("brand", "")); ws.cell(ri, 4, r.get("customer", ""))
                ws.cell(ri, 5, r.get("pending_qty", 0))
                ws.cell(ri, 6, round(r.get("pending_value", 0), 2))
                ws.cell(ri, 7, r.get("avg_age_days", 0)); ws.cell(ri, 8, r.get("bucket", ""))
        for col in ws.columns:
            w = max((len(str(c.value or "")) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(w + 4, 40)
        buf = io.BytesIO()
        wb.save(buf); buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=f"ageing_{view}.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except Exception as e:
        logger.error("api_ageing_export failed: %s", e)
        return jsonify({"error": str(e)}), 500


@inventory_bp.route("/api/fill-days")
def api_fill_days():
    """Fill days pipeline per branch from JBL tracker (PO→SO, SO→Invoice)."""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        from services.jbl_tracker_service import get_fill_days_rows
        branches = get_fill_days_rows()
        return jsonify({"branches": branches, "count": len(branches)})
    except Exception as e:
        logger.error("api_fill_days failed: %s", e)
        return jsonify({"error": str(e)}), 500


@inventory_bp.route("/api/alerts/email", methods=["POST"])
def api_send_alert_email():
    """Send inventory alert email. Body JSON: {type, recipients, message}"""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        import smtplib, os
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText
        from services.jbl_tracker_service import get_po_table_rows, get_ageing_rows

        data = request.get_json(force=True) or {}
        alert_type = data.get("type", "general")
        recipients = data.get("recipients") or [os.getenv("ALERT_EMAIL", session.get("user", ""))]
        custom_message = data.get("message", "")

        po_rows = get_po_table_rows()
        critical = [r for r in po_rows if r.get("status") == "CRITICAL"]
        overdue = [r for r in get_ageing_rows() if r.get("po_age_days", 0) > 90]

        subject = {
            "critical_po": f"[APEX] {len(critical)} Critical POs Need Attention",
            "ageing": f"[APEX] {len(overdue)} Items with 90+ Day Ageing",
            "low_stock": "[APEX] Low Stock Warning",
        }.get(alert_type, "[APEX] Inventory Alert")

        def _table_rows(data_rows, cols):
            if not data_rows:
                return ""
            heads = "".join(f"<th style='padding:6px 10px;background:#0d7377;color:#fff'>{c[1]}</th>" for c in cols)
            body = "".join(
                "<tr>" + "".join(f"<td style='padding:5px 10px;border-bottom:1px solid #eee'>{r.get(c[0], '')}</td>" for c in cols) + "</tr>"
                for r in data_rows[:20]
            )
            return f"<table style='border-collapse:collapse;width:100%'><tr>{heads}</tr>{body}</table>"

        detail_html = ""
        if alert_type == "critical_po" and critical:
            detail_html = "<h3>Critical POs</h3>" + _table_rows(critical, [
                ("material", "Material"), ("customer", "Customer"),
                ("brand", "Brand"), ("pending_qty", "Pending Qty")])
        elif alert_type == "ageing" and overdue:
            detail_html = "<h3>90+ Day Ageing</h3>" + _table_rows(overdue, [
                ("material", "Material"), ("customer", "Customer"),
                ("po_age_days", "Age (days)"), ("pending_qty", "Pending Qty")])

        html_body = f"""
        <html><body style='font-family:Arial,sans-serif;color:#222'>
        <h2 style='color:#0D7377'>Apex Inventory Alert</h2>
        <ul><li>Critical POs: <b>{len(critical)}</b></li>
            <li>90+ Day Ageing: <b>{len(overdue)}</b></li></ul>
        {('<p>' + custom_message + '</p>') if custom_message else ''}
        {detail_html}
        <hr><p style='color:#888;font-size:11px'>Apex Inventory Intelligence</p>
        </body></html>"""

        smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
        smtp_port = int(os.getenv("SMTP_PORT", "587"))
        smtp_user = os.getenv("SMTP_USER", "")
        smtp_pass = os.getenv("SMTP_PASS", "")
        from_addr = os.getenv("ALERT_FROM_EMAIL", smtp_user)

        if not smtp_user or not smtp_pass:
            return jsonify({"status": "skipped", "reason": "SMTP_USER/SMTP_PASS not set",
                            "would_send_to": recipients, "subject": subject})

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject; msg["From"] = from_addr; msg["To"] = ", ".join(recipients)
        msg.attach(MIMEText(html_body, "html"))
        with smtplib.SMTP(smtp_host, smtp_port) as srv:
            srv.starttls(); srv.login(smtp_user, smtp_pass)
            srv.sendmail(from_addr, recipients, msg.as_string())
        return jsonify({"status": "sent", "recipients": recipients, "subject": subject})
    except Exception as e:
        logger.error("api_send_alert_email failed: %s", e)
        return jsonify({"error": str(e)}), 500



@inventory_bp.route("/api/kpi-summary")
def api_kpi_summary():
    """Aggregated sales + inventory KPIs for the home page dashboard."""
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    try:
        from services.jbl_tracker_service import get_invoice_aggregates, get_po_table_rows, get_wos_rows

        agg = get_invoice_aggregates()
        po_rows = get_po_table_rows()
        wos_rows = get_wos_rows()

        top_brand = max(agg["by_brand"].items(), key=lambda x: x[1]["inv_val"], default=("--", {}))[0] if agg["by_brand"] else "--"
        customer_count = len(agg["by_customer"])
        low_stock = sum(1 for r in wos_rows if r.get("wos_status") == "LOW")

        def _cr(val):
            cr = val / 1e7
            if cr >= 0.01:
                return f"₹{cr:.2f} Cr"
            return f"₹{val:,.0f}"

        return jsonify({
            "invoiced_revenue": _cr(agg["total_inv_val"]),
            "invoice_qty": sum(v["inv_qty"] for v in agg["by_brand"].values()),
            "pending_value": _cr(agg["total_pend_val"]),
            "top_brand": top_brand,
            "customer_count": customer_count,
            "open_pos": len(po_rows),
            "sku_count": len(agg["by_material"]),
            "low_stock": low_stock,
            "branches": 47,
        })
    except Exception as e:
        logger.error("api_kpi_summary failed: %s", e)
        return jsonify({"error": str(e)}), 500
