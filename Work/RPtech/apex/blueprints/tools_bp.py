"""Tools blueprint — project tool registration, runs, and downloads."""
import json
import logging
import os

from flask import Blueprint, jsonify, redirect, request, send_file, session, url_for

from helpers import get_sales_stack

logger = logging.getLogger("apex")

tools_bp = Blueprint("tools", __name__)


def _require_user():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    return None


@tools_bp.route("/tools/runs")
def tools_runs():
    err = _require_user()
    if err:
        return err
    sales_stack = get_sales_stack()
    limit = min(max(int(request.args.get("limit", 20)), 1), 100)
    return jsonify({
        "runs": sales_stack["tool_runner_service"].list_runs(limit=limit),
        "tenant_id": sales_stack["tenant_id"],
        "workspace_label": sales_stack["workspace_label"],
    })


@tools_bp.route("/tools/runs/<run_id>")
def tools_run_detail(run_id: str):
    err = _require_user()
    if err:
        return err
    sales_stack = get_sales_stack()
    run = sales_stack["tool_runner_service"].get_run(run_id)
    if not run:
        return jsonify({"error": "Run not found"}), 404
    return jsonify(run)


@tools_bp.route("/tools/register", methods=["POST"])
def register_project_tool():
    err = _require_user()
    if err:
        return err
    sales_stack = get_sales_stack()
    if "file" not in request.files:
        return jsonify({"error": "Tool file is required"}), 400

    try:
        tool = sales_stack["tool_import_service"].import_tool(
            file_storage=request.files["file"],
            tool_name=request.form.get("tool_name") or request.files["file"].filename,
            module_name=request.form.get("module_name") or "tools",
            category=request.form.get("category") or "automation",
            description=request.form.get("description") or "",
            entrypoint=request.form.get("entrypoint") or "",
            dependencies=json.loads(request.form.get("dependencies") or "[]"),
            input_schema=json.loads(request.form.get("input_schema") or "{}"),
            output_schema=json.loads(request.form.get("output_schema") or "{}"),
            version=request.form.get("version") or "1.0.0",
            project_key=sales_stack["tenant_id"],
        )
        if request.is_json:
            return jsonify({"tool": tool, "workspace_label": sales_stack["workspace_label"]}), 201
        return redirect(request.referrer or url_for("workspace.workspace_page", module="tools", view="catalog"))
    except Exception as exc:
        logger.error("[Tools] register_project_tool failed: %s", exc)
        return jsonify({"error": str(exc)}), 400


@tools_bp.route("/tools/download/<tool_name>")
def download_project_tool(tool_name: str):
    err = _require_user()
    if err:
        return err
    sales_stack = get_sales_stack()
    tool = sales_stack["repo"].get_workspace_tool(tool_name)
    if not tool:
        return jsonify({"error": "Tool not found"}), 404

    dependencies = tool.get("dependencies") or {}
    candidate_path = dependencies.get("uploaded_path") or tool.get("entrypoint") or ""
    if not candidate_path or not os.path.exists(candidate_path):
        return jsonify({"error": "Download file is not available for this tool."}), 404

    return send_file(candidate_path, as_attachment=True, download_name=os.path.basename(candidate_path))


@tools_bp.route("/tools/<tool_name>/run", methods=["POST"])
def run_named_tool(tool_name: str):
    err = _require_user()
    if err:
        return err
    sales_stack = get_sales_stack()
    payload = request.get_json(silent=True) or {}
    try:
        run = sales_stack["tool_runner_service"].run_tool(
            tool_name,
            workspace_id=sales_stack["tenant_id"],
            input_payload=payload.get("input_payload") or payload,
        )
        return jsonify({"run": run, "workspace_label": sales_stack["workspace_label"]})
    except Exception as exc:
        logger.error("[Tools] run_named_tool %s failed: %s", tool_name, exc)
        return jsonify({"error": str(exc)}), 400
