"""Workspace blueprint — workspace shell, SAP reports, file uploads, Power BI, module actions."""
import json
import logging
import os
import re
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

_IST = ZoneInfo("Asia/Kolkata")

import requests
from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from helpers import _display_name_from_email, get_sales_stack
from blueprints.home import _build_project_payload, _fetch_workspace_db_data
import extensions as ext

_WS_CACHE_TTL = 30

logger = logging.getLogger("apex")

workspace_bp = Blueprint("workspace", __name__)


# ── shared helpers ────────────────────────────────────────────────────────────

def _normalize_workspace_route(module_name: str, view_name: str | None = None) -> tuple[str, str | None]:
    if module_name == "files":
        aliases = {"library": "library", "previews": "previews", "outputs": "review"}
        return "documents", aliases.get(view_name or "library", "library")
    if module_name == "excel":
        aliases = {"compare": "spreadsheets", "mapping": "spreadsheets",
                   "validate": "spreadsheets", "exceptions": "review"}
        return "documents", aliases.get(view_name or "compare", "spreadsheets")
    return module_name, view_name


def _build_workspace_shell_payload(sales_stack: dict, module_name: str, view_name: str | None = None) -> dict:
    tenant_id = sales_stack.get("tenant_id", "")
    cache_key = f"ws:{tenant_id}:{module_name}:{view_name or '_'}"
    try:
        cached = ext.redis_client.get(cache_key)
        if cached:
            return json.loads(cached)
    except Exception:
        pass

    state_payload = sales_stack["workspace_state_service"].get_workspace_state(module_name, view_name)
    db_data = _fetch_workspace_db_data(sales_stack)
    state_payload.update({
        "tenant_id": tenant_id,
        "workspace_label": sales_stack["workspace_label"],
        "project": sales_stack.get("project") or {},
        "projects": sales_stack.get("projects", []),
        "client_name": sales_stack["module_config"].client_name,
        "workspace_overview": db_data["overview"],
        "dataset_health": db_data["health_report"],
        "data_status": db_data["dataset_status"],
    })
    try:
        ext.redis_client.set(cache_key, json.dumps(state_payload, default=str), ex=_WS_CACHE_TTL)
    except Exception:
        pass
    return state_payload


def _touch_workspace_engagement(repo, module_name: str, action: str = "query") -> dict:
    engagement = repo.get_workspace_engagement()
    engagement.setdefault("query_count", 0)
    engagement.setdefault("upload_count", 0)
    engagement.setdefault("active_modules", {})

    if action == "upload":
        engagement["upload_count"] += 1
    else:
        engagement["query_count"] += 1

    if module_name:
        engagement["active_modules"][module_name] = engagement["active_modules"].get(module_name, 0) + 1

    engagement["last_active_at"] = datetime.utcnow().isoformat()
    repo.set_business_memory("workspace_engagement", engagement)
    return engagement


def build_workspace_overview(sales_stack: dict) -> dict:
    repo = sales_stack["repo"]
    dataset_status = repo.get_dataset_status()
    attachment_summary = repo.get_attachment_summary()
    health_report = repo.get_dataset_health_report()
    engagement = repo.get_workspace_engagement()
    return {
        "metrics": [
            {"label": "Health Score", "value": health_report.get("health_score", 0), "accent": "teal"},
            {"label": "Queries Asked", "value": engagement.get("query_count", 0), "accent": "blue"},
            {"label": "Attachments", "value": attachment_summary.get("total_attachments", 0), "accent": "amber"},
            {"label": "Rows Loaded", "value": dataset_status.get("row_count", 0), "accent": "slate"},
        ],
        "warnings": health_report.get("warnings", []),
        "active_modules": engagement.get("active_modules", {}),
        "last_active_at": engagement.get("last_active_at"),
    }


def _workspace_upload_path(file_name: str, tenant_id: str) -> str:
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", file_name or "attachment")
    from flask import current_app
    upload_dir = os.path.join(current_app.root_path, "data", "workspace_uploads", tenant_id)
    os.makedirs(upload_dir, exist_ok=True)
    return os.path.join(upload_dir, safe_name)


def _process_workspace_upload(sales_stack: dict, file_storage, module_name: str) -> dict:
    filename = file_storage.filename
    file_path = _workspace_upload_path(filename, sales_stack["tenant_id"])
    file_storage.save(file_path)

    attachment = sales_stack["ingestion_service"].process_attachment(file_path, sales_stack["repo"])
    tracker_summary = None
    tracker_error = None
    if module_name == "projects":
        try:
            tracker_summary = sales_stack["project_tracker_service"].ingest_tracker_file(file_path)
        except Exception as exc:
            tracker_error = str(exc)

    engagement = _touch_workspace_engagement(sales_stack["repo"], module_name or "documents", action="upload")
    try:
        pattern = f"ws:{sales_stack['tenant_id']}:*"
        for k in ext.redis_client.scan_iter(pattern):
            ext.redis_client.delete(k)
    except Exception:
        pass
    return {
        "success": True,
        "message": "Attachment uploaded successfully",
        "attachment": attachment,
        "summary": attachment.get("dataset_summary") or {},
        "rows_loaded": attachment.get("row_count", 0),
        "data_status": sales_stack["repo"].get_dataset_status(),
        "dataset_health": sales_stack["repo"].get_dataset_health_report(),
        "attachments": sales_stack["repo"].list_attachments(limit=8),
        "workspace_engagement": engagement,
        "workspace_overview": build_workspace_overview(sales_stack),
        "tenant_id": sales_stack["tenant_id"],
        "workspace_label": sales_stack["workspace_label"],
        "project_tracker": tracker_summary,
        "project_tracker_error": tracker_error,
    }


# ── routes ────────────────────────────────────────────────────────────────────

@workspace_bp.route("/workspace/modules")
def workspace_modules():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    from blueprints.home import _build_home_payload
    sales_stack = get_sales_stack()
    return jsonify(_build_home_payload(sales_stack))


@workspace_bp.route("/workspace/<module>")
@workspace_bp.route("/workspace/<module>/<view>")
def workspace_page(module: str, view: str | None = None):
    if "user" not in session:
        return redirect(url_for("auth.login"))

    normalized_module, normalized_view = _normalize_workspace_route(module, view)
    if normalized_module != module or normalized_view != view:
        return redirect(url_for("workspace.workspace_page", module=normalized_module, view=normalized_view))

    sales_stack = get_sales_stack()
    manifest = sales_stack["manifest_service"].get_manifest(normalized_module)
    if not manifest or normalized_module not in sales_stack["module_config"].enabled_modules:
        return redirect(url_for("home.index"))

    resolved_view = manifest.resolve_view(normalized_view)
    if normalized_view and normalized_view != resolved_view.name:
        return redirect(url_for("workspace.workspace_page", module=normalized_module, view=resolved_view.name))

    initial_state = _build_workspace_shell_payload(sales_stack, normalized_module, resolved_view.name)
    email = session.get("user", "_")
    designation = f"({session.get('designation')})" if session.get("designation") else "Guest User"
    return render_template(
        "workspace.html",
        email=email,
        designation=designation,
        display_name=_display_name_from_email(email),
        module_name=normalized_module,
        view_name=resolved_view.name,
        module_manifest=manifest.to_dict(),
        module_manifests=[item.to_dict() for item in sales_stack["manifest_service"].list_manifests(
            sales_stack["module_config"].enabled_modules
        )],
        initial_state=initial_state,
        project_payload=_build_project_payload(sales_stack),
    )


@workspace_bp.route("/workspace/<module>/state")
def workspace_state(module: str):
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401

    module, requested_view = _normalize_workspace_route(module, request.args.get("view"))
    sales_stack = get_sales_stack()
    manifest = sales_stack["manifest_service"].get_manifest(module)
    if not manifest or module not in sales_stack["module_config"].enabled_modules:
        return jsonify({"error": "Unknown module"}), 404

    state_payload = _build_workspace_shell_payload(sales_stack, module, requested_view)
    sales_stack["repo"].set_business_memory(
        "last_active_view",
        {"module": module, "view": state_payload.get("view_name")},
    )
    return jsonify(state_payload)


@workspace_bp.route("/workspace/sap_reports/<report_key>/execute", methods=["POST"])
def sap_report_execute(report_key: str):
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401

    sales_stack = get_sales_stack()
    if "sap_reports" not in sales_stack["module_config"].enabled_modules:
        return jsonify({"error": "Unknown module"}), 404

    report = sales_stack["sap_api_service"].get_report(report_key)
    if not report:
        return jsonify({"error": "Unknown SAP report"}), 404

    parameters = (request.get_json(silent=True) or {}).get("parameters") or {}
    try:
        result = sales_stack["sap_api_service"].execute_report(report_key, parameters)
        rows = result.get("rows", [])
        truncated = rows[:500]
        warnings = []
        row_notice = None
        if len(rows) > len(truncated):
            row_notice = f"Showing first {len(truncated):,} of {len(rows):,} rows returned."

        stored = {
            "title": report.label,
            "rows": truncated,
            "row_count": len(rows),
            "request_url": result.get("request_url"),
            "parameters": dict(result.get("parameters") or {}),
            "fetched_at": datetime.now(tz=_IST).strftime("%Y-%m-%d %H:%M:%S"),
            "warnings": warnings,
            "row_notice": row_notice,
        }
        sales_stack["repo"].set_business_memory(f"sap_report:{report_key}", stored)
        _touch_workspace_engagement(sales_stack["repo"], "sap_reports", action="query")

        return jsonify({
            "answer": f"{report.label} returned {len(rows)} row(s).",
            "title": report.label,
            "data": truncated,
            "module": "sap_reports",
            "module_label": "SAP Reports",
            "view": report_key,
            "trace_id": uuid.uuid4().hex[:12],
            "warnings": warnings,
            "row_notice": row_notice,
            "next_actions": [
                "Adjust the filter blocks and run again",
                "Switch to another SAP report tab",
                "Ask the workspace chat what each filter means",
            ],
            "execution_trace": {
                "module_route": "sap_reports",
                "tool_selection": "sap_api_request",
                "selection_source": "configured_endpoint",
                "rows_returned": len(rows),
                "request_url": result.get("request_url"),
                "arguments": dict(result.get("parameters") or {}),
            },
            "sap_report": report.to_dict(resolved_defaults=dict(result.get("parameters") or {})),
            "sap_last_run": {
                "request_url": result.get("request_url"),
                "parameters": dict(result.get("parameters") or {}),
                "fetched_at": stored["fetched_at"],
            },
        })
    except requests.RequestException as exc:
        return jsonify({
            "error": str(exc),
            "answer": f"I could not reach the {report.label} API right now.",
            "module": "sap_reports",
            "module_label": "SAP Reports",
            "view": report_key,
            "warnings": [str(exc)],
            "trace_id": uuid.uuid4().hex[:12],
        }), 502
    except Exception as exc:
        return jsonify({
            "error": str(exc),
            "answer": f"I could not process the {report.label} response.",
            "module": "sap_reports",
            "module_label": "SAP Reports",
            "view": report_key,
            "warnings": [str(exc)],
            "trace_id": uuid.uuid4().hex[:12],
        }), 500


@workspace_bp.route("/workspace/files/upload", methods=["POST"])
@workspace_bp.route("/workspace/attachments", methods=["POST"])
@workspace_bp.route("/sales/upload", methods=["POST"])
def sales_upload():
    sales_stack = get_sales_stack()
    module_name = request.form.get("module") or request.args.get("module") or "documents"

    if "file" not in request.files:
        return jsonify({"error": "No file part"}), 400
    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "No selected file"}), 400

    try:
        return jsonify(_process_workspace_upload(sales_stack, file, module_name))
    except Exception as exc:
        logger.error("[Upload] Failed: %s", exc)
        return jsonify({"error": str(exc)}), 500


@workspace_bp.route("/workspace/<module>/actions/<action>", methods=["POST"])
def workspace_module_action(module: str, action: str):
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401

    sales_stack = get_sales_stack()
    if module not in sales_stack["module_config"].enabled_modules:
        return jsonify({"error": "Unknown module"}), 404

    payload = request.get_json() or {}
    result = sales_stack["workspace_state_service"].handle_action(module, action, payload)
    result.update({
        "module": module,
        "action": action,
        "trace_id": uuid.uuid4().hex[:12],
        "workspace_label": sales_stack["workspace_label"],
        "tenant_id": sales_stack["tenant_id"],
    })
    return jsonify(result)


# ── Power BI routes ───────────────────────────────────────────────────────────

@workspace_bp.route("/powerbi/reports")
def powerbi_reports():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    sales_stack = get_sales_stack()
    try:
        payload = sales_stack["powerbi_service"].list_available_reports()
        payload.update({
            "connected_reports": sales_stack["powerbi_service"].list_connected_reports(),
            "project": sales_stack.get("project") or {},
        })
        return jsonify(payload)
    except Exception as exc:
        return jsonify({"configured": False, "reports": [], "warning": str(exc)}), 200


@workspace_bp.route("/powerbi/connect-report", methods=["POST"])
def powerbi_connect_report():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    sales_stack = get_sales_stack()
    payload = request.get_json(silent=True) or request.form.to_dict()
    try:
        report = sales_stack["powerbi_service"].connect_report(payload)
        if request.is_json:
            return jsonify({
                "report": report,
                "connected_reports": sales_stack["powerbi_service"].list_connected_reports(),
            }), 201
        return redirect(request.referrer or url_for("workspace.workspace_page", module="powerbi", view="connected-reports"))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@workspace_bp.route("/powerbi/project/<project_id>/reports")
def powerbi_project_reports(project_id: str):
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    if project_id != session.get("active_project_id"):
        return jsonify({"error": "Project mismatch. Switch to the project first."}), 400
    sales_stack = get_sales_stack()
    return jsonify({
        "reports": sales_stack["powerbi_service"].list_connected_reports(),
        "project": sales_stack.get("project") or {},
    })


@workspace_bp.route("/powerbi/query-dataset", methods=["POST"])
def powerbi_query_dataset():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    sales_stack = get_sales_stack()
    payload = request.get_json(silent=True) or {}
    try:
        result = sales_stack["powerbi_query_service"].query_dataset(
            payload.get("dataset_id") or "",
            payload.get("dax_query") or "",
        )
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@workspace_bp.route("/powerbi/export-report", methods=["POST"])
def powerbi_export_report():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    sales_stack = get_sales_stack()
    payload = request.get_json(silent=True) or {}
    export_id = uuid.uuid4().hex[:12]
    export_record = {
        "export_id": export_id,
        "report_id": payload.get("report_id") or "",
        "report_name": payload.get("report_name") or "Power BI Report",
        "status": "requested",
        "artifact_path": "",
        "metadata": {
            "note": "Export endpoint is registered. Live export depends on Power BI credentials and export permissions.",
        },
    }
    sales_stack["repo"].record_powerbi_export(export_record)
    return jsonify(export_record), 202


@workspace_bp.route("/powerbi/exports/<export_id>")
def powerbi_export_detail(export_id: str):
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    sales_stack = get_sales_stack()
    export = next(
        (item for item in sales_stack["repo"].list_powerbi_exports(limit=100)
         if item.get("export_id") == export_id),
        None,
    )
    if not export:
        return jsonify({"error": "Export not found"}), 404
    return jsonify(export)
