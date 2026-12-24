"""Home blueprint — index page, designations, source settings."""
import json
import logging

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

import extensions as ext
from helpers import _display_name_from_email, _get_project_owner_identity, get_sales_stack
from services.user_service import get_jwt_token, get_user_company_data, start_authenticated_user_bootstrap

logger = logging.getLogger("apex")

home_bp = Blueprint("home", __name__)

_REDIS_EXPIRY = int(__import__("os").getenv("REDIS_EXPIRY", "86400"))


# ── payload builders ──────────────────────────────────────────────────────────

def _fetch_workspace_db_data(sales_stack: dict) -> dict:
    repo = sales_stack["repo"]
    dataset_status = repo.get_dataset_status()
    health_report = repo.get_dataset_health_report()
    attachment_summary = repo.get_attachment_summary()
    engagement = repo.get_workspace_engagement()
    overview = {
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
    return {"overview": overview, "health_report": health_report, "dataset_status": dataset_status}


def _build_project_payload(sales_stack: dict) -> dict:
    current_project = sales_stack.get("project") or {}
    registry_projects = sales_stack.get("projects", [])
    all_projects = registry_projects
    return {
        "current_project": current_project,
        "projects": all_projects,
        "project_count": len(all_projects),
        "project_owner_key": sales_stack.get("project_owner_key"),
    }


def _build_home_payload(sales_stack: dict) -> dict:
    home_snapshot = sales_stack["workspace_state_service"].build_home_snapshot(
        sales_stack["module_config"].enabled_modules,
    )
    db_data = _fetch_workspace_db_data(sales_stack)
    home_snapshot.update({
        "workspace_label": sales_stack["workspace_label"],
        "tenant_id": sales_stack["tenant_id"],
        "project": sales_stack.get("project") or {},
        "projects": sales_stack.get("projects", []),
        "client_name": sales_stack["module_config"].client_name,
        "workspace_overview": db_data["overview"],
        "dataset_health": db_data["health_report"],
        "data_status": db_data["dataset_status"],
    })
    return home_snapshot


# ── routes ────────────────────────────────────────────────────────────────────

@home_bp.route("/")
def index():
    if "user" not in session:
        return redirect(url_for("auth.login"))

    if session.get("user_type") == "guest":
        email = "_"
        designation = "Guest User"
        designation_list: list = []
    else:
        email = session.get("user")
        designation = session.get("designation", "")
        designation_list = []
        try:
            user_data = ext.redis_client.get(email)
            if user_data:
                parsed = json.loads(user_data)
                designation_list = parsed.get("DESIGNATIONNAME", [])
                if designation_list:
                    session["designation"] = designation_list[0]
                    designation = designation_list[0]
            else:
                start_authenticated_user_bootstrap(email)
        except Exception as exc:
            logger.error("[Home] Error fetching designation for %s: %s", email, exc)

    sales_stack = get_sales_stack()
    home_payload = _build_home_payload(sales_stack)
    project_payload = _build_project_payload(sales_stack)
    return render_template(
        "index_v2.html",
        designation=designation,
        email=email,
        display_name=_display_name_from_email(email),
        reports=designation_list,
        home_payload=home_payload,
        module_manifests=home_payload.get("modules", []),
        recent_runs=home_payload.get("recent_runs", []),
        pending_exceptions=home_payload.get("pending_exceptions", {}),
        project_payload=project_payload,
    )




@home_bp.route("/save_source", methods=["POST"])
def save_source():
    if session.get("user_type") != "authenticated":
        return jsonify({"error": "Unauthenticated"}), 401
    email = session.get("user")
    if not email:
        return jsonify({"error": "Unauthenticated"}), 401

    data = request.get_json(silent=True) or {}
    ext.redis_client.set(f"src:{email}", json.dumps(data))
    logger.info("[Source] Saved settings for %s", email)
    return jsonify({"status": "saved"})


@home_bp.route("/get_designations")
def get_designations():
    email = session.get("user")
    if not email:
        return jsonify({"status": "error", "designations": []})

    try:
        user_data = ext.redis_client.get(email)
        if not user_data:
            logger.info("[Designations] Cache miss — rebuilding for %s", email)
            jwt_token = get_jwt_token(email)
            user_data_dict = get_user_company_data(email, jwt_token=jwt_token)
            ext.redis_client.set(email, json.dumps(user_data_dict), ex=_REDIS_EXPIRY)
            designations = user_data_dict.get("DESIGNATIONNAME", [])
        else:
            parsed = json.loads(user_data if isinstance(user_data, str) else user_data.decode())
            designations = parsed.get("DESIGNATIONNAME", [])
        return jsonify({"status": "success", "designations": designations})
    except Exception as exc:
        logger.error("[Designations] Failed for %s: %s", email, exc)
        return jsonify({"status": "error", "message": str(exc)})
